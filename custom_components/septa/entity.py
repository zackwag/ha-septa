"""Base entity for the SEPTA integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator

from .const import DOMAIN
from .coordinator import SeptaConfigEntry


class SeptaEntity[CoordinatorT: DataUpdateCoordinator](CoordinatorEntity[CoordinatorT]):
    """An entity on the device for one configured route, direction, and stop."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CoordinatorT, entry: SeptaConfigEntry, key: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        route = entry.runtime_data.route
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="SEPTA",
            model=route.long_name,
            entry_type=DeviceEntryType.SERVICE,
        )
