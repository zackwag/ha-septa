"""The SEPTA integration."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from septa_api import SeptaClient, load_catalog

from .const import DOMAIN, ENTITY_KEYS, PLATFORMS
from .coordinator import (
    DATA_ALERTS,
    SeptaAlertsCoordinator,
    SeptaConfigEntry,
    SeptaDeparturesCoordinator,
    missing_from_catalog,
)


async def async_setup_entry(hass: HomeAssistant, entry: SeptaConfigEntry) -> bool:
    """Set up one SEPTA route from a config entry."""
    catalog = await hass.async_add_executor_job(load_catalog)
    issue_id = f"route_unavailable_{entry.entry_id}"
    if missing := missing_from_catalog(catalog, entry.data):
        # Not retryable: only reconfiguring (or a catalog with it back) fixes it.
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key="route_unavailable",
            translation_placeholders={"title": entry.title, "missing": missing},
        )
        raise ConfigEntryError(
            f"{entry.title}: SEPTA's schedule data no longer has {missing}; reconfigure it"
        )
    ir.async_delete_issue(hass, DOMAIN, issue_id)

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

    coordinator = SeptaDeparturesCoordinator(hass, entry, catalog, alerts)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await _async_migrate_unique_ids(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_migrate_unique_ids(hass: HomeAssistant, entry: SeptaConfigEntry) -> None:
    """Follow a reconfigured entry's new unique ID, keeping entity IDs and history.

    Entity unique IDs are "<entry unique ID>_<key>", and reconfiguring a route
    changes the entry's unique ID.
    """

    @callback
    def migrate(entity: er.RegistryEntry) -> dict[str, str] | None:
        # Longest key first: "service_alert" also ends in "_alert".
        for key in sorted(ENTITY_KEYS, key=len, reverse=True):
            if entity.unique_id.endswith(f"_{key}"):
                new_unique_id = f"{entry.unique_id}_{key}"
                return (
                    None if entity.unique_id == new_unique_id else {"new_unique_id": new_unique_id}
                )
        return None

    await er.async_migrate_entries(hass, entry.entry_id, migrate)


async def async_unload_entry(hass: HomeAssistant, entry: SeptaConfigEntry) -> bool:
    """Unload a config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and not [
        e for e in hass.config_entries.async_loaded_entries(DOMAIN) if e.entry_id != entry.entry_id
    ]:
        hass.data.pop(DATA_ALERTS, None)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: SeptaConfigEntry) -> None:
    """Drop the entry's repair issue along with it."""
    ir.async_delete_issue(hass, DOMAIN, f"route_unavailable_{entry.entry_id}")
