"""Action event: stateless actions sent from Home Assistant or heard from the remote."""

from __future__ import annotations

from homeassistant.components.event import EventDeviceClass, EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import OlasConfigEntry
from .codec import ACTION_FOR_FUNCTION, ACTIONS
from .entity import OlasEntity

# Same event types as the ESPHome component. A request is not proof of delivery, and an
# event is not evidence of an active mode or timer.
EVENT_TYPES = [f"{key}_{kind}" for key in ACTIONS for kind in ("requested", "received")]

# Events are pushed by the runtime; the platform has no actions or updates.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OlasConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([OlasActionEvent(entry.runtime_data, entry.title, "action")])


class OlasActionEvent(OlasEntity, EventEntity):
    _attr_translation_key = "action"
    # Presses on the remote; the entity also reports what Home Assistant sent.
    _attr_device_class = EventDeviceClass.BUTTON
    _attr_event_types = EVENT_TYPES
    _attr_assumed_state = False

    @callback
    def _on_function(self, function: int, received: bool) -> None:
        if (key := ACTION_FOR_FUNCTION.get(function)) is None:
            return
        self._trigger_event(f"{key}_{'received' if received else 'requested'}")
        self.async_write_ha_state()
