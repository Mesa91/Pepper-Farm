"""Pulsanti di Pepper Farm."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_VALVE
from .coordinator import PepperFarmConfigEntry
from .entity import PepperFarmEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: PepperFarmConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    if coordinator.config.get(CONF_VALVE):
        async_add_entities([WaterNowButton(coordinator), StopWaterButton(coordinator)])


class WaterNowButton(PepperFarmEntity, ButtonEntity):
    """Irriga adesso per la durata standard."""

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "water_now")

    async def async_press(self) -> None:
        minutes = self.coordinator.settings["irrigation"]["minutes"]
        await self.coordinator.async_start_watering(minutes, "manual")


class StopWaterButton(PepperFarmEntity, ButtonEntity):
    """Chiude subito la valvola."""

    def __init__(self, coordinator) -> None:
        super().__init__(coordinator, "stop_water")

    async def async_press(self) -> None:
        await self.coordinator.async_finish_watering("manual")
