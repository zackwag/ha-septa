"""Tests for limiting detour alerts to the direction they affect."""

from __future__ import annotations

from homeassistant.const import EVENT_STATE_CHANGED, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events
from septa_api import Alert, Detour, SeptaConnectionError

from custom_components.septa.const import DOMAIN
from custom_components.septa.coordinator import DATA_ALERTS
from tests.conftest import make_alert

# Route 45: direction 1 is Northbound, 0 Southbound.
NORTHBOUND = {"route_id": "45", "direction_id": 1, "stop_id": "33001"}
SOUTHBOUND = {"route_id": "45", "direction_id": 0, "stop_id": "756"}


def _detour(alert: Alert, direction: str) -> Detour:
    """The feed's detour for `alert`: same route, reason, and start."""
    return Detour(
        route_id="45",
        direction=direction,
        reason=alert.header,
        start_location="11th St & Snyder Ave",
        end_location="11th St & Moore",
        start=alert.active_periods[0][0],
        end=alert.active_periods[0][1],
        message="NB via 11th St",
    )


def _streets_department(alert_id: str = "1") -> Alert:
    # Like route 45's detour on 2026-11-30.
    return make_alert({"45"}, "WARNING", "DETOUR", "Streets Department", alert_id=alert_id)


async def _setup_both(hass: HomeAssistant) -> None:
    for data, unique_id in ((NORTHBOUND, "nb"), (SOUTHBOUND, "sb")):
        entry = MockConfigEntry(domain=DOMAIN, data=data, unique_id=unique_id, title=unique_id)
        entry.add_to_hass(hass)
        await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, platform: str, unique_id: str):
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    return hass.states.get(entity_id)


async def test_one_direction_detour(hass: HomeAssistant, client):
    alert = _streets_department()
    client.async_get_alerts.return_value = [alert]
    client.async_get_detours.return_value = [_detour(alert, "Northbound")]

    await _setup_both(hass)

    northbound = _state(hass, "binary_sensor", "nb_service_alert")
    assert northbound.state == STATE_ON
    assert northbound.attributes["alerts"][0]["detours"] == [
        {"direction": "Northbound", "from": "11th St & Snyder Ave", "to": "11th St & Moore"}
    ]
    southbound = _state(hass, "binary_sensor", "sb_service_alert")
    assert southbound.state == STATE_OFF
    assert southbound.attributes["alerts"] == []


async def test_detour_in_both_directions(hass: HomeAssistant, client):
    alert = _streets_department()
    client.async_get_alerts.return_value = [alert]
    client.async_get_detours.return_value = [
        _detour(alert, "Northbound"),
        _detour(alert, "Southbound"),
    ]

    await _setup_both(hass)

    for unique_id, direction in (("nb", "Northbound"), ("sb", "Southbound")):
        state = _state(hass, "binary_sensor", f"{unique_id}_service_alert")
        assert state.state == STATE_ON
        # Each device lists only its own direction's detour.
        assert [d["direction"] for d in state.attributes["alerts"][0]["detours"]] == [direction]


async def test_unmatched_or_unknown_direction_applies_to_both(hass: HomeAssistant, client):
    unmatched = _streets_department("unmatched")
    looped = make_alert({"45"}, "WARNING", "DETOUR", "Hazard", alert_id="loop")
    client.async_get_alerts.return_value = [unmatched, looped]
    # "Loop" isn't one of route 45's directions, so it can't place the alert.
    client.async_get_detours.return_value = [_detour(looped, "Loop")]

    await _setup_both(hass)

    for unique_id in ("nb", "sb"):
        state = _state(hass, "binary_sensor", f"{unique_id}_service_alert")
        assert [a["alert_id"] for a in state.attributes["alerts"]] == ["unmatched", "loop"]


async def test_detour_feed_failure_keeps_alerts(hass: HomeAssistant, client):
    alert = _streets_department()
    client.async_get_alerts.return_value = [alert]
    client.async_get_detours.return_value = [_detour(alert, "Northbound")]
    await _setup_both(hass)

    client.async_get_detours.side_effect = SeptaConnectionError("down")
    await hass.data[DATA_ALERTS].async_refresh()
    await hass.async_block_till_done()

    # Alerts still update, and the last detours still place the alert.
    assert hass.data[DATA_ALERTS].last_update_success
    assert _state(hass, "binary_sensor", "nb_service_alert").state == STATE_ON
    assert _state(hass, "binary_sensor", "sb_service_alert").state == STATE_OFF


async def test_event_fires_only_for_the_detoured_direction(hass: HomeAssistant, client):
    await _setup_both(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    alert = _streets_department()
    client.async_get_alerts.return_value = [alert]
    client.async_get_detours.return_value = [_detour(alert, "Northbound")]
    await hass.data[DATA_ALERTS].async_refresh()
    await hass.async_block_till_done()

    fired = {
        e.data["entity_id"]: e.data["new_state"].attributes
        for e in changes
        if e.data["entity_id"].startswith("event.")
        and e.data["new_state"].attributes.get("event_type")
    }
    northbound = _state(hass, "event", "nb_alert").entity_id
    assert list(fired) == [northbound]
    assert fired[northbound]["event_type"] == "alert_started"
    assert fired[northbound]["detours"][0]["direction"] == "Northbound"
