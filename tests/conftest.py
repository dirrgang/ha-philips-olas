"""Shared fixtures: stub RF transmitter and receiver, and one configured fan.

Synthetic address and check XOR only (protocol example of esphome-philips-olas).
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from homeassistant.components.radio_frequency import (
    DATA_COMPONENT,
    RadioFrequencyCommand,
    RadioFrequencyReceivedSignal,
    RadioFrequencyReceiverEntity,
    RadioFrequencyTransmitterEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry
from homeassistant.setup import async_setup_component

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import DOMAIN
from custom_components.philips_olas.runtime import OlasRuntime

# docs/protocol.md of esphome-philips-olas: ID 0x123456, check XOR 0x70.
FAN_ID = 0x123456
CHECK_XOR = 0x70
FREQUENCY_RANGE = (433_000_000, 435_000_000)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components/."""


class StubReceiver(RadioFrequencyReceiverEntity):
    _attr_name = "Stub receiver"
    _attr_unique_id = "stub_rx"

    @property
    def supported_frequency_ranges(self) -> list[tuple[int, int]]:
        return [FREQUENCY_RANGE]

    def press(
        self, function: int, sequence: int, fan_id: int = FAN_ID, check_xor: int = CHECK_XOR
    ) -> None:
        """A press on the original remote: copies cut at the gateway's 385-timing limit."""
        frame = codec.encode_frame(fan_id, function, sequence, check_xor)
        self.replay(codec.encode_timings(frame) * 5)

    def replay(self, timings: list[int]) -> None:
        """Hand raw timings to subscribers, e.g. a transmitter's own frames."""
        self._handle_received_signal(RadioFrequencyReceivedSignal(timings=timings[:385]))


class StubTransmitter(RadioFrequencyTransmitterEntity):
    _attr_name = "Stub transmitter"
    _attr_unique_id = "stub_tx"

    def __init__(self) -> None:
        self.sent: list[RadioFrequencyCommand] = []
        # A receiver that hears this transmitter while it sends (own echo).
        self.echo_to: StubReceiver | None = None
        self.fail = False

    @property
    def supported_frequency_ranges(self) -> list[tuple[int, int]]:
        return [FREQUENCY_RANGE]

    async def async_send_command(self, command: RadioFrequencyCommand) -> None:
        if self.fail:
            raise HomeAssistantError("stub transmitter refused")
        self.sent.append(command)
        if self.echo_to is not None:
            self.echo_to.replay(command.get_raw_timings() * (command.repeat_count + 1))

    def last_frame(self) -> codec.Frame:
        """The frame of the last command; all copies are identical."""
        return codec.decode_timings(self.sent[-1].get_raw_timings())[0]


@pytest.fixture
async def rf(hass: HomeAssistant) -> tuple[StubTransmitter, StubReceiver]:
    """Set up radio_frequency with a stub transmitter and receiver."""
    # radio_frequency depends on websocket_api/http; the tests do not need them.
    hass.config.components.update({"http", "websocket_api"})
    assert await async_setup_component(hass, "radio_frequency", {})
    tx, rx = StubTransmitter(), StubReceiver()
    await hass.data[DATA_COMPONENT].async_add_entities([tx, rx])
    await hass.async_block_till_done()
    return tx, rx


@dataclass
class Fan:
    """One fan set up with the manual address step, transmitter and receiver."""

    tx: StubTransmitter
    rx: StubReceiver
    runtime: OlasRuntime
    entity_ids: dict[str, str]


@pytest.fixture
async def fan(hass: HomeAssistant, rf: tuple[StubTransmitter, StubReceiver]) -> Fan:
    tx, rx = rf
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"name": "Test fan", "transmitter": tx.entity_id, "receiver": rx.entity_id},
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"next_step_id": "manual"}
    )
    flow = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"address": f"{FAN_ID:06X}", "check_xor": f"{CHECK_XOR:02X}"}
    )
    assert flow["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    registry = entity_registry.async_get(hass)
    entity_ids = {
        key: entity_id
        for key, platform in (
            ("fan", "fan"),
            ("light", "light"),
            ("action", "event"),
            ("direction", "button"),
            ("sleep", "button"),
            ("white_preset", "select"),
        )
        if (entity_id := registry.async_get_entity_id(platform, DOMAIN, f"{FAN_ID:06X}_{key}"))
    }
    assert len(entity_ids) == 6
    [entry] = hass.config_entries.async_entries(DOMAIN)
    return Fan(tx, rx, entry.runtime_data, entity_ids)
