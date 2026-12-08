# MSI_LED: Linux control for the MSI Crosshair A16 HX keyboard RGB (MS-1608)

The keyboard backlight is a separate USB HID controller, `0db0:1608` "MysticLight MS-1608". Its protocol has been
reverse-engineered from MSI Center USB captures and **works on Linux**. Full details and test log: `NOTES.md`.

## Current state (2026-12-07)
- `tools/msi_led.py`: working CLI, no dependencies. Auto-finds the hidraw node by USB ID.
  `python3 tools/msi_led.py steady ffffff`, `... wave rainbow --direction right`, `... breathing ff0000 0000ff --speed slow`,
  `... off`, `--zones 1,3`, `-v` (show reports + acks), `-n` (dry run, no device).
- udev rule `tools/99-msi-ms1608.rules` is installed in `/etc/udev/rules.d/`, so no sudo is needed.
- `msi_led.apply(...)` / `apply_many(groups)` (different effect per zone, one commit) are the library entry points;
  they raise `LedError`.
- **Keyglow** (`app/`): the full GTK 3 app (original branding, app id `io.github.jrhunter77.Keyglow`; never use MSI/Mystic Light
  branding). Animated keyboard preview with clickable zones, colour wheel, gradient stops, presets, tray, autostart.
  Run from source: `python3 app/launch.py`. Package: `packaging/build-deb.sh` → `dist/keyglow_<ver>_all.deb`
  (copies `tools/msi_led.py` into the package; also installs `msi-led` CLI and the udev rule). Settings and user presets:
  `~/.config/keyglow/settings.json`. Needs `python3-gi-cairo` (a .deb dependency).
- Brightness mode (v1.2): `app/keyglow/backlight.py` drives `/sys/class/leds/*kbd_backlight` (sysfs write, else
  logind `Session.SetBrightness`). No MS-1608 + LED present → brightness-only window/tray (the Katana GF66 12UD via msi-ec);
  both present → RGB UI with a footer brightness control. Tested only against a simulated LED dir, not on the Katana yet.
- Preview zone layout is a guess (3 equal parts of the main block + numpad = zone 4): `widgets.zone_of()`.
- `tools/msi_led_tray.py`: first, minimal GTK 3 tray app (superseded by Keyglow) (presets menu + controls window), state in `~/.config/msi_led/state.json`.
  Tray needs `gir1.2-ayatanaappindicator3-0.1` (not installed as of 2026-12-07); without it, it runs as a plain window.

## Protocol in brief
- Every write: Feature report ID 2, 64 bytes (`HIDIOCSFEATURE`). Ack: read Feature report ID 1 (`HIDIOCGFEATURE`), echoes the header.
- `02 01 MM` select zones: bitmask, any combination (`01` = zone 1 = leftmost … `08` = zone 4, `0f` = all).
- `02 02 <mode> <period u16 LE ms> 00 00 0f 01 <dir> [PP RR GG BB]...` set effect for the selected zones.
  Modes 0 off, 1 steady, 2 breathing, 3 colour cycle, 4 wave. PP = stop position 0x00–0x64. Up to 13 stops.
  Dir 0 left, 1 right (wave).
- `02 a0` commit/save.
- Byte 7 is **not** brightness (tested 0x00/0x03: no change). Brightness is EC-side (Fn+F8), not on this USB device.

## Verified on hardware
Steady colours, combined and per-zone selection, zone subsets, wave rainbow, breathing gradients.

## Conventions
- Keep test results and protocol findings in `NOTES.md` (dated sections).
- Test on hardware by running the tool and asking the user what the keyboard shows; the acks don't prove the effect.
