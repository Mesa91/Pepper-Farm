"""Costanti di Pepper Farm."""
from __future__ import annotations

DOMAIN = "pepper_farm"
VERSION = "1.0.4"
TITLE = "Pepper Farm"

STORAGE_KEY = f"{DOMAIN}.data"
STORAGE_VERSION = 1
SERIES_STORAGE_KEY = f"{DOMAIN}.series"
PHOTO_DIR = "pepper_farm_photos"

PANEL_URL = "pepper-farm"
CARD_FILE = "pepper-farm-card.js"
PANEL_ELEMENT = "pepper-farm-panel"
STATIC_URL = f"/{DOMAIN}_static"

UPDATE_SECONDS = 60

# --- configurazione (config entry) ---------------------------------------
CONF_LAMP = "lamp"
CONF_MATS = "mats"
CONF_AIR_TEMP = "air_temp"
CONF_AIR_HUM = "air_humidity"
CONF_SUBSTRATE_TEMP = "substrate_temp"
CONF_LAMP_POWER = "lamp_power"
CONF_MATS_POWER = "mats_power"
CONF_SOIL_INDOOR = "soil_indoor"
CONF_HUMIDIFIER = "humidifier"
CONF_HEATER = "heater"
CONF_HEATER_POWER = "heater_power"
CONF_SOLAR = "solar_surplus"

CONF_VALVE = "valve"
CONF_SOIL_OUTDOOR = "soil_outdoor"
CONF_RAIN_24H = "rain_24h"
CONF_OUTDOOR_TEMP = "outdoor_temp"
CONF_WEATHER = "weather"

CONF_NOTIFY = "notify"
CONF_GEMINI_KEY = "gemini_api_key"
CONF_GEMINI_MODEL = "gemini_model"

DEFAULT_GEMINI_MODEL = "gemini-flash-latest"

GREENHOUSE_KEYS = [
    CONF_LAMP, CONF_MATS, CONF_AIR_TEMP, CONF_AIR_HUM, CONF_SUBSTRATE_TEMP,
    CONF_LAMP_POWER, CONF_MATS_POWER, CONF_SOIL_INDOOR, CONF_HUMIDIFIER,
    CONF_HEATER, CONF_HEATER_POWER, CONF_SOLAR,
]
GARDEN_KEYS = [CONF_VALVE, CONF_SOIL_OUTDOOR, CONF_RAIN_24H, CONF_OUTDOOR_TEMP, CONF_WEATHER]
NOTIFY_KEYS = [CONF_NOTIFY]
GEMINI_KEYS = [CONF_GEMINI_KEY, CONF_GEMINI_MODEL]

# --- testi degli allarmi -------------------------------------------------
ALERT_LABELS = {
    "air_hot": "temperatura della serra troppo alta",
    "air_cold": "temperatura della serra troppo bassa",
    "rh_high": "umidità della serra troppo alta",
    "rh_low": "umidità della serra troppo bassa",
    "air_sensor_stale": "sensore dell'aria della serra senza aggiornamenti",
    "lamp_overheat": "lampada spenta per il caldo",
    "lamp_no_power": "lampada accesa ma senza consumo",
    "mats_overheat": "tappetini spenti per eccesso di temperatura",
    "mats_sensor_stale": "sonda dei tappetini senza aggiornamenti",
    "mats_no_power": "tappetini accesi ma senza consumo",
    "heater_overheat": "riscaldatore spento per eccesso di temperatura",
    "heater_sensor_stale": "riscaldatore spento: sensore dell'aria senza aggiornamenti",
    "heater_no_power": "riscaldatore acceso ma senza consumo",
    "heater_stuck": "riscaldatore spento ma con consumo",
    "indoor_dry": "substrato della serra asciutto",
    "humidifier_sensor_stale": "umidificatore spento: sensore di umidità senza aggiornamenti",
    "humidifier_long": "umidificatore acceso a lungo senza effetto",
    "valve_open": "valvola aperta troppo a lungo",
    "cold_forecast": "minime previste basse",
}

# Allarmi che si ripetono meno spesso (ore) rispetto al default delle impostazioni.
ALERT_COOLDOWN_H = {"indoor_dry": 12.0, "cold_forecast": 20.0}

STAGE_LABELS = {
    "germination": "Germinazione",
    "seedling": "Piantina",
    "vegetative": "Vegetativa",
    "hardening": "Indurimento",
    "outdoor": "In giardino",
    "fruiting": "Fruttificazione",
    "done": "Raccolto finito",
}

EVENTS_KEPT = 60
HISTORY_KEPT = 40
CHAT_KEPT = 30
HARVESTS_KEPT = 1000
SEEDS_KEPT = 300
PHOTOS_PER_BATCH = 60
PHOTOS_TOTAL = 400
