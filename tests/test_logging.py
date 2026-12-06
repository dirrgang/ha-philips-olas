"""Debug logging of sends, received batches and drop reasons (#11).

Logs end up in public issues, so they must never contain the address, the check value or
raw timings. Synthetic IDs only.
"""

from __future__ import annotations

import logging
import re

import pytest
from conftest import CHECK_XOR, FAN_ID, Fan
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.philips_olas import codec

LOGGER = "custom_components.philips_olas"
OTHER_ID = 0x654321


@pytest.fixture
def debug(caplog: pytest.LogCaptureFixture) -> pytest.LogCaptureFixture:
    """Debug level for the integration, as with `logger: logs:` in configuration.yaml."""
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    return caplog


def _lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for phase in ("setup", "call")
        for record in caplog.get_records(phase)  # type: ignore[arg-type]
        if record.name.startswith(LOGGER)
    ]


async def _press_button(hass: HomeAssistant, fan: Fan, key: str) -> None:
    await hass.services.async_call(
        "button", "press", {"entity_id": fan.entity_ids[key]}, blocking=True
    )


async def _send(hass: HomeAssistant, fan: Fan) -> int:
    sequence = fan.runtime.device.sequence
    await _press_button(hass, fan, "direction")
    return sequence


async def _send_with_echo(hass: HomeAssistant, fan: Fan) -> int:
    fan.tx.echo_to = fan.rx
    sequence = await _send(hass, fan)
    await hass.async_block_till_done()
    fan.tx.echo_to = None
    return sequence


async def _failed_send(hass: HomeAssistant, fan: Fan) -> int:
    fan.tx.fail = True
    sequence = fan.runtime.device.sequence
    with pytest.raises(HomeAssistantError):
        await _press_button(hass, fan, "direction")
    fan.tx.fail = False
    return sequence


async def _remote_press(hass: HomeAssistant, fan: Fan) -> None:
    fan.rx.press(codec.LIGHT_ON, 2)
    await hass.async_block_till_done()


async def _foreign_frames(hass: HomeAssistant, fan: Fan) -> None:
    """A frame of another remote, then one of this address with another check value."""
    other = codec.encode_frame(OTHER_ID, codec.LIGHT_ON, 2, CHECK_XOR)
    wrong_check = codec.encode_frame(FAN_ID, codec.LIGHT_OFF, 1, CHECK_XOR ^ 0x01)
    fan.rx.replay(codec.encode_timings(other) + codec.encode_timings(wrong_check))
    await hass.async_block_till_done()


async def _noise(hass: HomeAssistant, fan: Fan) -> None:
    fan.rx.replay([500, -500] * 50)
    await hass.async_block_till_done()


async def test_send_is_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    sequence = await _send(hass, fan)
    assert _lines(debug)[-2:] == [
        f"Test fan: sending direction, sequence {sequence}, through {fan.tx.entity_id}",
        f"Test fan: {fan.tx.entity_id} accepted direction, sequence {sequence}",
    ]


async def test_refused_send_is_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    sequence = await _failed_send(hass, fan)
    assert _lines(debug)[-1] == (
        f"Test fan: {fan.tx.entity_id} did not accept direction, sequence {sequence}: "
        "HomeAssistantError: stub transmitter refused"
    )


async def test_accepted_press_and_duplicate_copies_are_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    await _remote_press(hass, fan)
    # The stub receiver cuts the five copies at 385 timings: four complete frames.
    assert _lines(debug)[-5:] == [
        f"Test fan: {fan.rx.entity_id} heard 385 timings, 4 complete frames",
        "Test fan: press accepted: light_on, sequence 2",
        *["Test fan: frame dropped: duplicate of light_on, sequence 2"] * 3,
    ]


async def test_own_echo_is_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    sequence = await _send_with_echo(hass, fan)
    lines = _lines(debug)
    echo = f"Test fan: frame dropped: own echo of direction, sequence {sequence}"
    assert lines.count(echo) == codec.COPIES
    assert f"Test fan: {fan.rx.entity_id} heard 336 timings, 4 complete frames" in lines


async def test_other_remotes_and_wrong_check_values_are_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    await _foreign_frames(hass, fan)
    assert _lines(debug)[-3:] == [
        f"Test fan: {fan.rx.entity_id} heard 168 timings, 2 complete frames",
        # Nothing about the other remote's frame.
        "Test fan: frame dropped: other remote",
        # Function and sequence, but neither the received nor the configured check value.
        "Test fan: frame dropped: wrong check value of light_off, sequence 1",
    ]
    assert fan.runtime.device.estimate.light_on is False


async def test_batch_without_frame_is_logged(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    await _noise(hass, fan)
    assert _lines(debug)[-1] == f"Test fan: {fan.rx.entity_id} heard 100 timings, 0 complete frames"


async def _all_scenarios(hass: HomeAssistant, fan: Fan) -> None:
    await _send(hass, fan)
    await _send_with_echo(hass, fan)
    await _failed_send(hass, fan)
    await _remote_press(hass, fan)
    await _foreign_frames(hass, fan)
    await _noise(hass, fan)


async def test_logs_contain_no_address_check_value_or_timings(
    hass: HomeAssistant, debug: pytest.LogCaptureFixture, fan: Fan
) -> None:
    await _all_scenarios(hass, fan)
    lines = _lines(debug)
    # Every kind of line was produced, so the check below covers all of them.
    for kind in (
        "sending",
        "accepted direction",
        "did not accept",
        "press accepted",
        "duplicate",
        "own echo",
        "other remote",
        "wrong check value",
        "0 complete frames",
    ):
        assert any(kind in line for line in lines), kind
    timings = codec.encode_timings(codec.encode_frame(FAN_ID, codec.LIGHT_ON, 0, CHECK_XOR))
    forbidden = [
        # Address and check value in hex and decimal, of this fan and of the other remote.
        *(rf"(0x)?{value:06x}|\b{value}\b" for value in (FAN_ID, OTHER_ID)),
        *(rf"\b(0x)?{xor:02x}\b|\b{xor}\b" for xor in (CHECK_XOR, CHECK_XOR ^ 0x01)),
        # Timings of the sync and of either bit value.
        *(rf"(?<![\d-]){abs(timing)}\b" for timing in set(timings)),
    ]
    for line in lines:
        for pattern in forbidden:
            assert not re.search(pattern, line, re.IGNORECASE), (pattern, line)


async def test_nothing_is_logged_above_debug(
    hass: HomeAssistant, caplog: pytest.LogCaptureFixture, fan: Fan
) -> None:
    caplog.set_level(logging.INFO, logger=LOGGER)
    await _all_scenarios(hass, fan)
    assert _lines(caplog) == []
