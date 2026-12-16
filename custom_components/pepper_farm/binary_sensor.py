"""Sensori binari di Pepper Farm."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import PepperFarmConfigEntry
from .entity import PepperFarmEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: PepperFarmConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([PepperAlertSensor(coordinator), PepperWateringSensor(coordinator)])


class PepperAlertSensor(PepperFarmEntity, BinarySensorEntity):
    """Acceso quando c'è almeno un allarme attivo."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "alert")

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.data["alerts"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        alerts = self.coordinator.data["alerts"]
        return {"count": len(alerts), "messages": [a["message"] for a in alerts]}


class PepperWateringSensor(PepperFarmEntity, BinarySensorEntity):
    """Acceso mentre Pepper Farm sta irrigando."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "watering")

    @property
    def is_on(self) -> bool:
        return self.coordinator.data["irrigation"]["run"] is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return dict(self.coordinator.data["irrigation"]["run"] or {})
