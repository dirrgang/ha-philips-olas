"""Diagnostics download: useful content, no address, check value, frames or timings."""

from __future__ import annotations

import json
import re

import pytest
from conftest import CHECK_XOR, FAN_ID, Fan
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import DOMAIN
from custom_components.philips_olas.diagnostics import async_get_config_entry_diagnostics


async def test_diagnostics_report_counts_and_redact_the_remote(
    hass: HomeAssistant, fan: Fan
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    fan.tx.fail = True
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "light", "turn_off", {"entity_id": fan.entity_ids["light"]}, blocking=True
        )
    fan.rx.press(codec.LIGHT_OFF, 2)  # 4 complete copies: 1 accepted, 3 duplicates
    fan.rx.press(codec.LIGHT_ON, 1, fan_id=0x654321)
    fan.rx.press(codec.LIGHT_ON, 1, check_xor=CHECK_XOR ^ 0x01)
    await hass.async_block_till_done()

    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["data"]["address"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["check_xor"] == "**REDACTED**"
    runtime = diagnostics["runtime"]
    assert runtime["transmitter"]["entity_id"] == fan.tx.entity_id
    assert runtime["receiver"] | {"state": None} == {
        "entity_id": fan.rx.entity_id,
        "state": None,
        "subscribed": True,
    }
    assert runtime["available"] is True
    assert runtime["estimate"]["light_on"] is False
    assert runtime["counts"] == {
        "batches": 3,
        "frame accepted": 1,
        "frame duplicate": 3,
        "frame other remote": 4,
        "frame wrong check value": 4,
        "send_failed": 1,
        "sent": 1,
    }

    dump = json.dumps(diagnostics)
    for pattern in (
        f"{FAN_ID:06x}",
        rf"\b{FAN_ID}\b",
        rf"\b(0x)?{CHECK_XOR:02x}\b",
        rf"\b{CHECK_XOR}\b",
        "7400",
    ):
        assert not re.search(pattern, dump, re.IGNORECASE), pattern


async def test_diagnostics_of_an_entry_that_is_not_loaded(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    await hass.config_entries.async_unload(entry.entry_id)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["state"] == "not_loaded"
    assert "runtime" not in diagnostics
