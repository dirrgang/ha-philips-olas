"""Reconfigure: other RF entities, or another address and check value. Synthetic IDs only."""

from __future__ import annotations

import asyncio
from typing import Any

from conftest import FAN_ID, Fan, StubReceiver, StubTransmitter
from homeassistant.components.radio_frequency import DATA_COMPONENT
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry, entity_registry

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import (
    CONF_ADDRESS,
    CONF_CHECK_XOR,
    CONF_RECEIVER,
    CONF_TRANSMITTER,
    DOMAIN,
)


async def _second_gateway(hass: HomeAssistant) -> tuple[StubTransmitter, StubReceiver]:
    """Entities of the same gateway flashed with other names: new registry entries."""
    tx, rx = StubTransmitter(), StubReceiver()
    tx._attr_name, tx._attr_unique_id = "Other transmitter", "other_tx"
    rx._attr_name, rx._attr_unique_id = "Other receiver", "other_rx"
    await hass.data[DATA_COMPONENT].async_add_entities([tx, rx])
    await hass.async_block_till_done()
    return tx, rx


async def _reconfigure(hass: HomeAssistant, choice: str = "reconfigure_rf") -> dict[str, Any]:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert flow["type"] is FlowResultType.MENU
    assert flow["menu_options"] == ["reconfigure_rf", "reconfigure_address"]
    return dict(
        await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": choice})
    )


def _suggested(flow: dict[str, Any]) -> dict[str, Any]:
    schema = flow["data_schema"].schema
    return {
        str(key): key.description["suggested_value"]
        for key in schema
        if key.description and "suggested_value" in key.description
    }


async def test_reconfigure_switches_rf_entities(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    sequence = fan.runtime.device.sequence
    tx, rx = await _second_gateway(hass)

    flow = await _reconfigure(hass)
    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "reconfigure_rf"
    assert _suggested(flow) == {
        CONF_TRANSMITTER: fan.tx.entity_id,
        CONF_RECEIVER: fan.rx.entity_id,
    }
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TRANSMITTER: tx.entity_id, CONF_RECEIVER: rx.entity_id}
    )
    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    registry = entity_registry.async_get(hass)
    assert entry.data[CONF_TRANSMITTER] == registry.async_get(tx.entity_id).id
    assert entry.data[CONF_RECEIVER] == registry.async_get(rx.entity_id).id
    assert entry.state is ConfigEntryState.LOADED

    # Sends go through the new transmitter and continue the sequence.
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    assert len(fan.tx.sent) == 1
    assert (tx.last_frame().function, tx.last_frame().sequence) == (codec.LIGHT_OFF, sequence)

    # The new receiver is followed, the old one no longer.
    fan.rx.press(codec.LIGHT_ON, 0)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "off"
    rx.press(codec.LIGHT_ON, 1)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "on"


async def test_reconfigure_removes_receiver(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    flow = await _reconfigure(hass)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TRANSMITTER: fan.tx.entity_id}
    )
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_RECEIVER] is None
    assert entry.state is ConfigEntryState.LOADED

    fan.rx.press(codec.LIGHT_ON, 0)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "off"


async def test_reconfigure_after_entities_were_replaced(hass: HomeAssistant, fan: Fan) -> None:
    """The stored entities are gone (gateway reflashed): nothing stale is suggested."""
    [entry] = hass.config_entries.async_entries(DOMAIN)
    tx, rx = await _second_gateway(hass)
    await fan.tx.async_remove()
    await fan.rx.async_remove()
    await hass.async_block_till_done()

    flow = await _reconfigure(hass)
    assert _suggested(flow) == {}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TRANSMITTER: tx.entity_id, CONF_RECEIVER: rx.entity_id}
    )
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    await hass.services.async_call(
        "fan", "turn_on", {"entity_id": fan.entity_ids["fan"]}, blocking=True
    )
    assert tx.last_frame().function == codec.SPEED_FUNCTIONS[1]


NEW_ID = 0xABCDEF  # synthetic second remote


async def _learn(hass: HomeAssistant, flow: dict[str, Any], rx: StubReceiver, fan_id: int) -> Any:
    """Choose learning and press SPEED 1, then SPEED 2 (sequences 2 and 1) on a remote."""
    assert flow["type"] is FlowResultType.MENU
    assert flow["step_id"] == "method"
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "learn"}
    )
    assert flow["type"] is FlowResultType.SHOW_PROGRESS
    await asyncio.sleep(0)  # let the learn task subscribe
    rx.press(codec.SPEED_FUNCTIONS[1], 2, fan_id=fan_id)
    rx.press(codec.SPEED_FUNCTIONS[2], 1, fan_id=fan_id)
    await hass.async_block_till_done()
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert flow["step_id"] == "learn_confirm"
    return flow


def _registry_state(hass: HomeAssistant, entry_id: str) -> tuple[dict[str, str], set[Any]]:
    """Entity ID to unique ID, and the identifiers of all devices, of one entry."""
    entities = entity_registry.async_get(hass)
    devices = device_registry.async_get(hass)
    return (
        {
            entity.entity_id: entity.unique_id
            for entity in entity_registry.async_entries_for_config_entry(entities, entry_id)
        },
        {
            frozenset(device.identifiers)
            for device in device_registry.async_entries_for_config_entry(devices, entry_id)
        },
    )


async def test_reconfigure_check_value_manually(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    before = _registry_state(hass, entry.entry_id)
    sequence = fan.runtime.device.sequence

    flow = await _reconfigure(hass, "reconfigure_address")
    assert flow["type"] is FlowResultType.MENU  # a receiver is configured: learn or enter
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "manual"}
    )
    assert flow["step_id"] == "manual"
    defaults = {str(key): key.default() for key in flow["data_schema"].schema}
    assert defaults == {"address": "123456", "check_xor": "70"}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "123456", "check_xor": "71"}
    )
    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert (entry.unique_id, entry.data[CONF_CHECK_XOR]) == ("123456", 0x71)
    assert _registry_state(hass, entry.entry_id) == before
    runtime = entry.runtime_data
    assert runtime.device.sequence == sequence

    # Sends use the new check value; presses with it are followed, with the old one not.
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    frame = fan.tx.last_frame()
    assert frame.check == frame.command ^ 0x71
    fan.rx.press(codec.LIGHT_OFF, 3, check_xor=0x70)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
    fan.rx.press(codec.LIGHT_OFF, 3, check_xor=0x71)
    await hass.async_block_till_done()
    assert hass.states.get(fan.entity_ids["light"]).state == "off"


async def test_reconfigure_address_by_learning_keeps_entities(
    hass: HomeAssistant, fan: Fan
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    for service in ("turn_on", "turn_off", "turn_on"):  # sequence 1 → 0 → 3 → 2
        await hass.services.async_call(
            "light", service, {"entity_id": fan.entity_ids["light"]}, blocking=True
        )
    assert fan.runtime.device.sequence == 2
    entity_ids, _ = _registry_state(hass, entry.entry_id)

    flow = await _learn(hass, await _reconfigure(hass, "reconfigure_address"), fan.rx, NEW_ID)
    assert flow["description_placeholders"] == {"address": "ABCDEF", "check_xor": "70"}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "ABCDEF", "check_xor": "70"}
    )
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert (entry.unique_id, entry.data[CONF_ADDRESS]) == ("ABCDEF", NEW_ID)
    entities, devices = _registry_state(hass, entry.entry_id)
    # Same entities with migrated unique IDs, one device with the new identifier.
    assert entities.keys() == entity_ids.keys()
    assert all(unique_id.startswith("ABCDEF_") for unique_id in entities.values())
    assert devices == {frozenset({(DOMAIN, "ABCDEF")})}
    # No orphaned device with the old identifier.
    assert device_registry.async_get(hass).async_get_devices(identifiers={(DOMAIN, "123456")}) == []
    # Estimate kept; the sequence follows the learned remote (next after its last 1).
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
    assert entry.runtime_data.device.sequence == codec.next_sequence(1)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    frame = fan.tx.last_frame()
    assert (frame.fan_id, frame.function, frame.sequence) == (NEW_ID, codec.LIGHT_OFF, 0)


async def test_relearning_the_own_remote_while_not_loaded(hass: HomeAssistant, fan: Fan) -> None:
    """The fan's own remote may be learned again; the sequence reaches the store."""
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    flow = await _learn(hass, await _reconfigure(hass, "reconfigure_address"), fan.rx, FAN_ID)
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "123456", "check_xor": "70"}
    )
    assert flow["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.device.sequence == codec.next_sequence(1)


async def test_reconfigure_address_of_another_fan_is_refused(hass: HomeAssistant, fan: Fan) -> None:
    other = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    other = await hass.config_entries.flow.async_configure(
        other["flow_id"], {"name": "Other fan", CONF_TRANSMITTER: fan.tx.entity_id}
    )
    other = await hass.config_entries.flow.async_configure(
        other["flow_id"], {"address": "ABCDEF", "check_xor": ""}
    )
    assert other["type"] is FlowResultType.CREATE_ENTRY
    [first] = [e for e in hass.config_entries.async_entries(DOMAIN) if e.unique_id == "123456"]
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": first.entry_id}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "reconfigure_address"}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "manual"}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "ABCDEF", "check_xor": ""}
    )
    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "already_configured"
    assert (first.unique_id, first.data[CONF_ADDRESS]) == ("123456", FAN_ID)


async def test_reconfigure_address_without_receiver_asks_for_it(
    hass: HomeAssistant, fan: Fan
) -> None:
    flow = await _reconfigure(hass)
    await hass.config_entries.flow.async_configure(
        flow["flow_id"], {CONF_TRANSMITTER: fan.tx.entity_id}
    )
    await hass.async_block_till_done()
    flow = await _reconfigure(hass, "reconfigure_address")
    assert (flow["type"], flow["step_id"]) == (FlowResultType.FORM, "manual")
