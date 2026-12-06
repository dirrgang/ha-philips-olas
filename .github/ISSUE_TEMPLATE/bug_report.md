---
name: Bug report
about: Report a reproducible problem without publishing private data.
---

Issues may be public. Do not include your remote address, check XOR, RF captures,
tokens or unreviewed logs. Replace the prompts below and omit optional sections that
do not apply.

### Environment

- Home Assistant version:
- Philips Olas integration version:
- Installation method: Marketplace or manual
- RF transmitter and receiver (e.g. ESPHome with CC1101, firmware version):
- Fan model (as printed on the fan or remote):

### Observed and expected behavior

What did the fan or Home Assistant do, and what did you expect? All states are assumed:
the fan reports nothing back.

### Reproduction

Smallest steps: which entity or remote button, in which order, and whether the receiver
was configured.

### Logs (optional)

Relevant lines with `custom_components.philips_olas` debug logging, enabled as described
under [Debugging](https://github.com/dirrgang/ha-philips-olas#debugging). The integration
does not log the remote address or check XOR; replace them with placeholders if other
components (e.g. the ESPHome gateway) logged them.

- [ ] I reviewed the report for private information.
