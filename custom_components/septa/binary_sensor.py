"""Service alert binary sensors for the SEPTA integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util
from septa_api import Alert

from .const import LONG_TERM_ALERT, PROBLEM_SEVERITIES
from .coordinator import DATA_ALERTS, SeptaAlertsCoordinator, SeptaConfigEntry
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


def _current_period(alert: Alert, now: datetime) -> tuple[datetime | None, datetime | None]:
    """The active period in effect at `now`; (None, None) if the alert has none."""
    return next(
        (
            (start, end)
            for start, end in alert.active_periods
            if (start is None or start <= now) and (end is None or now < end)
        ),
        (None, None),
    )


def is_long_term(alert: Alert, now: datetime) -> bool:
    """Whether the alert's current active period runs longer than LONG_TERM_ALERT.

    Open-ended alerts, and alerts with no active period at all (in effect until
    SEPTA removes them), count as long-term.
    """
    start, end = _current_period(alert, now)
    return end is None or end - (start or now) > LONG_TERM_ALERT


class SeptaAlertSensor(SeptaEntity[SeptaAlertsCoordinator], BinarySensorEntity):
    """On while the route has a warning or severe alert of one duration class.

    "Service alert" covers alerts lasting up to LONG_TERM_ALERT, like a crash
    detour or a cancelled train; "Long-term problem" covers longer ones, like a
    year-long construction reroute, so they don't keep the first one on for
    months. SEPTA's route alerts aren't directional, so both directions of a
    route show the same alerts.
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
        self._route_id = entry.runtime_data.route.id
        self._long_term = long_term

    def _route_alerts(self) -> list[Alert]:
        now = dt_util.now()
        return [
            alert
            for alert in self.coordinator.data or []
            # Overnight service has its own route IDs ("B1 OWL", "L1 OWL").
            if any(
                r == self._route_id or r.startswith(f"{self._route_id} ") for r in alert.route_ids
            )
            and is_long_term(alert, now) == self._long_term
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
                {
                    "header": alert.header,
                    "description": alert.description,
                    "severity": alert.severity,
                    "effect": alert.effect,
                    "cause": alert.cause,
                    "url": alert.url,
                    "end": end.isoformat() if (end := _current_period(alert, now)[1]) else None,
                }
                for alert in self._route_alerts()
            ]
        }
