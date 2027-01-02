
from functools import wraps
from datetime import date

from flask import (
    Blueprint,
    request,
    jsonify,
    session,
    render_template,
    redirect
)

from werkzeug.security import check_password_hash

from driver_module.database import get_db_connection
from driver_module.driver_assistant import driver_assistant_bp


# ==================================================
# DRIVER BLUEPRINT
# ==================================================

driver_bp = Blueprint(
    "driver",
    __name__,
    url_prefix="/driver",
    template_folder="templates",
    static_folder="static",
    static_url_path="/static"
)

driver_bp.register_blueprint(driver_assistant_bp)


# ==================================================
# HELPER: DRIVER LOGIN REQUIRED
# ==================================================

def driver_required(func):

    @wraps(func)
    def wrapper(*args, **kwargs):

        if not session.get("driver_id"):
            return jsonify({
                "success": False,
                "message": "Please login first."
            }), 401

        return func(*args, **kwargs)

    return wrapper


# ==================================================
# DRIVER FRONTEND PAGE ROUTES
# ==================================================

@driver_bp.route("/dashboard-page")
@driver_required
def dashboard_page():

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                COUNT(*) AS total_trips,

                COALESCE(SUM(
                    CASE
                        WHEN status = 'running' THEN 1
                        ELSE 0
                    END
                ), 0) AS running_trips,

                COALESCE(SUM(
                    CASE
                        WHEN status = 'completed' THEN 1
                        ELSE 0
                    END
                ), 0) AS completed_trips,

                COALESCE(SUM(
                    CASE
                        WHEN status = 'scheduled' THEN 1
                        ELSE 0
                    END
                ), 0) AS scheduled_trips

            FROM trips

            WHERE driver_id = %s

        """, (session["driver_id"],))

        summary = cursor.fetchone()

        return render_template(
            "driver_dashboard.html",
            driver_name=session.get("driver_name", "Driver"),
            summary=summary
        )

    finally:

        if cursor:
            cursor.close()

        connection.close()


@driver_bp.route("/bus-page/<int:trip_id>")
@driver_required
def bus_page(trip_id):

    return render_template(
        "driver_bus.html",
        trip_id=trip_id
    )


@driver_bp.route("/route-page/<int:trip_id>")
@driver_required
def route_page(trip_id):

    return render_template(
        "driver_route.html",
        trip_id=trip_id
    )


@driver_bp.route("/schedules-page")
@driver_required
def schedules_page():

    return render_template("driver_schedules.html")


@driver_bp.route("/trip-page/<int:trip_id>")
@driver_required
def trip_page(trip_id):

    return render_template(
        "driver_trip_details.html",
        trip_id=trip_id
    )


@driver_bp.route("/update-station-page/<int:trip_id>")
@driver_required
def update_station_page(trip_id):

    return render_template(
        "driver_update_station.html",
        trip_id=trip_id
    )


@driver_bp.route("/trip-control-page/<int:trip_id>")
@driver_required
def trip_control_page(trip_id):

    return render_template(
        "driver_trip_control.html",
        trip_id=trip_id
    )


# ==================================================
# DRIVER REPORTS PAGE
# ==================================================

@driver_bp.route("/reports-page")
@driver_required
def reports_page():

    return render_template("driver_reports.html")


# ==================================================
# 1. DRIVER LOGIN
# ==================================================

@driver_bp.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "GET":
        return render_template("driver_login.html")

    data = request.get_json(silent=True) or request.form

    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:

        if request.is_json:
            return jsonify({
                "success": False,
                "message": "Email and password are required."
            }), 400

        return render_template(
            "driver_login.html",
            error="Email and password are required."
        )

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                id,
                full_name,
                email,
                password_hash,
                role,
                is_blocked

            FROM users

            WHERE email = %s
              AND role = 'driver'

            LIMIT 1
        """, (email,))

        driver = cursor.fetchone()

        error = None

        if not driver:
            error = "Invalid driver email or password."

        elif driver["is_blocked"]:
            error = "Your account has been blocked."

        elif not check_password_hash(
            driver["password_hash"], password
        ):
            error = "Invalid driver email or password."

        if error:

            if request.is_json:
                return jsonify({
                    "success": False,
                    "message": error
                }), 401

            return render_template(
                "driver_login.html",
                error=error
            )

        session["driver_id"] = driver["id"]
        session["driver_name"] = driver["full_name"]
        session["driver_role"] = "driver"

        if request.is_json:

            return jsonify({
                "success": True,
                "message": "Driver login successful.",

                "driver": {
                    "id": driver["id"],
                    "name": driver["full_name"],
                    "email": driver["email"]
                },

                "dashboard_url": "/driver/dashboard-page"
            })

        return redirect("/driver/dashboard-page")

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 2. DRIVER DASHBOARD API
# ==================================================

@driver_bp.route("/dashboard", methods=["GET"])
@driver_required
def dashboard():

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.id AS bus_id,
                b.name AS bus_name,
                b.registration_no,
                b.bus_type,
                b.seat_type,
                b.total_seats,

                r.id AS route_id,
                r.route_no,
                r.name AS route_name,

                c.id AS conductor_id,
                c.full_name AS conductor_name,
                c.mobile AS conductor_mobile

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            LEFT JOIN users c
                ON t.conductor_id = c.id
                AND c.role = 'conductor'

            WHERE t.driver_id = %s

            ORDER BY
                t.trip_date DESC,
                t.departure_time DESC

        """, (session["driver_id"],))

        trips = cursor.fetchall()

        return jsonify({

            "success": True,

            "driver": {
                "id": session["driver_id"],
                "name": session["driver_name"]
            },

            "total_assigned_trips": len(trips),
            "trips": trips

        })

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 3. VIEW ASSIGNED BUS DETAILS
# ==================================================

@driver_bp.route("/my-bus/<int:trip_id>", methods=["GET"])
@driver_required
def my_bus(trip_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                b.id AS bus_id,
                b.name AS bus_name,
                b.registration_no AS registration_number,
                b.bus_type,
                b.seat_type AS seating_type,
                b.total_seats,

                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status

            FROM trips t

            INNER JOIN buses b
                ON t.bus_id = b.id

            WHERE t.id = %s
              AND t.driver_id = %s

            LIMIT 1

        """, (trip_id, session["driver_id"]))

        bus = cursor.fetchone()

        if not bus:

            return jsonify({
                "success": False,
                "message": "No assigned bus found for this trip."
            }), 404

        return jsonify({
            "success": True,
            "bus": bus
        })

    except Exception as e:

        print("MY BUS API ERROR:", str(e))

        return jsonify({
            "success": False,
            "message": "Unable to retrieve bus details."
        }), 500

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 4. VIEW ASSIGNED ROUTE AND STATIONS
# ==================================================

@driver_bp.route("/my-route/<int:trip_id>", methods=["GET"])
@driver_required
def my_route(trip_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                r.id AS route_id,
                r.route_no,
                r.name AS route_name

            FROM trips t

            JOIN routes r
                ON t.route_id = r.id

            WHERE t.id = %s
              AND t.driver_id = %s

        """, (trip_id, session["driver_id"]))

        route = cursor.fetchone()

        if not route:

            return jsonify({
                "success": False,
                "message": "Assigned route not found."
            }), 404

        cursor.execute("""
            SELECT
                rs.seq,
                s.id AS stop_id,
                s.name AS stop_name,
                s.name_hi,
                s.landmark,
                rs.minutes_from_origin,
                CAST(rs.distance_km AS DOUBLE) AS distance_km

            FROM route_stops rs

            JOIN stops s
                ON rs.stop_id = s.id

            WHERE rs.route_id = %s

            ORDER BY rs.seq ASC

        """, (route["route_id"],))

        stops = cursor.fetchall()

        return jsonify({

            "success": True,
            "route": route,
            "total_stops": len(stops),
            "stops": stops

        })

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 5. VIEW TRIP SCHEDULES
# ==================================================

@driver_bp.route("/my-schedules", methods=["GET"])
@driver_required
def my_schedules():

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.name AS bus_name,
                b.registration_no,

                r.name AS route_name,
                r.route_no,

                c.id AS conductor_id,
                c.full_name AS conductor_name,
                c.mobile AS conductor_mobile

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            LEFT JOIN users c
                ON t.conductor_id = c.id
                AND c.role = 'conductor'

            WHERE t.driver_id = %s

            ORDER BY
                t.trip_date ASC,
                t.departure_time ASC

        """, (session["driver_id"],))

        schedules = cursor.fetchall()

        return jsonify({

            "success": True,
            "total_schedules": len(schedules),
            "schedules": schedules

        })

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 6. VIEW COMPLETE DETAILS OF ONE TRIP
# ==================================================

@driver_bp.route("/my-trip/<int:trip_id>")
@driver_required
def my_trip(trip_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.id AS bus_id,
                b.name AS bus_name,
                b.registration_no,
                b.bus_type,
                b.seat_type,
                b.total_seats,

                r.id AS route_id,
                r.name AS route_name,
                r.route_no,

                c.id AS conductor_id,
                c.full_name AS conductor_name,
                c.mobile AS conductor_mobile

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            LEFT JOIN users c
                ON t.conductor_id = c.id
                AND c.role = 'conductor'

            WHERE t.id = %s
              AND t.driver_id = %s

        """, (trip_id, session["driver_id"]))

        trip = cursor.fetchone()

        if not trip:

            return jsonify({
                "success": False,
                "message": "Trip not found or not assigned to you."
            }), 404

        return jsonify({
            "success": True,
            "trip": trip
        })

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 7. UPDATE CURRENT TRIP STATION
# ==================================================

@driver_bp.route(
    "/update-station/<int:trip_id>",
    methods=["POST"]
)
@driver_required
def update_station(trip_id):

    data = request.get_json(silent=True) or {}

    current_stop_seq = data.get("current_stop_seq")

    if current_stop_seq is None:

        return jsonify({
            "success": False,
            "message": "Please select the current station."
        }), 400

    try:

        current_stop_seq = int(current_stop_seq)

        if current_stop_seq < 1:
            raise ValueError

    except (ValueError, TypeError):

        return jsonify({
            "success": False,
            "message": "Invalid station sequence."
        }), 400

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id,
                t.route_id

            FROM trips t

            WHERE t.id = %s
              AND t.driver_id = %s
              AND t.status = 'running'

        """, (trip_id, session["driver_id"]))

        trip = cursor.fetchone()

        if not trip:

            return jsonify({
                "success": False,
                "message": "No running trip found for this driver."
            }), 404

        cursor.execute("""
            SELECT
                rs.seq,
                s.id AS stop_id,
                s.name AS stop_name,
                s.lat,
                s.lng

            FROM route_stops rs

            JOIN stops s
                ON rs.stop_id = s.id

            WHERE rs.route_id = %s
              AND rs.seq = %s

        """, (trip["route_id"], current_stop_seq))

        stop = cursor.fetchone()

        if not stop:

            return jsonify({
                "success": False,
                "message": "Selected station does not belong to this route."
            }), 400

        cursor.execute("""
            INSERT INTO trip_locations (
                trip_id, lat, lng, speed_kmh, traffic_status,
                current_stop_seq, updated_by
            )
            VALUES (%s, %s, %s, 32, 'clear', %s, %s)
            ON DUPLICATE KEY UPDATE
                lat = VALUES(lat),
                lng = VALUES(lng),
                current_stop_seq = VALUES(current_stop_seq),
                updated_by = VALUES(updated_by)
        """, (
            trip_id,
            stop["lat"],
            stop["lng"],
            current_stop_seq,
            session["driver_id"]
        ))

        connection.commit()

        return jsonify({

            "success": True,
            "message": "Current station updated successfully.",

            "station": {
                "sequence": stop["seq"],
                "stop_id": stop["stop_id"],
                "stop_name": stop["stop_name"]
            }

        })

    except Exception:

        connection.rollback()
        raise

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 8. START TRIP
# ==================================================

@driver_bp.route(
    "/start-trip/<int:trip_id>",
    methods=["POST"]
)
@driver_required
def start_trip(trip_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor()

        cursor.execute("""
            UPDATE trips

            SET status = 'running'

            WHERE id = %s
              AND driver_id = %s
              AND status = 'scheduled'

        """, (
            trip_id,
            session["driver_id"]
        ))

        if cursor.rowcount == 0:

            connection.rollback()

            return jsonify({
                "success": False,
                "message": "Trip cannot be started. Check the trip assignment and current status."
            }), 400

        cursor.execute("""
            SELECT s.lat, s.lng
            FROM trips t
            JOIN route_stops rs ON rs.route_id = t.route_id AND rs.seq = 1
            JOIN stops s ON s.id = rs.stop_id
            WHERE t.id = %s
            LIMIT 1
        """, (trip_id,))
        first_stop = cursor.fetchone()
        if first_stop:
            cursor.execute("""
                INSERT IGNORE INTO trip_locations (
                    trip_id, lat, lng, speed_kmh, traffic_status,
                    current_stop_seq, updated_by
                )
                VALUES (%s, %s, %s, 32, 'clear', 1, %s)
            """, (trip_id, first_stop[0], first_stop[1], session["driver_id"]))

        connection.commit()

        return jsonify({

            "success": True,
            "message": "Trip started successfully.",
            "trip_id": trip_id,
            "status": "running"

        })

    except Exception:

        connection.rollback()
        raise

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 9. END TRIP
# ==================================================

@driver_bp.route(
    "/end-trip/<int:trip_id>",
    methods=["POST"]
)
@driver_required
def end_trip(trip_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor()

        cursor.execute("""
            UPDATE trips

            SET status = 'completed'

            WHERE id = %s
              AND driver_id = %s
              AND status = 'running'

        """, (
            trip_id,
            session["driver_id"]
        ))

        if cursor.rowcount == 0:

            connection.rollback()

            return jsonify({
                "success": False,
                "message": "Trip cannot be completed. Check the trip assignment and current status."
            }), 400

        connection.commit()

        return jsonify({

            "success": True,
            "message": "Trip completed successfully.",
            "trip_id": trip_id,
            "status": "completed"

        })

    except Exception:

        connection.rollback()
        raise

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# 10. DRIVER REPORTS
# ==================================================

@driver_bp.route("/reports", methods=["GET"])
@driver_required
def driver_reports():

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")

    try:

        if start_date:
            date.fromisoformat(start_date)

        if end_date:
            date.fromisoformat(end_date)

        if start_date and end_date and start_date > end_date:

            return jsonify({
                "success": False,
                "message": "Start date cannot be after end date."
            }), 400

    except ValueError:

        return jsonify({
            "success": False,
            "message": "Invalid date format. Use YYYY-MM-DD."
        }), 400

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        query = """
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.name AS bus_name,
                b.registration_no,

                r.name AS route_name,
                r.route_no

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            WHERE t.driver_id = %s
        """

        params = [session["driver_id"]]

        if start_date:

            query += " AND t.trip_date >= %s"
            params.append(start_date)

        if end_date:

            query += " AND t.trip_date <= %s"
            params.append(end_date)

        query += """
            ORDER BY
                t.trip_date DESC,
                t.departure_time DESC
        """

        cursor.execute(query, tuple(params))

        trips = cursor.fetchall()

        total_trips = len(trips)

        completed_trips = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "completed"
        )

        running_trips = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "running"
        )

        scheduled_trips = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "scheduled"
        )

        # Monthly summary

        cursor.execute("""
            SELECT
                DATE_FORMAT(t.trip_date, '%Y-%m') AS month,

                COUNT(*) AS total_trips,

                SUM(
                    CASE
                        WHEN t.status = 'completed' THEN 1
                        ELSE 0
                    END
                ) AS completed_trips,

                SUM(
                    CASE
                        WHEN t.status = 'running' THEN 1
                        ELSE 0
                    END
                ) AS running_trips,

                SUM(
                    CASE
                        WHEN t.status = 'scheduled' THEN 1
                        ELSE 0
                    END
                ) AS scheduled_trips

            FROM trips t

            WHERE t.driver_id = %s

            GROUP BY DATE_FORMAT(t.trip_date, '%Y-%m')

            ORDER BY month DESC

        """, (session["driver_id"],))

        monthly_summary = cursor.fetchall()

        return jsonify({

            "success": True,

            "driver": {
                "id": session["driver_id"],
                "name": session["driver_name"]
            },

            "summary": {
                "total_trips": total_trips,
                "completed_trips": completed_trips,
                "running_trips": running_trips,
                "scheduled_trips": scheduled_trips
            },

            "monthly_summary": monthly_summary,

            "trips": trips

        })

    except Exception as e:

        print("DRIVER REPORT ERROR:", str(e))

        return jsonify({
            "success": False,
            "message": "Unable to generate driver reports."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# ==================================================
# 11. DRIVER MONTHLY REPORT
# ==================================================

@driver_bp.route(
    "/monthly-report/<int:year>/<int:month>",
    methods=["GET"]
)
@driver_required
def driver_monthly_report(year, month):

    if year < 2000 or month < 1 or month > 12:

        return jsonify({
            "success": False,
            "message": "Invalid year or month."
        }), 400

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.name AS bus_name,
                b.registration_no,

                r.name AS route_name,
                r.route_no

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            WHERE t.driver_id = %s
              AND YEAR(t.trip_date) = %s
              AND MONTH(t.trip_date) = %s

            ORDER BY
                t.trip_date DESC,
                t.departure_time DESC

        """, (
            session["driver_id"],
            year,
            month
        ))

        trips = cursor.fetchall()

        total = len(trips)

        completed = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "completed"
        )

        running = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "running"
        )

        scheduled = sum(
            1 for trip in trips
            if (trip["status"] or "").lower() == "scheduled"
        )

        return jsonify({

            "success": True,

            "driver": {
                "id": session["driver_id"],
                "name": session["driver_name"]
            },

            "period": {
                "year": year,
                "month": month
            },

            "summary": {
                "total_trips": total,
                "completed_trips": completed,
                "running_trips": running,
                "scheduled_trips": scheduled
            },

            "trips": trips

        })

    except Exception as e:

        print("DRIVER MONTHLY REPORT ERROR:", str(e))

        return jsonify({
            "success": False,
            "message": "Unable to generate monthly report."
        }), 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# ==================================================
# 12. DRIVER LOGOUT
# ==================================================

@driver_bp.route("/logout", methods=["POST"])
@driver_required
def logout():

    session.pop("driver_id", None)
    session.pop("driver_name", None)
    session.pop("driver_role", None)

    return jsonify({
        "success": True,
        "message": "Driver logged out successfully."
    })


# ==================================================
# STANDALONE DRIVER MODULE RUNNER
# ==================================================

if __name__ == "__main__":

    import os

    from flask import Flask
    from jinja2 import ChoiceLoader, FileSystemLoader

    base_dir = os.path.dirname(os.path.abspath(__file__))

    conductor_dir = os.path.join(
        base_dir,
        "..",
        "conductor_module"
    )

    driver_app = Flask(
        __name__,
        static_folder=os.path.join(conductor_dir, "static"),
        static_url_path="/static"
    )

    driver_app.secret_key = "transitos-driver-test-secret"

    driver_app.jinja_loader = ChoiceLoader([

        FileSystemLoader(
            os.path.join(base_dir, "templates")
        ),

        FileSystemLoader(
            os.path.join(conductor_dir, "templates")
        )

    ])

    driver_app.register_blueprint(driver_bp)

    driver_app.run(
        host="127.0.0.1",
        port=5001,
        debug=True
    )
