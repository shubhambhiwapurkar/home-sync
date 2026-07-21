"""PC media source.

The gaming PC runs pc-agent (see pc-agent/), which exposes its Windows media
state (VLC, mpv, browsers playing Netflix/YouTube/Prime, etc.) as JSON. The
phone POLLS that endpoint -- no inbound connection to the phone is needed.

Endpoint returns e.g.:
    {"state": "playing", "title": "Interstellar", "app": "vlc"}
    {"state": "paused",  "title": "Interstellar", "app": "vlc"}
    {"state": "idle"}                                 # nothing playing
"""
from __future__ import annotations

import asyncio
import json
import logging
import urllib.request

from ..engine import Event

log = logging.getLogger("src.pc")


def _get(url: str, timeout: float = 3.0) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


async def run(engine, cfg: dict) -> None:
    url = cfg["url"]
    interval = float(cfg.get("poll_seconds", 1.0))
    log.info("polling gaming PC at %s every %.1fs", url, interval)

    last_state: str | None = None
    last_title: str | None = None
    offline_logged = False

    while True:
        data = await asyncio.to_thread(_get, url)
        if data is None:
            if not offline_logged:
                log.info("PC agent unreachable (PC off or agent not running)")
                offline_logged = True
            # Treat the PC going away like 'stopped' once, so lights restore.
            if last_state in ("playing", "paused"):
                engine.emit(Event(source="pc_agent", state="stopped", title=last_title))
                last_state = "stopped"
            await asyncio.sleep(max(interval, 2.0))
            continue

        offline_logged = False
        state = data.get("state", "idle")
        title = data.get("title")
        app = data.get("app")

        # 'idle' from the PC means nothing is playing -> normalize to stopped
        norm = "stopped" if state == "idle" else state

        if norm != last_state or title != last_title:
            engine.emit(Event(source="pc_agent", state=norm, title=title, app=app))
            last_state, last_title = norm, title

        await asyncio.sleep(interval)
