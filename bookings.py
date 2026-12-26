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
WOMEN_SEAT_COUNT = 4  # first 4 seats reserved for women when bus.has_women_seats is TRUE


def sign_booking_qr(booking_id, booking_code):
    secret = (os.environ.get("QR_SECRET") or os.environ["SECRET_KEY"]).encode()
    msg = f"ST1|B|{booking_id}|{booking_code}".encode()
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()[:16]
    return f"ST1|B|{booking_id}|{booking_code}|{sig}"


def get_trip_and_fare(cur, trip_id, from_seq, to_seq):
    cur.execute(
        """
        SELECT tr.id, tr.status, tr.route_id, b.total_seats, b.has_women_seats, r.min_fare_paise,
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
    return jsonify({"trip_id": trip_id, "fare_paise": fare_paise, "seats": seats})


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

    name = str(body.get("passenger_name") or user["full_name"]).strip()
    gender = str(body.get("passenger_gender") or "").strip().lower() or None
    req_id = str(body.get("request_id") or "").strip() or None
    if from_seq < 1 or to_seq <= from_seq:
        return jsonify({"error": "to_seq must be greater than from_seq."}), 400
    if not name or len(name) > 100:
        return jsonify({"error": "passenger_name is required (max 100 chars)."}), 400
    if gender and gender not in GENDERS:
        return jsonify({"error": f"passenger_gender must be one of {GENDERS}."}), 400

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
            if trip["has_women_seats"] and seat_no <= WOMEN_SEAT_COUNT and gender != "female":
                return jsonify({"error": f"Seats 1-{WOMEN_SEAT_COUNT} are reserved for female passengers."}), 400

        code = f"ST-{secrets.token_hex(4).upper()}"
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO bookings
                        (booking_code, trip_id, user_id, seat_no, passenger_name,
                         passenger_gender, from_seq, to_seq, fare_paise, request_id)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (code, trip_id, user["id"], seat_no, name, gender, from_seq, to_seq, fare_paise, req_id),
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

    return jsonify({"id": booking_id, "booking_code": code, "trip_id": trip_id, "seat_no": seat_no, "fare_paise": fare_paise, "status": "confirmed"}), 201


@bookings_bp.get("/api/v1/bookings")
def list_bookings():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    with get_connection() as conn:
        with conn.cursor() as cur:
            if user["role"] == "admin":
                cur.execute("SELECT * FROM bookings ORDER BY id DESC")
            else:
                cur.execute("SELECT * FROM bookings WHERE user_id = %s ORDER BY id DESC", (user["id"],))
            rows = cur.fetchall()
    for r in rows:
        r["created_at"] = r["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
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
            cur.execute("UPDATE bookings SET status = 'cancelled' WHERE id = %s", (booking_id,))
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