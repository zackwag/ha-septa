"""Next departure sensor for the SEPTA integration."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import UPCOMING_DEPARTURES
from .coordinator import Departure, SeptaConfigEntry, SeptaDeparturesCoordinator
from .entity import SeptaEntity

# GTFS route_type: 0 trolley, 1 subway, 2 Regional Rail, 3 bus, 11 trackless trolley.
_MODE_ICONS = {0: "mdi:tram", 1: "mdi:subway-variant", 2: "mdi:train"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SeptaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the next departure sensor."""
    async_add_entities([SeptaNextDepartureSensor(entry.runtime_data, entry)])


class SeptaNextDepartureSensor(SeptaEntity[SeptaDeparturesCoordinator], SensorEntity):
    """When the next trip that's actually running leaves.

    Cancelled trips and ones whose time has passed are skipped. The `realtime`
    attribute says whether the time is a live prediction or the timetable.
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: SeptaDeparturesCoordinator, entry: SeptaConfigEntry) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator, entry, "next_departure")
        # Per mode, which one translation key's icon can't express.
        self._attr_icon = _MODE_ICONS.get(coordinator.route.route_type, "mdi:bus")

    def _upcoming(self) -> list[Departure]:
        # SEPTA keeps listing some trains after they were due (e.g. a cancelled
        # train it still shows as on time), so drop anything already gone.
        now = dt_util.now()
        return [d for d in self.coordinator.data or [] if d.departs >= now]

    def _next(self) -> Departure | None:
        return next((d for d in self._upcoming() if not d.cancelled), None)

    @property
    def native_value(self) -> datetime | None:
        """Departure time of the next running trip, including any live delay."""
        return departure.departs if (departure := self._next()) else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Details of the next trip and the upcoming list, cancellations included."""
        departure = self._next()
        attributes: dict[str, Any] = {
            "upcoming": [_describe(d) for d in self._upcoming()[:UPCOMING_DEPARTURES]]
        }
        if departure:
            attributes |= _describe(departure)
        return attributes


def _describe(departure: Departure) -> dict[str, Any]:
    described: dict[str, Any] = {
        "departs": departure.departs.isoformat(),
        "scheduled": departure.scheduled.isoformat(),
        "delay_minutes": departure.delay_minutes,
        "realtime": departure.realtime,
        "cancelled": departure.cancelled,
        "trip": departure.trip,
    }
    if departure.destination:
        described["destination"] = departure.destination
    if departure.line:
        described["line"] = departure.line
    if departure.cancellation_note:
        described["cancellation_note"] = departure.cancellation_note
    if departure.arrives:
        described["arrives"] = departure.arrives.isoformat()
    if departure.connection_station:
        described["connection_station"] = departure.connection_station
    return described
