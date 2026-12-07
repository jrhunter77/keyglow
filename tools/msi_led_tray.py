#!/usr/bin/env python3
"""GTK 3 tray app for the MSI MS-1608 keyboard RGB. Built on msi_led.apply().

Tray icon needs the AppIndicator typelib (Ubuntu: sudo apt install gir1.2-ayatanaappindicator3-0.1)
and GNOME's AppIndicator extension. Without it the control window opens as a normal app.

  msi_led_tray.py            tray icon (or window if no tray support)
  msi_led_tray.py --window   also open the control window at start
"""
import json
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import msi_led  # noqa: E402

AppIndicator = None
for _ns in ("AyatanaAppIndicator3", "AppIndicator3"):
    try:
        gi.require_version(_ns, "0.1")
        AppIndicator = getattr(__import__("gi.repository", fromlist=[_ns]), _ns)
        break
    except (ValueError, ImportError):
        pass

APP_ID = "msi-led-tray"
STATE_FILE = os.path.join(GLib.get_user_config_dir(), "msi_led", "state.json")
MAX_COLORS = 6
MODES = [("steady", "Steady"), ("breathing", "Breathing"), ("cycle", "Colour cycle"),
         ("wave", "Wave"), ("off", "Off")]
DEFAULT_STATE = {"mode": "steady", "colors": ["ffffff"], "rainbow": False, "zones": [1, 2, 3, 4],
                 "speed": "medium", "direction": "left"}
PRESETS = [
    ("White", dict(mode="steady", colors=["ffffff"], rainbow=False)),
    ("Red", dict(mode="steady", colors=["ff0000"], rainbow=False)),
    ("Green", dict(mode="steady", colors=["00ff00"], rainbow=False)),
    ("Blue", dict(mode="steady", colors=["0000ff"], rainbow=False)),
    ("Rainbow wave", dict(mode="wave", rainbow=True)),
    ("Rainbow cycle", dict(mode="cycle", rainbow=True)),
    ("Off", dict(mode="off")),
]


def load_state():
    try:
        with open(STATE_FILE) as f:
            return {**DEFAULT_STATE, **json.load(f)}
    except (OSError, ValueError):
        return dict(DEFAULT_STATE)


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=1)


def apply_state(state):
    """Send state to the keyboard. Returns None on success, else an error message."""
    if not state["zones"]:
        return "No zones selected"
    if state["mode"] == "steady":
        colors = state["colors"][:1]
    elif state["rainbow"]:
        colors = ["rainbow"]
    else:
        colors = state["colors"]
    try:
        msi_led.apply(state["mode"], colors, state["zones"], state["speed"], state["direction"])
    except (msi_led.LedError, ValueError) as e:
        return str(e)
    return None


def rgba_to_hex(rgba):
    return "".join(f"{round(c * 255):02x}" for c in (rgba.red, rgba.green, rgba.blue))


def hex_to_rgba(h):
    rgba = Gdk.RGBA()
    rgba.parse("#" + h)
    return rgba


class ControlWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(title="Keyboard RGB")
        self.app = app
        self.set_border_width(12)
        self.set_resizable(False)
        self.set_icon_name("input-keyboard")
        self.connect("delete-event", self.on_delete)

        grid = Gtk.Grid(row_spacing=8, column_spacing=12)
        self.add(grid)
        row = 0

        def label(text):
            lbl = Gtk.Label(label=text, xalign=1)
            lbl.get_style_context().add_class("dim-label")
            return lbl

        self.mode = Gtk.ComboBoxText()
        for key, name in MODES:
            self.mode.append(key, name)
        self.mode.connect("changed", lambda *_: self.update_sensitivity())
        grid.attach(label("Effect"), 0, row, 1, 1)
        grid.attach(self.mode, 1, row, 1, 1)
        row += 1

        # colours: a row of colour buttons plus +/- buttons
        self.color_box = Gtk.Box(spacing=4)
        self.color_buttons = []
        self.add_btn = Gtk.Button.new_from_icon_name("list-add-symbolic", Gtk.IconSize.BUTTON)
        self.add_btn.set_tooltip_text("Add colour (gradient)")
        self.add_btn.connect("clicked", lambda *_: self.add_color("ffffff"))
        self.del_btn = Gtk.Button.new_from_icon_name("list-remove-symbolic", Gtk.IconSize.BUTTON)
        self.del_btn.set_tooltip_text("Remove last colour")
        self.del_btn.connect("clicked", lambda *_: self.remove_color())
        self.color_row = Gtk.Box(spacing=4)
        self.color_row.pack_start(self.color_box, False, False, 0)
        self.color_row.pack_start(self.add_btn, False, False, 0)
        self.color_row.pack_start(self.del_btn, False, False, 0)
        self.color_label = label("Colours")
        grid.attach(self.color_label, 0, row, 1, 1)
        grid.attach(self.color_row, 1, row, 1, 1)
        row += 1

        self.rainbow = Gtk.CheckButton(label="Rainbow")
        self.rainbow.connect("toggled", lambda *_: self.update_sensitivity())
        grid.attach(self.rainbow, 1, row, 1, 1)
        row += 1

        zone_box = Gtk.Box(spacing=0)
        zone_box.get_style_context().add_class("linked")
        self.zones = []
        for z in range(1, 5):
            b = Gtk.ToggleButton(label=str(z))
            b.set_tooltip_text(f"Zone {z} ({'leftmost' if z == 1 else 'rightmost' if z == 4 else 'middle'})")
            zone_box.pack_start(b, True, True, 0)
            self.zones.append(b)
        grid.attach(label("Zones"), 0, row, 1, 1)
        grid.attach(zone_box, 1, row, 1, 1)
        row += 1

        self.speed = Gtk.ComboBoxText()
        for s in ("fast", "medium", "slow"):
            self.speed.append(s, s.capitalize())
        self.speed_label = label("Speed")
        grid.attach(self.speed_label, 0, row, 1, 1)
        grid.attach(self.speed, 1, row, 1, 1)
        row += 1

        self.direction = Gtk.ComboBoxText()
        self.direction.append("left", "Left")
        self.direction.append("right", "Right")
        self.dir_label = label("Direction")
        grid.attach(self.dir_label, 0, row, 1, 1)
        grid.attach(self.direction, 1, row, 1, 1)
        row += 1

        self.status = Gtk.Label(xalign=0)
        self.status.set_line_wrap(True)
        self.status.set_max_width_chars(36)
        grid.attach(self.status, 0, row, 2, 1)
        row += 1

        apply_btn = Gtk.Button(label="Apply")
        apply_btn.get_style_context().add_class("suggested-action")
        apply_btn.connect("clicked", lambda *_: self.on_apply())
        btns = Gtk.Box(spacing=6, halign=Gtk.Align.END)
        btns.pack_end(apply_btn, False, False, 0)
        grid.attach(btns, 0, row, 2, 1)
        apply_btn.set_can_default(True)
        self.set_default(apply_btn)

        self.load(app.state)

    def add_color(self, hexcol):
        if len(self.color_buttons) >= MAX_COLORS:
            return
        b = Gtk.ColorButton.new_with_rgba(hex_to_rgba(hexcol))
        self.color_buttons.append(b)
        self.color_box.pack_start(b, False, False, 0)
        b.show()
        self.update_sensitivity()

    def remove_color(self):
        if len(self.color_buttons) > 1:
            self.color_buttons.pop().destroy()
        self.update_sensitivity()

    def load(self, st):
        self.mode.set_active_id(st["mode"])
        for b in self.color_buttons:
            b.destroy()
        self.color_buttons = []
        for c in st["colors"][:MAX_COLORS] or ["ffffff"]:
            self.add_color(c)
        self.rainbow.set_active(st["rainbow"])
        for i, b in enumerate(self.zones):
            b.set_active(i + 1 in st["zones"])
        self.speed.set_active_id(st["speed"])
        self.direction.set_active_id(st["direction"])
        self.update_sensitivity()

    def read(self):
        return {
            "mode": self.mode.get_active_id(),
            "colors": [rgba_to_hex(b.get_rgba()) for b in self.color_buttons],
            "rainbow": self.rainbow.get_active(),
            "zones": [i + 1 for i, b in enumerate(self.zones) if b.get_active()],
            "speed": self.speed.get_active_id(),
            "direction": self.direction.get_active_id(),
        }

    def update_sensitivity(self):
        mode = self.mode.get_active_id()
        animated = mode in ("breathing", "cycle", "wave")
        rainbow = self.rainbow.get_active() and animated
        for w in (self.color_label, self.color_row):
            w.set_sensitive(mode != "off" and not rainbow)
        self.rainbow.set_sensitive(animated)
        self.add_btn.set_sensitive(mode != "steady" and len(self.color_buttons) < MAX_COLORS)
        self.del_btn.set_sensitive(len(self.color_buttons) > 1)
        for w in (self.speed_label, self.speed):
            w.set_sensitive(animated)
        for w in (self.dir_label, self.direction):
            w.set_sensitive(mode == "wave")

    def on_apply(self):
        self.app.apply(self.read())

    def show_status(self, err):
        if err:
            self.status.set_markup(f"<span foreground='#e01b24'>{GLib.markup_escape_text(err)}</span>")
        else:
            self.status.set_text("Applied.")

    def on_delete(self, *_):
        if self.app.indicator:
            self.hide()
            return True  # keep running in the tray
        Gtk.main_quit()
        return False


class TrayApp:
    def __init__(self, show_window):
        self.state = load_state()
        self.window = ControlWindow(self)
        self.indicator = None
        if AppIndicator:
            self.indicator = AppIndicator.Indicator.new(
                APP_ID, "input-keyboard-symbolic", AppIndicator.IndicatorCategory.HARDWARE)
            self.indicator.set_title("Keyboard RGB")
            self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            self.indicator.set_menu(self.build_menu())
        if show_window or not self.indicator:
            self.window.show_all()

    def build_menu(self):
        menu = Gtk.Menu()
        for name, preset in PRESETS:
            item = Gtk.MenuItem(label=name)
            item.connect("activate", lambda _w, p=preset: self.apply({**self.state, **p}))
            menu.append(item)
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label="Reapply last")
        item.connect("activate", lambda *_: self.apply(self.state))
        menu.append(item)
        item = Gtk.MenuItem(label="Controls…")
        item.connect("activate", lambda *_: self.present_window())
        menu.append(item)
        menu.append(Gtk.SeparatorMenuItem())
        item = Gtk.MenuItem(label="Quit")
        item.connect("activate", lambda *_: Gtk.main_quit())
        menu.append(item)
        menu.show_all()
        return menu

    def present_window(self):
        self.window.show_all()
        self.window.present()

    def apply(self, state):
        err = apply_state(state)
        if not err:
            self.state = state
            save_state(state)
            self.window.load(state)
        self.window.show_status(err)
        if err and not self.window.get_visible():
            self.present_window()


def main():
    GLib.set_prgname(APP_ID)
    # libayatana-appindicator warns that it is deprecated in favour of its GMenu-based -glib variant; harmless
    GLib.log_set_handler("libayatana-appindicator", GLib.LogLevelFlags.LEVEL_WARNING, lambda *_: None)
    TrayApp(show_window="--window" in sys.argv)
    Gtk.main()


if __name__ == "__main__":
    main()
