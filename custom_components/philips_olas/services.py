"""Action to correct the assumed state without sending anything."""

from __future__ import annotations

from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_extract_entity_ids

from .const import DOMAIN
from .entity import percentage_to_speed
from .runtime import OlasRuntime

SERVICE_SET_ASSUMED_STATE = "set_assumed_state"
ATTR_IS_ON = "is_on"
ATTR_PERCENTAGE = "percentage"

SCHEMA = cv.make_entity_service_schema(
    {
        probatio.Optional(ATTR_IS_ON): cv.boolean,
        probatio.Optional(ATTR_PERCENTAGE): probatio.All(
            probatio.Coerce(int), probatio.Range(min=0, max=100)
        ),
    }
)


def _error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


def _target(hass: HomeAssistant, entity_id: str) -> tuple[OlasRuntime, str]:
    """The runtime of a fan or light entity of this integration, and its key."""
    entity = er.async_get(hass).async_get(entity_id)
    key = entity.unique_id.partition("_")[2] if entity is not None else ""
    if entity is None or entity.platform != DOMAIN or key not in ("fan", "light"):
        raise _error("unsupported_entity", entity_id=entity_id)
    entry = hass.config_entries.async_get_entry(entity.config_entry_id or "")
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        raise _error("not_loaded", entity_id=entity_id)
    runtime: OlasRuntime = entry.runtime_data
    return runtime, key


def _fan_values(is_on: bool | None, percentage: int | None) -> dict[str, Any]:
    if percentage is None:
        if is_on is None:
            raise _error("nothing_to_set")
        return {"fan_on": is_on}
    if is_on is not None and is_on != (percentage > 0):
        raise _error("conflicting_values")
    if percentage == 0:
        return {"fan_on": False}  # the last speed is kept while off, as after turn_off
    return {"fan_on": True, "fan_speed": percentage_to_speed(percentage)}


def _light_values(is_on: bool | None, percentage: int | None) -> dict[str, Any]:
    if percentage is not None:
        raise _error("percentage_for_light")
    if is_on is None:
        raise _error("nothing_to_set")
    return {"light_on": is_on}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    async def set_assumed_state(call: ServiceCall) -> None:
        is_on: bool | None = call.data.get(ATTR_IS_ON)
        percentage: int | None = call.data.get(ATTR_PERCENTAGE)
        # Validate every target before changing any, so a bad call changes nothing.
        changes = []
        for entity_id in sorted(await async_extract_entity_ids(call)):
            runtime, key = _target(hass, entity_id)
            values = (_fan_values if key == "fan" else _light_values)(is_on, percentage)
            changes.append((runtime, values))
        for runtime, values in changes:
            runtime.async_set_assumed(**values)

    hass.services.async_register(
        DOMAIN, SERVICE_SET_ASSUMED_STATE, set_assumed_state, schema=SCHEMA
    )
