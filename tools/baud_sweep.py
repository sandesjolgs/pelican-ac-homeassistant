"""Listen at common baud rates and parities to find the bus settings. Never writes.

Usage: python baud_sweep.py [port]
"""
import serial, time, sys
port = sys.argv[1] if len(sys.argv) > 1 else "COM3"

def crc16(d):
    c = 0xFFFF
    for b in d:
        c ^= b
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return c.to_bytes(2, "little")

def has_modbus(buf):
    for i in range(len(buf)):
        for j in range(i + 4, len(buf) + 1):
            if crc16(buf[i:j-2]) == buf[j-2:j]:
                return True
    return False

for baud in (1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200):
    for par in ("N", "E"):
        with serial.Serial(port, baud, parity=par, timeout=0.02) as s:
            s.reset_input_buffer()
            bursts, buf, end = [], b"", time.time() + 4
            while time.time() < end:
                d = s.read(256)
                if d: buf += d
                elif buf: bursts.append(buf); buf = b""
            if buf: bursts.append(buf)
        total = sum(map(len, bursts))
        ok = sum(has_modbus(b) for b in bursts)
        print(f"\n{baud:6d} 8{par}1: {len(bursts)} bursts, {total} bytes, {ok} with valid Modbus CRC")
        for b in bursts[:4]:
            print("    ", b.hex(" "))
