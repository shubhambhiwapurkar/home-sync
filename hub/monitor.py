"""Device monitor for the dashboard.

Polling is tiered and fully parallel:
  * FAST (every cycle, ~2 s): lights (WLED HTTP + one WiZ broadcast), the
    pc-agent endpoint, and PS5 discovery.
  * SLOW (every 5th cycle): network infrastructure (router, extender, TVs,
    phone) via tcp/ping — cached in between so the UI always shows something.

Every device carries a `group` ("lights" | "sources" | "network") so the
dashboard can lay them out in sections instead of one scattered grid.

WiZ bulbs are matched by MAC: if DHCP moves a managed bulb to a new IP the
light driver follows automatically. Unknown WiZ MACs appear as unmanaged.

Results land in self.snapshot (plain JSON-able dict, atomically replaced) which
the web UI thread reads without locking. Engine events go to a ring buffer.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import sys
import time
import urllib.request
from collections import deque

from .lights import WizLight, WledLight, _wiz_rpc

log = logging.getLogger("monitor")

PS5_SEARCH = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"
PS5_PORT = 9302   # PS5 DDP port (987 is PS4-only)

SLOW_EVERY = 5    # network checks run every Nth cycle


# ---------------------------------------------------------------- low level
def _wiz_broadcast(broadcast: str, wait: float = 0.8) -> dict[str, dict]:
    """Broadcast getPilot; return {ip: pilot-result} for every responder."""
    out: dict[str, dict] = {}
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.3)
    try:
        for target in (broadcast, "255.255.255.255"):
            try:
                s.sendto(b'{"method":"getPilot","params":{}}', (target, 38899))
            except OSError:
                pass
        end = time.time() + wait
        while time.time() < end:
            try:
                d, addr = s.recvfrom(2048)
                msg = json.loads(d)
                if "result" in msg:
                    out[addr[0]] = msg["result"]
            except (socket.timeout, ValueError, OSError):
                continue
    finally:
        s.close()
    return out


def _ps5_broadcast(broadcast: str, wait: float = 0.8) -> dict | None:
    """Broadcast PlayStation discovery; return {'ip':..,'awake':..,...} or None."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(wait)
    try:
        for target in (broadcast, "255.255.255.255"):
            try:
                s.sendto(PS5_SEARCH, (target, PS5_PORT))
            except OSError:
                pass
        d, addr = s.recvfrom(2048)
        text = d.decode(errors="replace")
        info = {"ip": addr[0], "awake": "200" in (text.splitlines() or [""])[0]}
        for line in text.splitlines()[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip().lower()] = v.strip()
        return info
    except Exception:
        return None
    finally:
        s.close()


def _http_json(url: str, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


async def _tcp_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        _, w = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
        w.close()
        return True
    except Exception:
        return False


async def _ping(host: str) -> bool:
    if sys.platform == "win32":
        args = ["ping", "-n", "1", "-w", "900", host]
    else:
        args = ["ping", "-c", "1", "-W", "1", host]
    try:
        p = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        return (await p.wait()) == 0
    except Exception:
        return False


# ---------------------------------------------------------------- monitor
class DeviceMonitor:
    def __init__(self, cfg: dict, controller):
        self.cfg = cfg
        self.controller = controller
        self.broadcast = cfg.get("webui", {}).get("broadcast", "255.255.255.255")
        self.interval = float(cfg.get("webui", {}).get("poll_seconds", 2.0))
        self.events: deque[dict] = deque(maxlen=50)
        self.snapshot: dict = {"devices": [], "events": [], "ts": 0}
        self._last_seen: dict[str, float] = {}
        self._tick = 0
        self._net_cache: list[dict] = []
        self._started = time.time()
        self.music_on = False
        self.music = None      # MusicMode instance, attached by main

    # -- called by the engine on every handled event
    def record_event(self, event, action) -> None:
        self.events.appendleft({
            "ts": time.time(), "source": event.source, "state": event.state,
            "title": event.title, "app": event.app, "action": action,
        })

    def note(self, text: str) -> None:
        self.events.appendleft({"ts": time.time(), "source": "ui", "state": text,
                                "title": None, "app": None, "action": None})

    # ------------------------------------------------------------- pieces
    def _light_enabled(self, name: str) -> bool:
        return self.controller.enabled.get(name, True)

    async def _check_wled(self, name: str, lc: dict) -> dict:
        st = await asyncio.to_thread(_http_json, f"http://{lc['host']}/json/state")
        d = {"key": f"light:{name}", "name": name, "kind": "wled", "group": "lights",
             "host": lc["host"], "online": st is not None, "managed": True,
             "blinkable": st is not None, "detail": "",
             "enabled": self._light_enabled(name)}
        if st:
            seg0 = (st.get("seg") or [{}])[0]
            d["detail"] = (f"{'on' if st.get('on') else 'off'} · bri {st.get('bri')} "
                           f"· fx {seg0.get('fx')}")
        return d

    async def _check_pc(self) -> dict | None:
        pa = self.cfg.get("sources", {}).get("pc_agent", {})
        if not pa.get("url"):
            return None
        st = await asyncio.to_thread(_http_json, pa["url"])
        d = {"key": "dev:pc_agent", "name": "gaming PC (media)", "kind": "pc",
             "group": "sources", "host": pa["url"].split("/")[2],
             "online": st is not None, "managed": True, "blinkable": False,
             "source": "pc_agent", "source_enabled": bool(pa.get("enabled")),
             "detail": ""}
        if st:
            d["detail"] = st.get("state", "?") + (f" · {st['title']}" if st.get("title") else "")
        return d

    def _ps5_card(self, ps5: dict | None) -> dict:
        scfg = self.cfg.get("sources", {}).get("ps5", {})
        if ps5:
            return {"key": "dev:ps5", "name": "PS5", "kind": "ps5", "group": "sources",
                    "host": ps5["ip"], "online": True, "managed": True,
                    "blinkable": False, "source": "ps5",
                    "source_enabled": bool(scfg.get("enabled")),
                    "detail": ("awake" if ps5.get("awake") else "standby")
                              + (f" · {ps5['running-app-name']}" if ps5.get("running-app-name") else "")}
        return {"key": "dev:ps5", "name": "PS5", "kind": "ps5", "group": "sources",
                "host": scfg.get("host", "auto"), "online": False, "managed": True,
                "blinkable": False, "source": "ps5",
                "source_enabled": bool(scfg.get("enabled")),
                "detail": "off / not found"}

    async def _check_network(self) -> list[dict]:
        """Slow tier: static monitor entries (router/extender/TVs/phone)."""
        entries = [(k, v) for k, v in self.cfg.get("monitor", {}).items()
                   if not k.startswith("_")]
        checks = []
        for _, mc in entries:
            if mc.get("check") == "tcp":
                checks.append(_tcp_open(mc["host"], int(mc.get("port", 80))))
            else:
                checks.append(_ping(mc["host"]))
        results = await asyncio.gather(*checks, return_exceptions=True)
        out = []
        lg_src = self.cfg.get("sources", {}).get("lgtv", {})
        for (name, mc), ok in zip(entries, results):
            online = ok is True
            d = {"key": f"dev:{name}", "name": mc.get("label", name),
                 "kind": mc.get("check", "ping"), "host": mc["host"],
                 "online": online, "managed": True, "blinkable": False,
                 "group": "sources" if name.startswith("lg_") else "network",
                 "detail": ("port %s open" % mc.get("port")) if online and mc.get("check") == "tcp" else ""}
            # the TV that the lgtv source watches gets its toggle
            if name.startswith("lg_") and mc["host"] == lg_src.get("host"):
                d["source"] = "lgtv"
                d["source_enabled"] = bool(lg_src.get("enabled"))
            out.append(d)
        return out

    # ------------------------------------------------------------- cycle
    async def _cycle(self) -> list[dict]:
        self._tick += 1
        lights_cfg = {k: v for k, v in self.cfg.get("lights", {}).items()
                      if not k.startswith("_")}

        # fast tier — all in parallel
        tasks: dict[str, asyncio.Task] = {
            "wiz": asyncio.create_task(asyncio.to_thread(_wiz_broadcast, self.broadcast)),
            "ps5": asyncio.create_task(asyncio.to_thread(_ps5_broadcast, self.broadcast)),
        }
        for name, lc in lights_cfg.items():
            if lc["type"] == "wled":
                tasks[f"wled:{name}"] = asyncio.create_task(self._check_wled(name, lc))
        tasks["pc"] = asyncio.create_task(self._check_pc())

        # slow tier — refresh every SLOW_EVERY cycles
        if self._tick % SLOW_EVERY == 1 or not self._net_cache:
            tasks["net"] = asyncio.create_task(self._check_network())

        done = {}
        for key, t in tasks.items():
            try:
                done[key] = await t
            except Exception as e:
                log.warning("check '%s' failed: %s", key, e)
                done[key] = None

        devices: list[dict] = []
        for key, val in done.items():
            if key.startswith("wled:") and val:
                devices.append(val)
        if done.get("pc"):
            devices.append(done["pc"])
        devices.append(self._ps5_card(done.get("ps5")))
        if done.get("net") is not None:
            self._net_cache = done["net"]
        devices.extend(self._net_cache)

        # ---- WiZ: match broadcast responders to managed bulbs by MAC
        wiz_seen: dict[str, dict] = done.get("wiz") or {}
        managed_macs = {lc.get("mac"): name for name, lc in lights_cfg.items()
                        if lc["type"] == "wiz" and lc.get("mac")}
        matched: set[str] = set()
        for ip, res in wiz_seen.items():
            mac = res.get("mac", "")
            detail = (f"{'on' if res.get('state') else 'off'} · dim {res.get('dimming')}%"
                      + (f" · {res.get('temp')}K" if res.get("temp") else "")
                      + f" · rssi {res.get('rssi')}")
            if mac in managed_macs:
                name = managed_macs[mac]
                matched.add(name)
                lc = lights_cfg[name]
                if ip != lc["host"]:
                    log.info("WiZ %s moved %s -> %s (matched by mac)", name, lc["host"], ip)
                    lc["host"] = ip
                    light = self.controller.lights.get(name)
                    if light:
                        light.host = ip
                devices.append({"key": f"light:{name}", "name": name, "kind": "wiz",
                                "group": "lights", "host": ip, "mac": mac,
                                "online": True, "managed": True, "blinkable": True,
                                "enabled": self._light_enabled(name), "detail": detail})
            else:
                devices.append({"key": f"wiz:{mac}", "name": f"unknown WiZ ·{mac[-4:]}",
                                "kind": "wiz", "group": "lights", "host": ip,
                                "mac": mac, "online": True, "managed": False,
                                "blinkable": True, "detail": detail})
        # managed wiz that missed the broadcast -> unicast fallback, in parallel
        missing = [(m, n) for m, n in managed_macs.items() if n not in matched]
        if missing:
            probes = await asyncio.gather(
                *(asyncio.to_thread(_wiz_rpc, lights_cfg[n]["host"],
                                    {"method": "getPilot", "params": {}}, 0.8, 2)
                  for _, n in missing), return_exceptions=True)
            for (mac, name), r in zip(missing, probes):
                ok = isinstance(r, dict) and "result" in r
                devices.append({"key": f"light:{name}", "name": name, "kind": "wiz",
                                "group": "lights", "host": lights_cfg[name]["host"],
                                "mac": mac, "online": ok, "managed": True,
                                "blinkable": ok, "enabled": self._light_enabled(name),
                                "detail": ("on" if r["result"].get("state") else "off") if ok else ""})

        # ---- last-seen bookkeeping + stable ordering within groups
        now = time.time()
        for d in devices:
            if d["online"]:
                self._last_seen[d["key"]] = now
            d["last_seen"] = self._last_seen.get(d["key"])
        order = {"lights": 0, "sources": 1, "network": 2}
        devices.sort(key=lambda d: (order.get(d.get("group"), 3), d["key"]))
        return devices

    async def run(self) -> None:
        log.info("monitor running, cycle=%.1fs, broadcast=%s", self.interval, self.broadcast)
        while True:
            t0 = time.time()
            try:
                devices = await self._cycle()
                self.snapshot = {
                    "devices": devices,
                    "events": list(self.events),
                    "scenes": [k for k in self.cfg.get("scenes", {}) if not k.startswith("_")],
                    "music": self.music_on,
                    "music_fx": self.music.effect_name if self.music else None,
                    "music_effects": self.music.effects_list if self.music else [],
                    "music_settings": self.music.get_settings() if self.music else {},
                    "fade": {"in": self.cfg.get("options", {}).get("fade_in_s", 1.0),
                             "out": self.cfg.get("options", {}).get("fade_out_s", 2.0)},
                    "hub": {"uptime_s": int(time.time() - self._started)},
                    "ts": time.time(),
                    "cycle_ms": int((time.time() - t0) * 1000),
                }
            except Exception:
                log.exception("monitor cycle failed")
            await asyncio.sleep(max(0.3, self.interval - (time.time() - t0)))

    # -- actions used by the web UI ----------------------------------------
    async def blink(self, key: str) -> bool:
        """Blink a light (managed or unknown WiZ) so the user can identify it."""
        dev = next((d for d in self.snapshot.get("devices", []) if d["key"] == key), None)
        if not dev or not dev.get("blinkable"):
            return False
        self.note(f"blinking {dev['name']} ({dev['host']})")
        if dev["kind"] == "wled":
            light = WledLight("blink", dev["host"])
        else:
            light = WizLight("blink", dev["host"])
        saved = await light.snapshot()
        for _ in range(3):
            await light.apply({"on": False, "state": False})
            await asyncio.sleep(0.9)
            if dev["kind"] == "wled":
                await light.apply({"on": True, "bri": 255, "fx": 0, "col": [255, 255, 255]})
            else:
                await light.apply({"state": True, "dimming": 100, "temp": 6500})
            await asyncio.sleep(0.9)
        if saved:
            await light.apply(saved)
        return True

    async def set_music(self, on: bool) -> bool:
        """Delegates to MusicMode (phone-mic pipeline). See hub/music.py."""
        if self.music is None:
            self.note("music mode unavailable (no MusicMode attached)")
            return False
        if on:
            ok = await self.music.start()
            self.music_on = self.music.active
            self.note("music mode ON (phone mic)" if ok
                      else "music mode FAILED — check hub.log")
            return ok
        await self.music.stop()
        self.music_on = False
        self.note("music mode OFF (lights restored)")
        return True
