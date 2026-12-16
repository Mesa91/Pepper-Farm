"""Interruttori di Pepper Farm: automazioni e pausa dell'irrigazione."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import PepperFarmConfigEntry
from .entity import PepperFarmEntity

# (chiave entità, sezione impostazioni, impostazione)
SWITCHES = (
    ("greenhouse_auto", "greenhouse", "auto"),
    ("humidifier_auto", "greenhouse", "humidifier_auto"),
    ("heater_auto", "greenhouse", "heater_auto"),
    ("irrigation_auto", "irrigation", "auto"),
    ("irrigation_paused", "irrigation", "paused"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: PepperFarmConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PepperSwitch(coordinator, *spec) for spec in SWITCHES)


class PepperSwitch(PepperFarmEntity, SwitchEntity):
    def __init__(self, coordinator, key: str, section: str, option: str) -> None:
        super().__init__(coordinator, key)
        self._section = section
        self._option = option

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.settings[self._section][self._option])

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_option(self._section, self._option, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_option(self._section, self._option, False)
