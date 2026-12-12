# Philips Olas for Home Assistant

[![Release](https://img.shields.io/github/v/release/dirrgang/ha-philips-olas)](https://github.com/dirrgang/ha-philips-olas/releases/latest)
[![Marketplace: custom repository](https://img.shields.io/badge/Marketplace-custom%20repository-41BDF5.svg)](#installation)
[![Home Assistant 2026.12+](https://img.shields.io/badge/Home%20Assistant-2026.12%2B-41BDF5?logo=homeassistant&logoColor=white)](#requirements)
[![Home Assistant validation](https://github.com/dirrgang/ha-philips-olas/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/dirrgang/ha-philips-olas/actions/workflows/validate.yml)
[![CI](https://github.com/dirrgang/ha-philips-olas/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/dirrgang/ha-philips-olas/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/dirrgang/ha-philips-olas/blob/main/LICENSE)

**Control Philips Olas ceiling fans (433 MHz remote) from Home Assistant, through Home
Assistant's own radio-frequency transmitters and receivers.**

[Requirements](#requirements) · [Gateway](#gateway) · [Installation](#installation) ·
[Setup](#setup) · [Entities](#entities) · [Examples](#examples) ·
[Limitations](#limitations) · [Troubleshooting](#troubleshooting) · [Removal](#removal)

The fan protocol lives in Home Assistant; the radio only sends and receives raw timings.
Any `radio_frequency` transmitter that supports 434 MHz OOK works, for example an
ESPHome device with a CC1101 acting as an RF proxy ([gateway](#gateway)).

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

## Use cases

- **Control a fan without its remote:** from the dashboard, by voice through an
  assistant, or from automations such as temperature, presence or time of day.
- **Keep Home Assistant and the remote in step:** with a receiver, a press on the remote
  updates the fan and light state, so dashboards and automations see the change.
- **React to the remote:** the *Action* event fires for direction, sleep and timer
  presses on the remote, e.g. to toggle a second fan along with the first.
- **Several fans:** add one entry per fan; one gateway can serve all of them.

## Supported devices

- **Fans:** Philips Olas ceiling fans with the 433 MHz remote. Tested with two fans and
  their remotes ([#4](https://github.com/dirrgang/ha-philips-olas/issues/4)): speeds,
  off, light, white presets, direction and sleep mode reacted on the fan; the timers are
  sent like the remote's own frames but their effect was not verified. Other models
  with the same remote protocol may work; please report results.
- **Radio:** any `radio_frequency` transmitter (and optionally receiver) for 434 MHz
  OOK. Tested with the [gateway](#gateway) below.

## Requirements

- Home Assistant **2026.12** or newer.
- A `radio_frequency` transmitter entity that supports 434 MHz OOK, for example the
  [gateway](#gateway) below.
- Optional but recommended: a receiver entity on the same frequency. It is needed to
  learn a remote and to follow presses on the original remote.

## Gateway

The tested gateway is an ESP32 with a CC1101 module running plain ESPHome (2026.10.1 or
newer) as an RF proxy; no custom firmware component is needed. Start from the
configuration the ESPHome Device Builder created for your board (Wi-Fi, API, OTA) and
add:

```yaml
spi:
  clk_pin: GPIO7
  mosi_pin: GPIO11
  miso_pin: GPIO9

cc1101:
  cs_pin: GPIO12
  frequency: 434MHz
  modulation_type: ASK/OOK

remote_transmitter:
  id: rf_tx
  pin: GPIO5 # CC1101 GDO0
  carrier_duty_percent: 100%
  non_blocking: true
  # The CC1101 is half-duplex: transmit mode for the burst, then back to receive.
  on_transmit:
    then:
      - cc1101.begin_tx
  on_complete:
    then:
      - cc1101.begin_rx

remote_receiver:
  id: rf_rx
  pin: GPIO3 # CC1101 GDO2
  # A 10 ms gap ends a batch, so all copies of one press arrive together.
  filter: 50us
  idle: 10ms

radio_frequency:
  - platform: ir_rf_proxy
    name: "RF Transmitter"
    frequency: 434MHz
    remote_transmitter_id: rf_tx
  - platform: ir_rf_proxy
    name: "RF Receiver"
    frequency: 434MHz
    remote_receiver_id: rf_rx
```

- **Keep** the `on_transmit`/`on_complete` switching and the receiver's `filter`/`idle`
  values: without the switching the radio stops receiving or sending, and other batch
  settings can split or merge presses.
- **Pins** are those of the tested ESP32-S2 Mini; wiring and the 3.3 V supply of the
  CC1101 are described in the
  [esphome-philips-olas hardware guide](https://github.com/dirrgang/esphome-philips-olas/blob/main/docs/hardware.md).
  Other ESP32 variants should work but are untested.
- The same radio settings are also available as the `olas-cc1101.yaml` and
  `olas-rf-proxy.yaml` packages of
  [esphome-philips-olas](https://github.com/dirrgang/esphome-philips-olas) (transmitter
  id `olas_tx` and entity names "RF Gateway Transmitter"/"RF Gateway Receiver" there).
- **Other entity names** in ESPHome create new entities in Home Assistant. Select them
  with **Reconfigure** on the Philips Olas entry ([Setup](#setup)).

**Protocol on the ESP instead?** esphome-philips-olas also provides an `olas:` ESPHome
component that runs the fan protocol on the gateway itself, independent of Home
Assistant. One gateway can serve fans of both kinds, but never control the same fan
from both (see [Limitations](#limitations)).

<!-- ha-marketplace:exclude-start -->
## Installation

### From the Marketplace (recommended)

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=dirrgang&repository=ha-philips-olas&category=integration)

Philips Olas isn't in the Marketplace catalog yet, so it's added as a custom repository.
This needs the Marketplace's GitHub connection.

1. Select the button above and confirm adding the repository. Or open
   **Settings → Marketplace** and add `dirrgang/ha-philips-olas` as a custom repository
   of the type **Integration**.
2. Open **Philips Olas** in the Marketplace and install it.
3. Restart Home Assistant if the Marketplace asks for it.

### Manual installation

Download the [latest release](https://github.com/dirrgang/ha-philips-olas/releases/latest),
copy the `custom_components/philips_olas` folder into the `custom_components` folder of
your Home Assistant configuration, and restart Home Assistant.

<!-- ha-marketplace:exclude-end -->
## Setup

[![Open your Home Assistant instance and start setting up Philips Olas.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=philips_olas)

1. Go to **Settings → Devices & services → Add integration** and search for
   **Philips Olas**.
2. Pick the transmitter and, if available, the receiver.
3. Choose **Learn from the remote** and press SPEED 1, then SPEED 2 on the fan's remote.
   Or choose **Enter the address** and enter the remote address (and the check value,
   if it does not follow the address-byte rule).

| Field | Meaning |
| --- | --- |
| Name | Name of the fan's device; entity names are derived from it. |
| RF transmitter | `radio_frequency` transmitter for 434 MHz OOK. Required. |
| RF receiver | Optional receiver on the same frequency. Needed to learn the remote and to follow presses on it; without it, the remote's presses are not seen. |
| Address | The remote's address, 6 hexadecimal digits (a `0x` prefix is accepted). Filled in when learning. |
| Check value | 2 hexadecimal digits. Filled in when learning; leave empty to use the XOR of the address bytes, which matched every remote checked so far but is not proven. |

Add the integration once per fan. To change a fan later, select **⋮ → Reconfigure** on
the entry; entities, history and automations are kept:

- **RF transmitter and receiver**, e.g. after replacing or reflashing the gateway. The
  address, check value and sequence are kept.
- **Remote address and check value**, e.g. after a wrong check value or with a new remote.
  Learn it from the remote or enter it, as in the setup. A learned remote also sets the
  sequence; the fan and light state are kept.

## Entities

| Entity | Purpose |
| --- | --- |
| Fan | On/off and six speeds |
| Light | On/off |
| Select *White preset* | Warm, neutral, daylight white |
| Buttons | Toggle direction, sleep mode, timers 1/3/6 h |
| Event *Action* | `…_requested` from Home Assistant, `…_received` from the remote |

Event types of *Action*: `direction_requested`, `direction_received`, `sleep_requested`,
`sleep_received`, `timer_1h_requested`, `timer_1h_received` and the same for `timer_3h`
and `timer_6h`. The timer buttons are disabled by default; enable them on the device page
if you use them.

### How the state is updated

The fan sends nothing back, so every state is **assumed**:

- After a command from Home Assistant, the state shows what was handed to the
  transmitter; whether the fan received it is unknown.
- With a receiver, a press on the original remote updates the state as soon as it is
  heard, and stateless buttons fire a `…_received` event. Presses that the receiver
  misses, or that the fan ignores, make the state wrong until the next command or a
  correction.
- Direction, sleep mode and timers have no state at all, only events.
- The state and the sequence counter are kept across restarts.
- If the shown state is wrong, correct it with the action
  [`philips_olas.set_assumed_state`](#action-set-assumed-state) instead of sending a
  command.

### Action: set assumed state

`philips_olas.set_assumed_state` sets what Home Assistant **assumes** about the fan or
its light to what you observe. It sends nothing to the fan and does not change the
sequence counter; it only changes Home Assistant's assumption, which is kept across
restarts like any other state.

| Field | Fan | Light |
| --- | --- | --- |
| `is_on` | On or off; turning on keeps the last speed | On or off (required) |
| `percentage` | Speed as in `fan.set_percentage`; `0` means off | Not allowed |

At least one field is required; `is_on: false` with a nonzero percentage, or
`is_on: true` with `0`, is rejected. Targets must be fans or lights of this
integration; if one target is invalid, none is changed. Direction, sleep mode, timers
and the white preset cannot be corrected: the first three have no state, and the
white preset is never reported.

```yaml
action: philips_olas.set_assumed_state
target:
  entity_id: fan.living_room
data:
  percentage: 50
```

## Examples

Entity IDs below assume a fan named *Living room*; use your own.

Toggle the direction of a second fan when the direction button of the first fan's remote
is pressed:

```yaml
triggers:
  - trigger: state
    entity_id: event.living_room_action
conditions:
  - condition: state
    entity_id: event.living_room_action
    attribute: event_type
    state: direction_received
actions:
  - action: button.press
    target:
      entity_id: button.bedroom_toggle_direction
```

Run the fan at speed 2 of 6 (33 %) when it gets warm:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.living_room_temperature
    above: 26
actions:
  - action: fan.set_percentage
    target:
      entity_id: fan.living_room
    data:
      percentage: 33
```

Turn the fan and its light off when everyone has left:

```yaml
triggers:
  - trigger: state
    entity_id: zone.home
    to: "0"
actions:
  - action: fan.turn_off
    target:
      entity_id: fan.living_room
  - action: light.turn_off
    target:
      entity_id: light.living_room_light
```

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

## Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| All entities of a fan are unavailable | The RF transmitter is unavailable, e.g. the gateway is offline | Check the gateway in its own integration; the log says when it becomes unavailable and when it is back |
| Repair *RF transmitter (or receiver) of … not found* | The RF entity was removed or renamed, e.g. after reflashing the gateway | **Reconfigure → RF transmitter and receiver** |
| Home Assistant shows the change, the fan does not react | Out of radio range, interference, or wrong address or check value | Move the gateway closer; check the address with [debug logging](#debugging); learn the remote again with **Reconfigure** |
| Presses on the remote are not shown | No receiver configured, missed reception, or a wrong check value | [Debug logging](#debugging) shows every batch and why a frame was dropped |
| A press of the same button right after Home Assistant sent it is not shown | Within 1.5 s it is identical to Home Assistant's own frame and dropped as `own echo` | Press again after a moment ([Limitations](#limitations)) |
| The state differs from the fan | All states are assumed; a press was missed or ignored by the fan | Correct it with [`philips_olas.set_assumed_state`](#action-set-assumed-state) (sends nothing), or send the wanted state from Home Assistant |
| Learning finds no remote | Remote out of range, presses too fast, or the remote is already configured for another fan | Press SPEED 1, then SPEED 2 a few seconds apart close to the receiver, or enter the address |

## Debugging

Without debug logging, the integration only logs at info level when an RF transmitter
or receiver becomes unavailable and when it is back, and warns when a configured
receiver no longer exists.

To see why a command or a press on the remote had no effect, enable debug logging in
`configuration.yaml` and restart Home Assistant:

```yaml
logger:
  logs:
    custom_components.philips_olas: debug
```

The log (**Settings → System → Logs**) then shows, per fan:

- every send: the function and sequence, and whether the transmitter accepted it or
  raised an error;
- every batch from the receiver: the number of timings and of complete frames;
- every frame: `press accepted`, or dropped as `other remote` (another address),
  `wrong check value` (this address, but the check value does not match), `duplicate`
  (another copy of a press already followed) or `own echo` (the frame Home Assistant
  has just sent).

A batch with timings but no complete frame points to reception problems. If every press
on the remote is dropped as `wrong check value`, the configured check value is wrong:
correct it with **Reconfigure → Remote address and check value**. The log never
contains the remote address, the check value or raw timings, and frames of other remotes
are not described. Still read the log before posting it: it contains your entity and
fan names. Remove the `logger` entry again afterwards.

## Removal

1. Go to **Settings → Devices & services → Philips Olas**. For each fan, select
   **⋮ → Delete** on its entry. This removes its device and entities, and the stored
   sequence and fan and light state. Automations that use the entities stop working.
2. To remove the integration itself, remove **Philips Olas** in **Settings →
   Marketplace**, or delete the `custom_components/philips_olas` folder after a manual
   installation, and restart Home Assistant.
3. Remove the `logger` entry for `custom_components.philips_olas` if you added one
   ([Debugging](#debugging)).

The RF gateway and its entities are not changed; they belong to their own integration
(e.g. ESPHome). The fan itself stores nothing and keeps working with its remote.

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
