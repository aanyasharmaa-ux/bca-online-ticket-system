
"""
TransitOS Conductor AI Assistant.

- POST /api/v1/assistant/ask
- Uses live TiDB Cloud data.
- Uses Gemini 2.5 Flash when GEMINI_API_KEY is configured.
- Falls back to built-in smart replies.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request, session
from database import get_db_connection

assistant_bp = Blueprint("assistant", __name__)

IST = timezone(timedelta(hours=5, minutes=30))


def get_connection():
    return get_db_connection()


def to_ist_text(dt_val):
    if not dt_val:
        return "-"
    if dt_val.tzinfo is None:
        dt_val = dt_val.replace(tzinfo=UTC)
    return dt_val.astimezone(IST).strftime("%I:%M %p IST")


def format_rupees(paise):
    amount = int(paise or 0)
    return (
        f"₹{amount // 100}"
        if amount % 100 == 0
        else f"₹{amount / 100:.2f}"
    )


def find_stops_in_text(stops, q_lower):
    hits = []

    for stop in stops:
        pos = q_lower.find(stop["name"].lower())
        if pos != -1:
            hits.append((pos, stop))

    if len(hits) < 2:
        matched_ids = {stop["id"] for _, stop in hits}

        for raw_word in q_lower.split():
            word = raw_word.strip("?,.!")
            if len(word) < 4:
                continue

            for stop in stops:
                if (
                    stop["id"] not in matched_ids
                    and word in stop["name"].lower()
                ):
                    hits.append((q_lower.find(word), stop))
                    matched_ids.add(stop["id"])
                    break

    hits.sort(key=lambda item: item[0])
    return [stop for _, stop in hits[:2]]


def lookup_fare_answer(cur, stops, q_lower):
    pair = find_stops_in_text(stops, q_lower)

    if len(pair) < 2:
        return None

    from_stop, to_stop = pair[0], pair[1]

    cur.execute(
        """
        SELECT r.route_no, r.name AS route_name,
               (t.minutes_from_origin - f.minutes_from_origin) AS mins,
               GREATEST(
                   r.min_fare_paise,
                   t.fare_from_origin_paise - f.fare_from_origin_paise
               ) AS fare_paise
        FROM route_stops f
        JOIN route_stops t
            ON t.route_id = f.route_id AND f.seq < t.seq
        JOIN routes r ON r.id = f.route_id
        WHERE f.stop_id = %s
          AND t.stop_id = %s
          AND r.is_active = TRUE
        """,
        (from_stop["id"], to_stop["id"]),
    )

    rows = cur.fetchall()

    if not rows:
        return (
            f"No direct route found from {from_stop['name']} "
            f"to {to_stop['name']}."
        )

    lines = [
        f"• {row['route_no']} ({row['route_name']}): "
        f"{format_rupees(row['fare_paise'])}, ~{row['mins']} mins"
        for row in rows
    ]

    return (
        f"Live fare from {from_stop['name']} to {to_stop['name']}:\n"
        + "\n".join(lines)
    )


def build_live_summary(cur):
    today = datetime.now(IST).date()

    cur.execute(
        """
        SELECT id, name
        FROM stops
        WHERE is_active = TRUE
        ORDER BY id
        """
    )
    stops = cur.fetchall()

    cur.execute(
        """
        SELECT route_no, name
        FROM routes
        WHERE is_active = TRUE
        ORDER BY id
        """
    )
    routes = cur.fetchall()

    cur.execute(
        """
        SELECT
            r.route_no,
            b.name AS bus_name,
            b.has_ac,
            t.departure_time,
            t.status
        FROM trips t
        JOIN routes r ON r.id = t.route_id
        JOIN buses b ON b.id = t.bus_id
        WHERE t.trip_date = %s
          AND t.status != 'cancelled'
        ORDER BY t.departure_time
        """,
        (today,),
    )
    trips = cur.fetchall()

    return today, stops, routes, trips


def ask_gemini(question, context_text):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()

    if not api_key:
        return None

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"gemini-2.5-flash:generateContent?key={api_key}"
    )

    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "You are the friendly TransitOS Conductor "
                            "Assistant. Answer briefly using ONLY this "
                            "live database information:\n"
                            f"{context_text}\n\n"
                            f"Conductor question: {question}"
                        )
                    }
                ]
            }
        ]
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            data = json.loads(response.read().decode("utf-8"))

        return data["candidates"][0]["content"]["parts"][0]["text"].strip()

    except (
        urllib.error.URLError,
        KeyError,
        IndexError,
        ValueError,
    ):
        return None


def build_smart_reply(cur, question, summary):
    q = question.lower()
    today, stops, routes, trips = summary

    if any(word in q for word in (
        "fare", "price", "cost", "ticket", "from ", " to "
    )):
        fare_answer = lookup_fare_answer(cur, stops, q)

        if fare_answer:
            return fare_answer

    if any(word in q for word in (
        "pass", "college", "student", "green", "monthly", "quarterly"
    )):
        return (
            "TransitOS Bus Pass Information:\n"
            "• Student Pass: 100% concession.\n"
            "• Women Card: 50% concession.\n"
            "• Himcard: 5% general concession.\n"
            "• Senior Citizen Himcard: 15% concession.\n"
            "Always verify the QR code and validity before applying "
            "a concession."
        )

    if any(word in q for word in (
        "book", "seat", "women", "cancel", "qr", "boarding"
    )):
        return (
            "Conductor Assistance:\n"
            "1. Open your assigned trip.\n"
            "2. Use the ticket booking section for onboard bookings.\n"
            "3. Scan passenger ticket QR codes for verification.\n"
            "4. Verify pass QR codes and their validity.\n"
            "5. Mark passengers as boarded after verification."
        )

    if any(word in q for word in (
        "admin", "conductor", "assign", "report"
    )):
        return (
            "Conductor Portal Help:\n"
            "• Check your assigned trips.\n"
            "• View passenger and seat availability.\n"
            "• Verify tickets and passes.\n"
            "• Update trip status and delay information.\n"
            "• Update bus location."
        )

    if any(word in q for word in (
        "bus", "trip", "today", "time", "timing", "schedule", "when"
    )):
        if not trips:
            return (
                f"No trips are scheduled for today "
                f"({today.isoformat()})."
            )

        lines = [
            f"• {trip['route_no']} · {trip['bus_name']} "
            f"({'AC' if trip['has_ac'] else 'Non-AC'}) "
            f"at {to_ist_text(trip['departure_time'])} "
            f"[{trip['status']}]"
            for trip in trips[:6]
        ]

        return (
            f"Today's scheduled buses ({today.isoformat()}):\n"
            + "\n".join(lines)
        )

    if any(word in q for word in (
        "route", "stop", "where", "shimla", "narkanda", "chopal", "theog"
    )):
        lines = [
            f"• {route['route_no']}: {route['name']}"
            for route in routes
        ]

        return (
            f"Active routes across {len(stops)} stops:\n"
            + "\n".join(lines)
        )

    return (
        "Hi! I am your TransitOS Conductor Assistant.\n"
        "You can ask me about:\n"
        "• Today's buses and timings\n"
        "• Fare between two stops\n"
        "• Passenger boarding\n"
        "• Ticket and pass verification\n"
        "• Seat availability\n"
        "• Trip status and location"
    )


@assistant_bp.post("/api/v1/assistant/ask")
def ask_assistant():

    if not session.get("conductor_id"):
        return jsonify({"error": "Conductor login required."}), 401

    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()

    if not question or len(question) > 300:
        return jsonify({
            "error": "Please enter a question (max 300 characters)."
        }), 400

    conn = get_connection()
    cur = None

    try:
        cur = conn.cursor(dictionary=True)

        summary = build_live_summary(cur)
        today, stops, routes, trips = summary

        context = (
            f"Date: {today.isoformat()}\n"
            f"Routes: {', '.join(r['route_no'] + ' ' + r['name'] for r in routes)}\n"
            f"Stops: {', '.join(s['name'] for s in stops)}\n"
            f"Today's trips: {len(trips)}"
        )

        ai_text = ask_gemini(question, context)

        if ai_text:
            return jsonify({
                "answer": ai_text,
                "source": "gemini"
            })

        return jsonify({
            "answer": build_smart_reply(cur, question, summary),
            "source": "live_db"
        })

    except Exception:
        return jsonify({
            "error": "Unable to process your question right now."
        }), 500

    finally:
        if cur:
            cur.close()
        conn.close()
