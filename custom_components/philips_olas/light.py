"""Light: on and off only; brightness is not implemented."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ColorMode, LightEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OlasConfigEntry
from .codec import LIGHT_OFF, LIGHT_ON
from .entity import OlasEntity

# Sends are serialised by the runtime anyway; one at a time per platform.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OlasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OlasLight(entry.runtime_data, entry.title, "light")])


class OlasLight(OlasEntity, LightEntity):
    _attr_translation_key = "light"
    _attr_color_mode = ColorMode.ONOFF
    _attr_supported_color_modes = {ColorMode.ONOFF}

    @property
    def is_on(self) -> bool:
        return self.runtime.device.estimate.light_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._send(LIGHT_ON)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(LIGHT_OFF)
