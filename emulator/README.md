# WLED device emulator

Use case: testing software without the actual hardware.

It behaves like one or more WLED devices on your network/machine,
including the JSON API over HTTP (GET/POST), UDP and DDP.

The emulated LEDs live in the terminal (true colour) and in a browser
preview at `http://<host>:<http-port>/`.

Only the Python standard library is needed (Python 3.8+).

### Examples:
```
  python3 wled_emu.py                       # one RGBCCT bulb (like Athom)
  python3 wled_emu.py --bulbs 3             # three bulbs
  python3 wled_emu.py --bulbs 2 --strips 1 --strip-leds 60
  python3 wled_emu.py --host 0.0.0.0        # reachable from other machines
```

Note: this keeps the terminal busy, so run it in a separate terminal
from the controller.

### Ports
Eevery device uses three ports: the plain HTTP port, a port for UDP,
and a port for DDP.
Device k (with k = 0, 1, 2, ...) uses the following:
- HTTP port: `--http-port + k` (default `--http-port` is 80 on real devices).
- UDP port: `--udp-port + k` (default `--udp-port` is 21324 on real devices).
- DDP port: `--ddp-port + k` (default `--ddp-port` is 4048 on real devices).

### Not included in the emulation:
WebSocket API, MQTT, the /win HTTP API, mDNS discovery,
E1.31/Art-Net, playlists, and most effects (Solid, Blink, Breathe, Wipe,
Colorloop and Rainbow are drawn; other effect ids are shown as Solid).
Timing, colour mixing and white handling are approximations of the real
firmware, so check the look on real hardware.
