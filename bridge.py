"""
Android device bridge.

Every call is guarded so the module imports and no-ops on desktop, which is
how the app is developed and tested. On Android it uses pyjnius plus the
python-for-android `android.permissions` helper for runtime grants.
"""

import time
from datetime import datetime


class AndroidBridge:
    """Wraps pyjnius calls. All methods degrade gracefully off Android."""

    def __init__(self):
        self.available = False
        self.activity = None
        self._autoclass = None
        self._pending_permission_cb = None
        try:
            from jnius import autoclass

            self._autoclass = autoclass
            self.PythonActivity = autoclass("org.kivy.android.PythonActivity")
            self.Intent = autoclass("android.content.Intent")
            self.Uri = autoclass("android.net.Uri")
            self.PendingIntent = autoclass("android.app.PendingIntent")
            self.AlarmManager = autoclass("android.app.AlarmManager")
            self.Context = autoclass("android.content.Context")
            self.activity = self.PythonActivity.mActivity
            self.available = self.activity is not None
        except Exception:
            self.available = False

    # -- permissions ------------------------------------------------------
    def request_permissions(self, names, callback=None):
        """Ask for runtime permissions (Android 6+).

        `names` are plain strings such as 'android.permission.SEND_SMS'.
        `callback(permissions, grants)` is called with the results.
        Returns True if the request was dispatched.
        """
        if not self.available:
            if callback:
                callback(list(names), [True] * len(names))
            return False
        try:
            from android.permissions import request_permissions

            def _cb(permissions, grants):
                if callback:
                    callback(list(permissions), list(grants))

            request_permissions(list(names), _cb)
            return True
        except Exception:
            if callback:
                callback(list(names), [False] * len(names))
            return False

    def has_permission(self, name):
        if not self.available:
            return True
        try:
            from android.permissions import check_permission

            return bool(check_permission(name))
        except Exception:
            return False

    # -- SMS --------------------------------------------------------------
    def send_sms(self, number, message):
        """Send an SMS. Returns True on success, or a user-facing string."""
        if not self.available:
            return "[desktop] would send SMS to %s: %s" % (number, message)

        perm = "android.permission.SEND_SMS"
        if not self.has_permission(perm):
            return (
                "I need permission to send SMS. Tap Send again and allow the "
                "SMS permission when Android asks."
            )
        try:
            SmsManager = self._autoclass("android.telephony.SmsManager")
            sm = SmsManager.getDefault()
            sm.sendTextMessage(str(number), None, str(message), None, None)
            return True
        except Exception as exc:
            return "Could not send the SMS: %s" % exc

    # -- open URL / app ---------------------------------------------------
    def open_url_or_app(self, target):
        if not self.available:
            return "[desktop] would open %s" % target
        try:
            intent = self.Intent(self.Intent.ACTION_VIEW, self.Uri.parse(str(target)))
            intent.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)
            self.activity.startActivity(intent)
            return True
        except Exception as exc:
            return "Could not open %s: %s" % (target, exc)

    # -- reminders --------------------------------------------------------
    def schedule_reminder(self, epoch_ms, text):
        """Schedule a reminder.

        Two layers, both real:
          1. An exact OS alarm (AlarmManager.setExactAndAllowWhileIdle) whose
             PendingIntent opens this app at the due time. This survives the
             app being closed, subject to the OS's exact-alarm policy.
          2. A notification posted by the in-app watchdog while the app runs.

        Returns True if the OS alarm was accepted, else a user-facing string.
        """
        if not self.available:
            return "[desktop] would schedule a reminder at %s: %s" % (
                datetime.fromtimestamp(epoch_ms / 1000.0).strftime("%H:%M"),
                text,
            )
        try:
            am = self.activity.getSystemService(self.Context.ALARM_SERVICE)

            # A real PendingIntent - never None. getActivity reopens the app.
            launch = self.Intent(self.activity, self.PythonActivity)
            launch.setAction("com.personalagent.REMINDER")
            launch.putExtra("reminder_text", str(text))
            launch.addFlags(self.Intent.FLAG_ACTIVITY_NEW_TASK)

            flags = self.PendingIntent.FLAG_UPDATE_CURRENT
            try:
                flags = flags | self.PendingIntent.FLAG_IMMUTABLE
            except Exception:
                pass

            request_code = int(epoch_ms) % 100000
            pending = self.PendingIntent.getActivity(
                self.activity, request_code, launch, flags
            )

            try:
                am.setExactAndAllowWhileIdle(
                    self.AlarmManager.RTC_WAKEUP, int(epoch_ms), pending
                )
            except Exception:
                # Android 12+ may refuse exact alarms without the user grant.
                am.setAndAllowWhileIdle(
                    self.AlarmManager.RTC_WAKEUP, int(epoch_ms), pending
                )
            return True
        except Exception as exc:
            return (
                "Reminder saved, but the system alarm could not be set (%s). "
                "It will still notify you while the app is open." % exc
            )

    def notify(self, title, message):
        """Post a system notification. Returns True on success."""
        if not self.available:
            return False
        try:
            NotificationManager = self._autoclass("android.app.NotificationManager")
            NotificationBuilder = self._autoclass("android.app.Notification$Builder")
            nm = self.activity.getSystemService(self.Context.NOTIFICATION_SERVICE)
            builder = NotificationBuilder(self.activity)
            builder.setContentTitle(str(title))
            builder.setContentText(str(message))
            builder.setSmallIcon(self.activity.getApplicationInfo().icon)
            builder.setAutoCancel(True)
            nm.notify(int(time.time()) % 100000, builder.build())
            return True
        except Exception:
            return False

    def vibrate(self, ms=300):
        if not self.available:
            return False
        try:
            Vibrator = self._autoclass("android.os.Vibrator")
            vib = self.activity.getSystemService(self.Context.VIBRATOR_SERVICE)
            vib.vibrate(int(ms))
            return True
        except Exception:
            return False

    # -- speech -----------------------------------------------------------
    def speak(self, text, lang="en"):
        """Text-to-speech via the platform engine. Returns True if dispatched."""
        if not self.available:
            return False
        try:
            TextToSpeech = self._autoclass("android.speech.tts.TextToSpeech")
            Locale = self._autoclass("java.util.Locale")
            tts = TextToSpeech(self.activity, None)
            locale = Locale(lang)
            tts.setLanguage(locale)
            tts.speak(str(text), TextToSpeech.QUEUE_FLUSH, None, "agent-utterance")
            return True
        except Exception:
            return False
