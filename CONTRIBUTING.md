# Contributing

1. Install [mise](https://mise.jdx.dev/) and run `mise run setup` in a Linux or WSL
   checkout (Home Assistant's test harness does not run on native Windows).
2. Make focused changes with type annotations; keep `codec.py` free of Home Assistant
   imports.
3. Run `mise run check` (Ruff, strict mypy, pytest with the coverage floor from
   `pyproject.toml`) and `mise run hooks` (the Git hooks CI runs: a guard against
   committing Home Assistant storage, secrets, logs, diagnostics downloads or the
   `local/` capture folder, private key detection, file checks and zizmor for
   workflows). `mise run fix` applies formatting. `mise run hassfest` validates the
   integration with Docker.
4. Add tests for behaviour changes and update the README.

## Issues and pull requests

Open work is tracked in GitHub issues with the labels from
[`.github/labels.yml`](.github/labels.yml); the rules are in [AGENTS.md](AGENTS.md).
Work on a branch and open a pull request using the template. Pull requests are
squash-merged and the PR title becomes the commit on `main`, so give it a
[Conventional Commits](https://www.conventionalcommits.org/) title such as
`fix(config-flow): …` or `feat(entities)!: …`. A pull request can be merged once it is
up to date with `main` and the checks `test`, `hassfest`, `hacs` and
`Validate PR title` pass.

## Tests

- `tests/test_codec.py` – frame codec, sequence counter and state estimate, pure
  Python.
- `tests/test_integration.py` – config flow (learn and manual), entities and following
  the remote in Home Assistant (`pytest-homeassistant`, Home Assistant's own test
  package) with a stub transmitter and receiver.
- `tests/test_labels.py` – the label definition.

`pytest-homeassistant` is released with every Home Assistant version and pins it
exactly; the version in `uv.lock` is the tested one. Dependabot moves it forward after
the 7-day cooldown, so it can briefly lag behind the newest release. Keep it at or
above the supported minimum (2026.12, `hacs.json`).

## Privacy

Tests and issues use synthetic data only (the protocol example uses address `123456`
and check XOR `70`). Do not commit or post real remote addresses, check values, RF
captures or unreviewed logs; keep them in the ignored `local/` folder.

## Releases

Releases are cut by merging the release PR that release-please keeps open
(`.github/workflows/release.yml`). It bumps `pyproject.toml`, `manifest.json` and
`uv.lock` together and writes `CHANGELOG.md` from the Conventional Commit titles of the
merged pull requests; merging it creates the `vX.Y.Z` tag and GitHub release that the
Marketplace installs. Do not bump versions or tag by hand. To correct a merged entry,
add a `BEGIN_COMMIT_OVERRIDE` … `END_COMMIT_OVERRIDE` block with the corrected message
to the merged pull request's description before the release.

The workflow runs once the repository variable `APP_CLIENT_ID` and the secret
`APP_PRIVATE_KEY` of the release GitHub App exist (same App as
home-assistant-facilioo and home-assistant-cycling-gear-advisor, with Contents and Pull
requests write access). The manifest starts empty, so the first release PR proposes
0.1.0.
