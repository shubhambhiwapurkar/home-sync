"""Choreography player: streams precomputed light keyframes to a WLED strip
over its realtime UDP protocol (DRGB, port 21324), synchronized to wall time
so a ~3s jingle stays in step with the sound the device itself makes.

Frame format (from tools/make_choreo.py): [bri, r, g, b, spread]
  spread 0..1 = how far from the strip's center the light blooms outward.

While packets flow WLED is in 'realtime' mode; when we stop, it snaps back to
its normal state automatically after the 1s timeout we set in each packet.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import time

log = logging.getLogger("choreo")

WLED_RT_PORT = 21324


class ChoreoPlayer:
    def __init__(self, cfg: dict, controller, base_dir: str):
        self.cfg = cfg.get("choreos", {})
        self.controller = controller
        self.base_dir = base_dir
        self._cache: dict[str, dict] = {}

    def _load(self, name: str) -> tuple[dict, str, int] | None:
        entry = self.cfg.get(name)
        if not entry:
            log.warning("unknown choreography '%s'", name)
            return None
        if name not in self._cache:
            path = os.path.join(self.base_dir, entry["file"])
            try:
                with open(path, encoding="utf-8") as f:
                    self._cache[name] = json.load(f)
            except Exception as e:
                log.warning("cannot load choreo %s: %s", path, e)
                return None
        light = self.controller.lights.get(entry.get("light", "wled_tv"))
        host = light.host if light else entry.get("host")
        return self._cache[name], host, int(entry.get("leds", 240))

    async def play(self, name: str) -> None:
        loaded = self._load(name)
        if not loaded:
            return
        choreo, host, n_leds = loaded
        if not host:
            return
        frames = choreo["frames"]
        fps = choreo.get("fps", 25)
        log.info("playing choreo '%s' on %s (%d frames, %.1fs)",
                 name, host, len(frames), len(frames) / fps)

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        half = (n_leds - 1) / 2.0
        t0 = time.monotonic()
        try:
            for idx, (bri, r, g, b, spread) in enumerate(frames):
                # wall-clock sync: skip frames if we fall behind
                target_t = idx / fps
                now = time.monotonic() - t0
                if now > target_t + (1.5 / fps):
                    continue
                if now < target_t:
                    await asyncio.sleep(target_t - now)

                reach = spread * half
                scale = bri / 255.0
                data = bytearray([2, 1])          # DRGB, 1s realtime timeout
                for i in range(n_leds):
                    dist = abs(i - half)
                    if reach <= 0 or dist > reach:
                        data += b"\x00\x00\x00"
                    else:
                        # soft falloff toward the bloom edge
                        k = scale * (1.0 - (dist / reach) ** 2)
                        data += bytes((int(r * k), int(g * k), int(b * k)))
                try:
                    sock.sendto(data, (host, WLED_RT_PORT))
                except OSError:
                    pass
        finally:
            sock.close()
        # let realtime mode lapse so the next scene apply takes over cleanly
        await asyncio.sleep(0.3)
        log.info("choreo '%s' done", name)
