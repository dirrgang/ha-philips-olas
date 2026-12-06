"""White preset: three discrete tones."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OlasConfigEntry
from .codec import WHITE_PRESETS
from .const import WHITE_PRESET_OPTIONS
from .entity import OlasEntity

# Sends are serialised by the runtime anyway; one at a time per platform.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OlasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OlasWhitePreset(entry.runtime_data, entry.title, "white_preset")])


class OlasWhitePreset(OlasEntity, SelectEntity):
    _attr_translation_key = "white_preset"
    _attr_options = WHITE_PRESET_OPTIONS

    @property
    def current_option(self) -> str | None:
        preset = self.runtime.device.estimate.white_preset
        return None if preset is None else WHITE_PRESET_OPTIONS[preset]

    async def async_select_option(self, option: str) -> None:
        await self._send(WHITE_PRESETS[WHITE_PRESET_OPTIONS.index(option)])
