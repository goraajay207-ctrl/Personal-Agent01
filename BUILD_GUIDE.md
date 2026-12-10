# Personal Agent — Build Guide

A Kivy + Python personal AI agent for Android. This guide covers three ways to
get an installable APK, plus how to run it on a desktop and how to run the tests.

> **No APK is included in this zip.** The environment this project was written
> in cannot download the Android SDK or build/sign APK files. Everything needed
> to produce one is here; the build itself has to run on a machine that has the
> Android toolchain (or in GitHub Actions, which provides it for free).

---

## 1. Fastest: build in the cloud with GitHub Actions (no local setup)

The repo already contains `.github/workflows/build-apk.yml`.

1. Create a free GitHub account and a new **empty** repository.
2. Unzip this project and push it:

   ```bash
   cd personal-agent
   git init
   git add .
   git commit -m "Personal Agent"
   git branch -M main
   git remote add origin https://github.com/<your-user>/<your-repo>.git
   git push -u origin main
   ```

3. Open the repo on GitHub → **Actions** → **Build Android APK**.
   It starts automatically on push; otherwise click **Run workflow**.
4. Wait roughly **25–45 minutes** for the first run (it downloads the SDK/NDK
   and compiles Python for Android; later runs are cached and much faster).
5. When the run is green, open it and download **`personal-agent-apk`** from
   the **Artifacts** section at the bottom. Unzip it — inside is
   `personalagent-1.0.0-arm64-v8a_armeabi-v7a-debug.apk`.
6. Copy the `.apk` to your phone and install it. Android will warn about
   installing from an unknown source — allow it for your file manager/browser.

This produces a **debug** APK, signed with the standard Android debug key. It
installs and runs normally; it is just not suitable for the Play Store.

---

## 2. Local build with buildozer (Linux or WSL2)

Requirements: Ubuntu 20.04+ (or WSL2), ~15 GB free disk, 8 GB RAM recommended.

```bash
sudo apt update
sudo apt install -y git zip unzip openjdk-17-jdk python3-pip \
    autoconf libtool pkg-config zlib1g-dev libncurses5-dev \
    libncursesw5-dev libtinfo6 cmake libffi-dev libssl-dev \
    build-essential ccache

pip install --upgrade buildozer cython==0.29.36

cd personal-agent
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
buildozer -v android debug
```

The APK appears at:

```
bin/personalagent-1.0.0-arm64-v8a_armeabi-v7a-debug.apk
```

First build: 25–45 minutes. Subsequent builds: a few minutes.

Install it on a connected phone:

```bash
adb install -r bin/*.apk
```

**macOS / Windows without WSL:** buildozer does not support them. Use the
GitHub Actions route in section 1.

---

## 3. Signed release APK (for distribution)

A release build must be signed with your own keystore.

### 3a. Create a keystore (once)

```bash
keytool -genkey -v -keystore personalagent.keystore \
  -alias personalagent -keyalg RSA -keysize 2048 -validity 10000
```

Keep `personalagent.keystore` and the passwords safe — you need the same key
for every future update.

### 3b. Build and sign

```bash
export P4A_RELEASE_KEYSTORE=$PWD/personalagent.keystore
export P4A_RELEASE_KEYSTORE_PASSWD='your-keystore-password'
export P4A_RELEASE_KEYALIAS=personalagent
export P4A_RELEASE_KEYALIAS_PASSWD='your-key-password'

buildozer -v android release
```

The signed APK appears in `bin/` as
`personalagent-1.0.0-arm64-v8a_armeabi-v7a-release-unsigned.apk` plus a
signed variant. Verify the signature with:

```bash
apksigner verify --print-certs bin/*release*.apk
```

> Never commit your keystore or its passwords to git.

---

## 4. Run on a desktop (development)

The app is written so it runs on a normal computer, with the Android-only
features (SMS, alarms, notifications, vibration) degrading to no-ops.

```bash
pip install kivy requests plyer
python main.py
```

Set the AI service with environment variables for a quick test:

```bash
export AGENT_API_BASE="https://api.openai.com/v1"
export AGENT_API_KEY="sk-..."
export AGENT_MODEL="gpt-4o-mini"
python main.py
```

On a phone there are no environment variables, so use the in-app **Settings**
screen instead (see the README).

---

## 5. Permissions the app asks for, and why

| Permission | Why | When it is requested |
|---|---|---|
| `INTERNET` | Calls the AI service | Granted at install |
| `SEND_SMS` | The `sms` action | **At runtime**, the first time an SMS is sent |
| `VIBRATE` | Reminder / confirmation feedback | Granted at install |
| `POST_NOTIFICATIONS` | Reminder notifications | **At runtime** on Android 13+ |
| `SCHEDULE_EXACT_ALARM` | Exact reminder alarms | **At runtime** on Android 12+ |
| `RECEIVE_BOOT_COMPLETED` | Keep reminders across reboots | Granted at install |

If you deny `SEND_SMS`, the app tells you so in plain language and does not
crash. If you deny exact alarms, reminders still fire while the app is open.

---

## 6. Run the tests

The core logic and the UI are covered by device-free tests.

```bash
pip install requests kivy

# Core: time parser, SQLite memory, JSON parsing, router, config, errors, HTTP
python3 tests/test_core.py

# UI: builds the real app, walks every screen, presses every button
# (needs a display; on a headless Linux box use xvfb)
xvfb-run -a python3 tests/test_ui_smoke.py
```

Expected: `Ran 77 tests ... OK` and `26 passed, 0 failed`.

---

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| `buildozer` fails downloading the SDK | Re-run; the download is flaky. Check `~/.buildozer/android/platform/`. |
| `Cython` compile errors | Pin `cython==0.29.36` as shown above. |
| App opens then closes on the phone | Run `adb logcat -s python` and read the traceback. |
| "Not configured yet" in the app | Open Settings and add your API key. |
| Test connection says 401 | The API key is wrong or expired. |
| Test connection says 404 | The server URL is wrong — it should end in `/v1` for OpenAI. |
