#!/usr/bin/env python3
"""End-to-end self-test against the REAL lights. Non-destructive: it snapshots
current state at the start and restores it at the end.

Simulates the exact event sequence of watching a movie:
    playing -> (room goes dark)  -> paused (lights up) -> playing (dark) -> stopped (restore)
"""
import asyncio
import json
import os

from hub.engine import Engine, Event
from hub.lights import LightController

HERE = os.path.dirname(__file__)


async def main():
    cfg = json.load(open(os.path.join(HERE, "config.json"), encoding="utf-8"))
    controller = LightController(cfg["lights"])
    engine = Engine(controller, cfg["scenes"], cfg["rules"], cfg.get("options", {}))

    print("== saving your current light state so we can put it back ==")
    await controller.take_snapshot()
    original = dict(controller._snapshot)
    print("   snapshot:", json.dumps(original, indent=None))

    runner = asyncio.create_task(engine.run())

    async def fire(ev, wait):
        print(f"\n>> EVENT: {ev.source} / {ev.state}")
        engine.emit(ev)
        await asyncio.sleep(wait)

    # This mirrors the pc_agent snapshot: engine takes its OWN snapshot on the
    # first 'playing'. We already saved ours above for a guaranteed restore.
    await fire(Event("pc_agent", "playing", title="Test Movie"), 3)
    await fire(Event("pc_agent", "paused",  title="Test Movie"), 3)
    await fire(Event("pc_agent", "playing", title="Test Movie"), 3)
    await fire(Event("pc_agent", "stopped", title="Test Movie"), 3)

    runner.cancel()

    print("\n== forcing restore to YOUR original state ==")
    controller._snapshot = original
    await controller.restore()
    print("done. lights should look exactly as before.")


if __name__ == "__main__":
    asyncio.run(main())
