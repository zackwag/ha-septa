"""Service alert binary sensors for the SEPTA integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from septa_api import Alert

from .const import PROBLEM_SEVERITIES
from .coordinator import (
    DATA_ALERTS,
    SeptaAlertsCoordinator,
    SeptaConfigEntry,
    describe_alert,
    is_long_term,
)
from .entity import SeptaEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeptaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the short-term and long-term alert binary sensors."""
    alerts = hass.data[DATA_ALERTS]
    async_add_entities(
        [
            SeptaAlertSensor(alerts, entry, "service_alert", long_term=False),
            SeptaAlertSensor(alerts, entry, "long_term_problem", long_term=True),
        ]
    )


class SeptaAlertSensor(SeptaEntity[SeptaAlertsCoordinator], BinarySensorEntity):
    """On while the route has a warning or severe alert of one duration class.

    "Service alert" covers alerts lasting up to LONG_TERM_ALERT, like a crash
    detour or a cancelled train; "Long-term problem" covers longer ones, like a
    year-long construction reroute, so they don't keep the first one on for
    months. To be told about each new alert, even while one of these is already
    on, use the alert event entity. Detours SEPTA lists for only the other
    direction are left out; other alerts aren't directional, so both
    directions of a route show them.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(
        self,
        coordinator: SeptaAlertsCoordinator,
        entry: SeptaConfigEntry,
        key: str,
        *,
        long_term: bool,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, key)
        self._route = entry.runtime_data.route
        self._direction = entry.runtime_data.direction.name
        self._long_term = long_term

    def _route_alerts(self) -> list[Alert]:
        now = dt_util.now()
        return [
            alert
            for alert in self.coordinator.for_route(self._route, self._direction)
            if is_long_term(alert, now) == self._long_term
        ]

    @property
    def is_on(self) -> bool:
        """Whether a warning or severe alert of this duration class is in effect."""
        return any(alert.severity in PROBLEM_SEVERITIES for alert in self._route_alerts())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Every active alert of this duration class, including informational ones."""
        now = dt_util.now()
        return {
            "alerts": [
                describe_alert(
                    alert, now, self.coordinator.detours_for(alert, self._route, self._direction)
                )
                for alert in self._route_alerts()
            ]
        }
