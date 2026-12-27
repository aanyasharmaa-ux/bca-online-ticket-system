"""Live bus GPS tracking, traffic/line-clear status, and route progress endpoints (one file = one job).

- GET  /api/v1/trips/<id>/live          -> live bus GPS, route stops, traffic status, and next-stop ETA
- POST /api/v1/trips/<id>/location      -> driver, conductor, or admin updates live GPS and traffic status
- POST /api/v1/trips/<id>/simulate-step -> admin/staff moves the bus to the next stop for live testing/demo
"""

from datetime import UTC, datetime

from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

live_map_bp = Blueprint("live_map", __name__)
TRAFFIC_STATES = ("clear", "moderate", "heavy")
TRAFFIC_NOTES = {
    "clear": "Line Clear — Normal Traffic",
    "moderate": "Slow Moving — Moderate Traffic",
    "heavy": "Heavy Traffic / Road Delay",
}


def format_utc(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


def load_trip_live_state(cur, trip_id):
    cur.execute(
        """
        SELECT t.id, t.route_id, r.route_no, r.name AS route_name,
               b.registration_no, b.name AS bus_name,
               t.driver_id, t.conductor_id, c.full_name AS conductor_name,
               t.trip_date, t.departure_time, t.status, t.delay_min, t.delay_reason
        FROM trips t
        JOIN routes r ON r.id = t.route_id
        JOIN buses b ON b.id = t.bus_id
        LEFT JOIN users c ON c.id = t.conductor_id
        WHERE t.id = %s
        """,
        (trip_id,),
    )
    trip = cur.fetchone()
    if not trip:
        return None

    cur.execute(
        """
        SELECT rs.seq, rs.stop_id, s.name, s.landmark, s.lat, s.lng,
               rs.minutes_from_origin, rs.distance_km
        FROM route_stops rs
        JOIN stops s ON s.id = rs.stop_id
        WHERE rs.route_id = %s
        ORDER BY rs.seq
        """,
        (trip["route_id"],),
    )
    stops = cur.fetchall()
    for stop in stops:
        stop["lat"] = float(stop["lat"])
        stop["lng"] = float(stop["lng"])
        stop["distance_km"] = float(stop["distance_km"])

    cur.execute(
        """
        SELECT lat, lng, speed_kmh, traffic_status, traffic_note, current_stop_seq, updated_at
        FROM trip_locations
        WHERE trip_id = %s
        """,
        (trip_id,),
    )
    loc = cur.fetchone()

    first_stop = stops[0] if stops else {"lat": 31.1048, "lng": 77.1734, "seq": 1, "minutes_from_origin": 0, "name": "Start"}
    if loc:
        seq = max(1, min(loc["current_stop_seq"], len(stops) or 1))
        traffic = loc["traffic_status"]
        live_info = {
            "lat": float(loc["lat"]),
            "lng": float(loc["lng"]),
            "speed_kmh": int(loc["speed_kmh"]),
            "traffic_status": traffic,
            "traffic_note": loc["traffic_note"] or TRAFFIC_NOTES[traffic],
            "current_stop_seq": seq,
            "has_live_ping": True,
            "updated_at": format_utc(loc["updated_at"]),
        }
    else:
        traffic = "heavy" if trip["delay_min"] >= 25 else "moderate" if trip["delay_min"] >= 10 else "clear"
        live_info = {
            "lat": first_stop["lat"],
            "lng": first_stop["lng"],
            "speed_kmh": 0 if trip["status"] == "scheduled" else 34,
            "traffic_status": traffic,
            "traffic_note": trip["delay_reason"] or TRAFFIC_NOTES[traffic],
            "current_stop_seq": 1,
            "has_live_ping": False,
            "updated_at": format_utc(datetime.now(UTC).replace(tzinfo=None)),
        }

    current_stop = next((s for s in stops if s["seq"] == live_info["current_stop_seq"]), first_stop)
    next_stop = next((s for s in stops if s["seq"] > live_info["current_stop_seq"]), stops[-1] if stops else first_stop)
    live_info["current_stop_name"] = current_stop["name"]
    live_info["next_stop_name"] = next_stop["name"]
    live_info["eta_minutes"] = max(0, next_stop["minutes_from_origin"] - current_stop["minutes_from_origin"]) + int(trip["delay_min"] or 0)

    trip_out = {
        "id": trip["id"],
        "route_no": trip["route_no"],
        "route_name": trip["route_name"],
        "registration_no": trip["registration_no"],
        "bus_name": trip["bus_name"],
        "conductor_name": trip["conductor_name"],
        "trip_date": trip["trip_date"].isoformat(),
        "departure_time": format_utc(trip["departure_time"]),
        "status": trip["status"],
        "delay_min": int(trip["delay_min"] or 0),
        "delay_reason": trip["delay_reason"],
    }
    return {"trip": trip_out, "live": live_info, "stops": stops, "_driver_id": trip["driver_id"], "_conductor_id": trip["conductor_id"]}


@live_map_bp.get("/api/v1/trips/<int:trip_id>/live")
def get_live_trip(trip_id):
    with get_connection() as conn, conn.cursor() as cur:
        data = load_trip_live_state(cur, trip_id)
    if not data:
        return jsonify({"error": "Trip not found."}), 404
    data.pop("_driver_id", None)
    data.pop("_conductor_id", None)
    return jsonify(data)


def can_update_trip(user, driver_id, conductor_id):
    if user["role"] == "admin":
        return True
    return user["role"] in ("driver", "conductor") and user["id"] in (driver_id, conductor_id)


@live_map_bp.post("/api/v1/trips/<int:trip_id>/location")
def update_trip_location(trip_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    body = request.get_json(silent=True) or {}
    traffic_status = str(body.get("traffic_status") or "clear").strip().lower()
    if traffic_status not in TRAFFIC_STATES:
        return jsonify({"error": f"traffic_status must be one of {TRAFFIC_STATES}."}), 400
    traffic_note = str(body.get("traffic_note") or "").strip() or TRAFFIC_NOTES[traffic_status]
    if len(traffic_note) > 150:
        return jsonify({"error": "traffic_note max 150 characters."}), 400

    try:
        lat = float(body["lat"])
        lng = float(body["lng"])
        speed_kmh = int(body.get("speed_kmh", 35))
        stop_seq = int(body.get("current_stop_seq", 1))
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid numeric lat, lng, speed_kmh, and current_stop_seq are required."}), 400
    if not (-90 <= lat <= 90 and -180 <= lng <= 180) or not (0 <= speed_kmh <= 140) or stop_seq < 1:
        return jsonify({"error": "Coordinates, speed (0-140), or stop sequence out of range."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT driver_id, conductor_id FROM trips WHERE id = %s", (trip_id,))
        trip = cur.fetchone()
        if not trip:
            return jsonify({"error": "Trip not found."}), 404
        if not can_update_trip(user, trip["driver_id"], trip["conductor_id"]):
            return jsonify({"error": "Only Admin or assigned Driver/Conductor can update live GPS."}), 403

        cur.execute(
            """
            INSERT INTO trip_locations (trip_id, lat, lng, speed_kmh, traffic_status, traffic_note, current_stop_seq, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                lat = VALUES(lat),
                lng = VALUES(lng),
                speed_kmh = VALUES(speed_kmh),
                traffic_status = VALUES(traffic_status),
                traffic_note = VALUES(traffic_note),
                current_stop_seq = VALUES(current_stop_seq),
                updated_by = VALUES(updated_by)
            """,
            (trip_id, lat, lng, speed_kmh, traffic_status, traffic_note, stop_seq, user["id"]),
        )
        conn.commit()
        state = load_trip_live_state(cur, trip_id)

    state.pop("_driver_id", None)
    state.pop("_conductor_id", None)
    return jsonify(state)


@live_map_bp.post("/api/v1/trips/<int:trip_id>/simulate-step")
def simulate_trip_step(trip_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    body = request.get_json(silent=True) or {}
    traffic_status = str(body.get("traffic_status") or "").strip().lower() or None
    if traffic_status and traffic_status not in TRAFFIC_STATES:
        return jsonify({"error": f"traffic_status must be one of {TRAFFIC_STATES}."}), 400
    traffic_note = str(body.get("traffic_note") or "").strip() or None

    with get_connection() as conn, conn.cursor() as cur:
        state = load_trip_live_state(cur, trip_id)
        if not state:
            return jsonify({"error": "Trip not found."}), 404
        if not can_update_trip(user, state["_driver_id"], state["_conductor_id"]):
            return jsonify({"error": "Only Admin or assigned staff can update bus position."}), 403

        stops = state["stops"]
        if not stops:
            return jsonify({"error": "Route has no stops."}), 400

        cur_seq = state["live"]["current_stop_seq"]
        next_seq = 1 if (not state["live"]["has_live_ping"] and cur_seq == 1 and body.get("stay")) else (cur_seq + 1 if cur_seq < len(stops) else 1)
        if body.get("stay"):
            next_seq = cur_seq
        target = next((s for s in stops if s["seq"] == next_seq), stops[0])
        chosen_traffic = traffic_status or state["live"]["traffic_status"]
        chosen_note = traffic_note or TRAFFIC_NOTES[chosen_traffic]
        speed_map = {"clear": 42, "moderate": 24, "heavy": 10}
        speed_kmh = speed_map[chosen_traffic]

        cur.execute(
            """
            INSERT INTO trip_locations (trip_id, lat, lng, speed_kmh, traffic_status, traffic_note, current_stop_seq, updated_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
                lat = VALUES(lat),
                lng = VALUES(lng),
                speed_kmh = VALUES(speed_kmh),
                traffic_status = VALUES(traffic_status),
                traffic_note = VALUES(traffic_note),
                current_stop_seq = VALUES(current_stop_seq),
                updated_by = VALUES(updated_by)
            """,
            (trip_id, target["lat"], target["lng"], speed_kmh, chosen_traffic, chosen_note, next_seq, user["id"]),
        )
        conn.commit()
        updated = load_trip_live_state(cur, trip_id)

    updated.pop("_driver_id", None)
    updated.pop("_conductor_id", None)
    return jsonify(updated)
