#!/usr/bin/env python3
"""Control the MSI MysticLight MS-1608 keyboard controller (USB 0db0:1608) via /dev/hidraw.

Protocol (see NOTES.md): every write is a Feature report, ID 2, 64 bytes; the device
acks through Feature report ID 1, which echoes the command header.

  02 01 MM            select zones (bitmask, 01/02/04/08 = zones 1-4; any combination works, tested)
  02 02 <effect>      set effect for the selected zones
  02 a0               commit / save

Examples:
  msi_led.py steady ff0000                    # all zones red
  msi_led.py steady 00ffff --zones 1,3        # zones 1 and 3 cyan
  msi_led.py breathing ff0000 0000ff --speed fast
  msi_led.py wave rainbow --direction right
  msi_led.py off
  msi_led.py steady ffffff --byte7 0x07       # experiment: byte 7 (maybe brightness)
  msi_led.py raw 02 a0                        # send arbitrary bytes, print ack
"""
import argparse
import fcntl
import glob
import os
import sys

VID, PID = 0x0DB0, 0x1608


class LedError(RuntimeError):
    pass
REPORT_LEN = 64

MODES = {"off": 0, "steady": 1, "breathing": 2, "cycle": 3, "wave": 4}
PERIODS = {  # ms, from MSI Center captures (fast, medium, slow)
    "off": (600, 600, 600),
    "steady": (500, 500, 500),
    "breathing": (1200, 2400, 3600),
    "cycle": (400, 600, 800),
    "wave": (300, 500, 700),
}
RAINBOW = [
    (0x00, 0xFF0000), (0x10, 0xFFFF00), (0x20, 0x00FF00), (0x30, 0x00FFFF),
    (0x40, 0x0000FF), (0x50, 0xFF00FF), (0x64, 0xFF0000),
]


def _ioc(direction, nr, size):
    return (direction << 30) | (size << 16) | (ord("H") << 8) | nr


def hidiocsfeature(n):
    return _ioc(3, 0x06, n)


def hidiocgfeature(n):
    return _ioc(3, 0x07, n)


def find_device():
    for path in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        try:
            with open(os.path.join(path, "device/uevent")) as f:
                uevent = f.read()
        except OSError:
            continue
        if f"HID_ID=0003:{VID:08X}:{PID:08X}" in uevent:
            return "/dev/" + os.path.basename(path)
    raise LedError("MS-1608 not found (no hidraw node with ID 0db0:1608)")


class Device:
    def __init__(self, path, verbose=False, dry_run=False):
        self.verbose = verbose
        self.dry_run = dry_run
        self.fd = None if dry_run else os.open(path, os.O_RDWR)

    def send(self, payload):
        buf = bytearray(REPORT_LEN)
        buf[: len(payload)] = payload
        if self.verbose or self.dry_run:
            print("->", buf.rstrip(b"\0").hex(" "))
        if self.dry_run:
            return b""
        fcntl.ioctl(self.fd, hidiocsfeature(REPORT_LEN), bytes(buf))
        ack = bytearray(REPORT_LEN)
        ack[0] = 0x01
        fcntl.ioctl(self.fd, hidiocgfeature(REPORT_LEN), ack, True)
        if self.verbose:
            print("<-", bytes(ack).rstrip(b"\0").hex(" "))
        return bytes(ack)

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def parse_color(s):
    s = s.lstrip("#")
    if len(s) != 6:
        raise LedError(f"bad colour {s!r}, want RRGGBB")
    try:
        return int(s, 16)
    except ValueError:
        raise LedError(f"bad colour {s!r}, want RRGGBB") from None


def build_stops(colors):
    if colors == ["rainbow"]:
        return RAINBOW
    rgb = [parse_color(c) for c in colors] or [0xFFFFFF]
    if len(rgb) == 1:
        rgb = rgb * 2
    n = len(rgb) - 1
    return [(round(i * 100 / n), c) for i, c in enumerate(rgb)]


def effect_report(mode, period, stops, byte7, byte8, direction):
    r = bytearray([0x02, 0x02, MODES[mode]])
    r += period.to_bytes(2, "little") + b"\0\0"
    r += bytes([byte7, byte8, direction])
    for pos, c in stops:
        r += bytes([pos, (c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF])
    if len(r) > REPORT_LEN:
        raise LedError(f"too many colour stops ({len(stops)}); max {(REPORT_LEN - 10) // 4}")
    return r


def zone_masks(spec, together):
    zones = [int(z) for z in spec.split(",")]
    if any(z not in (1, 2, 3, 4) for z in zones):
        raise LedError("zones are 1-4")
    masks = [1 << (z - 1) for z in zones]
    return [sum(masks)] if together else masks


def apply(mode, colors=(), zones=(1, 2, 3, 4), speed="medium", direction="left", period=None,
          per_zone=False, device=None, dry_run=False, verbose=False):
    """Set one effect on some zones and commit. Library entry point for UIs; raises LedError on failure.

    colors: list of RRGGBB strings / ints, or ["rainbow"]. speed: fast/medium/slow.
    """
    apply_many([dict(zones=zones, mode=mode, colors=colors, speed=speed, direction=direction,
                     period=period, per_zone=per_zone)], device, dry_run, verbose)


def apply_many(groups, device=None, dry_run=False, verbose=False):
    """Set several zone groups (each its own effect), then commit once. Raises LedError.

    groups: iterable of dicts with keys zones, mode, colors, speed, direction, and optional period, per_zone.
    """
    plan = []
    for g in groups:
        mode = g["mode"]
        colors = [c if isinstance(c, str) else f"{c:06x}" for c in g.get("colors", ())]
        period = g.get("period")
        if period is None:
            period = PERIODS[mode][{"fast": 0, "medium": 1, "slow": 2}[g.get("speed", "medium")]]
        stops = [(0, 0), (0x64, 0)] if mode == "off" else build_stops(colors)
        report = effect_report(mode, period, stops, 0x0F, 0x01, 1 if g.get("direction") == "right" else 0)
        masks = zone_masks(",".join(str(z) for z in g["zones"]), together=not g.get("per_zone"))
        plan += [(mask, report) for mask in masks]
    dev = Device(device or ("-" if dry_run else find_device()), verbose, dry_run)
    try:
        for mask, report in plan:
            dev.send(bytes([0x02, 0x01, mask]))
            dev.send(report)
        dev.send(b"\x02\xa0")
    except OSError as e:
        raise LedError(f"device write failed: {e}") from e
    finally:
        dev.close()


def int0(s):
    return int(s, 0)


def main():
    try:
        _main()
    except LedError as e:
        sys.exit(str(e))


def _main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=list(MODES) + ["raw", "commit"])
    ap.add_argument("args", nargs="*", help="colours (RRGGBB, several = gradient, or 'rainbow'); for raw: hex bytes")
    ap.add_argument("--zones", default="1,2,3,4", help="comma list of zones 1-4 (default all)")
    ap.add_argument("--per-zone", action="store_true",
                    help="select zones one at a time like MSI Center (default: one combined bitmask)")
    ap.add_argument("--together", action="store_true", help=argparse.SUPPRESS)  # old flag, now the default
    ap.add_argument("--speed", choices=["fast", "medium", "slow"], default="medium")
    ap.add_argument("--period", type=int, help="period in ms (overrides --speed)")
    ap.add_argument("--direction", choices=["left", "right"], default="left", help="wave direction")
    ap.add_argument("--byte7", type=int0, default=0x0F, help="byte 7, normally 0x0f (brightness?)")
    ap.add_argument("--byte8", type=int0, default=0x01, help="byte 8, normally 0x01")
    ap.add_argument("--no-commit", action="store_true", help="skip the 02 a0 save")
    ap.add_argument("--device", help="hidraw path (default: auto-detect)")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("-n", "--dry-run", action="store_true", help="print reports, don't open the device")
    a = ap.parse_args()

    dev = Device(a.device or ("-" if a.dry_run else find_device()), a.verbose, a.dry_run)

    if a.mode == "raw":
        ack = dev.send(bytes(int(b, 16) for b in a.args))
        print("ack", ack.rstrip(b"\0").hex(" "))
        return
    if a.mode == "commit":
        dev.send(b"\x02\xa0")
        return

    speed = {"fast": 0, "medium": 1, "slow": 2}[a.speed]
    period = a.period if a.period is not None else PERIODS[a.mode][speed]
    stops = [(0, 0), (0x64, 0)] if a.mode == "off" else build_stops(a.args)
    report = effect_report(a.mode, period, stops, a.byte7, a.byte8, 1 if a.direction == "right" else 0)

    for mask in zone_masks(a.zones, together=not a.per_zone):
        dev.send(bytes([0x02, 0x01, mask]))
        dev.send(report)
    if not a.no_commit:
        dev.send(b"\x02\xa0")


if __name__ == "__main__":
    main()
