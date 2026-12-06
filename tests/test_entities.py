"""Entity actions and the frames they send. Synthetic IDs only."""

from __future__ import annotations

import json
import pathlib

from conftest import FAN_ID, Fan
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import DOMAIN

INTEGRATION = pathlib.Path(codec.__file__).parent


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


async def test_action_event_is_a_button_event(hass: HomeAssistant, fan: Fan) -> None:
    assert hass.states.get(fan.entity_ids["action"]).attributes["device_class"] == "button"


async def test_timer_buttons_are_disabled_by_default(hass: HomeAssistant, fan: Fan) -> None:
    registry = entity_registry.async_get(hass)
    disabled = {
        entity.unique_id.removeprefix(f"{FAN_ID:06X}_")
        for entity in registry.entities.values()
        if entity.platform == DOMAIN and entity.disabled_by is not None
    }
    assert disabled == {"timer_1h", "timer_3h", "timer_6h"}


def test_icons_cover_the_translated_entities() -> None:
    """Every translated entity has an icon and every icon belongs to an entity."""
    icons = json.loads((INTEGRATION / "icons.json").read_text())["entity"]
    for language in ("en", "de"):
        strings = json.loads((INTEGRATION / f"translations/{language}.json").read_text())
        translated = {
            (platform, key)
            for platform, keys in strings["entity"].items()
            for key in keys
            if platform != "light"  # the light keeps the default light icons
        }
        assert translated == {(p, k) for p, keys in icons.items() for k in keys}
    states = strings["entity"]["select"]["white_preset"]["state"]
    assert icons["select"]["white_preset"]["state"].keys() == states.keys()
