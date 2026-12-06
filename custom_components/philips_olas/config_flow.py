"""Config flow: pick RF entities, then learn the remote or enter its address.

Reconfigure changes either the RF entities or the address and check value of a fan.
"""

from __future__ import annotations

import asyncio
from typing import Any, override

import probatio
from homeassistant.components.radio_frequency import (
    ModulationType,
    RadioFrequencyReceivedSignal,
    async_get_receivers,
    async_get_transmitters,
    async_subscribe_receiver,
)
from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector

from .codec import FREQUENCY, KNOWN_FUNCTIONS, Frame, decode_timings, id_byte_xor, next_sequence
from .const import (
    CONF_ADDRESS,
    CONF_CHECK_XOR,
    CONF_RECEIVER,
    CONF_SEQUENCE,
    CONF_TRANSMITTER,
    DOMAIN,
)
from .runtime import async_store_sequence

DEFAULT_NAME = "Philips Olas"
LEARN_TIMEOUT_S = 60
# Presses with different sequences and the same check XOR before an address is offered.
LEARN_PRESSES = 2


def _registry_id(hass: HomeAssistant, entity_id: str) -> str:
    """Store the registry ID so a renamed entity keeps working."""
    entry = er.async_get(hass).async_get(entity_id)
    return entry.id if entry is not None else entity_id


def _rf_schema(transmitters: list[str], receivers: list[str]) -> dict[Any, Any]:
    schema: dict[Any, Any] = {
        probatio.Required(CONF_TRANSMITTER): selector.EntitySelector(
            selector.EntitySelectorConfig(include_entities=transmitters)
        ),
    }
    if receivers:
        schema[probatio.Optional(CONF_RECEIVER)] = selector.EntitySelector(
            selector.EntitySelectorConfig(include_entities=receivers)
        )
    return schema


class OlasConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._name = DEFAULT_NAME
        self._transmitter: str | None = None
        self._receiver: str | None = None
        self._learn_task: asyncio.Task[Frame] | None = None
        self._learned: Frame | None = None

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        rf = self._rf_entities()
        if not isinstance(rf, tuple):
            return rf
        if user_input is not None:
            self._name = user_input[CONF_NAME]
            self._transmitter, self._receiver = self._rf_choice(user_input)
            if self._receiver is not None:
                return await self.async_step_method()
            return await self.async_step_manual()

        schema = probatio.Schema(
            {probatio.Required(CONF_NAME, default=self._name): str, **_rf_schema(*rf)}
        )
        return self.async_show_form(step_id="user", data_schema=schema)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="reconfigure",
            menu_options=["reconfigure_rf", "reconfigure_address"],
            description_placeholders={"name": self._get_reconfigure_entry().title},
        )

    async def async_step_reconfigure_address(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Learn or enter a new address or check value; RF entities and estimate are kept."""
        entry = self._get_reconfigure_entry()
        registry = er.async_get(self.hass)
        self._transmitter = entry.data[CONF_TRANSMITTER]
        receiver = entry.data.get(CONF_RECEIVER)
        # Learning needs a receiver that still exists.
        self._receiver = receiver if receiver and registry.async_get(receiver) else None
        if self._receiver is not None:
            return await self.async_step_method()
        return await self.async_step_manual()

    async def async_step_reconfigure_rf(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick other RF entities; address, check value and sequence are kept."""
        entry = self._get_reconfigure_entry()
        rf = self._rf_entities()
        if not isinstance(rf, tuple):
            return rf
        if user_input is not None:
            transmitter, receiver = self._rf_choice(user_input)
            return self.async_update_reload_and_abort(
                entry, data_updates={CONF_TRANSMITTER: transmitter, CONF_RECEIVER: receiver}
            )

        # Suggest the current entities only while they are still offered, e.g. not after
        # the gateway was flashed with other entity names.
        transmitters, receivers = rf
        registry = er.async_get(self.hass)
        current: dict[str, str] = {}
        for key, offered in ((CONF_TRANSMITTER, transmitters), (CONF_RECEIVER, receivers)):
            stored = entry.data.get(key)
            entity_id = er.async_resolve_entity_id(registry, stored) if stored else None
            if entity_id in offered:
                current[key] = entity_id
        schema = self.add_suggested_values_to_schema(
            probatio.Schema(_rf_schema(transmitters, receivers)), current
        )
        return self.async_show_form(
            step_id="reconfigure_rf",
            data_schema=schema,
            description_placeholders={"name": entry.title},
        )

    def _rf_entities(self) -> tuple[list[str], list[str]] | ConfigFlowResult:
        """Transmitters and receivers for 434 MHz OOK, or an abort without a transmitter."""
        try:
            transmitters = async_get_transmitters(self.hass, FREQUENCY, ModulationType.OOK)
        except HomeAssistantError:
            return self.async_abort(reason="no_transmitters")
        if not transmitters:
            return self.async_abort(
                reason="no_compatible_transmitters",
                description_placeholders={"frequency": f"{FREQUENCY / 1_000_000:g} MHz"},
            )
        try:
            receivers = async_get_receivers(self.hass, FREQUENCY, ModulationType.OOK)
        except HomeAssistantError:
            receivers = []
        return transmitters, receivers

    def _rf_choice(self, user_input: dict[str, Any]) -> tuple[str, str | None]:
        transmitter = _registry_id(self.hass, user_input[CONF_TRANSMITTER])
        receiver = user_input.get(CONF_RECEIVER)
        return transmitter, _registry_id(self.hass, receiver) if receiver else None

    async def async_step_method(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="method", menu_options=["learn", "manual"])

    async def async_step_learn(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._learn_task is None:
            self._learn_task = self.hass.async_create_task(self._async_learn())
        if not self._learn_task.done():
            return self.async_show_progress(
                step_id="learn", progress_action="learn", progress_task=self._learn_task
            )
        task, self._learn_task = self._learn_task, None
        try:
            self._learned = task.result()
        except TimeoutError, HomeAssistantError:
            return self.async_show_progress_done(next_step_id="learn_failed")
        return self.async_show_progress_done(next_step_id="learn_confirm")

    async def _async_learn(self) -> Frame:
        """Wait for a remote that is not configured yet and shows a stable check XOR.

        When reconfiguring, the remote of the fan itself counts as new, so its check value
        can be learned again.
        """
        assert self._receiver is not None
        configured = {entry.data[CONF_ADDRESS] for entry in self._other_entries()}
        found: asyncio.Future[Frame] = self.hass.loop.create_future()
        presses: dict[int, dict[int, int]] = {}

        @callback
        def on_signal(signal: RadioFrequencyReceivedSignal) -> None:
            for frame in decode_timings(signal.timings):
                if frame.function not in KNOWN_FUNCTIONS or frame.fan_id in configured:
                    continue
                seen = presses.setdefault(frame.fan_id, {})
                seen[frame.sequence] = frame.xor_candidate
                if len(seen) >= LEARN_PRESSES and len(set(seen.values())) == 1 and not found.done():
                    found.set_result(frame)

        unsubscribe = async_subscribe_receiver(self.hass, self._receiver, on_signal)
        try:
            return await asyncio.wait_for(found, LEARN_TIMEOUT_S)
        finally:
            unsubscribe()

    async def async_step_learn_failed(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return self.async_show_menu(step_id="learn_failed", menu_options=["learn", "manual"])

    async def async_step_learn_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._learned is not None
        frame = self._learned
        return await self._async_address_step(
            "learn_confirm",
            user_input,
            f"{frame.fan_id:06X}",
            f"{frame.xor_candidate:02X}",
            {"address": f"{frame.fan_id:06X}", "check_xor": f"{frame.xor_candidate:02X}"},
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        address, check = "", ""
        if self.source == SOURCE_RECONFIGURE:
            data = self._get_reconfigure_entry().data
            address, check = f"{data[CONF_ADDRESS]:06X}", f"{data[CONF_CHECK_XOR]:02X}"
        return await self._async_address_step("manual", user_input, address, check, None)

    def _other_entries(self) -> list[ConfigEntry]:
        """Configured fans, without the one being reconfigured."""
        own = self._get_reconfigure_entry().entry_id if self.source == SOURCE_RECONFIGURE else None
        return [
            entry
            for entry in self._async_current_entries(include_ignore=False)
            if entry.entry_id != own
        ]

    async def _async_address_step(
        self,
        step_id: str,
        user_input: dict[str, Any] | None,
        address_default: str,
        check_default: str,
        placeholders: dict[str, str] | None,
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            address_text = user_input[CONF_ADDRESS].strip().removeprefix("0x")
            check_text = user_input.get(CONF_CHECK_XOR, "").strip().removeprefix("0x")
            address_default, check_default = address_text, check_text
            try:
                address = int(address_text, 16)
            except ValueError:
                address = -1
            if not 0 <= address <= 0xFFFFFF:
                errors[CONF_ADDRESS] = "invalid_address"
            else:
                try:
                    check_xor = int(check_text, 16) if check_text else id_byte_xor(address)
                except ValueError:
                    check_xor = -1
                if not 0 <= check_xor <= 0xFF:
                    errors[CONF_CHECK_XOR] = "invalid_check_xor"
                else:
                    return await self._async_create(address, check_xor)

        schema = probatio.Schema(
            {
                probatio.Required(CONF_ADDRESS, default=address_default): str,
                probatio.Optional(CONF_CHECK_XOR, default=check_default): str,
            }
        )
        return self.async_show_form(
            step_id=step_id,
            data_schema=schema,
            errors=errors,
            description_placeholders=placeholders,
        )

    def _learned_sequence(self, address: int) -> int | None:
        # The fan may ignore a send that repeats the remote's last sequence.
        if self._learned is not None and self._learned.fan_id == address:
            return next_sequence(self._learned.sequence)
        return None

    async def _async_create(self, address: int, check_xor: int) -> ConfigFlowResult:
        if self.source == SOURCE_RECONFIGURE:
            return await self._async_update_address(address, check_xor)
        await self.async_set_unique_id(f"{address:06X}")
        self._abort_if_unique_id_configured()
        data = {
            CONF_ADDRESS: address,
            CONF_CHECK_XOR: check_xor,
            CONF_TRANSMITTER: self._transmitter,
            CONF_RECEIVER: self._receiver,
        }
        if (sequence := self._learned_sequence(address)) is not None:
            data[CONF_SEQUENCE] = sequence
        return self.async_create_entry(title=self._name, data=data)

    async def _async_update_address(self, address: int, check_xor: int) -> ConfigFlowResult:
        """Store the new values and reload; setup migrates entity and device IDs."""
        entry = self._get_reconfigure_entry()
        unique_id = f"{address:06X}"
        if any(other.unique_id == unique_id for other in self._other_entries()):
            return self.async_abort(reason="already_configured")
        data: dict[str, Any] = {CONF_ADDRESS: address, CONF_CHECK_XOR: check_xor}
        if (sequence := self._learned_sequence(address)) is not None:
            data[CONF_SEQUENCE] = sequence
            # The stored sequence wins over the entry data at setup. A loaded fan saves its
            # own sequence when it is unloaded for the reload.
            if entry.state is ConfigEntryState.LOADED:
                entry.runtime_data.device.sequence = sequence
            else:
                await async_store_sequence(self.hass, entry.entry_id, sequence)
        return self.async_update_reload_and_abort(
            entry, unique_id=unique_id, data_updates=data
        )
