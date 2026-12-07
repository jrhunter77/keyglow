"""Bridge between the app's zone configs and the msi_led protocol module."""
import json
import os
import sys

try:  # packaged: msi_led.py is copied into this package
    from . import msi_led
except ImportError:  # running from the source tree: use tools/msi_led.py
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
    import msi_led

from .effects import device_colors

PERIODS = msi_led.PERIODS


def status():
    """Returns (state, text): state is 'ok', 'missing' or 'denied'."""
    try:
        path = msi_led.find_device()
    except msi_led.LedError:
        return "missing", "Keyboard controller not found"
    if not os.access(path, os.R_OK | os.W_OK):
        return "denied", f"No permission for {path}"
    return "ok", f"MS-1608 connected · {path}"


def apply_zones(zones):
    """zones: list of 4 zone configs. Zones with identical configs share one write. Returns error text or None."""
    groups = {}
    for i, cfg in enumerate(zones):
        g = dict(mode=cfg["mode"], colors=device_colors(cfg), speed=cfg["speed"], direction=cfg["direction"])
        groups.setdefault(json.dumps(g, sort_keys=True), (g, []))[1].append(i + 1)
    try:
        msi_led.apply_many([dict(g, zones=zs) for g, zs in groups.values()])
    except msi_led.LedError as e:
        return str(e)
    return None
