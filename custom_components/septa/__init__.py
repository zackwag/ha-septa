"""The SEPTA integration."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from septa_api import SeptaClient, load_catalog

from .const import DOMAIN, PLATFORMS
from .coordinator import (
    DATA_ALERTS,
    SeptaAlertsCoordinator,
    SeptaConfigEntry,
    SeptaDeparturesCoordinator,
)


async def async_setup_entry(hass: HomeAssistant, entry: SeptaConfigEntry) -> bool:
    """Set up one SEPTA route from a config entry."""
    # Stored before the first await so entries set up concurrently share one.
    if (alerts := hass.data.get(DATA_ALERTS)) is None:
        alerts = hass.data[DATA_ALERTS] = SeptaAlertsCoordinator(
            hass, SeptaClient(async_get_clientsession(hass))
        )
    # Until a fetch succeeds nothing listens to it yet, so each setup retry fetches.
    async with alerts.first_refresh_lock:
        if alerts.data is None:
            await alerts.async_refresh()
    if alerts.data is None:
        raise ConfigEntryNotReady("Unable to fetch SEPTA alerts")
    # Keeps alerts polling while any route is loaded, even with its alert entity
    # disabled, because departures read cancellations from it.
    entry.async_on_unload(alerts.async_add_listener(lambda: None))

    catalog = await hass.async_add_executor_job(load_catalog)
    coordinator = SeptaDeparturesCoordinator(hass, entry, catalog, alerts)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: SeptaConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and not [
        e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]:
        hass.data.pop(DATA_ALERTS, None)
    return unloaded
