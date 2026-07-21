"""PS5 source (local ddp protocol, UDP 987).

Sends the PlayStation discovery datagram and parses the reply. This gives:
  * power state:  awake (HTTP 200) vs standby/rest (HTTP 620)
  * running-app-name: which app/game is in the foreground

It does NOT give pause state inside a movie -- Sony does not expose that
locally. So PS5 rules are about "PS5 on -> game scene / off -> restore" and
optionally per-app scenes (e.g. Netflix-on-PS5 vs a game).
"""
from __future__ import annotations

import asyncio
import logging
import socket

from ..engine import Event

log = logging.getLogger("src.ps5")

DDP_PORT = 9302   # PS5 listens on 9302 (987 is PS4-only) — verified live
SEARCH = b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n"


def _probe(host: str, timeout: float = 2.0) -> dict | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(SEARCH, (host, DDP_PORT))
        data, _ = s.recvfrom(2048)
        text = data.decode(errors="replace")
        info: dict = {}
        first = text.splitlines()[0] if text else ""
        info["awake"] = "200" in first
        for line in text.splitlines()[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip().lower()] = v.strip()
        return info
    except socket.timeout:
        return None
    except Exception as e:
        log.warning("PS5 probe error: %s", e)
        return None
    finally:
        s.close()


async def run(engine, cfg: dict) -> None:
    host = cfg["host"]
    interval = float(cfg.get("poll_seconds", 3.0))
    log.info("polling PS5 at %s every %.1fs", host, interval)

    last_power: str | None = None
    last_app: str | None = None

    while True:
        info = await asyncio.to_thread(_probe, host)
        if info is None:
            power = "off"          # no reply = fully off (rest mode still replies)
            app = None
        else:
            power = "on" if info.get("awake") else "off"
            app = info.get("running-app-name")

        if power != last_power:
            engine.emit(Event(source="ps5", state=power, app=app))
            last_power = power
        elif power == "on" and app != last_app:
            engine.emit(Event(source="ps5", state="on", app=app))
        last_app = app

        await asyncio.sleep(interval)
