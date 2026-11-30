"""DataUpdateCoordinators for the SEPTA integration."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey
from septa_api import (
    Alert,
    Catalog,
    Detour,
    Route,
    RouteDirection,
    SeptaClient,
    SeptaError,
    cancelled_trains,
    match_detours,
)

from .const import (
    ALERT_SCAN_INTERVAL,
    CONF_DESTINATION_STOP_ID,
    CONF_DIRECTION_ID,
    CONF_ORIGIN_STOP_ID,
    CONF_ROUTE_ID,
    CONF_STOP_ID,
    DEPARTURE_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    LONG_TERM_ALERT,
)

DATA_ALERTS: HassKey[SeptaAlertsCoordinator] = HassKey(f"{DOMAIN}_alerts")

type SeptaConfigEntry = ConfigEntry[SeptaDeparturesCoordinator]


class SeptaAlertsCoordinator(DataUpdateCoordinator[list[Alert]]):
    """Active SEPTA alerts, fetched once for every configured route."""

    def __init__(self, hass: HomeAssistant, client: SeptaClient) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=None,
            name="SEPTA alerts",
            update_interval=ALERT_SCAN_INTERVAL,
        )
        self.client = client
        # Entries set up together at startup share the first fetch.
        self.first_refresh_lock = asyncio.Lock()
        # Detours matched to DETOUR alerts, by alert ID; they add the direction
        # alerts lack.
        self.detours: dict[str, list[Detour]] = {}

    async def _async_update_data(self) -> list[Alert]:
        try:
            alerts = await self.client.async_get_alerts()
        except SeptaError as err:
            raise UpdateFailed(f"Error fetching SEPTA alerts: {err}") from err
        now = dt_util.now()
        active = [alert for alert in alerts if alert.is_active(now)]
        try:
            self.detours = match_detours(active, await self.client.async_get_detours())
        except SeptaError as err:
            # Detours only narrow alerts to a direction, so keep the last ones
            # rather than failing the alerts.
            LOGGER.debug("Error fetching SEPTA detours, keeping the last ones: %s", err)
        return active

    def detours_for(self, alert: Alert, route: Route, direction: str | None = None) -> list[Detour]:
        """The alert's detours on this route, in directions the route has.

        With a direction, just its detours if it has any. A detour in a
        direction the catalog doesn't know for the route (e.g. "Loop") is
        ignored, so it can't hide an alert from every direction.
        """
        names = {d.name for d in route.directions}
        detours = [
            d
            for d in self.detours.get(alert.id, [])
            if d.route_id == route.id and d.direction in names
        ]
        return [d for d in detours if d.direction == direction] or detours

    def for_route(self, route: Route, direction: str | None = None) -> list[Alert]:
        """Active alerts for a route, including its overnight service ("B1 OWL").

        With a direction, a detour SEPTA lists only for the route's other
        direction is left out; alerts without a matched detour apply to both.
        """
        return [
            alert
            for alert in self.data or []
            if any(r == route.id or r.startswith(f"{route.id} ") for r in alert.route_ids)
            and (
                direction is None
                or not (detours := self.detours_for(alert, route))
                or any(d.direction == direction for d in detours)
            )
        ]


def current_period(alert: Alert, now: datetime) -> tuple[datetime | None, datetime | None]:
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
    start, end = current_period(alert, now)
    return end is None or end - (start or now) > LONG_TERM_ALERT


def describe_alert(
    alert: Alert, now: datetime, detours: list[Detour] | None = None
) -> dict[str, Any]:
    """An alert as entity attributes or event data, with where its detours run."""
    end = current_period(alert, now)[1]
    return {
        "alert_id": alert.id,
        "header": alert.header,
        "description": alert.description,
        "severity": alert.severity,
        "effect": alert.effect,
        "cause": alert.cause,
        "url": alert.url,
        "end": end.isoformat() if end else None,
        "long_term": is_long_term(alert, now),
        "detours": [
            {"direction": d.direction, "from": d.start_location, "to": d.end_location}
            for d in detours or []
        ],
    }


def missing_from_catalog(catalog: Catalog, data: Mapping[str, Any]) -> str | None:
    """What a config entry refers to that the catalog no longer has, if anything.

    The catalog follows SEPTA's GTFS releases, which sometimes rename or drop
    routes (as in 2025, when the trolleys and subway lines were renumbered).
    """
    route = catalog.routes.get(data[CONF_ROUTE_ID])
    if route is None:
        return f"route {data[CONF_ROUTE_ID]}"
    if not any(d.id == data[CONF_DIRECTION_ID] for d in route.directions):
        return f"direction {data[CONF_DIRECTION_ID]} of route {route.short_name}"
    for key in (CONF_STOP_ID, CONF_ORIGIN_STOP_ID, CONF_DESTINATION_STOP_ID):
        if key in data and data[key] not in catalog.stops:
            return f"stop {data[key]}"
    return None


@dataclass(frozen=True)
class Departure:
    """One upcoming departure, the same shape for every mode.

    `departs` includes any live delay. `realtime` is False when the time is the
    timetable (always on the Broad Street and Market-Frankford Lines). Stop
    departures have a `destination`; Regional Rail trips only name their `line`.
    """

    departs: datetime
    scheduled: datetime
    delay_minutes: int | None
    realtime: bool
    cancelled: bool
    cancellation_note: str | None
    trip: str
    destination: str | None = None
    line: str | None = None
    arrives: datetime | None = None
    connection_station: str | None = None


class SeptaDeparturesCoordinator(DataUpdateCoordinator[list[Departure]]):
    """Upcoming departures for one configured route, direction, and stop or station pair."""

    config_entry: SeptaConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SeptaConfigEntry,
        catalog: Catalog,
        alerts: SeptaAlertsCoordinator,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"SEPTA {entry.title}",
            update_interval=DEPARTURE_SCAN_INTERVAL,
        )
        self.alerts = alerts
        self.route: Route = catalog.routes[entry.data[CONF_ROUTE_ID]]
        self.direction: RouteDirection = next(
            d for d in self.route.directions if d.id == entry.data[CONF_DIRECTION_ID]
        )
        self.catalog = catalog

    @property
    def is_rail(self) -> bool:
        """Whether this is a Regional Rail origin/destination pair."""
        return self.route.feed == "rail"

    async def _async_update_data(self) -> list[Departure]:
        # Cancellations come from the shared alerts; if they're unavailable, show
        # the departures without them rather than nothing.
        alerts = self.alerts.data or []
        try:
            if self.is_rail:
                return await self._rail_departures(alerts)
            return await self._stop_departures(alerts)
        except SeptaError as err:
            raise UpdateFailed(f"Error fetching SEPTA departures: {err}") from err

    async def _stop_departures(self, alerts: list[Alert]) -> list[Departure]:
        cancelled = {t for a in alerts if a.effect == "NO_SERVICE" for t in a.trip_ids}
        departures = await self.alerts.client.async_get_stop_departures(
            self.config_entry.data[CONF_STOP_ID], self.route.id, cancelled_trip_ids=cancelled
        )
        return [
            Departure(
                departs=d.expected,
                scheduled=d.scheduled,
                delay_minutes=d.delay_minutes,
                realtime=d.realtime,
                cancelled=d.cancelled,
                cancellation_note=None,
                destination=d.destination,
                trip=d.trip_id,
            )
            for d in departures
            # A stop at a terminal serves both directions.
            if d.direction_id == self.direction.id
        ]

    async def _rail_departures(self, alerts: list[Alert]) -> list[Departure]:
        data = self.config_entry.data
        trips = await self.alerts.client.async_get_next_to_arrive(
            self.catalog.stops[data[CONF_ORIGIN_STOP_ID]],
            self.catalog.stops[data[CONF_DESTINATION_STOP_ID]],
            cancelled_trains=cancelled_trains(alerts),
        )
        departures = []
        for trip in trips:
            first, last = trip.legs[0], trip.legs[-1]
            departures.append(
                Departure(
                    departs=first.departs + timedelta(minutes=first.delay_minutes or 0),
                    scheduled=first.departs,
                    delay_minutes=first.delay_minutes,
                    realtime=first.delay_minutes is not None,
                    cancelled=any(leg.cancelled for leg in trip.legs),
                    cancellation_note=next(
                        (leg.cancellation_note for leg in trip.legs if leg.cancellation_note),
                        None,
                    ),
                    line=first.line,
                    trip=" → ".join(leg.train_id for leg in trip.legs),
                    arrives=last.arrives + timedelta(minutes=last.delay_minutes or 0),
                    connection_station=trip.connection_station,
                )
            )
        return departures
