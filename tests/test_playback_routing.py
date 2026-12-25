"""Playback routing against a simulated amplifier (needs Home Assistant).

Run with:  python3 -m pytest tests   (skipped when homeassistant is missing)
"""

from __future__ import annotations

import asyncio
import copy
import pathlib
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("homeassistant")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from homeassistant import config_entries  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.helpers import device_registry as dr  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from homeassistant.helpers import frame  # noqa: E402

from custom_components.dsppa_am8328 import Am8328Coordinator  # noqa: E402
from custom_components.dsppa_am8328.media_player import Am8328Zone  # noqa: E402
from custom_components.dsppa_am8328.protocol import ZoneState  # noqa: E402

RENDERER = "media_player.shared_renderer"
VLC = "media_player.vlc_telnet"
GYM, BBQ, PERGOLA, BAR, POOL = 1, 9, 10, 11, 12
ZONES = (GYM, BBQ, PERGOLA, BAR, POOL)
AUX1, AUX2, DLNA = 0x51, 0x52, 0xB1
URL = "http://ma.local/flow/1.flac"


class FakeHub:
    """An amplifier that starts with every room off and parked on AUX2."""

    def __init__(self) -> None:
        self.zones = {
            z: ZoneState(zone=z, source=AUX2, volume=50, power=False, treble=16, bass=16)
            for z in ZONES
        }
        self.lost_source_writes = 0
        self.refused: set[tuple[int, int]] = set()  # (zone, source)

    def set_now_playing_callback(self, callback) -> None:
        pass

    async def async_get_state(self):
        return copy.deepcopy(self.zones)

    async def async_get_zone_names(self):
        return {}

    async def async_get_source_aliases(self):
        return {0x81: "SD/USB", 0x41: "DVD", AUX1: "AUX1", AUX2: "AUX2"}

    async def async_get_folders(self):
        return {}

    async def async_get_play_state(self, zone):
        return 4

    async def async_get_text(self, zone):
        return ""

    async def async_set_volume(self, zone, level):
        self.zones[zone].volume = level

    async def async_set_power(self, zone, on):
        self.zones[zone].power = on

    async def async_set_source(self, zone, source):
        if self.lost_source_writes:
            self.lost_source_writes -= 1
            return
        if (zone, source) in self.refused:
            return
        # DLNA is reported back with the zone in the low nibble.
        self.zones[zone].source = 0xB0 | zone if source == DLNA else source


class Rig:
    async def start(self, config_dir) -> "Rig":
        self.hass = hass = HomeAssistant(str(config_dir))
        frame.async_setup(hass)
        # Only some Home Assistant versions have, and need, these.
        for registry in (dr, er):
            if hasattr(registry, "async_setup"):
                registry.async_setup(hass)
        await dr.async_load(hass)
        await er.async_load(hass)
        config_entries.current_entry.set(
            SimpleNamespace(
                entry_id="e",
                async_on_unload=lambda func: None,
                pref_disable_polling=False,
                state=None,
            )
        )
        self.hub = FakeHub()
        self.coordinator = Am8328Coordinator(hass, self.hub)
        self.coordinator.data = await self.coordinator._async_update_data()
        for player in (RENDERER, VLC):
            hass.states.async_set(player, "idle")

        async def play_media(call) -> None:
            hass.states.async_set(
                call.data["entity_id"], "playing",
                {"media_content_id": call.data["media_content_id"]},
            )

        async def pause(call) -> None:
            hass.states.async_set(call.data["entity_id"], "paused")

        hass.services.async_register("media_player", "play_media", play_media)
        hass.services.async_register("media_player", "media_pause", pause)

        async def update_entity(call) -> None:
            """The fake players are always up to date."""

        hass.services.async_register("homeassistant", "update_entity", update_entity)

        entry = SimpleNamespace(
            entry_id="e",
            title="ControlX",
            options={"dlna_entities": {str(z): RENDERER for z in ZONES}},
            runtime_data=SimpleNamespace(amp_device_id=None),
        )
        self.rooms = {}
        for zone in ZONES:
            room = Am8328Zone(self.coordinator, entry, zone)
            room.hass = hass
            room.entity_id = f"media_player.zone_{zone}"
            room.async_write_ha_state = lambda: None
            await room.async_added_to_hass()
            self.rooms[zone] = room
        return self

    async def play(self, zone: int, url: str = URL) -> None:
        await self.rooms[zone].async_play_media("music", url)
        await self.hass.async_block_till_done()

    async def join(self, leader: int, *zones: int) -> None:
        await self.rooms[leader].async_join_players(
            [self.rooms[z].entity_id for z in zones]
        )
        await self.hass.async_block_till_done()

    def playing(self, player: str) -> str | None:
        state = self.hass.states.get(player)
        return state.attributes.get("media_content_id") if state.state == "playing" else None

    def heard(self, zone: int) -> str | None:
        """What comes out of the room's speakers."""
        state = self.hub.zones[zone]
        if not state.power:
            return None
        if state.source & 0xF0 == 0xB0:
            return self.playing(RENDERER)
        return self.playing(VLC) if state.source == AUX1 else None


def scenario(test):
    def run(tmp_path):
        async def main():
            rig = await Rig().start(tmp_path)
            try:
                await test(rig)
            finally:
                await rig.hass.async_stop(force=True)

        asyncio.run(main())

    run.__name__ = test.__name__
    return run


@scenario
async def test_each_room_is_switched_to_dlna(rig):
    for zone in (BBQ, PERGOLA, BAR, POOL):
        rig.coordinator.recent_play.clear()
        await rig.play(zone, f"{URL}?{zone}")
        assert rig.hub.zones[zone].source == 0xB0 | zone
        assert rig.heard(zone) == f"{URL}?{zone}"


@scenario
async def test_lost_source_command_is_repeated(rig):
    rig.hub.lost_source_writes = 1
    await rig.play(POOL)
    assert rig.heard(POOL) == URL


@scenario
async def test_wrong_cached_source_does_not_skip_the_switch(rig):
    rig.coordinator.data.zones[POOL].source = 0xB0 | POOL  # amp is on AUX2
    await rig.play(POOL)
    assert rig.heard(POOL) == URL


@scenario
async def test_pool_leads_gym(rig):
    await rig.play(POOL)
    await rig.join(POOL, GYM)
    await rig.play(POOL, URL + "2")
    assert rig.heard(POOL) == rig.heard(GYM) == URL + "2"
    assert rig.hub.zones[GYM].source == AUX1


@scenario
async def test_gym_leads_dlna_rooms(rig):
    rooms = (BBQ, PERGOLA, BAR, POOL)
    await rig.play(GYM)
    await rig.join(GYM, *rooms)
    for url in (URL, URL + "2"):
        await rig.play(GYM, url)
        for zone in rooms:
            assert rig.hub.zones[zone].source == 0xB0 | zone
            assert rig.heard(zone) == url
        assert rig.hub.zones[GYM].source == AUX1
        assert rig.heard(GYM) == url
    await rig.rooms[GYM].async_media_pause()
    assert rig.hass.states.get(RENDERER).state == "paused"
    assert rig.hass.states.get(VLC).state == "paused"


@scenario
async def test_leaving_when_the_leave_source_is_refused(rig):
    await rig.play(POOL)
    await rig.join(POOL, BAR)
    assert rig.heard(BAR) == URL
    rig.hub.refused.add((BAR, AUX2))
    await rig.rooms[BAR].async_unjoin_player()
    assert rig.heard(BAR) is None
    assert rig.heard(POOL) == URL
    assert rig.coordinator.group_of(POOL) == [POOL]


@scenario
async def test_other_rooms_on_the_renderer_are_parked(rig):
    await rig.play(BAR)
    rig.coordinator.recent_play.clear()
    rig.hub.refused.add((BAR, AUX2))
    await rig.play(POOL, URL + "2")
    assert rig.heard(POOL) == URL + "2"
    assert rig.heard(BAR) is None


def set_volumes(rig, volumes: dict[int, int]) -> None:
    for zone, level in volumes.items():
        rig.hub.zones[zone].volume = level
        rig.coordinator.data.zones[zone].volume = level


def volumes(rig, *zones: int) -> list[int]:
    return [rig.hub.zones[z].volume for z in zones]


@scenario
async def test_group_slider_keeps_each_rooms_level(rig):
    """Music Assistant sends every grouped room its own level at once."""
    await rig.join(POOL, BAR, BBQ)
    set_volumes(rig, {POOL: 60, BAR: 30, BBQ: 20})
    await asyncio.gather(
        *(
            rig.rooms[zone].async_set_volume_level(level)
            for zone, level in ((POOL, 0.78), (BAR, 0.62), (BBQ, 0.56))
        )
    )
    assert volumes(rig, POOL, BAR, BBQ) == [78, 62, 56]


@scenario
async def test_room_volume_leaves_the_group_alone(rig):
    await rig.join(POOL, BAR, BBQ)
    set_volumes(rig, {POOL: 60, BAR: 30, BBQ: 20})
    await rig.rooms[BAR].async_set_volume_level(0.4)
    await rig.rooms[BBQ].async_volume_up()
    await rig.rooms[POOL].async_volume_down()
    assert volumes(rig, POOL, BAR, BBQ) == [55, 40, 25]
