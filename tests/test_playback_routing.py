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
from custom_components.dsppa_am8328.trace import Trace, short_url  # noqa: E402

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
        self.trace = Trace()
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
        # SD/USB is reported back as the file player.
        reported = {DLNA: 0xB0 | zone, 0x81: 0xD1}
        self.zones[zone].source = reported.get(source, source)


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

        async def stop(call) -> None:
            hass.states.async_set(call.data["entity_id"], "idle")

        async def resume(call) -> None:
            hass.states.async_set(
                call.data["entity_id"], "playing", {"media_content_id": URL}
            )

        hass.services.async_register("media_player", "media_stop", stop)
        hass.services.async_register("media_player", "media_play", resume)

        async def update_entity(call) -> None:
            """The fake players are always up to date."""

        hass.services.async_register("homeassistant", "update_entity", update_entity)

        self.entry = entry = SimpleNamespace(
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


def slow_amplifier(rig, delay: float) -> None:
    """Report volume changes only after a delay, like the real amplifier can."""

    async def set_volume(zone, level):
        def apply() -> None:
            rig.hub.zones[zone].volume = level

        asyncio.get_running_loop().call_later(delay, apply)

    rig.hub.async_set_volume = set_volume


def record_shown_volume(rig, *zones: int) -> dict[int, list[int]]:
    """Collect every level the rooms publish to Home Assistant."""
    shown: dict[int, list[int]] = {z: [] for z in zones}
    for zone in zones:
        room = rig.rooms[zone]

        def write(room=room, levels=shown[zone]) -> None:
            level = round(room.volume_level * 100)
            if not levels or levels[-1] != level:
                levels.append(level)

        room.async_write_ha_state = write
    return shown


async def poll_during(rig, commands) -> None:
    """Refresh from the amplifier continuously while the commands run."""
    task = asyncio.gather(*commands)
    await asyncio.sleep(0)  # let the commands start before the first reading
    while not task.done():
        rig.coordinator.async_set_updated_data(await rig.coordinator._async_update_data())
        await asyncio.sleep(0.03)
    await task
    rig.coordinator.async_set_updated_data(await rig.coordinator._async_update_data())


@scenario
async def test_old_readings_do_not_move_the_slider_back(rig):
    await rig.join(POOL, BAR, BBQ)
    set_volumes(rig, {POOL: 60, BAR: 30, BBQ: 20})
    slow_amplifier(rig, 0.3)
    shown = record_shown_volume(rig, POOL, BAR, BBQ)
    targets = {POOL: 78, BAR: 62, BBQ: 56}
    await poll_during(
        rig, [rig.rooms[z].async_set_volume_level(v / 100) for z, v in targets.items()]
    )
    # One move from the old level to the new one, and never back.
    assert shown == {POOL: [78], BAR: [30, 62], BBQ: [20, 56]}


@scenario
async def test_dragging_the_slider_never_shows_an_earlier_step(rig):
    set_volumes(rig, {POOL: 20})
    slow_amplifier(rig, 0.1)
    room = rig.rooms[POOL]
    requested = 20
    behind: list[tuple[int, int]] = []  # (shown, where the slider was put)

    def write() -> None:
        shown = round(room.volume_level * 100)
        if shown != requested:
            behind.append((shown, requested))

    room.async_write_ha_state = write

    async def move(wait: float, level: int) -> None:
        nonlocal requested
        await asyncio.sleep(wait)
        requested = level
        await room.async_set_volume_level(level / 100)

    steps = [30, 40, 50, 60, 70]
    await poll_during(rig, [move(0.05 * i, v) for i, v in enumerate(steps)])
    assert behind == []
    assert round(room.volume_level * 100) == rig.hub.zones[POOL].volume == 70


@scenario
async def test_unconfirmed_volume_shows_the_real_level(rig):
    set_volumes(rig, {POOL: 20})
    slow_amplifier(rig, 60)
    with pytest.raises(Exception, match="not confirmed"):
        await rig.rooms[POOL].async_set_volume_level(0.7)
    assert rig.rooms[POOL].volume_level == 0.2


@scenario
async def test_music_stopped_on_purpose_is_not_resumed(rig):
    await rig.play(POOL)
    await rig.join(POOL, BAR)
    await rig.rooms[POOL].async_media_stop()
    assert rig.heard(POOL) is None


@scenario
async def test_lead_room_leaves_and_hands_over(rig):
    """Music Assistant stops the lead room, then plays on a remaining one."""
    await rig.play(POOL)
    await rig.join(POOL, BAR)
    await rig.rooms[POOL].async_media_stop()
    await rig.rooms[POOL].async_unjoin_player()
    await rig.play(BAR, URL + "2")
    assert rig.heard(BAR) == URL + "2"
    assert rig.heard(POOL) is None


@scenario
async def test_sync_sets_the_group_to_the_sliders_level(rig):
    """Music Assistant sends scaled levels; all rooms take the slider's own."""
    await rig.join(POOL, BAR, BBQ)
    set_volumes(rig, {POOL: 60, BAR: 30, BBQ: 20, GYM: 50})
    slow_amplifier(rig, 0.3)
    rig.coordinator.volume.sync = True
    shown = record_shown_volume(rig, POOL, BAR, BBQ)
    # Turned down to 30, quietest room first: the hardest case for the slider.
    await poll_during(
        rig,
        [
            rig.rooms[z].async_set_volume_level(v / 100)
            for z, v in ((BBQ, 10), (BAR, 15), (POOL, 30))
        ],
    )
    assert volumes(rig, POOL, BAR, BBQ, GYM) == [30, 30, 30, 50]
    # Each room goes straight from its old level to the new one.
    assert shown == {POOL: [60, 30], BAR: [30], BBQ: [20, 30]}


@scenario
async def test_sync_follows_a_dragged_group_slider(rig):
    await rig.join(POOL, BAR)
    set_volumes(rig, {POOL: 80, BAR: 40})
    slow_amplifier(rig, 0.1)
    rig.coordinator.volume.sync = True
    shown = record_shown_volume(rig, POOL)

    async def move(wait: float, zone: int, level: int) -> None:
        await asyncio.sleep(wait)
        await rig.rooms[zone].async_set_volume_level(level / 100)

    moves = []
    for i, level in enumerate((70, 60, 50, 40)):
        moves += [move(0.1 * i, BAR, level // 2), move(0.1 * i + 0.01, POOL, level)]
    await poll_during(rig, moves)
    assert shown[POOL] == sorted(shown[POOL], reverse=True)
    assert volumes(rig, POOL, BAR) == [40, 40]


@scenario
async def test_sync_applies_one_rooms_change_to_the_group(rig):
    await rig.join(POOL, BAR)
    set_volumes(rig, {POOL: 60, BAR: 30, GYM: 50})
    rig.coordinator.volume.sync = True
    await rig.rooms[BAR].async_set_volume_level(0.4)
    assert volumes(rig, POOL, BAR, GYM) == [40, 40, 50]
    # Two quick presses both count.
    await asyncio.gather(
        rig.rooms[BAR].async_volume_up(), rig.rooms[BAR].async_volume_up()
    )
    assert volumes(rig, POOL, BAR, GYM) == [50, 50, 50]


@scenario
async def test_sync_switch_starts_off_and_is_remembered(rig):
    from homeassistant.core import State

    from custom_components.dsppa_am8328.switch import Am8328VolumeSync

    entry = SimpleNamespace(
        entry_id="e",
        title="ControlX",
        runtime_data=SimpleNamespace(coordinator=rig.coordinator, info=[]),
    )
    switch = Am8328VolumeSync(entry)
    switch.async_write_ha_state = lambda: None
    last = None

    async def last_state():
        return last

    switch.async_get_last_state = last_state
    await switch.async_added_to_hass()
    assert switch.is_on is False
    last = State("switch.sync_group_volume", "on")
    await switch.async_added_to_hass()
    assert switch.is_on is rig.coordinator.volume.sync is True
    await switch.async_turn_off()
    assert rig.coordinator.volume.sync is False


@scenario
async def test_stop_then_play_when_the_amplifier_refuses_inputs(rig):
    """Music Assistant stops a room before playing; that must never fail."""
    for zone in (BAR, POOL):
        rig.hub.zones[zone].power = True
        rig.hub.zones[zone].source = 0xB0 | zone
        rig.hub.refused |= {(zone, AUX2), (zone, 0x41)}
    rig.coordinator.async_set_updated_data(await rig.coordinator._async_update_data())
    await rig.rooms[POOL].async_media_stop()
    assert rig.hass.states.get(RENDERER).state == "idle"
    await rig.play(POOL)
    assert rig.heard(POOL) == URL


@scenario
async def test_commands_are_recorded_for_diagnostics(rig):
    await rig.play(POOL, "http://user:pw@ma.local/a.flac?token=1")
    events = rig.coordinator.trace.as_list()
    assert [e["event"] for e in events] == ["play_media start", "play_media end"]
    assert events[0]["arg1"] == "http://ma.local/a.flac"
    assert events[1]["result"] == "ok"


def test_short_url_keeps_other_values():
    assert short_url("media-source://x/y?z=1") == "media-source://x/y"
    assert short_url("folder|track") == "folder|track"
    assert short_url(None) is None


@scenario
async def test_leave_source_sdusb_is_recognised(rig):
    """Seen on the real amplifier: 0x81 is reported back as 0xD1."""
    rig.entry.options["leave_source"] = 0x81
    await rig.play(POOL)
    await rig.join(POOL, BAR)
    await rig.rooms[BAR].async_unjoin_player()
    assert rig.hub.zones[BAR].source == 0xD1  # not moved on to another input
    assert rig.heard(BAR) is None
    assert rig.heard(POOL) == URL


@scenario
async def test_unavailable_renderer_is_reported_before_switching_rooms(rig):
    await rig.play(POOL)
    rig.hass.states.async_set(RENDERER, "unavailable")
    rig.coordinator.recent_play.clear()
    before = copy.deepcopy(rig.hub.zones)
    with pytest.raises(Exception, match="is unavailable"):
        await rig.play(BAR, URL + "2")
    assert rig.hub.zones == before
