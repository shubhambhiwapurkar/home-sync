"""LG webOS source (SSAP over WebSocket, port 3000).

Pairs once (the TV shows an on-screen accept prompt; the returned client-key is
saved to disk and reused forever). Then subscribes to media status to detect
play / pause on the built-in apps.

IMPORTANT REALITY CHECK
-----------------------
Pause reporting depends on the TV firmware and the app:
  * LG C5 (2025, .17): good odds of real playState.
  * LG C6 (2016 webOS 3.0, .16): the media-status subscribe may return nothing
    usable. Netflix/Prime often withhold playState on ANY LG due to DRM.
This module logs exactly what the TV sends so we can see what's available on
your set. If playState never arrives, use the PC agent or an HDMI capture path.

Requires: pip install websockets
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import ssl

from ..engine import Event

log = logging.getLogger("src.lgtv")

# Newer webOS firmware only accepts TLS (wss:3001, self-signed cert);
# ws:3000 is kept as a fallback for old firmware.
_SSL_CTX = ssl.create_default_context()
_SSL_CTX.check_hostname = False
_SSL_CTX.verify_mode = ssl.CERT_NONE

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None

REGISTER_PAYLOAD = {
    "type": "register",
    "id": "register_0",
    "payload": {
        "forcePairing": False,
        "pairingType": "PROMPT",
        "manifest": {
            "manifestVersion": 1,
            "appVersion": "1.1",
            "signed": {
                "created": "20140509",
                "appId": "com.lge.test",
                "vendorId": "com.lge",
                "localizedAppNames": {"": "home-sync"},
                "localizedVendorNames": {"": "LG Electronics"},
                "permissions": [
                    "TEST_SECURE", "CONTROL_INPUT_TEXT", "CONTROL_MOUSE_AND_KEYBOARD",
                    "READ_INSTALLED_APPS", "READ_LGE_SDX", "READ_NOTIFICATIONS",
                    "SEARCH", "WRITE_SETTINGS", "WRITE_NOTIFICATION_ALERT",
                    "CONTROL_POWER", "READ_CURRENT_CHANNEL", "READ_RUNNING_APPS",
                    "READ_UPDATE_INFO", "UPDATE_FROM_REMOTE_APP",
                    "READ_LGE_TV_INPUT_EVENTS", "READ_TV_CURRENT_TIME",
                ],
                "serial": "2f930e2d2cfe083771f68e4fe7bb07",
            },
            "permissions": [
                "LAUNCH", "LAUNCH_WEBAPP", "APP_TO_APP", "CLOSE",
                "TEST_OPEN", "TEST_PROTECTED", "CONTROL_AUDIO",
                "CONTROL_DISPLAY", "CONTROL_INPUT_JOYSTICK",
                "CONTROL_INPUT_MEDIA_RECORDING", "CONTROL_INPUT_MEDIA_PLAYBACK",
                "CONTROL_INPUT_TV", "CONTROL_POWER", "READ_APP_STATUS",
                "READ_CURRENT_CHANNEL", "READ_INPUT_DEVICE_LIST",
                "READ_NETWORK_STATE", "READ_RUNNING_APPS", "READ_TV_CHANNEL_LIST",
                "WRITE_NOTIFICATION_TOAST", "READ_POWER_STATE",
                "READ_COUNTRY_INFO", "READ_SETTINGS", "CONTROL_TV_SCREEN",
            ],
            "signatures": [{
                "signatureVersion": 1,
                "signature": ("eyJhbGdvcml0aG0iOiJSU0EtU0hBMjU2Iiwia2V5SWQiOiJ0ZXN0LXNp"
                              "Z25pbmctY2VydCIsInNpZ25hdHVyZVZlcnNpb24iOjF9.hrVRgjCwXVvE2Oo"
                              "yNRXm9xMlDb4KYQPGKUn0LGxxK8Vz30lXfL6ryE3nRVQdVBFHb4Bn45Wt2Ta"
                              "S8sTQNRfEbCkGF6RJ_i3RC5wgWlkg7L4dnZDh6oZLzMS0kJlLLT1QMlFApH0d"
                              "sSypxAoWs8DFXpKO5w5gO0M6RTdWyDh6iHAd8vpM"),
            }],
        },
    },
}


def _load_key(path: str) -> str | None:
    if path and os.path.exists(path):
        try:
            return json.load(open(path)).get("client-key")
        except Exception:
            return None
    return None


def _save_key(path: str, key: str) -> None:
    try:
        json.dump({"client-key": key}, open(path, "w"))
        log.info("saved LG client-key to %s (pairing is now permanent)", path)
    except Exception as e:
        log.warning("could not save client-key: %s", e)


async def _open(host: str):
    """Try TLS first (modern firmware), plain ws as fallback."""
    try:
        return await websockets.connect(f"wss://{host}:3001", ssl=_SSL_CTX,
                                        ping_interval=20, max_size=None)
    except Exception:
        return await websockets.connect(f"ws://{host}:3000",
                                        ping_interval=20, max_size=None)


async def _connect_and_stream(engine, host: str, key_file: str) -> None:
    key = _load_key(key_file)

    payload = json.loads(json.dumps(REGISTER_PAYLOAD))
    if key:
        payload["payload"]["client-key"] = key
    else:
        log.info("no saved key -> ACCEPT THE PROMPT ON THE TV to pair")

    async with await _open(host) as ws:
        await ws.send(json.dumps(payload))

        registered = False
        last_play: str | None = None
        last_app: str | None = None

        async for raw in ws:
            msg = json.loads(raw)
            mtype = msg.get("type")
            mpayload = msg.get("payload", {})

            if mtype == "registered" or (mtype == "response" and "client-key" in mpayload):
                newkey = mpayload.get("client-key")
                if newkey and newkey != key:
                    _save_key(key_file, newkey)
                if not registered:
                    registered = True
                    log.info("paired with %s; subscribing to media status", host)
                    # NOTE: com.webos.media/getForegroundAppInfo (the MEDIA
                    # service) carries playState even on webOS 3.0 — verified
                    # live on the C6. The applicationManager URI of the same
                    # name only gives which app is in the foreground.
                    await ws.send(json.dumps({
                        "type": "subscribe", "id": "media_status",
                        "uri": "ssap://com.webos.media/getForegroundAppInfo",
                    }))
                    await ws.send(json.dumps({
                        "type": "subscribe", "id": "fg_app",
                        "uri": "ssap://com.webos.applicationManager/getForegroundAppInfo",
                    }))
                continue

            if msg.get("id") == "media_status":
                log.debug("media_status payload: %s", mpayload)
                infos = mpayload.get("foregroundAppInfo") or []
                play = infos[0].get("playState") if infos else None
                if play and play != last_play:
                    norm = {"playing": "playing", "paused": "paused",
                            "loaded": "playing", "unloaded": "stopped",
                            "stopped": "stopped", "idle": "stopped"}.get(play)
                    app = infos[0].get("appId")
                    log.info("TV playState: %s (app=%s)", play, app)
                    if norm:
                        engine.emit(Event(source="lgtv", state=norm, app=app))
                    last_play = play

            elif msg.get("id") == "fg_app":
                # App-level events: works on ALL webOS versions (the C6 doesn't
                # expose playState, so opening/closing an app is our trigger).
                app = mpayload.get("appId")
                if app is not None and app != last_app:
                    last_app = app
                    log.info("TV foreground app: %s", app or "(none/off)")
                    engine.emit(Event(source="lgtv", state="app", app=app))


async def run(engine, cfg: dict) -> None:
    if websockets is None:
        log.error("websockets not installed; LG source disabled (pip install websockets)")
        return
    host = cfg["host"]
    key_file = cfg.get("client_key_file", "lgtv_key.json")
    while True:
        try:
            await _connect_and_stream(engine, host, key_file)
        except Exception as e:
            log.info("LG %s disconnected (%s); retrying in 10s "
                     "(normal when the TV is off)", host, e)
        await asyncio.sleep(10)
