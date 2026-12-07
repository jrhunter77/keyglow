"""Minimal reader for pcapng files captured on Linux usbmon (link type 220 / usb-linux-mmap).

No dependencies. Yields one dict per usbmon event (submit 'S', complete 'C', error 'E').
"""
import struct
import sys

HDR = struct.Struct('<QcBBBHccqiiII8siiII')  # 64 bytes
assert HDR.size == 64
XFER = {0: 'ISO', 1: 'INTR', 2: 'CTRL', 3: 'BULK'}


def read_packets(path):
    with open(path, 'rb') as f:
        data = f.read()
    off = 0
    endian = '<'
    while off + 8 <= len(data):
        btype, blen = struct.unpack_from(endian + 'II', data, off)
        if btype == 0x0A0D0D0A:  # section header: check byte order
            bom = data[off + 8:off + 12]
            endian = '<' if bom == b'\x4d\x3c\x2b\x1a' else '>'
            btype, blen = struct.unpack_from(endian + 'II', data, off)
        elif btype == 6:  # enhanced packet block
            _iface, ts_hi, ts_lo, caplen, _origlen = struct.unpack_from(endian + 'IIIII', data, off + 8)
            pkt = data[off + 28:off + 28 + caplen]
            ts = ((ts_hi << 32) | ts_lo) / 1e6
            if len(pkt) >= 64:
                (urb_id, typ, xt, ep, dev, bus, fsetup, fdata, _s, _us, status,
                 length, len_cap, setup, *_rest) = HDR.unpack_from(pkt)
                yield {
                    'ts': ts, 'urb': urb_id, 'type': typ.decode(), 'xfer': XFER.get(xt, xt),
                    'ep': ep, 'dev': dev, 'bus': bus, 'status': status,
                    'setup': setup if fsetup == b'\x00' else None,
                    'length': length, 'data': pkt[64:64 + len_cap],
                }
        if blen < 12:
            break
        off += blen


if __name__ == '__main__':
    from collections import Counter
    c = Counter((p['bus'], p['dev'], p['xfer']) for p in read_packets(sys.argv[1]))
    for k, v in sorted(c.items()):
        print(k, v)
