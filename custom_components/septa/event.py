"""Alert event entity for the SEPTA integration."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from septa_api import Alert

from .coordinator import DATA_ALERTS, SeptaAlertsCoordinator, SeptaConfigEntry, describe_alert
from .entity import SeptaEntity

EVENT_ALERT_STARTED = "alert_started"
EVENT_ALERT_ENDED = "alert_ended"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeptaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the alert event entity."""
    async_add_entities([SeptaAlertEvent(hass.data[DATA_ALERTS], entry)])


class SeptaAlertEvent(SeptaEntity[SeptaAlertsCoordinator], EventEntity):
    """Fires when an alert for the route starts or ends.

    The binary sensors stay on while any alert of their kind is active, so a
    second alert on a route that already has one doesn't flip them; this fires
    for every alert, with its details (including `long_term`) as event data.
    Alerts already active when Home Assistant starts are recorded without
    firing, so a restart doesn't replay every standing detour.
    """

    def __init__(self, coordinator: SeptaAlertsCoordinator, entry: SeptaConfigEntry) -> None:
        """Initialize the event entity."""
        super().__init__(coordinator, entry, "alert")
        self._attr_event_types = [EVENT_ALERT_STARTED, EVENT_ALERT_ENDED]
        self._route = entry.runtime_data.route
        self._direction = entry.runtime_data.direction.name
        self._known: dict[str, Alert] = {}

    async def async_added_to_hass(self) -> None:
        """Record the alerts already active, without firing for them."""
        await super().async_added_to_hass()
        self._known = self._route_alerts()

    def _route_alerts(self) -> dict[str, Alert]:
        return {
            alert.id: alert for alert in self.coordinator.for_route(self._route, self._direction)
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        # A failed fetch keeps the coordinator's previous data, so it can't
        # look like every alert ending.
        current = self._route_alerts()
        now = dt_util.now()
        changes = [(EVENT_ALERT_STARTED, current[i]) for i in current.keys() - self._known.keys()]
        changes += [
            (EVENT_ALERT_ENDED, self._known[i]) for i in self._known.keys() - current.keys()
        ]
        self._known = current
        for event_type, alert in changes:
            detours = self.coordinator.detours_for(alert, self._route, self._direction)
            self._trigger_event(event_type, describe_alert(alert, now, detours))
            # One state write per event, so each reaches automations.
            self.async_write_ha_state()
        if not changes:
            self.async_write_ha_state()
