"""Diagnostics for the SEPTA integration."""

from __future__ import annotations

from dataclasses import asdict
from importlib.metadata import version
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .coordinator import SeptaConfigEntry, describe_alert


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: SeptaConfigEntry
) -> dict[str, Any]:
    """Everything needed to reproduce a report; all of it is public SEPTA data."""
    coordinator = entry.runtime_data
    alerts = coordinator.alerts
    route = coordinator.route
    direction = coordinator.direction.name
    now = dt_util.now()
    return {
        "entry": {"title": entry.title, "unique_id": entry.unique_id, "data": dict(entry.data)},
        "septa_api_version": version("septa-api"),
        "catalog_gtfs_version": coordinator.catalog.gtfs_version,
        "route": {
            "id": route.id,
            "short_name": route.short_name,
            "long_name": route.long_name,
            "route_type": route.route_type,
            "feed": route.feed,
            "direction": coordinator.direction.name,
        },
        "departures": {
            "last_update_success": coordinator.last_update_success,
            "data": [asdict(departure) for departure in coordinator.data or []],
        },
        "alerts": {
            "last_update_success": alerts.last_update_success,
            "active_total": len(alerts.data or []),
            "detours_matched": len(alerts.detours),
            "route": [
                describe_alert(alert, now, alerts.detours_for(alert, route, direction))
                for alert in alerts.for_route(route, direction)
            ],
        },
    }
