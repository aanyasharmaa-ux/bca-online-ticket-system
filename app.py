"""Minimal Flask server connected to MySQL.

Provides:
- GET  /api/v1/health         -> checks MySQL connection
- POST /api/v1/auth/register  -> registers a passenger or student in MySQL
- POST /api/v1/auth/login     -> checks password and returns a signed JWT token
- GET  /api/v1/me             -> returns the signed-in user (needs Bearer token)
"""

from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import ssl
import jwt
import pymysql
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv(Path(__file__).with_name(".env"))  # loads DB_* and SECRET_KEY from .env into os.environ
app = Flask(__name__)

# Public signup only allows rider roles. Staff and admin accounts must be created separately.
SELF_SIGNUP_ROLES = ("passenger", "student")
TOKEN_SECONDS = 3600  # 1 hour


def get_connection():
    required = ("DB_HOST", "DB_PORT", "DB_USER", "DB_PASSWORD", "DB_NAME", "SECRET_KEY")
    missing = [key for key in required if not os.environ.get(key, "").strip()]
    if missing:
        raise RuntimeError(f"Missing .env settings: {', '.join(missing)}. Copy .env.example to .env.")

    options = {
        "host": os.environ["DB_HOST"].strip(),
        "port": int(os.environ["DB_PORT"]),
        "user": os.environ["DB_USER"].strip(),
        "password": os.environ["DB_PASSWORD"],
        "database": os.environ["DB_NAME"].strip(),
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,  # returns rows as dicts
    }
    # Use the CA file if present; otherwise use system SSL for TiDB Cloud.
    ssl_ca = os.environ.get("DB_SSL_CA", "").strip()
    if ssl_ca and os.path.exists(ssl_ca):
        options["ssl"] = {"ca": ssl_ca}
    elif options["host"].endswith("tidbcloud.com"):
        options["ssl"] = ssl.create_default_context()
    return pymysql.connect(**options)


@app.errorhandler(RuntimeError)
@app.errorhandler(pymysql.err.MySQLError)
def handle_backend_error(err):
    return jsonify({"error": str(err)}), 500


def create_access_token(user_id, role):
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),  # JWT standard expects subject to be a string
        "role": role,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_SECONDS),
    }
    return jwt.encode(payload, os.environ["SECRET_KEY"], algorithm="HS256")


def get_current_user():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    token = header.removeprefix("Bearer ").strip()
    try:
        payload = jwt.decode(token, os.environ["SECRET_KEY"], algorithms=["HS256"])
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, full_name, email, mobile, role, is_blocked FROM users WHERE id = %s",
                (user_id,),
            )
            user = cur.fetchone()
    if not user or user["is_blocked"]:
        return None
    user["is_blocked"] = bool(user["is_blocked"])
    return user


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/v1/health")
def health():
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
    return jsonify({"status": "ok"})


@app.post("/api/v1/auth/register")
def register():
    body = request.get_json(silent=True) or {}

    full_name = str(body.get("full_name") or "").strip()
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")
    role = str(body.get("role") or "passenger").strip().lower()

    if not full_name or len(full_name) > 100:
        return jsonify({"error": "full_name is required (max 100 characters)."}), 400
    if not email or "@" not in email or len(email) > 150:
        return jsonify({"error": "A valid email is required."}), 400
    if len(password) < 8 or len(password) > 72:
        return jsonify({"error": "password must be 8 to 72 characters."}), 400
    if role not in SELF_SIGNUP_ROLES:
        return jsonify({"error": "role must be 'passenger' or 'student'."}), 400

    # Never save the real password; store a salted hash instead.
    password_hash = generate_password_hash(password)

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                # %s placeholders protect against SQL injection.
                cur.execute(
                    """
                    INSERT INTO users (full_name, email, password_hash, role)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (full_name, email, password_hash, role),
                )
                user_id = cur.lastrowid
            conn.commit()
    except pymysql.err.IntegrityError:
        return jsonify({"error": "An account with this email already exists."}), 409

    return (
        jsonify(
            {
                "id": user_id,
                "full_name": full_name,
                "email": email,
                "role": role,
            }
        ),
        201,
    )


@app.post("/api/v1/auth/login")
def login():
    body = request.get_json(silent=True) or {}
    email = str(body.get("email") or "").strip().lower()
    password = str(body.get("password") or "")

    if not email or not password:
        return jsonify({"error": "email and password are required."}), 400

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, full_name, email, mobile, password_hash, role, is_blocked
                FROM users
                WHERE email = %s
                """,
                (email,),
            )
            user = cur.fetchone()

    # Same message for unknown email or wrong password so attackers cannot guess accounts.
    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401
    if user["is_blocked"]:
        return jsonify({"error": "Your account has been blocked by admin."}), 403

    token = create_access_token(user["id"], user["role"])
    return jsonify(
        {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": TOKEN_SECONDS,
            "user": {
                "id": user["id"],
                "full_name": user["full_name"],
                "email": user["email"],
                "role": user["role"],
            },
        }
    )


@app.get("/api/v1/me")
def me():
    user = get_current_user()
    if not user:
        return jsonify({"error": "Sign in required."}), 401
    return jsonify(user)
if __name__ == "__main__":
    from app import app as server_app

    server_app.run(debug=True, port=int(os.environ.get("PORT", 5000)))
else:
    from stops import stops_bp
    app.register_blueprint(stops_bp)
    from buses import buses_bp
    app.register_blueprint(buses_bp)
    from routes import routes_bp
    app.register_blueprint(routes_bp)
    from trips import trips_bp
    app.register_blueprint(trips_bp)
    from bookings import bookings_bp
    app.register_blueprint(bookings_bp)
    from admin_users import admin_users_bp
    app.register_blueprint(admin_users_bp)
    from admin_reports import admin_reports_bp
    app.register_blueprint(admin_reports_bp)
    from passes import passes_bp
    app.register_blueprint(passes_bp)
    from assistant import assistant_bp
    app.register_blueprint(assistant_bp)
    from live_map import live_map_bp
    app.register_blueprint(live_map_bp)
    from qr_verify import qr_verify_bp
    app.register_blueprint(qr_verify_bp)
    from payments import payments_bp
    app.register_blueprint(payments_bp)
    from integrated_modules import register_integrated_modules
    register_integrated_modules(app)