# Instructions for coding agents

Philips Olas is a Home Assistant custom integration that controls Philips Olas ceiling
fans through Home Assistant's `radio_frequency` transmitters and receivers. Read
`README.md` before substantive changes. The radio protocol is documented in
[esphome-philips-olas `docs/protocol.md`](https://github.com/dirrgang/esphome-philips-olas/blob/main/docs/protocol.md);
`codec.py` is a port of that repository's `olas_protocol.h` and `olas_core.h`.

## Layout

- `custom_components/philips_olas/codec.py` – Home Assistant independent core: frame
  encoding and decoding, check XOR, sequence counter, duplicate filter and state
  estimate. Never import `homeassistant` here; `tests/test_codec.py` enforces it.
- `custom_components/philips_olas/runtime.py` – per-fan state shared by the entities:
  sending through the transmitter, following the receiver, persistence.
- `custom_components/philips_olas/*.py` – HA layer: setup (`__init__.py`), flows
  (`config_flow.py`), entities.
- `tests/` – codec tests, an end-to-end test with stub RF entities, label tests.
- `scripts/` – label sync.

## Commands

- `mise run setup` – install pinned tools, sync the locked environment, Git hooks.
- `mise run check` – Ruff, strict mypy, pytest with coverage (run before committing).
- `mise run hooks` – Git hooks on all files (private-data guard, zizmor), also in CI.
- `mise run fix` – apply Ruff fixes and formatting.
- `mise run hassfest` – official hassfest image via Docker.

## Work tracking

- **GitHub issues are the backlog** for bugs, features, maintenance, research and
  verification. Search open and closed issues and PRs before creating one; do not
  create duplicates or ceremonial tickets – a small, self-contained fix can be
  explained in its PR alone.
- An issue states the problem or evidence, the goal, the scope and observable
  acceptance criteria. Distinguish confirmed defects from hypotheses.
- Before working on an issue, read its discussion and linked PRs. Record findings,
  changed scope and handoff information in the issue; the PR description records the
  delivered change and its verification. Keep implementation, release and real-world
  verification distinct; close an issue only when its acceptance criteria are met.
- No local TODO lists, worklogs or status files. If GitHub is unavailable, keep a
  temporary handoff outside the repository and transfer it later.

## Labels

Set labels when creating an issue and review them whenever it is updated: exactly one
`type:`, at least one `area:`, at most one `priority:` and one `size:`. Meanings live
in [`.github/labels.yml`](.github/labels.yml), which the `Labels` workflow applies on
push to `main` (it never deletes labels). Add or rename labels only there, by pull
request.

- `needs:owner-input`: assign the maintainer and state the required decision, approval
  or action at the top of the issue under "Needed from the maintainer".
- `needs:evidence`: name the missing observation or documentation.
- `status:blocked`: record the blocker as a GitHub dependency or name the external
  reason; `status:deferred`: state why. Without `status:` an issue is ready.
- Remove a label, its section and the assignment as soon as the reason is gone.

## Branches and pull requests

- Work on a branch `<agent>/<issue>-<topic>` (e.g. `claude/12-learn-timeout`) and merge
  by pull request; do not push to `main`. Pull requests are squash-merged; required
  checks are `test`, `hassfest`, `hacs` and `Validate PR title`.
- The PR title becomes the commit and must follow Conventional Commits (`feat`, `fix`,
  `docs`, `test`, `refactor`, `perf`, `build`, `ci`, `chore`, `style`, `revert`). Use
  the pull-request template.
- A requested change does not authorize merging, releases or changes to a real Home
  Assistant instance or a real fan.

## Rules

- Behaviour changes need tests. Protocol changes must stay consistent with
  esphome-philips-olas; link the corresponding change or issue there.
- Keep the domain, unique ids, config entry keys and stored data keys stable; changes
  need a config entry or storage version bump with a migration.
- New user-facing texts go into `translations/en.json` and `de.json` – always both.
- All states are assumed: never present an estimate as feedback from the fan.
- Tests must not use the network, a real Home Assistant instance, a real transmitter or
  personal data. Never commit real remote addresses, check values, RF captures or logs
  of real installations; use the synthetic address `123456` and check XOR `70`.
