"""Bus pass applications, approvals, daily QR, and revoke endpoints (one file = one job).

- POST /api/v1/passes/applications             -> apply for monthly, quarterly, college_pass, himcard, or women_card
- GET  /api/v1/passes/applications             -> my applications (or admin all, ?status=)
- POST /api/v1/passes/applications/<id>/decide -> admin approve/reject in a DB transaction
- GET  /api/v1/passes                          -> my active/revoked passes (or admin all, ?status=)
- GET  /api/v1/passes/<id>/qr                  -> daily signed QR text for an active pass
- POST /api/v1/passes/<id>/revoke              -> admin-only: revoke an active pass
"""

import hashlib
import hmac
import os
import secrets
from datetime import UTC, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from app import get_connection, get_current_user

passes_bp = Blueprint("passes", __name__)
IST = timezone(timedelta(hours=5, minutes=30))
PASS_DAYS = {"monthly": 30, "quarterly": 90, "college_pass": 180, "himcard": 365, "women_card": 365}
HOLDER_CATEGORIES = ("general", "senior_citizen")
APP_STATUSES = ("pending", "approved", "rejected")
PASS_STATUSES = ("active", "revoked")


def default_concession_percent(pass_type, holder_category):
    if pass_type == "college_pass":
        return 100.00
    if pass_type == "women_card":
        return 50.00
    if pass_type == "himcard":
        return 50.00 if holder_category == "senior_citizen" else 30.00
    if holder_category == "senior_citizen":
        return 50.00
    if pass_type == "quarterly":
        return 25.00
    if pass_type == "monthly":
        return 20.00
    return 0.00


def require_admin():
    user = get_current_user()
    if not user:
        return None, (jsonify({"error": "Sign in required."}), 401)
    if user["role"] != "admin":
        return None, (jsonify({"error": "Only admins can manage passes."}), 403)
    return user, None


def format_utc(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else None


def sign_pass_qr(pass_id, today_str):
    secret = (os.environ.get("QR_SECRET") or os.environ["SECRET_KEY"]).encode()
    msg = f"ST1|P|{pass_id}|{today_str}".encode()
    sig = hmac.new(secret, msg, hashlib.sha256).hexdigest()[:16]
    return f"ST1|P|{pass_id}|{today_str}|{sig}"


@passes_bp.post("/api/v1/passes/applications")
def apply_for_pass():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    if user["role"] not in ("passenger", "student"):
        return jsonify({"error": "Only passengers or students can apply for passes."}), 403

    body = request.get_json(silent=True) or {}
    pass_type = str(body.get("pass_type") or "").strip().lower()
    if pass_type not in PASS_DAYS:
        return jsonify({"error": "pass_type must be monthly, quarterly, college_pass, himcard, or women_card."}), 400

    holder_category = str(body.get("holder_category") or "general").strip().lower()
    if holder_category not in HOLDER_CATEGORIES:
        return jsonify({"error": "holder_category must be general or senior_citizen."}), 400

    institution = str(body.get("institution") or "").strip() or None
    id_number = str(body.get("id_number") or "").strip() or None
    if pass_type == "college_pass" and (not institution or not id_number):
        return jsonify({"error": "institution and id_number are required for college_pass."}), 400
    if (institution and len(institution) > 150) or (id_number and len(id_number) > 50):
        return jsonify({"error": "institution max 150 chars, id_number max 50 chars."}), 400

    raw_route = body.get("route_id")
    try:
        route_id = int(raw_route) if raw_route not in (None, "") and not isinstance(raw_route, bool) else None
    except (TypeError, ValueError):
        return jsonify({"error": "route_id must be a whole number."}), 400
    if isinstance(raw_route, bool):
        return jsonify({"error": "route_id must be a whole number."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        if route_id is not None:
            cur.execute("SELECT id FROM routes WHERE id = %s AND is_active = TRUE", (route_id,))
            if not cur.fetchone():
                return jsonify({"error": "Route not found."}), 404
        cur.execute(
            """
            INSERT INTO pass_applications (user_id, pass_type, holder_category, route_id, institution, id_number)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (user["id"], pass_type, holder_category, route_id, institution, id_number),
        )
        application_id = cur.lastrowid
        conn.commit()
    return jsonify(
        {"id": application_id, "pass_type": pass_type, "holder_category": holder_category, "route_id": route_id, "status": "pending"}
    ), 201


@passes_bp.get("/api/v1/passes/applications")
def list_applications():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    where, params = [], []
    if user["role"] != "admin":
        where.append("pa.user_id = %s")
        params.append(user["id"])

    status = request.args.get("status", "").strip().lower()
    if status:
        if status not in APP_STATUSES:
            return jsonify({"error": "status must be pending, approved, or rejected."}), 400
        where.append("pa.status = %s")
        params.append(status)

    sql = """
        SELECT pa.id, pa.user_id, u.full_name, u.email, pa.pass_type, pa.holder_category,
               pa.route_id, r.route_no, r.name AS route_name, pa.institution, pa.id_number,
               pa.status, pa.admin_note, pa.reviewed_by, pa.reviewed_at, pa.created_at
        FROM pass_applications pa
        JOIN users u ON u.id = pa.user_id
        LEFT JOIN routes r ON r.id = pa.route_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY pa.id DESC"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
    for row in rows:
        row["reviewed_at"] = format_utc(row["reviewed_at"])
        row["created_at"] = format_utc(row["created_at"])
    return jsonify({"applications": rows})


@passes_bp.post("/api/v1/passes/applications/<int:application_id>/decide")
def decide_application(application_id):
    admin, err = require_admin()
    if err:
        return err

    body = request.get_json(silent=True) or {}
    action = str(body.get("action") or "").strip().lower()
    if action not in ("approve", "reject"):
        return jsonify({"error": "action must be approve or reject."}), 400
    admin_note = str(body.get("admin_note") or "").strip() or None
    if admin_note and len(admin_note) > 200:
        return jsonify({"error": "admin_note max 200 characters."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT id, user_id, pass_type, holder_category, route_id, status FROM pass_applications WHERE id = %s FOR UPDATE",
            (application_id,),
        )
        application = cur.fetchone()
        if not application:
            return jsonify({"error": "Application not found."}), 404
        if application["status"] != "pending":
            return jsonify({"error": "Application is already decided."}), 409

        new_status = "approved" if action == "approve" else "rejected"
        now_utc = datetime.now(UTC).replace(tzinfo=None)
        cur.execute(
            "UPDATE pass_applications SET status=%s, admin_note=%s, reviewed_by=%s, reviewed_at=%s WHERE id=%s",
            (new_status, admin_note, admin["id"], now_utc, application_id),
        )

        bus_pass = None
        if new_status == "approved":
            valid_from = datetime.now(IST).date()
            valid_to = valid_from + timedelta(days=PASS_DAYS[application["pass_type"]])
            pass_code = f"PASS-{secrets.token_hex(4).upper()}"
            holder_cat = application.get("holder_category") or "general"
            concession = default_concession_percent(application["pass_type"], holder_cat)
            qr_token = secrets.token_hex(32)
            cur.execute(
                """
                INSERT INTO bus_passes (
                    pass_code, application_id, user_id, pass_type, holder_category,
                    route_id, valid_from, valid_to, concession_percent, qr_token
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    pass_code, application_id, application["user_id"], application["pass_type"],
                    holder_cat, application["route_id"], valid_from, valid_to, concession, qr_token,
                ),
            )
            bus_pass = {
                "id": cur.lastrowid,
                "pass_code": pass_code,
                "holder_category": holder_cat,
                "concession_percent": concession,
                "valid_from": valid_from.isoformat(),
                "valid_to": valid_to.isoformat(),
                "status": "active",
            }
        conn.commit()
    return jsonify({"application_id": application_id, "status": new_status, "bus_pass": bus_pass})


@passes_bp.get("/api/v1/passes")
def list_passes():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    where, params = [], []
    if user["role"] != "admin":
        where.append("bp.user_id = %s")
        params.append(user["id"])

    status = request.args.get("status", "").strip().lower()
    if status:
        if status not in PASS_STATUSES:
            return jsonify({"error": "status must be active or revoked."}), 400
        where.append("bp.status = %s")
        params.append(status)

    sql = """
        SELECT bp.id, bp.pass_code, bp.application_id, bp.user_id, u.full_name, u.email,
               bp.pass_type, bp.holder_category, bp.concession_percent, bp.qr_token,
               bp.route_id, r.route_no, r.name AS route_name,
               bp.valid_from, bp.valid_to, bp.status, bp.created_at
        FROM bus_passes bp
        JOIN users u ON u.id = bp.user_id
        LEFT JOIN routes r ON r.id = bp.route_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY bp.id DESC"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
    for row in rows:
        row["concession_percent"] = float(row.get("concession_percent") or 0)
        row["valid_from"] = row["valid_from"].isoformat()
        row["valid_to"] = row["valid_to"].isoformat()
        row["created_at"] = format_utc(row["created_at"])
    return jsonify({"passes": rows})


@passes_bp.get("/api/v1/passes/<int:pass_id>/qr")
def get_pass_qr(pass_id):
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT bp.id, bp.user_id, bp.pass_code, bp.pass_type, bp.holder_category,
                   bp.concession_percent, bp.qr_token, bp.valid_from, bp.valid_to, bp.status,
                   u.full_name, r.route_no, r.name AS route_name
            FROM bus_passes bp
            JOIN users u ON u.id = bp.user_id
            LEFT JOIN routes r ON r.id = bp.route_id
            WHERE bp.id = %s
            """,
            (pass_id,),
        )
        row = cur.fetchone()
    if not row or (row["user_id"] != user["id"] and user["role"] != "admin"):
        return jsonify({"error": "Bus pass not found."}), 404

    today = datetime.now(IST).date()
    if row["status"] != "active" or not (row["valid_from"] <= today <= row["valid_to"]):
        return jsonify({"error": "Bus pass is not active."}), 409
    today_str = today.isoformat()
    return jsonify(
        {
            "pass_id": row["id"],
            "pass_code": row["pass_code"],
            "pass_type": row["pass_type"],
            "holder_category": row.get("holder_category") or "general",
            "concession_percent": float(row.get("concession_percent") or 0),
            "qr_token": row.get("qr_token"),
            "holder_name": row["full_name"],
            "route_no": row["route_no"],
            "route_name": row["route_name"],
            "valid_from": row["valid_from"].isoformat(),
            "valid_to": row["valid_to"].isoformat(),
            "valid_date": today_str,
            "qr_text": sign_pass_qr(row["id"], today_str),
        }
    )


@passes_bp.post("/api/v1/passes/<int:pass_id>/revoke")
def revoke_pass(pass_id):
    _, err = require_admin()
    if err:
        return err

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id, status FROM bus_passes WHERE id = %s", (pass_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "Bus pass not found."}), 404
        if row["status"] == "revoked":
            return jsonify({"error": "Bus pass is already revoked."}), 409
        cur.execute("UPDATE bus_passes SET status = 'revoked' WHERE id = %s", (pass_id,))
        conn.commit()
    return jsonify({"id": pass_id, "status": "revoked"})