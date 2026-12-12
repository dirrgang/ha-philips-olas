"""Action set_assumed_state: corrects the estimate without sending. Synthetic IDs only."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import Fan
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.philips_olas import codec
from custom_components.philips_olas.const import DOMAIN


async def _set(hass: HomeAssistant, entity_id: str | list[str], **data: Any) -> None:
    await hass.services.async_call(
        DOMAIN, "set_assumed_state", {"entity_id": entity_id, **data}, blocking=True
    )


def _fan_state(hass: HomeAssistant, fan: Fan) -> tuple[str, int]:
    state = hass.states.get(fan.entity_ids["fan"])
    return state.state, state.attributes["percentage"]


async def test_sets_fan_and_light_without_sending(hass: HomeAssistant, fan: Fan) -> None:
    sequence = fan.runtime.device.sequence
    await _set(hass, fan.entity_ids["fan"], percentage=50)
    assert _fan_state(hass, fan) == ("on", 50)
    await _set(hass, fan.entity_ids["fan"], is_on=False)
    assert _fan_state(hass, fan) == ("off", 0)
    assert fan.runtime.device.estimate.fan_speed == 3  # the speed is kept while off
    await _set(hass, fan.entity_ids["fan"], is_on=True)
    assert _fan_state(hass, fan) == ("on", 50)
    await _set(hass, fan.entity_ids["fan"], is_on=False, percentage=0)
    assert _fan_state(hass, fan) == ("off", 0)
    await _set(hass, fan.entity_ids["fan"], is_on=True, percentage=100)
    assert _fan_state(hass, fan) == ("on", 100)
    await _set(hass, fan.entity_ids["light"], is_on=True)
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
    await _set(hass, fan.entity_ids["light"], is_on=False)
    assert hass.states.get(fan.entity_ids["light"]).state == "off"

    assert fan.tx.sent == []
    assert fan.runtime.device.sequence == sequence
    assert fan.runtime.counts["corrected"] == 7
    assert fan.runtime.counts["sent"] == 0
    # No `…_requested` or `…_received` event for a correction.
    assert hass.states.get(fan.entity_ids["action"]).state == "unknown"


async def test_fan_and_light_in_one_call(hass: HomeAssistant, fan: Fan) -> None:
    await _set(hass, [fan.entity_ids["fan"], fan.entity_ids["light"]], is_on=True)
    assert _fan_state(hass, fan) == ("on", 16)  # the gentle first speed, 1 of 6
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
    assert fan.tx.sent == []


async def test_correction_survives_a_restart(
    hass: HomeAssistant, fan: Fan, hass_storage: dict[str, Any]
) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    sequence = fan.runtime.device.sequence
    await _set(hass, fan.entity_ids["fan"], percentage=67)
    await _set(hass, fan.entity_ids["light"], is_on=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.{entry.entry_id}"]["data"]
    assert (stored["fan_on"], stored["fan_speed"], stored["light_on"]) == (True, 5, True)
    assert stored["sequence"] == sequence
    assert _fan_state(hass, fan) == ("on", 83)
    assert hass.states.get(fan.entity_ids["light"]).state == "on"
    assert entry.runtime_data.device.sequence == sequence


async def test_sending_and_following_work_afterwards(hass: HomeAssistant, fan: Fan) -> None:
    sequence = fan.runtime.device.sequence
    await _set(hass, fan.entity_ids["light"], is_on=True)
    await _set(hass, fan.entity_ids["fan"], is_on=False, percentage=0)
    await hass.services.async_call(
        "light", "turn_off", {"entity_id": fan.entity_ids["light"]}, blocking=True
    )
    frame = fan.tx.last_frame()
    assert (frame.function, frame.sequence) == (codec.LIGHT_OFF, sequence)
    assert hass.states.get(fan.entity_ids["light"]).state == "off"

    fan.rx.press(codec.SPEED_FUNCTIONS[2], fan.runtime.device.sequence)
    await hass.async_block_till_done()
    assert _fan_state(hass, fan) == ("on", 33)


@pytest.mark.parametrize(
    ("key", "data", "error"),
    [
        ("fan", {}, "nothing_to_set"),
        ("light", {}, "nothing_to_set"),
        ("fan", {"is_on": False, "percentage": 50}, "conflicting_values"),
        ("fan", {"is_on": True, "percentage": 0}, "conflicting_values"),
        ("light", {"is_on": True, "percentage": 50}, "percentage_for_light"),
        ("direction", {"is_on": True}, "unsupported_entity"),
    ],
)
async def test_invalid_calls_change_nothing(
    hass: HomeAssistant, fan: Fan, key: str, data: dict[str, Any], error: str
) -> None:
    before = (_fan_state(hass, fan), hass.states.get(fan.entity_ids["light"]).state)
    # Where the fan values are valid, the fan comes first in the sorted targets: it would
    # be changed if the checks of later targets came too late.
    targets = [fan.entity_ids[key]]
    if key != "fan" and data:
        targets.insert(0, fan.entity_ids["fan"])
    with pytest.raises(ServiceValidationError) as err:
        await _set(hass, targets, **data)
    assert err.value.translation_key == error
    assert (_fan_state(hass, fan), hass.states.get(fan.entity_ids["light"]).state) == before
    assert fan.runtime.counts["corrected"] == 0


async def test_other_entities_are_refused(hass: HomeAssistant, fan: Fan) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await _set(hass, "light.not_an_olas_light", is_on=True)
    assert err.value.translation_key == "unsupported_entity"
    assert err.value.translation_placeholders == {"entity_id": "light.not_an_olas_light"}


async def test_unloaded_entry_is_refused(hass: HomeAssistant, fan: Fan) -> None:
    [entry] = hass.config_entries.async_entries(DOMAIN)
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await _set(hass, fan.entity_ids["fan"], is_on=True)
    assert err.value.translation_key == "not_loaded"


async def test_action_is_registered_without_entries(hass: HomeAssistant) -> None:
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, DOMAIN, {})
    assert hass.services.has_service(DOMAIN, "set_assumed_state")
