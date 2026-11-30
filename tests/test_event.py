"""Tests for the SEPTA alert event entity."""

from __future__ import annotations

from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events
from septa_api import SeptaConnectionError

from custom_components.septa.const import DOMAIN
from custom_components.septa.coordinator import DATA_ALERTS
from tests.conftest import make_alert

BUS = {"route_id": "17", "direction_id": 1, "stop_id": "17842"}

STANDING = make_alert(
    {"17"}, "WARNING", "DETOUR", "Construction", alert_id="standing", days=(-75, 290)
)


async def _setup(hass: HomeAssistant) -> str:
    entry = MockConfigEntry(domain=DOMAIN, data=BUS, unique_id="bus", title="bus")
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return er.async_get(hass).async_get_entity_id("event", DOMAIN, "bus_alert")


async def _poll(hass: HomeAssistant, client, alerts) -> None:
    client.async_get_alerts.return_value = alerts
    await hass.data[DATA_ALERTS].async_refresh()
    await hass.async_block_till_done()


def _fired(changes, entity_id: str) -> list[tuple[str, str]]:
    return [
        (e.data["new_state"].attributes["event_type"], e.data["new_state"].attributes["header"])
        for e in changes
        if e.data["entity_id"] == entity_id
        and e.data["new_state"].state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
    ]


async def test_existing_alerts_do_not_fire_at_startup(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [STANDING]
    entity_id = await _setup(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    await _poll(hass, client, [STANDING])

    assert _fired(changes, entity_id) == []
    assert hass.states.get(entity_id).state == STATE_UNKNOWN


async def test_new_long_term_alert_fires_while_another_is_active(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [STANDING]
    entity_id = await _setup(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    closure = make_alert(
        {"17"}, "SEVERE", "MODIFIED_SERVICE", "Stop closed", alert_id="new", days=(0, None)
    )
    await _poll(hass, client, [STANDING, closure])

    assert _fired(changes, entity_id) == [("alert_started", "Stop closed")]
    state = hass.states.get(entity_id)
    assert state.attributes["alert_id"] == "new"
    assert state.attributes["severity"] == "SEVERE"
    assert state.attributes["long_term"] is True
    assert state.attributes["end"] is None


async def test_started_and_ended_in_one_poll_each_fire(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [STANDING]
    entity_id = await _setup(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    crash = make_alert({"17"}, "WARNING", "DETOUR", "Car accident", alert_id="crash")
    tree = make_alert({"17"}, "WARNING", "DETOUR", "Down tree", alert_id="tree")
    other_route = make_alert({"21"}, "WARNING", "DETOUR", "Other route", alert_id="21")
    await _poll(hass, client, [crash, tree, other_route])

    fired = _fired(changes, entity_id)
    assert sorted(fired) == [
        ("alert_ended", "Construction"),
        ("alert_started", "Car accident"),
        ("alert_started", "Down tree"),
    ]


async def test_failed_fetch_does_not_end_alerts(hass: HomeAssistant, client):
    client.async_get_alerts.return_value = [STANDING]
    entity_id = await _setup(hass)
    changes = async_capture_events(hass, EVENT_STATE_CHANGED)

    client.async_get_alerts.side_effect = SeptaConnectionError("down")
    await hass.data[DATA_ALERTS].async_refresh()
    await hass.async_block_till_done()
    client.async_get_alerts.side_effect = None
    await _poll(hass, client, [STANDING])

    assert _fired(changes, entity_id) == []
