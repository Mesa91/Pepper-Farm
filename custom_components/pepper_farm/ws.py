"""API websocket usata dal pannello di Pepper Farm."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from . import logic
from .const import DOMAIN
from .coordinator import PepperFarmCoordinator
from .gemini import GeminiError

Handler = Callable[[HomeAssistant, PepperFarmCoordinator, dict[str, Any]], Awaitable[Any]]


def _coordinator(hass: HomeAssistant) -> PepperFarmCoordinator | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None


def _command(
    name: str, extra: dict[Any, Any] | None = None, admin: bool = True
) -> Callable[[Handler], Any]:
    """Crea un comando `pepper_farm/<name>`; solo per amministratori salvo `admin=False`."""

    def decorator(func: Handler) -> Any:
        async def handler(hass: HomeAssistant, connection: Any, msg: dict[str, Any]) -> None:
            coordinator = _coordinator(hass)
            if coordinator is None:
                connection.send_error(msg["id"], "not_loaded", "Pepper Farm non è caricato")
                return
            try:
                result = await func(hass, coordinator, msg)
            except GeminiError as err:
                connection.send_error(msg["id"], "gemini_error", str(err))
                return
            except HomeAssistantError as err:
                connection.send_error(msg["id"], "failed", str(err))
                return
            connection.send_result(msg["id"], result)

        wrapped: Any = websocket_api.async_response(handler)
        if admin:
            wrapped = websocket_api.require_admin(wrapped)
        schema = {vol.Required("type"): f"{DOMAIN}/{name}", **(extra or {})}
        return websocket_api.websocket_command(schema)(wrapped)

    return decorator


@_command("state")
async def ws_state(hass, coordinator, msg):
    return coordinator.panel_state()


@_command("summary", admin=False)
async def ws_summary(hass, coordinator, msg):
    """Riepilogo di sola lettura per la scheda della dashboard (anche per chi non è admin)."""
    return coordinator.card_summary()


@_command("batch_fed", {vol.Required("batch_id"): str, vol.Optional("date"): str})
async def ws_batch_fed(hass, coordinator, msg):
    await coordinator.async_mark_fed(msg["batch_id"], msg.get("date"))
    return coordinator.panel_state()


@_command("batch_save", {vol.Required("batch"): dict})
async def ws_batch_save(hass, coordinator, msg):
    await coordinator.async_save_batch(msg["batch"])
    return coordinator.panel_state()


@_command("batch_delete", {vol.Required("batch_id"): str})
async def ws_batch_delete(hass, coordinator, msg):
    await coordinator.async_delete_batch(msg["batch_id"])
    return coordinator.panel_state()


@_command("batch_stage", {vol.Required("batch_id"): str, vol.Required("stage"): vol.In(logic.STAGES)})
async def ws_batch_stage(hass, coordinator, msg):
    await coordinator.async_set_stage(msg["batch_id"], msg["stage"])
    return coordinator.panel_state()


@_command("settings_save", {vol.Required("settings"): dict})
async def ws_settings_save(hass, coordinator, msg):
    await coordinator.async_save_settings(msg["settings"])
    return coordinator.panel_state()


@_command(
    "water",
    {vol.Required("action"): vol.In(["start", "stop"]), vol.Optional("minutes"): vol.Coerce(float)},
)
async def ws_water(hass, coordinator, msg):
    if msg["action"] == "start":
        minutes = msg.get("minutes") or coordinator.settings["irrigation"]["minutes"]
        await coordinator.async_start_watering(minutes, "manual")
    else:
        await coordinator.async_finish_watering("manual")
    return coordinator.panel_state()


@_command(
    "ask",
    {
        vol.Optional("question", default=""): str,
        vol.Optional("image"): str,
        vol.Optional("mime", default="image/jpeg"): vol.In(["image/jpeg", "image/png", "image/webp"]),
        vol.Optional("batch_id"): str,
    },
)
async def ws_ask(hass, coordinator, msg):
    await coordinator.async_ask(
        msg.get("question", ""), msg.get("image"), msg.get("mime", "image/jpeg"), msg.get("batch_id")
    )
    return {"chat": coordinator.stored["chat"][-30:]}


@_command("chat_clear")
async def ws_chat_clear(hass, coordinator, msg):
    await coordinator.async_clear_chat()
    return {"chat": []}


@_command("variety", {vol.Required("name"): str})
async def ws_variety(hass, coordinator, msg):
    return await coordinator.async_variety(msg["name"])


@_command("soak_save", {vol.Required("soak"): dict})
async def ws_soak_save(hass, coordinator, msg):
    await coordinator.async_save_soak(msg["soak"])
    return coordinator.panel_state()


@_command("soak_delete", {vol.Required("soak_id"): str})
async def ws_soak_delete(hass, coordinator, msg):
    await coordinator.async_delete_soak(msg["soak_id"])
    return coordinator.panel_state()


@_command("tray_save", {vol.Required("tray"): dict})
async def ws_tray_save(hass, coordinator, msg):
    await coordinator.async_save_tray(msg["tray"])
    return coordinator.panel_state()


@_command("tray_move", {vol.Required("tray_id"): str, vol.Required("direction"): vol.In(["left", "right"])})
async def ws_tray_move(hass, coordinator, msg):
    await coordinator.async_move_tray(msg["tray_id"], msg["direction"])
    return coordinator.panel_state()


@_command("tray_delete", {vol.Required("tray_id"): str})
async def ws_tray_delete(hass, coordinator, msg):
    await coordinator.async_delete_tray(msg["tray_id"])
    return coordinator.panel_state()


@_command("sow", {vol.Required("sowing"): dict})
async def ws_sow(hass, coordinator, msg):
    await coordinator.async_sow(msg["sowing"])
    return coordinator.panel_state()


@_command(
    "cell_set",
    {
        vol.Required("tray_id"): str,
        vol.Required("row"): vol.Coerce(int),
        vol.Required("col"): vol.Coerce(int),
        vol.Required("action"): vol.In(["sown", "germinated", "lost", "clear"]),
    },
)
async def ws_cell_set(hass, coordinator, msg):
    await coordinator.async_set_cell(msg["tray_id"], msg["row"], msg["col"], msg["action"])
    return coordinator.panel_state()


@_command("series", {vol.Optional("hours", default=24): vol.All(vol.Coerce(float), vol.Range(min=1, max=192))})
async def ws_series(hass, coordinator, msg):
    return coordinator.series_state(msg["hours"])


@_command("harvest_save", {vol.Required("harvest"): dict})
async def ws_harvest_save(hass, coordinator, msg):
    await coordinator.async_save_harvest(msg["harvest"])
    return coordinator.panel_state()


@_command("harvest_delete", {vol.Required("harvest_id"): str})
async def ws_harvest_delete(hass, coordinator, msg):
    await coordinator.async_delete_harvest(msg["harvest_id"])
    return coordinator.panel_state()


@_command("seed_save", {vol.Required("seed"): dict})
async def ws_seed_save(hass, coordinator, msg):
    await coordinator.async_save_seed(msg["seed"])
    return coordinator.panel_state()


@_command("seed_delete", {vol.Required("seed_id"): str})
async def ws_seed_delete(hass, coordinator, msg):
    await coordinator.async_delete_seed(msg["seed_id"])
    return coordinator.panel_state()


@_command("seed_use", {vol.Required("seed_id"): str, vol.Required("qty"): vol.All(int, vol.Range(min=1, max=1000))})
async def ws_seed_use(hass, coordinator, msg):
    await coordinator.async_use_seeds(msg["seed_id"], msg["qty"])
    return coordinator.panel_state()


@_command("photo_list", {vol.Required("batch_id"): str})
async def ws_photo_list(hass, coordinator, msg):
    return {"photos": coordinator.photo_list(msg["batch_id"])}


@_command("photo_images", {vol.Required("ids"): [str], vol.Optional("thumb", default=True): bool})
async def ws_photo_images(hass, coordinator, msg):
    return {"images": await coordinator.async_photo_images(msg["ids"], msg["thumb"])}


@_command(
    "photo_add",
    {
        vol.Required("batch_id"): str,
        vol.Required("image"): str,
        vol.Required("thumb"): str,
        vol.Optional("note", default=""): str,
        vol.Optional("analyze", default=False): bool,
    },
)
async def ws_photo_add(hass, coordinator, msg):
    result = await coordinator.async_add_photo(
        msg["batch_id"], msg["image"], msg["thumb"], msg["note"], msg["analyze"]
    )
    return {**result, "photos": coordinator.photo_list(msg["batch_id"])}


@_command("photo_analyze", {vol.Required("photo_id"): str})
async def ws_photo_analyze(hass, coordinator, msg):
    record = await coordinator.async_analyze_photo(msg["photo_id"])
    return {"photos": coordinator.photo_list(record["batch_id"])}


@_command("photo_delete", {vol.Required("photo_id"): str, vol.Required("batch_id"): str})
async def ws_photo_delete(hass, coordinator, msg):
    await coordinator.async_delete_photo(msg["photo_id"])
    return {"photos": coordinator.photo_list(msg["batch_id"]), "state": coordinator.panel_state()}


COMMANDS = (
    ws_state, ws_summary, ws_batch_fed, ws_batch_save, ws_batch_delete, ws_batch_stage, ws_settings_save,
    ws_water, ws_ask, ws_chat_clear, ws_variety,
    ws_soak_save, ws_soak_delete, ws_tray_save, ws_tray_move, ws_tray_delete, ws_sow, ws_cell_set,
    ws_series, ws_harvest_save, ws_harvest_delete, ws_seed_save, ws_seed_delete, ws_seed_use,
    ws_photo_list, ws_photo_images, ws_photo_add, ws_photo_analyze, ws_photo_delete,
)


def async_register(hass: HomeAssistant) -> None:
    for command in COMMANDS:
        websocket_api.async_register_command(hass, command)
