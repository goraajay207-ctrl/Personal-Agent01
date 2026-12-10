[app]

# ---------------------------------------------------------------------------
# Basic app identity
# ---------------------------------------------------------------------------
title = Personal Agent
package.name = personalagent
package.domain = org.personalagent

source.dir = .
source.include_exts = py,png,jpg,jpeg,kv,atlas,json,txt,md
source.include_patterns = assets/*,tests/*
source.exclude_dirs = tests,bin,.buildozer,__pycache__,work
source.exclude_patterns = *.pyc,*.pyo,*.zip

version = 1.0.0

# ---------------------------------------------------------------------------
# Python / Kivy requirements
# ---------------------------------------------------------------------------
requirements = python3,kivy==2.3.0,requests,urllib3,idna,certifi,charset-normalizer,pyjnius,android,plyer

orientation = portrait
fullscreen = 0

# ---------------------------------------------------------------------------
# Android SDK / NDK
# ---------------------------------------------------------------------------
android.api = 34
android.minapi = 24
android.ndk_api = 24
android.archs = arm64-v8a, armeabi-v7a
android.allow_backup = True
android.accept_sdk_license = True

# ---------------------------------------------------------------------------
# Permissions
#   INTERNET              - cloud LLM calls
#   SEND_SMS              - the "sms" action (requested at runtime too)
#   VIBRATE               - reminder / confirmation feedback
#   POST_NOTIFICATIONS    - reminder notifications (Android 13+)
#   SCHEDULE_EXACT_ALARM  - exact reminder alarms (Android 12+)
#   RECEIVE_BOOT_COMPLETED- keep reminders across reboots
# ---------------------------------------------------------------------------
android.permissions = INTERNET,SEND_SMS,VIBRATE,POST_NOTIFICATIONS,SCHEDULE_EXACT_ALARM,RECEIVE_BOOT_COMPLETED

# ---------------------------------------------------------------------------
# Icon and splash
#   assets/icon.png   512x512  -> launcher icon
#   assets/splash.png 1080x1920 -> splash screen
# ---------------------------------------------------------------------------
icon.filename = %(source.dir)s/assets/icon.png
android.presplash_color = #12141C

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
android.logcat_filters = *:S python:D

[buildozer]
log_level = 2
warn_on_root = 1
