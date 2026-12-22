#!/usr/bin/env python3
"""
Pelican AC – READ-ONLY Modbus RTU scanner.
Only uses function 3 (read holding) and 4 (read input). Never writes.
Usage:  python pelican_scan.py COM5      (or /dev/ttyUSB0, /dev/tty.usbserial-xxx)
"""
import sys, time, csv
import serial
from serial.tools import list_ports

BAUDS   = [9600, 19200, 38400]
SLAVES  = range(1, 11)          # probe addresses 1-10
SCAN_TO = 300                   # scan registers 0..299
BLOCK   = 10

# ---------- Modbus helpers ----------
def crc16(data: bytes) -> bytes:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc.to_bytes(2, "little")

def split_frames(buf: bytes):
    """Split a byte burst into CRC-valid Modbus frames where possible."""
    out, i = [], 0
    while i < len(buf):
        for j in range(i + 4, len(buf) + 1):
            if crc16(buf[i:j-2]) == buf[j-2:j]:
                out.append((buf[i:j], True)); i = j; break
        else:
            out.append((buf[i:], False)); break
    return out

def read_regs(ser, slave, fc, addr, count, retries=2):
    """Returns (list_of_values, None) or (None, error_text)."""
    assert fc in (3, 4)          # read-only, enforced
    req = bytes([slave, fc, addr >> 8, addr & 0xFF, count >> 8, count & 0xFF])
    req += crc16(req)
    err = "timeout"
    for _ in range(retries + 1):
        ser.reset_input_buffer()
        ser.write(req); ser.flush()
        hdr = ser.read(3)
        if len(hdr) < 3:
            err = "timeout"; continue
        if hdr[0] == slave and hdr[1] == (fc | 0x80):
            ser.read(2)
            return None, f"exception {hdr[2]}"
        if hdr[0] != slave or hdr[1] != fc:
            err = f"unexpected {hdr.hex(' ')}"; time.sleep(0.1); continue
        rest = ser.read(hdr[2] + 2)
        frame = hdr + rest
        if len(frame) != 5 + hdr[2] or crc16(frame[:-2]) != frame[-2:]:
            err = "bad CRC/length"; time.sleep(0.1); continue
        data = frame[3:-2]
        return [int.from_bytes(data[k:k+2], "big") for k in range(0, len(data), 2)], None
    return None, err

def s16(v): return v - 0x10000 if v & 0x8000 else v

# ---------- Phase 1: passive listening ----------
def sniff(port, baud, seconds=8):
    print(f"\n--- Listening at {baud} baud for {seconds}s ---")
    frames, buf, last = [], b"", time.time()
    with serial.Serial(port, baud, timeout=0.02) as s:
        end = time.time() + seconds
        while time.time() < end:
            d = s.read(256)
            if d:
                buf += d; last = time.time()
            elif buf:
                frames.extend(split_frames(buf)); buf = b""
    if buf: frames.extend(split_frames(buf))
    good = 0
    for f, ok in frames[:40]:
        tag = f"CRC OK  slave={f[0]} fc={f[1]}" if ok else "no valid CRC"
        print(f"  {f.hex(' ')}   [{tag}]")
        good += ok
    print(f"  {len(frames)} bursts, {good} valid Modbus frames")
    return good

# ---------- Phase 2: probe baud/slave ----------
def probe(port):
    found = []
    for baud in BAUDS:
        with serial.Serial(port, baud, bytesize=8, parity="N", stopbits=1, timeout=0.3) as ser:
            for slave in SLAVES:
                for fc in (3, 4):
                    vals, err = read_regs(ser, slave, fc, 0, 1, retries=0)
                    if vals is not None or (err and err.startswith("exception")):
                        print(f"  ANSWER: baud={baud} slave={slave} fc={fc} -> {vals or err}")
                        found.append((baud, slave))
                        break
                time.sleep(0.05)
    return sorted(set(found))

# ---------- Phase 3: full scan ----------
def scan(port, baud, slave):
    rows = []
    with serial.Serial(port, baud, bytesize=8, parity="N", stopbits=1, timeout=0.3) as ser:
        for fc in (3, 4):
            print(f"\n=== fc{fc} ({'holding' if fc == 3 else 'input'}) baud={baud} slave={slave} ===")
            for start in range(0, SCAN_TO, BLOCK):
                vals, err = read_regs(ser, slave, fc, start, BLOCK)
                if vals is None:            # block failed -> try one by one
                    vals = []
                    for a in range(start, start + BLOCK):
                        v, e = read_regs(ser, slave, fc, a, 1, retries=0)
                        vals.append(v[0] if v else None)
                        time.sleep(0.02)
                for i, v in enumerate(vals):
                    if v is None: continue
                    a, sv = start + i, s16(v)
                    temp = " <- temp?" if sv != 0 and -400 <= sv <= 800 else ""
                    print(f"  reg {a:4d}: raw={v:5d}  signed={sv:6d}  /10={sv/10:7.1f}{temp}")
                    rows.append([fc, a, v, sv, sv / 10])
                time.sleep(0.05)
    fn = f"pelican_scan_{baud}_s{slave}.csv"
    with open(fn, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["fc", "register", "raw", "signed", "div10"]); w.writerows(rows)
    print(f"\nSaved {len(rows)} registers to {fn}")

# ---------- main ----------
if __name__ == "__main__":
    # if len(sys.argv) < 2:
    #     print("Usage: python pelican_scan.py <port>\nAvailable ports:")
    #     for p in list_ports.comports(): print(f"  {p.device}  {p.description}")
    #     sys.exit(1)
    port = "COM3"

    print("PHASE 1: passive listening (is anything talking on the bus?)")
    for b in BAUDS: sniff(port, b)

    print("\nPHASE 2: probing baud rates and slave addresses (read-only)")
    found = probe(port)
    if not found:
        print("\nNo answer. Try: swap A and B (harmless), check GND, check adapter LED blinks.")
        sys.exit(0)

    print("\nPHASE 3: full register scan (read-only)")
    for baud, slave in found[:2]:
        scan(port, baud, slave)
