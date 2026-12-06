"""Diagnostics download: RF entities, availability, estimate and counters.

The address and the check value are enough to control the fan from any transmitter in
range, so they are redacted. Entity unique IDs, device identifiers and the entry's unique
ID contain the address and are left out; frames and raw timings are never collected.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from . import OlasConfigEntry
from .const import CONF_ADDRESS, CONF_CHECK_XOR

TO_REDACT = {CONF_ADDRESS, CONF_CHECK_XOR}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: OlasConfigEntry
) -> dict[str, Any]:
    diagnostics: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "version": entry.version,
            "state": entry.state.value,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
        },
    }
    if entry.state is not ConfigEntryState.LOADED:
        return diagnostics
    runtime = entry.runtime_data

    def rf_state(entity_id: str | None) -> str | None:
        state = hass.states.get(entity_id) if entity_id else None
        return state.state if state else None

    diagnostics["runtime"] = {
        "transmitter": {"entity_id": runtime.transmitter, "state": rf_state(runtime.transmitter)},
        "receiver": {
            "entity_id": runtime.receiver,
            "state": rf_state(runtime.receiver),
            "subscribed": runtime.receiver_subscribed,
        },
        "available": runtime.available,
        "sequence": runtime.device.sequence,
        "estimate": asdict(runtime.device.estimate),
        "counts": dict(sorted(runtime.counts.items())),
    }
    return diagnostics
