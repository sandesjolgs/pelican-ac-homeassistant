"""Live decoder: prints every page once and then each byte that changes. Never writes.

Usage: python decode.py [port] [seconds]     All frames are also saved to frames.log.
"""
import serial, time, sys
port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
dur  = int(sys.argv[2]) if len(sys.argv) > 2 else 120

def parse(buf):
    out, i = [], 0
    while i <= len(buf) - 6:
        if buf[i] == 0x80:
            L = buf[i + 3]
            if 6 <= L <= 64:
                if i + L > len(buf):
                    break                       # wait for rest of frame
                f = buf[i:i + L]
                if f[-1] == 0x81 and (sum(f[1:-2]) & 0xFF) == f[-2]:
                    out.append(bytes(f)); i += L; continue
        i += 1
    return out, buf[i:]

def s8(v): return v - 256 if v > 127 else v

latest, buf, t0 = {}, b"", time.time()
log = open("frames.log", "a")
with serial.Serial(port, 19200, timeout=0.05) as s:
    print(f"Listening {dur}s at 19200 8N1 – change things on the panel now and note the time.\n")
    while time.time() - t0 < dur:
        buf += s.read(256)
        frames, buf = parse(buf)
        for f in frames:
            ts = time.strftime("%H:%M:%S")
            log.write(f"{ts} {f.hex(' ')}\n")
            key, data = f[1:3].hex() + "/" + f"{f[4]:02x}", f[5:-2]
            if key not in latest:
                print(f"{ts} NEW    {key}: {' '.join(f'{b:3d}' for b in data)}")
            elif data != latest[key]:
                diffs = [f"[{i}] {s8(a)}->{s8(b)}" for i, (a, b) in enumerate(zip(latest[key], data)) if a != b]
                print(f"{ts} CHANGE {key}: {', '.join(diffs)}")
            latest[key] = data

print("\n=== Final values (signed decimal) ===")
for k in sorted(latest):
    print(f"{k}: {' '.join(f'{s8(b):4d}' for b in latest[k])}")
