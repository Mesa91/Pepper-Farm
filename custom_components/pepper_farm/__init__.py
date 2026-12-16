"""Pepper Farm: serra, irrigazione e calendario dei peperoncini."""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import logic, ws
from .const import (
    DOMAIN,
    CARD_FILE,
    PANEL_ELEMENT,
    PANEL_URL,
    STATIC_URL,
    TITLE,
    VERSION,
)
from .coordinator import PepperFarmConfigEntry, PepperFarmCoordinator
from .gemini import GeminiError

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SWITCH, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SERVICE_WATER_NOW = "water_now"
SERVICE_STOP_WATER = "stop_water"
SERVICE_SET_STAGE = "set_stage"
SERVICE_ADD_BATCH = "add_batch"
SERVICE_ASK_GEMINI = "ask_gemini"
SERVICE_MARK_FED = "mark_fed"


def _get_coordinator(hass: HomeAssistant) -> PepperFarmCoordinator:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise ServiceValidationError("Pepper Farm non è configurato")


async def _register_static(hass: HomeAssistant) -> None:
    await hass.http.async_register_static_paths(
        [StaticPathConfig(STATIC_URL, str(Path(__file__).parent / "frontend"), False)]
    )


def _card_url() -> str:
    return f"{STATIC_URL}/{CARD_FILE}?v={VERSION}"


async def _register_panel(hass: HomeAssistant) -> None:
    # La scheda per la dashboard Lovelace (`custom:pepper-farm-card`) si carica con il pannello.
    frontend.add_extra_js_url(hass, _card_url())
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_ELEMENT,
        frontend_url_path=PANEL_URL,
        module_url=f"{STATIC_URL}/pepper-farm-panel.js?v={VERSION}",
        sidebar_title=TITLE,
        sidebar_icon="mdi:chili-mild",
        require_admin=True,
        config={},
        embed_iframe=False,
    )


def _remove_panel(hass: HomeAssistant) -> None:
    try:
        frontend.remove_extra_js_url(hass, _card_url())
    except (KeyError, ValueError):  # non era stata aggiunta: niente da togliere
        pass
    frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registra file statici, API del pannello e servizi (una sola volta)."""
    hass.data.setdefault(DOMAIN, {})
    await _register_static(hass)
    ws.async_register(hass)
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: PepperFarmConfigEntry) -> bool:
    coordinator = PepperFarmCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _register_panel(hass)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: PepperFarmConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        _remove_panel(hass)
        await entry.runtime_data.async_shutdown()
    return unloaded


async def _async_options_updated(hass: HomeAssistant, entry: PepperFarmConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


# ---------------------------------------------------------------------------
# Servizi
# ---------------------------------------------------------------------------
def _register_services(hass: HomeAssistant) -> None:
    async def water_now(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass)
        minutes = call.data.get("minutes") or coordinator.settings["irrigation"]["minutes"]
        await coordinator.async_start_watering(minutes, "manual")

    async def stop_water(call: ServiceCall) -> None:
        await _get_coordinator(hass).async_finish_watering("manual")

    async def set_stage(call: ServiceCall) -> None:
        await _get_coordinator(hass).async_set_stage(call.data["batch"], call.data["stage"])

    async def mark_fed(call: ServiceCall) -> None:
        on: date | None = call.data.get("date")
        await _get_coordinator(hass).async_mark_fed(call.data["batch"], on.isoformat() if on else None)

    async def add_batch(call: ServiceCall) -> None:
        sown: date | None = call.data.get("sown_on")
        await _get_coordinator(hass).async_save_batch({
            "name": call.data["name"],
            "species": call.data.get("species", logic.DEFAULT_SPECIES),
            "qty": call.data.get("quantity", 1),
            "sown_on": sown.isoformat() if sown else None,
            "stage": call.data.get("stage", "germination"),
            "notes": call.data.get("notes", ""),
            "pot_l": call.data.get("pot_liters"),
            "in_ground": call.data.get("in_ground", False),
        })

    async def ask_gemini(call: ServiceCall) -> ServiceResponse:
        try:
            answer = await _get_coordinator(hass).async_ask(call.data["question"])
        except GeminiError as err:
            raise HomeAssistantError(str(err)) from err
        return {"answer": answer}

    hass.services.async_register(
        DOMAIN, SERVICE_WATER_NOW, water_now,
        schema=vol.Schema({vol.Optional("minutes"): vol.All(vol.Coerce(float), vol.Range(min=1, max=180))}),
    )
    hass.services.async_register(DOMAIN, SERVICE_STOP_WATER, stop_water, schema=vol.Schema({}))
    hass.services.async_register(
        DOMAIN, SERVICE_SET_STAGE, set_stage,
        schema=vol.Schema({
            vol.Required("batch"): cv.string,
            vol.Required("stage"): vol.In(logic.STAGES),
        }),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_MARK_FED, mark_fed,
        schema=vol.Schema({
            vol.Required("batch"): cv.string,
            vol.Optional("date"): cv.date,
        }),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_BATCH, add_batch,
        schema=vol.Schema({
            vol.Required("name"): cv.string,
            vol.Optional("species"): vol.In(list(logic.SPECIES)),
            vol.Optional("quantity"): vol.All(vol.Coerce(int), vol.Range(min=1, max=500)),
            vol.Optional("sown_on"): cv.date,
            vol.Optional("stage"): vol.In(logic.STAGES),
            vol.Optional("notes"): cv.string,
            vol.Optional("pot_liters"): vol.All(vol.Coerce(float), vol.Range(min=0.1, max=200)),
            vol.Optional("in_ground"): cv.boolean,
        }),
    )
    hass.services.async_register(
        DOMAIN, SERVICE_ASK_GEMINI, ask_gemini,
        schema=vol.Schema({vol.Required("question"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
