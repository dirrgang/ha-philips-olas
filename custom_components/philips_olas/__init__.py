"""Philips Olas ceiling fans over Home Assistant RF transmitters and receivers."""

from __future__ import annotations

import logging

import probatio
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .codec import OlasDevice
from .const import (
    CONF_ADDRESS,
    CONF_CHECK_XOR,
    CONF_RECEIVER,
    CONF_SEQUENCE,
    CONF_TRANSMITTER,
    DOMAIN,
)
from .runtime import OlasRuntime, async_remove_store

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.BUTTON,
    Platform.EVENT,
    Platform.FAN,
    Platform.LIGHT,
    Platform.SELECT,
]

type OlasConfigEntry = ConfigEntry[OlasRuntime]


async def _async_migrate_address(hass: HomeAssistant, entry: OlasConfigEntry) -> None:
    """Move entity unique IDs and the device identifier to the configured address.

    Both start with the address (entity.py). Reconfigure can change it; afterwards the
    existing entities and device are kept instead of new ones being created.
    """
    address = f"{entry.data[CONF_ADDRESS]:06X}"

    @callback
    def migrate(entity: er.RegistryEntry) -> dict[str, str] | None:
        prefix, separator, key = entity.unique_id.partition("_")
        if not separator or prefix == address:
            return None
        return {"new_unique_id": f"{address}_{key}"}

    await er.async_migrate_entries(hass, entry.entry_id, migrate)
    devices = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if device.identifiers != {(DOMAIN, address)}:
            devices.async_update_device(device.id, new_identifiers={(DOMAIN, address)})


async def async_setup_entry(hass: HomeAssistant, entry: OlasConfigEntry) -> bool:
    await _async_migrate_address(hass, entry)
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


async def async_remove_entry(hass: HomeAssistant, entry: OlasConfigEntry) -> None:
    await async_remove_store(hass, entry.entry_id)
