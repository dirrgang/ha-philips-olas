"""Base entity: one device per fan, state from the shared estimate."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .runtime import OlasRuntime


class OlasEntity(Entity):
    """Olas sends no feedback: every state is what was last sent or heard."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_assumed_state = True

    def __init__(self, runtime: OlasRuntime, title: str, key: str) -> None:
        self.runtime = runtime
        address = f"{runtime.device.address:06X}"
        self._attr_unique_id = f"{address}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, address)},
            name=title,
            manufacturer="Philips",
            model="Olas ceiling fan",
        )

    @property
    def available(self) -> bool:
        return self.runtime.available

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.runtime.add_listener(self._on_function))
        self.async_on_remove(
            self.runtime.add_availability_listener(self.async_write_ha_state)
        )

    @callback
    def _on_function(self, function: int, received: bool) -> None:
        self.async_write_ha_state()

    async def _send(self, function: int) -> None:
        # Raises HomeAssistantError when the transmitter is missing or refuses; then
        # neither the sequence nor the estimate changes.
        await self.runtime.async_send(function)
