#!/usr/bin/env python3
"""LOUD visible test of the actual driver classes, with full logging.
Cycles all lights through obvious states so you can SEE them change.
Restores original state at the end."""
import asyncio
import json
import logging
import os

logging.basicConfig(level=logging.DEBUG,
                    format="%(asctime)s %(levelname)-7s %(name)-8s %(message)s",
                    datefmt="%H:%M:%S")

from hub.lights import LightController

HERE = os.path.dirname(__file__)


async def main():
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    c = LightController(cfg["lights"])

    print("\n>>> SNAPSHOT current state")
    await c.take_snapshot()
    original = dict(c._snapshot)
    print("    ", original)

    steps = [
        ("ALL RED bright", {
            "wled_tv": {"on": True, "bri": 255, "fx": 0, "col": [255, 0, 0]},
            "wiz_a": {"state": True, "dimming": 100, "r": 255, "g": 0, "b": 0},
            "wiz_b": {"state": True, "dimming": 100, "r": 255, "g": 0, "b": 0},
        }),
        ("ALL GREEN bright", {
            "wled_tv": {"on": True, "bri": 255, "fx": 0, "col": [0, 255, 0]},
            "wiz_a": {"state": True, "dimming": 100, "r": 0, "g": 255, "b": 0},
            "wiz_b": {"state": True, "dimming": 100, "r": 0, "g": 255, "b": 0},
        }),
        ("ALL BLUE bright", {
            "wled_tv": {"on": True, "bri": 255, "fx": 0, "col": [0, 0, 255]},
            "wiz_a": {"state": True, "dimming": 100, "r": 0, "g": 0, "b": 255},
            "wiz_b": {"state": True, "dimming": 100, "r": 0, "g": 0, "b": 255},
        }),
        ("WiZ OFF, WLED dim", {
            "wled_tv": {"on": True, "bri": 20, "fx": 0, "col": [255, 255, 255]},
            "wiz_a": {"state": False},
            "wiz_b": {"state": False},
        }),
    ]

    for label, scene in steps:
        print(f"\n>>> {label}  (watch the lights for 4s)")
        await c.apply_scene(scene)
        await asyncio.sleep(4)

    print("\n>>> RESTORE original")
    c._snapshot = original
    await c.restore()
    print("done.")


if __name__ == "__main__":
    asyncio.run(main())
