"""
Core logic for the Personal AI Agent.

Deliberately free of Kivy imports so it can be unit-tested on a desktop
without a display. main.py supplies the UI and the Android bridge.
"""

import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta

try:
    import requests
except ImportError:  # pragma: no cover - requests is a hard requirement on device
    requests = None


APP_NAME = "Personal Agent"
DEFAULT_BASE = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"


# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------

def default_data_dir():
    """Return a directory the app can actually write to.

    On Android the current working directory is the read-only APK asset
    directory, so the database must live in the app's private files dir.
    On desktop we fall back to ~/.personal_agent.
    """
    try:
        from jnius import autoclass  # noqa: F401
        activity = autoclass("org.kivy.android.PythonActivity").mActivity
        path = activity.getFilesDir().getAbsolutePath()
        if path:
            return path
    except Exception:
        pass

    path = os.path.join(os.path.expanduser("~"), ".personal_agent")
    try:
        os.makedirs(path, exist_ok=True)
    except OSError:
        path = os.getcwd()
    return path


# --------------------------------------------------------------------------
# Settings (API base / key / model) persisted as JSON
# --------------------------------------------------------------------------

class Config:
    """Small JSON-backed settings store. Survives app restarts."""

    KEYS = ("api_base", "api_key", "model")

    def __init__(self, path):
        self.path = path
        self.data = {
            "api_base": DEFAULT_BASE,
            "api_key": "",
            "model": DEFAULT_MODEL,
        }
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                for key in self.KEYS:
                    if isinstance(loaded.get(key), str):
                        self.data[key] = loaded[key]
        except (OSError, ValueError):
            pass
        return self.data

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def update(self, **kwargs):
        for key, value in kwargs.items():
            if key in self.KEYS and isinstance(value, str):
                self.data[key] = value.strip()
        self.save()
        return self.data

    def is_configured(self):
        return bool(self.data.get("api_key", "").strip()) and bool(
            self.data.get("api_base", "").strip()
        )


# --------------------------------------------------------------------------
# Memory (SQLite): chat log, notes, extracted facts, reminders
# --------------------------------------------------------------------------

class Memory:
    def __init__(self, path="agent.db"):
        self.path = path
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT, content TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                content TEXT, ts REAL);
            CREATE TABLE IF NOT EXISTS facts (
                key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS reminders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                due REAL, text TEXT, done INTEGER DEFAULT 0);
            """
        )
        self.conn.commit()

    # -- chat log ---------------------------------------------------------
    def log_message(self, role, content):
        self.conn.execute(
            "INSERT INTO messages (role, content, ts) VALUES (?,?,?)",
            (role, content, time.time()),
        )
        self.conn.commit()

    def recent_messages(self, n=12):
        rows = self.conn.execute(
            "SELECT role, content FROM messages ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        return list(reversed(rows))

    def clear_messages(self):
        self.conn.execute("DELETE FROM messages")
        self.conn.commit()

    # -- notes ------------------------------------------------------------
    def add_note(self, text):
        self.conn.execute(
            "INSERT INTO notes (content, ts) VALUES (?,?)", (text, time.time())
        )
        self.conn.commit()

    def search_notes(self, q):
        return self.conn.execute(
            "SELECT content FROM notes WHERE content LIKE ? ORDER BY ts DESC LIMIT 5",
            ("%" + q + "%",),
        ).fetchall()

    def count_notes(self):
        return self.conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0]

    # -- facts ------------------------------------------------------------
    def set_fact(self, key, value):
        self.conn.execute(
            "INSERT OR REPLACE INTO facts (key, value) VALUES (?,?)", (key, value)
        )
        self.conn.commit()

    def get_facts(self):
        return dict(self.conn.execute("SELECT key, value FROM facts").fetchall())

    # -- reminders --------------------------------------------------------
    def add_reminder(self, due_epoch, text):
        cur = self.conn.execute(
            "INSERT INTO reminders (due, text) VALUES (?,?)", (due_epoch, text)
        )
        self.conn.commit()
        return cur.lastrowid

    def due_reminders(self, now=None):
        now = time.time() if now is None else now
        return self.conn.execute(
            "SELECT id, text FROM reminders WHERE done=0 AND due<=?", (now,)
        ).fetchall()

    def pending_reminders(self):
        return self.conn.execute(
            "SELECT id, due, text FROM reminders WHERE done=0 ORDER BY due"
        ).fetchall()

    def mark_done(self, rid):
        self.conn.execute("UPDATE reminders SET done=1 WHERE id=?", (rid,))
        self.conn.commit()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


# --------------------------------------------------------------------------
# Errors -> friendly, human messages
# --------------------------------------------------------------------------

class AgentError(Exception):
    """An error already translated into something safe to show the user."""

    def __init__(self, message, kind="error"):
        super().__init__(message)
        self.message = message
        self.kind = kind


def describe_http_status(status, body=""):
    if status == 400:
        return "The AI service rejected the request (400). Check the model name in Settings."
    if status == 401:
        return "Your API key was rejected (401). Open Settings and check the key."
    if status == 403:
        return "Access denied (403). This key may not be allowed to use that model."
    if status == 404:
        return "Server URL or model not found (404). Check the base URL in Settings."
    if status == 429:
        return "Rate limit or quota reached (429). Wait a moment or check your plan."
    if 500 <= status < 600:
        return "The AI service had a server error (%d). Try again shortly." % status
    return "The AI service returned an error (%d)." % status


def friendly_error(exc):
    """Map any exception to a short message a phone user can act on."""
    if isinstance(exc, AgentError):
        return exc.message

    if requests is not None:
        if isinstance(exc, requests.exceptions.Timeout):
            return "The AI service took too long to answer. Check your connection and try again."
        if isinstance(exc, requests.exceptions.SSLError):
            return "Secure connection failed. Check the server URL (it should start with https://)."
        if isinstance(exc, requests.exceptions.ConnectionError):
            return "No internet connection, or the server could not be reached. Check your network."
        if isinstance(exc, requests.exceptions.HTTPError):
            status = getattr(getattr(exc, "response", None), "status_code", 0) or 0
            return describe_http_status(status)

    if isinstance(exc, (KeyError, IndexError, TypeError, ValueError)):
        return "The AI service sent an unexpected reply. Try rephrasing your message."
    return "Something went wrong: %s" % exc


# --------------------------------------------------------------------------
# Cloud LLM
# --------------------------------------------------------------------------

SYSTEM_PROMPT = """You are a personal AI agent running on the user's phone.
Respond ONLY with a JSON object:
{{"action": "<none|reminder|sms|open|note|reply>", "params": {{}}, "reply": "<text shown to user>"}}
Actions:
- reminder: params {{datetime_iso, text}}  (e.g. 2026-12-11T18:00)
- sms: params {{number, message}}
- open: params {{target}} - a URL or package name
- note: params {{text}}
- reply/none: just converse in "reply"
Current time: {now}. User facts: {facts}"""


class CloudLLM:
    def __init__(self, config):
        self.config = config

    def _endpoint(self, suffix):
        base = (self.config.data.get("api_base") or DEFAULT_BASE).rstrip("/")
        return base + suffix

    def _headers(self):
        return {
            "Authorization": "Bearer " + self.config.data.get("api_key", ""),
            "Content-Type": "application/json",
        }

    def chat(self, messages, timeout=60):
        if requests is None:
            raise AgentError("The 'requests' library is missing from this build.", "config")
        if not self.config.is_configured():
            raise AgentError(
                "The AI service is not configured yet. Open Settings and add your API key.",
                "config",
            )
        try:
            resp = requests.post(
                self._endpoint("/chat/completions"),
                headers=self._headers(),
                json={
                    "model": self.config.data.get("model") or DEFAULT_MODEL,
                    "messages": messages,
                    "temperature": 0.3,
                },
                timeout=timeout,
            )
        except Exception as exc:
            raise AgentError(friendly_error(exc), "network")

        if resp.status_code >= 400:
            raise AgentError(describe_http_status(resp.status_code), "http")

        try:
            payload = resp.json()
            content = payload["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise AgentError(
                "The AI service sent a reply this app could not read. "
                "Check that the server speaks the OpenAI chat format.",
                "format",
            )
        if not isinstance(content, str) or not content.strip():
            raise AgentError("The AI service returned an empty reply. Try again.", "format")
        return content

    def test_connection(self, timeout=20):
        """Return (ok, message). Never raises."""
        if requests is None:
            return False, "The 'requests' library is missing from this build."
        if not self.config.is_configured():
            return False, "Not configured yet - add your API key in Settings."

        base = (self.config.data.get("api_base") or "").rstrip("/")
        if not base.startswith(("http://", "https://")):
            return False, "The server URL must start with http:// or https://"

        # Cheapest probe first: list models.
        try:
            resp = requests.get(self._endpoint("/models"), headers=self._headers(), timeout=timeout)
            if resp.status_code == 200:
                return True, "Connected successfully."
            if resp.status_code in (401, 403):
                return False, describe_http_status(resp.status_code)
            # 404 etc: fall through to a real completion probe.
        except Exception as exc:
            return False, friendly_error(exc)

        # Fallback: a one-token completion, which every OpenAI-compatible server supports.
        try:
            resp = requests.post(
                self._endpoint("/chat/completions"),
                headers=self._headers(),
                json={
                    "model": self.config.data.get("model") or DEFAULT_MODEL,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1,
                },
                timeout=timeout,
            )
        except Exception as exc:
            return False, friendly_error(exc)

        if resp.status_code == 200:
            return True, "Connected successfully."
        return False, describe_http_status(resp.status_code)


# --------------------------------------------------------------------------
# Decision parsing
# --------------------------------------------------------------------------

def parse_decision(raw):
    """Turn the model's text into a decision dict, tolerating code fences
    and stray prose around the JSON object."""
    if not isinstance(raw, str):
        return {"action": "reply", "params": {}, "reply": str(raw)}

    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()

    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start:end + 1])

    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict):
            action = data.get("action") or "reply"
            params = data.get("params")
            if not isinstance(params, dict):
                params = {}
            reply = data.get("reply")
            if not isinstance(reply, str) or not reply.strip():
                reply = "Done."
            return {"action": str(action), "params": params, "reply": reply}

    return {"action": "reply", "params": {}, "reply": raw.strip()}


# --------------------------------------------------------------------------
# Local time parsing
# --------------------------------------------------------------------------

_REL_TIME = re.compile(
    r"\b(?:in\s+)?(\d+)\s*(minutes?|mins?|m|hours?|hrs?|h|seconds?|secs?|s)\b", re.I
)
_ABS_TIME = re.compile(
    r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", re.I
)
_ABS_24 = re.compile(r"\bat\s+(\d{1,2}):(\d{2})\b", re.I)


def parse_quick_time(spec, now=None):
    """Parse 'in 10 minutes', 'at 6pm', 'at 18:30'. Returns datetime or None."""
    now = now or datetime.now()
    if not spec:
        return None

    m = _REL_TIME.search(spec)
    if m:
        n = int(m.group(1))
        unit = m.group(2).lower()
        if unit.startswith("h"):
            return now + timedelta(hours=n)
        if unit.startswith("s"):
            return now + timedelta(seconds=n)
        return now + timedelta(minutes=n)

    m = _ABS_TIME.search(spec)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        meridiem = m.group(3).lower()
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        if meridiem == "pm" and hour < 12:
            hour += 12
        if meridiem == "am" and hour == 12:
            hour = 0
        if hour > 23:
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target

    m = _ABS_24.search(spec)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            return None
        target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= now:
            target += timedelta(days=1)
        return target

    return None


_REMINDER_CMD = re.compile(
    r"^\s*(?:remind me|wake me|set (?:an? )?alarm|alarm)\b(?:\s+(?:at|in|for))?\s*(.*)$",
    re.I,
)
_NOTE_CMD = re.compile(r"^\s*(?:note|remember|save note)\b(?:\s+that)?\s+(.+)$", re.I)


# --------------------------------------------------------------------------
# Router: fast local intents, cloud LLM for everything else
# --------------------------------------------------------------------------

class Router:
    def __init__(self, memory, bridge, llm):
        self.memory = memory
        self.bridge = bridge
        self.llm = llm

    def try_local(self, text):
        """Handle reminders and notes without any network call."""
        m = _REMINDER_CMD.match(text)
        if m:
            spec = m.group(1).strip()
            due = parse_quick_time(spec)
            if due:
                task = _REL_TIME.sub("", spec)
                task = _ABS_TIME.sub("", task)
                task = _ABS_24.sub("", task)
                task = re.sub(r"^\s*(at|in|for|to)\s+", "", task, flags=re.I).strip(" ,.-")
                task = task or "Reminder"
                self.memory.add_reminder(due.timestamp(), task)
                try:
                    self.bridge.vibrate(120)
                except Exception:
                    pass
                return True, {
                    "action": "reminder",
                    "params": {"due": due.isoformat(), "text": task},
                    "reply": "Okay - reminder '%s' set for %s."
                    % (task, due.strftime("%H:%M")),
                }

        m = _NOTE_CMD.match(text)
        if m:
            note = m.group(1).strip()
            if note:
                self.memory.add_note(note)
                return True, {
                    "action": "note",
                    "params": {"text": note},
                    "reply": "Saved a note: %s" % note,
                }

        return False, None

    def route(self, text):
        handled, resp = self.try_local(text)
        if handled:
            return resp

        facts = json.dumps(self.memory.get_facts(), ensure_ascii=False)
        history = [{"role": r, "content": c} for r, c in self.memory.recent_messages()]
        messages = (
            [
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT.format(
                        now=datetime.now().isoformat(timespec="minutes"), facts=facts
                    ),
                }
            ]
            + history
            + [{"role": "user", "content": text}]
        )
        return parse_decision(self.llm.chat(messages))

    def execute(self, decision):
        action = decision.get("action", "reply")
        params = decision.get("params", {}) or {}
        reply = decision.get("reply", "Done.")
        try:
            if action == "reminder":
                raw = params.get("datetime_iso") or params.get("due")
                if not raw:
                    return reply + " (no time was given, so nothing was scheduled)"
                due = datetime.fromisoformat(str(raw)).timestamp()
                text = params.get("text", "Reminder")
                self.memory.add_reminder(due, text)
                self.bridge.schedule_reminder(int(due * 1000), text)
            elif action == "sms":
                number = str(params.get("number", "")).strip()
                message = str(params.get("message", ""))
                if not number:
                    return "I need a phone number to send that SMS."
                result = self.bridge.send_sms(number, message)
                if result is not True:
                    return str(result)
            elif action == "open":
                target = str(params.get("target", "")).strip()
                if not target:
                    return "I need a link or app name to open."
                result = self.bridge.open_url_or_app(target)
                if result is not True:
                    return str(result)
            elif action == "note":
                self.memory.add_note(str(params.get("text", "")))
        except Exception as exc:
            return "%s (action failed: %s)" % (reply, friendly_error(exc))
        return reply
