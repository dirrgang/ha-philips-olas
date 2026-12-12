"""Per-fan runtime: sends through an RF transmitter, follows an optional RF receiver."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from collections.abc import Callable
from typing import Any, override

from homeassistant.components.radio_frequency import (
    ModulationType,
    RadioFrequencyCommand,
    RadioFrequencyReceivedSignal,
    async_send_command,
    async_subscribe_receiver,
)
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.storage import Store

from .codec import (
    COPIES,
    FREQUENCY,
    Frame,
    OlasDevice,
    Verdict,
    decode_timings,
    encode_timings,
    function_name,
)
from .const import DOMAIN

# Debug logs end up in public issues: never log the address, the check value, frames or
# raw timings (they encode the address). Frames of other remotes are not described at all.
_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY_S = 5

# Called with the function code and whether it was received (True) or sent (False).
type Listener = Callable[[int, bool], None]


# rf_protocols ships no type information, so mypy sees the base class as Any.
class OlasCommand(RadioFrequencyCommand):  # type: ignore[misc]
    """One Olas frame, sent COPIES times back to back like the original remote."""

    def __init__(self, frame: Frame) -> None:
        super().__init__(
            frequency=FREQUENCY, modulation=ModulationType.OOK, repeat_count=COPIES - 1
        )
        self.frame = frame

    @override
    def get_raw_timings(self) -> list[int]:
        return encode_timings(self.frame)


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


async def async_store_sequence(hass: HomeAssistant, entry_id: str, sequence: int) -> None:
    """Set the stored sequence of a fan that is not loaded; the next setup uses it."""
    store = _store(hass, entry_id)
    data = await store.async_load() or {}
    data["sequence"] = sequence & 0x03
    await store.async_save(data)


async def async_remove_store(hass: HomeAssistant, entry_id: str) -> None:
    """Delete the stored sequence and estimate of a removed fan."""
    await _store(hass, entry_id).async_remove()


class OlasRuntime:
    """State shared by the entities of one fan."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        name: str,
        device: OlasDevice,
        transmitter: str,
        receiver: str | None,
    ) -> None:
        self.hass = hass
        self.name = name  # the entry title, chosen by the user; identifies the fan in logs
        self.device = device
        self.transmitter = transmitter
        self.receiver = receiver
        self.available = False
        self._store = _store(hass, entry_id)
        self._send_lock = asyncio.Lock()
        self._listeners: set[Listener] = set()
        # Called when availability or the estimate changes without a function (correction).
        self._state_listeners: set[Callable[[], None]] = set()
        self._unsub_receiver: Callable[[], None] | None = None
        self._unavailable_logged: set[str] = set()
        # Sends, receiver batches and frame verdicts since setup, for diagnostics.
        self.counts: Counter[str] = Counter()
        self._unsub_tracking: Callable[[], None] | None = None

    async def async_start(self) -> None:
        """Restore the last estimate and sequence, then follow the RF entities."""
        if (data := await self._store.async_load()) is not None:
            estimate = self.device.estimate
            self.device.sequence = data.get("sequence", self.device.sequence) & 0x03
            estimate.fan_on = data.get("fan_on", estimate.fan_on)
            estimate.fan_speed = data.get("fan_speed", estimate.fan_speed)
            estimate.light_on = data.get("light_on", estimate.light_on)
            estimate.white_preset = data.get("white_preset", estimate.white_preset)
        tracked = [self.transmitter] + ([self.receiver] if self.receiver else [])
        self._unsub_tracking = async_track_state_change_event(
            self.hass, tracked, self._on_rf_state_change
        )
        self._update_rf()

    async def async_stop(self) -> None:
        if self._unsub_tracking is not None:
            self._unsub_tracking()
            self._unsub_tracking = None
        self._unsubscribe_receiver()
        await self._store.async_save(self._data())

    @property
    def receiver_subscribed(self) -> bool:
        return self._unsub_receiver is not None

    @callback
    def add_listener(self, listener: Listener) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def add_state_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._state_listeners.add(listener)
        return lambda: self._state_listeners.discard(listener)

    @callback
    def async_set_assumed(
        self,
        *,
        fan_on: bool | None = None,
        fan_speed: int | None = None,
        light_on: bool | None = None,
    ) -> None:
        """Correct the estimate to the observed state. Sends nothing, keeps the sequence."""
        estimate = self.device.estimate
        if fan_on is not None:
            estimate.fan_on = fan_on
        if fan_speed is not None:
            estimate.fan_speed = fan_speed
        if light_on is not None:
            estimate.light_on = light_on
        self.counts["corrected"] += 1
        _LOGGER.debug("%s: assumed state corrected without sending", self.name)
        self._save()
        self._notify_state()

    async def async_send(self, function: int) -> None:
        """Hand one press to the transmitter. Success means submitted, not delivered."""
        async with self._send_lock:
            frame = self.device.frame_for(function)
            _LOGGER.debug(
                "%s: sending %s, sequence %d, through %s",
                self.name,
                function_name(function),
                frame.sequence,
                self.transmitter,
            )
            # The echo can arrive while the transmitter is still sending or right after.
            self.device.note_sent(frame, time.monotonic())
            try:
                await async_send_command(self.hass, self.transmitter, OlasCommand(frame))
            except BaseException as err:
                self.device.note_sent(None, time.monotonic())
                self.counts["send_failed"] += 1
                _LOGGER.debug(
                    "%s: %s did not accept %s, sequence %d: %s: %s",
                    self.name,
                    self.transmitter,
                    function_name(function),
                    frame.sequence,
                    type(err).__name__,
                    err,
                )
                raise
            self.counts["sent"] += 1
            _LOGGER.debug(
                "%s: %s accepted %s, sequence %d",
                self.name,
                self.transmitter,
                function_name(function),
                frame.sequence,
            )
            self.device.note_sent(frame, time.monotonic())
            self.device.commit(function)
        self._save()
        self._notify(function, received=False)

    def _data(self) -> dict[str, Any]:
        estimate = self.device.estimate
        return {
            "sequence": self.device.sequence,
            "fan_on": estimate.fan_on,
            "fan_speed": estimate.fan_speed,
            "light_on": estimate.light_on,
            "white_preset": estimate.white_preset,
        }

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY_S)

    @callback
    def _notify(self, function: int, received: bool) -> None:
        for listener in tuple(self._listeners):
            listener(function, received)

    @callback
    def _notify_state(self) -> None:
        for listener in tuple(self._state_listeners):
            listener()

    @callback
    def _on_rf_state_change(self, event: Event[EventStateChangedData]) -> None:
        self._update_rf()

    def _is_available(self, entity_id: str) -> bool:
        # An RF entity's state is the time of its last signal, or unknown before the first.
        state = self.hass.states.get(entity_id)
        return state is not None and state.state != STATE_UNAVAILABLE

    def _log_availability(self, entity_id: str, available: bool, effect: str) -> None:
        """Log once when an RF entity becomes unavailable and once when it is back."""
        if not available and entity_id not in self._unavailable_logged:
            self._unavailable_logged.add(entity_id)
            _LOGGER.info("%s: %s is unavailable; %s", self.name, entity_id, effect)
        elif available and entity_id in self._unavailable_logged:
            self._unavailable_logged.discard(entity_id)
            _LOGGER.info("%s: %s is available again", self.name, entity_id)

    @callback
    def _update_rf(self) -> None:
        available = self._is_available(self.transmitter)
        self._log_availability(self.transmitter, available, "the fan cannot be controlled")
        if available != self.available:
            self.available = available
            self._notify_state()
        if self.receiver is None:
            return
        receiver_available = self._is_available(self.receiver)
        self._log_availability(
            self.receiver, receiver_available, "presses on the remote are not followed"
        )
        if not receiver_available:
            # Gone or reloaded: the next available state subscribes to the new entity.
            self._unsubscribe_receiver()
        elif self._unsub_receiver is None:
            try:
                self._unsub_receiver = async_subscribe_receiver(
                    self.hass, self.receiver, self._on_signal
                )
            except HomeAssistantError as err:
                _LOGGER.debug("Receiver %s not ready: %s", self.receiver, err)

    @callback
    def _unsubscribe_receiver(self) -> None:
        if self._unsub_receiver is not None:
            self._unsub_receiver()
            self._unsub_receiver = None

    @callback
    def _on_signal(self, signal: RadioFrequencyReceivedSignal) -> None:
        now = time.monotonic()
        frames = decode_timings(signal.timings)
        self.counts["batches"] += 1
        _LOGGER.debug(
            "%s: %s heard %d timings, %d complete frames",
            self.name,
            self.receiver,
            len(signal.timings),
            len(frames),
        )
        for frame in frames:
            verdict = self.device.receive(frame, now)
            self.counts[f"frame {verdict}"] += 1
            self._log_verdict(frame, verdict)
            if verdict is Verdict.ACCEPTED:
                self._save()
                self._notify(frame.function, received=True)

    def _log_verdict(self, frame: Frame, verdict: Verdict) -> None:
        if verdict is Verdict.OTHER_REMOTE:
            _LOGGER.debug("%s: frame dropped: %s", self.name, verdict)
        elif verdict is Verdict.ACCEPTED:
            _LOGGER.debug(
                "%s: press accepted: %s, sequence %d",
                self.name,
                function_name(frame.function),
                frame.sequence,
            )
        else:
            _LOGGER.debug(
                "%s: frame dropped: %s of %s, sequence %d",
                self.name,
                verdict,
                function_name(frame.function),
                frame.sequence,
            )
