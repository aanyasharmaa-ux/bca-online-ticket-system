
import json
import os
import urllib.request
from dotenv import load_dotenv

from flask import Blueprint, request, jsonify, session

from driver_module.database import get_db_connection


# ==================================================
# LOAD ENVIRONMENT
# ==================================================

load_dotenv()


# ==================================================
# DRIVER AI ASSISTANT BLUEPRINT
# ==================================================

driver_assistant_bp = Blueprint(
    "driver_assistant",
    __name__,
    url_prefix="/api/v1/driver-assistant"
)


# ==================================================
# GEMINI CONFIGURATION
# ==================================================

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

GEMINI_MODEL = "gemini-2.5-flash"

GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    + GEMINI_MODEL
    + ":generateContent?key="
    + GEMINI_API_KEY
)


# ==================================================
# DRIVER AUTHENTICATION
# ==================================================

def driver_logged_in():

    return bool(
        session.get("driver_id")
        and session.get("driver_role") == "driver"
    )


# ==================================================
# GET LOGGED-IN DRIVER'S TRANSIT INFORMATION
# ==================================================

def get_driver_context(driver_id):

    connection = get_db_connection()
    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # Assigned trips, bus, route and conductor

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                t.trip_date,
                t.departure_time,
                t.status,

                b.name AS bus_name,
                b.registration_no,
                b.bus_type,
                b.seat_type,
                b.total_seats,

                r.name AS route_name,
                r.route_no,

                c.full_name AS conductor_name,
                c.mobile AS conductor_mobile,

                tl.current_stop_seq,
                current_stop.name AS current_station

            FROM trips t

            LEFT JOIN buses b
                ON t.bus_id = b.id

            LEFT JOIN routes r
                ON t.route_id = r.id

            LEFT JOIN users c
                ON t.conductor_id = c.id
                AND c.role = 'conductor'

            LEFT JOIN trip_locations tl
                ON t.id = tl.trip_id

            LEFT JOIN route_stops current_rs
                ON current_rs.route_id = t.route_id
                AND current_rs.seq = tl.current_stop_seq

            LEFT JOIN stops current_stop
                ON current_stop.id = current_rs.stop_id

            WHERE t.driver_id = %s

            ORDER BY
                t.trip_date DESC,
                t.departure_time DESC
        """, (driver_id,))

        trips = cursor.fetchall()

        # Assigned route stations

        cursor.execute("""
            SELECT
                t.id AS trip_id,
                r.name AS route_name,
                rs.seq AS stop_sequence,
                s.name AS stop_name

            FROM trips t

            JOIN routes r
                ON t.route_id = r.id

            JOIN route_stops rs
                ON r.id = rs.route_id

            JOIN stops s
                ON rs.stop_id = s.id

            WHERE t.driver_id = %s

            ORDER BY t.id, rs.seq
        """, (driver_id,))

        stops = cursor.fetchall()

        return {
            "driver_name": session.get("driver_name"),
            "assigned_trips": trips,
            "route_stations": stops
        }

    finally:

        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# BUILD GEMINI PROMPT
# ==================================================

def build_driver_prompt(question, context):

    return f"""
You are TransitOS Driver AI Assistant.

You help authenticated bus drivers use the TransitOS system.

DRIVER INFORMATION:
{json.dumps(context, default=str, ensure_ascii=False)}

INSTRUCTIONS:

1. Answer in simple, clear English.
2. Explain bus assignments, routes, stations,
   schedules, conductor details and trip status.
3. Use the driver's actual assigned information above.
4. Never invent a trip, bus, route, station,
   time or conductor.
5. If information is unavailable, clearly say so.
6. Do not reveal information belonging to other drivers.
7. Explain how to use the TransitOS driver module.
8. You cannot start or complete trips yourself.
9. The driver must use the appropriate dashboard button.
10. Never claim that you updated a station or changed a trip.
11. Keep answers helpful and reasonably concise.

DRIVER'S QUESTION:
{question}
"""


# ==================================================
# ASK GEMINI
# ==================================================

def ask_gemini(prompt):

    if not GEMINI_API_KEY:
        return None

    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.3,
            "maxOutputTokens": 700
        }
    }

    request_data = json.dumps(payload).encode("utf-8")

    req = urllib.request.Request(
        GEMINI_URL,
        data=request_data,
        headers={
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:

        with urllib.request.urlopen(req, timeout=30) as response:

            result = json.loads(
                response.read().decode("utf-8")
            )

        answer = (
            result.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )

        return answer.strip() or None

    except Exception as error:

        print("Driver Gemini Error:", error)

        return None


# ==================================================
# BUILT-IN DRIVER SMART REPLIES
# ==================================================

def build_driver_smart_reply(question, context):

    q = question.lower()

    trips = context.get("assigned_trips", [])
    stops = context.get("route_stations", [])

    driver_name = context.get("driver_name") or "Driver"

    # ------------------------------------------
    # DRIVER GREETING
    # ------------------------------------------

        # DRIVER GREETING

    if (
        q.strip() in ("hi", "hello", "hey")
        or q.strip().startswith((
            "good morning",
            "good afternoon",
            "good evening"
        ))
    ):
        return (
            f"Hello {driver_name}!\n"
            "Welcome to TransitOS Driver Assistant.\n"
            "You can ask me about your assigned bus, "
            "route, stations, conductor and trip status."
        )

    # ------------------------------------------
    # NO ASSIGNED TRIPS
    # ------------------------------------------

    if not trips:

        return (
            "You currently have no assigned trips "
            "in TransitOS.\n"
            "Please contact the administrator for "
            "your trip assignment."
        )

    # ------------------------------------------
    # ASSIGNED BUS
    # ------------------------------------------

    if any(word in q for word in (
        "bus", "registration", "vehicle", "number plate"
    )):

        lines = []

        for trip in trips[:5]:

            lines.append(
                f"Trip ID: {trip.get('trip_id')}\n"
                f"Bus: {trip.get('bus_name') or 'Not assigned'}\n"
                f"Registration: {trip.get('registration_no') or 'Not available'}\n"
                f"Bus Type: {trip.get('bus_type') or 'Not available'}\n"
                f"Seats: {trip.get('total_seats') or 'Not available'}"
            )

        return (
            "Your assigned bus information:\n\n"
            + "\n\n".join(lines)
        )

    # ------------------------------------------
    # CONDUCTOR INFORMATION
    # ------------------------------------------

    if "conductor" in q:

        trip = trips[0]

        name = trip.get("conductor_name")
        mobile = trip.get("conductor_mobile")

        if not name:
            return "No conductor is currently assigned to your latest trip."

        return (
            "Your assigned conductor:\n"
            f"Name: {name}\n"
            f"Mobile: {mobile or 'Not available'}"
        )

    # ------------------------------------------
    # CURRENT STATION
    # ------------------------------------------

    if any(word in q for word in (
        "current station", "current stop",
        "where am i", "current location"
    )):

        trip = trips[0]

        station = trip.get("current_station")

        if not station:
            return (
                "Your current station has not been "
                "updated in TransitOS yet."
            )

        return (
            f"Your latest recorded station is: {station}\n"
            f"Trip ID: {trip.get('trip_id')}"
        )

    # ------------------------------------------
    # ROUTE INFORMATION
    # ------------------------------------------

    if any(word in q for word in (
        "route", "station", "stop", "stops",
        "where does", "route details"
    )):

        if not stops:
            return "No assigned route stations were found."

        lines = []

        for stop in stops:

            lines.append(
                f"{stop.get('stop_sequence')}. "
                f"{stop.get('stop_name')}"
            )

        return (
            "Your assigned route stations:\n\n"
            + "\n".join(lines)
        )

    # ------------------------------------------
    # TRIP STATUS
    # ------------------------------------------

    if any(word in q for word in (
        "status", "running", "completed",
        "started", "trip condition"
    )):

        lines = []

        for trip in trips[:5]:

            lines.append(
                f"Trip ID: {trip.get('trip_id')}\n"
                f"Route: {trip.get('route_name') or 'Not assigned'}\n"
                f"Status: {trip.get('status') or 'Unknown'}"
            )

        return (
            "Your trip status:\n\n"
            + "\n\n".join(lines)
        )

    # ------------------------------------------
    # SCHEDULE AND TIMING
    # ------------------------------------------

    if any(word in q for word in (
        "schedule", "timing", "departure",
        "time", "when", "date"
    )):

        lines = []

        for trip in trips[:5]:

            lines.append(
                f"Trip ID: {trip.get('trip_id')}\n"
                f"Date: {trip.get('trip_date')}\n"
                f"Departure: {trip.get('departure_time')}\n"
                f"Route: {trip.get('route_name') or 'Not assigned'}\n"
                f"Status: {trip.get('status')}"
            )

        return (
            "Your assigned trip schedules:\n\n"
            + "\n\n".join(lines)
        )

    # ------------------------------------------
    # TRIP MANAGEMENT HELP
    # ------------------------------------------

    if any(word in q for word in (
        "start", "complete", "finish",
        "delay", "management"
    )):

        return (
            "TransitOS Trip Management Help:\n"
            "1. Open your Driver Dashboard.\n"
            "2. Go to Trip Management.\n"
            "3. Select your assigned trip.\n"
            "4. Use the appropriate button to start "
            "or complete your trip.\n"
            "5. Update delay information when required.\n"
            "The AI assistant cannot change trip status for you."
        )

    # ------------------------------------------
    # DEFAULT RESPONSE
    # ------------------------------------------

    return (
        f"Hello {driver_name}! I am your TransitOS Driver Assistant.\n\n"
        "You can ask me about:\n"
        "• My assigned bus\n"
        "• My assigned route and stations\n"
        "• My conductor\n"
        "• My current station\n"
        "• My trip status\n"
        "• My trip schedules\n"
        "• Starting or completing a trip\n"
        "• Trip management"
    )


# ==================================================
# DRIVER AI ASSISTANT API
# POST /api/v1/driver-assistant/ask
# ==================================================

@driver_assistant_bp.route("/ask", methods=["POST"])
def driver_assistant_ask():

    # ------------------------------------------
    # CHECK DRIVER LOGIN
    # ------------------------------------------

    if not driver_logged_in():

        return jsonify({
            "success": False,
            "error": "Please login as a driver first."
        }), 401

    # ------------------------------------------
    # READ QUESTION
    # ------------------------------------------

    data = request.get_json(silent=True) or {}

    question = data.get("question", "")

    if not isinstance(question, str):

        return jsonify({
            "success": False,
            "error": "Invalid question."
        }), 400

    question = question.strip()

    if not question or len(question) > 300:

        return jsonify({
            "success": False,
            "error": "Please enter a question (maximum 300 characters)."
        }), 400

    # ------------------------------------------
    # GET DRIVER INFORMATION
    # ------------------------------------------

    try:

        context = get_driver_context(
            session["driver_id"]
        )

        # ------------------------------------------
        # GENERATE GEMINI RESPONSE
        # ------------------------------------------

        prompt = build_driver_prompt(
            question,
            context
        )

        answer = ask_gemini(prompt)

        if answer:

            return jsonify({
                "success": True,
                "answer": answer,
                "source": "gemini"
            })

        # ------------------------------------------
        # GEMINI UNAVAILABLE: SMART REPLY
        # ------------------------------------------

        answer = build_driver_smart_reply(
            question,
            context
        )

        return jsonify({
            "success": True,
            "answer": answer,
            "source": "live_db"
        })

    except Exception as error:

        print("Driver Assistant Error:", error)

        return jsonify({
            "success": False,
            "error": "Unable to retrieve driver information right now."
        }), 500
