"""Service alert binary sensor for the SEPTA integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from septa_api import Alert

from .const import PROBLEM_SEVERITIES
from .coordinator import DATA_ALERTS, SeptaAlertsCoordinator, SeptaConfigEntry
from .entity import SeptaEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeptaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the service alert binary sensor."""
    async_add_entities([SeptaServiceAlertSensor(hass.data[DATA_ALERTS], entry)])


class SeptaServiceAlertSensor(SeptaEntity[SeptaAlertsCoordinator], BinarySensorEntity):
    """On while the route has a detour or disruption.

    SEPTA's route alerts aren't directional, so both directions of a route show
    the same alerts.
    """

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: SeptaAlertsCoordinator, entry: SeptaConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, "service_alert")
        self._route_id = entry.runtime_data.route.id

    def _route_alerts(self) -> list[Alert]:
        # Overnight service has its own route IDs ("B1 OWL", "L1 OWL").
        return [
            alert
            for alert in self.coordinator.data or []
            if any(
                r == self._route_id or r.startswith(f"{self._route_id} ") for r in alert.route_ids
            )
        ]

    @property
    def is_on(self) -> bool:
        """Whether a warning or severe alert is in effect."""
        return any(alert.severity in PROBLEM_SEVERITIES for alert in self._route_alerts())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Every active alert for the route, including informational ones."""
        return {
            "alerts": [
                {
                    "header": alert.header,
                    "description": alert.description,
                    "severity": alert.severity,
                    "effect": alert.effect,
                    "cause": alert.cause,
                    "url": alert.url,
                    "end": next((end.isoformat() for _, end in alert.active_periods if end), None),
                }
                for alert in self._route_alerts()
            ]
        }
