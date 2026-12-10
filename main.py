"""
Personal AI Agent - Kivy UI.

Run on desktop:   python main.py
Build for Android: see BUILD_GUIDE.md (buildozer)
"""

import os
import threading
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from agent_core import (
    AgentError,
    CloudLLM,
    Config,
    Memory,
    Router,
    default_data_dir,
    friendly_error,
)
from bridge import AndroidBridge

# --------------------------------------------------------------------------
# Palette
# --------------------------------------------------------------------------

BG = (0.07, 0.08, 0.11, 1)
SURFACE = (0.12, 0.13, 0.18, 1)
SURFACE_2 = (0.17, 0.18, 0.24, 1)
ACCENT = (0.45, 0.36, 1.0, 1)
ACCENT_SOFT = (0.55, 0.46, 1.0, 1)
TEXT = (0.95, 0.95, 0.98, 1)
MUTED = (0.62, 0.64, 0.72, 1)
DANGER = (1.0, 0.42, 0.42, 1)
OK = (0.35, 0.85, 0.55, 1)


def card(widget, color=SURFACE, radius=14):
    with widget.canvas.before:
        Color(*color)
        widget._bg = RoundedRectangle(radius=[dp(radius)])
    widget.bind(
        pos=lambda w, v: setattr(w._bg, "pos", w.pos),
        size=lambda w, v: setattr(w._bg, "size", w.size),
    )
    return widget


class Bubble(BoxLayout):
    """A chat message bubble with a timestamp."""

    def __init__(self, text, is_user, **kwargs):
        super().__init__(
            orientation="vertical",
            size_hint_y=None,
            padding=(dp(12), dp(8)),
            spacing=dp(2),
            **kwargs
        )
        self.is_user = is_user
        color = ACCENT if is_user else SURFACE_2

        with self.canvas.before:
            Color(*color)
            self._bg = RoundedRectangle(radius=[dp(16)])
        self.bind(
            pos=lambda w, v: setattr(self._bg, "pos", w.pos),
            size=lambda w, v: setattr(self._bg, "size", w.size),
        )

        body = Label(
            text=text,
            halign="left",
            valign="top",
            size_hint_y=None,
            color=TEXT,
            markup=False,
            font_size=dp(15),
        )
        body.bind(
            width=lambda i, w: setattr(i, "text_size", (w, None)),
            texture_size=lambda i, s: setattr(i, "height", s[1]),
        )
        self.add_widget(body)

        stamp = Label(
            text=time.strftime("%H:%M"),
            halign="right",
            valign="middle",
            size_hint_y=None,
            height=dp(16),
            color=(1, 1, 1, 0.55) if is_user else MUTED,
            font_size=dp(10),
        )
        stamp.bind(width=lambda i, w: setattr(i, "text_size", (w, None)))
        self.add_widget(stamp)

        self.bind(
            minimum_height=self.setter("height"),
            width=lambda i, w: setattr(body, "width", w - dp(24)),
        )


class ChatScreen(Screen):
    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app
        self._typing = None

        root = BoxLayout(orientation="vertical", padding=dp(8), spacing=dp(8))
        with root.canvas.before:
            Color(*BG)
            self._bg = RoundedRectangle()
        root.bind(
            pos=lambda w, v: setattr(self._bg, "pos", w.pos),
            size=lambda w, v: setattr(self._bg, "size", w.size),
        )

        # Header
        header = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
        title = Label(
            text="Personal Agent",
            halign="left",
            valign="middle",
            color=TEXT,
            bold=True,
            font_size=dp(19),
        )
        title.bind(size=lambda i, v: setattr(i, "text_size", v))
        header.add_widget(title)

        settings_btn = Button(
            text="Settings",
            size_hint=(None, 1),
            width=dp(96),
            background_normal="",
            background_color=SURFACE_2,
            color=TEXT,
            font_size=dp(13),
        )
        settings_btn.bind(on_release=lambda *_: self.app.open_settings())
        header.add_widget(settings_btn)
        root.add_widget(header)

        # Conversation
        self.scroll = ScrollView(do_scroll_x=False)
        self.log = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(8), padding=(0, dp(4))
        )
        self.log.bind(minimum_height=self.log.setter("height"))
        self.scroll.add_widget(self.log)
        root.add_widget(self.scroll)

        # Composer
        row = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(8))
        self.input = TextInput(
            hint_text="Ask or command...",
            multiline=False,
            background_normal="",
            background_active="",
            background_color=SURFACE_2,
            foreground_color=TEXT,
            hint_text_color=MUTED,
            cursor_color=ACCENT_SOFT,
            padding=(dp(12), dp(14)),
            font_size=dp(15),
        )
        self.input.bind(on_text_validate=self.on_send)
        row.add_widget(self.input)

        self.send_btn = Button(
            text="Send",
            size_hint=(None, 1),
            width=dp(84),
            background_normal="",
            background_color=ACCENT,
            color=(1, 1, 1, 1),
            bold=True,
            font_size=dp(14),
        )
        self.send_btn.bind(on_release=self.on_send)
        row.add_widget(self.send_btn)
        root.add_widget(row)

        self.add_widget(root)

    # -- bubbles ----------------------------------------------------------
    def add_bubble(self, text, is_user):
        bubble = Bubble(text, is_user, size_hint_x=0.86)
        wrapper = BoxLayout(size_hint_y=None, size_hint_x=1)
        wrapper.bind(minimum_height=wrapper.setter("height"))
        if is_user:
            wrapper.add_widget(Widget(size_hint_x=0.14))
            wrapper.add_widget(bubble)
        else:
            wrapper.add_widget(bubble)
            wrapper.add_widget(Widget(size_hint_x=0.14))
        self.log.add_widget(wrapper)
        Clock.schedule_once(lambda dt: setattr(self.scroll, "scroll_y", 0), 0.05)
        return bubble

    def show_typing(self):
        if self._typing is None:
            self._typing = self.add_bubble("...", is_user=False)

    def hide_typing(self):
        if self._typing is not None:
            try:
                self.log.remove_widget(self._typing.parent)
            except Exception:
                pass
            self._typing = None

    # -- send -------------------------------------------------------------
    def on_send(self, *args):
        text = self.input.text.strip()
        if not text:
            return
        self.input.text = ""
        self.add_bubble(text, is_user=True)
        self.app.memory.log_message("user", text)
        self.show_typing()

        def work():
            try:
                decision = self.app.router.route(text)
                reply = self.app.router.execute(decision)
            except AgentError as exc:
                reply = exc.message
            except Exception as exc:
                reply = friendly_error(exc)
            self.app.memory.log_message("assistant", reply)
            Clock.schedule_once(lambda dt: self._deliver(reply), 0)

        threading.Thread(target=work, daemon=True).start()

    def _deliver(self, reply):
        self.hide_typing()
        self.add_bubble(reply, is_user=False)


class SettingsScreen(Screen):
    def __init__(self, app, **kwargs):
        super().__init__(**kwargs)
        self.app = app

        root = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        with root.canvas.before:
            Color(*BG)
            self._bg = RoundedRectangle()
        root.bind(
            pos=lambda w, v: setattr(self._bg, "pos", w.pos),
            size=lambda w, v: setattr(self._bg, "size", w.size),
        )

        header = BoxLayout(size_hint_y=None, height=dp(48), spacing=dp(8))
        back = Button(
            text="< Back",
            size_hint=(None, 1),
            width=dp(84),
            background_normal="",
            background_color=SURFACE_2,
            color=TEXT,
            font_size=dp(13),
        )
        back.bind(on_release=lambda *_: self.app.open_chat())
        header.add_widget(back)
        title = Label(text="Settings", color=TEXT, bold=True, font_size=dp(19))
        header.add_widget(title)
        root.add_widget(header)

        scroll = ScrollView(do_scroll_x=False)
        form = BoxLayout(
            orientation="vertical", size_hint_y=None, spacing=dp(10), padding=(0, dp(4))
        )
        form.bind(minimum_height=form.setter("height"))

        self.base = self._field(form, "Server URL", "https://api.openai.com/v1")
        self.key = self._field(form, "API key", "sk-...", password=True)
        self.model = self._field(form, "Model", "gpt-4o-mini")

        self.status = Label(
            text="",
            color=MUTED,
            size_hint_y=None,
            height=dp(44),
            halign="left",
            valign="middle",
            font_size=dp(13),
        )
        self.status.bind(
            width=lambda i, w: setattr(i, "text_size", (w, None)),
            texture_size=lambda i, s: setattr(i, "height", max(dp(44), s[1])),
        )
        form.add_widget(self.status)

        btns = BoxLayout(size_hint_y=None, height=dp(50), spacing=dp(8))
        test = Button(
            text="Test connection",
            background_normal="",
            background_color=SURFACE_2,
            color=TEXT,
            font_size=dp(14),
        )
        test.bind(on_release=self.on_test)
        save = Button(
            text="Save",
            background_normal="",
            background_color=ACCENT,
            color=(1, 1, 1, 1),
            bold=True,
            font_size=dp(14),
        )
        save.bind(on_release=self.on_save)
        btns.add_widget(test)
        btns.add_widget(save)
        form.add_widget(btns)

        clear = Button(
            text="Clear chat history",
            size_hint_y=None,
            height=dp(46),
            background_normal="",
            background_color=SURFACE_2,
            color=DANGER,
            font_size=dp(13),
        )
        clear.bind(on_release=self.on_clear)
        form.add_widget(clear)

        scroll.add_widget(form)
        root.add_widget(scroll)
        self.add_widget(root)

    def _field(self, parent, label, hint, password=False):
        box = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(74), spacing=dp(4))
        lbl = Label(
            text=label,
            color=MUTED,
            size_hint_y=None,
            height=dp(20),
            halign="left",
            valign="middle",
            font_size=dp(12),
        )
        lbl.bind(size=lambda i, v: setattr(i, "text_size", v))
        box.add_widget(lbl)
        field = TextInput(
            hint_text=hint,
            multiline=False,
            password=password,
            background_normal="",
            background_active="",
            background_color=SURFACE_2,
            foreground_color=TEXT,
            hint_text_color=MUTED,
            cursor_color=ACCENT_SOFT,
            padding=(dp(12), dp(12)),
            font_size=dp(14),
        )
        box.add_widget(field)
        parent.add_widget(box)
        return field

    def on_pre_enter(self, *args):
        cfg = self.app.config.data
        self.base.text = cfg.get("api_base", "")
        self.key.text = cfg.get("api_key", "")
        self.model.text = cfg.get("model", "")
        if self.app.config.is_configured():
            self._set_status("Configured. Tap Test connection to verify.", MUTED)
        else:
            self._set_status(
                "Not configured yet - add your API key above, then Save.", DANGER
            )

    def _set_status(self, text, color):
        self.status.text = text
        self.status.color = color

    def _collect(self):
        self.app.config.update(
            api_base=self.base.text,
            api_key=self.key.text,
            model=self.model.text,
        )

    def on_save(self, *args):
        try:
            self._collect()
            self._set_status("Saved.", OK)
        except Exception as exc:
            self._set_status("Could not save: %s" % exc, DANGER)

    def on_test(self, *args):
        self._collect()
        self._set_status("Testing...", MUTED)

        def work():
            ok, msg = self.app.llm.test_connection()
            Clock.schedule_once(
                lambda dt: self._set_status(msg, OK if ok else DANGER), 0
            )

        threading.Thread(target=work, daemon=True).start()

    def on_clear(self, *args):
        self.app.memory.clear_messages()
        self.app.chat.log.clear_widgets()
        self._set_status("Chat history cleared.", OK)


class AgentApp(App):
    title = "Personal Agent"

    def build(self):
        Window.clearcolor = BG
        data_dir = default_data_dir()
        self.config = Config(os.path.join(data_dir, "config.json"))
        self.memory = Memory(os.path.join(data_dir, "agent.db"))
        self.bridge = AndroidBridge()
        self.llm = CloudLLM(self.config)
        self.router = Router(self.memory, self.bridge, self.llm)

        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        self.chat = ChatScreen(self, name="chat")
        self.settings = SettingsScreen(self, name="settings")
        self.sm.add_widget(self.chat)
        self.sm.add_widget(self.settings)

        self._start_watchdog()
        Clock.schedule_once(self._greet, 0.3)
        return self.sm

    def _greet(self, dt):
        if not self.memory.recent_messages(1):
            if self.config.is_configured():
                msg = "Hi! I'm your personal agent. Ask me anything, or say 'remind me in 10 minutes to call mom'."
            else:
                msg = (
                    "Welcome! To start chatting, open Settings and add your AI "
                    "service API key. You can still use reminders and notes offline."
                )
            self.chat.add_bubble(msg, is_user=False)

    def open_settings(self):
        self.sm.transition.direction = "left"
        self.sm.current = "settings"

    def open_chat(self):
        self.sm.transition.direction = "right"
        self.sm.current = "chat"

    # -- reminder watchdog ------------------------------------------------
    def _start_watchdog(self):
        def loop():
            while True:
                try:
                    for rid, text in self.memory.due_reminders():
                        self.memory.mark_done(rid)
                        # Marshal back onto the Kivy thread - never touch
                        # widgets or Clock from this worker directly.
                        Clock.schedule_once(
                            lambda dt, t=text: self._fire_reminder(t), 0
                        )
                except Exception:
                    pass
                time.sleep(20)

        threading.Thread(target=loop, daemon=True).start()

    def _fire_reminder(self, text):
        try:
            self.bridge.notify("Agent reminder", text)
            self.bridge.vibrate(500)
        except Exception:
            pass
        try:
            self.chat.add_bubble("Reminder: %s" % text, is_user=False)
        except Exception:
            pass

    def on_stop(self):
        try:
            self.memory.close()
        except Exception:
            pass


if __name__ == "__main__":
    Window.soft_input_mode = "below_target"
    AgentApp().run()
