"""Conductor & Admin QR verification for TransitOS Bus Passes and Tickets (one file = one job).

- POST /api/v1/qr/verify -> checks ST1|P|... (Bus Pass) or ST1|B|... (Booking Ticket) HMAC & live DB status.
"""

import hashlib
import hmac
import os
from datetime import date, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

qr_verify_bp = Blueprint("qr_verify", __name__)
IST = timezone(timedelta(hours=5, minutes=30))
STAFF_ROLES = ("admin", "conductor", "driver")


def make_qr_sig(payload_text):
    secret = (os.environ.get("QR_SECRET") or os.environ["SECRET_KEY"]).encode()
    return hmac.new(secret, payload_text.encode(), hashlib.sha256).hexdigest()[:16]


def fetch_pass_result(row, today):
    if not row:
        return jsonify({"valid": False, "error": "Bus pass not found."}), 404
    if row["status"] != "active":
        return jsonify({"valid": False, "error": "Bus pass has been revoked."}), 409
    if not (row["valid_from"] <= today <= row["valid_to"]):
        return jsonify({"valid": False, "error": "Bus pass validity period has expired."}), 409

    return jsonify(
        {
            "valid": True,
            "kind": "pass",
            "pass_id": row["id"],
            "pass_code": row["pass_code"],
            "pass_type": row["pass_type"],
            "holder_category": row.get("holder_category") or "general",
            "concession_percent": float(row.get("concession_percent") or 0),
            "holder_name": row["full_name"],
            "route_no": row["route_no"],
            "valid_to": row["valid_to"].isoformat(),
            "message": "Valid Bus Pass",
        }
    )


def verify_pass_qr(parts):
    if len(parts) != 5:
        return jsonify({"valid": False, "error": "Invalid pass QR format."}), 400
    try:
        pass_id = int(parts[2])
        qr_date = date.fromisoformat(parts[3])
    except ValueError:
        return jsonify({"valid": False, "error": "Invalid pass ID or date in QR."}), 400

    expected_sig = make_qr_sig(f"ST1|P|{pass_id}|{parts[3]}")
    if not hmac.compare_digest(expected_sig, parts[4]):
        return jsonify({"valid": False, "error": "Invalid or forged pass QR signature."}), 400

    today = datetime.now(IST).date()
    if qr_date != today:
        return jsonify({"valid": False, "error": f"Pass QR expired (for {parts[3]}, today is {today.isoformat()})."}), 409

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bp.id, bp.pass_code, bp.pass_type, bp.holder_category, bp.concession_percent,
                   bp.valid_from, bp.valid_to, bp.status,
                   u.full_name, u.email, r.route_no, r.name AS route_name
            FROM bus_passes bp
            JOIN users u ON u.id = bp.user_id
            LEFT JOIN routes r ON r.id = bp.route_id
            WHERE bp.id = %s
            """,
            (pass_id,),
        )
        row = cur.fetchone()
    return fetch_pass_result(row, today)


def verify_pass_token_or_code(qr_text):
    today = datetime.now(IST).date()
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bp.id, bp.pass_code, bp.pass_type, bp.holder_category, bp.concession_percent,
                   bp.valid_from, bp.valid_to, bp.status,
                   u.full_name, u.email, r.route_no, r.name AS route_name
            FROM bus_passes bp
            JOIN users u ON u.id = bp.user_id
            LEFT JOIN routes r ON r.id = bp.route_id
            WHERE bp.qr_token = %s OR bp.pass_code = %s OR bp.hrtc_qr_key = %s
            LIMIT 1
            """,
            (qr_text, qr_text, qr_text),
        )
        row = cur.fetchone()
    if not row:
        return jsonify({"valid": False, "error": "Unrecognized or invalid Bus Pass / Ticket QR."}), 404
    return fetch_pass_result(row, today)


def verify_booking_qr(parts):
    if len(parts) != 5:
        return jsonify({"valid": False, "error": "Invalid ticket QR format."}), 400
    try:
        booking_id = int(parts[2])
    except ValueError:
        return jsonify({"valid": False, "error": "Invalid booking ID in QR."}), 400

    booking_code = parts[3]
    expected_sig = make_qr_sig(f"ST1|B|{booking_id}|{booking_code}")
    if not hmac.compare_digest(expected_sig, parts[4]):
        return jsonify({"valid": False, "error": "Invalid or forged ticket QR signature."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bk.id, bk.booking_code, bk.trip_id, bk.seat_no, bk.passenger_name,
                   bk.status, bk.fare_paise, tr.trip_date, r.route_no,
                   fs.name AS from_stop, ts.name AS to_stop
            FROM bookings bk
            JOIN trips tr ON tr.id = bk.trip_id
            JOIN routes r ON r.id = tr.route_id
            JOIN route_stops frs ON frs.route_id = r.id AND frs.seq = bk.from_seq
            JOIN stops fs ON fs.id = frs.stop_id
            JOIN route_stops trs ON trs.route_id = r.id AND trs.seq = bk.to_seq
            JOIN stops ts ON ts.id = trs.stop_id
            WHERE bk.id = %s AND bk.booking_code = %s
            """,
            (booking_id, booking_code),
        )
        row = cur.fetchone()

    if not row:
        return jsonify({"valid": False, "error": "Ticket not found."}), 404
    if row["status"] not in ("confirmed", "boarded"):
        return jsonify({"valid": False, "error": f"Ticket status is '{row['status']}'."}), 409

    return jsonify(
        {
            "valid": True,
            "kind": "booking",
            "booking_id": row["id"],
            "booking_code": row["booking_code"],
            "trip_id": row["trip_id"],
            "route_no": row["route_no"],
            "seat_no": row["seat_no"],
            "passenger_name": row["passenger_name"],
            "from_stop": row["from_stop"],
            "to_stop": row["to_stop"],
            "trip_date": row["trip_date"].isoformat(),
            "status": row["status"],
            "message": "Valid Ticket",
        }
    )


@qr_verify_bp.post("/api/v1/qr/verify")
def verify_qr():
    user = get_current_user()
    if not user:
        return jsonify({"valid": False, "error": "Sign in required."}), 401
    if user["role"] not in STAFF_ROLES:
        return jsonify({"valid": False, "error": "Only conductor, driver, or admin can verify QR codes."}), 403

    body = request.get_json(silent=True) or {}
    qr_text = str(body.get("qr_text") or "").strip()
    if not qr_text:
        return jsonify({"valid": False, "error": "qr_text is required."}), 400

    parts = qr_text.split("|")
    if len(parts) == 5 and parts[0] == "ST1" and parts[1] == "P":
        return verify_pass_qr(parts)
    if len(parts) == 5 and parts[0] == "ST1" and parts[1] == "B":
        return verify_booking_qr(parts)
    return verify_pass_token_or_code(qr_text)
