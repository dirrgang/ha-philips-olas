# Philips Olas for Home Assistant

Custom integration that controls Philips Olas ceiling fans (433 MHz remote)
through Home Assistant's own radio-frequency transmitters and receivers, for
example an ESPHome device with a CC1101 acting as an RF proxy. The fan protocol
lives in Home Assistant; the radio only sends and receives raw timings.

> **Status: early.** Host tests pass against Home Assistant 2026.12. Sending
> through a real RF proxy has not been tested on a fan yet.

## Requirements

- Home Assistant 2026.12 or newer.
- A `radio_frequency` transmitter entity that supports 434 MHz OOK.
- Optional but recommended: a receiver entity on the same frequency. It is
  needed to learn a remote and to follow presses on the original remote.

## Installation

1. In HACS, add `https://github.com/dirrgang/ha-philips-olas` as a custom
   repository of type *Integration* and install **Philips Olas**.
2. Restart Home Assistant.
3. *Settings → Devices & services → Add integration → Philips Olas*.
4. Pick the transmitter and, if available, the receiver.
5. Choose **Learn**: press two different buttons on the fan's remote. Or
   choose **Manual** and enter the remote address (and check XOR, if it does
   not follow the ID-byte rule).

Add the integration once per fan.

## Entities

| Entity | Purpose |
| --- | --- |
| Fan | On/off and six speeds |
| Light | On/off |
| Select *White preset* | Warm, neutral, daylight white |
| Buttons | Toggle direction, sleep mode, timers 1/3/6 h |
| Event *Action* | `…_requested` from Home Assistant, `…_received` from the remote |

## Limitations

- The fan does not report anything. All states are **assumed**: what Home
  Assistant sent or overheard from the remote. There is no brightness or
  direction feedback.
- Home Assistant keeps its own copy of the remote's sequence counter. Without
  a receiver, presses on the original remote are not followed.
- The fan has been observed to ignore the second of two rapid presses on the
  original remote; Home Assistant may still show the second one.
- The check XOR rule is not proven for every remote; enter it manually if
  learning reports something unexpected.
- **Do not control the same fan from this integration and from an
  [esphome-philips-olas](https://github.com/dirrgang/esphome-philips-olas)
  `olas:` device at the same time.** Both keep their own sequence counter.

The radio protocol is documented in
[esphome-philips-olas `docs/protocol.md`](https://github.com/dirrgang/esphome-philips-olas/blob/main/docs/protocol.md).

## Development

```bash
python -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest tests/
```

Tests use synthetic addresses only. Keep real remote addresses, check values
and captures out of this repository.

---

Not affiliated with or endorsed by Philips or Signify. MIT licensed.
