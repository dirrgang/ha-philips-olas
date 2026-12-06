"""Entity actions and the frames they send. Synthetic IDs only."""

from __future__ import annotations

from conftest import Fan
from homeassistant.core import HomeAssistant

from custom_components.philips_olas import codec


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict[str, object]) -> None:
    await hass.services.async_call(domain, service, data, blocking=True)


async def test_fan_speeds_and_off(hass: HomeAssistant, fan: Fan) -> None:
    fan_id = fan.entity_ids["fan"]
    sent: list[int] = []
    for service, data, function in (
        ("turn_on", {}, codec.SPEED_FUNCTIONS[1]),  # first turn-on is gentle
        ("set_percentage", {"percentage": 100}, codec.SPEED_FUNCTIONS[6]),
        ("set_percentage", {"percentage": 1}, codec.SPEED_FUNCTIONS[1]),
        ("set_percentage", {"percentage": 0}, codec.SPEED_FUNCTIONS[0]),
        ("turn_on", {"percentage": 67}, codec.SPEED_FUNCTIONS[5]),
        ("turn_off", {}, codec.SPEED_FUNCTIONS[0]),
        ("turn_on", {}, codec.SPEED_FUNCTIONS[5]),  # last speed is kept while off
    ):
        await _call(hass, "fan", service, {"entity_id": fan_id, **data})
        sent.append(fan.tx.last_frame().function)
        assert sent[-1] == function, (service, data)
    state = hass.states.get(fan_id)
    assert (state.state, state.attributes["percentage"]) == ("on", 83)


async def test_white_preset(hass: HomeAssistant, fan: Fan) -> None:
    select_id = fan.entity_ids["white_preset"]
    assert hass.states.get(select_id).state == "unknown"
    await _call(hass, "select", "select_option", {"entity_id": select_id, "option": "daylight"})
    assert fan.tx.last_frame().function == codec.WHITE_PRESETS[2]
    assert hass.states.get(select_id).state == "daylight"
