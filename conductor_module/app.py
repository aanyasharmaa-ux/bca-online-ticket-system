import os
import re
import secrets
import hashlib
import hmac
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import quote, urlparse

import qrcode

from flask import (
    Flask, render_template, request, redirect,
    session, jsonify, url_for
)

from database import get_db_connection
from assistant import assistant_bp
from werkzeug.security import check_password_hash


app = Flask(__name__)
app.register_blueprint(assistant_bp)
app.secret_key = os.environ.get(
    'SECRET_KEY',
    'change-this-to-a-random-secret-key'
)

IST = timezone(timedelta(hours=5, minutes=30))
BOOKING_CODE_RE = re.compile(r'^[A-Za-z0-9_-]{1,64}$')
SUPPORTED_PASS_TYPES = (
    'monthly',
    'quarterly',
    'college_pass',
    'himcard',
    'women_card'
)


class PassValidationError(ValueError):
    def __init__(self, message, verification_status='invalid', status_code=400, pass_details=None):
        super().__init__(message)
        self.message = message
        self.verification_status = verification_status
        self.status_code = status_code
        self.pass_details = pass_details


# ==================================================
# COMMON HELPERS
# ==================================================

def today_ist():
    return datetime.now(IST).date()


def close_db(cursor, connection):
    if cursor is not None:
        cursor.close()
    if connection is not None:
        connection.close()


def serialize_value(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, timedelta):
        total_seconds = int(value.total_seconds())
        sign = '-' if total_seconds < 0 else ''
        total_seconds = abs(total_seconds)
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f'{sign}{hours:02d}:{minutes:02d}:{seconds:02d}'
    return value


def serialize_row(row):
    if not row:
        return row
    return {key: serialize_value(val) for key, val in row.items()}


def serialize_rows(rows):
    return [serialize_row(row) for row in rows]


def is_valid_booking_code(code):
    return bool(code and BOOKING_CODE_RE.fullmatch(code))


def format_whatsapp_number(mobile):
    digits = ''.join(filter(str.isdigit, str(mobile or '')))
    # Prepend India country code for 10-digit numbers
    if len(digits) == 10:
        return '91' + digits
    return digits


def conductor_required():
    return 'conductor_id' in session


def error_response(message, status=400):
    return jsonify({
        'success': False,
        'error': message
    }), status


def get_assigned_trip(cursor, trip_id, for_update=False):
    lock_clause = 'FOR UPDATE' if for_update else ''
    cursor.execute(f"""
        SELECT id, route_id, bus_id, status, trip_date
        FROM trips
        WHERE id = %s
          AND conductor_id = %s
        LIMIT 1
        {lock_clause}
    """, (trip_id, session['conductor_id']))

    return cursor.fetchone()


def compute_fare_paise(cursor, route_id, min_fare_paise, from_seq, to_seq):
    if from_seq < 0 or from_seq >= to_seq:
        raise ValueError('Invalid journey stops.')

    cursor.execute("""
        SELECT seq, fare_from_origin_paise
        FROM route_stops
        WHERE route_id = %s
          AND seq IN (%s, %s)
    """, (route_id, from_seq, to_seq))

    rows = cursor.fetchall()

    if len(rows) != 2:
        raise ValueError('Invalid journey stops.')

    fares = {}
    for row in rows:
        fare_val = row['fare_from_origin_paise']
        if fare_val is None:
            raise ValueError('Fare is not configured for one or more selected stops.')
        fares[int(row['seq'])] = int(fare_val)

    min_fare = int(min_fare_paise or 0)
    fare = max(fares[to_seq] - fares[from_seq], min_fare)

    if fare <= 0:
        raise ValueError('Invalid fare calculated.')

    return fare


def apply_concession(base_fare_paise, concession_percent):
    pct = max(0.0, min(100.0, float(concession_percent or 0)))
    discount_paise = int(round(base_fare_paise * (pct / 100.0)))
    final_fare_paise = max(0, base_fare_paise - discount_paise)
    return discount_paise, final_fare_paise


def build_ticket_url(booking_code):
    base_url = os.environ.get('PUBLIC_BASE_URL', '').rstrip('/')
    path = url_for('passenger_view_ticket', booking_code=booking_code)
    if base_url:
        return f'{base_url}{path}'
    return url_for('passenger_view_ticket', booking_code=booking_code, _external=True)


def ensure_ticket_qr(booking_code):
    if not is_valid_booking_code(booking_code):
        raise ValueError('Invalid booking code.')

    qr_folder = os.path.join(app.static_folder, 'qr')
    os.makedirs(qr_folder, exist_ok=True)

    qr_filename = f'{booking_code}.png'
    qr_path = os.path.join(qr_folder, qr_filename)

    if not os.path.exists(qr_path):
        ticket_url = build_ticket_url(booking_code)
        qr = qrcode.make(ticket_url)
        qr.save(qr_path)

    return qr_filename


def verify_transitos_pass_qr(qr_text):
    """Verify a daily signed TransitOS bus-pass QR code."""
    try:
        prefix, qr_type, pass_id, date_text, signature = qr_text.split("|")

        if prefix != "ST1" or qr_type != "P":
            return None

        if not pass_id.isdigit() or int(pass_id) <= 0:
            return None

        datetime.strptime(date_text, "%Y-%m-%d")

        # Fall back to app.secret_key so QR_SECRET/SECRET_KEY defaults match
        secret = os.environ.get("QR_SECRET") or app.secret_key

        if not secret:
            return None

        message = f"ST1|P|{pass_id}|{date_text}".encode("utf-8")
        expected = hmac.new(
            secret.encode("utf-8"),
            message,
            hashlib.sha256
        ).hexdigest()[:16]

        if not hmac.compare_digest(signature, expected):
            return None

        return {
            "pass_id": int(pass_id),
            "valid_date": date_text
        }

    except (ValueError, TypeError):
        return None


def verify_transitos_ticket_qr(qr_text):
    """Verify a signed TransitOS booking ticket QR (ST1|B|<id>|<code>|<sig>)."""
    try:
        prefix, qr_type, booking_id, booking_code, signature = qr_text.split("|")
        if prefix != "ST1" or qr_type != "B":
            return None
        if not booking_id.isdigit() or int(booking_id) <= 0:
            return None
        if not is_valid_booking_code(booking_code):
            return None

        secret = os.environ.get("QR_SECRET") or app.secret_key
        if not secret:
            return None

        message = f"ST1|B|{booking_id}|{booking_code}".encode("utf-8")
        expected = hmac.new(
            secret.encode("utf-8"),
            message,
            hashlib.sha256
        ).hexdigest()[:16]

        if not hmac.compare_digest(signature, expected):
            return None

        return {
            "booking_id": int(booking_id),
            "booking_code": booking_code
        }
    except (ValueError, TypeError):
        return None


def fetch_and_validate_pass(cursor, pass_input, today):
    """Look up a bus pass by signed QR token or pass_code and validate its status."""
    cleaned = str(pass_input or '').strip()
    if not cleaned:
        raise PassValidationError('No pass code or QR provided.', 'invalid', 400)

    if cleaned.startswith('ST1|P|'):
        qr_info = verify_transitos_pass_qr(cleaned)
        if not qr_info:
            raise PassValidationError('Invalid TransitOS pass QR.', 'invalid', 400)
        if qr_info['valid_date'] != today.isoformat():
            raise PassValidationError(
                'This QR has expired. Ask the passenger to refresh their pass QR.',
                'expired',
                400
            )
        where_clause = 'bp.id = %s'
        param = qr_info['pass_id']
    else:
        if len(cleaned) > 64:
            raise PassValidationError('Invalid pass code.', 'invalid', 400)
        where_clause = 'bp.pass_code = %s'
        param = cleaned

    cursor.execute(f"""
        SELECT
            bp.id,
            bp.pass_code,
            bp.pass_type,
            bp.holder_category,
            bp.route_id,
            bp.valid_from,
            bp.valid_to,
            bp.status,
            bp.concession_percent,

            u.full_name AS passenger_name,
            r.name AS route_name,

            pa.status AS application_status

        FROM bus_passes bp

        JOIN pass_applications pa
            ON pa.id = bp.application_id

        JOIN users u
            ON u.id = bp.user_id

        LEFT JOIN routes r
            ON r.id = bp.route_id

        WHERE {where_clause}
        LIMIT 1
    """, (param,))

    bus_pass = cursor.fetchone()

    if not bus_pass:
        raise PassValidationError('Pass not found.', 'invalid', 404)

    valid_from = bus_pass['valid_from']
    valid_to = bus_pass['valid_to']

    if isinstance(valid_from, datetime):
        valid_from = valid_from.date()
    if isinstance(valid_to, datetime):
        valid_to = valid_to.date()

    concession_percent = max(0.0, min(100.0, float(bus_pass['concession_percent'] or 0)))

    pass_details = {
        'pass_id': bus_pass['id'],
        'passenger_name': bus_pass['passenger_name'],
        'pass_code': bus_pass['pass_code'],
        'pass_type': bus_pass['pass_type'],
        'holder_category': bus_pass['holder_category'],
        'valid_from': str(valid_from) if valid_from else None,
        'valid_to': str(valid_to) if valid_to else None,
        'status': bus_pass['status'],
        'concession_percent': concession_percent,
        'route_name': bus_pass['route_name']
    }

    if bus_pass['application_status'] != 'approved':
        raise PassValidationError(
            'Pass application has not been approved.',
            'not_approved',
            403,
            pass_details
        )

    if bus_pass['status'] != 'active':
        raise PassValidationError(
            'This pass has been revoked.',
            'revoked',
            400,
            pass_details
        )

    if not valid_from or not valid_to or not (valid_from <= today <= valid_to):
        raise PassValidationError(
            'This pass is expired or not yet valid.',
            'expired',
            400,
            pass_details
        )

    if bus_pass['pass_type'] not in SUPPORTED_PASS_TYPES:
        raise PassValidationError(
            'Invalid pass type.',
            'invalid',
            400,
            pass_details
        )

    return bus_pass, pass_details


def check_pass_route_compatibility(cursor, bus_pass, pass_details, trip_route_id):
    """Ensure the validated pass can be used on the given route."""
    if bus_pass['pass_type'] == 'women_card':
        if bus_pass['route_id'] is not None:
            raise PassValidationError(
                'Women Card route configuration is invalid.',
                'invalid',
                400,
                pass_details
            )
        return 'all_routes'

    if bus_pass['route_id'] is None:
        raise PassValidationError(
            'This pass does not have an assigned route.',
            'route_mismatch',
            400,
            pass_details
        )

    cursor.execute("""
        SELECT
            p.seq AS pass_seq,
            r.seq AS trip_seq

        FROM route_stops p

        JOIN route_stops r
            ON p.stop_id = r.stop_id

        WHERE p.route_id = %s
          AND r.route_id = %s
    """, (
        bus_pass['route_id'],
        trip_route_id
    ))

    pairs = {
        (int(row['pass_seq']), int(row['trip_seq']))
        for row in cursor.fetchall()
    }

    has_consecutive = any(
        (pass_seq + 1, trip_seq + 1) in pairs
        for pass_seq, trip_seq in pairs
    )

    if not has_consecutive:
        raise PassValidationError(
            'Pass is not valid for this bus route.',
            'route_mismatch',
            400,
            pass_details
        )

    return 'matched'


def fetch_ticket_details(cursor, booking_code, conductor_id=None):
    params = [booking_code]
    conductor_filter = ''

    if conductor_id is not None:
        conductor_filter = 'AND t.conductor_id = %s'
        params.append(conductor_id)

    cursor.execute(f"""
        SELECT
            bk.id,
            bk.booking_code,
            bk.booking_type,
            bk.passenger_name,
            bk.passenger_mobile,
            bk.seat_no,
            bk.fare_paise,
            bk.status,
            bk.payment_method,
            bk.payment_status,

            t.id AS trip_id,
            t.trip_date,
            t.departure_time,
            t.status AS trip_status,
            t.conductor_id,

            b.name AS bus_name,
            b.registration_no,

            r.name AS route_name,

            fs.name AS from_stop,
            ts.name AS to_stop

        FROM bookings bk

        JOIN trips t ON bk.trip_id = t.id
        JOIN buses b ON t.bus_id = b.id
        JOIN routes r ON t.route_id = r.id

        JOIN route_stops frs
            ON frs.route_id = t.route_id
            AND frs.seq = bk.from_seq

        JOIN stops fs ON fs.id = frs.stop_id

        JOIN route_stops trs
            ON trs.route_id = t.route_id
            AND trs.seq = bk.to_seq

        JOIN stops ts ON ts.id = trs.stop_id

        WHERE bk.booking_code = %s
          {conductor_filter}
        LIMIT 1
    """, tuple(params))

    return cursor.fetchone()


# ==================================================
# HOME
# ==================================================

@app.route('/')
def home():
    if conductor_required():
        return redirect(url_for('dashboard'))

    return render_template('login.html')


# ==================================================
# CONDUCTOR LOGIN
# ==================================================

@app.route('/login', methods=['POST'])
def login():

    email = request.form.get('username', '').strip().lower()
    password = request.form.get('password', '')

    if not email or not password:
        return render_template(
            'login.html',
            error='Please enter email and password.'
        )

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT *
            FROM users
            WHERE email = %s
              AND role = 'conductor'
            LIMIT 1
        """, (email,))

        user = cursor.fetchone()

    finally:
        close_db(cursor, connection)

    if not user:
        return render_template(
            'login.html',
            error='Invalid email or password.'
        )

    if user.get('is_blocked') not in (0, None):
        return render_template(
            'login.html',
            error='Your account is blocked.'
        )

    password_hash = user.get('password_hash')
    if not password_hash or not check_password_hash(password_hash, password):
        return render_template(
            'login.html',
            error='Invalid email or password.'
        )

    session.clear()
    session['conductor_id'] = user['id']
    session['conductor_name'] = (
        user.get('full_name')
        or user.get('name')
        or 'Conductor'
    )

    return redirect(url_for('dashboard'))
# driver name and number
@app.route('/api/trips/<int:trip_id>/driver', methods=['GET'])
def get_trip_driver(trip_id):

    if 'conductor_id' not in session:
        return jsonify({
            "success": False,
            "message": "Please login first"
        }), 401

    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                u.full_name AS driver_name,
                u.mobile AS driver_phone
            FROM trips t
            LEFT JOIN users u
                ON t.driver_id = u.id
                AND u.role = 'driver'
            WHERE t.id = %s
            AND t.conductor_id = %s
        """, (trip_id, session['conductor_id']))

        driver = cursor.fetchone()

        if not driver:
            return jsonify({
                "success": False,
                "message": "Trip not found"
            }), 404

        return jsonify({
            "success": True,
            "driver_name": driver['driver_name'] or "Not assigned",
            "driver_phone": driver['driver_phone'] or "Not available"
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "message": str(e)
        }), 500

    finally:
        cursor.close()
        conn.close()


# ==================================================
# DASHBOARD
# ==================================================

@app.route('/dashboard')
def dashboard():

    if not conductor_required():
        return redirect('/')

    today = today_ist()
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                b.id AS bus_id,
                b.name AS bus_name,
                b.registration_no,
                b.bus_type,
                b.total_seats,

                r.id AS route_id,
                r.route_no,
                r.name AS route_name,

                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,
                t.delay_min

            FROM trips t
            JOIN buses b ON t.bus_id = b.id
            JOIN routes r ON t.route_id = r.id

            WHERE t.conductor_id = %s
              AND t.trip_date >= %s
              AND t.status IN ('scheduled', 'running')

            ORDER BY
                CASE WHEN t.status = 'running' THEN 0 ELSE 1 END,
                t.trip_date,
                t.departure_time

            LIMIT 1
        """, (session['conductor_id'], today))

        assigned_trip = cursor.fetchone()

        cursor.execute("""
            SELECT COUNT(*) AS total_trips
            FROM trips
            WHERE conductor_id = %s
              AND trip_date = %s
              AND status IN ('scheduled', 'running')
        """, (session['conductor_id'], today))

        trip_count = int(cursor.fetchone()['total_trips'] or 0)

        cursor.execute("""
            SELECT COUNT(*) AS total_passengers
            FROM bookings bk
            JOIN trips t ON bk.trip_id = t.id
            WHERE t.conductor_id = %s
              AND t.trip_date = %s
              AND bk.status IN ('confirmed', 'boarded')
        """, (session['conductor_id'], today))

        passenger_count = int(cursor.fetchone()['total_passengers'] or 0)

        cursor.execute("""
            SELECT COALESCE(SUM(bk.fare_paise), 0) AS total_collection
            FROM bookings bk
            JOIN trips t ON bk.trip_id = t.id
            WHERE t.conductor_id = %s
              AND t.trip_date = %s
              AND bk.payment_status = 'paid'
              AND bk.status != 'cancelled'
        """, (session['conductor_id'], today))

        total_collection = int(cursor.fetchone()['total_collection'] or 0)

    finally:
        close_db(cursor, connection)

    return render_template(
        'dashboard.html',
        conductor_name=session['conductor_name'],
        assigned_trip=assigned_trip,
        trip_count=trip_count,
        passenger_count=passenger_count,
        total_collection=total_collection
    )


# ==================================================
# ASSIGNED TRIPS
# ==================================================

@app.route('/trips')
def trips():

    if not conductor_required():
        return redirect('/')

    today = today_ist()
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,
                t.delay_min,
                t.delay_reason,

                b.name AS bus_name,
                b.registration_no,

                r.route_no,
                r.name AS route_name

            FROM trips t
            JOIN buses b ON t.bus_id = b.id
            JOIN routes r ON t.route_id = r.id

            WHERE t.conductor_id = %s
              AND t.trip_date >= %s

            ORDER BY t.trip_date, t.departure_time
        """, (session['conductor_id'], today))

        assigned_trips = cursor.fetchall()

    finally:
        close_db(cursor, connection)

    return render_template(
        'trips.html',
        assigned_trips=assigned_trips
    )


# ==================================================
# MY BUS API
# ==================================================

@app.route('/api/my-bus/<int:trip_id>')
def my_bus(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                b.id AS bus_id,
                b.name AS bus_name,
                b.registration_no,
                b.bus_type,
                b.seat_type,
                b.total_seats,
                b.standing_capacity,
                b.has_ac,
                b.has_wifi,
                b.has_charging,
                b.has_gps,
                b.has_women_seats,
                b.status AS bus_status

            FROM trips t
            JOIN buses b ON t.bus_id = b.id

            WHERE t.id = %s
              AND t.conductor_id = %s
        """, (trip_id, session['conductor_id']))

        bus = cursor.fetchone()

        if not bus:
            return error_response('Assigned bus not found.', 404)

        return jsonify({
            'success': True,
            'bus': serialize_row(bus)
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# MY ROUTE AND STOPS API
# ==================================================

@app.route('/api/my-route/<int:trip_id>')
def my_route(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,
                r.id AS route_id,
                r.route_no,
                r.name AS route_name

            FROM trips t
            JOIN routes r ON t.route_id = r.id

            WHERE t.id = %s
              AND t.conductor_id = %s
        """, (trip_id, session['conductor_id']))

        route = cursor.fetchone()

        if not route:
            return error_response('Assigned route not found.', 404)

        cursor.execute("""
            SELECT
                rs.seq,
                s.id AS stop_id,
                s.name AS stop_name,
                s.name_hi,
                s.landmark,
                rs.minutes_from_origin,
                rs.distance_km,
                rs.fare_from_origin_paise

            FROM route_stops rs
            JOIN stops s ON rs.stop_id = s.id

            WHERE rs.route_id = %s
            ORDER BY rs.seq
        """, (route['route_id'],))

        stops = cursor.fetchall()

        return jsonify({
            'success': True,
            'route': serialize_row(route),
            'stops': serialize_rows(stops)
        })

    finally:
        close_db(cursor, connection)


@app.route('/api/trips/<int:trip_id>/stops')
def get_trip_stops(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                rs.seq,
                s.name AS stop_name,
                COALESCE(rs.fare_from_origin_paise, 0) AS fare_from_origin_paise

            FROM trips t
            JOIN route_stops rs ON t.route_id = rs.route_id
            JOIN stops s ON rs.stop_id = s.id

            WHERE t.id = %s
              AND t.conductor_id = %s

            ORDER BY rs.seq
        """, (trip_id, session['conductor_id']))

        stops = cursor.fetchall()

        if not stops:
            return error_response('No stops found.', 404)

        return jsonify({
            'success': True,
            'stops': serialize_rows(stops)
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# PASSENGER LIST
# ==================================================

@app.route('/api/trips/<int:trip_id>/passengers')
def trip_passengers(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        trip = get_assigned_trip(cursor, trip_id)

        if not trip:
            return error_response('Trip not found or access denied.', 404)

        cursor.execute("""
            SELECT
                bk.booking_code,
                bk.booking_type,
                bk.passenger_name,
                bk.passenger_mobile,
                bk.seat_no,
                bk.status,
                bk.fare_paise,
                bk.payment_method,
                bk.payment_status,

                source_stop.name AS from_stop,
                destination_stop.name AS to_stop

            FROM bookings bk

            JOIN route_stops source_rs
                ON source_rs.route_id = %s
                AND source_rs.seq = bk.from_seq

            JOIN stops source_stop
                ON source_stop.id = source_rs.stop_id

            JOIN route_stops destination_rs
                ON destination_rs.route_id = %s
                AND destination_rs.seq = bk.to_seq

            JOIN stops destination_stop
                ON destination_stop.id = destination_rs.stop_id

            WHERE bk.trip_id = %s
              AND bk.status != 'cancelled'

            ORDER BY bk.seat_no
        """, (
            trip['route_id'],
            trip['route_id'],
            trip_id
        ))

        passengers = serialize_rows(cursor.fetchall())

        return jsonify({
            'success': True,
            'trip_id': trip_id,
            'total_passengers': len(passengers),
            'passengers': passengers
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# BOOKING RECORDS
# ==================================================

@app.route('/api/trips/<int:trip_id>/records')
def booking_records(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        trip = get_assigned_trip(cursor, trip_id)

        if not trip:
            return error_response('Trip not found.', 404)

        cursor.execute("""
            SELECT
                bk.id,
                bk.booking_code,
                bk.booking_type,
                bk.passenger_name,
                bk.passenger_mobile,
                bk.seat_no,
                bk.from_seq,
                bk.to_seq,
                bk.fare_paise,
                bk.status,
                bk.payment_method,
                bk.payment_status,
                bk.paid_at,
                bk.created_at

            FROM bookings bk

            WHERE bk.trip_id = %s

            ORDER BY bk.created_at DESC
        """, (trip_id,))

        records = serialize_rows(cursor.fetchall())

        return jsonify({
            'success': True,
            'trip_id': trip_id,
            'total_records': len(records),
            'records': records
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# SEAT OCCUPANCY
# ==================================================

@app.route('/api/trips/<int:trip_id>/occupancy')
def trip_occupancy(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                b.total_seats,
                COUNT(DISTINCT bk.seat_no) AS booked_seats

            FROM trips t
            JOIN buses b ON t.bus_id = b.id

            LEFT JOIN bookings bk
                ON bk.trip_id = t.id
                AND bk.status IN ('confirmed', 'boarded')

            WHERE t.id = %s
              AND t.conductor_id = %s

            GROUP BY b.total_seats
        """, (trip_id, session['conductor_id']))

        result = cursor.fetchone()

        if not result:
            return error_response('Trip not found.', 404)

        total = int(result['total_seats'] or 0)
        booked = int(result['booked_seats'] or 0)

        return jsonify({
            'success': True,
            'trip_id': trip_id,
            'total_seats': total,
            'booked_seats': booked,
            'available_seats': max(0, total - booked)
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# CHECK SEAT AVAILABILITY FOR A JOURNEY
# ==================================================

@app.route('/api/trips/<int:trip_id>/seats')
def available_seats(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    try:
        from_seq = int(request.args.get('from_seq'))
        to_seq = int(request.args.get('to_seq'))

        if from_seq < 0 or from_seq >= to_seq:
            return error_response('Invalid journey stops.', 400)

    except (TypeError, ValueError):
        return error_response('Invalid stop selection.', 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.route_id,
                b.total_seats

            FROM trips t
            JOIN buses b ON t.bus_id = b.id

            WHERE t.id = %s
              AND t.conductor_id = %s
              AND t.status IN ('scheduled', 'running')
        """, (trip_id, session['conductor_id']))

        trip = cursor.fetchone()

        if not trip:
            return error_response('Trip not found.', 404)

        cursor.execute("""
            SELECT COUNT(*) AS stop_count
            FROM route_stops
            WHERE route_id = %s
              AND seq IN (%s, %s)
        """, (trip['route_id'], from_seq, to_seq))

        if int(cursor.fetchone()['stop_count'] or 0) != 2:
            return error_response('Invalid journey stops.', 400)

        cursor.execute("""
            SELECT DISTINCT seat_no
            FROM seat_legs
            WHERE trip_id = %s
              AND leg_no >= %s
              AND leg_no < %s
        """, (trip_id, from_seq, to_seq))

        occupied_set = {int(row['seat_no']) for row in cursor.fetchall()}
        occupied = sorted(occupied_set)
        total_seats = int(trip['total_seats'] or 0)

        available = [
            seat for seat in range(1, total_seats + 1)
            if seat not in occupied_set
        ]

        return jsonify({
            'success': True,
            'total_seats': total_seats,
            'occupied_seats': occupied,
            'available_seats': available
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# FARE CALCULATION API (WITH OPTIONAL PASS CONCESSION)
# ==================================================

@app.route('/api/trips/<int:trip_id>/fare')
def calculate_fare(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    try:
        from_seq = int(request.args.get('from_seq'))
        to_seq = int(request.args.get('to_seq'))

        if from_seq < 0 or from_seq >= to_seq:
            return error_response('Invalid journey stops.', 400)

    except (TypeError, ValueError):
        return error_response('Invalid stop selection.', 400)

    pass_input = request.args.get('pass_code', '').strip()
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.route_id,
                r.min_fare_paise

            FROM trips t
            JOIN routes r ON t.route_id = r.id

            WHERE t.id = %s
              AND t.conductor_id = %s
              AND t.status IN ('scheduled', 'running')
        """, (trip_id, session['conductor_id']))

        trip = cursor.fetchone()

        if not trip:
            return error_response('Trip not found.', 404)

        try:
            base_fare = compute_fare_paise(
                cursor,
                trip['route_id'],
                trip['min_fare_paise'],
                from_seq,
                to_seq
            )
        except ValueError as err:
            return error_response(str(err), 400)

        discount_paise = 0
        final_fare = base_fare
        concession_percent = 0.0
        pass_details = None
        route_check = None

        if pass_input:
            try:
                bus_pass, pass_details = fetch_and_validate_pass(
                    cursor,
                    pass_input,
                    today_ist()
                )
                route_check = check_pass_route_compatibility(
                    cursor,
                    bus_pass,
                    pass_details,
                    trip['route_id']
                )
            except PassValidationError as err:
                return jsonify({
                    'success': False,
                    'error': err.message,
                    'verification_status': err.verification_status,
                    'pass': err.pass_details
                }), err.status_code

            concession_percent = pass_details['concession_percent']
            discount_paise, final_fare = apply_concession(base_fare, concession_percent)

        return jsonify({
            'success': True,
            'base_fare_paise': base_fare,
            'base_fare_rupees': round(base_fare / 100, 2),
            'discount_paise': discount_paise,
            'discount_rupees': round(discount_paise / 100, 2),
            'concession_percent': concession_percent,
            'fare_paise': final_fare,
            'fare_rupees': round(final_fare / 100, 2),
            'route_check': route_check,
            'pass': pass_details
        })

    except Exception:
        app.logger.exception('Fare calculation error.')
        return error_response('Unable to calculate fare.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# ONBOARD TICKET BOOKING
# ==================================================

@app.route('/tickets/new', methods=['GET', 'POST'])
def book_ticket():

    if not conductor_required():
        return redirect('/')

    if request.method == 'GET':

        today = today_ist()
        connection = None
        cursor = None

        try:
            connection = get_db_connection()
            cursor = connection.cursor(dictionary=True)

            cursor.execute("""
                SELECT
                    t.id AS trip_id,
                    t.trip_date,
                    t.departure_time,
                    t.status,

                    b.name AS bus_name,
                    b.registration_no,
                    b.total_seats,

                    r.name AS route_name

                FROM trips t
                JOIN buses b ON t.bus_id = b.id
                JOIN routes r ON t.route_id = r.id

                WHERE t.conductor_id = %s
                  AND t.trip_date >= %s
                  AND t.status IN ('scheduled', 'running')

                ORDER BY t.trip_date, t.departure_time
            """, (session['conductor_id'], today))

            assigned_trips = cursor.fetchall()

        finally:
            close_db(cursor, connection)

        return render_template(
            'book_ticket.html',
            assigned_trips=assigned_trips
        )

    try:
        trip_id = int(request.form['trip_id'])
        from_seq = int(request.form['from_seq'])
        to_seq = int(request.form['to_seq'])
        seat_no = int(request.form['seat_no'])

        passenger_name = request.form.get('passenger_name', '').strip()
        passenger_mobile = request.form.get('passenger_mobile', '').strip()
        payment_method = request.form.get('payment_method', '').strip()
        payment_confirmed = request.form.get('payment_confirmed') == 'yes'
        pass_input = request.form.get('pass_code', '').strip()

    except (ValueError, KeyError):
        return 'Invalid booking details.', 400

    if not passenger_name or not passenger_mobile:
        return 'Passenger name and mobile number are required.', 400

    if not passenger_mobile.isdigit() or len(passenger_mobile) != 10:
        return 'Enter a valid 10-digit mobile number.', 400

    if not payment_confirmed:
        return 'Payment must be confirmed before creating the ticket.', 400

    if payment_method not in ('cash_on_bus', 'upi_qr'):
        return 'Please select a valid payment method.', 400

    if from_seq < 0 or from_seq >= to_seq:
        return 'Invalid boarding or destination stop.', 400

    today = today_ist()
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        cursor.execute("""
            SELECT
                t.id,
                t.route_id,
                t.status,
                b.total_seats,
                r.min_fare_paise

            FROM trips t
            JOIN buses b ON t.bus_id = b.id
            JOIN routes r ON t.route_id = r.id

            WHERE t.id = %s
              AND t.conductor_id = %s
              AND t.trip_date >= %s
              AND t.status IN ('scheduled', 'running')

            FOR UPDATE
        """, (trip_id, session['conductor_id'], today))

        trip = cursor.fetchone()

        if not trip:
            raise ValueError(
                'This trip is not assigned to you or is unavailable.'
            )

        total_seats = int(trip['total_seats'] or 0)
        if seat_no < 1 or seat_no > total_seats:
            raise ValueError('Invalid seat number.')

        base_fare = compute_fare_paise(
            cursor,
            trip['route_id'],
            trip['min_fare_paise'],
            from_seq,
            to_seq
        )

        fare = base_fare
        if pass_input:
            bus_pass, pass_details = fetch_and_validate_pass(
                cursor,
                pass_input,
                today
            )
            check_pass_route_compatibility(
                cursor,
                bus_pass,
                pass_details,
                trip['route_id']
            )
            _, fare = apply_concession(base_fare, pass_details['concession_percent'])

        cursor.execute("""
            SELECT booking_id
            FROM seat_legs
            WHERE trip_id = %s
              AND seat_no = %s
              AND leg_no >= %s
              AND leg_no < %s
            LIMIT 1
        """, (trip_id, seat_no, from_seq, to_seq))

        if cursor.fetchone():
            raise ValueError(
                'This seat is already booked for this journey.'
            )

        booking_code = secrets.token_hex(6).upper()

        cursor.execute("""
            INSERT INTO bookings (
                booking_code,
                booking_type,
                trip_id,
                user_id,
                seat_no,
                passenger_name,
                passenger_mobile,
                from_seq,
                to_seq,
                fare_paise,
                status,
                payment_method,
                payment_status,
                paid_at
            )
            VALUES (
                %s, 'onboard', %s, %s, %s, %s, %s,
                %s, %s, %s, 'confirmed', %s, 'paid', NOW()
            )
        """, (
            booking_code,
            trip_id,
            session['conductor_id'],
            seat_no,
            passenger_name,
            passenger_mobile,
            from_seq,
            to_seq,
            fare,
            payment_method
        ))

        booking_id = cursor.lastrowid

        for leg_no in range(from_seq, to_seq):
            cursor.execute("""
                INSERT INTO seat_legs (
                    trip_id,
                    seat_no,
                    leg_no,
                    booking_id
                )
                VALUES (%s, %s, %s, %s)
            """, (
                trip_id,
                seat_no,
                leg_no,
                booking_id
            ))

        connection.commit()

    except Exception as error:
        if connection is not None:
            connection.rollback()

        if isinstance(error, ValueError):
            return str(error), 400

        app.logger.exception('Ticket booking failed.')
        return 'Unable to book ticket. Please try again.', 500

    finally:
        close_db(cursor, connection)

    return redirect(url_for(
        'view_ticket',
        booking_code=booking_code
    ))


# ==================================================
# VERIFY TICKET QR
# ==================================================

@app.route('/api/qr/verify-ticket', methods=['POST'])
def verify_ticket_qr():

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}

    qr_text = str(
        data.get('qr_data')
        or data.get('qr_token')
        or data.get('booking_code')
        or ''
    ).strip()

    if not qr_text:
        return error_response('No ticket QR data received.', 400)

    # Accept signed TransitOS ticket QR (ST1|B|...), ticket URLs, or booking codes.
    parsed_url = urlparse(qr_text)

    if qr_text.startswith('ST1|B|'):
        ticket_qr = verify_transitos_ticket_qr(qr_text)
        if not ticket_qr:
            return error_response('Invalid TransitOS ticket QR.', 400)
        booking_code = ticket_qr['booking_code']

    elif parsed_url.scheme:
        if parsed_url.scheme not in ('http', 'https'):
            return error_response('Invalid ticket QR URL.', 400)

        path_parts = [
            part for part in parsed_url.path.split('/')
            if part
        ]

        if (
            len(path_parts) == 3
            and path_parts[0] == 'passenger'
            and path_parts[1] == 'ticket'
        ):
            booking_code = path_parts[2]

        elif (
            len(path_parts) == 2
            and path_parts[0] == 'tickets'
        ):
            booking_code = path_parts[1]

        else:
            return error_response('This is not a TransitOS ticket QR.', 400)

    else:
        booking_code = qr_text

    if not is_valid_booking_code(booking_code):
        return error_response('Invalid ticket QR.', 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        ticket = fetch_ticket_details(cursor, booking_code)

        if not ticket:
            return jsonify({
                'valid': False,
                'verification_status': 'not_found',
                'error': 'Ticket not found.'
            }), 404

        if ticket['conductor_id'] != session['conductor_id']:
            return jsonify({
                'valid': False,
                'verification_status': 'wrong_conductor',
                'error': 'This ticket does not belong to your assigned trip.'
            }), 403

        if ticket['trip_status'] != 'running':
            return jsonify({
                'valid': False,
                'verification_status': 'trip_not_running',
                'error': 'This trip is not currently running.'
            }), 409

        if ticket['status'] == 'cancelled':
            return jsonify({
                'valid': False,
                'verification_status': 'cancelled',
                'error': 'This ticket has been cancelled.'
            }), 400

        if ticket['status'] == 'completed':
            return jsonify({
                'valid': False,
                'verification_status': 'completed',
                'error': 'This ticket has already been completed.'
            }), 400

        if ticket['status'] == 'boarded':
            return jsonify({
                'valid': False,
                'verification_status': 'already_boarded',
                'error': 'Passenger has already boarded.'
            }), 400

        if ticket['status'] != 'confirmed':
            return jsonify({
                'valid': False,
                'verification_status': 'invalid_status',
                'error': 'Ticket is not confirmed.'
            }), 400

        if ticket['payment_status'] != 'paid':
            return jsonify({
                'valid': False,
                'verification_status': 'payment_not_confirmed',
                'error': 'Payment has not been confirmed.'
            }), 400

        return jsonify({
            'valid': True,
            'verification_status': 'valid',
            'message': 'Ticket verified successfully.',

            'ticket': {
                'id': ticket['id'],
                'booking_code': ticket['booking_code'],
                'booking_type': ticket['booking_type'],
                'passenger_name': ticket['passenger_name'],
                'passenger_mobile': ticket['passenger_mobile'],
                'seat_no': ticket['seat_no'],
                'fare_paise': int(ticket['fare_paise'] or 0),
                'status': ticket['status'],
                'payment_method': ticket['payment_method'],
                'payment_status': ticket['payment_status'],
                'from_stop': ticket['from_stop'],
                'to_stop': ticket['to_stop']
            },

            'trip': {
                'trip_id': ticket['trip_id'],
                'route_name': ticket['route_name'],
                'bus_name': ticket['bus_name'],
                'registration_no': ticket['registration_no'],
                'trip_date': serialize_value(ticket['trip_date']),
                'departure_time': serialize_value(ticket['departure_time'])
            }
        })

    except Exception:
        app.logger.exception('Ticket QR verification error.')
        return error_response('Ticket verification failed.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# DIGITAL TICKET AND QR CODE
# ==================================================

@app.route('/tickets/<booking_code>')
def view_ticket(booking_code):

    if not conductor_required():
        return redirect('/')

    if not is_valid_booking_code(booking_code):
        return 'Invalid ticket code.', 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        ticket = fetch_ticket_details(
            cursor,
            booking_code,
            conductor_id=session['conductor_id']
        )

    finally:
        close_db(cursor, connection)

    if not ticket:
        return 'Ticket not found.', 404

    qr_filename = ensure_ticket_qr(booking_code)
    ticket_url = build_ticket_url(booking_code)
    fare_rupees = int(ticket['fare_paise'] or 0) / 100

    whatsapp_message = (
        f'TransitOS Digital Ticket\n'
        f'Booking ID: {ticket["booking_code"]}\n'
        f'Passenger: {ticket["passenger_name"]}\n'
        f'Bus: {ticket["bus_name"]}\n'
        f'From: {ticket["from_stop"]}\n'
        f'To: {ticket["to_stop"]}\n'
        f'Seat: {ticket["seat_no"]}\n'
        f'Fare: Rs. {fare_rupees:.2f}\n'
        f'Ticket: {ticket_url}'
    )

    whatsapp_mobile = format_whatsapp_number(ticket['passenger_mobile'])
    whatsapp_link = (
        'https://wa.me/'
        + whatsapp_mobile
        + '?text='
        + quote(whatsapp_message)
    )

    sms_body = (
        f'TransitOS Ticket: {ticket["booking_code"]}. '
        f'Passenger: {ticket["passenger_name"]}. '
        f'Route: {ticket["from_stop"]} to {ticket["to_stop"]}. '
        f'Seat: {ticket["seat_no"]}. '
        f'Fare: Rs. {fare_rupees:.2f}. '
        f'Ticket: {ticket_url}'
    )

    sms_link = (
        f'sms:{ticket["passenger_mobile"]}?body='
        + quote(sms_body)
    )

    return render_template(
        'ticket.html',
        ticket=ticket,
        qr_filename=qr_filename,
        ticket_url=ticket_url,
        whatsapp_link=whatsapp_link,
        sms_link=sms_link,
        sms_body=sms_body
    )


# ==================================================
# PASSENGER TICKET VIEW
# ==================================================

@app.route('/passenger/ticket/<booking_code>')
def passenger_view_ticket(booking_code):

    if not is_valid_booking_code(booking_code):
        return 'Invalid ticket code.', 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        ticket = fetch_ticket_details(cursor, booking_code)

    finally:
        close_db(cursor, connection)

    if not ticket:
        return "Ticket not found.", 404

    if ticket["payment_status"] != "paid":
        return "Payment is not confirmed. Ticket unavailable.", 403

    if ticket["status"] not in ("confirmed", "booked", "boarded", "completed"):
        return "This ticket is not currently valid.", 403

    qr_filename = ensure_ticket_qr(booking_code)

    return render_template(
        "passenger_ticket.html",
        ticket=ticket,
        qr_filename=qr_filename
    )


# ==================================================
# VERIFY BUS PASS QR
# ==================================================

@app.route('/api/qr/verify-pass', methods=['POST'])
def verify_pass_qr():

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}

    qr_text = str(
        data.get('qr_token')
        or data.get('qr_data')
        or ''
    ).strip()

    if not qr_text.startswith('ST1|P|'):
        return error_response('Invalid TransitOS pass QR.', 400)

    today = today_ist()
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        try:
            bus_pass, pass_details = fetch_and_validate_pass(cursor, qr_text, today)
        except PassValidationError as err:
            payload = {
                'valid': False,
                'verification_status': err.verification_status,
                'error': err.message
            }
            if err.pass_details:
                payload['pass'] = err.pass_details
            return jsonify(payload), err.status_code

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.route_id,
                t.status,
                r.name AS route_name

            FROM trips t

            JOIN routes r
                ON t.route_id = r.id

            WHERE t.conductor_id = %s
              AND t.status = 'running'

            ORDER BY t.trip_date DESC, t.departure_time DESC
            LIMIT 1
        """, (session['conductor_id'],))

        trip = cursor.fetchone()

        if not trip:
            return jsonify({
                'valid': False,
                'verification_status': 'no_active_trip',
                'error': 'You do not have a currently running trip.'
            }), 409

        try:
            route_check = check_pass_route_compatibility(
                cursor,
                bus_pass,
                pass_details,
                trip['route_id']
            )
        except PassValidationError as err:
            return jsonify({
                'valid': False,
                'verification_status': err.verification_status,
                'error': err.message,
                'pass': err.pass_details
            }), err.status_code

        return jsonify({
            'valid': True,
            'verification_status': 'valid',
            'message': 'Pass verified successfully.',
            'route_check': route_check,

            'trip': {
                'trip_id': trip['trip_id'],
                'route_name': trip['route_name']
            },

            'pass': pass_details
        })

    except Exception:
        app.logger.exception('Pass verification error.')
        return error_response('Pass verification failed.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# PASSENGER BOARDING
# ==================================================

@app.route(
    '/api/trips/<int:trip_id>/boardings/<booking_code>',
    methods=['POST']
)
def mark_passenger_boarded(trip_id, booking_code):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        trip = get_assigned_trip(cursor, trip_id, for_update=True)

        if not trip:
            connection.rollback()
            return error_response('Trip not found or access denied.', 404)

        cursor.execute("""
            SELECT
                id,
                status,
                booking_type,
                payment_status

            FROM bookings

            WHERE booking_code = %s
              AND trip_id = %s

            FOR UPDATE
        """, (booking_code, trip_id))

        booking = cursor.fetchone()

        if not booking:
            connection.rollback()
            return error_response('Booking not found.', 404)

        if booking['status'] == 'boarded':
            connection.rollback()
            return jsonify({
                'valid': False,
                'verification_status': 'already_boarded',
                'message': 'Passenger already boarded.'
            }), 409

        if booking['status'] == 'cancelled':
            connection.rollback()
            return jsonify({
                'valid': False,
                'verification_status': 'cancelled',
                'error': 'Cancelled ticket cannot be boarded.'
            }), 400

        if booking['status'] != 'confirmed':
            connection.rollback()
            return error_response(
                'Only confirmed bookings can be boarded.',
                400
            )

        if booking['payment_status'] != 'paid':
            connection.rollback()
            return error_response(
                'Payment must be confirmed before boarding.',
                400
            )

        cursor.execute("""
            UPDATE bookings
            SET status = 'boarded'
            WHERE id = %s
              AND status = 'confirmed'
        """, (booking['id'],))

        if cursor.rowcount != 1:
            connection.rollback()
            return error_response(
                'This ticket has already been processed.',
                409
            )

        connection.commit()

        return jsonify({
            'valid': True,
            'verification_status': 'boarded',
            'message': 'Passenger successfully marked as boarded.',
            'booking_code': booking_code,
            'booking_type': booking['booking_type'],
            'payment_status': booking['payment_status'],
            'status': 'boarded'
        })

    except Exception:
        if connection is not None:
            connection.rollback()
        app.logger.exception('Passenger boarding error.')
        return error_response(
            'Unable to update passenger boarding status.',
            500
        )

    finally:
        close_db(cursor, connection)


# ==================================================
# PAYMENT MANAGEMENT
# ==================================================

@app.route('/api/trips/<int:trip_id>/payments')
def trip_payments(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        trip = get_assigned_trip(cursor, trip_id)

        if not trip:
            return error_response('Trip not found.', 404)

        cursor.execute("""
            SELECT
                booking_code,
                passenger_name,
                passenger_mobile,
                fare_paise,
                payment_method,
                payment_status,
                paid_at,
                status

            FROM bookings

            WHERE trip_id = %s
              AND status != 'cancelled'

            ORDER BY created_at DESC
        """, (trip_id,))

        payments = serialize_rows(cursor.fetchall())

        cursor.execute("""
            SELECT
                COALESCE(SUM(
                    CASE
                        WHEN payment_status = 'paid'
                        THEN fare_paise
                        ELSE 0
                    END
                ), 0) AS collected,

                COALESCE(SUM(
                    CASE
                        WHEN payment_status != 'paid'
                        THEN fare_paise
                        ELSE 0
                    END
                ), 0) AS pending,

                COUNT(*) AS total_bookings

            FROM bookings

            WHERE trip_id = %s
              AND status != 'cancelled'
        """, (trip_id,))

        summary_row = cursor.fetchone() or {}
        summary = {
            'collected': int(summary_row.get('collected') or 0),
            'pending': int(summary_row.get('pending') or 0),
            'total_bookings': int(summary_row.get('total_bookings') or 0)
        }

        return jsonify({
            'success': True,
            'payments': payments,
            'summary': summary
        })

    finally:
        close_db(cursor, connection)


@app.route(
    '/api/trips/<int:trip_id>/payments/<booking_code>',
    methods=['POST']
)
def confirm_payment(trip_id, booking_code):

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        trip = get_assigned_trip(cursor, trip_id, for_update=True)

        if not trip:
            connection.rollback()
            return error_response('Trip not found.', 404)

        cursor.execute("""
            SELECT
                id,
                payment_status,
                payment_method,
                status

            FROM bookings

            WHERE booking_code = %s
              AND trip_id = %s

            FOR UPDATE
        """, (booking_code, trip_id))

        booking = cursor.fetchone()

        if not booking:
            connection.rollback()
            return error_response('Booking not found.', 404)

        if booking['status'] == 'cancelled':
            connection.rollback()
            return error_response(
                'Payment cannot be confirmed for a cancelled ticket.',
                400
            )

        if booking['payment_status'] == 'paid':
            connection.rollback()
            return jsonify({
                'success': True,
                'message': 'Payment is already confirmed.'
            })

        if booking['payment_status'] not in (
            'pending_verification',
            'pay_on_bus'
        ):
            connection.rollback()
            return error_response(
                'This payment cannot be confirmed.',
                400
            )

        payment_reference = str(data.get('payment_reference') or '').strip()

        if len(payment_reference) > 80:
            connection.rollback()
            return error_response(
                'Payment reference is too long.',
                400
            )

        cursor.execute("""
            UPDATE bookings
            SET payment_status = 'paid',
                paid_at = NOW(),
                payment_reference = %s
            WHERE id = %s
        """, (
            payment_reference or None,
            booking['id']
        ))

        connection.commit()

        return jsonify({
            'success': True,
            'message': 'Payment confirmed successfully.',
            'booking_code': booking_code,
            'payment_status': 'paid'
        })

    except Exception:
        if connection is not None:
            connection.rollback()
        app.logger.exception('Payment confirmation error.')
        return error_response('Unable to confirm payment.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# TRIP DELAY REPORTING
# ==================================================

@app.route('/api/trips/<int:trip_id>/delay', methods=['POST'])
def report_trip_delay(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}

    try:
        delay_min = int(data.get('delay_min'))
    except (TypeError, ValueError):
        return error_response(
            'Valid delay minutes are required.',
            400
        )

    reason = str(data.get('reason') or '').strip()

    if delay_min < 0 or delay_min > 1440:
        return error_response(
            'Delay must be between 0 and 1440 minutes.',
            400
        )

    if len(reason) > 150:
        return error_response(
            'Reason cannot exceed 150 characters.',
            400
        )

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        trip = get_assigned_trip(cursor, trip_id)

        if not trip:
            return error_response('Trip not found.', 404)

        if trip['status'] in ('completed', 'cancelled'):
            return error_response(
                'Cannot report delay for this trip.',
                400
            )

        cursor.execute("""
            UPDATE trips
            SET delay_min = %s,
                delay_reason = %s
            WHERE id = %s
        """, (delay_min, reason or None, trip_id))

        connection.commit()

        return jsonify({
            'success': True,
            'message': 'Trip delay updated successfully.',
            'trip_id': trip_id,
            'delay_min': delay_min,
            'reason': reason
        })

    except Exception:
        if connection is not None:
            connection.rollback()
        app.logger.exception('Trip delay update error.')
        return error_response('Unable to update trip delay.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# LIVE BUS LOCATION UPDATE
# ==================================================

@app.route('/api/trips/<int:trip_id>/location', methods=['POST'])
def update_bus_location(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}

    try:
        lat = float(data.get('lat'))
        lng = float(data.get('lng'))
        raw_speed = data.get('speed_kmh')
        speed = 32 if raw_speed is None else int(raw_speed)
        raw_stop_seq = data.get('current_stop_seq')
        current_stop_seq = 1 if raw_stop_seq is None else int(raw_stop_seq)
    except (TypeError, ValueError):
        return error_response(
            'Invalid location or speed values.',
            400
        )

    traffic_status = str(data.get('traffic_status') or 'clear').strip()
    traffic_note = str(data.get('traffic_note') or '').strip()

    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return error_response('Invalid coordinates.', 400)

    if not (0 <= speed <= 200):
        return error_response('Invalid speed.', 400)

    if traffic_status not in ('clear', 'moderate', 'heavy'):
        return error_response('Invalid traffic status.', 400)

    if len(traffic_note) > 150:
        return error_response('Traffic note is too long.', 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        trip = get_assigned_trip(cursor, trip_id)

        if not trip:
            return error_response('Trip not found.', 404)

        if trip['status'] not in ('scheduled', 'running'):
            return error_response(
                'Location cannot be updated for this trip.',
                400
            )

        cursor.execute("""
            SELECT seq
            FROM route_stops
            WHERE route_id = %s
              AND seq = %s
        """, (trip['route_id'], current_stop_seq))

        if not cursor.fetchone():
            return error_response('Invalid route stop.', 400)

        cursor.execute("""
            INSERT INTO trip_locations (
                trip_id,
                lat,
                lng,
                speed_kmh,
                traffic_status,
                traffic_note,
                current_stop_seq,
                updated_by
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)

            ON DUPLICATE KEY UPDATE
                lat = VALUES(lat),
                lng = VALUES(lng),
                speed_kmh = VALUES(speed_kmh),
                traffic_status = VALUES(traffic_status),
                traffic_note = VALUES(traffic_note),
                current_stop_seq = VALUES(current_stop_seq),
                updated_by = VALUES(updated_by)
        """, (
            trip_id,
            lat,
            lng,
            speed,
            traffic_status,
            traffic_note or None,
            current_stop_seq,
            session['conductor_id']
        ))

        connection.commit()

        return jsonify({
            'success': True,
            'message': 'Bus location updated successfully.',
            'trip_id': trip_id,
            'latitude': lat,
            'longitude': lng,
            'speed_kmh': speed,
            'traffic_status': traffic_status,
            'current_stop_seq': current_stop_seq
        })

    except Exception:
        if connection is not None:
            connection.rollback()
        app.logger.exception('Location update error.')
        return error_response('Unable to update bus location.', 500)

    finally:
        close_db(cursor, connection)


# ==================================================
# GET LIVE BUS LOCATION
# ==================================================

@app.route('/api/trips/<int:trip_id>/location', methods=['GET'])
def get_bus_location(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                tl.trip_id,
                tl.lat,
                tl.lng,
                tl.speed_kmh,
                tl.traffic_status,
                tl.traffic_note,
                tl.current_stop_seq,
                s.name AS current_stop,
                tl.updated_at

            FROM trip_locations tl
            JOIN trips t ON t.id = tl.trip_id

            LEFT JOIN route_stops rs
                ON rs.route_id = t.route_id
                AND rs.seq = tl.current_stop_seq

            LEFT JOIN stops s
                ON s.id = rs.stop_id

            WHERE tl.trip_id = %s
              AND t.conductor_id = %s
        """, (trip_id, session['conductor_id']))

        location = cursor.fetchone()

        if not location:
            return error_response(
                'No location available for this trip yet.',
                404
            )

        return jsonify({
            'success': True,
            'location': serialize_row(location)
        })

    finally:
        close_db(cursor, connection)


# ==================================================
# TRIP STATUS
# ==================================================
@app.route('/api/trips/<int:trip_id>/status', methods=['POST'])
def update_trip_status(trip_id):

    if not conductor_required():
        return error_response('Please login first.', 401)

    data = request.get_json(silent=True) or {}
    new_status = data.get('status')

    if new_status not in ('running', 'completed'):
        return error_response('Invalid trip status.', 400)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)
        connection.start_transaction()

        trip = get_assigned_trip(cursor, trip_id, for_update=True)

        if not trip:
            connection.rollback()
            return error_response('Trip not found.', 404)

        current_status = trip['status']

        if current_status == new_status:
            connection.rollback()
            return jsonify({
                'success': True,
                'message': 'Trip already has this status.',
                'status': current_status
            })

        if current_status == 'scheduled' and new_status != 'running':
            connection.rollback()
            return error_response(
                'Start the trip before completing it.',
                400
            )

        if current_status == 'running' and new_status != 'completed':
            connection.rollback()
            return error_response('Invalid status transition.', 400)

        if current_status not in ('scheduled', 'running'):
            connection.rollback()
            return error_response(
                'This trip cannot be updated.',
                400
            )

        cursor.execute("""
            UPDATE trips
            SET status = %s
            WHERE id = %s
              AND conductor_id = %s
        """, (
            new_status,
            trip_id,
            session['conductor_id']
        ))

        report = None

        if new_status == 'completed':

            cursor.execute("""
                UPDATE bookings
                SET status = 'completed'
                WHERE trip_id = %s
                  AND status = 'boarded'
            """, (trip_id,))

            cursor.execute("""
                SELECT
                    COUNT(*) AS total_tickets,

                    COALESCE(SUM(
                        CASE
                            WHEN status = 'completed' THEN 1
                            ELSE 0
                        END
                    ), 0) AS passengers_boarded,

                    COALESCE(SUM(
                        CASE
                            WHEN payment_status = 'paid'
                            THEN fare_paise
                            ELSE 0
                        END
                    ), 0) AS total_fare_collected,

                    COALESCE(SUM(
                        CASE
                            WHEN payment_status = 'paid'
                             AND payment_method IN ('cash_on_bus', 'cash')
                            THEN fare_paise
                            ELSE 0
                        END
                    ), 0) AS cash_collected,

                    COALESCE(SUM(
                        CASE
                            WHEN payment_status = 'paid'
                             AND payment_method IN (
                                 'upi_qr', 'upi', 'online',
                                 'card', 'net_banking'
                             )
                            THEN fare_paise
                            ELSE 0
                        END
                    ), 0) AS online_collected,

                    COALESCE(SUM(
                        CASE
                            WHEN payment_status != 'paid'
                            THEN fare_paise
                            ELSE 0
                        END
                    ), 0) AS pending_fare,

                    COALESCE(SUM(
                        CASE
                            WHEN status = 'confirmed' THEN 1
                            ELSE 0
                        END
                    ), 0) AS unboarded_tickets

                FROM bookings

                WHERE trip_id = %s
                  AND status != 'cancelled'
            """, (trip_id,))

            result = cursor.fetchone() or {}

            report = {
                'total_tickets': int(result['total_tickets'] or 0),
                'passengers_boarded': int(result['passengers_boarded'] or 0),
                'unboarded_tickets': int(result['unboarded_tickets'] or 0),

                'total_fare_collected_paise': int(
                    result['total_fare_collected'] or 0
                ),

                'cash_collected_paise': int(
                    result['cash_collected'] or 0
                ),

                'online_collected_paise': int(
                    result['online_collected'] or 0
                ),

                'pending_fare_paise': int(
                    result['pending_fare'] or 0
                )
            }

            report['total_fare_collected'] = round(
                report['total_fare_collected_paise'] / 100, 2
            )

            report['cash_collected'] = round(
                report['cash_collected_paise'] / 100, 2
            )

            report['online_collected'] = round(
                report['online_collected_paise'] / 100, 2
            )

            report['pending_fare'] = round(
                report['pending_fare_paise'] / 100, 2
            )

        connection.commit()

        response = {
            'success': True,
            'message': (
                'Trip completed successfully.'
                if new_status == 'completed'
                else 'Trip started successfully.'
            ),
            'trip_id': trip_id,
            'previous_status': current_status,
            'status': new_status
        }

        if report is not None:
            response['report'] = report
            response['report_url'] = url_for(
                'trip_report',
                trip_id=trip_id
            )

        return jsonify(response)

    except Exception:
        if connection is not None:
            connection.rollback()

        app.logger.exception('Trip status update error.')
        return error_response(
            'Unable to update trip status.',
            500
        )

    finally:
        close_db(cursor, connection)



# ==================================================
# SCANNER PAGE
# ==================================================

@app.route('/scanner')
def scanner_page():

    if not conductor_required():
        return redirect(url_for('home'))

    return render_template('scanner.html')

# ==================================================
# COMPLETE BUS TRIP REPORT
# ==================================================
@app.route('/trips/<int:trip_id>/report')
def trip_report(trip_id):

    if not conductor_required():
        return redirect(url_for('home'))

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.route_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.name AS bus_name,
                b.registration_no,
                b.bus_type,

                r.name AS route_name,
                r.route_no,

                u.full_name AS conductor_name

            FROM trips t

            JOIN buses b ON b.id = t.bus_id
            JOIN routes r ON r.id = t.route_id
            LEFT JOIN users u ON u.id = t.conductor_id

            WHERE t.id = %s
              AND t.conductor_id = %s

            LIMIT 1
        """, (trip_id, session['conductor_id']))

        trip = cursor.fetchone()

        if not trip:
            return 'Trip not found or access denied.', 404

        if trip['status'] != 'completed':
            return 'The trip report is available after trip completion.', 403

        cursor.execute("""
            SELECT
                bk.booking_code,
                bk.booking_type,
                bk.passenger_name,
                bk.passenger_mobile,
                bk.seat_no,
                bk.fare_paise,
                bk.status,
                bk.payment_method,
                bk.payment_status,
                bk.paid_at,
                bk.created_at,

                fs.name AS from_stop,
                ts.name AS to_stop

            FROM bookings bk

            JOIN route_stops frs
                ON frs.route_id = %s
                AND frs.seq = bk.from_seq

            JOIN stops fs
                ON fs.id = frs.stop_id

            JOIN route_stops trs
                ON trs.route_id = %s
                AND trs.seq = bk.to_seq

            JOIN stops ts
                ON ts.id = trs.stop_id

            WHERE bk.trip_id = %s
              AND bk.status != 'cancelled'

            ORDER BY bk.seat_no, bk.created_at
        """, (
            trip['route_id'],
            trip['route_id'],
            trip_id
        ))

        passengers = serialize_rows(cursor.fetchall())

        total_tickets = len(passengers)

        passengers_boarded = sum(
            1 for p in passengers
            if p['status'] in ('boarded', 'completed')
        )

        unboarded = sum(
            1 for p in passengers
            if p['status'] == 'confirmed'
        )

        total_collected = sum(
            int(p['fare_paise'] or 0)
            for p in passengers
            if p['payment_status'] == 'paid'
        )

        cash_collected = sum(
            int(p['fare_paise'] or 0)
            for p in passengers
            if p['payment_status'] == 'paid'
            and p['payment_method'] in ('cash_on_bus', 'cash')
        )

        online_collected = sum(
            int(p['fare_paise'] or 0)
            for p in passengers
            if p['payment_status'] == 'paid'
            and p['payment_method'] in (
                'upi_qr', 'upi', 'online', 'card', 'net_banking'
            )
        )

        pending_amount = sum(
            int(p['fare_paise'] or 0)
            for p in passengers
            if p['payment_status'] != 'paid'
        )

        summary = {
            'total_tickets': total_tickets,
            'passengers_boarded': passengers_boarded,
            'unboarded_tickets': unboarded,
            'total_collected': round(total_collected / 100, 2),
            'cash_collected': round(cash_collected / 100, 2),
            'online_collected': round(online_collected / 100, 2),
            'pending_amount': round(pending_amount / 100, 2)
        }

        trip = serialize_row(trip)

        return render_template(
            'trip_report.html',
            trip=trip,
            passengers=passengers,
            summary=summary,
            generated_at=datetime.now(IST).strftime(
                '%d-%m-%Y %I:%M %p'
            )
        )

    except Exception:
        app.logger.exception('Trip report generation failed.')
        return 'Unable to generate trip report.', 500

    finally:
        close_db(cursor, connection)



# ==================================================
# LOGOUT
# ==================================================

@app.route('/logout')
def logout():

    session.clear()
    return redirect(url_for('home'))


# ==================================================
# RUN APPLICATION
# ==================================================

if __name__ == '__main__':
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=os.environ.get('FLASK_DEBUG', 'true').lower() == 'true'
    )