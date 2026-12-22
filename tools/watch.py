"""Print the live temperatures from page e6. Never writes.

Usage: python watch.py [port]
"""
import serial, time, sys

def parse(buf):
    out, i = [], 0
    while i <= len(buf) - 6:
        if buf[i] == 0x80:
            L = buf[i + 3]
            if 6 <= L <= 64:
                if i + L > len(buf): break
                f = buf[i:i + L]
                if f[-1] == 0x81 and (sum(f[1:-2]) & 0xFF) == f[-2]:
                    out.append(bytes(f)); i += L; continue
        i += 1
    return out, buf[i:]

def s8(v): return v - 256 if v > 127 else v

port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
buf = b""
with serial.Serial(port, 19200, timeout=0.05) as s:
    print("time      outdoor  afterHRW  supply  coil+  returnW  extract")
    while True:
        buf += s.read(256)
        frames, buf = parse(buf)
        for f in frames:
            if f[4] == 0xe6:
                sup, ext, exh, out, ret, hrw = (s8(b) for b in f[5:11])
                print(f"{time.strftime('%H:%M:%S')}  {out:6d}  {hrw:8d}  {sup:6d}  {sup-hrw:+5d}  {ret:7d}  {ext:7d}")
