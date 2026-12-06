"""Philips Olas ceiling fans over Home Assistant RF transmitters and receivers."""

from __future__ import annotations

import logging

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er

from .codec import OlasDevice
from .const import CONF_ADDRESS, CONF_CHECK_XOR, CONF_RECEIVER, CONF_SEQUENCE, CONF_TRANSMITTER
from .runtime import OlasRuntime

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BUTTON,
    Platform.EVENT,
    Platform.FAN,
    Platform.LIGHT,
    Platform.SELECT,
]

type OlasConfigEntry = ConfigEntry[OlasRuntime]


async def async_setup_entry(hass: HomeAssistant, entry: OlasConfigEntry) -> bool:
    registry = er.async_get(hass)
    try:
        transmitter = er.async_validate_entity_id(registry, entry.data[CONF_TRANSMITTER])
    except probatio.Invalid as err:
        raise ConfigEntryNotReady(f"RF transmitter not found: {err}") from err
    receiver = None
    if entry.data.get(CONF_RECEIVER):
        try:
            receiver = er.async_validate_entity_id(registry, entry.data[CONF_RECEIVER])
        except probatio.Invalid:
            _LOGGER.warning(
                "RF receiver of %s not found; remote presses are not followed", entry.title
            )

    runtime = OlasRuntime(
        hass,
        entry.entry_id,
        entry.title,
        OlasDevice(
            entry.data[CONF_ADDRESS],
            entry.data[CONF_CHECK_XOR],
            entry.data.get(CONF_SEQUENCE, 1),
        ),
        transmitter,
        receiver,
    )
    await runtime.async_start()
    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OlasConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded
