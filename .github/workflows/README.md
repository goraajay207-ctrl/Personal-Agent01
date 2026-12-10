# Personal Agent

A personal AI agent that runs on your Android phone. It chats with you, sets
reminders, saves notes, sends SMS and opens links — and it keeps working
offline for the local actions.

Built with **Kivy + Python**, with a SQLite memory and a hybrid router: fast
local rules handle reminders and notes instantly, and a cloud LLM handles
everything else.

---

## What it does

- **Chat screen** — message bubbles, timestamps, a scrolling conversation and a
  typing indicator while the AI thinks.
- **Hybrid routing** — "remind me in 10 minutes to call mom" and "note buy milk"
  are handled on the device with no network call. Everything else goes to the
  AI service.
- **Reminders** — parsed locally ("in 10 minutes", "at 6pm", "at 18:30"),
  stored in SQLite, and scheduled as a real Android alarm plus an in-app
  notification.
- **Notes and facts** — saved to SQLite and searchable.
- **SMS and open-link actions** — the AI can return an `sms` or `open` action;
  SMS asks for the runtime permission first.
- **Settings screen** — server URL, API key and model, with a **Test
  connection** button that reports success or the exact error.
- **Friendly errors** — no internet, bad key, rate limit, server error and
  malformed replies all produce a plain-language message, never a raw
  traceback.

---

## Setting up the AI service

The app ships with **no API key**. You add your own on the phone.

1. Open the app and tap **Settings** (top right).
2. Fill in:
   - **Server URL** — `https://api.openai.com/v1` for OpenAI. Any
     OpenAI-compatible server works (Ollama, LM Studio, OpenRouter, a proxy).
   - **API key** — your key, e.g. `sk-...`.
   - **Model** — e.g. `gpt-4o-mini`.
3. Tap **Test connection**. You will see either
   *"Connected successfully."* or the exact reason it failed (401 = bad key,
   404 = wrong URL or model, 429 = rate limit, and so on).
4. Tap **Save**.

Until you do this, the app shows *"Not configured yet"* and still handles
reminders and notes offline.

Settings are stored in `config.json` in the app's private storage directory —
never in the source code, and never in this repository.

### Using a local server

If you run Ollama or LM Studio on your computer, point the app at it:

- Ollama: `http://<your-computer-ip>:11434/v1`, model `llama3.2`
- LM Studio: `http://<your-computer-ip>:1234/v1`

The phone and the computer must be on the same network, and the server must
allow connections from other devices.

---

## How the app is put together

| File | Responsibility |
|---|---|
| `main.py` | Kivy UI: chat screen, settings screen, reminder watchdog |
| `agent_core.py` | Config, SQLite memory, time parser, decision parser, router, cloud client, error mapping |
| `bridge.py` | Android bridge (pyjnius): permissions, SMS, alarms, notifications, vibration, TTS |
| `tests/test_core.py` | 77 device-free tests |
| `tests/test_ui_smoke.py` | 26 UI tests that build the real app and press every button |

`agent_core.py` has no Kivy imports, which is why it can be tested on a plain
Python install.

### The router

```
user message
   │
   ├─ local rule matches?  ── yes ──> handle on device (reminder / note)
   │                                   no network call
   └─ no ──> cloud LLM ──> JSON decision ──> execute action
```

The model is asked to reply with a JSON object:

```json
{"action": "reminder", "params": {"datetime_iso": "2026-12-11T18:00", "text": "call mom"}, "reply": "Okay, set."}
```

`parse_decision()` tolerates code fences and stray prose around the JSON, and
falls back to treating the whole reply as plain text if it cannot parse it.

### Reminders, honestly

A reminder is scheduled in two layers:

1. **An exact OS alarm** (`AlarmManager.setExactAndAllowWhileIdle`) with a real
   `PendingIntent` that reopens the app at the due time. This survives the app
   being closed, subject to Android's exact-alarm policy.
2. **An in-app watchdog** that checks SQLite every 20 seconds and posts a
   notification while the app is running.

If Android refuses the exact alarm (Android 12+ can require a user grant), the
app falls back to an inexact alarm and tells you so. It does **not** silently
pretend the alarm was set.

### Threading

The reminder watchdog runs on a background thread. It never touches widgets
directly — every UI update is marshalled onto the Kivy thread with
`Clock.schedule_once`. The same applies to AI replies and the test-connection
result.

---

## Using the app

| You say | What happens |
|---|---|
| `remind me in 10 minutes to call mom` | Local reminder, no network |
| `set alarm at 7am` | Local reminder for 07:00 tomorrow |
| `note buy milk` | Saved to SQLite |
| `remember that the wifi password is 1234` | Saved as a note |
| `what is the capital of France?` | Sent to the AI service |
| `text 98765 saying I'm running late` | AI returns an `sms` action |

Tap **Settings → Clear chat history** to wipe the conversation log.

---

## What was tested, and what was not

**Tested here (no device needed):**

- `tests/test_core.py` — **77/77 pass**. Covers the time parser (relative,
  12-hour, 24-hour, midnight, noon, rollover, invalid input), the SQLite memory
  layer (messages, notes, facts, reminders, persistence across restarts), JSON
  decision parsing (plain, fenced, prose-wrapped, malformed), the router's local
  path, config persistence, error mapping, and the cloud client against a real
  local mock HTTP server (200, 401, 429, 500, empty reply, bad JSON, connection
  refused, not configured).
- `tests/test_ui_smoke.py` — **26/26 pass** under Xvfb. Builds the real Kivy
  app, checks both screens exist, sends messages, waits for replies, saves
  settings, runs a failing test-connection, clears history, and fires a
  reminder.

**Not tested (no phone or emulator available):**

- Installing and launching the APK on a real Android device.
- SMS sending, exact alarms, notifications and vibration on real hardware.
- Text-to-speech with a real engine.
- The buildozer build itself.

Nothing in this project has been run on a phone. The APK has to be built and
installed by you — see `BUILD_GUIDE.md`.

---

## License

Your project, your code. Do what you like with it.
