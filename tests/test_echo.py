"""Own transmissions heard by the receiver, and repeated presses on the remote (#3).

A receiver that hears its own transmitter must not report Home Assistant's frame as a
press on the original remote. Synthetic IDs only.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from conftest import Fan
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from custom_components.philips_olas import codec, runtime


class Clock:
    """Monotonic clock for the runtime's duplicate and echo windows."""

    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    clock = Clock()
    monkeypatch.setattr(runtime, "time", SimpleNamespace(monotonic=clock.monotonic))
    return clock


@pytest.fixture
def actions(hass: HomeAssistant, fan: Fan) -> list[str]:
    """Event types of the Action entity, one entry per event."""
    seen: list[str] = []

    @callback
    def on_change(event: Event) -> None:
        if event.data["entity_id"] == fan.entity_ids["action"]:
            seen.append(event.data["new_state"].attributes["event_type"])

    hass.bus.async_listen("state_changed", on_change)
    return seen


async def _press_button(hass: HomeAssistant, fan: Fan, key: str) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": fan.entity_ids[key]}, blocking=True
    )


async def test_echo_after_send_is_not_a_remote_press(
    hass: HomeAssistant, fan: Fan, actions: list[str], clock: Clock
) -> None:
    sequence = fan.runtime.device.sequence
    await _press_button(hass, fan, "direction")
    clock.now += 0.33  # latest echo observed on an ESPHome CC1101 RF proxy
    fan.rx.replay(fan.tx.sent[-1].get_raw_timings() * codec.COPIES)
    await hass.async_block_till_done()
    assert actions == ["direction_requested"]
    assert fan.runtime.device.sequence == codec.next_sequence(sequence)


async def test_echo_during_send_advances_the_sequence_once(
    hass: HomeAssistant, fan: Fan, actions: list[str], clock: Clock
) -> None:
    fan.tx.echo_to = fan.rx
    sequence = fan.runtime.device.sequence
    await _press_button(hass, fan, "direction")
    await hass.async_block_till_done()
    assert actions == ["direction_requested"]
    assert fan.runtime.device.sequence == codec.next_sequence(sequence)


async def test_remote_presses_around_own_send_are_followed(
    hass: HomeAssistant, fan: Fan, actions: list[str], clock: Clock
) -> None:
    await _press_button(hass, fan, "direction")
    sent = fan.tx.last_frame()
    # Another function in the echo window: a press on the remote.
    clock.now += 0.5
    fan.rx.press(codec.SLEEP, sent.sequence)
    await hass.async_block_till_done()
    # The remote's next press of the same button is bit-identical to Home Assistant's
    # frame (same sequence); after the window it is followed.
    clock.now += codec.OWN_ECHO_WINDOW_S
    fan.rx.press(codec.ACTIONS["direction"], sent.sequence)
    await hass.async_block_till_done()
    assert actions == ["direction_requested", "sleep_received", "direction_received"]


async def test_repeated_presses_of_one_button_are_each_followed(
    hass: HomeAssistant, fan: Fan, actions: list[str], clock: Clock
) -> None:
    sequence = 3
    for _ in range(4):
        clock.now += 2.0
        fan.rx.press(codec.ACTIONS["direction"], sequence)
        await hass.async_block_till_done()
        sequence = codec.next_sequence(sequence)
    assert actions == ["direction_received"] * 4
    assert fan.runtime.device.sequence == sequence


async def test_failed_send_does_not_hide_a_remote_press(
    hass: HomeAssistant, fan: Fan, actions: list[str], clock: Clock
) -> None:
    fan.tx.fail = True
    sequence = fan.runtime.device.sequence
    with pytest.raises(HomeAssistantError):
        await _press_button(hass, fan, "direction")
    clock.now += 0.5
    fan.rx.press(codec.ACTIONS["direction"], sequence)  # same frame Home Assistant tried
    await hass.async_block_till_done()
    assert actions == ["direction_received"]
