"""Tests for SEPTA diagnostics and per-mode icons."""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from septa_api import load_catalog

from custom_components.septa.const import DOMAIN
from tests.conftest import make_alert, make_stop_departure

BUS = {"route_id": "17", "direction_id": 1, "stop_id": "17842"}
SUBWAY = {"route_id": "B1", "direction_id": 1, "stop_id": "32137"}
RAIL = {
    "route_id": "PAO",
    "direction_id": 0,
    "origin_stop_id": "90511",
    "destination_stop_id": "90005",
}


async def _setup(hass: HomeAssistant, data: dict) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=data, unique_id="test", title="test")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize(
    ("data", "icon"),
    [(BUS, "mdi:bus"), (SUBWAY, "mdi:subway-variant"), (RAIL, "mdi:train")],
)
async def test_next_departure_icon_follows_mode(hass: HomeAssistant, client, data, icon):
    await _setup(hass, data)
    entity_id = er.async_get(hass).async_get_entity_id("sensor", DOMAIN, "test_next_departure")
    assert hass.states.get(entity_id).attributes["icon"] == icon


async def test_diagnostics(hass: HomeAssistant, hass_client, client):
    client.async_get_alerts.return_value = [
        make_alert({"17"}, "WARNING", "DETOUR", "Construction"),
        make_alert({"21"}, "WARNING", "DETOUR", "Other route", alert_id="2"),
    ]
    departure = make_stop_departure(8, "live", delay=2)
    client.async_get_stop_departures.return_value = [departure]
    entry = await _setup(hass, BUS)

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    assert diagnostics["entry"]["data"] == BUS
    assert diagnostics["catalog_gtfs_version"] == load_catalog().gtfs_version
    assert diagnostics["septa_api_version"]
    assert diagnostics["route"] == {
        "id": "17",
        "short_name": "17",
        "long_name": "Front-Mkt to 20-Johnston",
        "route_type": 3,
        "feed": "bus",
        "direction": "Southbound",
    }
    (only,) = diagnostics["departures"]["data"]
    assert (only["trip"], only["delay_minutes"], only["realtime"]) == ("live", 2, True)
    assert diagnostics["departures"]["last_update_success"] is True
    assert diagnostics["alerts"]["active_total"] == 2
    assert [a["header"] for a in diagnostics["alerts"]["route"]] == ["Construction"]
