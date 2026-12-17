"""Test dell'integrazione dentro Home Assistant."""
from __future__ import annotations

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_mock_service,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMockResponse,
)

from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

DOMAIN = "pepper_farm"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-flash-latest:generateContent"

pytestmark = pytest.mark.usefixtures("no_frontend")

CONFIG = {
    "lamp": "switch.lamp",
    "mats": "switch.mats",
    "air_temp": "sensor.air_t",
    "air_humidity": "sensor.air_h",
    "substrate_temp": "sensor.sub_t",
    "lamp_power": "sensor.lamp_w",
    "valve": "switch.valve",
    "rain_24h": "sensor.rain",
    "soil_outdoor": ["sensor.soil_a", "sensor.soil_b"],
    "weather": "weather.casa",
    "notify": ["mobile_app_test"],
    "gemini_api_key": "KEY",
    "gemini_model": "gemini-flash-latest",
}

# 12:00 a Roma a gennaio / 06:31 a Roma a maggio (UTC)
NOON_JAN = "2026-01-20 11:00:00"
MORNING_MAY = "2026-05-10 04:31:00"
EARLY_MAY = "2026-05-10 04:00:00"  # 06:00 a Roma, prima dell'orario di irrigazione


def set_states(hass, **states):
    for entity_id, value in states.items():
        hass.states.async_set(entity_id.replace("__", "."), value)


async def setup(hass, config=None, **states):
    base = {
        "switch__lamp": "off", "switch__mats": "off", "switch__valve": "off",
        "sensor__air_t": "24", "sensor__air_h": "60", "sensor__sub_t": "25",
    }
    base.update(states)
    set_states(hass, **base)
    await hass.config.async_set_time_zone("Europe/Rome")
    entry = MockConfigEntry(domain=DOMAIN, data=config or CONFIG, title="Pepper Farm")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, entry.runtime_data


def batch(stage="germination", species="chinense", sown=None, name="Habanero"):
    return {
        "name": name, "species": species, "qty": 4, "stage": stage,
        "sown_on": (sown or dt_util.now().date()).isoformat(),
    }


def called(calls, entity_id):
    return [c for c in calls if c.data["entity_id"] == entity_id]


# ---------------------------------------------------------------- serra
async def test_mats_heat_during_germination(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__sub_t="20")
    await coordinator.async_save_batch(batch("germination", "chinense"))
    assert called(ons, "switch.mats")
    assert coordinator.data["demand"]["substrate_c"] == 23.0
    assert not called(ons, "switch.lamp")  # in germinazione la luce non serve


async def test_mats_off_when_warm_and_when_sensor_dies(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, switch__mats="on", sensor__sub_t="31")
    await coordinator.async_save_batch(batch())
    assert called(offs, "switch.mats")

    offs.clear()
    set_states(hass, sensor__sub_t="unavailable")
    await coordinator.async_refresh()
    assert called(offs, "switch.mats")
    assert any(a["key"] == "mats_sensor_stale" for a in coordinator.data["alerts"])


async def test_mats_overheat_cut(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, switch__mats="on", sensor__sub_t="34")
    await coordinator.async_save_batch(batch())
    assert called(offs, "switch.mats")
    assert any(a["key"] == "mats_overheat" for a in coordinator.data["alerts"])


async def test_lamp_on_for_seedlings_in_daytime(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    assert called(ons, "switch.lamp")
    assert coordinator.data["demand"]["light_hours"] == 16.0


async def test_lamp_off_at_night(hass, freezer):
    freezer.move_to("2026-01-20 22:30:00")  # 23:30 a Roma
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, switch__lamp="on")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    assert called(offs, "switch.lamp")


async def test_lamp_overheat_protection(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__air_t="33")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    assert not called(ons, "switch.lamp")
    assert any(a["key"] == "lamp_overheat" for a in coordinator.data["alerts"])


async def test_lamp_without_power_alert(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__lamp_w="130")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    hass.states.async_set("switch.lamp", "on")
    hass.states.async_set("sensor.lamp_w", "0")
    freezer.tick(timedelta(minutes=5))
    await coordinator.async_refresh()
    assert any(a["key"] == "lamp_no_power" for a in coordinator.data["alerts"])


async def test_air_alert_needs_persistence_and_notifies(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    _, coordinator = await setup(hass, sensor__air_t="31")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not any(a["key"] == "air_hot" for a in coordinator.data["alerts"])
    freezer.tick(timedelta(minutes=21))
    hass.states.async_set("sensor.air_t", "31")
    hass.states.async_set("sensor.air_h", "60")
    hass.states.async_set("sensor.sub_t", "25")
    await coordinator.async_refresh()
    assert any(a["key"] == "air_hot" for a in coordinator.data["alerts"])
    assert len(notes) == 1
    await coordinator.async_refresh()
    assert len(notes) == 1  # niente spam: c'è una pausa tra le notifiche uguali


async def test_automation_switch_stops_commands(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass)
    registry = er.async_get(hass)
    switch_id = registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_greenhouse_auto")
    assert switch_id
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
    assert coordinator.settings["greenhouse"]["auto"] is False
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    assert not ons


# ---------------------------------------------------------- irrigazione
async def test_manual_watering_opens_and_closes_valve(hass, freezer):
    freezer.move_to(MORNING_MAY)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_start_watering(10)
    assert called(ons, "switch.valve")
    assert coordinator.data["irrigation"]["run"]["minutes"] == 10
    with pytest.raises(ServiceValidationError):
        await coordinator.async_start_watering(5)  # già in corso
    await coordinator.async_finish_watering("manual")
    assert called(offs, "switch.valve")
    assert coordinator.data["irrigation"]["run"] is None
    assert len(coordinator.stored["history"]) == 1


async def test_watering_is_capped(hass, freezer):
    freezer.move_to(MORNING_MAY)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_start_watering(500)
    assert coordinator.data["irrigation"]["run"]["minutes"] == 45


async def test_run_closes_itself_when_time_is_up(hass, freezer):
    freezer.move_to(MORNING_MAY)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_start_watering(5)
    freezer.tick(timedelta(minutes=6))
    await coordinator.async_refresh()
    assert called(offs, "switch.valve")
    assert coordinator.data["irrigation"]["run"] is None


async def test_valve_found_open_at_startup_is_closed(hass, freezer):
    freezer.move_to(MORNING_MAY)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass, switch__valve="on")
    assert called(offs, "switch.valve")


async def test_scheduled_irrigation_runs_for_outdoor_plants(hass, freezer):
    freezer.move_to(EARLY_MAY)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__rain="0", sensor__soil_a="40", sensor__soil_b="44")
    await coordinator.async_save_batch(batch("outdoor", "annuum"))
    freezer.move_to(MORNING_MAY)
    await coordinator.async_refresh()
    assert called(ons, "switch.valve")
    assert coordinator.data["irrigation"]["run"]["reason"] == "scheduled"
    assert coordinator.data["readings"]["soil_out"] == 42.0


async def test_scheduled_irrigation_skips_after_rain(hass, freezer):
    freezer.move_to(EARLY_MAY)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__rain="9")
    await coordinator.async_save_batch(batch("outdoor", "annuum"))
    freezer.move_to(MORNING_MAY)
    await coordinator.async_refresh()
    assert not called(ons, "switch.valve")
    assert coordinator.stored["state"]["last_decision"]["reason"] == "rain"
    assert any("saltata" in e["msg"] for e in coordinator.data["events"])
    # la pioggia conta come bagnatura: domani non è "dovuta" prima del tempo
    assert coordinator.stored["state"]["last_wet_date"] == dt_util.now().date().isoformat()


async def test_slot_runs_only_once_a_day(hass, freezer):
    freezer.move_to(EARLY_MAY)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__rain="0")
    await coordinator.async_save_batch(batch("outdoor", "annuum"))
    freezer.move_to(MORNING_MAY)
    await coordinator.async_refresh()
    assert len(called(ons, "switch.valve")) == 1
    await coordinator.async_finish_watering("manual")
    await coordinator.async_refresh()
    assert len(called(ons, "switch.valve")) == 1
    assert offs


async def test_no_irrigation_without_outdoor_plants(hass, freezer):
    freezer.move_to(MORNING_MAY)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    await coordinator.async_refresh()
    assert not called(ons, "switch.valve")


# ------------------------------------------------- calendario e meteo
async def test_calendar_notifies_once(hass, freezer):
    freezer.move_to("2026-01-22 07:00:00")  # 08:00 a Roma, prima dell'ora dei promemoria
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    _, coordinator = await setup(hass)
    sown = dt_util.now().date() - timedelta(days=10)
    await coordinator.async_save_batch(batch("germination", "chinense", sown=sown))
    assert not notes
    freezer.move_to("2026-01-22 09:00:00")  # 10:00 a Roma
    set_states(hass, sensor__air_t="24", sensor__air_h="60", sensor__sub_t="25")  # sensori freschi
    await coordinator.async_refresh()
    assert len(notes) == 1 and "germogli" in notes[0].data["message"]
    await coordinator.async_refresh()
    assert len(notes) == 1


async def test_weather_gate_and_cold_alert(hass, freezer):
    freezer.move_to("2026-05-10 06:00:00")  # 08:00 a Roma
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    today = dt_util.now().date()

    def forecast(lows):
        return {"weather.casa": {"forecast": [
            {"datetime": (today + timedelta(days=i)).isoformat(), "temperature": 22,
             "templow": low, "precipitation": 0}
            for i, low in enumerate(lows)
        ]}}

    async_mock_service(
        hass, "weather", "get_forecasts", response=forecast([13, 14, 12, 15, 16, 14]),
        supports_response=SupportsResponse.ONLY,
    )
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("vegetative", "annuum", sown=today - timedelta(days=40)))
    freezer.move_to("2026-05-10 09:00:00")  # 11:00 a Roma
    await coordinator.async_refresh()
    messages = " ".join(n.data["message"] for n in notes)
    assert "puoi trapiantare" in messages and "indurimento" in messages


async def test_cold_forecast_alert_for_outdoor_plants(hass, freezer):
    freezer.move_to("2026-05-10 09:00:00")
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    async_mock_service(hass, "notify", "mobile_app_test")
    today = dt_util.now().date()
    response = {"weather.casa": {"forecast": [
        {"datetime": (today + timedelta(days=i)).isoformat(), "temperature": 15, "templow": 3}
        for i in range(3)
    ]}}
    async_mock_service(hass, "weather", "get_forecasts", response=response,
                       supports_response=SupportsResponse.ONLY)
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("outdoor", "annuum"))
    assert any(a["key"] == "cold_forecast" for a in coordinator.data["alerts"])


# ---------------------------------------------------- piante e servizi
async def test_stage_changes_set_dates_and_services(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await hass.services.async_call(
        DOMAIN, "add_batch", {"name": "Jalapeño", "species": "annuum", "quantity": 6}, blocking=True
    )
    saved = coordinator.stored["batches"][0]
    assert saved["stage"] == "germination" and saved["qty"] == 6
    await hass.services.async_call(
        DOMAIN, "set_stage", {"batch": "jalapeño", "stage": "seedling"}, blocking=True
    )
    assert saved["stage"] == "seedling" and saved["germinated_on"]
    await hass.services.async_call(
        DOMAIN, "set_stage", {"batch": saved["id"], "stage": "outdoor"}, blocking=True
    )
    assert saved["transplanted_on"]
    with pytest.raises(ServiceValidationError):
        await coordinator.async_set_stage("non esiste", "seedling")


async def test_batch_validation_and_delete(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    with pytest.raises(ServiceValidationError):
        await coordinator.async_save_batch({"name": "  "})
    saved = await coordinator.async_save_batch({"name": "X", "species": "boh", "qty": "abc", "stage": "boh"})
    assert saved["species"] == "annuum" and saved["qty"] == 1 and saved["stage"] == "germination"
    await coordinator.async_delete_batch(saved["id"])
    assert coordinator.stored["batches"] == []
    with pytest.raises(ServiceValidationError):
        await coordinator.async_delete_batch("nope")


async def test_state_is_restored_after_reload(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("seedling", "annuum", name="Cayenna"))
    await coordinator.async_save_settings({"irrigation": {"minutes": 33}})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    restored = entry.runtime_data
    assert restored.stored["batches"][0]["name"] == "Cayenna"
    assert restored.settings["irrigation"]["minutes"] == 33


async def test_entities_expose_values(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass, sensor__air_t="25", sensor__air_h="60")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    await hass.async_block_till_done()
    registry = er.async_get(hass)

    def state_of(domain, key):
        entity_id = registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
        assert entity_id, key
        return hass.states.get(entity_id)

    vpd = float(state_of("sensor", "vpd").state)
    assert 0.8 < vpd < 1.3
    assert state_of("sensor", "plants").state == "4"
    assert state_of("sensor", "tent_stage").state == "Piantina"
    assert state_of("binary_sensor", "alert").state == "off"
    assert state_of("button", "water_now")


# ------------------------------------------------------------ websocket
async def test_websocket_flow(hass, hass_ws_client):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    client = await hass_ws_client(hass)

    await client.send_json({"id": 1, "type": "pepper_farm/batch_save",
                            "batch": {"name": "Reaper", "species": "chinense", "qty": 2,
                                      "sown_on": "2026-01-15", "stage": "germination"}})
    msg = await client.receive_json()
    assert msg["success"], msg
    batch_id = msg["result"]["batches"][0]["id"]
    assert msg["result"]["species"]["chinense"]["germ_days"] == [8, 30]

    await client.send_json({"id": 2, "type": "pepper_farm/batch_stage", "batch_id": batch_id, "stage": "seedling"})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["batches"][0]["stage"] == "seedling"

    await client.send_json({"id": 3, "type": "pepper_farm/settings_save",
                            "settings": {"irrigation": {"minutes": 18, "bogus": 1}}})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["settings"]["irrigation"]["minutes"] == 18

    await client.send_json({"id": 4, "type": "pepper_farm/water", "action": "start", "minutes": 7})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["irrigation"]["run"]["minutes"] == 7
    await client.send_json({"id": 5, "type": "pepper_farm/water", "action": "stop"})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["irrigation"]["run"] is None

    await client.send_json({"id": 6, "type": "pepper_farm/batch_delete", "batch_id": batch_id})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["batches"] == []


async def test_websocket_errors_are_readable(hass, hass_ws_client):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass, config={**CONFIG, "valve": None, "gemini_api_key": None})
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "pepper_farm/water", "action": "start"})
    msg = await client.receive_json()
    assert not msg["success"] and "valvola" in msg["error"]["message"]
    await client.send_json({"id": 2, "type": "pepper_farm/ask", "question": "ciao"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "gemini_error"


# --------------------------------------------------------------- Gemini
async def test_gemini_answer_is_saved_in_chat(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, json={
        "candidates": [{"content": {"parts": [{"text": "Controlla il drenaggio."}]}}]})
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    answer = await coordinator.async_ask("Perché ingialliscono?", image_b64="QUJD")
    assert answer == "Controlla il drenaggio."
    assert [m["role"] for m in coordinator.stored["chat"]] == ["user", "model"]
    body = aioclient_mock.mock_calls[0][2]
    text_part = body["contents"][0]["parts"][0]["text"]
    assert "Perché ingialliscono?" in text_part and "Piantina" in text_part
    assert body["contents"][0]["parts"][1]["inline_data"]["data"] == "QUJD"
    assert aioclient_mock.mock_calls[0][3]["x-goog-api-key"] == "KEY"


async def test_gemini_retries_without_thinking_config(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    seen = []

    async def side_effect(method, url, data):
        seen.append(data)
        if "thinkingConfig" in data["generationConfig"]:
            return AiohttpClientMockResponse(
                method, url, status=400, json={"error": {"message": "thinking not supported"}})
        return AiohttpClientMockResponse(
            method, url, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    aioclient_mock.post(GEMINI_URL, side_effect=side_effect)
    _, coordinator = await setup(hass)
    assert await coordinator.async_ask("ciao") == "ok"
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("status", "text"),
    [(429, "Quota"), (403, "Chiave API"), (500, "errore")],
)
async def test_gemini_errors(hass, aioclient_mock, freezer, status, text):
    from custom_components.pepper_farm.gemini import GeminiError

    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, status=status, json={"error": {"message": "boom"}})
    _, coordinator = await setup(hass)
    with pytest.raises(GeminiError, match=text):
        await coordinator.async_ask("ciao")


async def test_gemini_variety_lookup(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    payload = ('{"species": "chinense", "scoville_min": 800000, "scoville_max": 1000000, '
               '"germ_days_min": 14, "germ_days_max": 35, "notes": "Molto lenta a germinare."}')
    aioclient_mock.post(GEMINI_URL, json={"candidates": [{"content": {"parts": [{"text": payload}]}}]})
    _, coordinator = await setup(hass)
    info = await coordinator.async_variety("Bhut Jolokia")
    assert info["species"] == "chinense" and info["scoville_max"] == 1000000


async def test_ask_gemini_service_returns_response(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, json={"candidates": [{"content": {"parts": [{"text": "Ciao!"}]}}]})
    await setup(hass)
    result = await hass.services.async_call(
        DOMAIN, "ask_gemini", {"question": "Come stai?"}, blocking=True, return_response=True)
    assert result == {"answer": "Ciao!"}


# ---------------------------------------------------- configurazione guidata
async def test_config_flow_full_and_single_instance(hass):
    from homeassistant import config_entries

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] == "form" and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"lamp": "switch.lamp", "substrate_temp": "sensor.sub_t"})
    assert result["step_id"] == "garden"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"valve": "switch.valve"})
    assert result["step_id"] == "notify"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["step_id"] == "gemini"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"gemini_api_key": "abc", "gemini_model": "gemini-flash-latest"})
    assert result["type"] == "create_entry"
    assert result["data"]["lamp"] == "switch.lamp"
    assert result["data"]["valve"] == "switch.valve"
    assert result["data"]["mats"] is None
    await hass.async_block_till_done()
    again = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert again["type"] == "abort"


async def test_options_flow_edits_and_clears(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, _ = await setup(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "user"
    # svuoto la sonda del substrato, il resto resta com'è
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lamp": "switch.lamp", "mats": "switch.mats", "air_temp": "sensor.air_t"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"valve": "switch.valve"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"gemini_model": "gemini-flash-latest"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.options["substrate_temp"] is None
    assert entry.options["valve"] == "switch.valve"
    assert entry.runtime_data.config["substrate_temp"] is None


# ------------------------------------------------- umidificatore, concimazione, vaso
HUMID_CONFIG = {**CONFIG, "humidifier": "switch.humid"}


async def test_humidifier_follows_stage_target_with_safeties(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HUMID_CONFIG, switch__humid="off", sensor__air_h="45")
    # appena avviato c'è una pausa di 2 minuti che protegge l'umidificatore dalle accensioni ravvicinate
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not called(ons, "switch.humid")
    assert coordinator.data["greenhouse"]["humid_reason"] == "cooldown"
    freezer.tick(timedelta(minutes=3))
    set_states(hass, sensor__air_h="45", sensor__air_t="24", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert called(ons, "switch.humid")
    assert coordinator.data["greenhouse"]["humid_reason"] == "humidifying"

    # abbastanza umido: si spegne
    hass.states.async_set("switch.humid", "on")
    offs.clear()
    set_states(hass, sensor__air_h="69", sensor__air_t="24", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert called(offs, "switch.humid")

    # sensore che non risponde: spento e avviso
    offs.clear()
    hass.states.async_set("switch.humid", "on")
    set_states(hass, sensor__air_h="unavailable")
    await coordinator.async_refresh()
    assert called(offs, "switch.humid")
    assert any(a["key"] == "humidifier_sensor_stale" for a in coordinator.data["alerts"])


async def test_humidifier_stays_off_while_seeds_are_under_film(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HUMID_CONFIG, switch__humid="off", sensor__air_h="38")
    await coordinator.async_save_batch(batch("germination", "chinense"))
    freezer.tick(timedelta(minutes=30))
    set_states(hass, sensor__air_h="38", sensor__air_t="24", sensor__sub_t="23")
    await coordinator.async_refresh()
    assert not called(ons, "switch.humid")
    assert coordinator.data["greenhouse"]["humid_reason"] == "no_demand"
    # nessun falso allarme di aria secca: i semi stanno sotto la pellicola
    freezer.tick(timedelta(minutes=30))
    set_states(hass, sensor__air_h="38", sensor__air_t="24", sensor__sub_t="23")
    await coordinator.async_refresh()
    assert not any(a["key"] == "rh_low" for a in coordinator.data["alerts"])
    assert coordinator.data["demand"]["humidify"] is False


async def test_humidifier_stops_after_max_run_then_rests(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HUMID_CONFIG, switch__humid="on", sensor__air_h="45")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert coordinator.data["greenhouse"]["humid_reason"] == "humidifying"
    ons.clear()
    offs.clear()
    freezer.tick(timedelta(minutes=31))
    set_states(hass, sensor__air_h="45", sensor__air_t="24", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert called(offs, "switch.humid")
    assert any(a["key"] == "humidifier_long" for a in coordinator.data["alerts"])
    assert coordinator.data["greenhouse"]["humidifier_resting"]

    # durante il riposo non riparte, anche se l'aria è secca
    hass.states.async_set("switch.humid", "off")
    ons.clear()
    freezer.tick(timedelta(minutes=5))
    set_states(hass, sensor__air_h="45", sensor__air_t="24", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert not called(ons, "switch.humid")

    # finito il riposo riparte
    freezer.tick(timedelta(minutes=6))
    set_states(hass, sensor__air_h="45", sensor__air_t="24", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert called(ons, "switch.humid")
    assert not any(a["key"] == "humidifier_long" for a in coordinator.data["alerts"])


async def test_humidifier_automation_switch_and_missing_entity(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass, HUMID_CONFIG, switch__humid="off", sensor__air_h="45")
    registry = er.async_get(hass)
    switch_id = registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_humidifier_auto")
    assert switch_id
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
    assert coordinator.settings["greenhouse"]["humidifier_auto"] is False
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not called(ons, "switch.humid")
    assert coordinator.panel_state()["configured"]["humidifier"] is True


async def test_no_humidifier_means_no_commands(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__air_h="30")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not called(ons, "switch.humid")
    assert coordinator.panel_state()["configured"]["humidifier"] is False


# ------------------------------------------------------- riscaldatore dell'aria
HEATER_CONFIG = {**CONFIG, "heater": "switch.heater", "heater_power": "sensor.heater_w"}


def refresh_states(hass, **extra):
    states = {"sensor__air_t": "24", "sensor__air_h": "60", "sensor__sub_t": "25"}
    states.update(extra)
    set_states(hass, **states)


async def test_heater_warms_a_cold_tent_and_stops_when_warm(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HEATER_CONFIG, switch__heater="off", sensor__air_t="17")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    # appena avviato c'è una pausa breve che protegge il relè
    assert not called(ons, "switch.heater")
    assert coordinator.data["greenhouse"]["heater_reason"] == "cooldown"
    assert coordinator.data["demand"]["heater_c"] == 22.0

    freezer.tick(timedelta(minutes=4))
    refresh_states(hass, sensor__air_t="17")
    await coordinator.async_refresh()
    assert called(ons, "switch.heater")
    assert coordinator.data["greenhouse"]["heater_reason"] == "heating"

    # abbastanza caldo: si spegne
    hass.states.async_set("switch.heater", "on")
    freezer.tick(timedelta(minutes=5))
    offs.clear()
    refresh_states(hass, sensor__air_t="24.5")
    await coordinator.async_refresh()
    assert called(offs, "switch.heater")
    assert coordinator.data["greenhouse"]["heater_reason"] == "satisfied"


async def test_heater_safeties_overheat_and_silent_sensor(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HEATER_CONFIG, switch__heater="on", sensor__air_t="31")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert called(offs, "switch.heater")  # nessuna pausa per le sicurezze
    assert any(a["key"] == "heater_overheat" for a in coordinator.data["alerts"])
    assert coordinator.data["greenhouse"]["heater_locked"] is True

    # sensore che non risponde: spento e avviso
    offs.clear()
    hass.states.async_set("switch.heater", "on")
    set_states(hass, sensor__air_t="unavailable")
    await coordinator.async_refresh()
    assert called(offs, "switch.heater")
    assert any(a["key"] == "heater_sensor_stale" for a in coordinator.data["alerts"])


async def test_heater_needs_a_fresh_air_reading(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    offs = async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HEATER_CONFIG, switch__heater="on", sensor__air_t="17")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert coordinator.data["greenhouse"]["heater_reason"] == "heating"
    offs.clear()
    # il sensore resta fermo a 17 °C per 15 minuti (la soglia del riscaldatore è 10): spento
    freezer.tick(timedelta(minutes=15))
    await coordinator.async_refresh()
    assert called(offs, "switch.heater")
    assert any(a["key"] == "heater_sensor_stale" for a in coordinator.data["alerts"])


async def test_heater_automation_switch_and_missing_entity(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass, HEATER_CONFIG, switch__heater="off", sensor__air_t="17")
    registry = er.async_get(hass)
    switch_id = registry.async_get_entity_id("switch", DOMAIN, f"{entry.entry_id}_heater_auto")
    assert switch_id
    await hass.services.async_call("switch", "turn_off", {"entity_id": switch_id}, blocking=True)
    assert coordinator.settings["greenhouse"]["heater_auto"] is False
    freezer.tick(timedelta(minutes=5))
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not called(ons, "switch.heater")
    assert coordinator.panel_state()["configured"]["heater"] is True


async def test_no_heater_means_no_commands(hass, freezer):
    freezer.move_to(NOON_JAN)
    ons = async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, sensor__air_t="12")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    assert not called(ons, "switch.heater")
    assert coordinator.panel_state()["configured"]["heater"] is False
    assert coordinator.card_summary()["heater_on"] is None
    # il freddo resta segnalato come sempre
    freezer.tick(timedelta(minutes=25))
    refresh_states(hass, sensor__air_t="12")
    await coordinator.async_refresh()
    assert any(a["key"] == "air_cold" for a in coordinator.data["alerts"])


async def test_heater_power_alerts(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    # acceso (e l'aria è già a posto) ma non consuma: manopola bassa o presa staccata
    _, coordinator = await setup(
        hass, HEATER_CONFIG, switch__heater="on", sensor__air_t="23", sensor__heater_w="0")
    await coordinator.async_save_batch(batch("vegetative", "annuum"))
    freezer.tick(timedelta(minutes=4))
    refresh_states(hass, sensor__air_t="23", sensor__heater_w="0")
    await coordinator.async_refresh()
    assert any(a["key"] == "heater_no_power" for a in coordinator.data["alerts"])

    # spento ma consuma: relè incollato
    hass.states.async_set("switch.heater", "off")
    freezer.tick(timedelta(minutes=4))
    refresh_states(hass, sensor__air_t="23", sensor__heater_w="310")
    await coordinator.async_refresh()
    assert any(a["key"] == "heater_stuck" for a in coordinator.data["alerts"])
    assert not any(a["key"] == "heater_no_power" for a in coordinator.data["alerts"])


async def test_mark_fed_service_updates_dates_and_sensors(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass)
    sown = dt_util.now().date() - timedelta(days=30)
    await coordinator.async_save_batch(batch("seedling", "annuum", sown=sown))
    coordinator.stored["batches"][0]["stage_since"] = sown.isoformat()
    await coordinator.async_refresh()
    today = dt_util.now().date()
    first = coordinator.data["batches"][0]["fert"]
    assert first["applies"] and first["due"]
    assert len(coordinator.data["fertilizer"]["due"]) == 1

    await hass.services.async_call(DOMAIN, "mark_fed", {"batch": "habanero"}, blocking=True)
    view = coordinator.data["batches"][0]
    assert view["fed_on"] == today.isoformat() and view["fed_count"] == 1
    assert view["fert"]["next"] == (today + timedelta(days=7)).isoformat()
    assert not view["fert"]["due"] and coordinator.data["fertilizer"]["due"] == []

    await hass.services.async_call(
        DOMAIN, "mark_fed", {"batch": view["id"], "date": (today - timedelta(days=2)).isoformat()},
        blocking=True,
    )
    assert coordinator.data["batches"][0]["fed_on"] == (today - timedelta(days=2)).isoformat()

    await hass.async_block_till_done()
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_next_fertilization")
    assert entity_id and hass.states.get(entity_id).state == (today + timedelta(days=5)).isoformat()
    due_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_fertilizer_due")
    assert hass.states.get(due_id).state == "0"

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "mark_fed", {"batch": "non esiste"}, blocking=True)


async def test_fertilizer_reminder_once_a_day_and_respects_switch(hass, freezer):
    freezer.move_to("2026-01-22 07:00:00")  # 08:00 a Roma, prima dei promemoria
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    _, coordinator = await setup(hass)
    sown = dt_util.now().date() - timedelta(days=30)
    await coordinator.async_save_batch(batch("seedling", "annuum", sown=sown))
    coordinator.stored["batches"][0]["stage_since"] = sown.isoformat()
    assert not notes
    freezer.move_to("2026-01-22 09:00:00")  # 10:00 a Roma
    set_states(hass, sensor__air_t="24", sensor__air_h="60", sensor__sub_t="25")
    await coordinator.async_refresh()
    texts = [n.data["message"] for n in notes]
    assert any("concim" in t.lower() for t in texts)
    count = len(notes)
    await coordinator.async_refresh()
    assert len(notes) == count  # una volta al giorno


async def test_fertilizer_reminders_can_be_turned_off(hass, freezer):
    freezer.move_to("2026-01-22 07:00:00")
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    _, coordinator = await setup(hass)
    await coordinator.async_save_settings({"fertilizer": {"enabled": False}})
    sown = dt_util.now().date() - timedelta(days=30)
    await coordinator.async_save_batch(batch("seedling", "annuum", sown=sown))
    coordinator.stored["batches"][0]["stage_since"] = sown.isoformat()
    freezer.move_to("2026-01-22 09:00:00")
    set_states(hass, sensor__air_t="24", sensor__air_h="60", sensor__sub_t="25")
    await coordinator.async_refresh()
    assert not any("concim" in n.data["message"].lower() for n in notes)
    assert coordinator.data["fertilizer"]["due"] == []


async def test_pot_and_ground_are_saved_and_checked(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    saved = await coordinator.async_save_batch({**batch("outdoor", "chinense"), "pot_l": 5})
    pot = coordinator.data["batches"][0]["pot"]
    assert saved["pot_l"] == 5.0 and pot["too_small"] and pot["final_best_l"] == 15

    await coordinator.async_save_batch({**batch("outdoor", "chinense"), "id": saved["id"], "pot_l": 18})
    assert not coordinator.data["batches"][0]["pot"]["too_small"]
    await coordinator.async_save_batch(
        {**batch("outdoor", "chinense"), "id": saved["id"], "pot_l": 0, "in_ground": True}
    )
    view = coordinator.data["batches"][0]
    assert view["pot_l"] is None and view["in_ground"] and view["fert"]["in_ground"]


async def test_hardening_batch_shows_the_four_day_phase(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch(batch("hardening", "annuum"))
    assert coordinator.data["batches"][0]["hardening"]["phase"] == "ombra totale"


async def test_websocket_fed_and_card_summary(hass, hass_ws_client, hass_admin_user, hass_read_only_user, hass_client, hass_access_token):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, HUMID_CONFIG, switch__humid="off")
    sown = dt_util.now().date() - timedelta(days=20)
    await coordinator.async_save_batch(batch("seedling", "annuum", sown=sown))
    batch_id = coordinator.stored["batches"][0]["id"]
    client = await hass_ws_client(hass)

    await client.send_json({"id": 1, "type": "pepper_farm/batch_fed", "batch_id": batch_id})
    msg = await client.receive_json()
    assert msg["success"], msg
    assert msg["result"]["batches"][0]["fed_count"] == 1
    assert msg["result"]["pot_final"]["chinense"] == [12, 20, 15, 7]

    await client.send_json({"id": 2, "type": "pepper_farm/batch_fed", "batch_id": "nope"})
    msg = await client.receive_json()
    assert not msg["success"] and "non trovate" in msg["error"]["message"]

    await client.send_json({"id": 3, "type": "pepper_farm/summary"})
    msg = await client.receive_json()
    assert msg["success"], msg
    summary = msg["result"]
    assert summary["plants"] == {"batches": 1, "total": 4, "indoor": 4, "outdoor": 0}
    assert summary["fert_due"] == 0 and summary["humidifier_on"] is False
    assert "air_temp" in summary and "alerts" in summary


async def test_card_summary_is_readable_by_non_admin_but_commands_are_not(
    hass, hass_ws_client, hass_read_only_user, hass_access_token
):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass)
    from pytest_homeassistant_custom_component.common import MockUser  # noqa: F401

    token = await hass.auth.async_create_refresh_token(hass_read_only_user, "http://example.com")
    access = hass.auth.async_create_access_token(token)
    client = await hass_ws_client(hass, access)
    await client.send_json({"id": 1, "type": "pepper_farm/summary"})
    msg = await client.receive_json()
    assert msg["success"], msg
    await client.send_json({"id": 2, "type": "pepper_farm/state"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"
    await client.send_json({"id": 3, "type": "pepper_farm/batch_fed", "batch_id": "x"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"


async def test_gemini_context_includes_pot_and_feeding(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    seen = {}

    async def handler(method, url, data):
        seen["body"] = data
        return AiohttpClientMockResponse(
            method, url, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        )

    aioclient_mock.post(GEMINI_URL, side_effect=handler)
    _, coordinator = await setup(hass)
    await coordinator.async_save_batch({**batch("seedling", "annuum"), "pot_l": 1})
    await coordinator.async_ask("come stanno?")
    text = str(seen["body"])
    assert "vaso da 1 litri" in text and "ultima concimazione" in text


# ------------------------------------------------------------------ semina
async def sowing_setup(hass):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    return await setup(hass)


async def test_soak_notifies_at_48_and_after_72_hours(hass, freezer):
    freezer.move_to("2026-01-20 09:00:00")  # 10:00 a Roma
    notes = async_mock_service(hass, "notify", "mobile_app_test")
    _, coordinator = await sowing_setup(hass)
    await coordinator.async_save_soak({"name": "Reaper", "species": "chinense", "seeds": 4,
                                       "started_at": "2026-01-20T10:00"})
    soak = coordinator.stored["soaks"][0]
    assert soak["status"] == "soaking" and soak["started_at"].startswith("2026-01-20T10:00:00+01:00")
    freezer.move_to("2026-01-22 08:00:00")  # 47 ore dopo
    await coordinator.async_refresh()
    assert not notes
    freezer.move_to("2026-01-22 09:30:00")  # 48 ore e mezza
    await coordinator.async_refresh()
    assert len(notes) == 1 and "puoi seminare" in notes[0].data["message"]
    await coordinator.async_refresh()
    assert len(notes) == 1
    freezer.move_to("2026-01-23 10:30:00")  # 73 ore e mezza
    await coordinator.async_refresh()
    assert len(notes) == 2 and "semina oggi" in notes[1].data["message"]
    view = coordinator.panel_state()["sowing"]["soaks"][0]
    assert view["phase"] == "late"


async def test_soak_is_validated_and_editable(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    with pytest.raises(ServiceValidationError):
        await coordinator.async_save_soak({"name": " ", "seeds": 3})
    with pytest.raises(ServiceValidationError, match="futuro"):
        await coordinator.async_save_soak({"name": "X", "started_at": "2026-02-20T10:00"})
    soak = await coordinator.async_save_soak({"name": "Habanero", "seeds": "x"})
    assert soak["seeds"] == 1 and soak["species"] == "annuum"
    soak["notified"] = {"ready": "x"}
    again = await coordinator.async_save_soak({"id": soak["id"], "name": "Habanero", "seeds": 5,
                                               "started_at": "2026-01-19T08:00"})
    assert again["seeds"] == 5 and again["notified"] == {}  # nuovo inizio: gli avvisi ripartono
    assert len(coordinator.stored["soaks"]) == 1
    await coordinator.async_delete_soak(soak["id"])
    with pytest.raises(ServiceValidationError):
        await coordinator.async_delete_soak(soak["id"])


async def test_tray_resize_never_drops_occupied_cells(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    tray = await coordinator.async_save_tray({"name": "Sinistro", "rows": 3, "cols": 4})
    assert tray["row_counts"] == [4, 4, 4] and tray["cells"] == {} and "rows" not in tray
    await coordinator.async_sow({"tray_id": tray["id"], "name": "Reaper", "species": "chinense",
                                 "cells": [[2, 3]]})
    with pytest.raises(ServiceValidationError, match="C4"):
        await coordinator.async_save_tray({"id": tray["id"], "rows": 2, "cols": 4})
    with pytest.raises(ServiceValidationError, match="C4"):  # accorciare la fila 3 toglierebbe il bicchierino C4
        await coordinator.async_save_tray({"id": tray["id"], "row_counts": [4, 4, 3]})
    bigger = await coordinator.async_save_tray({"id": tray["id"], "name": "Sinistro", "row_counts": [6, 6, 6, 4]})
    assert bigger["row_counts"] == [6, 6, 6, 4] and "2:3" in bigger["cells"]
    kept = await coordinator.async_save_tray({"id": tray["id"], "name": "Sinistro", "front_first": True})
    assert kept["row_counts"] == [6, 6, 6, 4] and kept["front_first"] is True  # senza misure resta com'è
    default = await coordinator.async_save_tray({"rows": 1, "cols": 1})
    assert default["name"] == "Vaschetta 2"
    await coordinator.async_delete_tray(default["id"])
    with pytest.raises(ServiceValidationError):
        await coordinator.async_delete_tray(default["id"])


async def test_sowing_marks_cells_and_creates_or_grows_the_batch(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    soak = await coordinator.async_save_soak({"name": "Reaper", "species": "chinense", "seeds": 4})
    tray = await coordinator.async_save_tray({"name": "Sinistro", "rows": 2, "cols": 3})
    created = await coordinator.async_sow({"tray_id": tray["id"], "soak_id": soak["id"],
                                           "cells": [[0, 0], [0, 1], [0, 2]]})
    assert created["name"] == "Reaper" and created["species"] == "chinense"
    assert created["qty"] == 3 and created["stage"] == "germination"
    assert tray["cells"]["0:1"]["state"] == "sown" and tray["cells"]["0:1"]["batch_id"] == created["id"]
    assert coordinator.stored["soaks"][0]["status"] == "sown"
    # stessa varietà, stesso giorno: il gruppo cresce invece di duplicarsi
    again = await coordinator.async_sow({"tray_id": tray["id"], "name": "reaper", "species": "chinense",
                                         "cells": [[1, 0]]})
    assert again["id"] == created["id"] and again["qty"] == 4 and len(coordinator.stored["batches"]) == 1
    # un'altra varietà: gruppo nuovo
    other = await coordinator.async_sow({"tray_id": tray["id"], "name": "Jalapeño", "species": "annuum",
                                         "cells": [[1, 1]]})
    assert other["id"] != created["id"] and len(coordinator.stored["batches"]) == 2
    with pytest.raises(ServiceValidationError, match="occupato"):
        await coordinator.async_sow({"tray_id": tray["id"], "name": "X", "cells": [[0, 0]]})
    with pytest.raises(ServiceValidationError, match="almeno"):
        await coordinator.async_sow({"tray_id": tray["id"], "name": "X", "cells": []})
    with pytest.raises(ServiceValidationError, match="varietà"):
        await coordinator.async_sow({"tray_id": tray["id"], "cells": [[1, 2]]})
    with pytest.raises(ServiceValidationError, match="Vaschetta"):
        await coordinator.async_sow({"tray_id": "nope", "name": "X", "cells": [[1, 2]]})
    assert len(tray["cells"]) == 5  # i tentativi falliti non hanno toccato nulla


async def test_cell_states_keep_the_plant_count_in_step(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    tray = await coordinator.async_save_tray({"name": "T", "rows": 2, "cols": 2})
    batch_ = await coordinator.async_sow({"tray_id": tray["id"], "name": "Reaper", "species": "chinense",
                                          "cells": [[0, 0], [0, 1], [1, 0]]})
    assert batch_["qty"] == 3 and not batch_.get("germinated_on")
    await coordinator.async_set_cell(tray["id"], 0, 0, "germinated")
    assert tray["cells"]["0:0"]["state"] == "germinated" and tray["cells"]["0:0"]["germinated_on"] == "2026-01-20"
    assert batch_["germinated_on"] == "2026-01-20"
    await coordinator.async_set_cell(tray["id"], 0, 1, "lost")
    assert batch_["qty"] == 2
    await coordinator.async_set_cell(tray["id"], 0, 1, "lost")  # già perso: non conta due volte
    assert batch_["qty"] == 2
    await coordinator.async_set_cell(tray["id"], 0, 1, "sown")  # ripensamento
    assert batch_["qty"] == 3
    await coordinator.async_set_cell(tray["id"], 0, 0, "sown")
    assert tray["cells"]["0:0"]["germinated_on"] is None
    await coordinator.async_set_cell(tray["id"], 1, 0, "clear")
    assert "1:0" not in tray["cells"] and batch_["qty"] == 3
    with pytest.raises(ServiceValidationError, match="vuoto"):
        await coordinator.async_set_cell(tray["id"], 1, 0, "lost")
    with pytest.raises(ServiceValidationError, match="Azione"):
        await coordinator.async_set_cell(tray["id"], 0, 0, "boom")
    # eliminare il gruppo libera i suoi bicchierini
    await coordinator.async_delete_batch(batch_["id"])
    assert tray["cells"] == {}


async def test_sowing_survives_a_restart(hass, freezer):
    freezer.move_to(NOON_JAN)
    entry, coordinator = await sowing_setup(hass)
    tray = await coordinator.async_save_tray({"name": "T", "rows": 2, "cols": 2})
    await coordinator.async_sow({"tray_id": tray["id"], "name": "Reaper", "species": "chinense", "cells": [[1, 1]]})
    await coordinator.async_save_soak({"name": "Habanero", "seeds": 2})
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    sowing = entry.runtime_data.panel_state()["sowing"]
    assert sowing["trays"][0]["cells"]["1:1"]["name"] == "Reaper"
    assert sowing["soaks"][0]["name"] == "Habanero" and sowing["soak_hours"] == [48, 72]


async def test_websocket_sowing_flow(hass, hass_ws_client):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass)
    client = await hass_ws_client(hass)

    async def call(msg_id, kind, **payload):
        await client.send_json({"id": msg_id, "type": f"pepper_farm/{kind}", **payload})
        return await client.receive_json()

    msg = await call(1, "tray_save", tray={"name": "Destro", "rows": 2, "cols": 2})
    assert msg["success"], msg
    tray_id = msg["result"]["sowing"]["trays"][0]["id"]
    msg = await call(2, "soak_save", soak={"name": "Reaper", "species": "chinense", "seeds": 2})
    assert msg["success"], msg
    soak_id = msg["result"]["sowing"]["soaks"][0]["id"]
    assert msg["result"]["sowing"]["soaks"][0]["phase"] == "soaking"
    msg = await call(3, "sow", sowing={"tray_id": tray_id, "soak_id": soak_id, "cells": [[0, 0], [0, 1]]})
    assert msg["success"], msg
    assert msg["result"]["sowing"]["soaks"][0]["phase"] == "sown"
    assert msg["result"]["batches"][0]["qty"] == 2
    msg = await call(4, "cell_set", tray_id=tray_id, row=0, col=1, action="germinated")
    assert msg["success"] and msg["result"]["sowing"]["trays"][0]["cells"]["0:1"]["state"] == "germinated"
    msg = await call(5, "cell_set", tray_id=tray_id, row=1, col=1, action="lost")
    assert not msg["success"] and "vuoto" in msg["error"]["message"]
    msg = await call(6, "cell_set", tray_id=tray_id, row=0, col=1, action="bogus")
    assert not msg["success"]
    msg = await call(7, "soak_delete", soak_id=soak_id)
    assert msg["success"] and msg["result"]["sowing"]["soaks"] == []
    msg = await call(8, "tray_delete", tray_id=tray_id)
    assert msg["success"] and msg["result"]["sowing"]["trays"] == []


async def test_rows_of_different_length_and_moving_trays(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    left = await coordinator.async_save_tray({"name": "Sinistro", "row_counts": [6, 4, 2]})
    right = await coordinator.async_save_tray({"name": "Destro", "rows": 1, "cols": 3})
    batch_ = await coordinator.async_sow({"tray_id": left["id"], "name": "Reaper", "species": "chinense",
                                          "cells": [[0, 5], [2, 1]]})
    assert batch_["qty"] == 2
    with pytest.raises(ServiceValidationError, match="non esiste"):  # la fila C ha solo 2 bicchierini
        await coordinator.async_sow({"tray_id": left["id"], "name": "X", "cells": [[2, 2]]})
    state = coordinator.panel_state()["sowing"]
    assert state["trays"][0]["rows"] == 3 and state["trays"][0]["cols"] == 6
    assert state["trays"][0]["front_first"] is False and state["max_cols"] == 16 and state["max_rows"] == 12
    # ordine da sinistra a destra
    await coordinator.async_move_tray(right["id"], "left")
    assert [t["name"] for t in coordinator.panel_state()["sowing"]["trays"]] == ["Destro", "Sinistro"]
    await coordinator.async_move_tray(right["id"], "left")  # già a sinistra: nulla cambia
    assert [t["name"] for t in coordinator.stored["trays"]] == ["Destro", "Sinistro"]
    await coordinator.async_move_tray(right["id"], "right")
    assert [t["name"] for t in coordinator.stored["trays"]] == ["Sinistro", "Destro"]


async def test_old_trays_with_rows_and_cols_still_work(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    coordinator.stored["trays"].append({"id": "old", "name": "Vecchia", "rows": 2, "cols": 3, "cells": {}})
    state = coordinator.panel_state()["sowing"]["trays"][0]
    assert state["row_counts"] == [3, 3] and state["rows"] == 2 and state["cols"] == 3
    await coordinator.async_sow({"tray_id": "old", "name": "Reaper", "cells": [[1, 2]]})
    saved = await coordinator.async_save_tray({"id": "old", "name": "Vecchia", "row_counts": [3, 4]})
    assert "rows" not in saved and saved["row_counts"] == [3, 4]


# ============================================================ nuove funzioni 1.0.3
import base64  # noqa: E402
import os  # noqa: E402

SOLAR_CFG = {**CONFIG, "heater": "switch.heater", "solar_surplus": "sensor.solar"}


def jpeg_b64(n=20):
    return base64.b64encode(b"\xff\xd8\xff" + b"\x01" * n).decode()


# ---------------------------------------------------------------- fotovoltaico
async def test_solar_surplus_raises_the_targets_and_back(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(
        hass, SOLAR_CFG, switch__heater="off", sensor__solar="100", sensor__sub_t="20")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    base = coordinator.data["demand"]["substrate_c"]
    assert coordinator.data["greenhouse"]["solar"] == {"configured": True, "surplus_w": 100.0, "boost": False}

    set_states(hass, sensor__solar="900")
    await coordinator.async_refresh()
    assert coordinator.data["greenhouse"]["solar"]["boost"] is True
    assert coordinator.data["demand"]["substrate_c"] == base + 1.0
    assert any(e["kind"] == "solar" and "surplus" in e["msg"] for e in coordinator.data["events"])

    set_states(hass, sensor__solar="400")  # sotto la soglia ma sopra il 60 %: resta attivo
    await coordinator.async_refresh()
    assert coordinator.data["greenhouse"]["solar"]["boost"] is True

    set_states(hass, sensor__solar="100")
    await coordinator.async_refresh()
    assert coordinator.data["greenhouse"]["solar"]["boost"] is False
    assert coordinator.data["demand"]["substrate_c"] == base


async def test_solar_boost_ignored_when_disabled_inverted_or_sensor_dead(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, SOLAR_CFG, switch__heater="off", sensor__solar="900")
    await coordinator.async_save_batch(batch("seedling", "annuum"))
    assert coordinator.data["greenhouse"]["solar"]["boost"] is True

    set_states(hass, sensor__solar="unavailable")
    await coordinator.async_refresh()
    assert coordinator.data["greenhouse"]["solar"]["boost"] is False
    assert coordinator.data["greenhouse"]["solar"]["surplus_w"] is None

    set_states(hass, sensor__solar="-900")  # immette in rete con segno negativo
    await coordinator.async_save_settings({"greenhouse": {"solar_invert": True}})
    assert coordinator.data["greenhouse"]["solar"]["boost"] is True

    await coordinator.async_save_settings({"greenhouse": {"solar_boost": False}})
    assert coordinator.data["greenhouse"]["solar"]["boost"] is False


async def test_solar_not_configured_by_default(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    assert coordinator.data["greenhouse"]["solar"]["configured"] is False
    assert coordinator.panel_state()["configured"]["solar"] is False


# ---------------------------------------------------------------- storico
async def test_series_is_sampled_every_five_minutes_and_served(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass, switch__lamp="on")
    first = len(coordinator._series)
    assert first == 1
    await coordinator.async_refresh()
    assert len(coordinator._series) == first  # troppo presto per un altro campione
    freezer.tick(timedelta(minutes=5))
    set_states(hass, sensor__air_t="25.5")
    await coordinator.async_refresh()
    assert len(coordinator._series) == 2
    assert coordinator._series[-1]["a"] == 25.5 and coordinator._series[-1]["f"] & 1  # lampada accesa
    view = coordinator.series_state(24)
    assert view["configured"]["air"] and not view["configured"]["solar"]
    assert view["range"]["a"] == [24.0, 25.5]
    assert len(view["a"]) == view["n"]


async def test_series_survives_restart_and_old_points_expire(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass)
    old = int(dt_util.now().timestamp()) - 20 * 86400
    coordinator._series.insert(0, {"t": old, "a": 1.0, "h": None, "s": None, "v": None, "o": None, "w": None, "f": 0})
    await coordinator.async_shutdown()
    await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    series = entry.runtime_data._series
    assert series and all(p["t"] > old for p in series)


async def test_series_websocket(hass, hass_ws_client):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "pepper_farm/series", "hours": 168})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["hours"] == 168 and msg["result"]["range"]["a"] == [24.0, 24.0]
    await client.send_json({"id": 2, "type": "pepper_farm/series", "hours": 5000})
    assert not (await client.receive_json())["success"]


# ---------------------------------------------------------------- raccolto
async def test_harvest_is_saved_edited_and_summed(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("fruiting", "chinense", name="Reaper"))
    h = await coordinator.async_save_harvest({"batch_id": b["id"], "count": 5, "grams": 40})
    await coordinator.async_save_harvest({"batch_id": b["id"], "count": 3, "grams": 20, "date": "2026-01-10"})
    stats = coordinator.panel_state()["harvest"]
    assert stats["total_count"] == 8 and stats["total_grams"] == 60 and stats["varieties"][0]["plants"] == 4
    assert stats["varieties"][0]["grams_per_plant"] == 15.0
    # modifica di un raccolto esistente
    await coordinator.async_save_harvest({"id": h["id"], "batch_id": b["id"], "count": 6, "grams": 50})
    assert len(coordinator.stored["harvests"]) == 2 and coordinator.panel_state()["harvest"]["total_grams"] == 70
    with pytest.raises(ServiceValidationError, match="quanti"):
        await coordinator.async_save_harvest({"batch_id": b["id"]})
    await coordinator.async_delete_harvest(h["id"])
    assert len(coordinator.stored["harvests"]) == 1
    with pytest.raises(ServiceValidationError, match="non trovato"):
        await coordinator.async_delete_harvest("nope")
    # il raccolto resta anche se il gruppo viene cancellato (nome salvato nel raccolto)
    await coordinator.async_delete_batch(b["id"])
    assert coordinator.panel_state()["harvest"]["varieties"][0]["name"] == "Reaper"


async def test_harvest_survives_restart(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass)
    await coordinator.async_save_harvest({"name": "Bhut", "count": 2, "grams": 9})
    await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.stored["harvests"][0]["name"] == "Bhut"


# ---------------------------------------------------------------- semi
async def test_seed_archive_flow_and_automatic_use(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    pack = await coordinator.async_save_seed({"name": "Reaper", "species": "chinense", "year": 2020, "qty": 10})
    views = coordinator.panel_state()["seeds"]
    assert views[0]["status"] == "old" and views[0]["qty"] == 10
    # l'ammollo toglie i semi usati dalla bustina
    soak = await coordinator.async_save_soak({"name": "Reaper", "species": "chinense", "seeds": 4, "seed_id": pack["id"]})
    assert coordinator.stored["seeds"][0]["qty"] == 6
    # modificare l'ammollo non li toglie una seconda volta
    await coordinator.async_save_soak({"id": soak["id"], "name": "Reaper", "species": "chinense", "seeds": 4, "seed_id": pack["id"]})
    assert coordinator.stored["seeds"][0]["qty"] == 6
    # la semina da un ammollo non scala di nuovo; la semina diretta sì
    tray = await coordinator.async_save_tray({"name": "T", "rows": 2, "cols": 3})
    await coordinator.async_sow({"tray_id": tray["id"], "soak_id": soak["id"], "cells": [[0, 0]], "seed_id": pack["id"]})
    assert coordinator.stored["seeds"][0]["qty"] == 6
    await coordinator.async_sow({"tray_id": tray["id"], "name": "Reaper", "species": "chinense",
                                 "cells": [[1, 0], [1, 1]], "seed_id": pack["id"]})
    assert coordinator.stored["seeds"][0]["qty"] == 4
    await coordinator.async_use_seeds(pack["id"], 100)
    assert coordinator.stored["seeds"][0]["qty"] == 0 and coordinator.panel_state()["seeds"][0]["empty"]
    with pytest.raises(ServiceValidationError, match="non trovata"):
        await coordinator.async_use_seeds("nope", 1)
    with pytest.raises(ServiceValidationError, match="nome"):
        await coordinator.async_save_seed({"year": 2025})
    await coordinator.async_delete_seed(pack["id"])
    assert coordinator.stored["seeds"] == []
    with pytest.raises(ServiceValidationError, match="non trovata"):
        await coordinator.async_delete_seed(pack["id"])


async def test_seed_shu_is_saved_edited_and_cleared(hass, freezer):
    freezer.move_to(NOON_JAN)
    _, coordinator = await sowing_setup(hass)
    pack = await coordinator.async_save_seed({"name": "Cayenna", "species": "annuum", "year": 2025, "qty": 10,
                                              "shu_min": "30.000", "shu_max": "50.000"})
    view = coordinator.panel_state()["seeds"][0]
    assert view["shu_text"] == "30.000–50.000 SHU" and (view["shu_min"], view["shu_max"]) == (30000, 50000)
    # modificando e togliendo il secondo valore resta uno solo
    await coordinator.async_save_seed({"id": pack["id"], "name": "Cayenna", "species": "annuum", "year": 2025, "qty": 10,
                                       "shu_min": "40000", "shu_max": ""})
    assert coordinator.panel_state()["seeds"][0]["shu_text"] == "40.000 SHU"
    # svuotando i campi si cancellano
    await coordinator.async_save_seed({"id": pack["id"], "name": "Cayenna", "species": "annuum", "year": 2025, "qty": 10,
                                       "shu_min": "", "shu_max": ""})
    assert coordinator.panel_state()["seeds"][0]["shu_text"] == ""
    with pytest.raises(ServiceValidationError, match="SHU"):
        await coordinator.async_save_seed({"id": pack["id"], "name": "Cayenna", "shu_min": "tanti"})
    # una bustina della 1.0.3, salvata senza SHU, si legge senza errori
    coordinator.stored["seeds"].append({"id": "old00001", "added": "2026-01-01", "name": "Vecchia", "species": "annuum",
                                        "year": 2024, "qty": 5, "source": "", "note": ""})
    old = next(v for v in coordinator.panel_state()["seeds"] if v["id"] == "old00001")
    assert old["shu_text"] == "" and old["shu_min"] is None


async def test_seed_archive_websocket(hass, hass_ws_client):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    await setup(hass)
    client = await hass_ws_client(hass)

    async def call(i, kind, **payload):
        await client.send_json({"id": i, "type": f"pepper_farm/{kind}", **payload})
        return await client.receive_json()

    msg = await call(1, "seed_save", seed={"name": "Jalapeño", "species": "annuum", "year": 2025, "qty": 8})
    assert msg["success"], msg
    sid = msg["result"]["seeds"][0]["id"]
    msg = await call(2, "seed_save", seed={"id": sid, "name": "Jalapeño", "species": "annuum", "year": 2025, "qty": 8,
                                            "shu_min": "2.500", "shu_max": "8.000"})
    assert msg["success"] and msg["result"]["seeds"][0]["shu_text"] == "2.500–8.000 SHU"
    assert not (await call(3, "seed_save", seed={"name": "X", "shu_min": "-1"}))["success"]
    assert (await call(4, "seed_use", seed_id=sid, qty=3))["result"]["seeds"][0]["qty"] == 5
    assert not (await call(5, "seed_use", seed_id=sid, qty=0))["success"]
    assert (await call(6, "seed_delete", seed_id=sid))["result"]["seeds"] == []
    msg = await call(7, "harvest_save", harvest={"name": "Jalapeño", "species": "annuum", "count": 4, "grams": 30})
    assert msg["success"] and msg["result"]["harvest"]["total_grams"] == 30
    hid = msg["result"]["harvest"]["recent"][0]["id"]
    assert (await call(8, "harvest_delete", harvest_id=hid))["result"]["harvest"]["entries"] == 0


# ---------------------------------------------------------------- foto
async def test_photo_is_stored_listed_read_and_deleted(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    res = await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(5), "prima foto", False)
    pid = res["photo"]["id"]
    assert res["analysis_error"] is None and res["photo"]["analysis"] is None
    directory = hass.config.path("pepper_farm_photos")
    assert os.path.exists(os.path.join(directory, f"{pid}.jpg")) and os.path.exists(os.path.join(directory, f"{pid}_t.jpg"))
    assert coordinator.photo_counts() == {b["id"]: 1} and coordinator.panel_state()["photo_counts"] == {b["id"]: 1}
    thumbs = await coordinator.async_photo_images([pid, "ffffffffffff", "../etc/passwd"], True)
    assert list(thumbs) == [pid] and base64.b64decode(thumbs[pid]).startswith(b"\xff\xd8\xff")
    full = await coordinator.async_photo_images([pid], False)
    assert len(base64.b64decode(full[pid])) > len(base64.b64decode(thumbs[pid]))
    await coordinator.async_delete_photo(pid)
    assert not os.path.exists(os.path.join(directory, f"{pid}.jpg"))
    assert coordinator.photo_list(b["id"]) == []
    with pytest.raises(ServiceValidationError, match="non trovata"):
        await coordinator.async_delete_photo(pid)


async def test_photo_rejects_bad_input(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    with pytest.raises(ServiceValidationError, match="non trovate"):
        await coordinator.async_add_photo("nope", jpeg_b64(), jpeg_b64(), "", False)
    with pytest.raises(ServiceValidationError, match="JPEG"):
        await coordinator.async_add_photo(b["id"], base64.b64encode(b"GIF89a..").decode(), jpeg_b64(), "", False)
    with pytest.raises(ServiceValidationError, match="leggibile"):
        await coordinator.async_add_photo(b["id"], "!!", jpeg_b64(), "", False)
    assert coordinator.stored["photos"] == []


async def test_photo_limit_per_group(hass, freezer, monkeypatch):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    from custom_components.pepper_farm import coordinator as module

    monkeypatch.setattr(module, "PHOTOS_PER_BATCH", 2)
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    for _ in range(2):
        await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", False)
    with pytest.raises(ServiceValidationError, match="già 2 foto"):
        await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", False)


async def test_photo_analysis_with_gemini_uses_previous_analysis(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, json={"candidates": [{"content": {"parts": [{"text": "Foglie sane."}]}}]})
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    first = await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", True)
    assert first["photo"]["analysis"] == "Foglie sane."
    body = aioclient_mock.mock_calls[0][2]
    assert body["contents"][0]["parts"][1]["inline_data"]["mime_type"] == "image/jpeg"
    assert "Piantina" in body["contents"][0]["parts"][0]["text"]
    freezer.tick(timedelta(days=3))
    await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", True)
    prompt = aioclient_mock.mock_calls[1][2]["contents"][0]["parts"][0]["text"]
    assert "Foglie sane." in prompt and "migliorata o peggiorata" in prompt


async def test_photo_is_kept_when_gemini_fails_and_can_be_analysed_later(hass, aioclient_mock, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, status=429, json={"error": {"message": "quota"}})
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    res = await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", True)
    assert "Quota" in res["analysis_error"] and len(coordinator.stored["photos"]) == 1
    assert coordinator.stored["photos"][0]["analysis"] is None
    aioclient_mock.clear_requests()
    aioclient_mock.post(GEMINI_URL, json={"candidates": [{"content": {"parts": [{"text": "Tutto bene."}]}}]})
    rec = await coordinator.async_analyze_photo(res["photo"]["id"])
    assert rec["analysis"] == "Tutto bene."
    with pytest.raises(ServiceValidationError, match="non trovata"):
        await coordinator.async_analyze_photo("nope")


async def test_photos_are_removed_with_their_group(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    res = await coordinator.async_add_photo(b["id"], jpeg_b64(), jpeg_b64(), "", False)
    pid = res["photo"]["id"]
    await coordinator.async_delete_batch(b["id"])
    assert coordinator.stored["photos"] == []
    assert not os.path.exists(os.path.join(hass.config.path("pepper_farm_photos"), f"{pid}.jpg"))


async def test_photo_websocket_flow(hass, hass_ws_client, aioclient_mock):
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    aioclient_mock.post(GEMINI_URL, status=403, json={"error": {"message": "no"}})
    _, coordinator = await setup(hass)
    b = await coordinator.async_save_batch(batch("seedling", "annuum"))
    client = await hass_ws_client(hass)

    async def call(i, kind, **payload):
        await client.send_json({"id": i, "type": f"pepper_farm/{kind}", **payload})
        return await client.receive_json()

    msg = await call(1, "photo_add", batch_id=b["id"], image=jpeg_b64(), thumb=jpeg_b64(), note="ciao", analyze=True)
    assert msg["success"], msg
    assert msg["result"]["analysis_error"] and len(msg["result"]["photos"]) == 1
    pid = msg["result"]["photos"][0]["id"]
    assert msg["result"]["photos"][0]["note"] == "ciao"
    msg = await call(2, "photo_list", batch_id=b["id"])
    assert msg["result"]["photos"][0]["id"] == pid
    msg = await call(3, "photo_images", ids=[pid])
    assert pid in msg["result"]["images"]
    msg = await call(4, "photo_images", ids=[pid], thumb=False)
    assert pid in msg["result"]["images"]
    msg = await call(5, "photo_analyze", photo_id=pid)
    assert not msg["success"] and msg["error"]["code"] == "gemini_error"
    msg = await call(6, "photo_delete", photo_id=pid, batch_id=b["id"])
    assert msg["success"] and msg["result"]["photos"] == [] and msg["result"]["state"]["photo_counts"] == {}
    msg = await call(7, "photo_add", batch_id=b["id"], image="xx", thumb="yy")
    assert not msg["success"] and msg["error"]["code"] == "failed"


async def test_options_flow_saves_the_solar_sensor(hass, freezer):
    freezer.move_to(NOON_JAN)
    async_mock_service(hass, "homeassistant", "turn_on")
    async_mock_service(hass, "homeassistant", "turn_off")
    entry, coordinator = await setup(hass, sensor__solar="800")
    assert coordinator.data["greenhouse"]["solar"]["configured"] is False
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"lamp": "switch.lamp", "mats": "switch.mats", "air_temp": "sensor.air_t",
                            "substrate_temp": "sensor.sub_t", "solar_surplus": "sensor.solar"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"valve": "switch.valve"})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"gemini_model": "gemini-flash-latest"})
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert entry.options["solar_surplus"] == "sensor.solar"
    assert entry.runtime_data.config["solar_surplus"] == "sensor.solar"
