# Pelican AC panel bus protocol

Worked out in December 2026 by listening on the EXT OP PANELS terminal of one PC115 V1.52 board.

## Physical layer

RS-485, 19200 baud, 8N1. Terminal: `+24V, A, B, GND` (EXT OP PANELS). Do not use +24V.

## Frame format

`80 | 01 01 | LEN | CMD | data… | CS | 81`

- `80` starts and `81` ends a frame. The two `01` bytes are probably addresses.
- `LEN` is the whole frame in bytes: number of data bytes + 7.
- `CS` is the low 8 bits of the sum of all bytes from the first `01` up to the byte before `CS`.
- Data bytes are signed where temperatures can be negative.

The board sends its pages in a cycle, about two frames per second. The panel sends a command once per action, and the board confirms by updating the matching page.

## Pages (unit to bus)

| Page | Contents |
|---|---|
| `e6` | Whole °C: [0] supply TE10, [1] extract TE30, [2] exhaust TE31, [3] outdoor TE01, [4] return water TE45, [5] unknown. [5] looked like air after the heat recovery wheel, but does not match measurements |
| `e7` | [0] supply setpoint, [1–4] unknown (25, −79, 17, −12 here) |
| `e8` | [0] supply fan speed, [1] extract fan speed |
| `ea` | [3] humidity %, [4] humidity limit %, [2] and [5] unknown (75) |
| `ed` | Service block: [0] defrost setpoint (−10 = off), [1] defrost hysteresis, [2] hot supply alarm, [3] cold supply alarm, [4] cold extract alarm, [5] HRW summer limit |
| `ee` | [2] filter alarm, Pa |
| `f0` | [0] status bits: `08` heat regulation, `04` rotor, `02` humidity control. [1] actual supply speed, [2] actual extract speed |
| `f2` | [3] and [4] change with heat regulation |
| `f3` | [0] possibly heating valve state (0, 1, 2) |
| `47` | Sent by the panel about every 30 s: [0] panel value, [1] counter. Not a command |
| `ec`, `f1` | Counters or clock |
| `e9`, `eb`, `ef` | Not identified |

## Commands (to unit)

| Command | Data | Function |
|---|---|---|
| `3c` | supply, extract (1–8) | Fan speeds |
| `46` | the whole `e7` block | Supply setpoint |
| `33` | 0 / 1 | Heat recovery rotor off / on |
| `32` | 0 / 1 | Heat regulation off / on |
| `3e` | 4, 2, 10, flag | Boost: flag 6 = on, 2 = off. The first three are probably boost settings |
| `50` | limit, 75, 0 / 1 | Humidity control off / on |
| `64` | the whole `ed` block | Service settings. The panel sends this when you leave the service menu |

Commands `46` and `64` write a whole block. Read the page first, change one value, and send the rest back unchanged. The panel's language is stored in the panel and is not sent.

## Captured frames

```
80 01 01 09 3c 03 03 4d 81                fans 3/3
80 01 01 0c 46 14 19 b1 11 f4 37 81       setpoint 20 °C
80 01 01 08 33 01 3e 81                   rotor on
80 01 01 08 32 01 3d 81                   heat regulation on
80 01 01 0b 3e 04 02 0a 06 61 81          boost on
80 01 01 0b 3e 04 02 0a 02 5d 81          boost off
80 01 01 0a 50 2d 4b 01 d5 81             humidity control on
80 01 01 0d 64 01 07 23 05 0f 0e c0 81    defrost 1 °C, summer limit 14 °C
```

Do not replay the `46`, `50` and `64` frames as they are. They contain this unit's settings.

## Sending

Wait until a frame has just ended and nothing else is on the line, send the command, then check the matching page. `tools/setspeed.py` shows how.
