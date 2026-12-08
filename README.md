# Keyglow

Keyboard RGB lighting for MSI laptops with the **MS-1608** keyboard controller (USB `0db0:1608`), on Linux.
It also controls the brightness of single-colour keyboard backlights that the kernel exposes, for example through the
[msi-ec](https://github.com/BeardOverflow/msi-ec) driver.

Keyglow has a colour wheel, effects, per-zone colours, presets and a tray menu. It also comes with `msi-led`, a
command-line tool with no dependencies, and the reverse-engineered USB protocol, documented in [NOTES.md](NOTES.md).

> **Unofficial.** Keyglow is not affiliated with or endorsed by MSI. It was built by watching what MSI's Windows
> software sends to the controller. Every apply also saves the setting to the controller. Use it at your own risk.

![Keyglow main window](docs/screenshot.png)

## Does my laptop have this controller?

```sh
lsusb | grep -i 0db0:1608
```

If you see a line like `ID 0db0:1608 Micro Star International MysticLight MS-1608`, Keyglow gives you the full
RGB controls.

Many MSI laptops, for example most Katana and Sword models, instead have a single-colour backlight run by the
embedded controller. If your kernel exposes it as an LED, Keyglow opens in **brightness mode**: Off, Low, Medium and
High, in the window and the tray. Check for the LED with:

```sh
ls /sys/class/leds/ | grep kbd_backlight
```

If nothing shows up on an MSI laptop, the [msi-ec](https://github.com/BeardOverflow/msi-ec) driver may add it. If
your laptop has both, you get the RGB controls with a brightness control in the footer.

| Laptop | Status |
|---|---|
| MSI Crosshair A16 HX | RGB: all effects, all zones |
| MSI Katana GF66 12UD | Brightness mode, with msi-ec (EC firmware 1584EMS1.112) |

If another laptop works for you, please open an issue so it can be added to the table.

## Features

- **Effects:** steady, breathing, colour cycle, wave (left or right), off, each with three speeds.
- **Four zones,** each with its own effect. Click zones on the animated keyboard preview; Ctrl+click selects several.
- **Colour wheel** with brightness, hex entry and quick colours. Animated effects take gradients of up to 8 colours.
- **12 built-in presets,** plus your own, saved with one click.
- **Tray menu** for switching presets, optional start at login, and restoring your lighting at startup.
- **Live mode,** which sends changes to the keyboard as you edit.

The on-screen keyboard is an approximation. Zone 1 is confirmed to be the leftmost. The preview assumes zones 1–3
are equal thirds of the main keys and zone 4 is the number pad.

On the MS-1608, keyboard **brightness** (Fn+F8) is not handled by the RGB controller. The embedded controller
manages it, so use the Fn keys, or msi-ec where it supports your laptop.

Brightness mode writes to `/sys/class/leds/*kbd_backlight/brightness` when you have permission. Otherwise it goes
through systemd-logind, which lets the logged-in user set it without root.

## Install

### Debian / Ubuntu package

Download the `.deb` from [Releases](../../releases), then:

```sh
sudo apt install ./keyglow_*_all.deb
```

This installs:
- Keyglow, in your app menu;
- the `msi-led` command;
- a udev rule, so you don't need root to control the keyboard.

For the tray icon on GNOME you also need the AppIndicator extension. Ubuntu includes it; on other distributions,
install `gnome-shell-extension-appindicator`.

### From source

Requirements: Python 3.9+, PyGObject with GTK 3 and the cairo bridge, and optionally Ayatana AppIndicator for the
tray. On Debian or Ubuntu:

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-ayatanaappindicator3-0.1
git clone https://github.com/jrhunter77/keyglow && cd keyglow
sudo cp tools/99-msi-ms1608.rules /etc/udev/rules.d/ && sudo udevadm control --reload && sudo udevadm trigger
python3 app/launch.py
```

To build the `.deb` yourself, run `packaging/build-deb.sh`. The package is written to `dist/`.

## Command line

```sh
msi-led steady ff0000                         # whole keyboard red
msi-led steady 00ffff --zones 1,3             # zones 1 and 3 cyan
msi-led breathing ff0000 0000ff --speed slow  # gradient breathing
msi-led wave rainbow --direction right
msi-led off
msi-led -n wave rainbow                       # dry run: print the reports, don't touch the device
```

From a source checkout, use `python3 tools/msi_led.py` instead of `msi-led`.

## Protocol

Every write is a 64-byte HID Feature report with ID 2, and the device acknowledges it through Feature report 1:

```
02 01 MM                                    select zones (bitmask: 01 = zone 1 ... 08 = zone 4)
02 02 mode period(u16 LE) 00 00 0f 01 dir   set effect: mode 0 off, 1 steady, 2 breathing, 3 cycle, 4 wave
      [pos R G B] x up to 13                  gradient stops, pos 0x00-0x64
02 a0                                       commit / save
```

The full notes are in [NOTES.md](NOTES.md). If you have a different MSI controller (another `0db0:` ID), USB
captures from MSI Center on Windows are the way to add support. Contributions are welcome.

## Licence

MIT. See [LICENSE](LICENSE).
