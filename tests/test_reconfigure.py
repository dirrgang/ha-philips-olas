"""Reconfigure: switch a configured fan to other RF entities. Synthetic IDs only."""

from __future__ import annotations

from typing import Any

from conftest import Fan, StubReceiver, StubTransmitter
from homeassistant.components.radio_frequency import DATA_COMPONENT
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import CONF_RECEIVER, CONF_TRANSMITTER, DOMAIN


async def _second_gateway(hass: HomeAssistant) -> tuple[StubTransmitter, StubReceiver]:
    """Entities of the same gateway flashed with other names: new registry entries."""
    tx, rx = StubTransmitter(), StubReceiver()
    tx._attr_name, tx._attr_unique_id = "Other transmitter", "other_tx"
    rx._attr_name, rx._attr_unique_id = "Other receiver", "other_rx"
    await hass.data[DATA_COMPONENT].async_add_entities([tx, rx])
    await hass.async_block_till_done()
    return tx, rx


async def _reconfigure(hass: HomeAssistant) -> dict[str, Any]:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    return dict(
        await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
        )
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
    assert flow["step_id"] == "reconfigure"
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
