"""Bus stop endpoints (one file = one job).

- GET  /api/v1/stops  -> public list of active stops from TiDB Cloud
- POST /api/v1/stops  -> admin-only: add a new bus stop
"""

import pymysql
from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

stops_bp = Blueprint("stops", __name__)


@stops_bp.get("/api/v1/stops")
def list_stops():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, name_hi, landmark, lat, lng
                FROM stops
                WHERE is_active = TRUE
                ORDER BY id
                """
            )
            rows = cur.fetchall()

    for row in rows:
        row["lat"] = float(row["lat"])
        row["lng"] = float(row["lng"])
    return jsonify({"items": rows})


@stops_bp.post("/api/v1/stops")
def create_stop():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] != "admin":
        return jsonify({"error": "Only admins can add stops."}), 403

    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()
    name_hi = str(body.get("name_hi") or "").strip() or None
    landmark = str(body.get("landmark") or "").strip() or None

    if not name or len(name) > 100:
        return jsonify({"error": "name is required (max 100 characters)."}), 400
    try:
        lat = float(body["lat"])
        lng = float(body["lng"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid numeric lat and lng are required."}), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({"error": "lat must be -90..90 and lng must be -180..180."}), 400

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO stops (name, name_hi, landmark, lat, lng)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (name, name_hi, landmark, lat, lng),
                )
                stop_id = cur.lastrowid
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "A stop with this name already exists."}), 409

    return (
        jsonify(
            {
                "id": stop_id,
                "name": name,
                "name_hi": name_hi,
                "landmark": landmark,
                "lat": lat,
                "lng": lng,
            }
        ),
        201,
    )
@stops_bp.put("/api/v1/stops/<int:stop_id>")
def update_stop(stop_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] != "admin":
        return jsonify({"error": "Only admins can edit stops."}), 403

    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()
    name_hi = str(body.get("name_hi") or "").strip() or None
    landmark = str(body.get("landmark") or "").strip() or None
    is_active = bool(body.get("is_active", True))

    if not name or len(name) > 100:
        return jsonify({"error": "name is required (max 100 characters)."}), 400
    try:
        lat = float(body["lat"])
        lng = float(body["lng"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid numeric lat and lng are required."}), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return jsonify({"error": "lat must be -90..90 and lng must be -180..180."}), 400

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE stops
                    SET name = %s, name_hi = %s, landmark = %s, lat = %s, lng = %s, is_active = %s
                    WHERE id = %s
                    """,
                    (name, name_hi, landmark, lat, lng, is_active, stop_id),
                )
                if cur.rowcount == 0:
                    return jsonify({"error": "Stop not found."}), 404
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "Another stop already uses that name."}), 409

    return jsonify(
        {
            "id": stop_id,
            "name": name,
            "name_hi": name_hi,
            "landmark": landmark,
            "lat": lat,
            "lng": lng,
            "is_active": is_active,
        }
    )