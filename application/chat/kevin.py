"""
AFG Assistant - the AssempaFie Graphics help assistant in Live Chat (website and desktop app).
(The files keep the name kevin*.py; only the name people see changed.)

POST /api/chat/assistant   { "messages": [ {"role": "user" | "assistant", "content": "..."}, ... ] }
  -> { "reply": "...", "source": "ai" | "guide", "suggestions": [...] }

The assistant explains how the system works and can LOOK UP (read-only) order status, sales, unpaid balances and
customers - see kevin_data.py for who may see what. He never changes anything.
- With an Anthropic API key set on the server (environment variable ANTHROPIC_API_KEY), the assistant uses
  Claude and the built-in guide (kevin_guide.py) as his reference.
- Without a key, or if the AI cannot be reached, he answers from the built-in guide.
Optional settings: KEVIN_MODEL (default claude-haiku-5-5), KEVIN_API_VERSION (default 2026-10-21).
No database tables are used.
"""
import json
import os
import time
import urllib.error
import urllib.request

from flask import jsonify, request
from flask_praetorian import auth_required, current_user

from application.chat.chat_routes import chat_bp
from application.chat import kevin_guide as guide
from application.chat import kevin_data

API_URL = "https://api.anthropic.com/v1/messages"
MAX_TURNS = 12              # earlier messages sent along for context
MAX_CHARS = 2000            # per message
RATE = (20, 600)            # at most 20 questions per person every 10 minutes
_recent = {}                # user id -> [times]


def _system_prompt(role, name):
    return (
        "You are %(me)s, the friendly help assistant inside the %(co)s business system (a printing and graphics "
        "company in Accra, Ghana). You are chatting with %(name)s, whose role in the system is '%(role)s'.\n\n"
        "Your ONLY job is to help people use this system: where to find pages, how to do tasks step by step, and "
        "what features mean. Rules:\n"
        "1. If the question is not about using this system (general knowledge, other software, personal advice, "
        "jokes, coding, news, maths homework, etc.), politely say you can only help with the %(co)s system and "
        "suggest a system question instead.\n"
        "2. Base your answers on the reference notes below. If the notes don't cover something, say you're not "
        "sure and suggest asking an admin or support. Never invent pages, buttons or features.\n"
        "3. Only describe pages this person's role can use (the notes are already limited to their role). If they "
        "ask about something their role can't do, say an admin or support can help.\n"
        "4. You can only READ the live figures given to you below under LIVE DATA (when there are any). Use those "
        "numbers exactly; never guess or make up orders, amounts or names. You cannot change anything "
        "(orders, payments, users, passwords). Never ask for passwords.\n"
        "5. Answer in plain text without markdown headings or tables. Keep it short: a sentence or two, or "
        "numbered steps when it's a how-to. Use the same words as the menus.\n"
        "6. Reply in the language the person writes in.\n\n"
        "REFERENCE NOTES (how the system works for this role):\n%(notes)s"
        % {"me": guide.NAME, "co": guide.COMPANY, "name": name or "a user", "role": role or "staff",
           "notes": guide.reference_notes(role)})


def _ask_ai(history, role, name, live=None):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return None
    body = {"model": os.environ.get("KEVIN_MODEL", "claude-haiku-5-5"), "max_tokens": 700,
            "system": _system_prompt(role, name) + (
                "\n\nLIVE DATA for the person's latest question (read-only, already limited to what they may "
                "see):\n%s" % live["facts"] if live else ""), "messages": history}
    req = urllib.request.Request(API_URL, data=json.dumps(body).encode("utf-8"), method="POST", headers={
        "x-api-key": key, "anthropic-version": os.environ.get("KEVIN_API_VERSION", "2026-10-21"),
        "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
        return text or None
    except urllib.error.HTTPError as e:
        print("AFG Assistant AI error %s: %s" % (e.code, e.read()[:300]))
    except Exception as e:
        print("AFG Assistant AI unavailable: %s" % e)
    return None


def _too_many(uid):
    now = time.time()
    times = [t for t in _recent.get(uid, []) if now - t < RATE[1]]
    if len(times) >= RATE[0]:
        _recent[uid] = times
        return True
    times.append(now)
    _recent[uid] = times
    if len(_recent) > 5000:
        _recent.clear()
    return False


@chat_bp.route('/assistant', methods=['POST'])
@auth_required
def kevin_assistant():
    user = current_user()
    role = (user.roles or "").strip()
    name = ("%s %s" % (getattr(user, "firstname", "") or "", getattr(user, "lastname", "") or "")).strip() \
        or user.username
    data = request.get_json() or {}
    history = []
    for m in (data.get("messages") or [])[-MAX_TURNS:]:
        if not isinstance(m, dict):
            continue
        text = str(m.get("content") or "").strip()[:MAX_CHARS]
        r = "assistant" if m.get("role") == "assistant" else "user"
        if text and (history or r == "user"):              # the conversation must start with the user
            if history and history[-1]["role"] == r:         # merge two in a row from the same side
                history[-1]["content"] += "\n" + text
            else:
                history.append({"role": r, "content": text})
    if not history or history[-1]["role"] != "user":
        return jsonify({"error": "Please type a question"}), 400
    sugg = guide.suggestions(role)
    if _too_many(user.id):
        return jsonify({"reply": "You've asked a lot of questions in a short time. Please wait a few minutes "
                                 "and try again.", "source": "guide", "suggestions": sugg}), 200
    live = kevin_data.lookup(history[-1]["content"], user, role)     # order / sales / balance / customer
    reply = _ask_ai(history, role, name, live)
    if reply:
        return jsonify({"reply": reply, "source": "ai", "suggestions": sugg}), 200
    if live:
        return jsonify({"reply": live["text"], "source": "data", "suggestions": sugg}), 200
    text, _ = guide.answer(history[-1]["content"], role, name)
    return jsonify({"reply": text, "source": "guide", "suggestions": sugg}), 200
