"""Sensori di Pepper Farm."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import STAGE_LABELS
from .coordinator import PepperFarmConfigEntry
from .entity import PepperFarmEntity


@dataclass(frozen=True, kw_only=True)
class PepperSensorDescription(SensorEntityDescription):
    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _parse(value: str | None) -> datetime | None:
    return dt_util.parse_datetime(value) if value else None


SENSORS: tuple[PepperSensorDescription, ...] = (
    PepperSensorDescription(
        key="vpd",
        translation_key="vpd",
        native_unit_of_measurement="kPa",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d["readings"].get("vpd"),
    ),
    PepperSensorDescription(
        key="tent_stage",
        translation_key="tent_stage",
        value_fn=lambda d: STAGE_LABELS.get(d["demand"].get("stage"), "Nessuna pianta in serra"),
        attrs_fn=lambda d: {
            "plant_groups": d["demand"].get("batches"),
            "lamp_height_cm": d["demand"].get("lamp_cm"),
            "suggested_light_percent": d["demand"].get("light_pct"),
        },
    ),
    PepperSensorDescription(
        key="substrate_target",
        translation_key="substrate_target",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["demand"].get("substrate_c") if d["demand"].get("heat") else None,
    ),
    PepperSensorDescription(
        key="light_hours",
        translation_key="light_hours",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        value_fn=lambda d: d["demand"].get("light_hours"),
    ),
    PepperSensorDescription(
        key="next_irrigation",
        translation_key="next_irrigation",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _parse(d["irrigation"].get("next")),
    ),
    PepperSensorDescription(
        key="last_irrigation",
        translation_key="last_irrigation",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: _parse((d["irrigation"].get("last") or {}).get("start")),
        attrs_fn=lambda d: dict(d["irrigation"].get("last") or {}),
    ),
    PepperSensorDescription(
        key="plants",
        translation_key="plants",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: sum(int(b.get("qty") or 0) for b in d["batches"]),
        attrs_fn=lambda d: {
            "batches": [
                {"name": b.get("name"), "stage": b.get("stage"), "qty": b.get("qty"),
                 "age_days": b.get("age_days")}
                for b in d["batches"]
            ]
        },
    ),
    PepperSensorDescription(
        key="next_fertilization",
        translation_key="next_fertilization",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: dt_util.parse_date(d["fertilizer"]["next"]) if d["fertilizer"].get("next") else None,
        attrs_fn=lambda d: {"due_now": d["fertilizer"]["due"]},
    ),
    PepperSensorDescription(
        key="fertilizer_due",
        translation_key="fertilizer_due",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: len(d["fertilizer"]["due"]),
        attrs_fn=lambda d: {"batches": [x["name"] for x in d["fertilizer"]["due"]]},
    ),
    PepperSensorDescription(
        key="next_event",
        translation_key="next_event",
        value_fn=lambda d: (
            f"{d['next_milestone']['batch']}: {d['next_milestone']['label']}"
            if d.get("next_milestone") else None
        ),
        attrs_fn=lambda d: dict(d.get("next_milestone") or {}),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: PepperFarmConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PepperSensor(coordinator, desc) for desc in SENSORS)


class PepperSensor(PepperFarmEntity, SensorEntity):
    entity_description: PepperSensorDescription

    def __init__(self, coordinator, description: PepperSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        fn = self.entity_description.attrs_fn
        return fn(self.coordinator.data) if fn else None
