"""Admin dashboard and report endpoints (one file = one job).

- GET /api/v1/admin/dashboard          -> live totals for Admin home screen
- GET /api/v1/admin/reports/occupancy  -> seats booked vs total_seats per trip (?date=)
- GET /api/v1/admin/reports/bookings   -> detailed bookings (?date=&format=csv)
"""

import csv
import io
from datetime import date
from flask import Blueprint, Response, jsonify, request

from app import get_connection, get_current_user

admin_reports_bp = Blueprint("admin_reports", __name__)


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
        SELECT bk.id, bk.booking_code, bk.passenger_name, u.email AS account_email,
               r.route_no, bu.registration_no, tr.trip_date, bk.seat_no,
               fs.name AS from_stop, ts.name AS to_stop,
               bk.fare_paise, bk.status, bk.created_at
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
            "id", "booking_code", "passenger_name", "account_email",
            "route_no", "registration_no", "trip_date", "seat_no",
            "from_stop", "to_stop", "fare_paise", "status", "created_at",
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