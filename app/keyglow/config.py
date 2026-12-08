"""Settings, presets and autostart."""
import copy
import json
import os
import shutil
import sys

from gi.repository import GLib

from . import APP_ID
from .effects import RAINBOW, default_zone, normalize

CONFIG_DIR = os.path.join(GLib.get_user_config_dir(), "keyglow")
SETTINGS_FILE = os.path.join(CONFIG_DIR, "settings.json")
AUTOSTART_FILE = os.path.join(GLib.get_user_config_dir(), "autostart", APP_ID + ".desktop")


def _p(name, mode, colors, speed="medium", direction="right"):
    cfg = {"mode": mode, "colors": colors, "speed": speed, "direction": direction}
    return {"name": name, "zones": [dict(cfg) for _ in range(4)]}


BUILTIN_PRESETS = [
    _p("Arctic White", "steady", ["ffffff"]),
    _p("Crimson", "steady", ["ff0020"]),
    _p("Electric Blue", "steady", ["0050ff"]),
    _p("Toxic Green", "steady", ["40ff00"]),
    _p("Rainbow Wave", "wave", RAINBOW),
    _p("Rainbow Cycle", "cycle", RAINBOW, "slow"),
    _p("Sunset", "wave", ["ff2a00", "ff8c00", "ff007f", "ff2a00"], "slow"),
    _p("Ocean", "wave", ["0011ff", "00c8ff", "00ffb0", "0011ff"], "medium", "left"),
    _p("Aurora", "cycle", ["00ff87", "00b3ff", "8a2be2", "00ff87"], "slow"),
    _p("Ember", "breathing", ["ff3000", "ff9000"], "medium"),
    _p("Heartbeat", "breathing", ["ff0030"], "fast"),
    _p("Off", "off", ["000000"]),
]


def _norm_preset(p):
    zones = p.get("zones") if isinstance(p, dict) else None
    if not isinstance(zones, list) or len(zones) != 4:
        return None
    return {"name": str(p.get("name") or "Preset")[:40], "zones": [normalize(z) for z in zones]}


class Settings:
    def __init__(self):
        data = {}
        try:
            with open(SETTINGS_FILE) as f:
                data = json.load(f)
        except (OSError, ValueError):
            pass
        zones = data.get("zones")
        self.zones = [normalize(z) for z in zones] if isinstance(zones, list) and len(zones) == 4 \
            else [default_zone() for _ in range(4)]
        self.user_presets = [p for p in map(_norm_preset, data.get("user_presets", [])) if p]
        self.live = bool(data.get("live", False))
        self.restore_on_start = bool(data.get("restore_on_start", False))
        bl = data.get("backlight")
        self.backlight = bl if isinstance(bl, int) and bl >= 0 else None

    def save(self):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump({"zones": self.zones, "user_presets": self.user_presets, "live": self.live,
                       "restore_on_start": self.restore_on_start,
                       "backlight": self.backlight}, f, indent=1)
        os.replace(tmp, SETTINGS_FILE)

    def add_preset(self, name, zones):
        self.user_presets = [p for p in self.user_presets if p["name"] != name]
        self.user_presets.append({"name": name, "zones": copy.deepcopy(zones)})
        self.save()

    def delete_preset(self, name):
        self.user_presets = [p for p in self.user_presets if p["name"] != name]
        self.save()


def launch_command():
    exe = shutil.which("keyglow")
    me = os.path.realpath(sys.argv[0])
    if exe and os.path.realpath(exe) == me:
        return "keyglow"
    return f'"{sys.executable}" "{me}"'


OLD_AUTOSTART_FILE = os.path.join(GLib.get_user_config_dir(), "autostart", "local.Keyglow.desktop")  # app id < 1.1


def autostart_enabled():
    if os.path.exists(OLD_AUTOSTART_FILE):
        os.remove(OLD_AUTOSTART_FILE)
        set_autostart(True)
    return os.path.exists(AUTOSTART_FILE)


def set_autostart(on):
    if not on:
        if os.path.exists(AUTOSTART_FILE):
            os.remove(AUTOSTART_FILE)
        return
    os.makedirs(os.path.dirname(AUTOSTART_FILE), exist_ok=True)
    with open(AUTOSTART_FILE, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Keyglow\n"
                "Comment=Keyboard lighting (starts in the tray)\n"
                f"Exec={launch_command()} --hidden\nIcon={APP_ID}\nTerminal=false\n"
                "X-GNOME-Autostart-enabled=true\n")
