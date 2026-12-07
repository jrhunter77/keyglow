"""Zone config model, colour helpers and the on-screen effect preview.

A zone config is a dict: mode (off/steady/breathing/cycle/wave), colors (list of RRGGBB),
speed (fast/medium/slow), direction (left/right).
"""
import math

MODES = [
    ("steady", "Steady", "One solid colour"),
    ("breathing", "Breathing", "Fades in and out"),
    ("cycle", "Colour cycle", "Shifts through the colours"),
    ("wave", "Wave", "Colours roll across the keys"),
    ("off", "Off", "Lights off"),
]
MODE_NAMES = {k: n for k, n, _ in MODES}
SPEEDS = ["fast", "medium", "slow"]
# Same ms periods as msi_led.PERIODS; duplicated so the preview works without the device module.
PERIODS = {"off": (600,) * 3, "steady": (500,) * 3, "breathing": (1200, 2400, 3600),
           "cycle": (400, 600, 800), "wave": (300, 500, 700)}
RAINBOW = ["ff0000", "ffff00", "00ff00", "00ffff", "0000ff", "ff00ff", "ff0000"]
MAX_STOPS = 8


def default_zone():
    return {"mode": "steady", "colors": ["ffffff"], "speed": "medium", "direction": "right"}


def normalize(cfg):
    z = default_zone()
    if isinstance(cfg, dict):
        z.update({k: cfg[k] for k in z if k in cfg})
    if z["mode"] not in MODE_NAMES:
        z["mode"] = "steady"
    if z["speed"] not in SPEEDS:
        z["speed"] = "medium"
    if z["direction"] not in ("left", "right"):
        z["direction"] = "right"
    cols = [c.lower().lstrip("#") for c in z["colors"] if isinstance(c, str)]
    cols = [c for c in cols if len(c) == 6 and all(ch in "0123456789abcdef" for ch in c)]
    z["colors"] = cols[:MAX_STOPS] or ["ffffff"]
    return z


def device_colors(cfg):
    """The colour list actually sent to the keyboard for this config."""
    if cfg["mode"] == "off":
        return []
    if cfg["mode"] == "steady":
        return cfg["colors"][:1]
    return cfg["colors"]


def hex_to_rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "".join(f"{max(0, min(255, round(c * 255))):02x}" for c in rgb)


def sample(colors, x):
    """Linear gradient through evenly spaced stops, x in 0..1."""
    rgbs = [hex_to_rgb(c) for c in colors]
    if len(rgbs) == 1:
        return rgbs[0]
    x = min(max(x, 0.0), 1.0) * (len(rgbs) - 1)
    i = min(int(x), len(rgbs) - 2)
    f = x - i
    a, b = rgbs[i], rgbs[i + 1]
    return tuple(a[k] + (b[k] - a[k]) * f for k in range(3))


def sample_loop(colors, p):
    """Gradient that wraps smoothly: loops if first == last stop, otherwise ping-pongs."""
    p %= 1.0
    if len(colors) > 2 and colors[0] == colors[-1]:
        return sample(colors, p)
    return sample(colors, 1 - abs(2 * p - 1))


def period_s(cfg):
    return PERIODS[cfg["mode"]][SPEEDS.index(cfg["speed"])] / 1000


def preview_color(cfg, x, t):
    """Approximate colour of a key at horizontal position x (0..1) at time t (s)."""
    mode, cols = cfg["mode"], cfg["colors"]
    if mode == "off":
        return (0.0, 0.0, 0.0)
    if mode == "steady":
        return hex_to_rgb(cols[0])
    p = period_s(cfg)
    if mode == "breathing":
        k, f = divmod(t / p, 1.0)
        c = hex_to_rgb(cols[int(k) % len(cols)])
        i = math.sin(math.pi * f) ** 2
        return tuple(v * i for v in c)
    if mode == "cycle":
        return sample_loop(cols, t / (p * 12))
    sign = 1 if cfg["direction"] == "right" else -1
    return sample_loop(cols, x - sign * t / (p * 8))


def summary(cfg):
    if cfg["mode"] in ("steady", "off"):
        return MODE_NAMES[cfg["mode"]]
    s = f"{MODE_NAMES[cfg['mode']]} · {cfg['speed'].capitalize()}"
    if cfg["mode"] == "wave":
        s += " · " + ("→" if cfg["direction"] == "right" else "←")
    return s
