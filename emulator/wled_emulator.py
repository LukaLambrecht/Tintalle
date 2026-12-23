#!/usr/bin/env python3

"""
wled_emu.py - a small WLED device emulator,
for testing software without the actual hardware.

It behaves like one or more WLED devices on your network/machine:

  * JSON API over HTTP   GET/POST /json, /json/state, /json/si
                         GET /json/info, /json/eff, /json/pal, /json/live,
                         /presets.json
  * UDP realtime         WARLS (1), DRGB (2), DRGBW (3), DNRGB (4)
  * DDP                  RGB and RGBW pixel data
  * Presets              psave / ps / pdel, kept in memory

and shows the LEDs live in the terminal (true colour) and in a browser
preview at http://<host>:<http-port>/ .

Only the Python standard library is needed (Python 3.8+).

Examples
  python3 wled_emu.py                       # one RGBCCT bulb (like Athom)
  python3 wled_emu.py --bulbs 3             # three bulbs
  python3 wled_emu.py --bulbs 2 --strips 1 --strip-leds 60
  python3 wled_emu.py --host 0.0.0.0        # reachable from other machines
  python3 wled_emu.py --no-tui              # plain log output, no live view

Ports: device k (0, 1, 2, ...) uses HTTP --http-port+k, UDP realtime
--udp-port+k and DDP --ddp-port+k. Real devices use 80 / 21324 / 4048 on
their own IP, so keep host *and* ports configurable in your own code.

Not emulated: WebSocket API, MQTT, the /win HTTP API, mDNS discovery,
E1.31/Art-Net, playlists, and most effects (Solid, Blink, Breathe, Wipe,
Colorloop and Rainbow are drawn; other effect ids are shown as Solid).
Timing, colour mixing and white handling are approximations of the real
firmware, so check the look on real hardware.
"""

import argparse
import colorsys
import copy
import json
import math
import shutil
import socket
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.15.0"
EFFECTS = ["Solid", "Blink", "Breathe", "Wipe", "Wipe Random", "Random Colors",
           "Sweep", "Dynamic", "Colorloop", "Rainbow"]
DRAWN_EFFECTS = {0, 1, 2, 3, 8, 9}
PALETTES = ["Default", "* Random Cycle", "* Color 1", "* Colors 1&2",
            "* Color Gradient", "* Colors Only", "Party", "Cloud", "Lava",
            "Ocean", "Forest", "Rainbow"]
MAX_SEGMENTS = 16
DDP_TIMEOUT_S = 2.5
WARM_WHITE = (255, 169, 87)    # ~2700 K
COLD_WHITE = (255, 249, 253)   # ~6500 K
LOG = deque(maxlen=200)
LOG_LOCK = threading.Lock()
PLAIN_LOG = False


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    with LOG_LOCK:
        LOG.append(line)
    if PLAIN_LOG:
        print(line, flush=True)


# ---------------------------------------------------------------- helpers

def clamp(v, lo=0, hi=255):
    return max(lo, min(hi, int(v)))


def as_bool(v, current):
    if v == "t":
        return not current
    return bool(v)


def as_byte(v, current):
    """Accepts 0-255, or WLED's relative form "~10" / "~-10"."""
    if isinstance(v, str) and v.startswith("~"):
        rest = v[1:]
        delta = int(rest) if rest not in ("", "-") else (1 if rest == "" else -1)
        return clamp(current + delta)
    return clamp(v)


def parse_color(c, channels):
    if isinstance(c, str):
        s = c.lstrip("#")
        if len(s) not in (6, 8):
            raise ValueError("hex colour must be RRGGBB or RRGGBBWW")
        vals = [int(s[i:i + 2], 16) for i in range(0, len(s), 2)]
    elif isinstance(c, (list, tuple)):
        vals = [clamp(v) for v in c]
    else:
        raise ValueError("bad colour")
    vals = (vals + [0, 0, 0, 0])[:channels]
    return vals


def pad4(c):
    return (list(c) + [0, 0, 0, 0])[:4]


def lerp(a, b, p):
    return [a[i] + (b[i] - a[i]) * p for i in range(len(a))]


def hue_rgbw(h):
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, 1.0, 1.0)
    return [r * 255, g * 255, b * 255, 0]


def rgbw_to_rgb(px, cct):
    """Mix the white channel into RGB for display, using the CCT value."""
    r, g, b, w = px
    if w:
        k = cct / 255.0
        white = [WARM_WHITE[j] * (1 - k) + COLD_WHITE[j] * k for j in range(3)]
        r += w * white[0] / 255
        g += w * white[1] / 255
        b += w * white[2] / 255
    return [min(255.0, r), min(255.0, g), min(255.0, b)]


# ---------------------------------------------------------------- device

class Device:
    def __init__(self, name, leds, host, http_port, udp_port, ddp_port,
                 rgbw, cct, index):
        self.name = name
        self.n = leds
        self.host = host
        self.http_port = http_port
        self.udp_port = udp_port
        self.ddp_port = ddp_port
        self.rgbw = rgbw
        self.cct = cct
        self.channels = 4 if rgbw else 3
        self.mac = "02e1ed0000%02x" % index
        self.started = time.time()
        self.lock = threading.RLock()

        self.state = {
            "on": True, "bri": 128, "transition": 7, "ps": -1, "pl": -1,
            "nl": {"on": False, "dur": 60, "mode": 1, "tbri": 0, "rem": -1},
            "udpn": {"send": False, "recv": True, "sgrp": 1, "rgrp": 1},
            "lor": 0, "mainseg": 0,
            "seg": [self._new_segment(0, 0, leds)],
        }
        self.last_bri = 128
        self.overrides = {}          # absolute LED index -> colour, set via "i"
        self.presets = {}            # id -> {"n": name, ...state}
        self.rt_buf = None           # realtime pixels (rgbw) while live
        self.rt_until = 0.0
        self.rt_source = ""
        self.display = [[0.0, 0.0, 0.0] for _ in range(leds)]
        self.fade_from = None
        self.fade_start = 0.0
        self.fade_dur = 0.0

    # -- state ----------------------------------------------------------

    def _new_segment(self, sid, start, stop):
        col = [[255, 160, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]
        if not self.rgbw:
            col = [c[:3] for c in col]
        return {"id": sid, "start": start, "stop": stop, "len": stop - start,
                "grp": 1, "spc": 0, "of": 0, "on": True, "frz": False,
                "bri": 255, "cct": 127, "set": 0, "n": "", "col": col,
                "fx": 0, "sx": 128, "ix": 128, "pal": 0, "c1": 128,
                "c2": 128, "c3": 16, "sel": True, "rev": False, "mi": False,
                "o1": False, "o2": False, "o3": False, "si": 0, "m12": 0}

    def live(self, now=None):
        now = time.time() if now is None else now
        return self.rt_buf is not None and now < self.rt_until

    def get_state(self):
        with self.lock:
            st = copy.deepcopy(self.state)
            st["live"] = self.live()
            return st

    def get_info(self):
        with self.lock:
            lc = 1 | (2 if self.rgbw else 0) | (4 if self.cct else 0)
            # return a dictionary with info.
            # notes:
            # - the "ddpport" is not reported in real devices (it is always 4048),
            #   but it is added here because it might be set to other values;
            #   downstream code can use info.get("ddpport", 4048) to work with both
            #   real devices and the emulator.
            return {
                "ver": VERSION, "vid": 2412100,
                "leds": {"count": self.n, "pwr": 0, "fps": 30, "maxpwr": 0,
                         "maxseg": MAX_SEGMENTS,
                         "seglc": [lc for _ in self.state["seg"]], "lc": lc,
                         "rgbw": self.rgbw, "wv": 2 if self.rgbw else 0,
                         "cct": self.cct},
                "str": False,
                "name": self.name,
                "udpport": self.udp_port,
                "ddpport": self.ddp_port,
                "live": self.live(), "liveseg": -1,
                "lm": self.rt_source if self.live() else "",
                "lip": "", "ws": -1, "fxcount": len(EFFECTS),
                "palcount": len(PALETTES), "cpalcount": 0,
                "maps": [{"id": 0}],
                "wifi": {"bssid": "02:00:00:00:00:00", "rssi": -50,
                         "signal": 100, "channel": 1},
                "fs": {"u": 12, "t": 983, "pmt": 0}, "ndc": 0,
                "arch": "esp32", "core": "v3.3.6", "lwip": 0,
                "freeheap": 200000,
                "uptime": int(time.time() - self.started),
                "time": time.strftime("%Y-%m-%d, %H:%M:%S"),
                "opt": 79, "brand": "WLED", "product": "FOSS",
                "mac": self.mac, "ip": self.host,
            }

    def live_hex(self):
        with self.lock:
            return ["%02X%02X%02X" % tuple(int(v) for v in px)
                    for px in self.display]

    def apply(self, upd):
        """Apply a JSON state update. Returns the JSON response."""
        if not isinstance(upd, dict):
            raise ValueError("state update must be a JSON object")
        with self.lock:
            before = json.dumps(self.state, sort_keys=True), dict(self.overrides)
            st = self.state

            if "psave" in upd:
                self._save_preset(int(upd["psave"]), upd)
            if "pdel" in upd:
                self.presets.pop(int(upd["pdel"]), None)
            if "ps" in upd and int(upd["ps"]) in self.presets:
                pid = int(upd["ps"])
                preset = {k: v for k, v in self.presets[pid].items() if k != "n"}
                self._apply_fields(preset)
                st["ps"] = pid
            self._apply_fields(upd)

            if "live" in upd and not upd["live"]:
                self.rt_buf = None

            changed = (json.dumps(st, sort_keys=True), self.overrides) != before
            if changed:
                if "ps" not in upd:
                    st["ps"] = -1
                tt = upd.get("tt", st["transition"])
                self.fade_from = [list(p) for p in self.display]
                self.fade_start = time.time()
                self.fade_dur = max(0, int(tt)) * 0.1

            if upd.get("v"):
                out = copy.deepcopy(st)
                out["live"] = self.live()
                return out
            return {"success": True}

    def _apply_fields(self, upd):
        st = self.state
        if "on" in upd:
            st["on"] = as_bool(upd["on"], st["on"])
        if "bri" in upd:
            b = as_byte(upd["bri"], st["bri"])
            if b == 0:
                st["on"] = False
            else:
                st["bri"] = b
                self.last_bri = b
        if "transition" in upd:
            st["transition"] = clamp(upd["transition"], 0, 65535)
        if "nl" in upd and isinstance(upd["nl"], dict):
            st["nl"].update(upd["nl"])
        if "lor" in upd:
            st["lor"] = clamp(upd["lor"], 0, 2)
        if "mainseg" in upd:
            st["mainseg"] = int(upd["mainseg"])
        seg = upd.get("seg")
        if isinstance(seg, dict):
            if "id" in seg:
                self._apply_segment(seg, int(seg["id"]))
            else:   # no id: applies to all selected segments
                for s in list(st["seg"]):
                    if s["sel"]:
                        self._apply_segment(seg, s["id"])
        elif isinstance(seg, list):
            for pos, s in enumerate(seg):
                if isinstance(s, dict):
                    self._apply_segment(s, int(s.get("id", pos)))

    def _save_preset(self, pid, upd):
        if not 1 <= pid <= 250:
            raise ValueError("preset id must be 1-250")
        p = {"n": upd.get("n", "Preset %d" % pid), "on": self.state["on"],
             "bri": self.state["bri"], "transition": self.state["transition"],
             "mainseg": self.state["mainseg"],
             "seg": copy.deepcopy(self.state["seg"])}
        self.presets[pid] = p
        log("%s: saved preset %d (%s)" % (self.name, pid, p["n"]))

    def _apply_segment(self, obj, sid):
        segs = self.state["seg"]
        seg = next((s for s in segs if s["id"] == sid), None)
        if seg is None:
            if sid >= MAX_SEGMENTS or ("start" not in obj and "stop" not in obj):
                return
            seg = self._new_segment(sid, 0, self.n)
            segs.append(seg)
            segs.sort(key=lambda s: s["id"])
        if "stop" in obj and int(obj["stop"]) == 0 and len(segs) > 1:
            segs.remove(seg)        # stop=0 deletes a segment
            return
        if "start" in obj:
            seg["start"] = clamp(obj["start"], 0, self.n - 1)
        if "stop" in obj:
            seg["stop"] = clamp(obj["stop"], seg["start"] + 1, self.n)
        seg["len"] = seg["stop"] - seg["start"]

        for key in ("on", "sel", "rev", "mi", "frz"):
            if key in obj:
                seg[key] = as_bool(obj[key], seg[key])
        for key in ("bri", "sx", "ix", "c1", "c2", "c3"):
            if key in obj:
                seg[key] = as_byte(obj[key], seg[key])
        if "cct" in obj:
            v = int(obj["cct"])
            if v > 255:   # Kelvin given (1900-10091)
                v = (v - 1900) * 255 // (10091 - 1900)
            seg["cct"] = clamp(v)
        if "pal" in obj:
            seg["pal"] = clamp(obj["pal"], 0, len(PALETTES) - 1)
        if "n" in obj:
            seg["n"] = str(obj["n"])
        if "fx" in obj:
            seg["fx"] = clamp(obj["fx"], 0, len(EFFECTS) - 1)
            self._clear_overrides(seg)
        if "col" in obj and isinstance(obj["col"], list):
            for slot, c in enumerate(obj["col"][:3]):
                if c in ([], None, ""):
                    continue
                seg["col"][slot] = parse_color(c, self.channels)
            self._clear_overrides(seg)
        if "i" in obj and isinstance(obj["i"], list):
            self._apply_individual(seg, obj["i"])

    def _clear_overrides(self, seg):
        for k in range(seg["start"], seg["stop"]):
            self.overrides.pop(k, None)

    def _apply_individual(self, seg, items):
        """WLED "i": colours in order, [index, colour], or [start, stop, colour]."""
        pending = []
        nxt = 0
        for item in items:
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                pending.append(int(item))
                continue
            colour = parse_color(item, self.channels)
            if len(pending) >= 2:
                idxs = range(pending[-2], pending[-1])
            elif len(pending) == 1:
                idxs = [pending[0]]
            else:
                idxs = [nxt]
            for k in idxs:
                if 0 <= k < seg["len"]:
                    self.overrides[seg["start"] + k] = colour
            nxt = (idxs[-1] + 1) if len(idxs) else nxt
            pending = []

    # -- realtime -------------------------------------------------------

    def _rt_begin(self, source, timeout):
        now = time.time()
        if not self.live(now):
            self.rt_buf = [[0, 0, 0, 0] for _ in range(self.n)]
            log("%s: realtime mode on (%s)" % (self.name, source))
        self.rt_source = source
        self.rt_until = now + timeout
        return self.rt_buf

    def handle_udp(self, data):
        if len(data) < 2:
            return
        proto, t = data[0], data[1]
        if proto == 0:
            return          # WLED sync notifier packet: ignored
        names = {1: "WARLS", 2: "DRGB", 3: "DRGBW", 4: "DNRGB"}
        if proto not in names:
            log("%s: unknown UDP protocol %d" % (self.name, proto))
            return
        timeout = float("inf") if t == 255 else max(1, t)
        with self.lock:
            buf = self._rt_begin("UDP " + names[proto], timeout)
            if proto == 1:
                for k in range(2, len(data) - 3, 4):
                    i = data[k]
                    if i < self.n:
                        buf[i] = [data[k + 1], data[k + 2], data[k + 3], 0]
            elif proto == 2:
                for i, k in enumerate(range(2, len(data) - 2, 3)):
                    if i < self.n:
                        buf[i] = [data[k], data[k + 1], data[k + 2], 0]
            elif proto == 3:
                for i, k in enumerate(range(2, len(data) - 3, 4)):
                    if i < self.n:
                        buf[i] = list(data[k:k + 4])
            elif proto == 4 and len(data) >= 4:
                start = (data[2] << 8) | data[3]
                for j, k in enumerate(range(4, len(data) - 2, 3)):
                    i = start + j
                    if i < self.n:
                        buf[i] = [data[k], data[k + 1], data[k + 2], 0]

    def handle_ddp(self, data):
        if len(data) < 10:
            return
        flags, dtype = data[0], data[2]
        header = 14 if flags & 0x10 else 10
        bpp = 4 if ((dtype >> 3) & 0x07) == 3 else 3
        offset = int.from_bytes(data[4:8], "big")
        length = int.from_bytes(data[8:10], "big")
        payload = data[header:header + length]
        with self.lock:
            buf = self._rt_begin("DDP", DDP_TIMEOUT_S)
            first = offset // bpp
            for j in range(len(payload) // bpp):
                i = first + j
                if i < self.n:
                    px = list(payload[j * bpp:(j + 1) * bpp])
                    buf[i] = pad4(px)

    # -- rendering ------------------------------------------------------

    def _effect(self, seg, i, t):
        c0, c1 = pad4(seg["col"][0]), pad4(seg["col"][1])
        fx, sx, n = seg["fx"], seg["sx"], max(1, seg["len"])
        if fx == 1:                                     # Blink
            period = 2.0 - sx / 255 * 1.8
            return c0 if (t % period) < period / 2 else c1
        if fx == 2:                                     # Breathe
            p = (math.sin(t * (0.5 + sx / 255 * 3)) + 1) / 2
            return lerp(c1, c0, 0.15 + 0.85 * p)
        if fx == 3:                                     # Wipe
            period = 3.5 - sx / 255 * 3
            prog = (t % (2 * period)) / period
            if prog < 1:
                return c0 if i < prog * n else c1
            return c1 if i < (prog - 1) * n else c0
        if fx == 8:                                     # Colorloop
            return hue_rgbw(t * (0.02 + sx / 255 * 0.3))
        if fx == 9:                                     # Rainbow
            return hue_rgbw(t * (0.02 + sx / 255 * 0.3) + i / n)
        return c0                                       # Solid (and others)

    def tick(self, now):
        with self.lock:
            st = self.state
            if self.live(now):
                bri = (st["bri"] if st["on"] else self.last_bri) / 255
                cct = st["seg"][0]["cct"] if st["seg"] else 127
                target = [[v * bri for v in rgbw_to_rgb(px, cct)]
                          for px in self.rt_buf]
            else:
                if self.rt_buf is not None:
                    self.rt_buf = None
                    log("%s: realtime mode off (timeout)" % self.name)
                target = [[0.0, 0.0, 0.0] for _ in range(self.n)]
                master = st["bri"] / 255 if st["on"] else 0.0
                t = now - self.started
                for seg in st["seg"]:
                    if not seg["on"]:
                        continue
                    sbri = seg["bri"] / 255 * master
                    for local in range(seg["len"]):
                        absolute = seg["start"] + local
                        eff_i = seg["len"] - 1 - local if seg["rev"] else local
                        px = self.overrides.get(absolute)
                        px = pad4(px) if px is not None else self._effect(seg, eff_i, t)
                        rgb = rgbw_to_rgb(px, seg["cct"])
                        target[absolute] = [v * sbri for v in rgb]
                if self.fade_from is not None and self.fade_dur > 0:
                    p = (now - self.fade_start) / self.fade_dur
                    if p < 1:
                        target = [lerp(a, b, p)
                                  for a, b in zip(self.fade_from, target)]
                    else:
                        self.fade_from = None
            self.display = target

    def status_line(self):
        with self.lock:
            st = self.state
            seg0 = st["seg"][0] if st["seg"] else None
            fx = seg0["fx"] if seg0 else 0
            fxname = EFFECTS[fx] + ("" if fx in DRAWN_EFFECTS else " (shown as Solid)")
            parts = ["%-8s" % self.name,
                     "http:%d udp:%d ddp:%d" % (self.http_port, self.udp_port,
                                                self.ddp_port),
                     "ON " if st["on"] else "OFF",
                     "bri %3d" % st["bri"], "fx %s" % fxname]
            if len(st["seg"]) > 1:
                parts.append("%d segs" % len(st["seg"]))
            if st["ps"] > 0:
                parts.append("preset %d" % st["ps"])
            if self.live():
                parts.append("\x1b[1;35m[LIVE %s]\x1b[0m" % self.rt_source)
            return "  ".join(parts)

    def led_line(self, width):
        with self.lock:
            pixels = [tuple(int(v) for v in px) for px in self.display]
        cell = "████████" if self.n == 1 else ("██" if self.n * 3 <= width else "█")
        gap = " " if len(cell) > 1 else ""
        per_row = max(1, width // (len(cell) + len(gap)))
        rows = []
        for r0 in range(0, len(pixels), per_row):
            row = "".join("\x1b[38;2;%d;%d;%dm%s%s" % (r, g, b, cell, gap)
                          for r, g, b in pixels[r0:r0 + per_row])
            rows.append("  " + row + "\x1b[0m")
        return rows


# ---------------------------------------------------------------- servers

PREVIEW_HTML = """<!doctype html>

<html>
<head>
<meta charset="utf-8">
<title>%(name)s - WLED emulator</title>
<style>body{background:#111;color:#ccc;font:14px system-ui;margin:24px}
#leds{display:flex;flex-wrap:wrap;gap:4px;margin:16px 0}
.led{width:%(size)dpx;height:%(size)dpx;border-radius:50%%;background:#000}
pre{background:#1b1b1b;padding:12px;border-radius:6px;overflow:auto}</style>
</head>

<body>
<h2>%(name)s <small>(WLED emulator)</small></h2>
<div id="leds"></div>

<pre id="state"></pre>
<script>
const box=document.getElementById('leds');let els=[];
async function poll(){try{
 const l=await (await fetch('/json/live')).json();
 if(els.length!==l.leds.length){box.innerHTML='';els=l.leds.map(()=>{
   const d=document.createElement('div');d.className='led';box.appendChild(d);return d;});}
 l.leds.forEach((h,i)=>{els[i].style.background='#'+h;
   els[i].style.boxShadow='0 0 18px #'+h;});
 const s=await (await fetch('/json/state')).json();
 document.getElementById('state').textContent=JSON.stringify(s,null,1);
}catch(e){} setTimeout(poll,100);}
poll();
</script>

</body>
</html>"""


def make_handler(dev):
    class Handler(BaseHTTPRequestHandler):
        server_version = "WLED-emulator"

        def log_message(self, *args):
            pass

        def _send(self, code, obj=None, body=None, ctype="application/json"):
            if body is None:
                body = json.dumps(obj, separators=(",", ":")).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?")[0].rstrip("/") or "/"
            if path not in ("/json/live", "/json/state", "/"):
                log("%s: GET %s" % (dev.name, path))
            if path == "/":
                size = 120 if dev.n == 1 else (28 if dev.n <= 60 else 14)
                html = PREVIEW_HTML % {"name": dev.name, "size": size}
                return self._send(200, body=html.encode(), ctype="text/html")
            routes = {
                "/json": lambda: {"state": dev.get_state(), "info": dev.get_info(),
                                  "effects": EFFECTS, "palettes": PALETTES},
                "/json/state": dev.get_state,
                "/json/info": dev.get_info,
                "/json/si": lambda: {"state": dev.get_state(),
                                     "info": dev.get_info()},
                "/json/eff": lambda: EFFECTS,
                "/json/pal": lambda: PALETTES,
                "/json/fxdata": lambda: ["" for _ in EFFECTS],
                "/json/nodes": lambda: {"nodes": []},
                "/json/live": lambda: {"leds": dev.live_hex(), "n": 1},
                "/presets.json": lambda: {"0": {}, **{str(k): v for k, v in
                                                      dev.presets.items()}},
            }
            if path in routes:
                return self._send(200, routes[path]())
            self._send(404, {"error": "not found (not emulated)"})

        def do_POST(self):
            path = self.path.split("?")[0].rstrip("/")
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            short = raw.decode(errors="replace").replace("\n", "")
            log("%s: POST %s %s" % (dev.name, path,
                                    short[:70] + ("…" if len(short) > 70 else "")))
            if path not in ("/json", "/json/state", "/json/si"):
                return self._send(404, {"error": "not found (not emulated)"})
            try:
                upd = json.loads(raw or b"{}")
                resp = dev.apply(upd)
            except (ValueError, TypeError, KeyError) as e:
                log("%s: rejected update: %s" % (dev.name, e))
                return self._send(400, {"error": 9})
            self._send(200, resp)

    return Handler


def start_device(dev):
    httpd = ThreadingHTTPServer((dev.host, dev.http_port), make_handler(dev))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def udp_loop(port, handler):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((dev.host, port))
        while True:
            data, _ = sock.recvfrom(65535)
            try:
                handler(data)
            except Exception as e:      # keep the emulator alive
                log("%s: bad packet on %d: %s" % (dev.name, port, e))

    threading.Thread(target=udp_loop, args=(dev.udp_port, dev.handle_udp),
                     daemon=True).start()
    threading.Thread(target=udp_loop, args=(dev.ddp_port, dev.handle_ddp),
                     daemon=True).start()


# ---------------------------------------------------------------- main

def main():
    global PLAIN_LOG
    ap = argparse.ArgumentParser(description="Emulate WLED devices locally.")
    ap.add_argument("--bulbs", type=int, default=None,
                    help="number of RGBCCT bulbs (1 LED each, like Athom bulbs)")
    ap.add_argument("--strips", type=int, default=0, help="number of RGB strips")
    ap.add_argument("--strip-leds", type=int, default=60, help="LEDs per strip")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on (0.0.0.0 for the whole network)")
    ap.add_argument("--http-port", type=int, default=8080)
    ap.add_argument("--udp-port", type=int, default=21324)
    ap.add_argument("--ddp-port", type=int, default=4048)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--no-tui", action="store_true",
                    help="print a plain log instead of the live terminal view")
    args = ap.parse_args()

    bulbs = args.bulbs if args.bulbs is not None else (0 if args.strips else 1)
    specs = [("bulb%d" % (i + 1), 1, True, True) for i in range(bulbs)]
    specs += [("strip%d" % (i + 1), args.strip_leds, False, False)
              for i in range(args.strips)]
    if not specs:
        ap.error("nothing to emulate")

    devices = []
    for k, (name, leds, rgbw, cct) in enumerate(specs):
        dev = Device(name, leds, args.host, args.http_port + k,
                     args.udp_port + k, args.ddp_port + k, rgbw, cct, k)
        try:
            start_device(dev)
        except OSError as e:
            sys.exit("Could not open ports for %s: %s" % (name, e))
        devices.append(dev)

    PLAIN_LOG = args.no_tui or not sys.stdout.isatty()
    for d in devices:
        log("%s: http://%s:%d  udp %d  ddp %d  (%d LED%s)" % (
            d.name, d.host, d.http_port, d.udp_port, d.ddp_port, d.n,
            "" if d.n == 1 else "s"))

    period = 1.0 / max(1, args.fps)
    if not PLAIN_LOG:
        sys.stdout.write("\x1b[?25l\x1b[2J")
    try:
        while True:
            now = time.time()
            for d in devices:
                d.tick(now)
            if not PLAIN_LOG:
                width = shutil.get_terminal_size((100, 30)).columns - 4
                lines = ["\x1b[1mWLED emulator\x1b[0m  (Ctrl+C to quit)", ""]
                for d in devices:
                    lines.append(d.status_line())
                    lines.extend(d.led_line(width))
                    lines.append("")
                lines.append("\x1b[2mRecent activity:\x1b[0m")
                with LOG_LOCK:
                    lines.extend(list(LOG)[-10:])
                sys.stdout.write("\x1b[H" + "\n".join(l + "\x1b[K" for l in lines)
                                 + "\x1b[J")
                sys.stdout.flush()
            time.sleep(period)
    except KeyboardInterrupt:
        pass
    finally:
        if not PLAIN_LOG:
            sys.stdout.write("\x1b[0m\x1b[?25h\n")


if __name__ == "__main__":
    main()
