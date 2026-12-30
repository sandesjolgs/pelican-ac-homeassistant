#!/usr/bin/env python3
"""Exvent/Enervent Pelican AC (PC115 V1.52) panel bus <-> MQTT bridge for Home Assistant."""
import os, time, json, queue
import serial
import paho.mqtt.client as mqtt

VERSION    = "1.1.0"
PORT       = os.environ.get("SERIAL_PORT", "")
READ_ONLY  = os.environ.get("READ_ONLY", "false").lower() == "true"
BASE, DISC = "pelican", "homeassistant"
SILENCE    = 60            # seconds without a valid frame before entities go unavailable
DEVICE = {"identifiers": ["pelican_ac"], "name": "Pelican AC",
          "manufacturer": "Exvent / Enervent", "model": "Pelican ACW (PC115 V1.52)",
          "sw_version": VERSION}

pages = {}                 # page cmd -> list of signed values
writes = queue.Queue()     # callables returning (cmd, data, check)
last_pub = {}
bus = {"online": False, "last_frame": 0.0}

# ---------- protocol ----------
# 80 | 01 01 | LEN | CMD | data | CS | 81
# A real byte 80-83 is sent as 82 followed by the inverted byte. LEN and CS ignore this.
def s8(v): return v - 256 if v > 127 else v

def special(b): return 0x80 <= b <= 0x83

def build(cmd, data, escape_cs=True):
    body = bytes([0x01, 0x01, len(data) + 7, cmd]) + bytes(d & 0xFF for d in data)
    cs = sum(body) & 0xFF
    out = bytearray([0x80])
    for b in body:
        out += bytes([0x82, b ^ 0xFF]) if special(b) else bytes([b])
    out += bytes([0x82, cs ^ 0xFF]) if special(cs) and escape_cs else bytes([cs])
    return bytes(out) + b"\x81"

def valid(f):
    return len(f) == f[3] and f[-1] == 0x81 and (sum(f[1:-2]) & 0xFF) == f[-2]

def read_frame(buf, i):
    """Frame starting at buf[i]. Returns (frame, next index), "wait" if incomplete, None if not a frame."""
    if i + 4 > len(buf): return "wait"
    L = buf[i + 3]
    if not 7 <= L <= 32: return None
    f, j = bytearray([0x80]), i + 1            # with escape bytes removed
    while len(f) < L - 1 and j < len(buf):
        if len(f) == L - 2 and valid(bytes(f) + buf[j:j + 2]):
            return bytes(f) + buf[j:j + 2], j + 2      # checksum sent unescaped
        b = buf[j]
        if b == 0x82:
            if j + 1 >= len(buf): break
            b, j = buf[j + 1] ^ 0xFF, j + 1
        elif special(b):
            break                              # raw 80/81/83 does not belong here
        f.append(b); j += 1
    if len(f) == L - 1 and j < len(buf):
        f.append(buf[j])
        if valid(f): return bytes(f), j + 1
    # An incomplete frame has no end byte yet. Anything else is noise.
    n = len(buf) - i
    return "wait" if n < L or (n < 2 * L and 0x81 not in buf[i + 4:]) else None

def parse(buf):
    out, i = [], 0
    while i < len(buf):
        if buf[i] == 0x80:
            r = read_frame(buf, i)
            if r == "wait": break
            if r:
                out.append(r[0]); i = r[1]; continue
        i += 1
    return out, buf[i:]

def g(cmd, i):
    d = pages.get(cmd)
    return d[i] if d is not None and len(d) > i else None

def u(cmd, i):
    v = g(cmd, i)
    return None if v is None else v & 0xFF

def flag(cmd, i, n):
    """Bit n of byte i on a page, as ON/OFF."""
    v = u(cmd, i)
    return None if v is None else ("ON" if v >> n & 1 else "OFF")

# ---------- derived values ----------
def coil():
    a, b = g(0xe6, 0), g(0xe6, 5)
    return None if a is None or b is None else a - b

def defrost_get():
    v = g(0xed, 0)
    return None if v is None else ("OFF" if v == -10 else str(v))

def valve():
    a, b = u(0xf3, 0), u(0xf2, 4)
    if a is None or b is None: return None
    if a & 1: return "opening"
    if a & 2: return "closing"
    return "closed" if b & 0x20 else "open"

# id: (name, page, byte, bit)
ALARMS = {
    "alarm_rotor":        ("Alarm rotor", 0xf0, 4, 0),
    "alarm_supply_cold":  ("Alarm supply air too cold", 0xf0, 4, 1),
    "alarm_supply_hot":   ("Alarm supply air too hot", 0xf0, 4, 2),
    "alarm_extract_cold": ("Alarm extract air too cold", 0xf0, 4, 3),
    "alarm_water_sensor": ("Alarm return water sensor", 0xf0, 4, 5),
    "alarm_coil_freeze":  ("Alarm heating coil freezing", 0xf0, 4, 6),
    "alarm_filter":       ("Alarm filter clogged", 0xf0, 4, 7),
    "filter_reminder":    ("Filter reminder", 0xf0, 5, 0),
    "emergency_stop":     ("Emergency stop", 0xf0, 5, 1),
}

def alarm_text():
    if g(0xf0, 5) is None: return None
    on = [n.removeprefix("Alarm ") for n, *where in ALARMS.values() if flag(*where) == "ON"]
    return ", ".join(on) or "none"

# ---------- writers: return (cmd, data, check) ----------
def w_fans(sup=None, ext=None):
    s = sup if sup is not None else g(0xe8, 0)
    e = ext if ext is not None else g(0xe8, 1)
    return 0x3c, [s, e], lambda: g(0xe8, 0) == s and g(0xe8, 1) == e

def w_block(cmd, page, idx, v):
    blk = list(pages[page]); blk[idx] = v
    return cmd, blk, lambda: g(page, idx) == v

def w_flag(cmd, n, on):
    return cmd, [1 if on else 0], lambda: flag(0xf0, 0, n) == ("ON" if on else "OFF")

def w_rh(on=None, limit=None):
    en = flag(0xf0, 0, 1) if on is None else ("ON" if on else "OFF")
    if en is None: raise ValueError("status not read yet")
    lim = g(0xea, 4) if limit is None else limit
    return 0x50, [lim, g(0xea, 5), 1 if en == "ON" else 0], \
           lambda: flag(0xf0, 0, 1) == en and g(0xea, 4) == lim

def w_boost(on):
    # The command also holds the overpressure settings. Send back what the unit reports.
    st = u(0xf0, 0)
    flags = (st >> 6 & 1) | (st >> 7 & 1) << 1 | (4 if on else 0)
    return 0x3e, [g(0xe8, 4), g(0xe8, 5), g(0xf0, 3), flags], \
           lambda: flag(0xf1, 0, 7) == ("ON" if on else "OFF")

def w_boost_cfg(amount=None, minutes=None):
    a = amount if amount is not None else u(0xf2, 0)
    m = minutes if minutes is not None else u(0xf2, 1)
    return 0x53, [a, m], lambda: u(0xf2, 0) == a and u(0xf2, 1) == m

def w_clear_alarms():
    return 0x6e, [], None

# ---------- entities ----------
T = ("°C", "temperature", "measurement")
# The numbers put the temperatures in this order on the device page.
SENSORS = {
    "supply_temp":          ("1 Supply air", *T, lambda: g(0xe6, 0)),
    "extract_temp":         ("2 Extract air", *T, lambda: g(0xe6, 1)),
    "outdoor_temp":         ("3 Outdoor air", *T, lambda: g(0xe6, 3)),
    "after_hrw_temp":       ("4 After heat recovery", *T, lambda: g(0xe6, 5)),
    "return_water":         ("5 Return water", *T, lambda: g(0xe6, 4)),
    "exhaust_temp":         ("6 Exhaust air", *T, lambda: g(0xe6, 2)),
    "coil_gain":            ("Heating coil gain", "°C", None, "measurement", coil),
    "hrw_efficiency":       ("Heat recovery efficiency", "%", None, "measurement", lambda: u(0xf1, 1)),
    "humidity":             ("Humidity", "%", "humidity", "measurement", lambda: g(0xea, 3)),
    "supply_speed_actual":  ("Supply fan actual speed", None, None, "measurement", lambda: g(0xf0, 1)),
    "extract_speed_actual": ("Extract fan actual speed", None, None, "measurement", lambda: g(0xf0, 2)),
    "heating_valve":        ("Heating valve", None, "enum", None, valve),
    "alarms":               ("Active alarms", None, None, None, alarm_text),
    "status_raw":           ("Status byte", None, None, None, lambda: u(0xf0, 0)),
}
# id: (name, device class, page, byte, bit)
BINARY = {
    **{k: (n, "problem", *where) for k, (n, *where) in ALARMS.items()},
    "rotor_running":  ("Rotor running", "running", 0xf1, 0, 2),
    "heating_active": ("Heating active", None, 0xf1, 0, 3),
    "rh_boosting":    ("Humidity boost active", None, 0xf1, 0, 1),
    "rotor_defrost":  ("Rotor frost protection", None, 0xf2, 4, 0),
    "coil_defrost":   ("Heating coil frost protection", None, 0xf2, 4, 2),
}
# id: (name, min, max, step, unit, getter, setter)
NUMBERS = {
    "supply_speed":  ("Supply fan speed", 1, 8, 1, None, lambda: g(0xe8, 0), lambda v: w_fans(sup=v)),
    "extract_speed": ("Extract fan speed", 1, 8, 1, None, lambda: g(0xe8, 1), lambda v: w_fans(ext=v)),
    "setpoint":      ("Supply air setpoint", 15, 25, 1, "°C", lambda: g(0xe7, 0),
                      lambda v: w_block(0x46, 0xe7, 0, v)),
    "hrw_summer":    ("HRW summer limit", 10, 20, 1, "°C", lambda: g(0xed, 5),
                      lambda v: w_block(0x64, 0xed, 5, v)),
    "boost_amount":  ("Boost amount", 1, 7, 1, None, lambda: u(0xf2, 0), lambda v: w_boost_cfg(amount=v)),
    "boost_minutes": ("Boost duration", 10, 240, 10, "min", lambda: u(0xf2, 1),
                      lambda v: w_boost_cfg(minutes=v)),
    "rh_limit":      ("Humidity limit", 25, 60, 5, "%", lambda: g(0xea, 4), lambda v: w_rh(limit=v)),
}
SWITCHES = {
    "heat_regulation": ("Heat regulation", lambda: flag(0xf0, 0, 3), lambda on: w_flag(0x32, 3, on)),
    "rotor":           ("Heat recovery rotor", lambda: flag(0xf0, 0, 2), lambda on: w_flag(0x33, 2, on)),
    "rh_auto":         ("Humidity control", lambda: flag(0xf0, 0, 1), lambda on: w_rh(on=on)),
    "boost":           ("Boost", lambda: flag(0xf1, 0, 7), w_boost),
}
SELECTS = {
    "defrost": ("HRW defrost setpoint", ["OFF", "0", "1", "2", "3", "4", "5"], defrost_get,
                lambda o: w_block(0x64, 0xed, 0, -10 if o == "OFF" else int(o))),
}
BUTTONS = {
    "clear_alarms": ("Clear alarms", w_clear_alarms),
}

# ---------- MQTT ----------
def discovery(c):
    def pub(comp, oid, name, cfg):
        slug = name.lstrip("0123456789 ").lower().replace(" ", "_")
        cfg.update({"name": name, "unique_id": f"pelican_{oid}",
                    "default_entity_id": f"{comp}.pelican_ac_{slug}",
                    "availability_topic": f"{BASE}/status", "device": DEVICE})
        if comp != "button": cfg["state_topic"] = f"{BASE}/{oid}/state"
        if comp in ("number", "switch", "select", "button"): cfg["command_topic"] = f"{BASE}/{oid}/set"
        c.publish(f"{DISC}/{comp}/pelican_ac/{oid}/config", json.dumps(cfg), retain=True)
    for oid, (name, unit, dc, sc, _) in SENSORS.items():
        cfg = {}
        if unit: cfg["unit_of_measurement"] = unit
        if dc: cfg["device_class"] = dc
        if sc: cfg["state_class"] = sc
        if dc == "enum": cfg["options"] = ["open", "opening", "closing", "closed"]
        if oid == "status_raw": cfg["entity_category"] = "diagnostic"
        pub("sensor", oid, name, cfg)
    for oid, (name, dc, *_) in BINARY.items():
        cfg = {"device_class": dc} if dc else {}
        if dc == "problem": cfg["entity_category"] = "diagnostic"
        pub("binary_sensor", oid, name, cfg)
    if READ_ONLY: return
    for oid, (name, mn, mx, step, unit, _, _) in NUMBERS.items():
        cfg = {"min": mn, "max": mx, "step": step}
        if unit: cfg["unit_of_measurement"] = unit
        pub("number", oid, name, cfg)
    for oid, (name, _, _) in SWITCHES.items():
        pub("switch", oid, name, {})
    for oid, (name, opts, _, _) in SELECTS.items():
        pub("select", oid, name, {"options": opts})
    for oid, (name, _) in BUTTONS.items():
        pub("button", oid, name, {})

def publish_states(c):
    def out(oid, v):
        if v is None: return
        v = str(v)
        if last_pub.get(oid) != v:
            last_pub[oid] = v
            c.publish(f"{BASE}/{oid}/state", v, retain=True)
    for oid, t in SENSORS.items():  out(oid, t[-1]())
    for oid, t in BINARY.items():   out(oid, flag(*t[2:]))
    for oid, t in NUMBERS.items():  out(oid, t[5]())
    for oid, t in SWITCHES.items(): out(oid, t[1]())
    for oid, t in SELECTS.items():  out(oid, t[2]())

def publish_status(c):
    c.publish(f"{BASE}/status", "online" if bus["online"] else "offline", retain=True)

def check_bus(c, got_frame=False):
    """Old values must not look live when the unit has gone quiet."""
    if got_frame: bus["last_frame"] = time.monotonic()
    online = got_frame or (bus["online"] and time.monotonic() - bus["last_frame"] < SILENCE)
    if online != bus["online"]:
        bus["online"] = online
        print("Unit is answering" if online else f"No data from the unit for {SILENCE} s")
        publish_status(c)

def on_connect(c, userdata, flags, rc, props=None):
    print(f"MQTT connected ({rc})")
    discovery(c)
    publish_status(c)
    if not READ_ONLY:
        c.subscribe(f"{BASE}/+/set")
    last_pub.clear()
    publish_states(c)

def on_message(c, userdata, msg):
    oid, p = msg.topic.split("/")[1], msg.payload.decode(errors="replace").strip()
    try:
        if msg.retain:
            raise ValueError("retained command ignored")
        if oid in NUMBERS:
            _, mn, mx, _, _, _, setter = NUMBERS[oid]
            v = int(float(p))
            if not mn <= v <= mx:
                raise ValueError(f"{v} outside {mn}-{mx}")
            writes.put(lambda: setter(v))
        elif oid in SWITCHES:
            if p.upper() not in ("ON", "OFF"):
                raise ValueError(p)
            on, setter = p.upper() == "ON", SWITCHES[oid][2]
            writes.put(lambda: setter(on))
        elif oid in SELECTS:
            _, opts, _, setter = SELECTS[oid]
            if p not in opts:
                raise ValueError(p)
            writes.put(lambda: setter(p))
        elif oid in BUTTONS:
            if p != "PRESS":
                raise ValueError(p)
            writes.put(BUTTONS[oid][1])
        else:
            return
        print(f"Queued: {oid} = {p}")
    except Exception as e:
        print(f"Rejected {oid} = {p}: {e}")

# ---------- serial loop ----------
def send(s, cmd, data, attempt):
    # The documents do not say if a special checksum is escaped, so every second try sends it plain.
    frame = build(cmd, data, escape_cs=attempt % 2 == 1)
    s.write(frame); s.flush()
    print(f"Sent {frame.hex(' ')}" + (f" (try {attempt})" if attempt > 1 else ""))

def serial_loop(c):
    while True:
        try:
            with serial.Serial(PORT, 19200, timeout=0.05) as s:
                print(f"Serial open: {PORT}")
                buf, pending = b"", None
                while True:
                    buf += s.read(256)
                    frames, buf = parse(buf)
                    changed = False
                    for f in frames:
                        cmd, data = f[4], [s8(b) for b in f[5:-2]]
                        if pages.get(cmd) != data:
                            pages[cmd] = data; changed = True
                    if changed:
                        publish_states(c)
                    check_bus(c, bool(frames))
                    if not (frames and not buf):
                        continue                      # only send in a bus gap
                    if pending:
                        cmd, data, check, deadline, tries = pending
                        if check():
                            print("  confirmed"); pending = None
                        elif time.monotonic() > deadline:
                            if tries >= 3:
                                print("  NOT confirmed after 3 tries"); pending = None
                            else:
                                send(s, cmd, data, tries + 1)
                                pending = (cmd, data, check, time.monotonic() + 6, tries + 1)
                    if pending is None and not writes.empty():
                        try:
                            cmd, data, check = writes.get()()
                            if None in data: raise ValueError("settings not read yet")
                        except Exception as e:
                            print(f"Cannot build command yet: {e!r}")
                            continue
                        send(s, cmd, data, 1)
                        pending = (cmd, data, check, time.monotonic() + 6, 1) if check else None
        except Exception as e:
            print(f"Serial error: {e} – retrying in 5 s")
            check_bus(c)
            time.sleep(5)

def main():
    print(f"Pelican AC {VERSION}")
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pelican_ac")
    if os.environ.get("MQTT_USER"):
        c.username_pw_set(os.environ["MQTT_USER"], os.environ.get("MQTT_PASS"))
    c.will_set(f"{BASE}/status", "offline", retain=True)
    c.on_connect, c.on_message = on_connect, on_message
    c.connect(os.environ.get("MQTT_HOST", "core-mosquitto"), int(os.environ.get("MQTT_PORT", 1883)))
    c.loop_start()
    serial_loop(c)

if __name__ == "__main__":
    main()
