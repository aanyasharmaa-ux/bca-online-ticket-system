"""Admin user and staff management endpoints (one file = one job).

- GET   /api/v1/admin/users            -> list/search users (?role=&q=)
- POST  /api/v1/admin/staff            -> create a driver or conductor account
- PATCH /api/v1/admin/users/<id>/block -> block or unblock a user
"""

import secrets
import string
import pymysql
from flask import Blueprint, jsonify, request
from werkzeug.security import generate_password_hash

from app import get_connection, get_current_user

admin_users_bp = Blueprint("admin_users", __name__)
VALID_ROLES = ("passenger", "student", "driver", "conductor", "admin")
STAFF_ROLES = ("driver", "conductor")


def require_admin():
    user = get_current_user()
    if not user:
        return None, (jsonify({"error": "Sign in required."}), 401)
    if user["role"] != "admin":
        return None, (jsonify({"error": "Only admins can manage users."}), 403)
    return user, None


def make_temp_password(length=10):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


@admin_users_bp.get("/api/v1/admin/users")
def list_users():
    _, err = require_admin()
    if err:
        return err

    where = []
    params = []
    role = request.args.get("role", "").strip().lower()
    if role:
        if role not in VALID_ROLES:
            return jsonify({"error": f"role must be one of {VALID_ROLES}."}), 400
        where.append("role = %s")
        params.append(role)

    q = request.args.get("q", "").strip()
    if q:
        like = f"%{q}%"
        where.append("(full_name LIKE %s OR email LIKE %s)")
        params.extend([like, like])

    sql = "SELECT id, full_name, email, mobile, role, is_blocked, created_at FROM users"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id"

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

    for row in rows:
        row["is_blocked"] = bool(row["is_blocked"])
        row["created_at"] = row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ")
    return jsonify({"items": rows})


@admin_users_bp.post("/api/v1/admin/staff")
def create_staff():
    _, err = require_admin()
    if err:
        return err

    body = request.get_json(silent=True) or {}
    role = str(body.get("role") or "").strip().lower()
    full_name = str(body.get("full_name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    mobile = str(body.get("mobile") or "").strip() or None
    raw_password = str(body.get("password") or "")

    if role not in STAFF_ROLES:
        return jsonify({"error": "role must be 'driver' or 'conductor'."}), 400
    if not full_name or len(full_name) > 100:
        return jsonify({"error": "full_name is required (max 100 characters)."}), 400
    if not email or "@" not in email or len(email) > 150:
        return jsonify({"error": "A valid email is required."}), 400
    if mobile and len(mobile) > 20:
        return jsonify({"error": "mobile must be max 20 characters."}), 400
    if raw_password and (len(raw_password) < 8 or len(raw_password) > 72):
        return jsonify({"error": "password must be 8 to 72 characters."}), 400

    temp_password = raw_password or make_temp_password()
    password_hash = generate_password_hash(temp_password)

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO users (full_name, email, mobile, password_hash, role)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (full_name, email, mobile, password_hash, role),
                )
                user_id = cur.lastrowid
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "An account with this email already exists."}), 409

    result = {"id": user_id, "full_name": full_name, "email": email, "mobile": mobile, "role": role}
    if not raw_password:
        result["temporary_password"] = temp_password
    return jsonify(result), 201


@admin_users_bp.patch("/api/v1/admin/users/<int:user_id>/block")
def toggle_block_user(user_id):
    admin, err = require_admin()
    if err:
        return err
    if user_id == admin["id"]:
        return jsonify({"error": "You cannot block your own admin account."}), 400

    body = request.get_json(silent=True) or {}
    if "is_blocked" not in body or not isinstance(body["is_blocked"], bool):
        return jsonify({"error": "is_blocked (true or false) is required."}), 400

    blocked = body["is_blocked"]
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE users SET is_blocked = %s WHERE id = %s", (blocked, user_id))
            if cur.rowcount == 0:
                return jsonify({"error": "User not found."}), 404
        conn.commit()
    return jsonify({"id": user_id, "is_blocked": blocked})
