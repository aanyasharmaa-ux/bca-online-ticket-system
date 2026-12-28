"""Booking, seat map, cancel, and QR ticket endpoints (one file = one job).

- GET  /api/v1/trips/<id>/seats     -> live seat map (available vs occupied for from_seq..to_seq)
- POST /api/v1/bookings             -> book a seat inside a DB transaction (blocks double-booking)
- GET  /api/v1/bookings             -> my bookings (admin sees all)
- POST /api/v1/bookings/<id>/cancel -> cancel & free seat_legs
- GET  /api/v1/bookings/<id>/qr     -> signed QR ticket text
"""

import hashlib
import hmac
import os
import secrets
import pymysql
from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

bookings_bp = Blueprint("bookings", __name__)
GENDERS = ("female", "male", "other")
PAYMENT_METHODS = ("upi_qr", "cash_on_bus")
WOMEN_SEAT_COUNT = 4  # first 4 seats reserved for women when bus.has_women_seats is TRUE


def sign_booking_qr(booking_id, booking_code):
    secret = (os.environ.get("QR_SECRET") or os.environ["SECRET_KEY"]).encode()
    msg = f"ST1|B|{booking_id}|{booking_code}".encode()
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()[:16]
    return f"ST1|B|{booking_id}|{booking_code}|{sig}"


def get_trip_and_fare(cur, trip_id, from_seq, to_seq):
    cur.execute(
        """
        SELECT tr.id, tr.status, tr.route_id, b.name AS bus_name, b.registration_no,
               b.bus_type, b.seat_type, b.total_seats, b.has_women_seats, r.min_fare_paise,
               f.fare_from_origin_paise AS from_fare, t.fare_from_origin_paise AS to_fare
        FROM trips tr
        JOIN buses b ON b.id = tr.bus_id
        JOIN routes r ON r.id = tr.route_id
        JOIN route_stops f ON f.route_id = r.id AND f.seq = %s
        JOIN route_stops t ON t.route_id = r.id AND t.seq = %s
        WHERE tr.id = %s
        """,
        (from_seq, to_seq, trip_id),
    )
    row = cur.fetchone()
    if not row:
        return None, None
    fare_paise = max(row["min_fare_paise"], row["to_fare"] - row["from_fare"])
    return row, fare_paise


def validate_booking_details(body, user):
    name = str(body.get("passenger_name") or user["full_name"]).strip()
    mobile = str(body.get("passenger_mobile") or "").strip() or None
    email = str(body.get("passenger_email") or user.get("email") or "").strip().lower() or None
    gender = str(body.get("passenger_gender") or "").strip().lower() or None
    note = str(body.get("boarding_note") or "").strip() or None
    method = str(body.get("payment_method") or "upi_qr").strip().lower()
    ref = str(body.get("payment_reference") or "").strip() or None

    raw_age = body.get("passenger_age")
    age = None
    if raw_age not in (None, ""):
        try:
            age = int(raw_age)
        except (TypeError, ValueError):
            return None, "passenger_age must be a whole number."
        if not (1 <= age <= 120):
            return None, "passenger_age must be between 1 and 120."

    if not name or len(name) > 100:
        return None, "passenger_name is required (max 100 chars)."
    if mobile and (len(mobile) < 7 or len(mobile) > 20):
        return None, "passenger_mobile must be 7 to 20 characters."
    if email and ("@" not in email or len(email) > 150):
        return None, "Please enter a valid passenger_email."
    if gender and gender not in GENDERS:
        return None, f"passenger_gender must be one of {GENDERS}."
    if note and len(note) > 160:
        return None, "boarding_note must be max 160 chars."
    if method not in PAYMENT_METHODS:
        return None, f"payment_method must be one of {PAYMENT_METHODS}."
    if ref and len(ref) > 80:
        return None, "payment_reference must be max 80 chars."
    if method == "upi_qr" and "payment_method" in body and (not ref or len(ref) < 4):
        return None, "Please enter your UPI Transaction / UTR Reference No. (min 4 chars)."

    return {
        "name": name,
        "mobile": mobile,
        "email": email,
        "age": age,
        "gender": gender,
        "note": note,
        "method": method,
        "ref": ref if method == "upi_qr" else (ref or "Cash to Conductor"),
    }, None


@bookings_bp.get("/api/v1/trips/<int:trip_id>/seats")
def get_seat_map(trip_id):
    try:
        from_seq = int(request.args["from_seq"])
        to_seq = int(request.args["to_seq"])
    except (KeyError, ValueError):
        return jsonify({"error": "from_seq and to_seq are required integers."}), 400
    if from_seq < 1 or to_seq <= from_seq:
        return jsonify({"error": "to_seq must be greater than from_seq."}), 400

    with get_connection() as conn:
        with conn.cursor() as cur:
            trip, fare_paise = get_trip_and_fare(cur, trip_id, from_seq, to_seq)
            if not trip:
                return jsonify({"error": "Trip or stop sequence not found."}), 404
            cur.execute(
                """
                SELECT DISTINCT seat_no FROM seat_legs
                WHERE trip_id = %s AND leg_no >= %s AND leg_no < %s
                """,
                (trip_id, from_seq, to_seq),
            )
            taken = {r["seat_no"] for r in cur.fetchall()}

    women_on = bool(trip["has_women_seats"])
    seats = [
        {
            "seat_no": n,
            "status": "occupied" if n in taken else "available",
            "women_only": women_on and n <= WOMEN_SEAT_COUNT,
        }
        for n in range(1, trip["total_seats"] + 1)
    ]
    return jsonify(
        {
            "trip_id": trip_id,
            "bus_name": trip["bus_name"],
            "registration_no": trip["registration_no"],
            "bus_type": trip["bus_type"],
            "seat_type": trip["seat_type"],
            "total_seats": trip["total_seats"],
            "fare_paise": fare_paise,
            "seats": seats,
        }
    )


@bookings_bp.post("/api/v1/bookings")
def create_booking():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    body = request.get_json(silent=True) or {}
    try:
        trip_id = int(body["trip_id"])
        seat_no = int(body["seat_no"])
        from_seq = int(body["from_seq"])
        to_seq = int(body["to_seq"])
    except (KeyError, TypeError, ValueError):
        return jsonify({"error": "trip_id, seat_no, from_seq, and to_seq are required."}), 400

    req_id = str(body.get("request_id") or "").strip() or None
    if from_seq < 1 or to_seq <= from_seq:
        return jsonify({"error": "to_seq must be greater than from_seq."}), 400

    details, err = validate_booking_details(body, user)
    if err:
        return jsonify({"error": err}), 400

    with get_connection() as conn:
        with conn.cursor() as cur:
            if req_id:
                cur.execute("SELECT * FROM bookings WHERE request_id = %s AND user_id = %s", (req_id, user["id"]))
                existing = cur.fetchone()
                if existing:
                    return jsonify(existing), 200

            trip, fare_paise = get_trip_and_fare(cur, trip_id, from_seq, to_seq)
            if not trip:
                return jsonify({"error": "Trip or stop sequence not found."}), 404
            if trip["status"] not in ("scheduled", "running"):
                return jsonify({"error": "Booking closed for this trip."}), 409
            if not (1 <= seat_no <= trip["total_seats"]):
                return jsonify({"error": f"seat_no must be 1..{trip['total_seats']}."}), 400
            if trip["has_women_seats"] and seat_no <= WOMEN_SEAT_COUNT and details["gender"] != "female":
                return jsonify({"error": f"Seats 1-{WOMEN_SEAT_COUNT} are reserved for female passengers."}), 400

            if details["method"] == "cash_on_bus":
                cur.execute("SELECT allow_cod FROM payment_settings WHERE id = 1")
                ps = cur.fetchone()
                if ps and not ps["allow_cod"]:
                    return jsonify({"error": "Pay on Bus (COD) is currently disabled by Admin."}), 400
                pay_status = "pay_on_bus"
            else:
                pay_status = "pending_verification"

        code = f"ST-{secrets.token_hex(4).upper()}"
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO bookings
                        (booking_code, trip_id, user_id, seat_no, passenger_name,
                         passenger_mobile, passenger_email, passenger_age, passenger_gender,
                         boarding_note, from_seq, to_seq, fare_paise,
                         payment_method, payment_status, payment_reference, request_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        code, trip_id, user["id"], seat_no, details["name"],
                        details["mobile"], details["email"], details["age"], details["gender"],
                        details["note"], from_seq, to_seq, fare_paise,
                        details["method"], pay_status, details["ref"], req_id,
                    ),
                )
                booking_id = cur.lastrowid
                for leg in range(from_seq, to_seq):
                    cur.execute(
                        "INSERT INTO seat_legs (trip_id, seat_no, leg_no, booking_id) VALUES (%s, %s, %s, %s)",
                        (trip_id, seat_no, leg, booking_id),
                    )
            conn.commit()
        except pymysql.err.IntegrityError:
            conn.rollback()
            return jsonify({"error": "That seat is already taken for part of this trip."}), 409

    return jsonify(
        {
            "id": booking_id,
            "booking_code": code,
            "trip_id": trip_id,
            "seat_no": seat_no,
            "passenger_name": details["name"],
            "passenger_mobile": details["mobile"],
            "passenger_email": details["email"],
            "passenger_age": details["age"],
            "boarding_note": details["note"],
            "fare_paise": fare_paise,
            "payment_method": details["method"],
            "payment_status": pay_status,
            "payment_reference": details["ref"],
            "status": "confirmed",
        }
    ), 201


@bookings_bp.get("/api/v1/bookings")
def list_bookings():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    where = "" if user["role"] == "admin" else "WHERE bk.user_id = %s"
    params = () if user["role"] == "admin" else (user["id"],)
    sql = f"""
        SELECT bk.*, r.route_no, bu.registration_no, tr.trip_date, tr.departure_time,
               fs.name AS from_stop, ts.name AS to_stop
        FROM bookings bk
        JOIN trips tr ON tr.id = bk.trip_id
        JOIN routes r ON r.id = tr.route_id
        JOIN buses bu ON bu.id = tr.bus_id
        JOIN route_stops frs ON frs.route_id = r.id AND frs.seq = bk.from_seq
        JOIN stops fs ON fs.id = frs.stop_id
        JOIN route_stops trs ON trs.route_id = r.id AND trs.seq = bk.to_seq
        JOIN stops ts ON ts.id = trs.stop_id
        {where}
        ORDER BY bk.id DESC
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
    for r in rows:
        r["trip_date"] = r["trip_date"].isoformat()
        r["departure_time"] = r["departure_time"].strftime("%Y-%m-%dT%H:%M:%SZ")
        r["created_at"] = r["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
        if r.get("paid_at"):
            r["paid_at"] = r["paid_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
    return jsonify({"items": rows})


@bookings_bp.post("/api/v1/bookings/<int:booking_id>/cancel")
def cancel_booking(booking_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, status FROM bookings WHERE id = %s", (booking_id,))
            booking = cur.fetchone()
            if not booking or (booking["user_id"] != user["id"] and user["role"] != "admin"):
                return jsonify({"error": "Booking not found."}), 404
            if booking["status"] != "confirmed":
                return jsonify({"error": "Only confirmed bookings can be cancelled."}), 409
            cur.execute(
                """
                UPDATE bookings
                SET status = 'cancelled',
                    payment_status = CASE WHEN payment_status = 'paid' THEN 'refunded' ELSE payment_status END
                WHERE id = %s
                """,
                (booking_id,),
            )
            cur.execute("DELETE FROM seat_legs WHERE booking_id = %s", (booking_id,))
        conn.commit()
    return jsonify({"id": booking_id, "status": "cancelled"})


@bookings_bp.get("/api/v1/bookings/<int:booking_id>/qr")
def get_booking_qr(booking_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, booking_code, status FROM bookings WHERE id = %s", (booking_id,))
            booking = cur.fetchone()
            if not booking or (booking["user_id"] != user["id"] and user["role"] != "admin"):
                return jsonify({"error": "Booking not found."}), 404
            if booking["status"] not in ("confirmed", "boarded"):
                return jsonify({"error": "Ticket QR is not active."}), 409
    return jsonify({"booking_code": booking["booking_code"], "qr_text": sign_booking_qr(booking["id"], booking["booking_code"])})