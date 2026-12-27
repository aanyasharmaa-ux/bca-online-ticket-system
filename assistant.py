"""TransitOS AI Help Assistant endpoint (one file = one job).

- POST /api/v1/assistant/ask -> answers visitor questions using live TiDB Cloud data
  (uses Google Gemini automatically if GEMINI_API_KEY is added in .env).
"""

import json
import os
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from app import get_connection

assistant_bp = Blueprint("assistant", __name__)
IST = timezone(timedelta(hours=5, minutes=30))


def to_ist_text(dt_val):
    if not dt_val:
        return "-"
    ist_dt = dt_val.replace(tzinfo=UTC).astimezone(IST)
    return ist_dt.strftime("%I:%M %p IST")


def format_rupees(paise):
    amount = int(paise or 0)
    return f"₹{amount // 100}" if amount % 100 == 0 else f"₹{amount / 100:.2f}"


def find_stops_in_text(stops, q_lower):
    hits = []
    for s in stops:
        pos = q_lower.find(s["name"].lower())
        if pos != -1:
            hits.append((pos, s))
    if len(hits) < 2:
        matched_ids = {s["id"] for _, s in hits}
        for raw_word in q_lower.split():
            word = raw_word.strip("?,.!")
            if len(word) < 4:
                continue
            for s in stops:
                if s["id"] not in matched_ids and word in s["name"].lower():
                    hits.append((q_lower.find(word), s))
                    matched_ids.add(s["id"])
                    break
    hits.sort(key=lambda item: item[0])
    return [s for _, s in hits[:2]]


def lookup_fare_answer(cur, stops, q_lower):
    pair = find_stops_in_text(stops, q_lower)
    if len(pair) < 2:
        return None
    from_stop, to_stop = pair[0], pair[1]
    cur.execute(
        """
        SELECT r.route_no, r.name AS route_name,
               (t.minutes_from_origin - f.minutes_from_origin) AS mins,
               GREATEST(r.min_fare_paise, t.fare_from_origin_paise - f.fare_from_origin_paise) AS fare_paise
        FROM route_stops f
        JOIN route_stops t ON t.route_id = f.route_id AND f.seq < t.seq
        JOIN routes r ON r.id = f.route_id
        WHERE f.stop_id = %s AND t.stop_id = %s AND r.is_active = TRUE
        """,
        (from_stop["id"], to_stop["id"]),
    )
    rows = cur.fetchall()
    if not rows:
        return f"No direct route found from {from_stop['name']} to {to_stop['name']}."
    lines = [
        f"• {r['route_no']} ({r['route_name']}): {format_rupees(r['fare_paise'])}, ~{r['mins']} mins"
        for r in rows
    ]
    return f"Live fare from {from_stop['name']} to {to_stop['name']}:\n" + "\n".join(lines)


def build_live_summary(cur):
    today = datetime.now(IST).date()
    cur.execute("SELECT id, name FROM stops WHERE is_active = TRUE ORDER BY id")
    stops = cur.fetchall()
    cur.execute("SELECT route_no, name FROM routes WHERE is_active = TRUE ORDER BY id")
    routes = cur.fetchall()
    cur.execute(
        """
        SELECT r.route_no, b.name AS bus_name, b.has_ac, t.departure_time, t.status
        FROM trips t
        JOIN routes r ON r.id = t.route_id
        JOIN buses b ON b.id = t.bus_id
        WHERE t.trip_date = %s AND t.status != 'cancelled'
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
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {
                        "text": (
                            "You are the friendly TransitOS Bus Assistant. Answer briefly using ONLY this live DB info:\n"
                            f"{context_text}\n\nVisitor question: {question}"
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
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (urllib.error.URLError, KeyError, IndexError, ValueError):
        return None


def build_smart_reply(cur, question, summary):
    q = question.lower()
    today, stops, routes, trips = summary

    if any(w in q for w in ("fare", "price", "cost", "ticket", "from ", " to ")):
        fare_ans = lookup_fare_answer(cur, stops, q)
        if fare_ans:
            return fare_ans

    if any(w in q for w in ("pass", "college", "student", "green", "monthly", "quarterly")):
        return (
            "Available Bus Passes in TransitOS:\n"
            "• Monthly (30 days) & Quarterly (90 days)\n"
            "• College Pass (180 days — requires college name & ID)\n"
            "• Green Card (365 days)\n"
            "Sign in -> Bus Passes -> Apply. Once Admin approves, your daily QR unlocks."
        )

    if any(w in q for w in ("book", "seat", "women", "cancel", "qr")):
        return (
            "How to book a seat:\n"
            "1. Sign in as Passenger/Student (click Create Account on Login).\n"
            "2. Pick From Stop, To Stop, Date -> Search Buses -> Select Seat.\n"
            "3. Seats 1–4 marked 'W' are reserved for female passengers.\n"
            "4. Confirm to get your digital QR ticket (or cancel in My Bookings)."
        )

    if any(w in q for w in ("admin", "conductor", "assign", "report")):
        return (
            "Admin Portal Help:\n"
            "• Trips & Schedules: assign any conductor from the DB or click Edit / Reassign anytime.\n"
            "• Reports: generate & save Daily, Weekly, or Monthly reports and download CSV."
        )

    if any(w in q for w in ("bus", "trip", "today", "time", "timing", "schedule", "when")):
        if not trips:
            return f"No trips are scheduled yet for today ({today.isoformat()})."
        lines = [
            f"• {t['route_no']} · {t['bus_name']} ({'AC' if t['has_ac'] else 'Non-AC'}) at {to_ist_text(t['departure_time'])} [{t['status']}]"
            for t in trips[:6]
        ]
        return f"Today's scheduled buses ({today.isoformat()}):\n" + "\n".join(lines)

    if any(w in q for w in ("route", "stop", "where", "shimla", "narkanda", "chopal", "theog")):
        lines = [f"• {r['route_no']}: {r['name']}" for r in routes]
        return f"Active routes across {len(stops)} stops:\n" + "\n".join(lines)

    return (
        "Hi! I am the TransitOS Assistant. Try asking:\n"
        "• Today's buses & timings\n"
        "• Fare from ISBT Shimla to Theog\n"
        "• Active routes\n"
        "• How do Bus Passes or Seat Bookings work?"
    )


@assistant_bp.post("/api/v1/assistant/ask")
def ask_assistant():
    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()
    if not question or len(question) > 300:
        return jsonify({"error": "Please enter a question (max 300 characters)."}), 400

    with get_connection() as conn, conn.cursor() as cur:
        summary = build_live_summary(cur)
        today, stops, routes, trips = summary
        ctx = (
            f"Date: {today.isoformat()}\n"
            f"Routes: {', '.join(r['route_no'] + ' ' + r['name'] for r in routes)}\n"
            f"Stops: {', '.join(s['name'] for s in stops)}\n"
            f"Today's trips: {len(trips)}"
        )
        ai_text = ask_gemini(question, ctx)
        if ai_text:
            return jsonify({"answer": ai_text, "source": "gemini"})
        return jsonify({"answer": build_smart_reply(cur, question, summary), "source": "live_db"})