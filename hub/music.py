"""Music mode: phone mic drives LedFx-style computed effects on the LED strip.

Pipeline (all on the OnePlus 6):
  pulseaudio (OpenSL ES mic) -> parec raw PCM -> numpy FFT (16 GEQ-style bins)
    -> effect renderer (hub/effects.py) computes every pixel
    -> WLED DRGB UDP (port 21324)  => the strip displays OUR computed frames,
       bypassing WLED's own effects entirely
    -> WiZ bulbs get beat-synced colour punches at a bulb-friendly rate

When music mode is ON the home-theatre engine is PAUSED — source events are
recorded but not acted on.  When music mode stops, the engine resumes and
lights restore to their pre-music snapshot.

Start/stop snapshots and restores every light it touches.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import socket
import struct
import subprocess
import time

log = logging.getLogger("music")

try:
    import numpy as np
except ImportError:                       # pragma: no cover
    np = None

from .music_effects_registry import get_all_effects
from .ledfx.effects.audio import AudioData

EFFECTS = get_all_effects()
DEFAULT_EFFECT = "energy"

RATE = 16000
BLOCK = 512                               # 32 ms per packet @ 16 kHz
WLED_RT_PORT = 21324                      # DRGB realtime protocol
WIZ_PORT = 38899

PULSE_ENV = {
    "HOME": "/data/data/com.termux/files/home",
    "TMPDIR": "/data/data/com.termux/files/usr/tmp",
    "PULSE_RUNTIME_PATH": "/data/data/com.termux/files/usr/tmp/pulse",
    "PATH": "/data/data/com.termux/files/usr/bin:/system/bin:/usr/bin:/bin",
}

# saturated colours the WiZ bulbs cycle through on beats
BEAT_COLORS = [(255, 0, 60), (0, 120, 255), (255, 120, 0), (160, 0, 255),
               (0, 255, 120), (255, 0, 200), (255, 200, 0), (0, 220, 255)]


def _sh(cmd: str) -> subprocess.CompletedProcess:
    return subprocess.run(["sh", "-c", cmd], env=PULSE_ENV,
                          capture_output=True, text=True, timeout=20)


class MusicMode:
    def __init__(self, cfg: dict, controller, engine=None):
        self.mcfg = cfg.get("music", {})
        self.controller = controller
        self.engine = engine              # set by main.py so we can pause/resume
        self.active = False
        self.effect_name = str(self.mcfg.get("effect", DEFAULT_EFFECT))
        
        effect_cls = EFFECTS.get(self.effect_name, EFFECTS[DEFAULT_EFFECT])
        self.effect = effect_cls(240)  # initialized with default 240, updated later
        # apply default/saved config
        saved_cfg = self.mcfg.get("effect_configs", {}).get(self.effect_name, {})
        self.effect.update_config(saved_cfg)
        self.effect.activate()
        self.n_leds = 240                 # overridden from config choreo/light info
        self.fps = int(self.mcfg.get("fps", 30))
        self._task: asyncio.Task | None = None
        self._proc: subprocess.Popen | None = None
        self._saved: dict[str, dict] = {}

    @property
    def effects_list(self) -> list[str]:
        """Available effect names for the dashboard."""
        cfg_list = self.mcfg.get("effects")
        if isinstance(cfg_list, list):
            return [e for e in cfg_list if e in EFFECTS]
        return list(EFFECTS.keys())

    # ------------------------------------------------------------- control
    async def start(self) -> bool:
        if self.active:
            return True
        if np is None:
            log.error("numpy missing (pkg install python-numpy)")
            return False

        ok = await asyncio.to_thread(self._ensure_audio)
        if not ok:
            log.error("could not set up pulseaudio mic capture")
            return False

        # Resolve LED count from WLED
        wled_name = self.mcfg.get("light", "wled_tv")
        light = self.controller.lights.get(wled_name)
        if light:
            info = await asyncio.to_thread(self._get_wled_info, light.host)
            if info:
                leds = info.get("info", {}).get("leds", {}).get("count", 240)
                self.n_leds = int(leds)
                log.info("WLED reports %d LEDs", self.n_leds)
                
        # Reinitialize effect with actual LED count
        effect_cls = EFFECTS.get(self.effect_name, EFFECTS[DEFAULT_EFFECT])
        self.effect = effect_cls(self.n_leds)
        saved_cfg = self.mcfg.get("effect_configs", {}).get(self.effect_name, {})
        self.effect.update_config(saved_cfg)
        self.effect.activate()

        # Snapshot + stage every participating light
        self._saved = {}
        for name, l in self.controller.lights.items():
            if not self.controller.enabled.get(name, True):
                continue
            snap = await l.snapshot()
            if snap:
                self._saved[name] = snap

        # Pause the home-theatre engine
        if self.engine:
            self.engine.paused = True
            log.info("home-theatre engine PAUSED for music mode")

        self._task = asyncio.create_task(self._run(), name="music")
        self.active = True
        log.info("music mode ON (LedFx-style, effect=%s, %d LEDs, %d fps, %d lights saved)",
                 self.effect_name, self.n_leds, self.fps, len(self._saved))
        return True

    async def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None
        self._kill_proc()

        # Restore lights
        restore = [self.controller.lights[n].apply(s)
                   for n, s in self._saved.items() if n in self.controller.lights]
        await asyncio.gather(*restore, return_exceptions=True)

        # Resume the home-theatre engine
        if self.engine:
            self.engine.paused = False
            log.info("home-theatre engine RESUMED")

        log.info("music mode OFF (restored %d lights)", len(self._saved))

    async def set_effect(self, name: str) -> None:
        """Live-switch the effect while music mode runs."""
        if name not in EFFECTS:
            log.warning("unknown effect '%s'", name)
            return
        self.effect_name = name
        effect_cls = EFFECTS[name]
        self.effect = effect_cls(self.n_leds)
        saved_cfg = self.mcfg.get("effect_configs", {}).get(name, {})
        self.effect.update_config(saved_cfg)
        self.effect.activate()
        if self.mcfg is not None:
            self.mcfg["effect"] = name
        log.info("music effect -> %s", name)

    def get_settings(self) -> dict:
        """Returns the schema and current values for the active effect's settings."""
        schema = self.effect.get_merged_schema()
        if not schema:
            return {"schema": {}, "values": {}}
        
        # Voluptuous schemas contain a schema dictionary
        schema_dict = {}
        for key, value in schema.schema.items():
            k_name = key.schema if hasattr(key, 'schema') else str(key)
            desc = key.description if hasattr(key, 'description') else k_name
            default = key.default if hasattr(key, 'default') else None
            if callable(default):
                try:
                    default = default()
                except Exception:
                    default = None
            schema_dict[k_name] = {
                "description": desc,
                "default": default,
                # In a real impl we'd parse value validators for type/min/max
            }
            
        return {
            "schema": schema_dict,
            "values": self.effect._config
        }
        
    def update_setting(self, key: str, value: any) -> None:
        """Update a specific setting for the active effect."""
        new_config = dict(self.effect._config)
        new_config[key] = value
        self.effect.update_config(new_config)
        
        # Save to mcfg
        if "effect_configs" not in self.mcfg:
            self.mcfg["effect_configs"] = {}
        if self.effect_name not in self.mcfg["effect_configs"]:
            self.mcfg["effect_configs"][self.effect_name] = {}
        self.mcfg["effect_configs"][self.effect_name][key] = value
        log.info("music effect %s setting %s -> %s", self.effect_name, key, value)

    # ------------------------------------------------------------- internals
    def _ensure_audio(self) -> bool:
        try:
            _sh("pulseaudio --start --exit-idle-time=-1")
            mods = _sh("pactl list short modules").stdout
            if "module-sles-source" not in mods:
                _sh("pactl load-module module-sles-source")
            srcs = _sh("pactl list short sources").stdout
            return "OpenSL_ES_source" in srcs
        except Exception as e:
            log.warning("pulse setup failed: %s", e)
            return False

    def _get_wled_info(self, host: str) -> dict | None:
        import urllib.request
        try:
            with urllib.request.urlopen(f"http://{host}/json/info", timeout=3) as r:
                return json.loads(r.read())
        except Exception:
            return None

    def _kill_proc(self) -> None:
        if self._proc:
            try:
                self._proc.kill()
            except Exception:
                pass
            self._proc = None

    async def _run(self) -> None:
        wled = self.controller.lights.get(self.mcfg.get("light", "wled_tv"))
        wled_host = wled.host if wled else None
        wiz_hosts = [l.host for n, l in self.controller.lights.items()
                     if n in self._saved and type(l).__name__ == "WizLight"]
        wiz_period = 1.0 / float(self.mcfg.get("wiz_rate_hz", 4))

        self._proc = subprocess.Popen(
            ["parec", "--device=OpenSL_ES_source", "--format=s16le",
             f"--rate={RATE}", "--channels=1", "--raw"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=PULSE_ENV)

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        freqs = np.fft.rfftfreq(BLOCK, 1 / RATE)
        edges = np.geomspace(43, 7800, 17)
        masks = [(freqs >= edges[i]) & (freqs < edges[i + 1]) for i in range(16)]
        window = np.hanning(BLOCK)

        agc_peak = 1e-4
        energy_avg = 0.0
        last_wiz = 0.0
        color_i = 0
        frame_period = 1.0 / self.fps
        loop = asyncio.get_running_loop()

        try:
            while True:
                t_frame = time.monotonic()

                raw = await loop.run_in_executor(None, self._proc.stdout.read, BLOCK * 2)
                if not raw or len(raw) < BLOCK * 2:
                    log.warning("mic stream ended")
                    break
                data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                rms = float(np.sqrt(np.mean(data ** 2)))

                spec = np.abs(np.fft.rfft(data * window))
                bins = np.array([float(spec[m].max()) if m.any() else 0.0 for m in masks])

                # AGC normalization
                peak_now = max(float(bins.max()), 1e-6)
                agc_peak = max(peak_now, agc_peak * 0.996)
                fft16 = np.clip(bins / agc_peak, 0, 1)

                # Beat detection
                low = float(bins[:4].sum())
                energy_avg = energy_avg * 0.94 + low * 0.06
                beat = low > energy_avg * 1.7 and low > agc_peak * 0.3

                rms_norm = min(rms * 5.0, 1.0)

                # ---- Render effect to pixel array ----
                audio_data = AudioData(fft16, beat, rms_norm)
                try:
                    self.effect._render(audio_data)
                    pixels_f = self.effect.get_pixels()
                    pixels = np.clip(pixels_f, 0, 255).astype(np.uint8)
                except Exception as e:
                    log.error("Effect rendering failed: %s", e)
                    pixels = np.zeros((self.n_leds, 3), dtype=np.uint8)

                # ---- Send DRGB packet to WLED ----
                if wled_host and pixels is not None:
                    # DRGB protocol: byte 2 = DRGB, byte 1 = timeout (seconds)
                    pkt = bytearray([2, 2])  # protocol=DRGB, timeout=2s
                    pkt.extend(pixels.tobytes())
                    try:
                        sock.sendto(pkt, (wled_host, WLED_RT_PORT))
                    except OSError:
                        pass

                # ---- WiZ beat colors ----
                now = time.monotonic()
                if wiz_hosts and now - last_wiz >= wiz_period:
                    last_wiz = now
                    if beat:
                        color_i = (color_i + 1) % len(BEAT_COLORS)
                        r, g, b = BEAT_COLORS[color_i]
                        dim = 100
                    else:
                        r, g, b = BEAT_COLORS[color_i]
                        dim = max(10, int(15 + rms_norm * 75))
                    payload = json.dumps({"method": "setPilot",
                                          "params": {"state": True, "r": r, "g": g,
                                                     "b": b, "dimming": dim}}).encode()
                    for h in wiz_hosts:
                        try:
                            sock.sendto(payload, (h, WIZ_PORT))
                        except OSError:
                            pass

                # ---- Frame rate limiter ----
                elapsed = time.monotonic() - t_frame
                if elapsed < frame_period:
                    await asyncio.sleep(frame_period - elapsed)

        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("music loop crashed")
        finally:
            sock.close()
            self._kill_proc()
