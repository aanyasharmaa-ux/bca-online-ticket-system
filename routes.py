"""Route endpoints (one file = one job).

- GET    /api/v1/routes       -> all active routes with ordered stops
- GET    /api/v1/routes/<id>  -> one route with ordered stops
- POST   /api/v1/routes       -> admin-only: create route + route_stops in one transaction
- PUT    /api/v1/routes/<id>  -> admin-only: edit route, stops, and ticket fares
- DELETE /api/v1/routes/<id>  -> admin-only: delete a route
"""

import pymysql
from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

routes_bp = Blueprint("routes", __name__)


def require_admin():
    user = get_current_user()
    if not user:
        return None, (jsonify({"error": "Sign in required."}), 401)
    if user["role"] != "admin":
        return None, (jsonify({"error": "Only admins can manage routes."}), 403)
    return user, None


def load_route_stops(cur, route_id):
    cur.execute(
        """
        SELECT rs.seq, rs.stop_id, s.name, s.landmark, s.lat, s.lng,
               rs.minutes_from_origin, rs.distance_km, rs.fare_from_origin_paise
        FROM route_stops rs
        JOIN stops s ON s.id = rs.stop_id
        WHERE rs.route_id = %s
        ORDER BY rs.seq
        """,
        (route_id,),
    )
    rows = cur.fetchall()
    for row in rows:
        row["lat"] = float(row["lat"])
        row["lng"] = float(row["lng"])
        row["distance_km"] = float(row["distance_km"])
    return rows


def parse_route_input(body):
    route_no = str(body.get("route_no") or "").strip().upper()
    name = str(body.get("name") or "").strip()
    stops_in = body.get("stops") or []

    if not route_no or len(route_no) > 20:
        return None, "route_no is required (max 20 characters)."
    if not name or len(name) > 120:
        return None, "name is required (max 120 characters)."
    if not isinstance(stops_in, list) or len(stops_in) < 2:
        return None, "A route needs at least 2 stops."
    try:
        min_fare_paise = int(body.get("min_fare_paise", 1000))
    except (TypeError, ValueError):
        return None, "min_fare_paise must be a whole number."
    if min_fare_paise < 0:
        return None, "min_fare_paise cannot be negative."

    parsed_stops = []
    seen_stop_ids = set()
    for seq, item in enumerate(stops_in, start=1):
        try:
            stop_id = int(item["stop_id"])
            minutes = int(item["minutes_from_origin"])
            km = float(item["distance_km"])
            fare = int(item["fare_from_origin_paise"])
        except (KeyError, TypeError, ValueError):
            return None, f"Stop #{seq} has missing or invalid numbers."
        if stop_id in seen_stop_ids:
            return None, "Same stop cannot appear twice in one route."
        if minutes < 0 or km < 0 or fare < 0:
            return None, "Minutes, distance, and fare cannot be negative."
        seen_stop_ids.add(stop_id)
        parsed_stops.append((seq, stop_id, minutes, km, fare))

    return (route_no, name, min_fare_paise, parsed_stops), None


def save_route_stops(cur, route_id, parsed_stops):
    for seq, stop_id, minutes, km, fare in parsed_stops:
        cur.execute(
            """
            INSERT INTO route_stops
                (route_id, seq, stop_id, minutes_from_origin, distance_km, fare_from_origin_paise)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (route_id, seq, stop_id, minutes, km, fare),
        )


@routes_bp.get("/api/v1/routes")
def list_routes():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, route_no, name, min_fare_paise
                FROM routes
                WHERE is_active = TRUE
                ORDER BY id
                """
            )
            routes = cur.fetchall()
            for route in routes:
                route["stops"] = load_route_stops(cur, route["id"])
    return jsonify({"items": routes})


@routes_bp.get("/api/v1/routes/<int:route_id>")
def get_route(route_id):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, route_no, name, min_fare_paise, is_active FROM routes WHERE id = %s",
                (route_id,),
            )
            route = cur.fetchone()
            if not route:
                return jsonify({"error": "Route not found."}), 404
            route["is_active"] = bool(route["is_active"])
            route["stops"] = load_route_stops(cur, route_id)
    return jsonify(route)


@routes_bp.post("/api/v1/routes")
def create_route():
    _, err = require_admin()
    if err:
        return err
    parsed, msg = parse_route_input(request.get_json(silent=True) or {})
    if msg:
        return jsonify({"error": msg}), 400
    route_no, name, min_fare_paise, parsed_stops = parsed

    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO routes (route_no, name, min_fare_paise) VALUES (%s, %s, %s)",
                    (route_no, name, min_fare_paise),
                )
                route_id = cur.lastrowid
                save_route_stops(cur, route_id, parsed_stops)
            conn.commit()
        except pymysql.err.IntegrityError:
            conn.rollback()
            return jsonify({"error": "Duplicate route_no or unknown stop_id."}), 409

    return jsonify({"id": route_id, "route_no": route_no, "name": name, "stops_count": len(parsed_stops)}), 201


@routes_bp.put("/api/v1/routes/<int:route_id>")
def update_route(route_id):
    _, err = require_admin()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    parsed, msg = parse_route_input(body)
    if msg:
        return jsonify({"error": msg}), 400
    route_no, name, min_fare_paise, parsed_stops = parsed
    is_active = bool(body.get("is_active", True))

    with get_connection() as conn:
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE routes
                    SET route_no = %s, name = %s, min_fare_paise = %s, is_active = %s
                    WHERE id = %s
                    """,
                    (route_no, name, min_fare_paise, is_active, route_id),
                )
                if cur.rowcount == 0:
                    conn.rollback()
                    return jsonify({"error": "Route not found."}), 404
                cur.execute("DELETE FROM route_stops WHERE route_id = %s", (route_id,))
                save_route_stops(cur, route_id, parsed_stops)
            conn.commit()
        except pymysql.err.IntegrityError:
            conn.rollback()
            return jsonify({"error": "Duplicate route_no or unknown stop_id."}), 409

    return jsonify({"id": route_id, "route_no": route_no, "name": name, "is_active": is_active, "stops_count": len(parsed_stops)})


@routes_bp.delete("/api/v1/routes/<int:route_id>")
def delete_route(route_id):
    _, err = require_admin()
    if err:
        return err
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM routes WHERE id = %s", (route_id,))
            if cur.rowcount == 0:
                return jsonify({"error": "Route not found."}), 404
        conn.commit()
    return jsonify({"deleted": route_id})