#!/usr/bin/python3
"""Artemis: a popup Claude Code helper that opens at the cursor. Stays resident so opening is instant."""
import ctypes
ctypes.CDLL("libgtk4-layer-shell.so.0", mode=ctypes.RTLD_GLOBAL)  # must load before GTK

import json
import os
os.environ.setdefault("GSK_RENDERER", "cairo")  # 19 ms to open on Intel HD 620, against 35 for gl and 42 for vulkan
import shutil
import subprocess
import sys
import time
from pathlib import Path

import gi
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer, Pango

from blur import Blur
from core import PROMPT, auto_allowed, helper_args, quick_timer, split_mood, to_markup

HERE = Path(__file__).resolve().parent
WORK = Path(GLib.get_user_data_dir()) / "artemis"
MODEL = "sonnet"
WIDTH, CAT_HEIGHT, RADIUS = 400, 55, 12
DEBUG = "ARTEMIS_DEBUG" in os.environ

EARS, DOWN, TWITCH, PAWS = r" /\_/\ ", r" /)_(\ ", " /\\_/| ", " U   U "
CATS = {
    "curious": [(EARS, "( o.o )", PAWS)] * 5 + [(EARS, "( -.- )", PAWS), (EARS, "( o.o )", PAWS), (TWITCH, "( o.o )", PAWS)],
    "thinking": [(EARS, "(o.o  ) .", PAWS), (EARS, "( o.o ) ..", PAWS), (EARS, "(  o.o) ...", PAWS), (EARS, "( o.o ) ..", PAWS)],
    "happy": [(EARS, "( ^.^ ) <3", PAWS), (EARS, "( ^w^ ) <3", PAWS), (TWITCH, "( ^.^ )  <3", PAWS), (EARS, "( ^w^ ) <3", PAWS)],
    "hmph": [(EARS, "( ¬.¬ ) hmph", PAWS)] * 3 + [(EARS, "( -.- ) hmph", PAWS)],
    "nap": [(EARS, "( -.- ) z", PAWS), (EARS, "( -.- ) zZ", PAWS), (EARS, "( -.- ) zZz", PAWS), (EARS, "( -.- ) zZ", PAWS)],
    "alarm": [(EARS, "( >o< ) MEOW", " '     ' "), (EARS, "( OoO ) MEOW!", " U     U ")],
    "ask": [(EARS, "( O.O ) ?", PAWS)] * 3 + [(EARS, "( o.O ) ?", PAWS)],
    "oops": [(DOWN, "( ;.; )", PAWS), (DOWN, "( ;.; ) .", PAWS)],
}


class Claude:
    """One `claude` process. It is started ahead of time, so the first answer has no startup wait."""

    def __init__(self, on_event, on_exit):
        self.on_event, self.on_exit, self.alive = on_event, on_exit, True
        WORK.mkdir(parents=True, exist_ok=True)
        launcher = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
        launcher.set_cwd(str(WORK))
        launcher.setenv("PATH", f"{HERE}:{os.environ['PATH']}", True)
        launcher.setenv("CLAUDE_CODE_MAX_RETRIES", "2", True)
        command = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
        self.process = launcher.spawnv([
            command, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--include-partial-messages", "--no-session-persistence", "--permission-prompt-tool", "stdio", "--model", MODEL,
            "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands", "--tools", "Bash,Read,WebSearch",
            "--system-prompt", PROMPT])
        self.stdin = self.process.get_stdin_pipe()
        self.stdout = Gio.DataInputStream.new(self.process.get_stdout_pipe())
        self.read()

    def read(self):
        self.stdout.read_line_async(GLib.PRIORITY_DEFAULT, None, self.on_line)

    def on_line(self, stream, result):
        try:
            line, _ = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if not self.alive:
            return
        if line is None:
            self.alive = False
            self.on_exit()
            return
        if line.startswith("{"):
            self.on_event(json.loads(line))
        self.read()

    def send(self, message):
        try:
            self.stdin.write_all((json.dumps(message) + "\n").encode(), None)
        except GLib.Error:
            pass  # the process is gone; on_line reports it

    def stop(self):
        self.alive = False
        self.process.force_exit()


def label(css, **kw):
    widget = Gtk.Label(xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR, **kw)
    widget.add_css_class(css)
    return widget


def button(text, css, action):
    widget = Gtk.Button(label=text)
    widget.add_css_class(css)
    widget.connect("clicked", lambda _: action())
    return widget


class Artemis:
    def __init__(self):
        self.claude = None
        self.timers = []       # (end, length, label)
        self.waiting = {}      # tool call id -> timer that is being set
        self.cat_tick = self.text_tick = 0
        self.busy = self.fresh = False
        self.highlight = ""
        self.place = None
        self.build()
        self.reset()
        self.start_claude()

    # ---- window ----
    def build(self):
        css = Gtk.CssProvider()
        css.load_from_path(str(HERE / "style.css"))
        display = Gdk.Display.get_default()
        Gtk.StyleContext.add_provider_for_display(display, css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.blur = Blur(display)

        self.window = Gtk.Window(decorated=False, resizable=False, title="Artemis")
        self.window.add_css_class("artemis")
        if not self.blur.manager:
            self.window.add_css_class("solid")
        Layer.init_for_window(self.window)
        Layer.set_namespace(self.window, "artemis")
        Layer.set_layer(self.window, Layer.Layer.OVERLAY)
        Layer.set_exclusive_zone(self.window, -1)
        for edge in (Layer.Edge.TOP, Layer.Edge.LEFT):
            Layer.set_anchor(self.window, edge, True)

        self.entry = Gtk.Entry(placeholder_text="Ask Artemis…", hexpand=True)
        self.entry.connect("activate", lambda e: self.ask(e.get_text()))
        self.question = label("said", lines=2, ellipsize=Pango.EllipsizeMode.END, max_width_chars=36, hexpand=True)
        top = Gtk.Box()
        top.add_css_class("top")
        top.append(self.entry)
        top.append(self.question)

        self.chip = button("", "quiet", self.toggle_highlight)
        self.chip.set_halign(Gtk.Align.START)
        self.chip.get_child().set_ellipsize(Pango.EllipsizeMode.END)
        self.clock = label("clock")
        self.walk = label("walk")
        self.walk.set_wrap(False)
        self.walk.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        self.answer = label("answer", selectable=True, use_markup=True)
        self.scroll = Gtk.ScrolledWindow(child=self.answer, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                         propagate_natural_height=True, max_content_height=320)
        self.command = label("cmd", selectable=True)
        self.command_scroll = Gtk.ScrolledWindow(child=self.command, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                                 propagate_natural_height=True, max_content_height=200)
        self.buttons = Gtk.Box(spacing=8)
        self.follow = Gtk.Entry(placeholder_text="Ask a follow-up…", hexpand=True)
        self.follow.connect("activate", lambda e: self.ask(e.get_text()))
        self.copy = button("Copy", "quiet", self.copy_answer)
        self.foot = Gtk.Box(spacing=8)
        self.foot.append(self.follow)
        self.foot.append(self.copy)
        self.body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.body.add_css_class("body")
        self.parts = (self.chip, self.clock, self.walk, self.scroll, self.command_scroll, self.buttons, self.foot)
        for part in self.parts:
            self.body.append(part)

        self.bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin_top=CAT_HEIGHT, width_request=WIDTH)
        self.bar.add_css_class("bar")
        self.bar.append(top)
        self.bar.append(self.body)
        self.cat = Gtk.Label(halign=Gtk.Align.START, valign=Gtk.Align.START, margin_start=14, xalign=0, can_target=False)
        self.cat.add_css_class("cat")
        self.cat.set_accessible_role(Gtk.AccessibleRole.PRESENTATION)
        overlay = Gtk.Overlay(child=self.bar)
        overlay.add_overlay(self.cat)
        self.window.set_child(overlay)

        keys = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self.on_key)
        self.window.add_controller(keys)
        self.window.realize()
        self.window.get_surface().connect("layout", self.on_layout)

    def on_key(self, _controller, key, _code, _state):
        if key == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def on_layout(self, surface, width, height):
        self.blur.set(surface, 0, CAT_HEIGHT, width, height - CAT_HEIGHT, RADIUS)
        self.move(height)

    def move(self, height):
        """Keep the whole window on screen, also when an answer makes it taller."""
        x, y, area = self.place or (0, 0, None)
        if area:
            Layer.set_margin(self.window, Layer.Edge.LEFT, max(0, min(x, area.width - WIDTH - 8)))
            Layer.set_margin(self.window, Layer.Edge.TOP, max(0, min(y, area.height - height - 8)))

    def show(self, x, y, keyboard=True):
        started = time.monotonic()
        monitors = list(self.window.get_display().get_monitors())
        monitor = next((m for m in monitors if m.get_geometry().contains_point(x, y)), monitors[0])
        area = monitor.get_geometry()
        Layer.set_monitor(self.window, monitor)
        self.place = (x - area.x + 10, y - area.y + 6, area)
        Layer.set_keyboard_mode(self.window, Layer.KeyboardMode.ON_DEMAND if keyboard else Layer.KeyboardMode.NONE)
        self.move(self.window.measure(Gtk.Orientation.VERTICAL, WIDTH)[1])
        self.draw_cat()
        if not self.cat_tick:
            self.cat_tick = GLib.timeout_add(500, self.draw_cat)
        if DEBUG:
            clock = self.window.get_surface().get_frame_clock()
            handler = clock.connect("after-paint", lambda c: (
                c.disconnect(handler), print(f"painted {1000 * (time.monotonic() - started):.1f} ms", flush=True)))
        self.window.present()
        (self.entry if self.fresh else self.follow).grab_focus()

    def hide(self):
        self.blur.drop()
        self.window.set_visible(False)
        if self.cat_tick:
            GLib.source_remove(self.cat_tick)
            self.cat_tick = 0
        if not self.busy:  # an answer still on its way is kept for next time
            used = not self.fresh
            self.reset()
            if used:
                self.start_claude()

    # ---- what is on screen ----
    def reset(self):
        self.fresh, self.busy, self.text, self.asked = True, False, "", None
        self.new_timer, self.note = None, ""
        self.entry.set_text("")
        self.entry.set_visible(True)
        self.question.set_visible(False)
        self.set_highlight("")
        self.set_mood("curious")
        self.show_parts()

    def show_parts(self, *parts):
        for part in self.parts:
            part.set_visible(part in parts)
        self.body.set_visible(bool(parts))

    def set_mood(self, mood):
        self.mood, self.frame = mood, -1
        self.draw_cat()

    def draw_cat(self):
        self.frame += 1
        frames = CATS[self.mood]
        self.cat.set_text("\n".join(frames[self.frame % len(frames)]))
        if self.clock.get_visible():
            self.draw_clock()
        return True

    def draw_clock(self):
        self.timers = [t for t in self.timers if t[0] > time.time()]
        if not self.timers:
            self.clock.set_visible(False)
            self.walk.set_visible(False)
            return
        end, length, name = min(self.timers)
        left = max(0, round(end - time.time()))
        hours, rest = divmod(left, 3600)
        self.clock.set_text(f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}")
        done = min(24, int(24 * (1 - left / length)))
        self.walk.set_text("." * done + "~=^.^=" + " " * (24 - done) + "  ( )")
        self.clock.set_tooltip_text(name)

    def say(self, text):
        self.answer.set_markup(to_markup(text))

    def set_buttons(self, *buttons):
        while child := self.buttons.get_first_child():
            self.buttons.remove(child)
        for item in buttons:
            self.buttons.append(item)

    # ---- highlighted text ----
    def open_at(self, x, y):
        if self.window.get_visible():
            self.hide()
            return
        if not self.claude:
            self.start_claude()
        self.show(x, y)
        if self.fresh:
            if self.timers:
                self.show_parts(self.clock, self.walk)
                self.draw_clock()
            reader = Gio.Subprocess.new(["wl-paste", "--primary", "--no-newline", "--type", "text"],
                                        Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
            reader.communicate_async(None, None, self.on_highlight)

    def on_highlight(self, reader, result):
        try:
            _, data, _ = reader.communicate_finish(result)
        except GLib.Error:
            return
        text = data.get_data().decode(errors="replace").strip() if data and data.get_size() else ""
        if text and self.fresh and self.window.get_visible():
            self.set_highlight(text[:20000])
            self.chip.set_visible(True)
            self.body.set_visible(True)

    def set_highlight(self, text):
        self.highlight, self.use_highlight = text, False
        self.draw_chip()

    def toggle_highlight(self):
        self.use_highlight = not self.use_highlight
        self.draw_chip()
        self.entry.grab_focus()

    def draw_chip(self):
        short = " ".join(self.highlight[:200].split())
        self.chip.set_label(f"✕ Using: “{short}”" if self.use_highlight else f"+ Add highlighted: “{short}”")
        self.chip.get_child().set_ellipsize(Pango.EllipsizeMode.END)
	self.chip.get_child().set_max_width_chars(42)

    # ---- talking to Claude ----
    def start_claude(self):
        if self.claude:
            self.claude.stop()
        self.waiting.clear()
        self.claude = Claude(self.on_event, self.on_exit)

    def on_exit(self):
        self.claude = None
        if self.busy:
            self.fail("Claude Code stopped unexpectedly.")

    def ask(self, text):
        text = text.strip()
        if self.busy or not (text or self.use_highlight):
            return
        timer = None if self.use_highlight else quick_timer(text)
        if timer and self.set_timer(*timer):
            self.note = f"[Artemis already set a {timer[0]} second timer called {timer[1]!r}.]\n"
            self.begin(text)
            self.finish("[happy] I’ll ping you, even if this is closed.")
            return
        message = f"{self.note}[Now: {time.strftime('%A %d %B %Y, %H:%M %Z')}]\n{text or 'Explain this briefly.'}"
        if self.use_highlight:
            message += f"\n\nText the user highlighted:\n<highlighted>\n{self.highlight}\n</highlighted>"
        self.last = (text or "Explain this", message)
        self.send()

    def send(self):
        text, message = self.last
        self.new_timer, self.note = None, ""
        self.begin(text)
        if not Gio.NetworkMonitor.get_default().get_network_available():
            self.fail("**I can’t get online.** Check your Wi-Fi, then try again.")
            return
        if not self.claude:
            self.start_claude()
        self.busy = True
        self.working("Thinking…")
        self.claude.send({"type": "user", "message": {"role": "user", "content": message}})

    def begin(self, text):
        self.set_highlight("")
        self.fresh, self.text = False, ""
        self.follow.set_text("")
        self.entry.set_visible(False)
        self.question.set_text(text)
        self.question.set_visible(True)

    def working(self, text):
        self.set_mood("thinking")
        self.say(text)
        self.show_parts(self.scroll)

    def on_event(self, event):
        kind = event["type"]
        if kind == "stream_event":
            part = event["event"]
            if part["type"] == "message_start":
                self.text = ""
            elif part["type"] == "content_block_start" and part["content_block"]["type"] in ("tool_use", "server_tool_use"):
                self.text = ""
                self.working("Searching the web…" if part["content_block"]["name"] == "WebSearch" else "Working on it…")
            elif part["type"] == "content_block_delta" and part["delta"]["type"] == "text_delta":
                self.text += part["delta"]["text"]
                if not self.text_tick:
                    self.text_tick = GLib.timeout_add(50, self.draw_text)
        elif kind == "control_request" and event["request"]["subtype"] == "can_use_tool":
            self.on_permission(event["request_id"], event["request"])
        elif kind == "user":
            for part in event["message"]["content"]:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    self.on_tool_done(part)
        elif kind == "result":
            self.on_result(event)

    def draw_text(self):
        self.text_tick = 0
        if self.busy and not self.asked:
            mood, text = split_mood(self.text)
            if text:
                self.say(text)
        return False

    def on_permission(self, request_id, request):
        tool, args = request["tool_name"], request["input"]
        if auto_allowed(tool, args):
            action = helper_args(args.get("command", "")) if tool == "Bash" else None
            if action and action[0] in ("timer", "cancel"):
                self.waiting[request.get("tool_use_id")] = action
            self.reply(request_id, args)
            return
        self.asked = (request_id, args)
        self.set_mood("ask")
        self.say(args.get("description") or f"Artemis wants to use {tool}.")
        self.command.set_text(args.get("command") or args.get("file_path") or json.dumps(args, indent=1))
        self.set_buttons(button("Allow", "main", lambda: self.decide(True)), button("Deny", "plain", lambda: self.decide(False)))
        self.show_parts(self.scroll, self.command_scroll, self.buttons)
        self.buttons.get_last_child().grab_focus()  # a stray Enter must not allow anything

    def decide(self, allow):
        if self.asked:
            (request_id, args), self.asked = self.asked, None
            self.working("Working on it…" if allow else "Okay, leaving it.")
            self.reply(request_id, args if allow else None)

    def reply(self, request_id, args):
        answer = {"behavior": "deny", "message": "The user said no."} if args is None else {"behavior": "allow", "updatedInput": args}
        self.claude.send({"type": "control_response",
                          "response": {"subtype": "success", "request_id": request_id, "response": answer}})

    def on_tool_done(self, result):
        action = self.waiting.pop(result.get("tool_use_id"), None)
        if not action or result.get("is_error"):
            return
        if action[0] == "cancel":
            self.timers = []
        else:
            self.add_timer(int(action[1]), action[2])

    def set_timer(self, seconds, name):
        if subprocess.run([HERE / "artemis-do", "timer", str(seconds), name], stdout=subprocess.DEVNULL).returncode:
            return False
        self.add_timer(seconds, name)
        return True

    def add_timer(self, seconds, name):
        self.new_timer = (time.time() + seconds, seconds, name)
        self.timers.append(self.new_timer)

    def on_result(self, event):
        self.busy = False
        if event.get("is_error") or event.get("subtype") != "success":
            self.fail(event.get("result") or "Something went wrong.")
            return
        self.finish(event.get("result") or "")

    def finish(self, result):
        mood, text = split_mood(result)
        self.answer_text = text
        self.say(text or "Done.")
        self.set_mood("nap" if self.new_timer else mood or "happy")
        parts = [self.scroll, self.foot]
        if self.new_timer:
            parts += [self.clock, self.walk]
            self.draw_clock()
        self.show_parts(*parts)
        self.follow.grab_focus()

    def fail(self, text):
        self.busy, self.asked = False, None
        self.set_mood("oops")
        self.say(text)
        self.set_buttons(button("Try again", "main", self.send))
        self.show_parts(self.scroll, self.buttons)

    def copy_answer(self):
        self.window.get_clipboard().set(self.answer_text)
        self.copy.set_label("Copied")
        GLib.timeout_add(1200, lambda: self.copy.set_label("Copy"))

    # ---- timers ----
    def ring(self, name):
        """False if the popup is in use; the caller then shows a normal notification."""
        if self.window.get_visible() or self.busy:
            return False
        self.timers = [t for t in self.timers if t[0] > time.time() + 1]
        self.entry.set_visible(False)
        self.question.set_text(name)
        self.question.set_visible(True)
        self.say("**Time’s up!**")
        self.set_buttons(button("Done", "main", self.hide), button("5 more minutes", "plain", lambda: self.snooze(name)))
        self.show_parts(self.scroll, self.buttons)
        self.set_mood("alarm")
        area = self.window.get_display().get_monitors()[0].get_geometry()
        # Takes no keyboard focus, so typing elsewhere is not interrupted.
        self.show(area.x + (area.width - WIDTH) // 2, area.y + 24, keyboard=False)
        return True

    def snooze(self, name):
        if self.set_timer(300, name):
            self.hide()
        else:
            self.say("**That didn’t work.** The timer was not set.")


API = """<node><interface name="local.artemis.App">
<method name="Show"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
<method name="Ring"><arg type="s" direction="in"/></method></interface></node>"""


def main():
    Gtk.init()
    if not Layer.is_supported():
        sys.exit("Artemis needs a Wayland desktop with layer-shell, such as KDE Plasma.")
    app, loop = Artemis(), GLib.MainLoop()

    def call(_bus, _sender, _path, _interface, method, args, invocation):
        if method == "Show":
            app.open_at(*args.unpack())
        elif not app.ring(*args.unpack()):
            invocation.return_dbus_error("local.artemis.Busy", "The popup is in use")
            return
        invocation.return_value(None)

    def on_bus(bus, _name):
        bus.register_object("/", Gio.DBusNodeInfo.new_for_xml(API).interfaces[0], call)

    Gio.bus_own_name(Gio.BusType.SESSION, "local.artemis.App", Gio.BusNameOwnerFlags.NONE, on_bus, None, lambda *_: loop.quit())
    loop.run()


if __name__ == "__main__":
    main()
