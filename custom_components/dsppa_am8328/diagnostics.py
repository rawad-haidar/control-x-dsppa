"""Diagnostics download: settings, room states and recent events."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from . import Am8328ConfigEntry, linked_players
from .const import DOMAIN
from .trace import short_url


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: Am8328ConfigEntry
) -> dict[str, Any]:
    """Collect what is needed to see why a room is silent."""
    coordinator = entry.runtime_data.coordinator
    snapshot = coordinator.data
    players = {}
    for entity_id in linked_players(entry):
        state = hass.states.get(entity_id)
        players[entity_id] = state and {
            "state": state.state,
            "media": short_url(state.attributes.get("media_content_id")),
            "supported_features": state.attributes.get("supported_features"),
        }
    integration = await async_get_integration(hass, DOMAIN)
    return {
        "version": str(integration.version),
        "options": dict(entry.options),
        "zones": [
            {
                **asdict(state),
                "source_hex": f"{state.source:#04x}",
                "name": snapshot.names.get(zone),
                "entity": coordinator.zone_entities.get(zone),
            }
            for zone, state in sorted(snapshot.zones.items())
        ],
        "sources": {f"{value:#04x}": name for value, name in snapshot.aliases.items()},
        "groups": {str(leader): members for leader, members in coordinator.groups.items()},
        "parked": sorted(coordinator.parked),
        "linked_players": players,
        "events": coordinator.trace.as_list(),
    }
