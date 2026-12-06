"""Buttons for stateless actions: direction, sleep and timers."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OlasConfigEntry
from .codec import ACTIONS
from .entity import OlasEntity
from .runtime import OlasRuntime

# Sends are serialised by the runtime anyway; one at a time per platform.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OlasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(
        OlasActionButton(entry.runtime_data, entry.title, key, function)
        for key, function in ACTIONS.items()
    )


class OlasActionButton(OlasEntity, ButtonEntity):
    # The fan reports neither direction nor timers, so these have no state.
    _attr_assumed_state = False

    def __init__(self, runtime: OlasRuntime, title: str, key: str, function: int) -> None:
        super().__init__(runtime, title, key)
        self._attr_translation_key = key
        # Timers are rarely used from Home Assistant; enable them when needed.
        self._attr_entity_registry_enabled_default = not key.startswith("timer_")
        self._function = function

    async def async_press(self) -> None:
        await self._send(self._function)
