"""Admin dashboard and report endpoints (one file = one job).

- GET  /api/v1/admin/dashboard          -> live totals for Admin home screen
- GET  /api/v1/admin/reports/occupancy  -> seats booked vs total_seats per trip (?date=)
- GET  /api/v1/admin/reports/bookings   -> detailed bookings (?date=&format=csv)
- POST /api/v1/admin/reports/generate   -> generate & save a daily, weekly, or monthly report
- GET  /api/v1/admin/reports/saved      -> list or export CSV of saved reports (?report_type=&format=csv)
"""

import calendar
import csv
import io
from datetime import UTC, date, datetime, time, timedelta, timezone

from flask import Blueprint, Response, jsonify, request

from app import get_connection, get_current_user

admin_reports_bp = Blueprint("admin_reports", __name__)
IST = timezone(timedelta(hours=5, minutes=30))
REPORT_TYPES = ("daily", "weekly", "monthly")


def require_admin():
    user = get_current_user()
    if not user:
        return None, (jsonify({"error": "Sign in required."}), 401)
    if user["role"] != "admin":
        return None, (jsonify({"error": "Only admins can view reports."}), 403)
    return user, None


def parse_optional_date():
    raw = request.args.get("date", "").strip()
    if not raw:
        return None, None
    try:
        return date.fromisoformat(raw), None
    except ValueError:
        return None, (jsonify({"error": "date must be YYYY-MM-DD."}), 400)


def compute_period_range(report_type, ref_date):
    if report_type == "daily":
        return ref_date, ref_date
    if report_type == "weekly":
        start = ref_date - timedelta(days=ref_date.weekday())
        return start, start + timedelta(days=6)
    start = ref_date.replace(day=1)
    last_day = calendar.monthrange(ref_date.year, ref_date.month)[1]
    return start, date(ref_date.year, ref_date.month, last_day)


@admin_reports_bp.get("/api/v1/admin/dashboard")
def dashboard():
    _, err = require_admin()
    if err:
        return err

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT role, COUNT(*) AS cnt FROM users GROUP BY role")
        users_by_role = {r["role"]: r["cnt"] for r in cur.fetchall()}

        cur.execute("SELECT COUNT(*) AS cnt FROM stops WHERE is_active = TRUE")
        active_stops = cur.fetchone()["cnt"]

        cur.execute("SELECT status, COUNT(*) AS cnt FROM buses GROUP BY status")
        buses_by_status = {r["status"]: r["cnt"] for r in cur.fetchall()}

        cur.execute("SELECT COUNT(*) AS cnt FROM routes WHERE is_active = TRUE")
        active_routes = cur.fetchone()["cnt"]

        cur.execute("SELECT status, COUNT(*) AS cnt FROM trips GROUP BY status")
        trips_by_status = {r["status"]: r["cnt"] for r in cur.fetchall()}

        cur.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(fare_paise), 0) AS revenue
            FROM bookings
            WHERE status IN ('confirmed', 'boarded', 'completed')
            """
        )
        bk = cur.fetchone()

    return jsonify(
        {
            "users_by_role": users_by_role,
            "active_stops": active_stops,
            "buses_by_status": buses_by_status,
            "active_routes": active_routes,
            "trips_by_status": trips_by_status,
            "active_bookings": bk["cnt"],
            "revenue_paise": int(bk["revenue"]),
        }
    )


@admin_reports_bp.get("/api/v1/admin/reports/occupancy")
def occupancy_report():
    _, err = require_admin()
    if err:
        return err
    filter_date, err = parse_optional_date()
    if err:
        return err

    where = "WHERE tr.trip_date = %s" if filter_date else ""
    params = (filter_date,) if filter_date else ()

    sql = f"""
        SELECT tr.id AS trip_id, tr.trip_date, tr.departure_time, tr.status,
               r.route_no, r.name AS route_name,
               bu.name AS bus_name, bu.registration_no, bu.total_seats,
               COUNT(bk.id) AS booked_seats,
               COALESCE(SUM(bk.fare_paise), 0) AS revenue_paise
        FROM trips tr
        JOIN routes r ON r.id = tr.route_id
        JOIN buses bu ON bu.id = tr.bus_id
        LEFT JOIN bookings bk
            ON bk.trip_id = tr.id AND bk.status IN ('confirmed', 'boarded', 'completed')
        {where}
        GROUP BY tr.id, tr.trip_date, tr.departure_time, tr.status,
                 r.route_no, r.name, bu.name, bu.registration_no, bu.total_seats
        ORDER BY tr.departure_time DESC, tr.id DESC
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    for row in rows:
        row["trip_date"] = row["trip_date"].isoformat()
        row["departure_time"] = row["departure_time"].strftime("%Y-%m-%dT%H:%M:%SZ")
        row["revenue_paise"] = int(row["revenue_paise"])
        row["occupancy_percent"] = round((row["booked_seats"] / row["total_seats"]) * 100, 1)
    return jsonify({"items": rows})


@admin_reports_bp.get("/api/v1/admin/reports/bookings")
def bookings_report():
    _, err = require_admin()
    if err:
        return err
    filter_date, err = parse_optional_date()
    if err:
        return err

    where = "WHERE tr.trip_date = %s" if filter_date else ""
    params = (filter_date,) if filter_date else ()

    sql = f"""
        SELECT bk.id, bk.booking_code, bk.passenger_name, bk.passenger_mobile, bk.passenger_email,
               u.email AS account_email, r.route_no, bu.registration_no, tr.trip_date, bk.seat_no,
               fs.name AS from_stop, ts.name AS to_stop,
               bk.fare_paise, bk.payment_method, bk.payment_status, bk.payment_reference,
               bk.status, bk.created_at
        FROM bookings bk
        JOIN users u ON u.id = bk.user_id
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
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        rows = cur.fetchall()

    for row in rows:
        row["trip_date"] = row["trip_date"].isoformat()
        row["created_at"] = row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ")

    if request.args.get("format", "").strip().lower() == "csv":
        buf = io.StringIO()
        headers = [
            "id", "booking_code", "passenger_name", "passenger_mobile", "passenger_email",
            "account_email", "route_no", "registration_no", "trip_date", "seat_no",
            "from_stop", "to_stop", "fare_paise", "payment_method", "payment_status",
            "payment_reference", "status", "created_at",
        ]
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=bookings-report.csv"},
        )

    return jsonify({"items": rows})


@admin_reports_bp.post("/api/v1/admin/reports/generate")
def generate_saved_report():
    admin, err = require_admin()
    if err:
        return err

    body = request.get_json(silent=True) or {}
    report_type = str(body.get("report_type") or "").strip().lower()
    if report_type not in REPORT_TYPES:
        return jsonify({"error": "report_type must be daily, weekly, or monthly."}), 400

    raw_ref = str(body.get("ref_date") or "").strip()
    try:
        ref_date = date.fromisoformat(raw_ref) if raw_ref else datetime.now(IST).date()
    except ValueError:
        return jsonify({"error": "ref_date must be YYYY-MM-DD."}), 400

    period_start, period_end = compute_period_range(report_type, ref_date)
    start_utc = datetime.combine(period_start, time.min, tzinfo=IST).astimezone(UTC).replace(tzinfo=None)
    end_utc = datetime.combine(period_end + timedelta(days=1), time.min, tzinfo=IST).astimezone(UTC).replace(tzinfo=None)

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) AS cnt FROM trips WHERE trip_date BETWEEN %s AND %s AND status != 'cancelled'",
            (period_start, period_end),
        )
        total_trips = int(cur.fetchone()["cnt"])

        cur.execute(
            """
            SELECT COUNT(*) AS cnt, COALESCE(SUM(bk.fare_paise), 0) AS revenue
            FROM bookings bk
            JOIN trips tr ON tr.id = bk.trip_id
            WHERE tr.trip_date BETWEEN %s AND %s
              AND bk.status IN ('confirmed', 'boarded', 'completed')
            """,
            (period_start, period_end),
        )
        active_bk = cur.fetchone()
        total_bookings = int(active_bk["cnt"])
        total_revenue_paise = int(active_bk["revenue"])

        cur.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM bookings bk
            JOIN trips tr ON tr.id = bk.trip_id
            WHERE tr.trip_date BETWEEN %s AND %s AND bk.status = 'cancelled'
            """,
            (period_start, period_end),
        )
        cancelled_bookings = int(cur.fetchone()["cnt"])

        cur.execute(
            "SELECT COUNT(*) AS cnt FROM bus_passes WHERE created_at >= %s AND created_at < %s",
            (start_utc, end_utc),
        )
        passes_issued = int(cur.fetchone()["cnt"])

        cur.execute(
            """
            INSERT INTO saved_reports (
                report_type, period_start, period_end, total_trips, total_bookings,
                cancelled_bookings, total_revenue_paise, passes_issued, generated_by
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                report_type, period_start, period_end, total_trips, total_bookings,
                cancelled_bookings, total_revenue_paise, passes_issued, admin["id"],
            ),
        )
        report_id = cur.lastrowid
        conn.commit()

    return (
        jsonify(
            {
                "id": report_id,
                "report_type": report_type,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "total_trips": total_trips,
                "total_bookings": total_bookings,
                "cancelled_bookings": cancelled_bookings,
                "total_revenue_paise": total_revenue_paise,
                "passes_issued": passes_issued,
                "generated_by": admin["id"],
                "generated_by_name": admin["full_name"],
            }
        ),
        201,
    )


@admin_reports_bp.get("/api/v1/admin/reports/saved")
def list_saved_reports():
    _, err = require_admin()
    if err:
        return err

    where = []
    params = []
    report_type = request.args.get("report_type", "").strip().lower()
    if report_type:
        if report_type not in REPORT_TYPES:
            return jsonify({"error": "report_type must be daily, weekly, or monthly."}), 400
        where.append("sr.report_type = %s")
        params.append(report_type)

    sql = """
        SELECT sr.id, sr.report_type, sr.period_start, sr.period_end,
               sr.total_trips, sr.total_bookings, sr.cancelled_bookings,
               sr.total_revenue_paise, sr.passes_issued,
               u.full_name AS generated_by_name, sr.created_at
        FROM saved_reports sr
        JOIN users u ON u.id = sr.generated_by
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY sr.id DESC"

    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()

    for row in rows:
        row["period_start"] = row["period_start"].isoformat()
        row["period_end"] = row["period_end"].isoformat()
        row["total_revenue_paise"] = int(row["total_revenue_paise"])
        row["created_at"] = row["created_at"].strftime("%Y-%m-%dT%H:%M:%SZ")

    if request.args.get("format", "").strip().lower() == "csv":
        buf = io.StringIO()
        headers = [
            "id", "report_type", "period_start", "period_end",
            "total_trips", "total_bookings", "cancelled_bookings",
            "total_revenue_paise", "passes_issued", "generated_by_name", "created_at",
        ]
        writer = csv.DictWriter(buf, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)
        return Response(
            buf.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=saved-reports.csv"},
        )

    return jsonify({"items": rows})