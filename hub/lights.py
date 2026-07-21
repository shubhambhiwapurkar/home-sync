"""Light drivers + a controller that can snapshot and restore real device state.

Two device types, both fully local, no cloud, no accounts:

  * WLED  -> HTTP JSON API on port 80        (fast, ~40 ms on this LAN)
  * WiZ   -> UDP getPilot/setPilot on 38899  (~200 ms on this LAN)

Everything is async. Blocking socket / HTTP work is pushed to threads via
asyncio.to_thread so one slow bulb never stalls the event loop.
"""
from __future__ import annotations

import asyncio
import json
import logging
import socket
import urllib.request

log = logging.getLogger("lights")

WIZ_PORT = 38899


# --------------------------------------------------------------------------
# low-level device I/O (blocking; always called via asyncio.to_thread)
# --------------------------------------------------------------------------
def _http_post_json(host: str, path: str, payload: dict, timeout: float = 4.0) -> dict | None:
    url = f"http://{host}{path}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return json.loads(body) if body else {}
    except Exception as e:
        log.warning("WLED %s POST failed: %s", host, e)
        return None


def _http_get_json(host: str, path: str, timeout: float = 4.0) -> dict | None:
    url = f"http://{host}{path}"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception as e:
        log.warning("WLED %s GET failed: %s", host, e)
        return None


def _wiz_send(host: str, payload: dict) -> None:
    """Fire-and-forget UDP send (used for intermediate fade steps where we
    don't want to block on a reply)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.sendto(json.dumps(payload).encode(), (host, WIZ_PORT))
    except OSError:
        pass
    finally:
        s.close()


def _wiz_rpc(host: str, payload: dict, timeout: float = 1.2, retries: int = 3) -> dict | None:
    """UDP is lossy and the weak-signal bulb drops packets; retry a few times."""
    blob = json.dumps(payload).encode()
    for attempt in range(retries):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(timeout)
        try:
            s.sendto(blob, (host, WIZ_PORT))
            data, _ = s.recvfrom(2048)
            return json.loads(data)
        except socket.timeout:
            if attempt == retries - 1:
                log.warning("WiZ %s timed out after %d tries", host, retries)
        except Exception as e:
            log.warning("WiZ %s RPC failed: %s", host, e)
            return None
        finally:
            s.close()
    return None


# --------------------------------------------------------------------------
# device classes
# --------------------------------------------------------------------------
class WledLight:
    def __init__(self, name: str, host: str):
        self.name, self.host = name, host

    async def apply(self, spec: dict, fade_s: float | None = None) -> None:
        """spec keys: on, bri, fx, col ([r,g,b]), transition, plus WLED extras:
        sx (effect speed), ix (intensity), pal (palette id), ps (preset id),
        nl (nightlight dict, e.g. {"on":true,"dur":10,"mode":1,"tbri":0}).
        fade_s uses WLED's native crossfade (transition, 100 ms units)."""
        seg = {}
        if "fx" in spec:
            seg["fx"] = spec["fx"]
        if "col" in spec:
            seg["col"] = [spec["col"]]
        for k in ("sx", "ix", "pal"):
            if k in spec:
                seg[k] = spec[k]
        body: dict = {}
        for k in ("on", "bri", "transition", "ps", "nl"):
            if k in spec:
                body[k] = spec[k]
        if fade_s is not None and "transition" not in body:
            body["transition"] = max(0, min(255, int(fade_s * 10)))
        if seg:
            body["seg"] = [seg]
        if not body:
            return
        await asyncio.to_thread(_http_post_json, self.host, "/json/state", body)

    async def snapshot(self) -> dict | None:
        st = await asyncio.to_thread(_http_get_json, self.host, "/json/state")
        if not st:
            return None
        seg0 = (st.get("seg") or [{}])[0]
        return {
            "on": st.get("on", True),
            "bri": st.get("bri", 128),
            "fx": seg0.get("fx", 0),
            "col": (seg0.get("col") or [[255, 255, 255]])[0][:3],
        }


class WizLight:
    def __init__(self, name: str, host: str):
        self.name, self.host = name, host

    def _build_params(self, spec: dict) -> dict:
        """WiZ bulbs are single-mode: rgb OR scene OR temp are mutually
        exclusive; priority rgb > scene > temp, keeping state + dimming."""
        params: dict = {}
        if "state" in spec:
            params["state"] = bool(spec["state"])
        if "dimming" in spec:
            params["dimming"] = spec["dimming"]

        has_rgb = {"r", "g", "b"} & spec.keys()
        has_scene = spec.get("sceneId", 0)
        if has_rgb:
            for c in ("r", "g", "b"):
                params[c] = spec.get(c, 0)
        elif has_scene:
            params["sceneId"] = spec["sceneId"]
        elif "temp" in spec:
            params["temp"] = spec["temp"]
        return params

    async def apply(self, spec: dict, fade_s: float | None = None) -> None:
        params = self._build_params(spec)
        if not params:
            return

        # WiZ has no native fade for plain state changes — emulate with
        # stepped dimming (fire-and-forget) when a fade was requested.
        target_dim = params.get("dimming")
        if fade_s and fade_s >= 0.5 and target_dim is not None:
            cur = await self.snapshot()
            cur_dim = (cur or {}).get("dimming", target_dim)
            cur_on = (cur or {}).get("state", True)
            going_off = params.get("state") is False
            if going_off and not cur_on:
                return  # already off, nothing to fade
            start = cur_dim if cur_on else 10
            end = 10 if going_off else target_dim
            if start != end:
                # switch color mode first at the starting brightness
                mode = {k: v for k, v in params.items() if k not in ("state", "dimming")}
                await asyncio.to_thread(_wiz_send, self.host,
                                        {"method": "setPilot",
                                         "params": {**mode, "state": True,
                                                    "dimming": max(10, start)}})
                steps = min(10, max(3, int(fade_s * 3)))
                for k in range(1, steps):
                    dim = int(start + (end - start) * k / steps)
                    await asyncio.sleep(fade_s / steps)
                    await asyncio.to_thread(_wiz_send, self.host,
                                            {"method": "setPilot",
                                             "params": {"state": True,
                                                        "dimming": max(10, dim)}})
                await asyncio.sleep(fade_s / steps)
        # authoritative final state (with retries)
        await asyncio.to_thread(_wiz_rpc, self.host, {"method": "setPilot", "params": params})

    async def snapshot(self) -> dict | None:
        r = await asyncio.to_thread(_wiz_rpc, self.host, {"method": "getPilot", "params": {}})
        if not r or "result" not in r:
            return None
        res = r["result"]
        snap = {"state": res.get("state", True), "dimming": res.get("dimming", 100)}
        # Record only the ONE active mode so restore is unambiguous.
        # Active scene (sceneId > 0) wins over the temp the bulb reports while
        # rendering it; explicit rgb wins over both.
        rgb = {c: res[c] for c in ("r", "g", "b") if c in res}
        if any(v for v in rgb.values()):
            snap.update(rgb)
        elif res.get("sceneId", 0):
            snap["sceneId"] = res["sceneId"]
        elif "temp" in res:
            snap["temp"] = res["temp"]
        return snap


def build_light(name: str, cfg: dict):
    t = cfg["type"]
    if t == "wled":
        return WledLight(name, cfg["host"])
    if t == "wiz":
        return WizLight(name, cfg["host"])
    raise ValueError(f"unknown light type: {t}")


# --------------------------------------------------------------------------
# controller: applies scenes, remembers a snapshot for 'restore'
# --------------------------------------------------------------------------
class LightController:
    def __init__(self, lights_cfg: dict):
        self.lights = {name: build_light(name, c) for name, c in lights_cfg.items()
                       if not name.startswith("_")}
        # Per-light participation: disabled lights stay visible in the UI but
        # are never touched by scenes/snapshot/restore (e.g. other rooms).
        self.enabled = {name: bool(c.get("enabled", True))
                        for name, c in lights_cfg.items() if not name.startswith("_")}
        self._snapshot: dict[str, dict] = {}

    def set_enabled(self, name: str, on: bool) -> bool:
        if name not in self.lights:
            return False
        self.enabled[name] = bool(on)
        if not on:
            self._snapshot.pop(name, None)
        log.info("light '%s' %s for scenes", name, "enabled" if on else "disabled")
        return True

    async def apply_scene(self, scene: dict, fade_s: float | None = None) -> None:
        tasks = []
        for name, spec in scene.items():
            if name.startswith("_"):
                continue
            light = self.lights.get(name)
            if not light:
                log.warning("scene references unknown light '%s'", name)
                continue
            if not self.enabled.get(name, True):
                continue
            tasks.append(light.apply(spec, fade_s))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def take_snapshot(self) -> None:
        names = [n for n in self.lights if self.enabled.get(n, True)]
        snaps = await asyncio.gather(*(self.lights[n].snapshot() for n in names),
                                     return_exceptions=True)
        self._snapshot = {}
        for n, s in zip(names, snaps):
            if isinstance(s, dict):
                self._snapshot[n] = s
        log.info("snapshot saved for %d lights", len(self._snapshot))

    async def restore(self, fade_s: float | None = None) -> None:
        if not self._snapshot:
            log.info("restore requested but no snapshot on file; ignoring")
            return
        await self.apply_scene(self._snapshot, fade_s)
        log.info("restored %d lights to snapshot", len(self._snapshot))
