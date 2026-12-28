"""Payment QR settings and booking payment verification endpoints (one file = one job).

- GET   /api/v1/payment-settings               -> merchant UPI QR, UPI ID, payee name, and COD toggle
- PUT   /api/v1/admin/payment-settings         -> admin saves/updates UPI QR image, UPI ID, and COD toggle
- PATCH /api/v1/admin/bookings/<id>/payment    -> admin/conductor verifies UPI payment or marks COD collected
"""

from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

payments_bp = Blueprint("payments", __name__)
PAYMENT_STATUSES = ("paid", "pending_verification", "pay_on_bus", "refunded")
ALLOWED_QR_PREFIXES = (
    "data:image/png;base64,",
    "data:image/jpeg;base64,",
    "data:image/jpg;base64,",
    "data:image/webp;base64,",
)
MAX_QR_LEN = 450000
DEFAULT_NOTE = "Scan the UPI QR code to pay your ticket fare, then enter the 12-digit UTR / Transaction ID below."


def fetch_payment_settings(cur):
    cur.execute(
        """
        SELECT payee_name, upi_id, allow_cod, payment_note, qr_image_data, updated_at
        FROM payment_settings WHERE id = 1
        """
    )
    row = cur.fetchone()
    if not row:
        return {
            "payee_name": "TransitOS Smart Bus",
            "upi_id": None,
            "allow_cod": True,
            "payment_note": DEFAULT_NOTE,
            "qr_image_data": None,
            "has_qr_image": False,
            "updated_at": None,
        }
    row["allow_cod"] = bool(row["allow_cod"])
    row["has_qr_image"] = bool(row.get("qr_image_data"))
    if row.get("updated_at"):
        row["updated_at"] = row["updated_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
    return row


@payments_bp.get("/api/v1/payment-settings")
def get_payment_settings():
    with get_connection() as conn, conn.cursor() as cur:
        return jsonify(fetch_payment_settings(cur))


@payments_bp.put("/api/v1/admin/payment-settings")
def update_payment_settings():
    admin = get_current_user()
    if not admin:
        return jsonify({"error": "Sign in required."}), 401
    if admin["role"] != "admin":
        return jsonify({"error": "Only admins can update payment settings."}), 403

    body = request.get_json(silent=True) or {}
    payee_name = str(body.get("payee_name") or "TransitOS Smart Bus").strip()
    upi_id = str(body.get("upi_id") or "").strip() or None
    payment_note = str(body.get("payment_note") or DEFAULT_NOTE).strip()
    allow_cod = bool(body.get("allow_cod", True))

    if not payee_name or len(payee_name) > 120:
        return jsonify({"error": "payee_name is required (max 120 chars)."}), 400
    if upi_id and ("@" not in upi_id or len(upi_id) > 120):
        return jsonify({"error": "Please enter a valid UPI ID (e.g. name@upi)."}), 400
    if len(payment_note) > 255:
        return jsonify({"error": "payment_note must be max 255 chars."}), 400

    has_qr_field = "qr_image_data" in body
    qr_image_data = None
    if has_qr_field and body["qr_image_data"] is not None:
        qr_raw = str(body["qr_image_data"]).strip()
        if qr_raw:
            if not qr_raw.startswith(ALLOWED_QR_PREFIXES):
                return jsonify({"error": "QR image must be a PNG, JPG, or WebP image."}), 400
            if len(qr_raw) > MAX_QR_LEN:
                return jsonify({"error": "QR image is too large (max ~330 KB after resize)."}), 400
            qr_image_data = qr_raw

    with get_connection() as conn, conn.cursor() as cur:
        if has_qr_field:
            cur.execute(
                """
                INSERT INTO payment_settings (id, payee_name, upi_id, allow_cod, payment_note, qr_image_data, updated_by)
                VALUES (1, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    payee_name = VALUES(payee_name),
                    upi_id = VALUES(upi_id),
                    allow_cod = VALUES(allow_cod),
                    payment_note = VALUES(payment_note),
                    qr_image_data = VALUES(qr_image_data),
                    updated_by = VALUES(updated_by)
                """,
                (payee_name, upi_id, allow_cod, payment_note, qr_image_data, admin["id"]),
            )
        else:
            cur.execute(
                """
                INSERT INTO payment_settings (id, payee_name, upi_id, allow_cod, payment_note, updated_by)
                VALUES (1, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    payee_name = VALUES(payee_name),
                    upi_id = VALUES(upi_id),
                    allow_cod = VALUES(allow_cod),
                    payment_note = VALUES(payment_note),
                    updated_by = VALUES(updated_by)
                """,
                (payee_name, upi_id, allow_cod, payment_note, admin["id"]),
            )
        conn.commit()
        return jsonify(fetch_payment_settings(cur))


@payments_bp.patch("/api/v1/admin/bookings/<int:booking_id>/payment")
def update_booking_payment(booking_id):
    staff = get_current_user()
    if not staff:
        return jsonify({"error": "Sign in required."}), 401
    if staff["role"] not in ("admin", "conductor"):
        return jsonify({"error": "Only admin or conductor can update payment status."}), 403

    body = request.get_json(silent=True) or {}
    payment_status = str(body.get("payment_status") or "").strip().lower()
    if payment_status not in PAYMENT_STATUSES:
        return jsonify({"error": f"payment_status must be one of {PAYMENT_STATUSES}."}), 400

    ref = str(body.get("payment_reference") or "").strip() or None
    if ref and len(ref) > 80:
        return jsonify({"error": "payment_reference must be max 80 chars."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, payment_reference FROM bookings WHERE id = %s", (booking_id,))
        booking = cur.fetchone()
        if not booking:
            return jsonify({"error": "Booking not found."}), 404

        new_ref = ref if ref is not None else booking["payment_reference"]
        if payment_status == "paid":
            cur.execute(
                """
                UPDATE bookings
                SET payment_status = %s,
                    payment_reference = %s,
                    paid_at = COALESCE(paid_at, UTC_TIMESTAMP())
                WHERE id = %s
                """,
                (payment_status, new_ref, booking_id),
            )
        else:
            cur.execute(
                """
                UPDATE bookings
                SET payment_status = %s,
                    payment_reference = %s,
                    paid_at = NULL
                WHERE id = %s
                """,
                (payment_status, new_ref, booking_id),
            )
        conn.commit()

    return jsonify({"id": booking_id, "payment_status": payment_status, "payment_reference": new_ref})
