"""Entità di base di Pepper Farm."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, TITLE, VERSION
from .coordinator import PepperFarmCoordinator


class PepperFarmEntity(CoordinatorEntity[PepperFarmCoordinator]):
    """Tutte le entità condividono dispositivo e coordinatore."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PepperFarmCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_translation_key = key
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name=TITLE,
            manufacturer="Mesa91",
            model="Serra e giardino",
            sw_version=VERSION,
        )
