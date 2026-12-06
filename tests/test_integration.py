"""End-to-end test in Home Assistant with stub RF entities. Synthetic IDs only."""

from __future__ import annotations

import asyncio

from conftest import StubReceiver, StubTransmitter
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import DOMAIN


async def test_learn_control_and_follow(
    hass: HomeAssistant, rf: tuple[StubTransmitter, StubReceiver]
) -> None:
    tx, rx = rf
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] is FlowResultType.FORM
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"name": "Living room", "transmitter": tx.entity_id, "receiver": rx.entity_id},
    )
    assert flow["type"] is FlowResultType.MENU
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "learn"}
    )
    assert flow["type"] is FlowResultType.SHOW_PROGRESS
    await asyncio.sleep(0)  # let the learn task subscribe; block_till_done would wait for it
    rx.press(codec.SPEED_FUNCTIONS[1], 2)
    rx.press(codec.SPEED_FUNCTIONS[2], 1)
    await hass.async_block_till_done()
    flow = await hass.config_entries.flow.async_configure(flow["flow_id"])
    assert flow["type"] is FlowResultType.FORM
    assert flow["step_id"] == "learn_confirm"
    assert flow["description_placeholders"] == {"address": "123456", "check_xor": "70"}
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "123456", "check_xor": "70"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    registry = entity_registry.async_get(hass)
    fan_id = registry.async_get_entity_id("fan", DOMAIN, "123456_fan")
    light_id = registry.async_get_entity_id("light", DOMAIN, "123456_light")
    event_id = registry.async_get_entity_id("event", DOMAIN, "123456_action")
    button_id = registry.async_get_entity_id("button", DOMAIN, "123456_direction")
    assert hass.states.get(fan_id).state == "off"

    # Home Assistant → fan: speed 3 of 6 is 50 %, next sequence after the remote's 1 is 0.
    await hass.services.async_call(
        "fan", "turn_on", {"entity_id": fan_id, "percentage": 50}, blocking=True
    )
    [command] = tx.sent
    [frame] = codec.decode_timings(command.get_raw_timings())
    assert (frame.function, frame.sequence, command.repeat_count) == (
        codec.SPEED_FUNCTIONS[3],
        0,
        codec.COPIES - 1,
    )
    assert command.frequency == codec.FREQUENCY
    state = hass.states.get(fan_id)
    assert state.state == "on"
    assert state.attributes["percentage"] == 50
    assert state.attributes["assumed_state"] is True

    # Remote → Home Assistant: light on is followed, copies are one press.
    rx.press(codec.LIGHT_ON, 3)
    rx.press(codec.LIGHT_ON, 3)
    await hass.async_block_till_done()
    assert hass.states.get(light_id).state == "on"
    assert len(tx.sent) == 1  # nothing echoed

    await hass.services.async_call("button", "press", {"entity_id": button_id}, blocking=True)
    assert hass.states.get(event_id).attributes["event_type"] == "direction_requested"
    rx.press(codec.ACTIONS["direction"], 1)
    await hass.async_block_till_done()
    assert hass.states.get(event_id).attributes["event_type"] == "direction_received"

    # The same remote cannot be added twice.
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Again", "transmitter": tx.entity_id}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "123456", "check_xor": ""}
    )
    assert flow["type"] is FlowResultType.ABORT
    assert flow["reason"] == "already_configured"

    # Invalid input is reported, not stored.
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"name": "Bad", "transmitter": tx.entity_id}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": "XYZ", "check_xor": ""}
    )
    assert flow["errors"] == {"address": "invalid_address"}
