"""Codec and per-fan state, without a running Home Assistant. Synthetic IDs only."""

import pytest
from conftest import CHECK_XOR, FAN_ID

from custom_components.philips_olas import codec


def timings_for(function, sequence, copies=1, idle_end=True):
    frame = codec.encode_frame(FAN_ID, function, sequence, CHECK_XOR)
    timings = codec.encode_timings(frame) * copies
    if idle_end:
        timings[-1] = -10000  # ESPHome ends a batch with the idle marker
    return timings


def test_protocol_example():
    frame = codec.encode_frame(FAN_ID, 0x40, 2, CHECK_XOR)
    assert (frame.command, frame.check) == (0x42, 0x32)
    assert codec.id_byte_xor(FAN_ID) == CHECK_XOR


def test_encode_timings_shape():
    timings = codec.encode_timings(codec.encode_frame(FAN_ID, 0x7C, 1, CHECK_XOR))
    assert len(timings) == codec.FRAME_TIMINGS
    assert all((value > 0) == (index % 2 == 0) for index, value in enumerate(timings))


def test_round_trip_every_function_and_sequence():
    for function in codec.KNOWN_FUNCTIONS:
        for sequence in range(4):
            [frame] = codec.decode_timings(timings_for(function, sequence))
            assert (frame.fan_id, frame.function, frame.sequence) == (FAN_ID, function, sequence)
            assert frame.xor_candidate == CHECK_XOR


def test_truncated_batch_with_noise():
    one = codec.encode_timings(codec.encode_frame(FAN_ID, 0x7C, 3, CHECK_XOR))
    batch = [300, -500, 9000, -200, *(one * 5)[:385]]  # receiver cut at 192 symbols
    frames = codec.decode_timings(batch)
    assert len(frames) == 4
    assert {frame.raw for frame in frames} == {frames[0].raw}


def test_noise_only():
    assert codec.decode_timings([500, -500] * 200) == []
    assert codec.decode_timings([]) == []


def test_rejects_invalid_input():
    with pytest.raises(ValueError, match="Invalid address"):
        codec.encode_frame(0x1000000, 0x40, 0, CHECK_XOR)
    with pytest.raises(ValueError, match="Unknown function"):
        codec.encode_frame(FAN_ID, 0xFC, 0, CHECK_XOR)


def test_device_send_advances_sequence_and_estimate():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR, sequence=2)
    frame = device.frame_for(codec.SPEED_FUNCTIONS[3])
    assert frame.sequence == 2
    device.commit(codec.SPEED_FUNCTIONS[3])
    assert device.sequence == 1
    assert (device.estimate.fan_on, device.estimate.fan_speed) == (True, 3)
    device.commit(codec.SPEED_FUNCTIONS[0])
    assert (device.estimate.fan_on, device.estimate.fan_speed) == (False, 3)


def test_device_accepts_presses_and_drops_copies():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR)
    [frame] = codec.decode_timings(timings_for(codec.LIGHT_ON, 0))
    assert device.accept(frame, 10.0)
    assert not device.accept(frame, 10.2)  # copy of the same press
    assert device.estimate.light_on
    assert device.sequence == 3  # follows the remote: next after 0
    [repeat] = codec.decode_timings(timings_for(codec.LIGHT_ON, 3))
    assert device.accept(repeat, 10.3)  # same key again: new sequence, new press
    assert device.accept(frame, 11.0)  # same frame after the window counts again


def test_device_ignores_other_remotes_and_bad_checks():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR)
    other = codec.encode_frame(0x654321, 0x40, 0, CHECK_XOR)
    bad = codec.Frame(FAN_ID, 0x40, 0x00)
    assert not device.accept(other, 1.0)
    assert not device.accept(bad, 1.0)
    assert device.estimate.fan_on is False


def test_device_white_preset_and_sleep():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR)
    device.commit(codec.WHITE_PRESETS[1])
    assert device.estimate.white_preset == 1
    device.commit(codec.SLEEP)
    assert device.estimate.fan_on
    assert device.estimate.fan_speed == 1


def test_codec_has_no_home_assistant_imports():
    """The codec stays a pure port of the ESPHome component (AGENTS.md)."""
    import ast
    import pathlib

    tree = ast.parse(pathlib.Path(codec.__file__).read_text(encoding="utf-8"))
    modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    } | {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any(module.split(".")[0] == "homeassistant" for module in modules)


def test_own_echo_is_dropped_within_window():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR, sequence=2)
    frame = device.frame_for(codec.ACTIONS["direction"])
    device.note_sent(frame, 10.0)
    device.commit(codec.ACTIONS["direction"])
    assert not device.accept(frame, 10.0 + codec.OWN_ECHO_WINDOW_S - 0.01)
    assert device.sequence == 1  # advanced once, by the send
    # A different function in the window is a press on the remote.
    other = codec.encode_frame(FAN_ID, codec.SLEEP, frame.sequence, CHECK_XOR)
    assert device.accept(other, 10.5)
    # The same frame after the window is a press on the remote again.
    assert device.accept(frame, 10.0 + codec.OWN_ECHO_WINDOW_S + 0.01)


def test_note_sent_none_forgets_the_frame():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR, sequence=2)
    frame = device.frame_for(codec.LIGHT_ON)
    device.note_sent(frame, 10.0)
    device.note_sent(None, 10.1)  # the send failed
    assert device.accept(frame, 10.2)


def test_receive_says_why_a_frame_was_dropped():
    device = codec.OlasDevice(FAN_ID, CHECK_XOR, sequence=2)
    sent = device.frame_for(codec.LIGHT_ON)
    device.note_sent(sent, 10.0)
    device.commit(codec.LIGHT_ON)
    other = codec.encode_frame(0x654321, codec.LIGHT_ON, 0, CHECK_XOR)
    bad = codec.Frame(FAN_ID, 0x40, 0x00)
    press = codec.encode_frame(FAN_ID, codec.SLEEP, 1, CHECK_XOR)
    assert device.receive(other, 10.1) is codec.Verdict.OTHER_REMOTE
    assert device.receive(bad, 10.1) is codec.Verdict.OTHER_REMOTE
    assert device.receive(sent, 10.1) is codec.Verdict.OWN_ECHO
    assert device.receive(press, 10.2) is codec.Verdict.ACCEPTED
    assert device.receive(press, 10.3) is codec.Verdict.DUPLICATE


def test_function_names():
    assert codec.function_name(codec.SPEED_FUNCTIONS[0]) == "fan_off"
    assert codec.function_name(codec.SPEED_FUNCTIONS[6]) == "speed_6"
    assert codec.function_name(codec.WHITE_PRESETS[2]) == "white_daylight"
    assert codec.function_name(codec.ACTIONS["timer_3h"]) == "timer_3h"
    assert codec.function_name(0xF8) == "0xF8"
    assert {codec.function_name(f) for f in codec.KNOWN_FUNCTIONS} == set(
        codec.FUNCTION_NAMES.values()
    )
    assert len(codec.FUNCTION_NAMES) == len(codec.KNOWN_FUNCTIONS)
