#!/usr/bin/env python3
"""home-sync hub — runs on the OnePlus 6.

Reads config.json, starts the enabled sources, and drives the lights.

    python3 main.py                 # run the hub
    python3 main.py --config x.json # custom config path
    python3 main.py --test-scene lights_up   # apply one scene and exit
    python3 main.py --list          # show discovered lights + scenes and exit
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys

from hub.choreo import ChoreoPlayer
from hub.engine import Engine
from hub.music import MusicMode
from hub.lights import LightController
from hub.monitor import DeviceMonitor
from hub.sources import lgtv, pcagent, ps5
from hub.webui import Api, serve

SOURCE_RUNNERS = {"pc_agent": pcagent.run, "lgtv": lgtv.run, "ps5": ps5.run}


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)-10s %(message)s",
        datefmt="%H:%M:%S",
    )


def validate_config(cfg: dict) -> None:
    """Warn loudly about config mistakes instead of failing mysteriously later."""
    logm = logging.getLogger("config")
    lights = {k for k in cfg.get("lights", {}) if not k.startswith("_")}
    scenes = cfg.get("scenes", {})
    choreos = {k for k in cfg.get("choreos", {}) if not k.startswith("_")}
    for sname, scene in scenes.items():
        if sname.startswith("_"):
            continue
        for lname in scene:
            if not lname.startswith("_") and lname not in lights:
                logm.warning("scene '%s' references unknown light '%s'", sname, lname)
    for rule in cfg.get("rules", []):
        actions = rule.get("do")
        actions = actions if isinstance(actions, list) else [actions]
        for act in actions:
            if act == "restore":
                continue
            if isinstance(act, str) and act.startswith("choreo:"):
                if act[7:] not in choreos:
                    logm.warning("rule references unknown choreography '%s'", act)
            elif act not in scenes:
                logm.warning("rule references unknown scene '%s'", act)


async def _supervise(name: str, runner, engine, scfg: dict) -> None:
    """Keep a source alive: log crashes and restart with backoff instead of
    letting one bad source take the whole hub down."""
    logm = logging.getLogger("supervisor")
    backoff = 5
    while True:
        try:
            await runner(engine, scfg)
            logm.warning("source %s exited cleanly; restarting in %ds", name, backoff)
        except asyncio.CancelledError:
            raise
        except Exception:
            logm.exception("source %s crashed; restarting in %ds", name, backoff)
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 120)


async def run_hub(cfg: dict, cfg_path: str | None = None) -> None:
    validate_config(cfg)
    controller = LightController(cfg["lights"])
    monitor = DeviceMonitor(cfg, controller)
    music = MusicMode(cfg, controller)
    monitor.music = music
    base_dir = os.path.dirname(os.path.abspath(cfg_path)) if cfg_path \
        else os.path.dirname(os.path.abspath(__file__))
    choreo = ChoreoPlayer(cfg, controller, base_dir)
    engine = Engine(controller, cfg["scenes"], cfg["rules"], cfg.get("options", {}),
                    on_event=monitor.record_event, choreo_player=choreo)
    music.engine = engine  # so music mode can pause/resume the home-theatre engine

    tasks = [asyncio.create_task(engine.run(), name="engine"),
             asyncio.create_task(monitor.run(), name="monitor")]

    webui_cfg = cfg.get("webui", {})
    if webui_cfg.get("enabled", True):
        api = Api(monitor, controller, cfg["scenes"], asyncio.get_running_loop(),
                  cfg=cfg, cfg_path=cfg_path)
        serve(api, int(webui_cfg.get("port", 8800)))
    for name, scfg in cfg.get("sources", {}).items():
        if name.startswith("_") or not scfg.get("enabled"):
            continue
        runner = SOURCE_RUNNERS.get(name)
        if not runner:
            logging.getLogger("main").warning("no runner for source '%s'", name)
            continue
        tasks.append(asyncio.create_task(_supervise(name, runner, engine, scfg),
                                         name=f"src:{name}"))

    logging.getLogger("main").info(
        "hub up: %d light(s), sources=%s",
        len(controller.lights),
        [t.get_name() for t in tasks if t.get_name().startswith("src:")] or "NONE (edit config)",
    )
    await asyncio.gather(*tasks)


async def test_scene(cfg: dict, scene_name: str) -> None:
    controller = LightController(cfg["lights"])
    scene = cfg["scenes"].get(scene_name)
    if not scene:
        print(f"no such scene: {scene_name}. Available: {list(cfg['scenes'])}")
        return
    print(f"applying scene '{scene_name}' ...")
    await controller.apply_scene(scene)
    print("done.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "config.json"))
    ap.add_argument("--test-scene")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    cfg = load_config(args.config)
    setup_logging(cfg.get("options", {}).get("log_level", "INFO"))

    if args.list:
        print("lights:", list(k for k in cfg["lights"] if not k.startswith("_")))
        print("scenes:", list(k for k in cfg["scenes"] if not k.startswith("_")))
        print("sources enabled:",
              [k for k, v in cfg.get("sources", {}).items()
               if isinstance(v, dict) and v.get("enabled")])
        return

    if args.test_scene:
        asyncio.run(test_scene(cfg, args.test_scene))
        return

    try:
        asyncio.run(run_hub(cfg, cfg_path=args.config))
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    sys.exit(main())
