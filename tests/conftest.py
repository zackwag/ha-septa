"""Shared fixtures for SEPTA integration tests."""

from __future__ import annotations

from collections.abc import Generator
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util import dt as dt_util
from septa_api import Alert, StopDeparture, Trip, TripLeg


@pytest.fixture(autouse=True)
def _enable_custom(enable_custom_integrations):
    """Enable custom integrations for every test."""


@pytest.fixture
def client() -> Generator[MagicMock]:
    """A SeptaClient whose requests return nothing unless a test says otherwise."""
    instance = MagicMock()
    instance.async_get_alerts = AsyncMock(return_value=[])
    instance.async_get_stop_departures = AsyncMock(return_value=[])
    instance.async_get_next_to_arrive = AsyncMock(return_value=[])
    instance.async_get_detours = AsyncMock(return_value=[])
    with (
        patch("custom_components.septa.SeptaClient", return_value=instance),
        patch("custom_components.septa.config_flow.SeptaClient", return_value=instance),
    ):
        yield instance


def make_alert(
    route_ids: set[str] = frozenset(),
    severity: str = "WARNING",
    effect: str = "DETOUR",
    header: str = "Detour",
    trip_ids: set[str] = frozenset(),
    alert_id: str = "1",
    days: tuple[float, float] | None = (-1, 2),
) -> Alert:
    """An alert active from `days[0]` to `days[1]` days from now; None for no period.

    The default is a three-day period, i.e. short-term.
    """
    now = dt_util.now()
    return Alert(
        id=alert_id,
        route_ids=frozenset(route_ids),
        trip_ids=frozenset(trip_ids),
        cause="OTHER_CAUSE",
        effect=effect,
        severity=severity,
        header=header,
        description=f"{header} details",
        url=None,
        active_periods=()
        if days is None
        else (
            (
                now + timedelta(days=days[0]),
                now + timedelta(days=days[1]) if days[1] is not None else None,
            ),
        ),
    )


def make_stop_departure(
    minutes: int,
    trip_id: str,
    delay: int | None = None,
    direction_id: int = 1,
    cancelled: bool = False,
) -> StopDeparture:
    scheduled = dt_util.now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
    return StopDeparture(
        route_id="17",
        direction_id=direction_id,
        trip_id=trip_id,
        destination="20th-Johnston",
        scheduled=scheduled,
        delay_minutes=delay,
        vehicle_id="7479" if delay is not None else None,
        cancelled=cancelled,
    )


def make_leg(
    minutes: int, train_id: str, delay: int | None = 0, note: str | None = None
) -> TripLeg:
    departs = dt_util.now().replace(second=0, microsecond=0) + timedelta(minutes=minutes)
    return TripLeg(
        train_id=train_id,
        line="Paoli/Thorndale",
        departs=departs,
        arrives=departs + timedelta(minutes=30),
        delay_minutes=delay,
        cancellation_note=note,
    )


def make_trip(*legs: TripLeg, connection: str | None = None) -> Trip:
    return Trip(legs=legs, connection_station=connection)
