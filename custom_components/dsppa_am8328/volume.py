"""Zone volume: set, confirm, and optionally keep grouped rooms matched."""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import TYPE_CHECKING

from homeassistant.exceptions import HomeAssistantError

from .const import MAX_VOLUME
from .hub import Am8328Error

if TYPE_CHECKING:
    from . import Am8328Coordinator

# Waits before each read-back; the amplifier can report a change late.
SETTLE_DELAYS = (0.2, 0.5, 1.0)
# Music Assistant's group slider sends one command per room. Wait this long for
# the rest of them before choosing the level synced rooms share.
COLLECT_DELAY = 0.08
# Commands to different rooms this close together are one move of that slider.
SAME_MOVE_WINDOW = 0.5


class VolumeControl:
    """Sets zone volumes for one amplifier.

    A zone being changed has a target, which is what it shows until the
    amplifier confirms it. A poll can still read the old level just after a
    change, and showing that would make the slider jump back and forth.
    """

    def __init__(self, coordinator: Am8328Coordinator) -> None:
        self._coordinator = coordinator
        # Whether a change to one grouped room is applied to the whole group.
        self.sync = False
        self._targets: dict[int, int] = {}
        # The last level asked for per zone, and when.
        self._asked: dict[int, tuple[int, float]] = {}
        # Zones whose request is waiting for the rest of the group's commands.
        self._collecting: dict[int, int] = defaultdict(int)
        self._locks: dict[int, asyncio.Lock] = defaultdict(asyncio.Lock)

    def current(self, zone: int) -> int | None:
        """The level being set, else the one the amplifier reported."""
        state = self._coordinator.data.zones.get(zone)
        if state is None:
            return None
        return self._targets.get(zone, state.volume)

    async def async_step(self, zone: int, change: int) -> None:
        """Move a zone up or down from its latest requested level."""
        current = self.current(zone)
        if current is None:
            return
        if self._collecting[zone]:
            current = self._asked[zone][0]
        await self.async_set(zone, current + change)

    async def async_set(self, zone: int, level: int) -> None:
        """Set a zone, and with sync on every zone grouped with it."""
        zones = self._coordinator.data.zones
        if zone not in zones:
            return
        level = max(0, min(level, MAX_VOLUME))
        self._asked[zone] = (level, time.monotonic())
        members = [zone]
        if self.sync:
            members = [z for z in self._coordinator.group_of(zone) if z in zones]
        if len(members) > 1:
            self._collecting[zone] += 1
            try:
                await asyncio.sleep(COLLECT_DELAY)
            finally:
                self._collecting[zone] -= 1
            # Music Assistant scales each room to keep their balance; the
            # loudest one carries the level its group slider was put at.
            now = time.monotonic()
            level = max(
                asked
                for member, (asked, at) in self._asked.items()
                if member in members
                and (member == zone or now - at < SAME_MOVE_WINDOW)
            )
        self._targets.update(dict.fromkeys(members, level))
        self._coordinator.apply_optimistic()
        results = await asyncio.gather(*(self._async_drive(z) for z in members))
        self._coordinator.apply_optimistic()
        failed = [z for z, confirmed in zip(members, results) if not confirmed]
        if failed:
            raise HomeAssistantError(
                f"Volume was not confirmed for zones {failed}; requested {level}%"
            )

    async def _async_drive(self, zone: int) -> bool:
        """Bring the amplifier to the zone's target, following it if it moves.

        Only the latest target is sent, so a dragged slider is not replayed
        step by step. Returns False if the amplifier never confirmed it.
        """
        hub = self._coordinator.hub
        async with self._locks[zone]:
            level = None
            try:
                attempt = 0
                while (level := self._targets.get(zone)) is not None:
                    actual = None
                    try:
                        await hub.async_set_volume(zone, level)
                        await asyncio.sleep(SETTLE_DELAYS[attempt])
                        actual = (await hub.async_get_state()).get(zone)
                    except Am8328Error:
                        pass  # counts as a failed attempt
                    state = self._coordinator.data.zones.get(zone)
                    if actual is not None and state is not None:
                        state.volume = actual.volume
                    if self._targets.get(zone) != level:
                        attempt = 0
                        continue
                    if actual is not None and actual.volume == level:
                        return True
                    attempt += 1
                    if attempt == len(SETTLE_DELAYS):
                        return False
                return True  # another command already brought it here
            finally:
                # If cancelled, leave a newer target to the command that set it.
                if self._targets.get(zone) == level:
                    self._targets.pop(zone, None)
