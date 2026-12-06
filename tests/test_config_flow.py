"""Config flow edge cases: missing RF entities, learning failures, invalid input.

Synthetic IDs only. With test_integration.py and test_reconfigure.py these cover every
branch of config_flow.py (quality scale rule config-flow-test-coverage).
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from conftest import CHECK_XOR, FAN_ID, Fan, StubReceiver, StubTransmitter
from homeassistant.config_entries import SOURCE_RECONFIGURE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError

from custom_components.philips_olas import codec, config_flow
from custom_components.philips_olas.const import DOMAIN

NEW_ID = 0xABCDEF  # synthetic second remote


def _raise(*args: Any) -> list[str]:
    raise HomeAssistantError("radio_frequency is not loaded")


async def _start(hass: HomeAssistant) -> dict[str, Any]:
    return dict(await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}))


async def _configure(hass: HomeAssistant, flow: dict[str, Any], data: Any = None) -> Any:
    return await hass.config_entries.flow.async_configure(flow["flow_id"], data)


async def test_aborts_without_radio_frequency(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_flow, "async_get_transmitters", _raise)
    flow = await _start(hass)
    assert (flow["type"], flow["reason"]) == (FlowResultType.ABORT, "no_transmitters")


async def test_aborts_without_compatible_transmitter(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_flow, "async_get_transmitters", lambda *args: [])
    flow = await _start(hass)
    assert (flow["type"], flow["reason"]) == (FlowResultType.ABORT, "no_compatible_transmitters")
    assert flow["description_placeholders"] == {"frequency": "434 MHz"}


async def test_reconfigure_aborts_without_compatible_transmitter(
    hass: HomeAssistant, fan: Fan, monkeypatch: pytest.MonkeyPatch
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    monkeypatch.setattr(config_flow, "async_get_transmitters", lambda *args: [])
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    flow = await _configure(hass, flow, {"next_step_id": "reconfigure_rf"})
    assert (flow["type"], flow["reason"]) == (FlowResultType.ABORT, "no_compatible_transmitters")


async def test_without_receivers_goes_to_manual_entry(
    hass: HomeAssistant,
    rf: tuple[StubTransmitter, StubReceiver],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tx, _ = rf
    monkeypatch.setattr(config_flow, "async_get_receivers", _raise)
    flow = await _start(hass)
    assert {str(key) for key in flow["data_schema"].schema} == {"name", "transmitter"}
    flow = await _configure(hass, flow, {"name": "Fan", "transmitter": tx.entity_id})
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "manual")


async def test_invalid_address_and_check_value(
    hass: HomeAssistant, rf: tuple[StubTransmitter, StubReceiver]
) -> None:
    tx, _ = rf
    flow = await _start(hass)
    flow = await _configure(hass, flow, {"name": "Fan", "transmitter": tx.entity_id})
    for address, check, errors in (
        ("12345G", "", {"address": "invalid_address"}),
        ("1234567", "", {"address": "invalid_address"}),
        ("123456", "XY", {"check_xor": "invalid_check_xor"}),
        ("123456", "170", {"check_xor": "invalid_check_xor"}),
    ):
        flow = await _configure(hass, flow, {"address": address, "check_xor": check})
        assert (flow["type"], flow["errors"]) == (FlowResultType.FORM, errors)
    # An empty check value uses the XOR of the address bytes; "0x" prefixes are accepted.
    flow = await _configure(hass, flow, {"address": "0x123456", "check_xor": ""})
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    assert flow["data"]["check_xor"] == codec.id_byte_xor(FAN_ID) == CHECK_XOR


async def test_learning_times_out_then_manual(
    hass: HomeAssistant,
    rf: tuple[StubTransmitter, StubReceiver],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tx, rx = rf
    monkeypatch.setattr(config_flow, "LEARN_TIMEOUT_S", 0)
    flow = await _start(hass)
    flow = await _configure(
        hass, flow, {"name": "Fan", "transmitter": tx.entity_id, "receiver": rx.entity_id}
    )
    flow = await _configure(hass, flow, {"next_step_id": "learn"})
    assert flow["type"] is FlowResultType.SHOW_PROGRESS
    await hass.async_block_till_done()
    flow = await _configure(hass, flow)
    assert (flow["type"], flow["step_id"]) == (FlowResultType.MENU, "learn_failed")
    assert flow["menu_options"] == ["learn", "manual"]
    flow = await _configure(hass, flow, {"next_step_id": "manual"})
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "manual")


async def test_learning_ignores_configured_remotes_and_unknown_functions(
    hass: HomeAssistant, fan: Fan
) -> None:
    flow = await _start(hass)
    flow = await _configure(
        hass,
        flow,
        {"name": "Second fan", "transmitter": fan.tx.entity_id, "receiver": fan.rx.entity_id},
    )
    flow = await _configure(hass, flow, {"next_step_id": "learn"})
    await asyncio.sleep(0)  # let the learn task subscribe
    # The configured fan's remote, and a frame with an unknown function code.
    fan.rx.press(codec.SPEED_FUNCTIONS[1], 2)
    fan.rx.press(codec.SPEED_FUNCTIONS[2], 1)
    for sequence in (2, 1):
        command = 0xF8 | sequence
        unknown = codec.Frame(NEW_ID, command, command ^ CHECK_XOR)
        fan.rx.replay(codec.encode_timings(unknown) * 2)
    await asyncio.sleep(0)
    assert flow["type"] is FlowResultType.SHOW_PROGRESS
    # Only the new remote's presses complete learning.
    fan.rx.press(codec.SPEED_FUNCTIONS[1], 2, fan_id=NEW_ID)
    fan.rx.press(codec.SPEED_FUNCTIONS[2], 1, fan_id=NEW_ID)
    await hass.async_block_till_done()
    flow = await _configure(hass, flow)
    assert flow["step_id"] == "learn_confirm"
    assert flow["description_placeholders"] == {"address": "ABCDEF", "check_xor": "70"}
