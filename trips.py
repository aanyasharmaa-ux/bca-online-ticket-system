"""Trip scheduling, live update/reassignment, and passenger search endpoints (one file = one job).

- GET   /api/v1/trips               -> list trips (optional: date, route_id, status, conductor_id)
- GET   /api/v1/trips/search        -> passenger search: from_stop_id, to_stop_id, date (+ filters)
- POST  /api/v1/trips               -> admin-only: schedule & assign a trip
- PUT   /api/v1/trips/<id>          -> admin-only: edit route, bus, conductor, driver, date, or time
- PATCH /api/v1/trips/<id>/status   -> admin/assigned staff: start, complete, cancel, or report delay
"""

from datetime import UTC, date, datetime

from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

trips_bp = Blueprint("trips", __name__)
VALID_STATUSES = ("scheduled", "running", "completed", "cancelled")


def format_utc(value):
    if value is None:
        return None
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc_datetime(raw):
    text = str(raw or "").strip()
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def parse_optional_id(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError
    return int(value)


def validate_trip_refs(cur, route_id, bus_id, driver_id, conductor_id):
    cur.execute("SELECT is_active FROM routes WHERE id = %s", (route_id,))
    route = cur.fetchone()
    if not route or not route["is_active"]:
        return jsonify({"error": "Active route not found."}), 404

    cur.execute("SELECT status FROM buses WHERE id = %s", (bus_id,))
    bus = cur.fetchone()
    if not bus:
        return jsonify({"error": "Bus not found."}), 404
    if bus["status"] != "active":
        return jsonify({"error": "Only active buses can be scheduled."}), 409

    for user_id, needed_role in ((driver_id, "driver"), (conductor_id, "conductor")):
        if user_id is None:
            continue
        cur.execute("SELECT role FROM users WHERE id = %s", (user_id,))
        staff = cur.fetchone()
        if not staff:
            return jsonify({"error": f"{needed_role.capitalize()} not found."}), 404
        if staff["role"] != needed_role:
            return jsonify({"error": f"Selected user is not a {needed_role}."}), 400
    return None


@trips_bp.get("/api/v1/trips")
def list_trips():
    where = []
    params = []

    raw_date = request.args.get("date", "").strip()
    if raw_date:
        try:
            where.append("t.trip_date = %s")
            params.append(date.fromisoformat(raw_date))
        except ValueError:
            return jsonify({"error": "date must be YYYY-MM-DD."}), 400

    raw_from = request.args.get("date_from", "").strip()
    if raw_from:
        try:
            where.append("t.trip_date >= %s")
            params.append(date.fromisoformat(raw_from))
        except ValueError:
            return jsonify({"error": "date_from must be YYYY-MM-DD."}), 400

    route_id = request.args.get("route_id", "").strip()
    if route_id.isdigit():
        where.append("t.route_id = %s")
        params.append(int(route_id))

    conductor_id = request.args.get("conductor_id", "").strip()
    if conductor_id.isdigit():
        where.append("t.conductor_id = %s")
        params.append(int(conductor_id))

    status = request.args.get("status", "").strip().lower()
    if status:
        if status not in VALID_STATUSES:
            return jsonify({"error": f"status must be one of {VALID_STATUSES}."}), 400
        where.append("t.status = %s")
        params.append(status)

    order_sql = "t.departure_time ASC, t.id ASC"
    if raw_from and not raw_date:
        order_sql = "t.trip_date ASC, t.departure_time ASC, t.id DESC"
    elif not raw_date:
        order_sql = "t.trip_date DESC, t.departure_time DESC, t.id DESC"

    sql = f"""
        SELECT t.id, t.route_id, r.route_no, r.name AS route_name,
               t.bus_id, b.registration_no, b.name AS bus_name, b.bus_type, b.has_ac,
               t.driver_id, d.full_name AS driver_name,
               t.conductor_id, c.full_name AS conductor_name,
               t.trip_date, t.departure_time, t.status, t.delay_min, t.delay_reason
        FROM trips t
        JOIN routes r ON r.id = t.route_id
        JOIN buses b ON b.id = t.bus_id
        LEFT JOIN users d ON d.id = t.driver_id
        LEFT JOIN users c ON c.id = t.conductor_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += f" ORDER BY {order_sql}"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    for row in rows:
        row["trip_date"] = row["trip_date"].isoformat()
        row["departure_time"] = format_utc(row["departure_time"])
        row["has_ac"] = bool(row["has_ac"])
    return jsonify({"items": rows})


@trips_bp.get("/api/v1/trips/search")
def search_trips():
    try:
        from_stop_id = int(request.args["from_stop_id"])
        to_stop_id = int(request.args["to_stop_id"])
    except (KeyError, ValueError):
        return jsonify({"error": "from_stop_id and to_stop_id are required integers."}), 400
    if from_stop_id == to_stop_id:
        return jsonify({"error": "Origin and destination stops must be different."}), 400

    raw_date = request.args.get("date", "").strip()
    try:
        travel_date = date.fromisoformat(raw_date) if raw_date else date.today()
    except ValueError:
        return jsonify({"error": "date must be YYYY-MM-DD."}), 400

    # f.seq < t.seq ensures the bus actually goes FROM origin TO destination in that direction.
    where = [
        "f.seq < t.seq",
        "tr.trip_date = %s",
        "tr.status IN ('scheduled', 'running')",
        "r.is_active = TRUE",
    ]
    params = [from_stop_id, to_stop_id, travel_date]

    has_ac = request.args.get("has_ac", "").strip().lower()
    if has_ac in ("true", "false"):
        where.append("b.has_ac = %s")
        params.append(has_ac == "true")

    bus_type = request.args.get("bus_type", "").strip().lower()
    if bus_type:
        where.append("b.bus_type = %s")
        params.append(bus_type)

    sort_by = request.args.get("sort", "time").strip().lower()
    order_sql = "fare_paise ASC, tr.departure_time ASC" if sort_by == "fare" else "tr.departure_time ASC"

    sql = f"""
        SELECT tr.id AS trip_id, r.id AS route_id, r.route_no, r.name AS route_name,
               b.id AS bus_id, b.name AS bus_name, b.registration_no,
               b.bus_type, b.seat_type, b.has_ac, b.has_wifi, b.has_charging, b.total_seats,
               tr.trip_date, tr.departure_time, tr.status, tr.delay_min,
               f.seq AS from_seq, t.seq AS to_seq,
               (t.minutes_from_origin - f.minutes_from_origin) AS travel_minutes,
               GREATEST(r.min_fare_paise, t.fare_from_origin_paise - f.fare_from_origin_paise) AS fare_paise
        FROM trips tr
        JOIN routes r ON r.id = tr.route_id
        JOIN buses b ON b.id = tr.bus_id
        JOIN route_stops f ON f.route_id = r.id AND f.stop_id = %s
        JOIN route_stops t ON t.route_id = r.id AND t.stop_id = %s
        WHERE {" AND ".join(where)}
        ORDER BY {order_sql}
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    for row in rows:
        row["trip_date"] = row["trip_date"].isoformat()
        row["departure_time"] = format_utc(row["departure_time"])
        for col in ("has_ac", "has_wifi", "has_charging"):
            row[col] = bool(row[col])
    return jsonify({"items": rows})


@trips_bp.post("/api/v1/trips")
def create_trip():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] != "admin":
        return jsonify({"error": "Only admins can schedule trips."}), 403

    body = request.get_json(silent=True) or {}
    try:
        route_id = parse_optional_id(body["route_id"])
        bus_id = parse_optional_id(body["bus_id"])
        if route_id is None or bus_id is None:
            raise ValueError
        trip_date = date.fromisoformat(str(body["trip_date"]))
        departure_time = parse_utc_datetime(body["departure_time"])
        driver_id = parse_optional_id(body.get("driver_id"))
        conductor_id = parse_optional_id(body.get("conductor_id"))
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "Valid route_id, bus_id, trip_date (YYYY-MM-DD), and departure_time (ISO UTC) are required."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        err = validate_trip_refs(cur, route_id, bus_id, driver_id, conductor_id)
        if err:
            return err

        cur.execute(
            """
            INSERT INTO trips (route_id, bus_id, driver_id, conductor_id, trip_date, departure_time)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (route_id, bus_id, driver_id, conductor_id, trip_date, departure_time),
        )
        trip_id = cur.lastrowid
        conn.commit()

    return (
        jsonify(
            {
                "id": trip_id,
                "route_id": route_id,
                "bus_id": bus_id,
                "driver_id": driver_id,
                "conductor_id": conductor_id,
                "trip_date": trip_date.isoformat(),
                "departure_time": format_utc(departure_time),
                "status": "scheduled",
            }
        ),
        201,
    )


@trips_bp.put("/api/v1/trips/<int:trip_id>")
def update_trip(trip_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] != "admin":
        return jsonify({"error": "Only admins can update trips."}), 403

    body = request.get_json(silent=True) or {}
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, route_id, bus_id, driver_id, conductor_id, trip_date, departure_time, status FROM trips WHERE id = %s",
            (trip_id,),
        )
        trip = cur.fetchone()
        if not trip:
            return jsonify({"error": "Trip not found."}), 404

        try:
            route_id = parse_optional_id(body.get("route_id", trip["route_id"]))
            bus_id = parse_optional_id(body.get("bus_id", trip["bus_id"]))
            if route_id is None or bus_id is None:
                raise ValueError
            driver_id = parse_optional_id(body["driver_id"]) if "driver_id" in body else trip["driver_id"]
            conductor_id = parse_optional_id(body["conductor_id"]) if "conductor_id" in body else trip["conductor_id"]
            trip_date = date.fromisoformat(str(body["trip_date"])) if "trip_date" in body else trip["trip_date"]
            departure_time = parse_utc_datetime(body["departure_time"]) if "departure_time" in body else trip["departure_time"]
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid trip fields. Use YYYY-MM-DD for date and ISO UTC for departure_time."}), 400

        err = validate_trip_refs(cur, route_id, bus_id, driver_id, conductor_id)
        if err:
            return err

        cur.execute(
            """
            UPDATE trips
            SET route_id = %s, bus_id = %s, driver_id = %s, conductor_id = %s, trip_date = %s, departure_time = %s
            WHERE id = %s
            """,
            (route_id, bus_id, driver_id, conductor_id, trip_date, departure_time, trip_id),
        )
        conn.commit()

    return jsonify(
        {
            "id": trip_id,
            "route_id": route_id,
            "bus_id": bus_id,
            "driver_id": driver_id,
            "conductor_id": conductor_id,
            "trip_date": trip_date.isoformat(),
            "departure_time": format_utc(departure_time),
            "status": trip["status"],
        }
    )


@trips_bp.patch("/api/v1/trips/<int:trip_id>/status")
def update_trip_status(trip_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] not in ("admin", "driver", "conductor"):
        return jsonify({"error": "Not allowed."}), 403

    body = request.get_json(silent=True) or {}
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT status, driver_id, conductor_id, delay_min, delay_reason FROM trips WHERE id = %s", (trip_id,))
        trip = cur.fetchone()
        if not trip:
            return jsonify({"error": "Trip not found."}), 404
        if user["role"] != "admin" and user["id"] not in (trip["driver_id"], trip["conductor_id"]):
            return jsonify({"error": "You are not assigned to this trip."}), 403

        new_status = str(body.get("status") or trip["status"]).strip().lower()
        if new_status not in VALID_STATUSES:
            return jsonify({"error": f"status must be one of {VALID_STATUSES}."}), 400
        if new_status == "cancelled" and user["role"] != "admin":
            return jsonify({"error": "Only admins can cancel a trip."}), 403

        try:
            delay_min = int(body.get("delay_min", trip["delay_min"]))
        except (TypeError, ValueError):
            return jsonify({"error": "delay_min must be a whole number."}), 400
        if not (0 <= delay_min <= 240):
            return jsonify({"error": "delay_min must be 0..240."}), 400
        delay_reason = str(body["delay_reason"]).strip() if "delay_reason" in body and body["delay_reason"] else trip["delay_reason"]

        cur.execute(
            "UPDATE trips SET status = %s, delay_min = %s, delay_reason = %s WHERE id = %s",
            (new_status, delay_min, delay_reason, trip_id),
        )
        conn.commit()
    return jsonify({"id": trip_id, "status": new_status, "delay_min": delay_min, "delay_reason": delay_reason})