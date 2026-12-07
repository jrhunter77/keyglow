# MSI Crosshair A16 HX: MS-1608 keyboard RGB notes

## Step 1: read-only descriptor dump (2026-12-06)

Raw files in this folder:
- `lsusb_0db0_1608.txt`: `lsusb -v -d 0db0:1608` (run as a normal user, so the report descriptor shows as unavailable there)
- `report_descriptor_hidraw1.bin` / `.hex`: from `/sys/class/hidraw/hidraw1/device/report_descriptor`

### USB
- Bus 001, device 003, `usb-0000:06:00.3-1.3/input0`, Full Speed (12 Mbps)
- One interface, HID class 3, subclass 0, protocol 0 (not a boot keyboard, so it is a separate controller from the keyboard)
- Strings: manufacturer "MSI", product "MysticLight MS-1608", serial "0"
- One endpoint: 0x81 interrupt IN, 4-byte max packet, 1 ms interval. There is **no OUT endpoint**, so all host-to-device traffic goes over control transfers (SET_REPORT on EP0).
- Bound to `hid-generic`, exposed as `/dev/hidraw1` (`crw------- root root`, so a udev rule is needed later)

### HID report descriptor (44 bytes)

```
06 FF 00     Usage Page (Vendor 0xFF00)
09 01        Usage (0x01)
A1 01        Collection (Application)
85 01          Report ID (1)
09 01          Usage (0x01)
75 08          Report Size (8)
95 3F          Report Count (63)
15 00          Logical Min (0)
26 FF 00       Logical Max (255)
B1 02          Feature (Data,Var,Abs)               -> Feature report 1, 63 data bytes
85 01          Report ID (1)
09 01          Usage (0x01)
91 02          Output (Data,Var,Abs)                -> Output report 1, 63 data bytes
85 02          Report ID (2)
09 02          Usage (0x02)
15 00 / 26 FF 00 / 75 08 / 95 3F
B1 82          Feature (Data,Var,Abs,Volatile)      -> Feature report 2, 63 data bytes
C0           End Collection
```

| Report | Type | Size on the wire | Likely use |
|---|---|---|---|
| ID 1 | Output | 64 bytes (ID + 63) | Commands (SET_REPORT, Output) |
| ID 1 | Feature | 64 bytes | Commands or state read-back (SET/GET_FEATURE) |
| ID 2 | Feature (volatile) | 64 bytes | Probably status/ack read-back |

No Input report is declared even though EP 0x81 exists, so reads most likely happen through GET_FEATURE.

This layout (64-byte reports, IDs 1 and 2, vendor page 0xFF00) is **not** the 185-byte / 0xFF00 Mystic Light format used by MSI motherboard controllers (MS-7Bxx etc.) in OpenRGB, so that code path can't be reused as is.

### What to watch for in the captures (step 2)
- In Wireshark, filter `usb.device_address == <addr> && usb.transfer_type == 0x02` (control). SET_REPORT is `bRequest 0x09`; `wValue` high byte is the report type (0x02 Output, 0x03 Feature), low byte the report ID.
- GET_REPORT is `bRequest 0x01`; note which report ID MSI Center reads after each write.
- Also note whether anything ever arrives on EP 0x81 (4-byte interrupt IN), for example when pressing Fn+F8.

## Capture 00_install_and_detect.pcapng (2026-12-06, 941 s, usbmon0 = all buses)

Parse with `python3 tools/usbmon_pcapng.py <file>` (no tshark installed; the script needs no dependencies).
The MS-1608 kept address **bus 1, device 3** inside the VM. Device 4 (bus 1) is Bluetooth: 64k bulk packets of noise.

All 53 control transfers to the MS-1608 are standard Windows HID setup, nothing lighting-specific:
- t=0–0.35 s: enumeration. Device/config/string descriptors, MS OS string descriptor 0xEE (stalls, so no
  Microsoft OS descriptors), device qualifier (stalls), SET_IDLE (`21 0a`), GET_DESCRIPTOR report (same 44 bytes as on Linux).
- t=214–859 s: 37 more SET_IDLE requests (`21 0a 00 00 00 00 00 00`) and nothing else. Each one is the Windows HID driver
  starting the device again (driver reloads / handle opens during the MSI Center install), not a command.
- **No SET_REPORT (0x09) or GET_REPORT (0x01) at all**, and nothing on the interrupt IN endpoint.
  MSI Center never sent a lighting command or read state during this capture.

**Correction:** MSI Center's Features page in the VM does list **Mystic Light 3.0.38.6** as installed (alongside
MSI AI Engine, MSI Companion, User Scenario). Capture 00 just didn't include opening it. Next capture: open Mystic Light.

## Capture 01_open_no_option.pcapng (2026-12-06, usbmon1)

Opening Mystic Light in the VM: 9 SET_IDLE (`21 0a`) requests to the MS-1608 and nothing else. No SET_REPORT,
no GET_REPORT, no interrupt IN. Mystic Light shows no lighting page. So it decides the device is unsupported
**without sending any report to the controller**: the check is somewhere else (most likely the EC / ACPI WMI
interface or MSI's own drivers, none of which exist in the VM). The VM route is a dead end; next is Windows To Go on
an external USB SSD, booted natively, capturing with Wireshark + USBPcap.

The two "Other devices" with warnings in the VM's Device Manager (PCI Device, PCI Simple Communications
Controller) are QEMU's virtio balloon/serial devices, not MSI hardware.

## Native Windows on the MSI (2026-12-07)

Windows 11 (build 26300 ISO) installed on the internal NVMe (150 GB partition; the rest is reserved for Ubuntu).
**Mystic Light shows the keyboard natively**, so the VM failure really was the missing EC/MSI drivers.
Next: install USBPcap 1.5.4 standalone (this Wireshark installer has no USBPcap option) and capture.
Capture files are numbered from 10 to avoid clashing with the VM captures (see the list in this session / VM_SETUP.md §9).

## Protocol decoded from native captures 10–19 (2026-12-07)

Parse with `python3 tools/usbpcap_pcapng.py captures/<file> 3` (USBPcap, link type 249). The MS-1608 is **bus 1,
device 3**. The first ~30 packets of every file are USBPcap's synthetic descriptor dump for all devices; ignore them.

### Transport
- Every write is **SET_REPORT, Feature, report ID 2** (`21 09 02 03 00 00 40 00`), 64 bytes, byte 0 = `02`.
- After each write MSI Center does **GET_REPORT, Feature, report ID 1** (`a1 01 01 03 00 00 40 00`). The device echoes the
  command header (the first 3 bytes, or the first 9–10 for `02 02`), starting with `02`. It works as an ack; no error case was seen.
- Nothing on the interrupt IN endpoint, Output report 1 never used.

### Commands (byte 0 is always the report ID `02`)

| Bytes | Meaning |
|---|---|
| `02 01 MM` | Select zone(s). MM is a bitmask: `01`, `02`, `04`, `08` = zones 1–4 (left to right presumably; MSI Center always sends them one at a time) |
| `02 02 …` | Set the effect for the selected zone (layout below) |
| `02 a0` | Commit / save. Sent once after the 4 zones when the user presses Apply (and on some UI changes). Probably stores to flash |

`02 02` layout (offsets in the 64-byte report):

| Offset | Value | Meaning |
|---|---|---|
| 2 | `00` off, `01` steady, `02` breathing, `03` color cycle, `04` wave | Mode |
| 3–4 | u16 LE, ms | Period. Breathing 1200/2400/3600 (fast/med/slow), color cycle 400/600/800, wave 300/500/700. Steady sends 500 (or 0); ignored |
| 5–6 | `00 00` | Unknown, always 0 (maybe the high half of a u32 period) |
| 7 | `0f` | Always 0x0f. Possibly brightness (max) — **untested** |
| 8 | `01` | Always 1. Unknown |
| 9 | `00` / `01` | Wave direction (`01` = right in the `*_right` captures; default wave sent `00`, presumably left). Stays set when switching modes |
| 10… | repeated `PP RR GG BB` | Gradient stops: position 0x00–0x64 (0–100 %) then RGB. First stop at 0, last at 0x64 |

Examples:
- Steady red: `02 02 01 f4 01 00 00 0f 01 00 | 00 ff 00 00 | 64 ff 00 00`
- Off: `02 02 00 58 02 00 00 0f 01 00 | 00 00 00 00 | 64` (sic, last stop has no colour bytes, all zero anyway)
- Rainbow (breathing/cycle/wave default): stops at 0,16,32,48,64,80,100 % = red, yellow, green, cyan, blue, magenta, red
- "Customize" breathing: zone colour → `ff b9 0f` (orange) at 50 % → zone colour

Each zone gets its own `02 01` + `02 02` pair, so zones can have different modes (18_zones mixes steady cyan and breathing).

### Not on USB
- **Brightness (15) and Fn+F8 (19): zero traffic to the MS-1608.** Keyboard brightness is handled by the EC, not by this controller.
- 12_static_green, 13_static_blue and 17_effect_wave_slow_left only contain `02 a0`: the colour/effect writes happened outside
  the capture window. Not needed, the format is clear from the others.

### Next
Test on Linux via `/dev/hidraw*` (`HIDIOCSFEATURE` with report ID 2, then `HIDIOCGFEATURE` report 1 as ack), starting with
`02 01 0f` (all zones at once? untested) and a steady colour, then `02 a0`. Check whether byte 7 changes brightness.

**Decision (2026-12-07):** native Windows is no longer needed for this project. Remaining work (Linux hidraw tool, testing byte 7) is Linux-only. Brightness / Fn+F8 (EC-side) is out of scope for now.

## Linux control works (2026-12-07)

Tool: `tools/msi_led.py` (no dependencies). udev rule `tools/99-msi-ms1608.rules` installed in `/etc/udev/rules.d/`, so
`/dev/hidraw1` is `root:plugdev 0660` and no sudo is needed. The tool finds the hidraw node by USB ID itself.

Tested on the keyboard:
- **Steady red, zones 1–4 one at a time** (MSI Center's sequence): works, whole keyboard red. Acks identical to Windows.
- **Combined zone mask `02 01 0f`** followed by a single `02 02`: works, whole keyboard green. One select + one effect
  is enough for all zones (`--together`).
- **Byte 7** (`0x0f` normally): `0x03` and `0x00` on steady white gave **no visible change**, still full brightness.
  So it isn't brightness, at least not in steady mode. The device echoes whatever value is sent. Left at `0x0f`.
  Brightness stays EC-side (Fn+F8), as the captures suggested.

Open questions (optional): byte 7 / byte 8 in the animated modes; whether `02 a0` is needed for the setting to apply
or only to survive a reboot / sleep; how many gradient stops the controller accepts (the report fits 13).
- **Wave rainbow, right**: `--together` (one `02 01 0f`) and per-zone (four `02 01` + `02 02` pairs) look the same on the
  keyboard, so the combined mask is fine for animated modes too. Breathing red→blue (slow) also accepted.
- **Zone subsets**: `02 01 05` (zones 1+3) on a white keyboard gave red, white, red, white, so any bitmask combination
  works and **zone 1 is the leftmost**. The tool now uses one combined mask by default (`--per-zone` for MSI Center's way).
