"""Switch that keeps the volume of grouped rooms matched."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import Am8328ConfigEntry
from .entity import amplifier_device_info


async def async_setup_entry(
    hass: HomeAssistant,
    entry: Am8328ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the amplifier's switch."""
    async_add_entities([Am8328VolumeSync(entry)])


class Am8328VolumeSync(SwitchEntity, RestoreEntity):
    """On: changing one grouped room's volume sets the whole group to it."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "sync_group_volume"
    _attr_icon = "mdi:volume-equal"

    def __init__(self, entry: Am8328ConfigEntry) -> None:
        data = entry.runtime_data
        self._volume = data.coordinator.volume
        self._attr_unique_id = f"{entry.entry_id}_sync_group_volume"
        self._attr_device_info = amplifier_device_info(
            entry.entry_id, entry.title, data.info
        )

    async def async_added_to_hass(self) -> None:
        """Bring back the choice made before a restart."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            self._volume.sync = last.state == STATE_ON

    @property
    def is_on(self) -> bool:
        return self._volume.sync

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._volume.sync = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._volume.sync = False
        self.async_write_ha_state()
