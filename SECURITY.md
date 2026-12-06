# Security policy

The integration makes no network requests of its own and stores no credentials. It
sends and receives 434 MHz frames only through the `radio_frequency` transmitter and
receiver entities you select, and stores the remote address, check XOR and sequence
counter of each fan in Home Assistant.

A remote address and check XOR are enough to control the fan from any transmitter in
radio range. Do not post them, RF captures or unreviewed logs in public issues.

To report a vulnerability, use GitHub's private vulnerability reporting:
<https://github.com/dirrgang/ha-philips-olas/security/advisories/new>.
