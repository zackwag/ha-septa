"""Tests for SEPTA setup, entities, and the shared alerts coordinator."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from septa_api import SeptaConnectionError

from custom_components.septa.binary_sensor import is_long_term
from custom_components.septa.const import DOMAIN
from custom_components.septa.coordinator import DATA_ALERTS
from tests.conftest import make_alert, make_leg, make_stop_departure, make_trip

BUS = {"route_id": "17", "direction_id": 1, "stop_id": "17842"}
SUBWAY = {"route_id": "B1", "direction_id": 1, "stop_id": "32137"}
RAIL = {
    "route_id": "PAO",
    "direction_id": 0,
    "origin_stop_id": "90511",
    "destination_stop_id": "90005",
}


async def _setup(hass: HomeAssistant, data: dict, unique_id: str = "test") -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data=data, unique_id=unique_id, title=unique_id)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, platform: str, entry: MockConfigEntry, key: str):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.unique_id}_{key}")
    return hass.states.get(entity_id)


async def test_bus_next_departure_skips_cancelled_and_past(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [
        make_alert(effect="NO_SERVICE", severity="WARNING", trip_ids={"cancelled-trip"}),
    ]
    gone = make_stop_departure(-5, "gone")
    cancelled = make_stop_departure(3, "cancelled-trip", cancelled=True)
    live = make_stop_departure(8, "live", delay=2)
    timetable = make_stop_departure(20, "timetable")
    other_direction = make_stop_departure(4, "northbound", direction_id=0)
    client.async_get_stop_departures.return_value = [
        gone,
        cancelled,
        other_direction,
        live,
        timetable,
    ]

    entry = await _setup(hass, BUS)

    _, _, kwargs = client.async_get_stop_departures.mock_calls[0]
    assert kwargs["cancelled_trip_ids"] == {"cancelled-trip"}
    state = _state(hass, "sensor", entry, "next_departure")
    assert dt_util.parse_datetime(state.state) == live.expected
    assert state.attributes["realtime"] is True
    assert state.attributes["delay_minutes"] == 2
    assert state.attributes["destination"] == "20th-Johnston"
    assert [(d["trip"], d["cancelled"]) for d in state.attributes["upcoming"]] == [
        ("cancelled-trip", True),
        ("live", False),
        ("timetable", False),
    ]


async def test_subway_departure_is_marked_timetable(hass: HomeAssistant, client):
    client.async_get_stop_departures.return_value = [make_stop_departure(6, "b1-trip")]
    entry = await _setup(hass, SUBWAY)
    state = _state(hass, "sensor", entry, "next_departure")
    assert state.attributes["realtime"] is False
    assert state.attributes["delay_minutes"] is None


async def test_no_departures(hass: HomeAssistant, client):
    entry = await _setup(hass, BUS)
    state = _state(hass, "sensor", entry, "next_departure")
    assert state.state == "unknown"
    assert state.attributes["upcoming"] == []


async def test_rail_next_departure(hass: HomeAssistant, client):
    partial = "Inbound train #5319 ... is canceled to Suburban Station due to mechanical issues."
    client.async_get_alerts.return_value = [
        make_alert({"PAO"}, "SEVERE", "UNKNOWN_EFFECT", partial),
        make_alert(effect="NO_SERVICE", trip_ids={"PAO9999_20261019_SID1"}, alert_id="2"),
    ]
    # SEPTA keeps listing a train after it was due; it must not be "next".
    phantom = make_trip(make_leg(-15, "5319", delay=0))
    transfer = make_trip(
        make_leg(10, "9584", delay=3, note=partial), make_leg(50, "9719"), connection="Suburban"
    )
    client.async_get_next_to_arrive.return_value = [phantom, transfer]

    entry = await _setup(hass, RAIL)

    args = client.async_get_next_to_arrive.mock_calls[0]
    assert args.args == ("Wayne", "Suburban Station")
    assert args.kwargs["cancelled_trains"] == {"5319": partial, "9999": None}
    state = _state(hass, "sensor", entry, "next_departure")
    first, last = transfer.legs
    assert dt_util.parse_datetime(state.state) == first.departs + timedelta(minutes=3)
    assert state.attributes["scheduled"] == first.departs.isoformat()
    assert state.attributes["arrives"] == last.arrives.isoformat()
    assert state.attributes["trip"] == "9584 → 9719"
    assert state.attributes["line"] == "Paoli/Thorndale"
    assert "destination" not in state.attributes
    assert state.attributes["delay_minutes"] == 3
    assert state.attributes["connection_station"] == "Suburban"
    assert state.attributes["cancellation_note"] == partial
    assert state.attributes["cancelled"] is False


async def test_service_alert(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [
        make_alert({"B1 OWL"}, "SEVERE", "MODIFIED_SERVICE", "Owl shuttle buses"),
        make_alert({"B1"}, "INFO", "UNKNOWN_EFFECT", "Stairway closed", alert_id="2"),
        make_alert({"B2"}, "SEVERE", "MODIFIED_SERVICE", "Other line", alert_id="3"),
    ]
    entry = await _setup(hass, SUBWAY)

    state = _state(hass, "binary_sensor", entry, "service_alert")
    assert state.state == STATE_ON
    assert [a["header"] for a in state.attributes["alerts"]] == [
        "Owl shuttle buses",
        "Stairway closed",
    ]
    assert _state(hass, "binary_sensor", entry, "long_term_problem").state == STATE_OFF


async def test_long_alerts_go_to_long_term_problem(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [
        # Like route 17's 2026-27 construction detour.
        make_alert({"17"}, "WARNING", "DETOUR", "Construction", days=(-75, 290)),
        make_alert({"17"}, "SEVERE", "MODIFIED_SERVICE", "Stop change", "2", days=(-3, None)),
        make_alert({"17"}, "INFO", "UNKNOWN_EFFECT", "Reduced parking", alert_id="3", days=None),
        make_alert({"17"}, "INFO", "UNKNOWN_EFFECT", "Short notice", alert_id="4"),
    ]
    entry = await _setup(hass, BUS)

    long_term = _state(hass, "binary_sensor", entry, "long_term_problem")
    assert long_term.state == STATE_ON
    assert [a["header"] for a in long_term.attributes["alerts"]] == [
        "Construction",
        "Stop change",
        "Reduced parking",
    ]
    assert long_term.attributes["alerts"][1]["end"] is None
    service = _state(hass, "binary_sensor", entry, "service_alert")
    assert service.state == STATE_OFF
    assert [a["header"] for a in service.attributes["alerts"]] == ["Short notice"]


async def test_informational_alerts_leave_sensors_off(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [
        make_alert({"17"}, "INFO", "UNKNOWN_EFFECT", "Reduced parking", days=None),
        make_alert({"17"}, "INFO", "UNKNOWN_EFFECT", "Elevator out", alert_id="2"),
    ]
    entry = await _setup(hass, BUS)
    for key in ("service_alert", "long_term_problem"):
        state = _state(hass, "binary_sensor", entry, key)
        assert state.state == STATE_OFF
        assert len(state.attributes["alerts"]) == 1


@pytest.mark.parametrize(
    ("days", "long_term"),
    [
        ((-1, 2), False),
        ((-10, 20), False),  # exactly 30 days is still short-term
        ((-10, 21), True),
        ((-400, 1), True),  # nearly over, but a long-running alert all the same
        ((-1, None), True),  # no end
        (None, True),  # no period: in effect until SEPTA removes it
    ],
)
def test_is_long_term(days, long_term):
    assert is_long_term(make_alert(days=days), dt_util.now()) is long_term


async def test_entries_share_alerts(hass: HomeAssistant, client):
    first = await _setup(hass, BUS, "first")
    second = await _setup(hass, RAIL, "second")
    assert client.async_get_alerts.await_count == 1
    assert DATA_ALERTS in hass.data

    await hass.config_entries.async_unload(first.entry_id)
    assert DATA_ALERTS in hass.data
    await hass.config_entries.async_unload(second.entry_id)
    assert DATA_ALERTS not in hass.data


async def test_concurrent_setup_fetches_alerts_once(hass: HomeAssistant, client):
    async def slow_alerts():
        await asyncio.sleep(0)  # yield, as a real request would
        return []

    client.async_get_alerts.side_effect = slow_alerts
    for data, unique_id in ((BUS, "first"), (SUBWAY, "second"), (RAIL, "third")):
        MockConfigEntry(domain=DOMAIN, data=data, unique_id=unique_id).add_to_hass(hass)

    assert await async_setup_component(hass, DOMAIN, {})
    await hass.async_block_till_done()

    assert client.async_get_alerts.await_count == 1
    assert all(
        e.state is ConfigEntryState.LOADED for e in hass.config_entries.async_entries(DOMAIN)
    )


async def test_alerts_unavailable_retries_setup(hass: HomeAssistant, client):
    client.async_get_alerts.side_effect = SeptaConnectionError("down")
    entry = await _setup(hass, BUS)
    assert entry.state is ConfigEntryState.SETUP_RETRY
