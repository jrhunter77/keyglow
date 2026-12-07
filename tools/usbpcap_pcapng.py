"""Minimal reader for pcapng files captured on Windows with USBPcap (link type 249).

No dependencies. Yields one dict per USBPcap packet.
Usage: python3 tools/usbpcap_pcapng.py <file.pcapng> [device_address]
    prints every control transfer (setup + data) and interrupt packet, one line each.
"""
import struct
import sys

XFER = {0: 'ISO', 1: 'INTR', 2: 'CTRL', 3: 'BULK'}
STAGE = {0: 'SETUP', 1: 'DATA', 2: 'STATUS', 3: 'COMPLETE'}
LINKTYPE_USBPCAP = 249


def read_packets(path):
    with open(path, 'rb') as f:
        data = f.read()
    off = 0
    endian = '<'
    linktypes = []
    while off + 8 <= len(data):
        btype, blen = struct.unpack_from(endian + 'II', data, off)
        if btype == 0x0A0D0D0A:
            bom = data[off + 8:off + 12]
            endian = '<' if bom == b'\x4d\x3c\x2b\x1a' else '>'
            btype, blen = struct.unpack_from(endian + 'II', data, off)
            linktypes = []
        elif btype == 1:  # interface description block
            linktypes.append(struct.unpack_from(endian + 'H', data, off + 8)[0])
        elif btype == 6:  # enhanced packet block
            iface, ts_hi, ts_lo, caplen, _orig = struct.unpack_from(endian + 'IIIII', data, off + 8)
            pkt = data[off + 28:off + 28 + caplen]
            ts = ((ts_hi << 32) | ts_lo) / 1e6
            if iface < len(linktypes) and linktypes[iface] == LINKTYPE_USBPCAP and len(pkt) >= 27:
                (hlen, irp, status, func, info, bus, dev, ep, xt, dlen) = struct.unpack_from('<HQIHBHHBBI', pkt)
                p = {
                    'ts': ts, 'irp': irp, 'status': status, 'function': func,
                    'dir': 'IN' if info & 1 else 'OUT',  # info bit0: 1 = device->host (completion)
                    'bus': bus, 'dev': dev, 'ep': ep, 'xfer': XFER.get(xt, xt),
                    'stage': STAGE.get(pkt[27]) if xt == 2 and hlen >= 28 else None,
                    'data': pkt[hlen:hlen + dlen],
                }
                yield p
        if blen < 12:
            break
        off += blen


def describe_setup(s):
    bmrt, breq, wval, widx, wlen = struct.unpack('<BBHHH', s[:8])
    name = {0x09: 'SET_REPORT', 0x01: 'GET_REPORT', 0x0a: 'SET_IDLE', 0x06: 'GET_DESCRIPTOR'}.get(breq, f'req{breq:#04x}')
    rtype = {1: 'Input', 2: 'Output', 3: 'Feature'}.get(wval >> 8, wval >> 8)
    if bmrt & 0x60 != 0x20:  # standard request, not HID class
        name = {0x06: 'GET_DESCRIPTOR', 0x09: 'SET_CONFIGURATION'}.get(breq, f'std{breq:#04x}')
        return f'{name} bm={bmrt:#04x} wValue={wval:#06x} wIndex={widx} wLength={wlen}'
    if breq in (0x01, 0x09):
        return f'{name} {rtype} id={wval & 0xff} len={wlen}'
    return f'{name} bm={bmrt:#04x} wValue={wval:#06x} wIndex={widx} wLength={wlen}'


if __name__ == '__main__':
    path = sys.argv[1]
    want = int(sys.argv[2]) if len(sys.argv) > 2 else None
    t0 = None
    for p in read_packets(path):
        if want is not None and p['dev'] != want:
            continue
        t0 = p['ts'] if t0 is None else t0
        head = f"{p['ts'] - t0:9.3f} {p['bus']}.{p['dev']}.{p['ep'] & 0x7f} {p['xfer']:4} {p['dir']:3}"
        if p['stage'] == 'SETUP' and len(p['data']) >= 8:
            print(head, 'SETUP', describe_setup(p['data']), p['data'][8:].hex(' '))
        else:
            print(head, p['stage'] or '', p['data'].hex(' '))
