"""Setup, unload and removal of a config entry. Synthetic IDs only."""

from __future__ import annotations

from typing import Any

from conftest import Fan
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry, entity_registry

from custom_components.philips_olas.const import DOMAIN


async def test_removal_deletes_entities_device_and_stored_data(
    hass: HomeAssistant, fan: Fan, hass_storage: dict[str, Any]
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    key = f"{DOMAIN}.{entry.entry_id}"
    await hass.config_entries.async_unload(entry.entry_id)
    assert key in hass_storage  # saved on unload

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage
    assert not entity_registry.async_entries_for_config_entry(
        entity_registry.async_get(hass), entry.entry_id
    )
    assert not device_registry.async_entries_for_config_entry(
        device_registry.async_get(hass), entry.entry_id
    )
