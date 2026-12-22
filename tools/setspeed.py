"""Set the fan speeds (WRITES to the unit) and wait for page e8 to confirm.

Usage: python setspeed.py <port> <supply 1-8> <extract 1-8>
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

def build(cmd, data):
    body = bytes([0x01, 0x01, len(data) + 7, cmd]) + bytes(data)
    return b"\x80" + body + bytes([sum(body) & 0xFF, 0x81])

assert build(0x3c, [3, 3]) == bytes.fromhex("80 01 01 09 3c 03 03 4d 81")  # matches captured frame

port, sup, exh = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
if not (1 <= sup <= 8 and 1 <= exh <= 8):
    sys.exit("Speeds must be 1-8")
cmd = build(0x3c, [sup, exh])

with serial.Serial(port, 19200, timeout=0.01) as s:
    for attempt in range(1, 4):
        # wait until a frame has just ended and nothing else is on the line
        buf, t = b"", time.time()
        while time.time() - t < 3:
            buf += s.read(64)
            frames, buf = parse(buf)
            if frames and not buf:
                break
        s.write(cmd); s.flush()
        print(f"Attempt {attempt}: sent {cmd.hex(' ')}")

        # watch for confirmation in page e8
        buf, t = b"", time.time()
        while time.time() - t < 5:
            buf += s.read(256)
            frames, buf = parse(buf)
            for f in frames:
                if f[4] == 0xe8:
                    print(f"  unit reports: supply={f[5]} extract={f[6]}")
                    if (f[5], f[6]) == (sup, exh):
                        print("  SUCCESS"); sys.exit(0)
    print("No confirmation after 3 attempts – nothing changed.")
