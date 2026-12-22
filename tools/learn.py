"""Guided capture: do an action on the panel and see which command it sent. Never writes.

Usage: python learn.py [port]     Results are also saved to learn.log.
"""
import serial, time, sys, threading

STEPS = [
    ("setp_up",    "TEMPERATURES -> SETPOINT (BÖRV): raise by 1 degree"),
    ("setp_down",  "SETPOINT back to where it was"),
    ("rotor_off",  "Press the LEFT button (rotor off, left lamp goes dark)"),
    ("rotor_on",   "Press the LEFT button again (rotor on)"),
    ("heat_off",   "Press the MIDDLE button (heat regulation toggle)"),
    ("heat_on",    "Press the MIDDLE button again (back to how it was)"),
    ("boost_on",   "From the normal display press MENU twice (BOOST / FORCERING), then UP once"),
    ("boost_off",  "MENU twice again, then UP once"),
    ("rh_on",      "MENU -> %RH -> %RH AUTO -> ON"),
    ("rh_off",     "%RH AUTO -> OFF"),
    # The panel sends service settings only when you leave the service menu,
    # so go all the way back to the normal display before ending these steps.
    ("summer_up",  "Service menu -> HRW SUMMER (VVX SOMMAR): raise by 1, then exit to the normal display"),
    ("summer_down","Service menu -> HRW SUMMER back to where it was, then exit to the normal display"),
]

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
IGNORE = {(0xec, None), (0xf1, None), (0x47, 1), (0xea, 3)}   # counters / noise

port = sys.argv[1] if len(sys.argv) > 1 else "COM3"
state, events, cyclic, latest = {"label": None}, [], set(), {}

def reader():
    buf, t0 = b"", time.time()
    with serial.Serial(port, 19200, timeout=0.05) as s:
        while True:
            buf += s.read(256)
            frames, buf = parse(buf)
            for f in frames:
                cmd, data, ts = f[4], f[5:-2], time.strftime("%H:%M:%S")
                if time.time() - t0 < 15:
                    cyclic.add(cmd); latest[cmd] = data; continue
                if cmd not in cyclic:
                    msg = f"COMMAND {cmd:02x}: {f.hex(' ')}  data={[s8(b) for b in data]}"
                else:
                    old, latest[cmd] = latest.get(cmd), data
                    if old is None or old == data: continue
                    diffs = [f"[{i}] {s8(a)}->{s8(b)}" for i, (a, b) in enumerate(zip(old, data))
                             if a != b and (cmd, None) not in IGNORE and (cmd, i) not in IGNORE]
                    if not diffs: continue
                    msg = f"change  {cmd:02x}: {', '.join(diffs)}"
                if state["label"]:
                    events.append((state["label"], ts, msg))

threading.Thread(target=reader, daemon=True).start()
print("Learning the normal cycle for 15 s – don't touch the panel...")
time.sleep(16)
print("Cyclic pages:", " ".join(f"{c:02x}" for c in sorted(cyclic)))

with open("learn.log", "a") as log:
    for n, (name, instr) in enumerate(STEPS, 1):
        label = f"{n}:{name}"
        print(f"\n--- Step {n}: {instr}")
        if input("    Enter = start, s = skip: ").strip().lower() == "s":
            continue
        state["label"] = label
        input("    Do it now. Press Enter when done...")
        time.sleep(5)
        state["label"] = None
        mine = [e for e in events if e[0] == label]
        log.write(f"\n=== {label} ===\n")
        for _, ts, msg in mine:
            print(f"    {ts} {msg}"); log.write(f"{ts} {msg}\n")
        if not mine:
            print("    (nothing captured)"); log.write("(nothing captured)\n")
print("\nDone. The results are in learn.log.")
