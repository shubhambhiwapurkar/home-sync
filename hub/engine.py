"""The brain. Sources push Events onto a queue; the engine matches them against
config 'rules' and drives the LightController.

An Event is a normalized fact about one source, e.g.:
    Event(source="pc_agent", state="paused", title="Interstellar")
    Event(source="ps5",      state="on",     app="Netflix")

Rules are matched top-to-bottom; the first match whose conditions all hold wins.
A rule condition is a subset of event fields that must be equal.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

log = logging.getLogger("engine")


@dataclass
class Event:
    source: str
    state: str                       # playing | paused | stopped | on | off | idle
    title: str | None = None
    app: str | None = None
    extra: dict = field(default_factory=dict)

    def as_match_fields(self) -> dict:
        d = {"source": self.source, "state": self.state}
        if self.app is not None:
            d["app"] = self.app
        return d


class Engine:
    def __init__(self, controller, scenes: dict, rules: list, options: dict,
                 on_event=None, choreo_player=None):
        self.controller = controller
        self.on_event = on_event          # optional callback(event, action) for the UI log
        self.choreo_player = choreo_player
        self.scenes = {k: v for k, v in scenes.items() if not k.startswith("_")}
        self.rules = [r for r in rules if isinstance(r, dict) and "when" in r]
        self.options = options            # live ref — UI fade sliders mutate this
        self.snapshot_states = set(options.get("snapshot_on", ["playing"]))
        self.queue: asyncio.Queue[Event] = asyncio.Queue()
        self.paused = False              # True while music mode owns the lights
        self._last_scene: str | None = None
        self._snapshot_taken = False

    def emit(self, event: Event) -> None:
        """Called by sources (thread-safe enough for our single-loop use)."""
        self.queue.put_nowait(event)

    def _match(self, event: Event) -> str | None:
        fields = event.as_match_fields()
        for rule in self.rules:
            cond = {k: v for k, v in rule["when"].items() if not k.startswith("_")}
            if all(fields.get(k) == v for k, v in cond.items()):
                return rule["do"]
        return None

    async def run(self) -> None:
        log.info("engine running: %d rules, %d scenes", len(self.rules), len(self.scenes))
        while True:
            event = await self.queue.get()
            try:
                await self._handle(event)
            except Exception:
                log.exception("error handling event %s", event)

    async def _handle(self, event: Event) -> None:
        action = self._match(event)
        log.info("event %-8s from %-9s title=%s -> %s%s",
                 event.state, event.source, event.title, action or "(no rule)",
                 " [PAUSED]" if self.paused else "")
        if self.on_event:
            try:
                self.on_event(event, action)
            except Exception:
                log.exception("on_event callback failed")
        if self.paused:
            return  # music mode owns the lights — don't apply any rules
        if action is None:
            return

        # A rule's "do" may be one action or an ordered list. Actions:
        #   "restore" | "choreo:<name>" | a scene name
        actions = action if isinstance(action, list) else [action]
        for act in actions:
            if act == "restore":
                await self.controller.restore(self._fade_for("restore"))
                self._snapshot_taken = False
                self._last_scene = None
                continue

            if act.startswith("choreo:"):
                if self.choreo_player:
                    await self.choreo_player.play(act[7:])
                else:
                    log.warning("no choreo player configured for '%s'", act)
                continue

            scene = self.scenes.get(act)
            if scene is None:
                log.warning("rule points at unknown scene '%s'", act)
                continue

            # Avoid re-applying the same scene on repeated identical events.
            if act == self._last_scene:
                continue

            # Before the FIRST scene of a session, snapshot the room so a later
            # 'restore' puts it back exactly (works for movie, TV app, and PS5).
            if not self._snapshot_taken:
                await self.controller.take_snapshot()
                self._snapshot_taken = True

            await self.controller.apply_scene(scene, self._fade_for(act))
            self._last_scene = act

    def _fade_for(self, action: str) -> float:
        """Brightening actions use fade-in, dimming ones fade-out (UI sliders)."""
        if action in ("lights_up", "restore", "bright"):
            return float(self.options.get("fade_in_s", 1.0))
        return float(self.options.get("fade_out_s", 2.0))
