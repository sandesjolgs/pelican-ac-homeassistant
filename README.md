# Pelican AC for Home Assistant

Read and control an Exvent/Enervent **Pelican AC** ventilation unit (control board PC115, about 2003–2008) from Home Assistant, over the RS-485 bus the wall panel uses.

The board does not speak Modbus on this bus. It uses its own small protocol, worked out by listening to the panel. The full description is in [docs/protocol.md](docs/protocol.md).

> **Use at your own risk.** This is not made or supported by Exvent, Enervent or Zehnder. It has been tested on one unit: a Pelican ACW-CG from 2006 with PC115 V1.52. The control box contains 230 V. Unplug the unit before you open it.

## What you get

| Type | Entities |
|---|---|
| Sensors | Supply, extract, outdoor and exhaust air, air after heat recovery, return water, humidity, actual fan speeds, heat recovery efficiency, heating valve, active alarms |
| Binary sensors | One per alarm, filter reminder, rotor running, heating active, frost protection |
| Numbers | Supply and extract fan speed (1–8), supply air setpoint (15–25 °C), HRW summer limit, boost amount and duration, humidity limit |
| Switches | Heat regulation, heat recovery rotor, humidity control, boost |
| Select | Heat recovery defrost setpoint |
| Button | Clear alarms |

New in 1.1.0, from the manufacturer's bus description: alarms and Clear alarms, boost amount and duration, humidity limit, efficiency and status from the unit itself. Boost, boost duration and the humidity limit have been tried on a real unit. The alarms and Clear alarms have only been tested against a simulated one, because the real unit had no active alarms. If the unit goes quiet for 60 seconds, all entities become unavailable.

"Heating valve" shows what the unit asks for. It cannot see a valve that is held open by hand.

## Hardware

- A USB–RS485 adapter. A CH343-based one was used here.
- Three thin wires, for example from a network cable.

| Adapter | Terminal **EXT OP PANELS** on the board |
|---|---|
| A+ | A |
| B− | B |
| GND | GND |
| – | **+24V: leave alone** |

The panel's own wires stay in the terminal. Do not use the small RS-485 connector above it: that gave only garbage here.

## Install the app

You need Home Assistant OS on a 64-bit machine, with the Mosquitto broker and the MQTT integration.

1. Go to **Settings → Apps → Install app**, open the menu at the top right, choose **Repositories** and add the URL of this repository.
2. Find **Pelican AC** in the store and install it. It is built on your machine, which takes a few minutes.
3. Select the serial port on the **Configuration** tab. The path under `/dev/serial/by-id/` is the most stable.
4. Consider setting `read_only: true` the first time. The unit then shows up with sensors only.
5. Start the app. The log should show `Serial open` and `MQTT connected`. The device appears under the MQTT integration.

A ready-made dashboard card is in [docs/dashboard-card.yaml](docs/dashboard-card.yaml).

## Tools

The scripts in `tools/` were used to work out the protocol. They are useful if you have another board version. Run `pip install -r tools/requirements.txt` first.

| Script | Purpose | Writes to the unit? |
|---|---|---|
| `baud_sweep.py` | Tries common speeds and parities | No |
| `decode.py` | Shows all pages, and every byte that changes | No |
| `learn.py` | Guided capture of the commands the panel sends | No |
| `watch.py` | Live temperatures | No |
| `setspeed.py` | Sets the fan speeds | **Yes** |
| `pelican_scan.py` | Modbus scanner. Finds nothing on this bus, kept for reference | Sends read requests |

Only one program can use the serial port at a time, so stop the app before running a script.

## Winter warning

The water coil can freeze. The unit's frost protection depends on warm water flowing through it, so do not build automations that stop that flow in cold weather.

## License

MIT, see [LICENSE](LICENSE).
