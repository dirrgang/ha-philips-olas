"""Fan: six speeds and off."""

from __future__ import annotations

from typing import Any

from homeassistant.components.fan import FanEntity, FanEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util.percentage import ranged_value_to_percentage

from . import OlasConfigEntry
from .codec import SPEED_COUNT, SPEED_FUNCTIONS
from .entity import SPEED_RANGE, OlasEntity, percentage_to_speed

# Sends are serialised by the runtime anyway; one at a time per platform.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OlasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OlasFan(entry.runtime_data, entry.title, "fan")])


class OlasFan(OlasEntity, FanEntity):
    _attr_name = None
    _attr_speed_count = SPEED_COUNT
    _attr_supported_features = (
        FanEntityFeature.SET_SPEED | FanEntityFeature.TURN_ON | FanEntityFeature.TURN_OFF
    )

    @property
    def is_on(self) -> bool:
        return self.runtime.device.estimate.fan_on

    @property
    def percentage(self) -> int:
        estimate = self.runtime.device.estimate
        if not estimate.fan_on:
            return 0
        return ranged_value_to_percentage(SPEED_RANGE, estimate.fan_speed)

    async def async_set_percentage(self, percentage: int) -> None:
        if percentage == 0:
            await self.async_turn_off()
            return
        await self._send(SPEED_FUNCTIONS[percentage_to_speed(percentage)])

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        if percentage is not None:
            await self.async_set_percentage(percentage)
            return
        await self._send(SPEED_FUNCTIONS[self.runtime.device.estimate.fan_speed])

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._send(SPEED_FUNCTIONS[0])
