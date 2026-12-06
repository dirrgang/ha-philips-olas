"""Setup, unload and removal of a config entry. Synthetic IDs only."""

from __future__ import annotations

import logging
from typing import Any

import pytest
from conftest import Fan
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry, entity_registry

from custom_components.philips_olas import codec, runtime
from custom_components.philips_olas.const import DOMAIN

LOGGER = "custom_components.philips_olas"


def _messages(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith(LOGGER) and record.levelno == level
    ]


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


async def test_missing_transmitter_retries_setup(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    entity_registry.async_get(hass).async_remove(fan.tx.entity_id)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_missing_receiver_is_reported_and_setup_continues(
    hass: HomeAssistant, fan: Fan, caplog: pytest.LogCaptureFixture
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    entity_registry.async_get(hass).async_remove(fan.rx.entity_id)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.receiver is None
    assert _messages(caplog, logging.WARNING) == [
        "RF receiver of Test fan not found; remote presses are not followed"
    ]


async def test_failed_platform_unload_keeps_the_runtime(
    hass: HomeAssistant, fan: Fan, monkeypatch: pytest.MonkeyPatch
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)

    async def refuse(*args: Any) -> bool:
        return False

    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", refuse)
    assert not await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.FAILED_UNLOAD


async def test_unavailable_rf_entities_are_logged_once_each_way(
    hass: HomeAssistant, fan: Fan, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)
    for entity in (fan.tx, fan.rx, fan.tx):  # the second outage of the transmitter too
        entity._attr_available = False
        entity.async_write_ha_state()
        entity.async_write_ha_state()  # still unavailable: no second line
        await hass.async_block_till_done()
        entity._attr_available = True
        entity.async_write_ha_state()
        await hass.async_block_till_done()
    tx, rx = fan.tx.entity_id, fan.rx.entity_id
    assert _messages(caplog, logging.INFO) == [
        f"Test fan: {tx} is unavailable; the fan cannot be controlled",
        f"Test fan: {tx} is available again",
        f"Test fan: {rx} is unavailable; presses on the remote are not followed",
        f"Test fan: {rx} is available again",
        f"Test fan: {tx} is unavailable; the fan cannot be controlled",
        f"Test fan: {tx} is available again",
    ]
    assert hass.states.get(fan.entity_ids["fan"]).state != "unavailable"


async def test_receiver_not_ready_is_retried(
    hass: HomeAssistant, fan: Fan, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A receiver entity that exists but refuses subscriptions is subscribed later."""
    [entry] = hass.config_entries.async_entries(DOMAIN)

    def refuse(*args: Any) -> None:
        raise HomeAssistantError("not ready")

    subscribe = runtime.async_subscribe_receiver
    monkeypatch.setattr(runtime, "async_subscribe_receiver", refuse)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    fan.rx.press(codec.LIGHT_ON, 0)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "off"

    monkeypatch.setattr(runtime, "async_subscribe_receiver", subscribe)
    # The gateway reconnects: the receiver becomes available again and is subscribed.
    for available in (False, True):
        fan.rx._attr_available = available
        fan.rx.async_write_ha_state()
        await hass.async_block_till_done()
    fan.rx.press(codec.LIGHT_ON, 0)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
