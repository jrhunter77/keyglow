"""Keyboard backlight brightness through the kernel LED class (e.g. msi-ec's msiacpi::kbd_backlight).

Writes go straight to sysfs when the user may write it (udev rule / video group), otherwise through
systemd-logind's Session.SetBrightness, which lets the active session's user set LED brightness unprivileged.
"""
import glob
import os

from gi.repository import Gio, GLib

LED_GLOB = "/sys/class/leds/*kbd_backlight*"
LEVEL_NAMES = {1: ["Off", "On"], 2: ["Off", "Low", "High"], 3: ["Off", "Low", "Medium", "High"]}


class Backlight:
    def __init__(self, path):
        self.path = path
        self.name = os.path.basename(path)

    def _read(self, f):
        with open(os.path.join(self.path, f)) as fh:
            return int(fh.read().strip())

    @property
    def max(self):
        return self._read("max_brightness")

    def get(self):
        try:
            return self._read("brightness")
        except (OSError, ValueError):
            return None

    def level_names(self):
        m = self.max
        if m in LEVEL_NAMES:
            return LEVEL_NAMES[m]
        return ["Off"] + [str(i) for i in range(1, m + 1)]

    def set(self, value):
        """Set brightness. Returns None on success, else an error message."""
        value = max(0, min(int(value), self.max))
        target = os.path.join(self.path, "brightness")
        if os.access(target, os.W_OK):
            try:
                with open(target, "w") as fh:
                    fh.write(str(value))
                return None
            except OSError:
                pass  # fall through to logind
        try:
            bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            bus.call_sync("org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
                          "org.freedesktop.login1.Session", "SetBrightness",
                          GLib.Variant("(ssu)", ("leds", self.name, value)),
                          None, Gio.DBusCallFlags.NONE, 3000, None)
            return None
        except GLib.Error as e:
            return f"couldn’t set backlight ({e.message})"


def find():
    paths = sorted(glob.glob(LED_GLOB))
    for p in paths:
        bl = Backlight(p)
        try:
            if bl.max > 0:
                return bl
        except (OSError, ValueError):
            continue
    return None
