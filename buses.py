"""Bus endpoints (one file = one job).

- GET    /api/v1/buses       -> list buses (optional filters: route_category, bus_type, has_ac, status)
- POST   /api/v1/buses       -> admin-only: add a bus
- PUT    /api/v1/buses/<id>  -> admin-only: update a bus
- DELETE /api/v1/buses/<id>  -> admin-only: delete a bus
"""

import pymysql
from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

buses_bp = Blueprint("buses", __name__)

CATEGORIES = ("short", "medium", "long")
BUS_TYPES = ("ordinary", "deluxe", "volvo", "electric")
SEAT_TYPES = ("seater", "semi_sleeper", "sleeper")
STATUSES = ("active", "maintenance", "retired")
BOOL_FIELDS = ("has_ac", "has_wifi", "has_charging", "has_gps", "has_women_seats")


def require_admin():
    user = get_current_user()
    if not user:
        return None, (jsonify({"error": "Sign in required."}), 401)
    if user["role"] != "admin":
        return None, (jsonify({"error": "Only admins can manage buses."}), 403)
    return user, None


def format_bus(row):
    for field in BOOL_FIELDS:
        row[field] = bool(row[field])
    return row


def validate_bus(body):
    reg_no = str(body.get("registration_no") or "").strip().upper()
    name = str(body.get("name") or "").strip()
    category = str(body.get("route_category") or "medium").strip().lower()
    bus_type = str(body.get("bus_type") or "ordinary").strip().lower()
    seat_type = str(body.get("seat_type") or "seater").strip().lower()
    status = str(body.get("status") or "active").strip().lower()

    if not reg_no or len(reg_no) > 20:
        return None, "registration_no is required (max 20 characters)."
    if not name or len(name) > 100:
        return None, "name is required (max 100 characters)."
    if category not in CATEGORIES:
        return None, f"route_category must be one of {CATEGORIES}."
    if bus_type not in BUS_TYPES:
        return None, f"bus_type must be one of {BUS_TYPES}."
    if seat_type not in SEAT_TYPES:
        return None, f"seat_type must be one of {SEAT_TYPES}."
    if status not in STATUSES:
        return None, f"status must be one of {STATUSES}."

    try:
        total_seats = int(body["total_seats"])
        standing = int(body.get("standing_capacity", 0))
    except (KeyError, TypeError, ValueError):
        return None, "total_seats must be a whole number."
    if not (1 <= total_seats <= 100) or not (0 <= standing <= 100):
        return None, "total_seats must be 1..100 and standing_capacity 0..100."

    return {
        "registration_no": reg_no,
        "name": name,
        "route_category": category,
        "bus_type": bus_type,
        "seat_type": seat_type,
        "has_ac": bool(body.get("has_ac", False)),
        "has_wifi": bool(body.get("has_wifi", False)),
        "has_charging": bool(body.get("has_charging", False)),
        "has_gps": bool(body.get("has_gps", True)),
        "has_women_seats": bool(body.get("has_women_seats", True)),
        "total_seats": total_seats,
        "standing_capacity": standing,
        "status": status,
    }, None


@buses_bp.get("/api/v1/buses")
def list_buses():
    where = []
    params = []

    for col in ("route_category", "bus_type", "status"):
        val = request.args.get(col, "").strip().lower()
        if val:
            where.append(f"{col} = %s")
            params.append(val)

    has_ac = request.args.get("has_ac", "").strip().lower()
    if has_ac in ("true", "false"):
        where.append("has_ac = %s")
        params.append(has_ac == "true")

    sql = "SELECT id, registration_no, name, route_category, bus_type, seat_type, "
    sql += "has_ac, has_wifi, has_charging, has_gps, has_women_seats, "
    sql += "total_seats, standing_capacity, status FROM buses"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id"

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = [format_bus(r) for r in cur.fetchall()]
    return jsonify({"items": rows})


@buses_bp.post("/api/v1/buses")
def create_bus():
    _, err = require_admin()
    if err:
        return err
    data, msg = validate_bus(request.get_json(silent=True) or {})
    if msg:
        return jsonify({"error": msg}), 400

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO buses (
                        registration_no, name, route_category, bus_type, seat_type,
                        has_ac, has_wifi, has_charging, has_gps, has_women_seats,
                        total_seats, standing_capacity, status
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    tuple(data.values()),
                )
                data["id"] = cur.lastrowid
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "A bus with this registration_no already exists."}), 409
    return jsonify(data), 201


@buses_bp.put("/api/v1/buses/<int:bus_id>")
def update_bus(bus_id):
    _, err = require_admin()
    if err:
        return err
    data, msg = validate_bus(request.get_json(silent=True) or {})
    if msg:
        return jsonify({"error": msg}), 400

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE buses SET
                        registration_no=%s, name=%s, route_category=%s, bus_type=%s, seat_type=%s,
                        has_ac=%s, has_wifi=%s, has_charging=%s, has_gps=%s, has_women_seats=%s,
                        total_seats=%s, standing_capacity=%s, status=%s
                    WHERE id = %s
                    """,
                    (*data.values(), bus_id),
                )
                if cur.rowcount == 0:
                    return jsonify({"error": "Bus not found."}), 404
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "That registration_no is already used by another bus."}), 409
    data["id"] = bus_id
    return jsonify(data)


@buses_bp.delete("/api/v1/buses/<int:bus_id>")
def delete_bus(bus_id):
    _, err = require_admin()
    if err:
        return err
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM buses WHERE id = %s", (bus_id,))
            if cur.rowcount == 0:
                return jsonify({"error": "Bus not found."}), 404
        conn.commit()
    return jsonify({"deleted": bus_id})