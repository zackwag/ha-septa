# AGENTS.md

## Project overview

Home Assistant custom integration (HACS) for SEPTA. Python, wraps the `septa-api` client library (zackwag/septa-api) as HA entities: service alert and long-term problem binary sensors, an alert event entity, and a next departure sensor per configured route.

## Setup

```sh
jq -r '.requirements[]' custom_components/septa/manifest.json | xargs pip install ".[test]"
```

Requires Python >= 3.14, the minimum for current Home Assistant.

## Test

```sh
pytest
```

Uses `pytest-homeassistant-custom-component`. Config flow tests run against the real catalog bundled in `septa-api`; SEPTA requests are mocked through the `client` fixture in `tests/conftest.py`.

To validate the manifest and translations like CI does, run hassfest from a `home-assistant/core` checkout:

```sh
python -m script.hassfest --integration-path /path/to/ha-septa/custom_components/septa
```

## Repository structure

- `custom_components/septa/`: the integration
- `custom_components/septa/coordinator.py`: one shared alerts coordinator for all entries (stored in `hass.data`), and one departures coordinator per entry
- `tests/`: pytest suite
- `hacs.json`: HACS metadata

## Design notes

- One config entry per route: a direction and stop for bus, trolley, and subway, or an origin and destination station for Regional Rail.
- Departures read cancellations from the shared alerts coordinator, so each entry keeps a listener on it even if its alert entity is disabled.
- `strings.json` and `translations/en.json` must stay identical.
- `septa-api` is pinned exactly, and only, in `manifest.json`; Home Assistant never upgrades a requirement the installed version already satisfies, so the pin is how a library release reaches users. Each `septa-api` release opens a `fix(deps): bump septa-api to X` PR here automatically; merging it triggers a release.

## Commit and PR conventions

- Commit messages and PR titles must follow [Conventional Commits](https://www.conventionalcommits.org/), optionally with a scope, e.g. `fix(sensor): skip departed trains`.
- This repo squash-merges pull requests only; the PR title becomes the final commit message on `main`.
- release-please manages `CHANGELOG.md` and the version in `manifest.json`; don't edit either by hand.
