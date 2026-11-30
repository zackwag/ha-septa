"""Tests for reconfiguring a route and for routes the catalog no longer has."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from septa_api import load_catalog

from custom_components.septa.const import DOMAIN, ENTITY_KEYS

SOUTHBOUND = {"route_id": "17", "direction_id": 1, "stop_id": "17842"}
NORTHBOUND_STOP = load_catalog().routes["17"].directions[0].stop_ids[5]


async def _setup(hass: HomeAssistant, data: dict, unique_id: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=data, unique_id=unique_id, title=unique_id)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _reconfigure(hass: HomeAssistant, entry: MockConfigEntry, *answers: dict):
    result = await entry.start_reconfigure_flow(hass)
    for answer in answers:
        result = await hass.config_entries.flow.async_configure(result["flow_id"], answer)
    await hass.async_block_till_done()
    return result


def _entities(hass: HomeAssistant, entry: MockConfigEntry) -> dict[str, str]:
    """entity_id -> unique_id for the entry's entities."""
    return {
        e.entity_id: e.unique_id
        for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }


async def test_reconfigure_keeps_entity_ids(hass: HomeAssistant, client):
    entry = await _setup(hass, SOUTHBOUND, "17_1_17842")
    before = _entities(hass, entry)
    assert len(before) == len(ENTITY_KEYS)

    result = await _reconfigure(
        hass, entry, {"route_id": "17"}, {"direction_id": "0"}, {"stop_id": NORTHBOUND_STOP}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data == {"route_id": "17", "direction_id": 0, "stop_id": NORTHBOUND_STOP}
    assert entry.unique_id == f"17_0_{NORTHBOUND_STOP}"
    assert entry.title.startswith("17 Northbound · ")
    after = _entities(hass, entry)
    # Same entities (no orphans, no duplicates), now keyed to the new unique ID.
    assert after.keys() == before.keys()
    assert sorted(after.values()) == sorted(f"{entry.unique_id}_{k}" for k in ENTITY_KEYS)
    for entity_id in after:
        assert hass.states.get(entity_id) is not None


async def test_reconfigure_to_same_stop(hass: HomeAssistant, client):
    entry = await _setup(hass, SOUTHBOUND, "17_1_17842")
    result = await _reconfigure(
        hass, entry, {"route_id": "17"}, {"direction_id": "1"}, {"stop_id": "17842"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == "17_1_17842"


async def test_reconfigure_onto_another_entry(hass: HomeAssistant, client):
    entry = await _setup(hass, SOUTHBOUND, "17_1_17842")
    await _setup(
        hass,
        {"route_id": "17", "direction_id": 0, "stop_id": NORTHBOUND_STOP},
        f"17_0_{NORTHBOUND_STOP}",
    )

    result = await _reconfigure(
        hass, entry, {"route_id": "17"}, {"direction_id": "0"}, {"stop_id": NORTHBOUND_STOP}
    )

    assert result["reason"] == "already_configured"
    assert entry.data == SOUTHBOUND


async def test_route_gone_from_catalog_raises_repair(hass: HomeAssistant, client):
    # Like a pre-2025 trolley route ID after SEPTA renumbered the trolleys.
    entry = await _setup(hass, {"route_id": "10", "direction_id": 0, "stop_id": "416"}, "10_0_416")

    assert entry.state is ConfigEntryState.SETUP_ERROR
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"route_unavailable_{entry.entry_id}")
    assert issue is not None
    assert issue.translation_placeholders["missing"] == "route 10"
    client.async_get_alerts.assert_not_awaited()

    # Reconfiguring onto a current route fixes it and clears the repair.
    result = await _reconfigure(
        hass, entry, {"route_id": "17"}, {"direction_id": "1"}, {"stop_id": "17842"}
    )
    assert result["reason"] == "reconfigure_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"route_unavailable_{entry.entry_id}") is None


async def test_station_gone_from_catalog(hass: HomeAssistant, client):
    data = {
        "route_id": "PAO",
        "direction_id": 0,
        "origin_stop_id": "99999",
        "destination_stop_id": "90005",
    }
    entry = await _setup(hass, data, "PAO_99999_90005")
    assert entry.state is ConfigEntryState.SETUP_ERROR
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"route_unavailable_{entry.entry_id}")
    assert issue.translation_placeholders["missing"] == "stop 99999"

    await hass.config_entries.async_remove(entry.entry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"route_unavailable_{entry.entry_id}") is None
