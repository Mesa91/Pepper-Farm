"""Configurazione guidata di Pepper Farm (anche per le opzioni)."""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_AIR_HUM,
    CONF_AIR_TEMP,
    CONF_GEMINI_KEY,
    CONF_GEMINI_MODEL,
    CONF_HEATER,
    CONF_HEATER_POWER,
    CONF_HUMIDIFIER,
    CONF_LAMP,
    CONF_LAMP_POWER,
    CONF_MATS,
    CONF_MATS_POWER,
    CONF_NOTIFY,
    CONF_OUTDOOR_TEMP,
    CONF_RAIN_24H,
    CONF_SOIL_INDOOR,
    CONF_SOIL_OUTDOOR,
    CONF_SOLAR,
    CONF_SUBSTRATE_TEMP,
    CONF_VALVE,
    CONF_WEATHER,
    DEFAULT_GEMINI_MODEL,
    DOMAIN,
    GARDEN_KEYS,
    GEMINI_KEYS,
    GREENHOUSE_KEYS,
    NOTIFY_KEYS,
    TITLE,
)

SWITCHABLE = ["switch", "light", "input_boolean"]
HUMIDIFIABLE = ["switch", "humidifier", "input_boolean"]


def _entity(domain: str | list[str], *, device_class: str | None = None, multiple: bool = False):
    return selector.EntitySelector(
        selector.EntitySelectorConfig(domain=domain, device_class=device_class, multiple=multiple)
    )


def _greenhouse_schema() -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_LAMP): _entity(SWITCHABLE),
        vol.Optional(CONF_MATS): _entity(SWITCHABLE),
        vol.Optional(CONF_AIR_TEMP): _entity("sensor", device_class="temperature"),
        vol.Optional(CONF_AIR_HUM): _entity("sensor", device_class="humidity"),
        vol.Optional(CONF_SUBSTRATE_TEMP): _entity("sensor", device_class="temperature"),
        vol.Optional(CONF_LAMP_POWER): _entity("sensor", device_class="power"),
        vol.Optional(CONF_MATS_POWER): _entity("sensor", device_class="power"),
        vol.Optional(CONF_SOIL_INDOOR): _entity("sensor"),
        vol.Optional(CONF_HUMIDIFIER): _entity(HUMIDIFIABLE),
        vol.Optional(CONF_HEATER): _entity(SWITCHABLE),
        vol.Optional(CONF_HEATER_POWER): _entity("sensor", device_class="power"),
        vol.Optional(CONF_SOLAR): _entity("sensor", device_class="power"),
    })


def _garden_schema() -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_VALVE): _entity(["switch", "valve", "input_boolean"]),
        vol.Optional(CONF_SOIL_OUTDOOR): _entity("sensor", multiple=True),
        vol.Optional(CONF_RAIN_24H): _entity("sensor"),
        vol.Optional(CONF_OUTDOOR_TEMP): _entity("sensor", device_class="temperature"),
        vol.Optional(CONF_WEATHER): _entity("weather"),
    })


def _gemini_schema() -> vol.Schema:
    return vol.Schema({
        vol.Optional(CONF_GEMINI_KEY): selector.TextSelector(
            selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
        ),
        vol.Optional(CONF_GEMINI_MODEL, default=DEFAULT_GEMINI_MODEL): selector.TextSelector(),
    })


class _PepperFlowMixin:
    """Passi condivisi tra configurazione iniziale e opzioni."""

    hass: Any
    _data: dict[str, Any]

    def _current(self) -> dict[str, Any]:
        raise NotImplementedError

    def _finish(self) -> ConfigFlowResult:
        raise NotImplementedError

    def _show(self, step_id: str, schema: vol.Schema) -> ConfigFlowResult:
        suggested = {k: v for k, v in self._current().items() if v not in (None, "", [])}
        return self.async_show_form(  # type: ignore[attr-defined]
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),  # type: ignore[attr-defined]
        )

    def _remember(self, keys: list[str], user_input: dict[str, Any]) -> None:
        # Un campo svuotato non arriva nel form: lo salvo come None per cancellarlo.
        for key in keys:
            self._data[key] = user_input.get(key)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._remember(GREENHOUSE_KEYS, user_input)
            return await self.async_step_garden()
        return self._show("user", _greenhouse_schema())

    async def async_step_garden(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._remember(GARDEN_KEYS, user_input)
            return await self.async_step_notify()
        return self._show("garden", _garden_schema())

    async def async_step_notify(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._remember(NOTIFY_KEYS, user_input)
            return await self.async_step_gemini()
        services = self.hass.services.async_services_for_domain("notify")
        options = sorted(s for s in services if s not in ("send_message", "persistent_notification"))
        for chosen in self._current().get(CONF_NOTIFY) or []:
            if chosen not in options:
                options.append(chosen)
        schema = vol.Schema({
            vol.Optional(CONF_NOTIFY): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=options, multiple=True, mode=selector.SelectSelectorMode.DROPDOWN
                )
            )
        })
        return self._show("notify", schema)

    async def async_step_gemini(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            self._remember(GEMINI_KEYS, user_input)
            if not self._data.get(CONF_GEMINI_MODEL):
                self._data[CONF_GEMINI_MODEL] = DEFAULT_GEMINI_MODEL
            return self._finish()
        return self._show("gemini", _gemini_schema())


class PepperFarmConfigFlow(_PepperFlowMixin, ConfigFlow, domain=DOMAIN):
    """Primo avvio: quattro schermate, tutte facoltative."""

    VERSION = 1

    def __init__(self) -> None:
        self._data = {}

    def _current(self) -> dict[str, Any]:
        return dict(self._data)

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(title=TITLE, data=self._data)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> PepperFarmOptionsFlow:
        return PepperFarmOptionsFlow()


class PepperFarmOptionsFlow(_PepperFlowMixin, OptionsFlow):
    """Modifica delle entità collegate, delle notifiche e della chiave Gemini."""

    def __init__(self) -> None:
        self._loaded = False
        self._data = {}

    def _current(self) -> dict[str, Any]:
        if not self._loaded:
            self._data = {**self.config_entry.data, **self.config_entry.options}
            self._loaded = True
        return dict(self._data)

    def _finish(self) -> ConfigFlowResult:
        return self.async_create_entry(data=self._data)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._current()
        return await self.async_step_user(user_input)
