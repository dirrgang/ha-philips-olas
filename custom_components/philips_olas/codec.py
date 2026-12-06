"""Philips Olas 41-bit OOK codec and per-fan state, without Home Assistant imports.

Ported from esphome-philips-olas (components/olas/olas_protocol.h and olas_core.h),
whose docs/protocol.md is the canonical protocol description.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

FREQUENCY = 434_000_000
COPIES = 4  # identical frames per press, as the original remote and the ESPHome gateway send
FRAME_TIMINGS = 84  # sync mark and space, then 41 bits as mark/space pairs
BITS = 41
DUPLICATE_WINDOW_S = 0.4
# A receiver that hears its own transmitter reports our frame back. Echoes were seen up to
# 330 ms after the send call; the window leaves room for Wi-Fi and API latency.
OWN_ECHO_WINDOW_S = 1.5

# Index is the fan speed; 0 is off.
SPEED_FUNCTIONS = (0x10, 0x40, 0xAC, 0x9C, 0x20, 0x80, 0x8C)
SPEED_COUNT = 6
LIGHT_ON = 0x7C
LIGHT_OFF = 0xBC
WHITE_PRESETS = (0x6C, 0x64, 0x84)  # warm, neutral, daylight
ACTIONS = {
    "direction": 0x50,
    "sleep": 0x30,
    "timer_1h": 0x1C,
    "timer_3h": 0x18,
    "timer_6h": 0x14,
}
ACTION_FOR_FUNCTION = {function: key for key, function in ACTIONS.items()}
SLEEP = ACTIONS["sleep"]

KNOWN_FUNCTIONS = frozenset(
    (*SPEED_FUNCTIONS, LIGHT_ON, LIGHT_OFF, *WHITE_PRESETS, *ACTIONS.values())
)

FUNCTION_NAMES = {
    SPEED_FUNCTIONS[0]: "fan_off",
    **{function: f"speed_{speed}" for speed, function in enumerate(SPEED_FUNCTIONS) if speed},
    LIGHT_ON: "light_on",
    LIGHT_OFF: "light_off",
    **dict(zip(WHITE_PRESETS, ("white_warm", "white_neutral", "white_daylight"), strict=True)),
    **ACTION_FOR_FUNCTION,
}


def function_name(function: int) -> str:
    """Readable name of a function code for logs; unknown codes as hex."""
    return FUNCTION_NAMES.get(function, f"0x{function:02X}")


class Verdict(StrEnum):
    """What OlasDevice.receive() decided about one frame."""

    ACCEPTED = "accepted"
    OTHER_REMOTE = "other remote"  # another address
    # This address, but the check value does not match the configured check XOR: a wrong
    # check XOR in the configuration, or a frame corrupted in transit.
    WRONG_CHECK = "wrong check value"
    DUPLICATE = "duplicate"  # another copy of a press already followed
    OWN_ECHO = "own echo"  # the frame Home Assistant has just sent


def next_sequence(sequence: int) -> int:
    """The remote counts down modulo 4 once per press."""
    return (sequence + 3) & 0x03


def id_byte_xor(fan_id: int) -> int:
    """Check XOR candidate from the ID bytes; not a proven universal rule."""
    return (fan_id >> 16) ^ ((fan_id >> 8) & 0xFF) ^ (fan_id & 0xFF)


@dataclass(frozen=True)
class Frame:
    """One complete frame; structure only, nothing here validates a device."""

    fan_id: int
    command: int
    check: int

    @property
    def raw(self) -> int:
        return (self.fan_id << 17) | (self.command << 9) | (self.check << 1)

    @property
    def function(self) -> int:
        return self.command & 0xFC

    @property
    def sequence(self) -> int:
        return self.command & 0x03

    @property
    def xor_candidate(self) -> int:
        return self.command ^ self.check


def encode_frame(fan_id: int, function: int, sequence: int, check_xor: int) -> Frame:
    if not (0 <= fan_id <= 0xFFFFFF and 0 <= check_xor <= 0xFF and 0 <= sequence <= 3):
        raise ValueError("Invalid address, check XOR or sequence")
    if function not in KNOWN_FUNCTIONS:
        raise ValueError(f"Unknown function 0x{function:02X}")
    command = (function & 0xFC) | sequence
    return Frame(fan_id, command, command ^ check_xor)


def encode_timings(frame: Frame) -> list[int]:
    """One frame as signed microseconds; the transmitter repeats it COPIES times."""
    timings = [7400, -1090]
    for bit in range(BITS - 1, -1, -1):
        timings.extend((730, -340) if frame.raw & (1 << bit) else (340, -730))
    return timings


def decode_timings(timings: list[int]) -> list[Frame]:
    """Return all complete frames in a receiver batch; ignore noise and partial tails."""
    frames: list[Frame] = []
    start = 0
    while start <= len(timings) - FRAME_TIMINGS:
        if not (6500 <= timings[start] <= 8200 and -1450 <= timings[start + 1] <= -750):
            start += 1
            continue
        raw = 0
        for pos in range(start + 2, start + FRAME_TIMINGS, 2):
            mark, space = timings[pos], timings[pos + 1]
            # The last frame's final space is the receiver's idle marker (about
            # -10000), so the final bit's space is only bounded from below.
            last = pos == start + FRAME_TIMINGS - 2
            one = 600 <= mark <= 850 and -450 <= space <= -250
            zero = 250 <= mark <= 450 and space <= -600 and (last or space >= -900)
            if not (one or zero):
                break
            raw = (raw << 1) | int(one)
        else:
            if raw & 1 == 0:
                frames.append(Frame(raw >> 17, (raw >> 9) & 0xFF, (raw >> 1) & 0xFF))
                start += FRAME_TIMINGS
                continue
        start += 1
    return frames


@dataclass
class Estimate:
    """Commanded or overheard values only: the fan sends no acknowledgement."""

    fan_on: bool = False
    # Last nonzero speed, kept while off. Starts at the lowest speed so a first
    # turn-on is gentle.
    fan_speed: int = 1
    light_on: bool = False
    white_preset: int | None = None


class OlasDevice:
    """Sequence, duplicate filter and state estimate of one fan."""

    def __init__(self, address: int, check_xor: int, sequence: int = 1) -> None:
        self.address = address
        self.check_xor = check_xor
        self.sequence = sequence & 0x03
        self.estimate = Estimate()
        self._last_raw: int | None = None
        self._last_seen = 0.0
        self._sent_raw: int | None = None
        self._sent_at = 0.0

    def frame_for(self, function: int) -> Frame:
        """The frame to send next; call commit() once it was handed to the transmitter."""
        return encode_frame(self.address, function, self.sequence, self.check_xor)

    def note_sent(self, frame: Frame | None, now: float) -> None:
        """Remember a frame handed to the transmitter so its echo is not taken for a press.

        Call when sending starts and again when it has ended; None forgets the frame (the
        send failed). Only this bit-identical frame is dropped within OWN_ECHO_WINDOW_S: a
        remote press of the same function uses the same sequence and is dropped too, any
        other function is followed.
        """
        self._sent_raw = None if frame is None else frame.raw
        self._sent_at = now

    def commit(self, function: int) -> None:
        self.sequence = next_sequence(self.sequence)
        self.apply(function)

    def accept(self, frame: Frame, now: float) -> bool:
        """True for a new press of this fan; see receive()."""
        return self.receive(frame, now) is Verdict.ACCEPTED

    def receive(self, frame: Frame, now: float) -> Verdict:
        """Follow a new press of this fan and say why any other frame was dropped.

        Copies of one press within 400 ms are dropped; another sequence value is a new
        press. The echo of our own frame is dropped too (note_sent).
        """
        if frame.fan_id != self.address:
            return Verdict.OTHER_REMOTE
        if frame.check != frame.command ^ self.check_xor:
            return Verdict.WRONG_CHECK
        if frame.raw == self._last_raw and now - self._last_seen < DUPLICATE_WINDOW_S:
            return Verdict.DUPLICATE
        if frame.raw == self._sent_raw and now - self._sent_at < OWN_ECHO_WINDOW_S:
            return Verdict.OWN_ECHO
        self._last_raw = frame.raw
        self._last_seen = now
        self.sequence = next_sequence(frame.sequence)
        self.apply(frame.function)
        return Verdict.ACCEPTED

    def apply(self, function: int) -> None:
        if function in SPEED_FUNCTIONS:
            speed = SPEED_FUNCTIONS.index(function)
            self.estimate.fan_on = speed != 0
            if speed:
                self.estimate.fan_speed = speed
        elif function == SLEEP:
            self.estimate.fan_on = True  # observed to start a stopped fan; speed unchanged
        elif function in (LIGHT_ON, LIGHT_OFF):
            self.estimate.light_on = function == LIGHT_ON
        elif function in WHITE_PRESETS:
            self.estimate.white_preset = WHITE_PRESETS.index(function)
