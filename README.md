# Philips Olas for Home Assistant

[![Release](https://img.shields.io/github/v/release/dirrgang/ha-philips-olas)](https://github.com/dirrgang/ha-philips-olas/releases/latest)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](#installation)
[![Home Assistant 2026.12+](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-41BDF5?logo=homeassistant&logoColor=white)](#requirements)
[![Home Assistant validation](https://github.com/dirrgang/ha-philips-olas/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/dirrgang/ha-philips-olas/actions/workflows/validate.yml)
[![CI](https://github.com/dirrgang/ha-philips-olas/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dirrgang/ha-philips-olas/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/dirrgang/ha-philips-olas/blob/main/LICENSE)

**Control Philips Olas ceiling fans (433 MHz remote) from Home Assistant, through Home
Assistant's own radio-frequency transmitters and receivers.**

[Requirements](#requirements) · [Installation](#installation) · [Setup](#setup) ·
[Entities](#entities) · [Limitations](#limitations)

The fan protocol lives in Home Assistant; the radio only sends and receives raw timings.
Any `radio_frequency` transmitter that supports 434 MHz OOK works, for example an
ESPHome device with a CC1101 acting as an RF proxy.

> [!WARNING]
> **Status: early.** Host tests pass against Home Assistant 2026.12. Sending through a
> real RF proxy has not been tested on a fan yet.

## Highlights

- **No fan-specific firmware:** uses the `radio_frequency` entities Home Assistant
  already has, instead of a dedicated ESPHome component for the fan.
- **Learns your remote:** press two buttons on the original remote and the address and
  check value are filled in. Manual entry works without a receiver.
- **Follows the original remote:** with a receiver, presses on the remote update the
  fan and light state in Home Assistant and fire events for automations.
- **Fan, light and more:** six speeds, light on/off, white presets, direction, sleep
  mode and timers.
- **English and German.**

## Requirements

- Home Assistant **2026.12** or newer.
- A `radio_frequency` transmitter entity that supports 434 MHz OOK.
- Optional but recommended: a receiver entity on the same frequency. It is needed to
  learn a remote and to follow presses on the original remote.

## Installation

### With HACS (recommended)

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=dirrgang&repository=ha-philips-olas&category=integration)

Philips Olas isn't in the default HACS catalog, so it's added as a custom repository.

1. Select the button above and confirm adding the repository. Or open **HACS**, select
   **⋮ → Custom repositories**, enter `https://github.com/dirrgang/ha-philips-olas` and
   choose **Integration**.
2. Open **Philips Olas** in HACS and select **Download**.
3. Restart Home Assistant.

### Manual installation

Download the [latest release](https://github.com/dirrgang/ha-philips-olas/releases/latest),
copy the `custom_components/philips_olas` folder into the `custom_components` folder of
your Home Assistant configuration, and restart Home Assistant.

## Setup

[![Open your Home Assistant instance and start setting up Philips Olas.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=philips_olas)

1. Go to **Settings → Devices & services → Add integration** and search for
   **Philips Olas**.
2. Pick the transmitter and, if available, the receiver.
3. Choose **Learn from the remote** and press SPEED 1, then SPEED 2 on the fan's remote.
   Or choose **Enter the address** and enter the remote address (and the check value,
   if it does not follow the address-byte rule).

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

- The fan does not report anything. All states are **assumed**: what Home Assistant
  sent or overheard from the remote. There is no brightness or direction feedback.
- Home Assistant keeps its own copy of the remote's sequence counter. Without a
  receiver, presses on the original remote are not followed.
- The fan has been observed to ignore the second of two rapid presses on the original
  remote; Home Assistant may still show the second one.
- If the receiver also hears the transmitter, Home Assistant ignores its own frame for
  1.5 seconds after sending. A press of the **same** button on the original remote within
  that time is identical to it and is not followed; other buttons are.
- The check XOR rule is not proven for every remote; enter it manually if learning
  reports something unexpected.
- **Do not control the same fan from this integration and from an
  [esphome-philips-olas](https://github.com/dirrgang/esphome-philips-olas) `olas:`
  device at the same time.** Both keep their own sequence counter.

The radio protocol is documented in
[esphome-philips-olas `docs/protocol.md`](https://github.com/dirrgang/esphome-philips-olas/blob/main/docs/protocol.md).

## Privacy

- The integration doesn't connect to the internet. It only uses the RF transmitter and
  receiver entities you select.
- There's no account, no telemetry and no analytics. The remote address, check value
  and sequence counter are stored in Home Assistant.
- A remote address and check value are enough to control the fan from any transmitter
  in radio range. Don't post them publicly.

## Help and contributing

- **Something isn't working?**
  [Open an issue](https://github.com/dirrgang/ha-philips-olas/issues/new/choose). Never
  post your remote address, check value, RF captures or unchecked logs.
- **Security issue?** Report it privately as described in
  [SECURITY.md](https://github.com/dirrgang/ha-philips-olas/blob/main/SECURITY.md).
- **What's new?** See the
  [changelog](https://github.com/dirrgang/ha-philips-olas/blob/main/CHANGELOG.md) and the
  [releases](https://github.com/dirrgang/ha-philips-olas/releases).
- **Want to contribute?** See
  [CONTRIBUTING.md](https://github.com/dirrgang/ha-philips-olas/blob/main/CONTRIBUTING.md).

---

This is a community-maintained project, not affiliated with or endorsed by Philips or
Signify, licensed under the
[MIT License](https://github.com/dirrgang/ha-philips-olas/blob/main/LICENSE).
