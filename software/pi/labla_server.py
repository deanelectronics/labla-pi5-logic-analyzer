#!/usr/bin/env python3
"""labla — network logic analyser service for Raspberry Pi 5 / 500 (RP1 PIO).

Stdlib only. REST API + web UI. Capture is done by `labla_engine` (C, piolib),
protocol decoding by sigrok-cli (113 decoders).

    python3 labla_server.py [--config ~/labla/config.json]
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
VERSION = "0.1.0"

DEFAULT_CONFIG = {
    "host": "0.0.0.0",          # bind address; set your Pi's LAN address in config.json to limit exposure
    "port": 8080,
    "data_dir": str(Path.home() / "labla" / "captures"),
    "engine": str(HERE / "labla_engine"),
    "sigrok_cli": "sigrok-cli",
    "max_capture_bytes": 4 * 1024**3,
    "keep_captures": 50,
    # Pins that must never be driven as outputs. 0/1 = HAT ID EEPROM bus (labla-front uses it as its control I2C bus).
    # Add pins that are hard-wired to something in your setup in config.json.
    "no_output": [0, 1],
    "notes": {
        "0": "HAT ID EEPROM (ID_SD)", "1": "HAT ID EEPROM (ID_SC)",
        "2": "1.8k pull-up on board (I2C SDA)", "3": "1.8k pull-up on board (I2C SCL)",
    },
}

# 40-pin header: GPIO -> physical pin
PHYS = {2: 3, 3: 5, 4: 7, 17: 11, 27: 13, 22: 15, 10: 19, 9: 21, 11: 23, 0: 27, 5: 29, 6: 31,
        13: 33, 19: 35, 26: 37, 14: 8, 15: 10, 18: 12, 23: 16, 24: 18, 25: 22, 8: 24, 7: 26,
        1: 28, 12: 32, 16: 36, 20: 38, 21: 40}
ALT = {2: "SDA1", 3: "SCL1", 4: "GPCLK0", 7: "SPI0_CE1", 8: "SPI0_CE0", 9: "SPI0_MISO",
       10: "SPI0_MOSI", 11: "SPI0_SCLK", 12: "PWM0", 13: "PWM1", 14: "TXD0", 15: "RXD0",
       18: "PCM_CLK", 19: "PCM_FS", 20: "PCM_DIN", 21: "PCM_DOUT", 0: "ID_SD", 1: "ID_SC"}
WIDTHS = (1, 2, 4, 8, 16, 32)
SYS_CLK = 200e6
MAX_WORDRATE = 15e6


def max_rate(width):
    return min(SYS_CLK, MAX_WORDRATE * 32 / width)


def suggested_rates(width):
    """Exact integer dividers of 200 MHz plus slow 1-2-5 rates."""
    out = []
    for d in (1, 2, 4, 5, 8, 10, 16, 20, 25, 40, 50, 100, 200, 400, 500, 1000, 2000, 4000,
              5000, 10000, 20000, 40000, 50000):
        r = SYS_CLK / d
        if r <= max_rate(width) * 1.0001:
            out.append(r)
    out += [2000, 1000, 500, 200, 100]
    return out


# ----------------------------------------------------------------- GPIO
PINCTRL_RE = re.compile(r"^\s*(\d+):\s+(\w+)\s+(\w+)\s*\|\s*(\S+)\s*//\s*(\S+)\s*=\s*(.*)$")


def pinctrl_get(rng="0-27"):
    out = subprocess.run(["pinctrl", "get", rng], capture_output=True, text=True, timeout=5).stdout
    pins = {}
    for line in out.splitlines():
        m = PINCTRL_RE.match(line)
        if not m:
            continue
        n, func, pull, lev, name, desc = m.groups()
        n = int(n)
        pins[n] = {"gpio": n, "func": func, "pull": pull,
                   "level": None if lev == "--" else (1 if lev == "hi" else 0),
                   "desc": desc.strip()}
    return pins


def pinctrl_set(n, *args):
    r = subprocess.run(["pinctrl", "set", str(n), *args], capture_output=True, text=True, timeout=5)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or "pinctrl failed")


PULL_ARG = {"up": "pu", "down": "pd", "none": "pn", "pu": "pu", "pd": "pd", "pn": "pn"}


class Lab:
    def __init__(self, cfg):
        self.cfg = cfg
        self.data = Path(cfg["data_dir"])
        self.data.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.active = None          # capture id while running
        self.procs = {}             # capture id -> Popen
        self.gens = {}              # gpio -> {"proc":..., "freq":..., "duty":...}
        self.decoders_cache = None

    # ------------------------------------------------------------ info
    def info(self):
        return {
            "name": "labla", "version": VERSION, "host": os.uname().nodename,
            "model": Path("/proc/device-tree/model").read_text().strip("\0\n") if Path("/proc/device-tree/model").exists() else "?",
            "sys_clk": SYS_CLK,
            "widths": {w: {"max_rate": max_rate(w), "rates": suggested_rates(w)} for w in WIDTHS},
            "no_output": self.cfg["no_output"],
            "header": [{"gpio": g, "phys": PHYS.get(g), "alt": ALT.get(g),
                        "note": self.cfg["notes"].get(str(g)), "no_output": g in self.cfg["no_output"]}
                       for g in range(28)],
            "max_capture_bytes": self.cfg["max_capture_bytes"],
            "busy": self.active,
            "generators": {g: {"freq": v["freq"], "duty": v["duty"]} for g, v in self.gens.items()},
        }

    # ------------------------------------------------------------ gpio
    def gpio_state(self):
        pins = pinctrl_get()
        for g, v in self.gens.items():
            if g in pins:
                pins[g]["generator"] = {"freq": v["freq"], "duty": v["duty"]}
        return [pins[k] for k in sorted(pins)]

    def gpio_set(self, n, body):
        if not 0 <= n <= 27:
            raise ValueError("gpio must be 0..27")
        if n in self.gens:
            raise ValueError(f"GPIO{n} is running a generator; stop it first")
        func = body.get("func", "in")
        pull = PULL_ARG.get(body.get("pull", "none"))
        if pull is None:
            raise ValueError("pull must be up/down/none")
        if func == "out":
            if n in self.cfg["no_output"]:
                raise PermissionError(f"GPIO{n} is in the no_output list ({self.cfg['notes'].get(str(n), 'protected')})")
            pinctrl_set(n, "op", "dh" if int(body.get("value", 0)) else "dl")
        elif func == "in":
            pinctrl_set(n, "ip", pull)
        elif func == "none":
            pinctrl_set(n, "no", pull)
        else:
            raise ValueError("func must be in/out/none")
        return pinctrl_get(str(n))[n]

    # ------------------------------------------------------- generator
    def gen_start(self, body):
        g = int(body["gpio"])
        if g in self.cfg["no_output"] or not 0 <= g <= 27:
            raise PermissionError(f"GPIO{g} may not be driven")
        if g in self.gens:
            self.gen_stop(g)
        freq = float(body.get("freq", 1000))
        duty = float(body.get("duty", 0.5))
        p = subprocess.Popen([self.cfg["engine"], "gen", "--pin", str(g), "--freq", str(freq), "--duty", str(duty)],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        line = p.stdout.readline()
        st = json.loads(line) if line.startswith("{") else {"state": "error", "msg": line}
        if st.get("state") != "running":
            p.kill()
            raise RuntimeError(st.get("msg", "generator failed"))
        self.gens[g] = {"proc": p, "freq": st["freq"], "duty": st["duty"]}
        return {"gpio": g, "freq": st["freq"], "duty": st["duty"]}

    def gen_stop(self, g):
        v = self.gens.pop(g, None)
        if not v:
            raise KeyError(f"no generator on GPIO{g}")
        v["proc"].send_signal(signal.SIGTERM)
        try:
            v["proc"].wait(3)
        except subprocess.TimeoutExpired:
            v["proc"].kill()
        # Belt and braces: the rp1_pio driver can leave a state machine running after
        # the process exits, so always detach the pin from PIO ourselves.
        pinctrl_set(g, "no", "pd")
        return {"gpio": g, "stopped": True}

    def release_orphan_pio_pins(self):
        """Detach any pin still muxed to PIO (left over from a crashed/leaked generator)."""
        freed = []
        for g, p in pinctrl_get().items():
            if p["desc"].startswith("PIO") and g not in self.gens:
                pinctrl_set(g, "no", "pd")
                freed.append(g)
        return freed

    # --------------------------------------------------------- capture
    def _cap_dir(self, cid):
        if not re.fullmatch(r"[0-9a-z-]+", cid):
            raise KeyError(cid)
        d = self.data / cid
        if not d.is_dir():
            raise KeyError(cid)
        return d

    def _meta(self, cid):
        return json.loads((self._cap_dir(cid) / "meta.json").read_text())

    def _save_meta(self, cid, meta):
        p = self._cap_dir(cid) / "meta.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta, indent=1))
        tmp.replace(p)

    def plan(self, body):
        chans = sorted({int(c) for c in body.get("channels", [])})
        if not chans:
            raise ValueError("no channels selected")
        if chans[0] < 0 or chans[-1] > 27:
            raise ValueError("channels must be GPIO 0..27")
        trig = body.get("trigger") or []
        tg = sorted({int(t["gpio"]) for t in trig} | set(chans))
        lo, hi = tg[0], tg[-1]
        width = next(w for w in WIDTHS if w >= hi - lo + 1)
        base = 0 if width == 32 else lo
        if base + width > 32:
            base = 32 - width
        rate = float(body.get("rate", 1e6))
        mr = max_rate(width)
        if rate > mr * 1.0001:
            raise ValueError(f"{rate:g} S/s too fast for a {width}-channel window "
                             f"(GPIO{lo}..{hi}); max {mr:g} S/s. Use channels closer together.")
        if "samples" in body:
            samples = int(float(body["samples"]))
        else:
            samples = int(float(body.get("duration", 0.01)) * rate)
        samples = max(samples, 16)
        unit = max(1, width // 8)
        if samples * unit > self.cfg["max_capture_bytes"]:
            raise ValueError(f"capture too large ({samples * unit / 1e9:.2f} GB > "
                             f"{self.cfg['max_capture_bytes'] / 1e9:.2f} GB)")
        pre = body.get("pre", 0)
        pre = int(pre * samples) if isinstance(pre, float) and pre < 1 else int(pre)
        spec = []
        for t in trig:
            c = {"rise": "r", "fall": "f", "edge": "e", "high": "h", "low": "l"}.get(t["cond"], t["cond"])
            if c not in "rfehl" or len(c) != 1:
                raise ValueError(f"bad trigger condition {t['cond']}")
            spec.append(f"{int(t['gpio'])}:{c}")
        return {"channels": chans, "base": base, "width": width, "unit": unit, "rate": rate,
                "samples": samples, "pre": pre if spec else 0, "trig": ",".join(spec), "trigger": trig,
                "timeout": float(body.get("timeout", 10)), "pull": body.get("pull", "down"),
                "name": str(body.get("name", ""))[:80],
                "aliases": {str(int(k)): str(v)[:24] for k, v in (body.get("aliases") or {}).items()}}

    def start_capture(self, body):
        plan = self.plan(body)
        with self.lock:
            if self.active:
                raise RuntimeError(f"capture {self.active} already running")
            cid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
            d = self.data / cid
            d.mkdir()
            meta = {"id": cid, "created": time.time(), "state": "starting", **plan}
            (d / "meta.json").write_text(json.dumps(meta, indent=1))
            self.active = cid
        threading.Thread(target=self._run_capture, args=(cid, plan), daemon=True).start()
        return meta

    def _run_capture(self, cid, plan):
        d = self.data / cid
        restore = []
        meta = self._meta(cid)
        try:
            # prepare pins: inputs with chosen pull; leave outputs/alt functions alone
            pull = PULL_ARG.get(plan["pull"], "pd")
            pins = pinctrl_get()
            gpios = set(plan["channels"]) | {int(t["gpio"]) for t in plan["trigger"]}
            for g in sorted(gpios):
                p = pins.get(g)
                if p and p["func"] in ("no", "ip") and g not in self.gens:
                    restore.append((g, p["func"], p["pull"]))
                    pinctrl_set(g, "ip", pull)
            meta["pin_state"] = {g: pins[g]["func"] for g in gpios if g in pins}
            cmd = [self.cfg["engine"], "capture", "--base", str(plan["base"]), "--width", str(plan["width"]),
                   "--rate", repr(plan["rate"]), "--samples", str(plan["samples"]), "--pre", str(plan["pre"]),
                   "--timeout", str(plan["timeout"]), "--out", str(d / "data.bin")]
            if plan["trig"]:
                cmd += ["--trig", plan["trig"]]
            meta["cmd"] = cmd
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.procs[cid] = p
            for line in p.stdout:
                line = line.strip()
                try:
                    st = json.loads(line)
                except ValueError:
                    meta.setdefault("log", []).append(line)
                    continue
                meta["state"] = st.get("state", meta["state"])
                meta.setdefault("events", []).append({"t": time.time(), **st})
                if st["state"] in ("done", "stopped", "timeout", "aborted"):
                    meta["result"] = st
                    meta["rate"] = st.get("rate", meta["rate"])
                elif st["state"] == "error":
                    meta["error"] = st.get("msg")
                elif st["state"] == "armed":
                    meta["rate"] = st["rate"]
                self._save_meta(cid, meta)
            p.wait()
            if p.returncode and meta["state"] not in ("error",):
                meta["state"] = "error"
                meta.setdefault("error", f"engine exited with {p.returncode}")
        except Exception as e:  # noqa: BLE001
            meta["state"] = "error"
            meta["error"] = str(e)
        finally:
            for g, func, pl in restore:
                try:
                    pinctrl_set(g, func, pl)
                except Exception:  # noqa: BLE001
                    pass
            self.procs.pop(cid, None)
            meta["finished"] = time.time()
            self._save_meta(cid, meta)
            with self.lock:
                self.active = None
            self._prune()

    def stop_capture(self, cid):
        p = self.procs.get(cid)
        if not p:
            raise KeyError(f"capture {cid} not running")
        p.send_signal(signal.SIGTERM)
        return {"id": cid, "stopping": True}

    def _prune(self):
        caps = sorted(p for p in self.data.iterdir() if p.is_dir())
        for p in caps[:-self.cfg["keep_captures"]]:
            if not (p / "keep").exists():
                shutil.rmtree(p, ignore_errors=True)

    def list_captures(self):
        out = []
        for p in sorted(self.data.iterdir(), reverse=True):
            try:
                m = json.loads((p / "meta.json").read_text())
            except (OSError, ValueError):
                continue
            out.append({k: m.get(k) for k in ("id", "name", "created", "state", "channels", "rate", "samples", "trig", "error")}
                       | {"result": m.get("result")})
        return out

    def delete_capture(self, cid):
        d = self._cap_dir(cid)
        if cid == self.active:
            raise RuntimeError("capture is running")
        shutil.rmtree(d)
        return {"deleted": cid}

    # ------------------------------------------------------ data export
    def names(self, meta):
        return [f"GPIO{meta['base'] + i}" for i in range(meta["width"])]

    def sr_path(self, cid):
        """sigrok session file (zip) — opens in PulseView, used for decoding."""
        d = self._cap_dir(cid)
        meta = self._meta(cid)
        out = d / "capture.sr"
        raw = d / "data.bin"
        if not raw.exists():
            raise KeyError("capture has no data")
        if out.exists() and out.stat().st_mtime >= raw.stat().st_mtime:
            return out
        names = self.names(meta)
        md = ["[global]", "sigrok version=0.5.2", "", "[device 1]", "capturefile=logic-1",
              f"total probes={len(names)}", f"samplerate={int(round(meta['rate']))} Hz", "total analog=0"]
        md += [f"probe{i + 1}={n}" for i, n in enumerate(names)]
        md += [f"unitsize={meta['unit']}", ""]
        tmp = out.with_suffix(".tmp")
        chunk = 4 * 1024 * 1024 // meta["unit"] * meta["unit"]
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as z:
            z.writestr("version", "2")
            z.writestr("metadata", "\n".join(md))
            with open(raw, "rb") as f:
                i = 1
                while True:
                    b = f.read(chunk)
                    if not b:
                        break
                    z.writestr(f"logic-1-{i}", b)
                    i += 1
        tmp.replace(out)
        return out

    def view(self, cid, q):
        d = self._cap_dir(cid)
        meta = self._meta(cid)
        cmd = [self.cfg["engine"], "view", str(d / "data.bin"), "--unit", str(meta["unit"]),
               "--width", str(meta["width"]), "--start", q.get("start", "0"), "--end", q.get("end", "-1"),
               "--buckets", q.get("buckets", "1000")]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        v = json.loads(r.stdout)
        if "channels" in v:
            for i, c in enumerate(v["channels"]):
                c["gpio"] = meta["base"] + i
        v["rate"] = meta["rate"]
        return v

    # ------------------------------------------------------- decoding
    def decoders(self):
        if self.decoders_cache is None:
            out = subprocess.run([self.cfg["sigrok_cli"], "-L"], capture_output=True, text=True, timeout=30).stdout
            sec, res = None, []
            for line in out.splitlines():
                if line.startswith("Supported protocol decoders"):
                    sec = "pd"
                    continue
                if sec == "pd":
                    if not line.startswith("  "):
                        if line.strip():
                            break
                        continue
                    m = re.match(r"\s+(\S+)\s+(.*)", line)
                    if m:
                        res.append({"id": m[1], "name": m[2].strip()})
            self.decoders_cache = res
        return self.decoders_cache

    def decoder_detail(self, pd):
        if not re.fullmatch(r"[\w-]+", pd):
            raise KeyError(pd)
        out = subprocess.run([self.cfg["sigrok_cli"], "-P", pd, "--show"], capture_output=True, text=True, timeout=30).stdout
        det = {"id": pd, "channels": [], "optional_channels": [], "options": [], "annotations": [], "annotation_rows": [],
               "stack_below": []}
        sec = None
        for line in out.splitlines():
            if line.startswith("Required channels:"):
                sec = "channels"; continue
            if line.startswith("Optional channels:"):
                sec = "optional_channels"; continue
            if line.startswith("Options:"):
                sec = "options"; continue
            if line.startswith("Annotation classes:"):
                sec = "annotations"; continue
            if line.startswith("Annotation rows:"):
                sec = "annotation_rows"; continue
            if line.startswith("Possible decoders stacked on top"):
                sec = "stack_above"; det["stack_above"] = []; continue
            m = re.match(r"^(ID|Name|Long name|Description|License):\s*(.*)", line)
            if m:
                det[m[1].lower().replace(" ", "_")] = m[2]
                sec = None
                continue
            if not line.startswith("- ") or not sec:
                continue
            item = line[2:]
            if sec in ("channels", "optional_channels"):
                m = re.match(r"(\S+) \((.*?)\):\s*(.*)", item)
                if m:
                    det[sec].append({"id": m[1], "name": m[2], "desc": m[3]})
            elif sec == "options":
                m = re.match(r"(\S+):\s*(.*)$", item)
                if m:
                    opt = {"id": m[1], "desc": m[2]}
                    mm = re.search(r"\(([^()]*)\)\s*$", m[2])
                    if mm:
                        opt["desc"] = m[2][:mm.start()].strip()
                        vals = []
                        for v in mm[1].split(","):
                            v = v.strip()
                            if v.startswith("default "):
                                opt["default"] = v[8:].strip("'")
                            elif v:
                                vals.append(v.strip("'"))
                        if vals:
                            opt["values"] = vals
                    det["options"].append(opt)
            elif sec == "annotations":
                m = re.match(r"(\S+):\s*(.*)", item)
                if m:
                    det["annotations"].append({"id": m[1], "desc": m[2]})
            elif sec == "annotation_rows":
                m = re.match(r"(\S+) \((.*?)\):\s*(.*)", item)
                if m:
                    det["annotation_rows"].append({"id": m[1], "name": m[2], "classes": [c.strip() for c in m[3].split(",")]})
            elif sec == "stack_above":
                det["stack_above"].append(item.strip())
        return det

    def decode(self, cid, body):
        """body: {"stack":[{"pd":"uart","pins":{"rx":17},"options":{"baudrate":115200}}, ...],
                  "annotations": "uart=rx-data" (optional)}"""
        sr = self.sr_path(cid)
        meta = self._meta(cid)
        stack = body.get("stack") or [{"pd": body["decoder"], "pins": body.get("pins", {}), "options": body.get("options", {})}]
        args = []
        valid = set(self.names(meta))
        for i, layer in enumerate(stack):
            pd = layer["pd"]
            if not re.fullmatch(r"[\w-]+", pd):
                raise ValueError("bad decoder id")
            parts = [pd]
            for k, g in (layer.get("pins") or {}).items():
                name = f"GPIO{int(g)}"
                if name not in valid:
                    raise ValueError(f"{name} is not in this capture (has {', '.join(sorted(valid))})")
                parts.append(f"{k}={name}")
            for k, v in (layer.get("options") or {}).items():
                if not re.fullmatch(r"[\w-]+", k) or ":" in str(v):
                    raise ValueError("bad option")
                parts.append(f"{k}={v}")
            args.append(":".join(parts))
        cmd = [self.cfg["sigrok_cli"], "-i", str(sr), "-P", ",".join(args), "--protocol-decoder-samplenum"]
        if body.get("annotations"):
            cmd += ["-A", body["annotations"]]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        anns = []
        line_re = re.compile(r"^(\d+)-(\d+)\s+([\w-]+):\s*(.*)$")
        for line in r.stdout.splitlines():
            m = line_re.match(line)
            if m:
                anns.append({"start": int(m[1]), "end": int(m[2]), "pd": m[3], "text": m[4]})
        anns.sort(key=lambda x: (x["start"], x["end"]))
        return {"cmd": " ".join(cmd), "count": len(anns), "annotations": anns[:200000],
                "truncated": len(anns) > 200000, "stderr": r.stderr.strip()[-2000:]}


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = f"labla/{VERSION}"
    lab: Lab = None

    def log_message(self, fmt, *a):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % a))

    def _send(self, code, obj=None, ctype="application/json", body=None, headers=None):
        if body is None:
            body = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, path, ctype, name=None):
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        with open(path, "rb") as f:
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if not n:
            return {}
        return json.loads(self.rfile.read(n))

    def _route(self, method):
        u = urlparse(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        parts = [p for p in u.path.split("/") if p]
        lab = self.lab
        try:
            if method == "GET" and (not parts or parts == ["index.html"]):
                return self._file(HERE / "web" / "index.html", "text/html; charset=utf-8")
            if not parts or parts[0] != "api":
                return self._send(404, {"error": "not found"})
            p = parts[1:]
            if method == "GET" and p == ["info"]:
                return self._send(200, lab.info())
            if method == "GET" and p == ["gpio"]:
                return self._send(200, lab.gpio_state())
            if method == "POST" and len(p) == 2 and p[0] == "gpio":
                return self._send(200, lab.gpio_set(int(p[1]), self._body()))
            if method == "POST" and p == ["gen"]:
                return self._send(200, lab.gen_start(self._body()))
            if method == "DELETE" and len(p) == 2 and p[0] == "gen":
                return self._send(200, lab.gen_stop(int(p[1])))
            if method == "GET" and p == ["decoders"]:
                return self._send(200, lab.decoders())
            if method == "GET" and len(p) == 2 and p[0] == "decoders":
                return self._send(200, lab.decoder_detail(p[1]))
            if p and p[0] == "captures":
                if method == "GET" and len(p) == 1:
                    return self._send(200, lab.list_captures())
                if method == "POST" and len(p) == 1:
                    return self._send(201, lab.start_capture(self._body()))
                if method == "POST" and p[1:] == ["plan"]:
                    return self._send(200, lab.plan(self._body()))
                cid = p[1] if len(p) > 1 else ""
                if method == "GET" and len(p) == 2:
                    return self._send(200, lab._meta(cid))
                if method == "DELETE" and len(p) == 2:
                    return self._send(200, lab.delete_capture(cid))
                if method == "POST" and p[2:] == ["stop"]:
                    return self._send(200, lab.stop_capture(cid))
                if method == "POST" and p[2:] == ["keep"]:
                    (lab._cap_dir(cid) / "keep").touch()
                    return self._send(200, {"kept": cid})
                if method == "GET" and p[2:] == ["view"]:
                    return self._send(200, lab.view(cid, q))
                if method == "POST" and p[2:] == ["decode"]:
                    return self._send(200, lab.decode(cid, self._body()))
                if method == "GET" and p[2:] == ["capture.sr"]:
                    return self._file(lab.sr_path(cid), "application/zip", f"labla-{cid}.sr")
                if method == "GET" and p[2:] == ["data.bin"]:
                    return self._file(lab._cap_dir(cid) / "data.bin", "application/octet-stream", f"labla-{cid}.bin")
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": f"not found: {e}"})
        except PermissionError as e:
            return self._send(403, {"error": str(e)})
        except (ValueError, TypeError) as e:
            return self._send(400, {"error": str(e)})
        except RuntimeError as e:
            return self._send(409, {"error": str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self._route("GET")

    def do_HEAD(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=str(Path.home() / "labla" / "config.json"))
    ap.add_argument("--host")
    ap.add_argument("--port", type=int)
    a = ap.parse_args()
    cfg = dict(DEFAULT_CONFIG)
    if Path(a.config).exists():
        cfg.update(json.loads(Path(a.config).read_text()))
    if a.host:
        cfg["host"] = a.host
    if a.port:
        cfg["port"] = a.port
    lab = Lab(cfg)
    freed = lab.release_orphan_pio_pins()
    if freed:
        print(f"released orphan PIO pins: {freed}", flush=True)
    Handler.lab = lab
    srv = ThreadingHTTPServer((cfg["host"], cfg["port"]), Handler)
    srv.daemon_threads = True

    def shutdown(*_):
        for g in list(lab.gens):
            try:
                lab.gen_stop(g)
            except Exception:  # noqa: BLE001
                pass
        for p in list(lab.procs.values()):
            p.send_signal(signal.SIGTERM)
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    print(f"labla {VERSION} listening on http://{cfg['host']}:{cfg['port']}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
