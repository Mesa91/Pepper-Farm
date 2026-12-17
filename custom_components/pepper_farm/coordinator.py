"""Motore di Pepper Farm: legge i sensori, decide e comanda serra e irrigazione."""
from __future__ import annotations

import base64
import logging
import os
import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import logic
from .const import (
    ALERT_COOLDOWN_H,
    ALERT_LABELS,
    CHAT_KEPT,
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
    EVENTS_KEPT,
    HARVESTS_KEPT,
    HISTORY_KEPT,
    PHOTO_DIR,
    PHOTOS_PER_BATCH,
    PHOTOS_TOTAL,
    SEEDS_KEPT,
    SERIES_STORAGE_KEY,
    STAGE_LABELS,
    STORAGE_KEY,
    STORAGE_VERSION,
    TITLE,
    UPDATE_SECONDS,
)
from .gemini import (
    GeminiError,
    VARIETY_PROMPT,
    async_generate,
    build_context,
    build_prompt,
    parse_variety,
    photo_prompt,
)

_LOGGER = logging.getLogger(__name__)

REASON_TEXT = {
    "scheduled": "programmata",
    "forced": "terreno secco",
    "hot": "ciclo extra per il caldo",
    "manual": "manuale",
}
SKIP_TEXT = {
    "rain": "pioggia recente",
    "rain_forecast": "pioggia prevista",
    "soil_wet": "terreno già umido",
    "frost": "rischio di gelo",
}
ON_STATES = {"on", "open", "opening"}
OFF_STATES = {"off", "closed", "closing"}


def _empty_store() -> dict[str, Any]:
    return {
        "batches": [],
        "soaks": [],
        "trays": [],
        "settings": {},
        "history": [],
        "events": [],
        "chat": [],
        "harvests": [],
        "seeds": [],
        "photos": [],
        "state": {
            "last_wet_date": None,
            "calendar_day": None,
            "fired": {"date": None, "keys": []},
            "run": None,
            "last_decision": None,
        },
    }


def _num(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _parse_local(value: Any) -> datetime | None:
    """Data e ora dal pannello (senza fuso) nel fuso di casa."""
    parsed = dt_util.parse_datetime(str(value or ""))
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return dt_util.as_local(parsed)


def _normalize_forecast(items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in items or []:
        raw = item.get("datetime")
        if not raw:
            continue
        parsed = dt_util.parse_datetime(str(raw))
        day = dt_util.as_local(parsed).date() if parsed else dt_util.parse_date(str(raw))
        if day is None:
            continue
        out.append({
            "date": day,
            "high": _num(item.get("temperature")),
            "low": _num(item.get("templow")),
            "rain": _num(item.get("precipitation")),
        })
    return sorted(out, key=lambda f: f["date"])


_PHOTO_ID = re.compile(r"^[0-9a-f]{12}$")


def _write_photo_files(directory: str, pid: str, full: bytes, thumb: bytes) -> None:
    os.makedirs(directory, exist_ok=True)
    for suffix, data in (("", full), ("_t", thumb)):
        with open(os.path.join(directory, f"{pid}{suffix}.jpg"), "wb") as handle:
            handle.write(data)


def _read_photo_files(directory: str, ids: list[str], thumb: bool) -> dict[str, str]:
    out: dict[str, str] = {}
    for pid in ids:
        path = os.path.join(directory, f"{pid}{'_t' if thumb else ''}.jpg")
        try:
            with open(path, "rb") as handle:
                out[pid] = base64.b64encode(handle.read()).decode("ascii")
        except OSError:
            continue
    return out


def _remove_photo_files(directory: str, ids: list[str]) -> None:
    for pid in ids:
        if not _PHOTO_ID.match(str(pid)):
            continue
        for suffix in ("", "_t"):
            try:
                os.remove(os.path.join(directory, f"{pid}{suffix}.jpg"))
            except OSError:
                pass


class PepperFarmCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Un solo oggetto che tiene dati, regole e comandi dell'integrazione."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN,
            update_interval=timedelta(seconds=UPDATE_SECONDS),
        )
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._series_store: Store[dict[str, Any]] = Store(hass, 1, SERIES_STORAGE_KEY)
        self._series: list[dict[str, Any]] = []
        self._series_saved = 0
        self._solar_on = False
        self.stored: dict[str, Any] = _empty_store()
        self._run: dict[str, Any] | None = None
        self._cancel_stop = None
        self._pending_close = False
        self._first_tick = True
        self._valve_on_since: datetime | None = None
        self._mats_locked = False
        self._heater_locked = False
        self._lamp_overheat = False
        self._humid_rest_until: datetime | None = None
        self._alerts: dict[str, dict[str, Any]] = {}
        self._last_sent: dict[str, datetime] = {}
        self._cond_since: dict[str, datetime] = {}
        self._forecast_cache: tuple[datetime, list[dict[str, Any]]] | None = None
        self._readings: dict[str, Any] = {}
        self._demand: dict[str, Any] = logic.tent_demand([], logic.DEFAULT_SETTINGS["greenhouse"])
        self._gh_status: dict[str, Any] = {}

    # ------------------------------------------------------------------ dati
    @property
    def config(self) -> dict[str, Any]:
        return {**self.config_entry.data, **self.config_entry.options}

    @property
    def settings(self) -> dict[str, Any]:
        return logic.merge_settings(logic.DEFAULT_SETTINGS, self.stored["settings"])

    async def async_load(self) -> None:
        data = await self._store.async_load()
        if data:
            base = _empty_store()
            for key in base:
                if key in data:
                    base[key] = data[key]
            base["state"] = {**_empty_store()["state"], **(data.get("state") or {})}
            self.stored = base
        series = await self._series_store.async_load()
        if series and isinstance(series.get("points"), list):
            self._series = logic.series_prune(series["points"], dt_util.now().timestamp())
        run = self.stored["state"].get("run")
        if run:
            until = dt_util.parse_datetime(run["until"])
            if until and until > dt_util.now():
                self._run = dict(run)
                delay = (until - dt_util.now()).total_seconds()
                self._cancel_stop = async_call_later(self.hass, delay, self._async_stop_timer)
            else:
                self._run = dict(run)  # scaduta mentre HA era spento: la chiude il primo ciclo

    async def async_shutdown(self) -> None:
        if self._cancel_stop:
            self._cancel_stop()
            self._cancel_stop = None
        if self._series:
            await self._series_store.async_save({"points": self._series})
        await super().async_shutdown()

    def _schedule_save(self) -> None:
        self._store.async_delay_save(lambda: self.stored, 2)

    async def _save_now(self) -> None:
        await self._store.async_save(self.stored)

    def _event(self, kind: str, message: str) -> None:
        self.stored["events"].append(
            {"t": dt_util.now().isoformat(timespec="seconds"), "kind": kind, "msg": message}
        )
        del self.stored["events"][:-EVENTS_KEPT]
        self._schedule_save()

    # --------------------------------------------------------- lettura e comandi
    def _read(
        self, entity_id: str | None, now: datetime, stale_min: float | None = None
    ) -> tuple[float | None, bool]:
        """(valore numerico, aggiornato?) di un'entità; (None, False) se non utilizzabile."""
        if not entity_id:
            return None, False
        state = self.hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None, False
        try:
            value = float(state.state)
        except ValueError:
            return None, False
        if stale_min is None:
            return value, True
        last = max(state.last_updated, getattr(state, "last_reported", state.last_updated))
        return value, (now - last) <= timedelta(minutes=stale_min)

    def _is_on(self, entity_id: str | None) -> bool | None:
        if not entity_id:
            return None
        state = self.hass.states.get(entity_id)
        if state is None:
            return None
        if state.state in ON_STATES:
            return True
        if state.state in OFF_STATES:
            return False
        return None

    async def _command(self, entity_id: str, on: bool) -> bool:
        """Accende o spegne un'entità; False se il comando è fallito."""
        domain = entity_id.split(".")[0]
        try:
            if domain == "valve":
                await self.hass.services.async_call(
                    "valve", "open_valve" if on else "close_valve",
                    {"entity_id": entity_id}, blocking=True,
                )
            else:
                await self.hass.services.async_call(
                    "homeassistant", "turn_on" if on else "turn_off",
                    {"entity_id": entity_id}, blocking=True,
                )
        except HomeAssistantError as err:
            _LOGGER.warning("Comando %s su %s fallito: %s", "ON" if on else "OFF", entity_id, err)
            return False
        return True

    async def _ensure(self, entity_id: str, want_on: bool) -> None:
        current = self._is_on(entity_id)
        if current is None or current == want_on:
            return
        await self._command(entity_id, want_on)

    # -------------------------------------------------------- notifiche e allarmi
    async def _notify(self, message: str, *, tag: str | None = None) -> None:
        sent = False
        for service in self.config.get(CONF_NOTIFY) or []:
            payload: dict[str, Any] = {"title": f"🌶️ {TITLE}", "message": message}
            if tag:
                payload["data"] = {"tag": tag}
            try:
                await self.hass.services.async_call("notify", service, payload, blocking=False)
                sent = True
            except HomeAssistantError as err:
                _LOGGER.warning("Notifica notify.%s non inviata: %s", service, err)
        if not sent:
            persistent_notification.async_create(
                self.hass, message, title=TITLE,
                notification_id=f"{DOMAIN}_{tag or uuid.uuid4().hex[:6]}",
            )

    async def _sync_alert(self, key: str, active: bool, message: str = "") -> None:
        now = dt_util.now()
        if active:
            fresh = key not in self._alerts
            since = self._alerts.get(key, {}).get("since", now.isoformat(timespec="seconds"))
            self._alerts[key] = {"key": key, "since": since, "message": message}
            if fresh:
                self._event("alert", message)
            notes = self.settings["notifications"]
            if notes["alerts"]:
                cooldown = ALERT_COOLDOWN_H.get(key, notes["cooldown_h"])
                last = self._last_sent.get(key)
                if last is None or now - last >= timedelta(hours=cooldown):
                    self._last_sent[key] = now
                    await self._notify(message, tag=f"{DOMAIN}_{key}")
        elif key in self._alerts:
            del self._alerts[key]
            self._last_sent.pop(key, None)
            self._event("ok", f"Rientrato: {ALERT_LABELS.get(key, key)}")

    # ------------------------------------------------------------------ ciclo
    async def _async_update_data(self) -> dict[str, Any]:
        now = dt_util.now()
        self._collect(now)
        for name, tick in (
            ("serra", self._tick_greenhouse),
            ("irrigazione", self._tick_irrigation),
            ("calendario", self._tick_calendar),
            ("ammollo", self._tick_soaks),
        ):
            try:
                await tick(now)
            except Exception:  # noqa: BLE001 - un errore non deve fermare gli altri controlli
                _LOGGER.exception("Errore nel controllo %s", name)
        self._first_tick = False
        self._sample_series(now)
        return self._snapshot(now)

    def _collect(self, now: datetime) -> None:
        conf = self.config
        gh = self.settings["greenhouse"]
        stale = gh["sensor_stale_min"]
        r: dict[str, Any] = {}
        for key, conf_key, limit in (
            ("air_c", CONF_AIR_TEMP, stale),
            ("rh", CONF_AIR_HUM, stale),
            ("substrate_c", CONF_SUBSTRATE_TEMP, stale),
            ("lamp_w", CONF_LAMP_POWER, stale),
            ("mats_w", CONF_MATS_POWER, stale),
            ("heater_w", CONF_HEATER_POWER, stale),
            ("solar_w", CONF_SOLAR, gh["solar_stale_min"]),
            ("soil_in", CONF_SOIL_INDOOR, None),
            ("outdoor_c", CONF_OUTDOOR_TEMP, None),
            ("rain_24h", CONF_RAIN_24H, None),
        ):
            value, fresh = self._read(conf.get(conf_key), now, limit)
            r[key] = value
            r[f"{key}_fresh"] = fresh
        # Il riscaldatore vuole una lettura dell'aria molto più fresca delle altre.
        r["air_c_heater_fresh"] = self._read(
            conf.get(CONF_AIR_TEMP), now, gh["heater_stale_min"]
        )[1]
        soils = [self._read(e, now)[0] for e in conf.get(CONF_SOIL_OUTDOOR) or []]
        soils = [v for v in soils if v is not None]
        r["soil_out"] = round(sum(soils) / len(soils), 1) if soils else None
        r["solar_surplus_w"] = logic.solar_surplus(r["solar_w"], r["solar_w_fresh"], gh["solar_invert"])
        r["vpd"] = None
        if r["air_c"] is not None and r["rh"] is not None and r["air_c_fresh"] and r["rh_fresh"]:
            r["vpd"] = round(logic.vpd_kpa(r["air_c"], r["rh"], gh["leaf_offset_c"]), 2)
        self._readings = r

    # ------------------------------------------------------------------- serra
    async def _tick_greenhouse(self, now: datetime) -> None:
        conf = self.config
        gh = self.settings["greenhouse"]
        r = self._readings
        demand = logic.tent_demand(self.stored["batches"], gh)
        was_solar = self._solar_on
        self._solar_on = bool(gh["solar_boost"]) and logic.solar_active(
            r["solar_surplus_w"], gh["solar_min_w"], self._solar_on
        )
        demand = logic.apply_solar_boost(demand, gh, self._solar_on)
        if was_solar != self._solar_on:
            if self._solar_on:
                self._event("solar", f"Fotovoltaico: surplus di {r['solar_surplus_w']:.0f} W, la serra si scalda di più")
            else:
                self._event("solar", "Fotovoltaico: surplus finito, obiettivi di nuovo normali")
        self._demand = demand
        delay = timedelta(minutes=gh["alert_delay_min"])

        # Allarmi dell'aria (valgono anche con l'automazione spenta).
        conds: list[str] = []
        if demand["profile"]:
            conds = logic.air_conditions(
                demand["profile"],
                r["air_c"] if r["air_c_fresh"] else None,
                r["rh"] if r["rh_fresh"] else None,
            )
        messages = {
            "air_hot": f"Serra troppo calda: {r['air_c']:.1f} °C" if r["air_c"] is not None else "",
            "air_cold": f"Serra troppo fredda: {r['air_c']:.1f} °C" if r["air_c"] is not None else "",
            "rh_high": f"Umidità alta nella serra: {r['rh']:.0f} %" if r["rh"] is not None else "",
            "rh_low": f"Umidità bassa nella serra: {r['rh']:.0f} %" if r["rh"] is not None else "",
        }
        for key, text in messages.items():
            if key in conds:
                since = self._cond_since.setdefault(key, now)
                await self._sync_alert(key, now - since >= delay, text)
            else:
                self._cond_since.pop(key, None)
                await self._sync_alert(key, False)

        air_conf = conf.get(CONF_AIR_TEMP)
        await self._sync_alert(
            "air_sensor_stale",
            bool(air_conf) and demand["active"] and not r["air_c_fresh"],
            "Il sensore di temperatura della serra non si aggiorna",
        )

        soil_low = (
            demand["active"] and r["soil_in"] is not None
            and r["soil_in"] < gh["indoor_soil_low_pct"]
        )
        if soil_low:
            since = self._cond_since.setdefault("indoor_dry", now)
            await self._sync_alert(
                "indoor_dry", now - since >= timedelta(minutes=30),
                f"Substrato asciutto nella serra ({r['soil_in']:.0f} %): annaffia",
            )
        else:
            self._cond_since.pop("indoor_dry", None)
            await self._sync_alert("indoor_dry", False)

        status: dict[str, Any] = {"auto": gh["auto"]}
        lamp = conf.get(CONF_LAMP)
        mats = conf.get(CONF_MATS)

        if gh["auto"] and lamp:
            lamp_dec = logic.decide_lamp(
                now_t=now.time(), start_t=logic.parse_hhmm(gh["lamp_start"]),
                hours=demand["light_hours"], air_c=r["air_c"], air_fresh=r["air_c_fresh"],
                overheated=self._lamp_overheat, hard_max_c=gh["air_hard_max_c"],
                resume_c=gh["air_resume_c"],
            )
            self._lamp_overheat = lamp_dec.overheat
            status["lamp_reason"] = lamp_dec.reason
            await self._ensure(lamp, lamp_dec.on)
            await self._sync_alert(
                "lamp_overheat", lamp_dec.alert == "lamp_overheat",
                f"Lampada spenta per il caldo ({r['air_c']:.1f} °C): riaccensione sotto "
                f"{gh['air_resume_c']:.0f} °C" if r["air_c"] is not None else "Lampada spenta per il caldo",
            )
        if lamp and conf.get(CONF_LAMP_POWER):
            await self._sync_alert(
                "lamp_no_power",
                self._on_for(lamp, now, 3) and r["lamp_w"] is not None and r["lamp_w_fresh"]
                and r["lamp_w"] < gh["lamp_min_power_w"],
                "La lampada risulta accesa ma non assorbe corrente: controlla lampada e presa",
            )

        if gh["auto"] and mats:
            use_substrate = bool(conf.get(CONF_SUBSTRATE_TEMP))
            value = r["substrate_c"] if use_substrate else r["air_c"]
            fresh = r["substrate_c_fresh"] if use_substrate else r["air_c_fresh"]
            target = demand["substrate_c"] if use_substrate else demand["air_heat_c"]
            mats_dec = logic.decide_mats(
                want_heat=demand["heat"], target_c=target, value_c=value, fresh=fresh,
                currently_on=bool(self._is_on(mats)), hysteresis_c=gh["hysteresis_c"],
                hard_max_c=gh["substrate_hard_max_c"] if use_substrate else gh["air_hard_max_c"],
                locked=self._mats_locked,
            )
            self._mats_locked = mats_dec.locked
            status["mats_reason"] = mats_dec.reason
            status["mats_source"] = "substrate" if use_substrate else "air"
            await self._ensure(mats, mats_dec.on)
            await self._sync_alert(
                "mats_sensor_stale", mats_dec.alert == "mats_sensor_stale",
                "Tappetini spenti: la sonda di temperatura non si aggiorna",
            )
            await self._sync_alert(
                "mats_overheat", mats_dec.alert == "mats_overheat",
                f"Tappetini spenti per eccesso di temperatura ({value:.1f} °C)"
                if value is not None else "Tappetini spenti per eccesso di temperatura",
            )
        if mats and conf.get(CONF_MATS_POWER):
            await self._sync_alert(
                "mats_no_power",
                self._on_for(mats, now, 3) and r["mats_w"] is not None and r["mats_w_fresh"]
                and r["mats_w"] < gh["mats_min_power_w"],
                "I tappetini risultano accesi ma non assorbono corrente: controlla presa e tappetini",
            )

        heater = conf.get(CONF_HEATER)
        if heater and gh["auto"] and gh["heater_auto"]:
            await self._tick_heater(heater, demand, gh, status, now)
        if heater and conf.get(CONF_HEATER_POWER):
            has_power = r["heater_w"] is not None and r["heater_w_fresh"]
            await self._sync_alert(
                "heater_no_power",
                self._on_for(heater, now, 3) and has_power and r["heater_w"] < gh["heater_min_power_w"],
                "Il riscaldatore risulta acceso ma non assorbe corrente: controlla la presa e che "
                "la manopola del suo termostato non sia troppo bassa",
            )
            await self._sync_alert(
                "heater_stuck",
                self._off_for(heater, now, 3) and has_power and r["heater_w"] >= gh["heater_min_power_w"],
                "Il riscaldatore risulta spento ma assorbe corrente: il relè potrebbe essersi "
                "incollato. Stacca la spina del riscaldatore",
            )

        humid = conf.get(CONF_HUMIDIFIER)
        if humid and gh["auto"] and gh["humidifier_auto"]:
            await self._tick_humidifier(now, humid, demand, gh, status)
        self._gh_status = status

    async def _tick_heater(
        self, heater: str, demand: dict[str, Any], gh: dict[str, Any],
        status: dict[str, Any], now: datetime,
    ) -> None:
        r = self._readings
        state = self.hass.states.get(heater)
        is_on = bool(self._is_on(heater))
        minutes = (now - state.last_changed).total_seconds() / 60 if state else None
        decision = logic.decide_heater(
            want=demand["active"] and demand["heater_c"] is not None,
            target_c=demand["heater_c"], air_c=r["air_c"], fresh=r["air_c_heater_fresh"],
            currently_on=is_on, hysteresis_c=gh["heater_hysteresis_c"],
            hard_max_c=gh["heater_hard_max_c"], locked=self._heater_locked,
            since_change_min=minutes, min_cycle_min=gh["heater_min_cycle_min"],
        )
        self._heater_locked = decision.locked
        status["heater_reason"] = decision.reason
        await self._ensure(heater, decision.on)
        await self._sync_alert(
            "heater_sensor_stale", decision.alert == "heater_sensor_stale",
            "Riscaldatore spento: il sensore di temperatura della serra non si aggiorna",
        )
        await self._sync_alert(
            "heater_overheat", decision.alert == "heater_overheat",
            f"Riscaldatore spento per eccesso di temperatura ({r['air_c']:.1f} °C)"
            if r["air_c"] is not None else "Riscaldatore spento per eccesso di temperatura",
        )

    async def _tick_humidifier(
        self, now: datetime, humid: str, demand: dict[str, Any], gh: dict[str, Any],
        status: dict[str, Any],
    ) -> None:
        r = self._readings
        state = self.hass.states.get(humid)
        is_on = bool(self._is_on(humid))
        minutes = (now - state.last_changed).total_seconds() / 60 if state else None
        if self._humid_rest_until and now >= self._humid_rest_until:
            self._humid_rest_until = None
        resting = self._humid_rest_until is not None
        decision = logic.decide_humidifier(
            want=demand["humid_profile"] is not None, rh=r["rh"], fresh=r["rh_fresh"],
            profile=demand["humid_profile"],
            target_override_pct=gh["humidifier_target_pct"], band_pct=gh["humidifier_band_pct"],
            currently_on=is_on, on_minutes=minutes if is_on else None,
            off_minutes=None if is_on else minutes,
            max_run_min=gh["humidifier_max_run_min"], resting=resting,
        )
        if decision.start_rest:
            self._humid_rest_until = now + timedelta(minutes=gh["humidifier_rest_min"])
            self._event("alert", f"Umidificatore spento dopo {gh['humidifier_max_run_min']} min di funzionamento")
        status["humid_reason"] = decision.reason
        await self._ensure(humid, decision.on)
        await self._sync_alert(
            "humidifier_sensor_stale", decision.alert == "humidifier_sensor_stale",
            "Umidificatore spento: il sensore di umidità della serra non si aggiorna",
        )
        await self._sync_alert(
            "humidifier_long", decision.alert == "humidifier_long",
            f"L'umidificatore ha lavorato {gh['humidifier_max_run_min']} min senza far salire "
            "l'umidità: controlla che il serbatoio abbia acqua. Riparte tra poco.",
        )

    def _on_for(self, entity_id: str, now: datetime, minutes: float) -> bool:
        state = self.hass.states.get(entity_id)
        return bool(
            state is not None and state.state == "on"
            and now - state.last_changed >= timedelta(minutes=minutes)
        )

    def _off_for(self, entity_id: str, now: datetime, minutes: float) -> bool:
        state = self.hass.states.get(entity_id)
        return bool(
            state is not None and state.state == "off"
            and now - state.last_changed >= timedelta(minutes=minutes)
        )

    # -------------------------------------------------------------- irrigazione
    async def _forecast(self, now: datetime) -> list[dict[str, Any]]:
        weather = self.config.get(CONF_WEATHER)
        if not weather:
            return []
        if self._forecast_cache and now - self._forecast_cache[0] < timedelta(minutes=30):
            return self._forecast_cache[1]
        items: list[dict[str, Any]] = []
        try:
            resp = await self.hass.services.async_call(
                "weather", "get_forecasts", {"type": "daily"},
                target={"entity_id": weather}, blocking=True, return_response=True,
            )
            items = _normalize_forecast((resp or {}).get(weather, {}).get("forecast"))
        except (HomeAssistantError, ValueError) as err:
            _LOGGER.debug("Previsioni non disponibili da %s: %s", weather, err)
        self._forecast_cache = (now, items)
        return items

    def _has_outdoor_plants(self) -> bool:
        return any(b.get("stage") in logic.OUTDOOR_STAGES for b in self.stored["batches"])

    async def _tick_irrigation(self, now: datetime) -> None:
        valve = self.config.get(CONF_VALVE)
        if not valve:
            return
        cfg = self.settings["irrigation"]

        if self._pending_close:
            if await self._command(valve, False):
                self._pending_close = False
                await self._sync_alert("valve_open", False)
            else:
                await self._sync_alert(
                    "valve_open", True, "Non riesco a chiudere la valvola dell'irrigazione: controlla subito!"
                )
        if self._run:
            until = dt_util.parse_datetime(self._run["until"])
            if until is None or now >= until:
                await self.async_finish_watering("timer")
        elif self._is_on(valve):
            # Valvola aperta senza che l'abbia aperta Pepper Farm.
            if self._first_tick:
                self._event("warn", "Valvola trovata aperta all'avvio: chiusa per sicurezza")
                self._pending_close = not await self._command(valve, False)
            else:
                self._valve_on_since = self._valve_on_since or now
                if now - self._valve_on_since >= timedelta(minutes=cfg["max_run_min"]):
                    self._event("warn", "Valvola aperta oltre il limite: chiusa per sicurezza")
                    self._pending_close = not await self._command(valve, False)
                    self._valve_on_since = None
        else:
            self._valve_on_since = None

        if not cfg["auto"] or self._run:
            return
        fired = self.stored["state"]["fired"]
        today = now.date().isoformat()
        if fired.get("date") != today:
            fired["date"] = today
            fired["keys"] = []
        slots = [("main", t) for t in cfg["times"]] + [("hot", cfg["hot_time"])]
        for slot, hhmm in slots:
            key = f"{slot}@{hhmm}"
            if key in fired["keys"]:
                continue
            t = logic.parse_hhmm(hhmm)
            due_at = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
            if now < due_at or now - due_at > timedelta(minutes=20):
                continue
            fired["keys"].append(key)
            self._schedule_save()
            await self._run_slot(now, slot)
            if self._run:
                break

    async def _run_slot(self, now: datetime, slot: str) -> None:
        cfg = self.settings["irrigation"]
        forecast = await self._forecast(now)
        today = now.date()
        fc = next((f for f in forecast if f["date"] >= today), None)
        r = self._readings
        inputs = logic.IrrigationInputs(
            today=today, slot=slot,
            last_wet_date=logic.to_date(self.stored["state"].get("last_wet_date")),
            has_outdoor_plants=self._has_outdoor_plants(), paused=cfg["paused"],
            rain_24h_mm=r.get("rain_24h"),
            forecast_rain_mm=fc["rain"] if fc else None,
            soil_pct=r.get("soil_out"), temp_c=r.get("outdoor_c"),
            forecast_low_c=fc["low"] if fc else None,
            forecast_high_c=fc["high"] if fc else None,
        )
        decision = logic.decide_irrigation(inputs, cfg)
        state = self.stored["state"]
        if decision.wet_today:
            state["last_wet_date"] = today.isoformat()
        if decision.run:
            state["last_decision"] = {"t": now.isoformat(timespec="seconds"), "run": True,
                                      "reason": decision.reason}
            await self.async_start_watering(decision.minutes, decision.reason)
            return
        state["last_decision"] = {"t": now.isoformat(timespec="seconds"), "run": False,
                                  "reason": decision.reason}
        self._schedule_save()
        if decision.reason in SKIP_TEXT:
            text = f"Irrigazione saltata: {SKIP_TEXT[decision.reason]}"
            self._event("skip", text)
            if decision.reason == "frost" and self.settings["notifications"]["weather"]:
                await self._notify(text, tag=f"{DOMAIN}_frost_skip")

    async def async_start_watering(self, minutes: float, reason: str = "manual") -> None:
        """Apre la valvola per `minutes` (con tetto massimo) e programma la chiusura."""
        valve = self.config.get(CONF_VALVE)
        if not valve:
            raise ServiceValidationError("Nessuna valvola configurata per l'irrigazione")
        if self._run:
            raise ServiceValidationError("L'irrigazione è già in corso")
        cfg = self.settings["irrigation"]
        minutes = int(max(1, min(round(minutes), cfg["max_run_min"])))
        now = dt_util.now()
        if not await self._command(valve, True):
            raise HomeAssistantError("Non sono riuscito ad aprire la valvola")
        self._run = {
            "started": now.isoformat(timespec="seconds"),
            "until": (now + timedelta(minutes=minutes)).isoformat(timespec="seconds"),
            "minutes": minutes,
            "reason": reason,
        }
        self.stored["state"]["run"] = dict(self._run)
        self._cancel_stop = async_call_later(self.hass, minutes * 60, self._async_stop_timer)
        self._event("water", f"Irrigazione avviata per {minutes} min ({REASON_TEXT.get(reason, reason)})")
        await self._save_now()
        if self.settings["notifications"]["irrigation"]:
            await self._notify(f"Irrigazione avviata per {minutes} min", tag=f"{DOMAIN}_water")
        self.async_set_updated_data(self._snapshot(now))

    async def _async_stop_timer(self, _now: datetime) -> None:
        self._cancel_stop = None
        await self.async_finish_watering("timer")

    async def async_finish_watering(self, why: str = "manual") -> None:
        """Chiude la valvola e registra la corsa nello storico."""
        if self._cancel_stop:
            self._cancel_stop()
            self._cancel_stop = None
        valve = self.config.get(CONF_VALVE)
        run, self._run = self._run, None
        self.stored["state"]["run"] = None
        if valve and not await self._command(valve, False):
            self._pending_close = True
        now = dt_util.now()
        if run:
            started = dt_util.parse_datetime(run["started"]) or now
            actual = max(0, round((now - started).total_seconds() / 60))
            self.stored["history"].append({
                "start": run["started"], "planned": run["minutes"],
                "actual": min(actual, run["minutes"]) if why == "timer" else actual,
                "reason": run["reason"],
            })
            del self.stored["history"][:-HISTORY_KEPT]
            self.stored["state"]["last_wet_date"] = started.date().isoformat()
            self._event("water", f"Irrigazione terminata dopo {actual} min")
        await self._save_now()
        self.async_set_updated_data(self._snapshot(now))

    # ----------------------------------------------------------------- calendario
    async def _tick_calendar(self, now: datetime) -> None:
        cal = self.settings["calendar"]
        notes = self.settings["notifications"]
        forecast = await self._forecast(now)
        today = now.date()
        lows = [f["low"] for f in forecast if f["date"] >= today and f["low"] is not None]

        # Allarme freddo per le piante in giardino (valuto ogni ciclo, notifico con pausa).
        cold = self._has_outdoor_plants() and lows and min(lows[:2]) < cal["cold_alert_c"]
        await self._sync_alert(
            "cold_forecast", bool(cold) and notes["weather"],
            f"Minima prevista {min(lows[:2]):.0f} °C: sotto i 10 °C i peperoncini muoiono, proteggi o rientra le piante" if lows else "",
        )

        state = self.stored["state"]
        if now.time() < logic.parse_hhmm(cal["notify_time"]) or state.get("calendar_day") == today.isoformat():
            return
        state["calendar_day"] = today.isoformat()
        messages: list[str] = []
        for batch in self.stored["batches"]:
            name = batch.get("name", "Piante")
            notified: dict[str, str] = batch.setdefault("notified", {})
            for item in logic.milestones(batch):
                if batch.get("stage") not in item["stages"] or item["key"] in notified:
                    continue
                if item["date"] > today:
                    continue
                notified[item["key"]] = today.isoformat()
                if (today - item["date"]).days <= 3:
                    messages.append(f"{name}: {item['label']}")
            for gate, stages, min_c, text in (
                ("gate_harden", ("vegetative",), cal["hardening_min_c"],
                 "le minime previste restano sopra {c:.0f} °C per {d} giorni: puoi iniziare l'indurimento"),
                ("gate_transplant", ("vegetative", "hardening"), cal["transplant_min_c"],
                 "le minime previste restano sopra {c:.0f} °C per {d} giorni: puoi trapiantare in giardino"),
            ):
                last = logic.to_date(notified.get(gate))
                recent = last is not None and (today - last).days < 7
                if (
                    batch.get("stage") in stages and not recent
                    and logic.weather_gate(lows, min_c, cal["transplant_days"])
                ):
                    notified[gate] = today.isoformat()
                    messages.append(f"{name}: " + text.format(c=min_c, d=cal["transplant_days"]))
        fert = self.settings["fertilizer"]
        for batch in self.stored["batches"]:
            status = logic.fertilizer_status(batch, fert, today)
            if logic.fertilizer_should_remind(batch, status, fert, today):
                batch["fert_reminded"] = today.isoformat()
                messages.append(
                    f"{batch.get('name', 'Piante')}: è ora di concimare ({status['kind']}, "
                    f"{status['dose']}). Annaffia prima, poi segna «Concimato» nel pannello."
                )
        self._schedule_save()
        for message in messages:
            self._event("calendar", message)
        if messages and notes["milestones"]:
            await self._notify("\n".join(messages), tag=f"{DOMAIN}_calendar")

    async def _tick_soaks(self, now: datetime) -> None:
        """Avvisa quando l'ammollo in camomilla arriva a 48 ore e quando supera le 72."""
        notes = self.settings["notifications"]
        messages: list[str] = []
        changed = False
        for soak in self.stored["soaks"]:
            if soak.get("status") != "soaking":
                continue
            view = logic.soak_view(soak, now)
            notified: dict[str, str] = soak.setdefault("notified", {})
            stamp = now.isoformat(timespec="seconds")
            if view["phase"] == "late" and "late" not in notified:
                notified["late"] = notified.setdefault("ready", stamp)
                messages.append(
                    f"Ammollo di {soak['name']}: sono passate {logic.SOAK_MAX_H} ore, semina oggi"
                )
                changed = True
            elif view["phase"] == "ready" and "ready" not in notified:
                notified["ready"] = stamp
                messages.append(
                    f"Ammollo di {soak['name']}: {logic.SOAK_MIN_H} ore compiute, puoi seminare "
                    f"(meglio entro {logic.SOAK_MAX_H} ore)"
                )
                changed = True
        if not changed:
            return
        self._schedule_save()
        for message in messages:
            self._event("sowing", message)
        if notes["milestones"]:
            await self._notify("\n".join(messages), tag=f"{DOMAIN}_soak")

    # --------------------------------------------------------------------- stato
    def _next_milestone(self, today: date) -> dict[str, Any] | None:
        best: dict[str, Any] | None = None
        for batch in self.stored["batches"]:
            for item in logic.milestones(batch):
                if batch.get("stage") not in item["stages"] or item["date"] < today:
                    continue
                if best is None or item["date"] < best["date"]:
                    best = {"date": item["date"], "label": item["label"], "batch": batch.get("name")}
        if best:
            best["date"] = best["date"].isoformat()
        return best

    def _snapshot(self, now: datetime) -> dict[str, Any]:
        cfg = self.settings["irrigation"]
        conf = self.config
        today = now.date()
        valve = conf.get(CONF_VALVE)
        demand = dict(self._demand)
        profile = demand.pop("profile", None)
        demand.pop("humid_profile", None)
        nxt = None
        if valve and cfg["auto"] and not cfg["paused"] and not self._run:
            nxt = logic.next_slot(now, cfg)
        history = self.stored["history"]
        fert_cfg = self.settings["fertilizer"]
        batches = [logic.batch_view(b, today, fert_cfg) for b in self.stored["batches"]]
        fert_due = [
            {"id": b["id"], "name": b.get("name"), "kind": b["fert"]["kind"], "dose": b["fert"]["dose"],
             "overdue_days": b["fert"]["overdue_days"]}
            for b in batches if b["fert"].get("applies") and b["fert"]["due"]
        ]
        fert_next = min(
            (b["fert"]["next"] for b in batches if b["fert"].get("applies")), default=None
        )
        return {
            "now": now.isoformat(timespec="seconds"),
            "readings": {k: v for k, v in self._readings.items() if not k.endswith("_fresh")},
            "demand": demand,
            "profile": profile,
            "greenhouse": {
                "lamp_on": self._is_on(conf.get(CONF_LAMP)),
                "mats_on": self._is_on(conf.get(CONF_MATS)),
                "humidifier_on": self._is_on(conf.get(CONF_HUMIDIFIER)),
                "humidifier_resting": self._humid_rest_until is not None,
                "heater_on": self._is_on(conf.get(CONF_HEATER)),
                "heater_locked": self._heater_locked,
                "mats_locked": self._mats_locked,
                "lamp_overheat": self._lamp_overheat,
                "solar": {
                    "configured": bool(conf.get(CONF_SOLAR)),
                    "surplus_w": self._readings.get("solar_surplus_w"),
                    "boost": bool(self._demand.get("solar_boost")),
                },
                **self._gh_status,
            },
            "irrigation": {
                "valve_on": self._is_on(valve),
                "run": dict(self._run) if self._run else None,
                "next": nxt.isoformat(timespec="seconds") if nxt else None,
                "last": history[-1] if history else None,
                "last_decision": self.stored["state"].get("last_decision"),
                "has_outdoor_plants": self._has_outdoor_plants(),
            },
            "alerts": list(self._alerts.values()),
            "batches": batches,
            "fertilizer": {"due": fert_due, "next": fert_next},
            "next_milestone": self._next_milestone(today),
            "events": list(reversed(self.stored["events"][-30:])),
            "history": list(reversed(history[-15:])),
        }

    def card_summary(self) -> dict[str, Any]:
        """Riepilogo piccolo e di sola lettura per la scheda della dashboard."""
        snap = self._snapshot(dt_util.now())
        gh = snap["greenhouse"]
        readings = snap["readings"]
        active = [b for b in snap["batches"] if b.get("stage") != "done"]
        indoor = sum(int(b.get("qty") or 0) for b in active if b.get("stage") in logic.INDOOR_STAGES)
        outdoor = sum(int(b.get("qty") or 0) for b in active if b.get("stage") in logic.OUTDOOR_STAGES)
        alerts = snap["alerts"]
        return {
            "plants": {
                "batches": len(active),
                "total": sum(int(b.get("qty") or 0) for b in active),
                "indoor": indoor,
                "outdoor": outdoor,
            },
            "air_temp": readings.get("air_c"),
            "air_rh": readings.get("rh"),
            "substrate_temp": readings.get("substrate_c"),
            "lamp_on": gh["lamp_on"],
            "mats_on": gh["mats_on"],
            "humidifier_on": gh["humidifier_on"],
            "heater_on": gh["heater_on"],
            "valve_on": snap["irrigation"]["valve_on"],
            "alerts": len(alerts),
            "alert_text": alerts[0].get("message") if alerts else None,
            "fert_due": len(snap["fertilizer"]["due"]),
            "next_milestone": snap["next_milestone"],
            "next_watering": snap["irrigation"]["next"],
        }

    def panel_state(self) -> dict[str, Any]:
        """Tutto quello che serve al pannello (aggiunge impostazioni e cataloghi)."""
        conf = self.config
        snap = self._snapshot(dt_util.now())
        snap.update({
            "settings": self.settings,
            "species": {
                k: {**v, "germ_days": list(v["germ_days"])} for k, v in logic.SPECIES.items()
            },
            "stages": logic.STAGES,
            "pot_final": {k: list(v) for k, v in logic.POT_FINAL_L.items()},
            "stage_labels": STAGE_LABELS,
            "stage_profiles": {k: logic.stage_profile(k) for k in logic.STAGE_PROFILES},
            "configured": {
                "lamp": bool(conf.get(CONF_LAMP)),
                "mats": bool(conf.get(CONF_MATS)),
                "humidifier": bool(conf.get(CONF_HUMIDIFIER)),
                "heater": bool(conf.get(CONF_HEATER)),
                "air": bool(conf.get(CONF_AIR_TEMP)),
                "substrate": bool(conf.get(CONF_SUBSTRATE_TEMP)),
                "valve": bool(conf.get(CONF_VALVE)),
                "weather": bool(conf.get(CONF_WEATHER)),
                "gemini": bool(conf.get(CONF_GEMINI_KEY)),
                "solar": bool(conf.get(CONF_SOLAR)),
            },
            "chat": self.stored["chat"][-CHAT_KEPT:],
            "sowing": self.sowing_state(dt_util.now()),
            "harvest": logic.harvest_stats(self.stored["harvests"], self.stored["batches"]),
            "seeds": self.seeds_state(),
            "photo_counts": self.photo_counts(),
        })
        return snap

    # --------------------------------------------------------- azioni dal pannello
    async def async_save_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        today = dt_util.now().date()
        batches: list[dict[str, Any]] = self.stored["batches"]
        existing = next((b for b in batches if b["id"] == payload.get("id")), None)

        name = str(payload.get("name") or "").strip()[:60]
        if not name:
            raise ServiceValidationError("Dai un nome alle piante")
        species = payload.get("species") if payload.get("species") in logic.SPECIES else logic.DEFAULT_SPECIES
        stage = payload.get("stage") if payload.get("stage") in logic.STAGES else "germination"
        try:
            qty = max(1, min(500, int(payload.get("qty") or 1)))
        except (TypeError, ValueError):
            qty = 1
        sown = logic.to_date(payload.get("sown_on")) or today

        if existing is None:
            existing = {"id": uuid.uuid4().hex[:8], "notified": {}, "stage": stage,
                        "stage_since": today.isoformat(), "germinated_on": None,
                        "transplanted_on": None}
            batches.append(existing)
            self._event("plants", f"Nuove piante: {name} ({qty})")
        existing.update({
            "name": name, "species": species, "qty": qty, "sown_on": sown.isoformat(),
            "notes": str(payload.get("notes") or "")[:300],
        })
        if "pot_l" in payload:
            try:
                pot = float(payload.get("pot_l") or 0)
            except (TypeError, ValueError):
                pot = 0.0
            existing["pot_l"] = round(pot, 1) if 0 < pot <= 200 else None
        if "in_ground" in payload:
            existing["in_ground"] = bool(payload.get("in_ground"))
        if "fed_on" in payload:
            fed = logic.to_date(payload.get("fed_on") or None)
            existing["fed_on"] = fed.isoformat() if fed else None
            existing["fert_reminded"] = None
        if stage != existing["stage"]:
            self._apply_stage(existing, stage, today)
        await self._save_now()
        await self.async_refresh()
        return existing

    async def async_mark_fed(self, batch_ref: str, on: Any = None) -> dict[str, Any]:
        """Segna la concimazione di un lotto (per id o per nome), oggi o in una data."""
        batch = self._find_batch(batch_ref)
        day = logic.to_date(on) if on else dt_util.now().date()
        batch["fed_on"] = day.isoformat()
        batch["fert_reminded"] = None
        batch["fed_count"] = int(batch.get("fed_count") or 0) + 1
        self._event("plants", f"{batch.get('name')}: concimate ({day.strftime('%d/%m')})")
        await self._save_now()
        await self.async_refresh()
        return batch

    def _find_batch(self, batch_ref: str) -> dict[str, Any]:
        ref = str(batch_ref).strip().lower()
        batch = next(
            (b for b in self.stored["batches"]
             if b["id"] == batch_ref or str(b.get("name", "")).strip().lower() == ref),
            None,
        )
        if batch is None:
            raise ServiceValidationError(f"Piante non trovate: {batch_ref}")
        return batch

    def _apply_stage(self, batch: dict[str, Any], stage: str, today: date) -> None:
        batch["stage"] = stage
        batch["stage_since"] = today.isoformat()
        if stage == "seedling" and not batch.get("germinated_on"):
            batch["germinated_on"] = today.isoformat()
        if stage in logic.OUTDOOR_STAGES and not batch.get("transplanted_on"):
            batch["transplanted_on"] = today.isoformat()
        self._event("plants", f"{batch.get('name')}: {STAGE_LABELS.get(stage, stage)}")

    async def async_set_stage(self, batch_ref: str, stage: str) -> dict[str, Any]:
        """Cambia stadio a un lotto indicato per id o per nome."""
        if stage not in logic.STAGES:
            raise ServiceValidationError(f"Stadio sconosciuto: {stage}")
        batch = self._find_batch(batch_ref)
        self._apply_stage(batch, stage, dt_util.now().date())
        await self._save_now()
        await self.async_refresh()
        return batch

    async def async_delete_batch(self, batch_id: str) -> None:
        before = len(self.stored["batches"])
        self.stored["batches"] = [b for b in self.stored["batches"] if b["id"] != batch_id]
        if len(self.stored["batches"]) == before:
            raise ServiceValidationError("Piante non trovate")
        for tray in self.stored["trays"]:  # i bicchierini di quel gruppo tornano liberi
            tray["cells"] = {k: v for k, v in tray["cells"].items() if v.get("batch_id") != batch_id}
        gone = [p for p in self.stored["photos"] if p.get("batch_id") == batch_id]
        if gone:
            self.stored["photos"] = [p for p in self.stored["photos"] if p.get("batch_id") != batch_id]
            await self.hass.async_add_executor_job(_remove_photo_files, self._photo_dir(), [p["id"] for p in gone])
        await self._save_now()
        await self.async_refresh()

    # ------------------------------------------------------------------ semina
    def sowing_state(self, now: datetime) -> dict[str, Any]:
        trays = []
        for tray in self.stored["trays"]:
            counts = logic.tray_row_counts(tray)
            trays.append({
                **tray, "row_counts": counts, "rows": len(counts), "cols": max(counts),
                "front_first": bool(tray.get("front_first", False)),
            })
        return {
            "soaks": [logic.soak_view(s, now) for s in self.stored["soaks"]],
            "trays": trays,
            "soak_hours": [logic.SOAK_MIN_H, logic.SOAK_MAX_H],
            "row_letters": logic.ROW_LETTERS,
            "max_rows": logic.TRAY_MAX_ROWS,
            "max_cols": logic.TRAY_MAX_COLS,
        }

    def _find_tray(self, tray_id: Any) -> dict[str, Any]:
        tray = next((t for t in self.stored["trays"] if t["id"] == tray_id), None)
        if tray is None:
            raise ServiceValidationError("Vaschetta non trovata")
        return tray

    async def async_save_soak(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = dt_util.now()
        soaks: list[dict[str, Any]] = self.stored["soaks"]
        existing = next((s for s in soaks if s["id"] == payload.get("id")), None)
        name = str(payload.get("name") or "").strip()[:60]
        if not name:
            raise ServiceValidationError("Scrivi il nome della varietà")
        species = payload.get("species") if payload.get("species") in logic.SPECIES else logic.DEFAULT_SPECIES
        try:
            seeds = max(1, min(500, int(payload.get("seeds") or 1)))
        except (TypeError, ValueError):
            seeds = 1
        started = _parse_local(payload.get("started_at")) or now
        if started > now + timedelta(hours=1):
            raise ServiceValidationError("L'ammollo non può iniziare nel futuro")
        stamp = started.isoformat(timespec="seconds")
        if existing is None:
            existing = {"id": uuid.uuid4().hex[:8], "status": "soaking", "notified": {}}
            soaks.append(existing)
            self._event("sowing", f"Ammollo in camomilla: {name} ({seeds} semi)")
            self._consume_seeds(payload.get("seed_id"), seeds)
        elif existing.get("started_at") != stamp:
            existing["notified"] = {}
        existing.update({
            "name": name, "species": species, "seeds": seeds, "started_at": stamp,
            "note": str(payload.get("note") or "")[:200],
        })
        await self._save_now()
        await self.async_refresh()
        return existing

    async def async_delete_soak(self, soak_id: str) -> None:
        before = len(self.stored["soaks"])
        self.stored["soaks"] = [s for s in self.stored["soaks"] if s["id"] != soak_id]
        if len(self.stored["soaks"]) == before:
            raise ServiceValidationError("Ammollo non trovato")
        await self._save_now()
        await self.async_refresh()

    async def async_save_tray(self, payload: dict[str, Any]) -> dict[str, Any]:
        trays: list[dict[str, Any]] = self.stored["trays"]
        existing = next((t for t in trays if t["id"] == payload.get("id")), None)
        if payload.get("row_counts"):
            counts = logic.clean_row_counts(payload["row_counts"])
        elif existing is None or "rows" in payload or "cols" in payload:
            counts = logic.tray_row_counts({"rows": payload.get("rows"), "cols": payload.get("cols")})
        else:
            counts = logic.tray_row_counts(existing)
        name = str(payload.get("name") or "").strip()[:40] or f"Vaschetta {len(trays) + 1}"
        if existing is None:
            if len(trays) >= logic.TRAY_MAX_COUNT:
                raise ServiceValidationError(f"Al massimo {logic.TRAY_MAX_COUNT} vaschette")
            existing = {"id": uuid.uuid4().hex[:8], "cells": {}, "front_first": False}
            trays.append(existing)
        else:
            outside = logic.cells_outside(counts, existing["cells"])
            if outside:
                raise ServiceValidationError(
                    "Nella parte che vuoi togliere ci sono ancora bicchierini: " + ", ".join(outside)
                )
        existing.pop("rows", None)
        existing.pop("cols", None)
        existing.update({
            "name": name, "row_counts": counts,
            "front_first": bool(payload.get("front_first", existing.get("front_first", False))),
        })
        await self._save_now()
        await self.async_refresh()
        return existing

    async def async_move_tray(self, tray_id: str, direction: str) -> None:
        """Sposta una vaschetta a sinistra o a destra, come sta nella tenda vista da davanti."""
        trays = self.stored["trays"]
        tray = self._find_tray(tray_id)
        i = trays.index(tray)
        j = i - 1 if direction == "left" else i + 1
        if 0 <= j < len(trays):
            trays[i], trays[j] = trays[j], trays[i]
            await self._save_now()
            await self.async_refresh()

    async def async_delete_tray(self, tray_id: str) -> None:
        tray = self._find_tray(tray_id)
        self.stored["trays"].remove(tray)
        await self._save_now()
        await self.async_refresh()

    async def async_sow(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Semina nei bicchierini scelti: segna la mappa e crea (o ingrandisce) il gruppo di piante."""
        today = dt_util.now().date()
        tray = self._find_tray(payload.get("tray_id"))
        soak = next((s for s in self.stored["soaks"] if s["id"] == payload.get("soak_id")), None)
        name = str(payload.get("name") or (soak or {}).get("name") or "").strip()[:60]
        if not name:
            raise ServiceValidationError("Scrivi il nome della varietà")
        species = payload.get("species")
        if species not in logic.SPECIES:
            species = (soak or {}).get("species") or logic.DEFAULT_SPECIES
        sown = logic.to_date(payload.get("sown_on")) or today
        try:
            keys = logic.clean_cells(logic.tray_row_counts(tray), set(tray["cells"]), payload.get("cells"))
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        if not keys:
            raise ServiceValidationError("Tocca almeno un bicchierino libero")

        batch = next(
            (b for b in self.stored["batches"]
             if str(b.get("name", "")).strip().lower() == name.lower()
             and b.get("sown_on") == sown.isoformat() and b.get("stage") == "germination"),
            None,
        )
        if batch is None:
            batch = await self.async_save_batch({
                "name": name, "species": species, "qty": len(keys),
                "sown_on": sown.isoformat(), "stage": "germination",
            })
        else:
            batch["qty"] = min(500, int(batch.get("qty") or 0) + len(keys))
        for key in keys:
            tray["cells"][key] = {
                "name": name, "species": species, "batch_id": batch["id"],
                "sown_on": sown.isoformat(), "state": "sown", "germinated_on": None,
                "soak_id": soak["id"] if soak else None,
            }
        if soak:
            soak["status"] = "sown"
            soak["sown_on"] = sown.isoformat()
        else:
            self._consume_seeds(payload.get("seed_id"), len(keys))
        self._event("sowing", f"Semina: {name} ({len(keys)}) in {tray['name']}")
        await self._save_now()
        await self.async_refresh()
        return batch

    async def async_set_cell(self, tray_id: str, row: int, col: int, action: str) -> dict[str, Any]:
        """Cambia lo stato di un bicchierino: seminato, nato, non nato, oppure lo libera."""
        today = dt_util.now().date()
        tray = self._find_tray(tray_id)
        key = logic.cell_key(row, col)
        cell = tray["cells"].get(key)
        if cell is None:
            raise ServiceValidationError("Quel bicchierino è vuoto")
        label = logic.cell_label(row, col)
        batch = next((b for b in self.stored["batches"] if b["id"] == cell.get("batch_id")), None)
        if action == "clear":
            del tray["cells"][key]
            self._event("sowing", f"{tray['name']} {label}: liberato ({cell.get('name')})")
        elif action in logic.CELL_STATES:
            was_lost = cell.get("state") == "lost"
            cell["state"] = action
            if action == "germinated":
                cell["germinated_on"] = cell.get("germinated_on") or today.isoformat()
                if batch and not batch.get("germinated_on"):
                    batch["germinated_on"] = today.isoformat()
            elif action == "sown":
                cell["germinated_on"] = None
            if batch:
                if action == "lost" and not was_lost:
                    batch["qty"] = max(0, int(batch.get("qty") or 0) - 1)
                elif was_lost and action != "lost":
                    batch["qty"] = int(batch.get("qty") or 0) + 1
            text = {"germinated": "nato", "lost": "non è nato / perso", "sown": "di nuovo seminato"}[action]
            self._event("sowing", f"{tray['name']} {label} ({cell.get('name')}): {text}")
        else:
            raise ServiceValidationError(f"Azione sconosciuta: {action}")
        await self._save_now()
        await self.async_refresh()
        return cell

    async def async_save_settings(self, partial: dict[str, Any]) -> dict[str, Any]:
        clean = logic.sanitize_settings(partial)
        merged = logic.merge_settings(self.stored["settings"], clean)
        self.stored["settings"] = merged
        await self._save_now()
        await self.async_refresh()
        return self.settings

    async def async_set_option(self, section: str, key: str, value: Any) -> None:
        """Cambia una sola impostazione (usato dagli interruttori delle entità)."""
        await self.async_save_settings({section: {key: value}})

    # ------------------------------------------------------------ storico serra
    def _sample_series(self, now: datetime) -> None:
        """Un campione ogni 5 minuti: misure valide e carichi accesi, per i grafici."""
        ts = int(now.timestamp())
        if self._series and ts - self._series[-1]["t"] < logic.SERIES_STEP_S - 5:
            return
        r = self._readings
        conf = self.config
        values = {
            "a": r["air_c"] if r["air_c_fresh"] else None,
            "h": r["rh"] if r["rh_fresh"] else None,
            "s": r["substrate_c"] if r["substrate_c_fresh"] else None,
            "v": r["vpd"], "o": r["outdoor_c"], "w": r["solar_surplus_w"],
        }
        flags = {
            "lamp": self._is_on(conf.get(CONF_LAMP)), "mats": self._is_on(conf.get(CONF_MATS)),
            "humid": self._is_on(conf.get(CONF_HUMIDIFIER)), "heater": self._is_on(conf.get(CONF_HEATER)),
        }
        point = logic.series_point(ts, values, flags)
        if all(point[k] is None for k in logic.SERIES_VALUES) and not point["f"]:
            return
        self._series.append(point)
        self._series = logic.series_prune(self._series, ts)
        if ts - self._series_saved >= 900:
            self._series_saved = ts
            self._series_store.async_delay_save(lambda: {"points": self._series}, 5)

    def series_state(self, hours: float) -> dict[str, Any]:
        view = logic.series_view(self._series, dt_util.now().timestamp(), hours)
        profile = self._demand.get("profile")
        bands: dict[str, list[float]] = {}
        if profile:
            bands = {"a": [profile["air_min"], profile["air_max"]],
                     "h": [profile["rh_min"], profile["rh_max"]],
                     "v": [profile["vpd_min"], profile["vpd_max"]]}
        view["bands"] = bands
        view["configured"] = {
            "air": bool(self.config.get(CONF_AIR_TEMP)), "rh": bool(self.config.get(CONF_AIR_HUM)),
            "substrate": bool(self.config.get(CONF_SUBSTRATE_TEMP)),
            "outdoor": bool(self.config.get(CONF_OUTDOOR_TEMP)), "solar": bool(self.config.get(CONF_SOLAR)),
            "lamp": bool(self.config.get(CONF_LAMP)), "mats": bool(self.config.get(CONF_MATS)),
            "humid": bool(self.config.get(CONF_HUMIDIFIER)), "heater": bool(self.config.get(CONF_HEATER)),
        }
        return view

    # ------------------------------------------------------------------ raccolto
    async def async_save_harvest(self, payload: dict[str, Any]) -> dict[str, Any]:
        today = dt_util.now().date()
        try:
            clean = logic.clean_harvest(payload, today, self.stored["batches"])
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        harvests: list[dict[str, Any]] = self.stored["harvests"]
        existing = next((h for h in harvests if h["id"] == payload.get("id")), None)
        if existing is None:
            existing = {"id": uuid.uuid4().hex[:8]}
            harvests.append(existing)
            parts = []
            if clean["count"]:
                parts.append(f"{clean['count']} peperoncini")
            if clean["grams"]:
                parts.append(f"{clean['grams']:g} g")
            self._event("harvest", f"Raccolto: {clean['name']} ({', '.join(parts)})")
        existing.update(clean)
        del harvests[:-HARVESTS_KEPT]
        await self._save_now()
        await self.async_refresh()
        return existing

    async def async_delete_harvest(self, harvest_id: str) -> None:
        before = len(self.stored["harvests"])
        self.stored["harvests"] = [h for h in self.stored["harvests"] if h["id"] != harvest_id]
        if len(self.stored["harvests"]) == before:
            raise ServiceValidationError("Raccolto non trovato")
        await self._save_now()
        await self.async_refresh()

    # --------------------------------------------------------------- archivio semi
    def seeds_state(self) -> list[dict[str, Any]]:
        today = dt_util.now().date()
        views = [logic.seed_view(p, today) for p in self.stored["seeds"]]
        return sorted(views, key=lambda v: (str(v["name"]).lower(), -int(v["year"])))

    async def async_save_seed(self, payload: dict[str, Any]) -> dict[str, Any]:
        today = dt_util.now().date()
        try:
            clean = logic.clean_seed_pack(payload, today)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        seeds: list[dict[str, Any]] = self.stored["seeds"]
        existing = next((p for p in seeds if p["id"] == payload.get("id")), None)
        if existing is None:
            if len(seeds) >= SEEDS_KEPT:
                raise ServiceValidationError("Troppe bustine: elimina quelle vuote")
            existing = {"id": uuid.uuid4().hex[:8], "added": today.isoformat()}
            seeds.append(existing)
            self._event("seeds", f"Nuova bustina: {clean['name']} ({clean['qty']} semi)")
        existing.update(clean)
        await self._save_now()
        await self.async_refresh()
        return existing

    async def async_delete_seed(self, seed_id: str) -> None:
        before = len(self.stored["seeds"])
        self.stored["seeds"] = [p for p in self.stored["seeds"] if p["id"] != seed_id]
        if len(self.stored["seeds"]) == before:
            raise ServiceValidationError("Bustina non trovata")
        await self._save_now()
        await self.async_refresh()

    def _consume_seeds(self, seed_id: Any, qty: int) -> None:
        """Toglie `qty` semi da una bustina (senza andare sotto zero); non salva da sola."""
        pack = next((p for p in self.stored["seeds"] if p["id"] == seed_id), None)
        if pack is not None:
            pack["qty"] = max(0, int(pack.get("qty") or 0) - max(0, int(qty)))

    async def async_use_seeds(self, seed_id: str, qty: int) -> None:
        if not any(p["id"] == seed_id for p in self.stored["seeds"]):
            raise ServiceValidationError("Bustina non trovata")
        self._consume_seeds(seed_id, qty)
        await self._save_now()
        await self.async_refresh()

    # ---------------------------------------------------------------- foto piante
    def _photo_dir(self) -> str:
        return self.hass.config.path(PHOTO_DIR)

    def photo_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for p in self.stored["photos"]:
            counts[p["batch_id"]] = counts.get(p["batch_id"], 0) + 1
        return counts

    def photo_list(self, batch_id: str | None = None) -> list[dict[str, Any]]:
        photos = [p for p in self.stored["photos"] if batch_id is None or p["batch_id"] == batch_id]
        return sorted(photos, key=lambda p: p["t"], reverse=True)[:PHOTOS_PER_BATCH]

    async def async_photo_images(self, ids: list[str], thumb: bool) -> dict[str, str]:
        """Foto o miniature in base64, per i soli id validi e presenti."""
        known = {p["id"] for p in self.stored["photos"]}
        wanted = [i for i in ids if i in known and _PHOTO_ID.match(i)][:30]
        return await self.hass.async_add_executor_job(
            _read_photo_files, self._photo_dir(), wanted, thumb
        )

    async def async_add_photo(
        self, batch_id: str, image_b64: str, thumb_b64: str, note: str, analyze: bool
    ) -> dict[str, Any]:
        batch = next((b for b in self.stored["batches"] if b["id"] == batch_id), None)
        if batch is None:
            raise ServiceValidationError("Piante non trovate")
        photos: list[dict[str, Any]] = self.stored["photos"]
        if sum(1 for p in photos if p["batch_id"] == batch_id) >= PHOTOS_PER_BATCH:
            raise ServiceValidationError(
                f"Hai già {PHOTOS_PER_BATCH} foto di questo gruppo: elimina le più vecchie"
            )
        if len(photos) >= PHOTOS_TOTAL:
            raise ServiceValidationError("Troppe foto salvate: elimina quelle che non servono")
        try:
            full = logic.decode_jpeg(image_b64, logic.PHOTO_MAX_BYTES)
            thumb = logic.decode_jpeg(thumb_b64, logic.THUMB_MAX_BYTES)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err
        pid = uuid.uuid4().hex[:12]
        try:
            await self.hass.async_add_executor_job(
                _write_photo_files, self._photo_dir(), pid, full, thumb
            )
        except OSError as err:
            raise HomeAssistantError(f"Non riesco a salvare la foto: {err}") from err
        record = {
            "id": pid, "batch_id": batch_id, "t": dt_util.now().isoformat(timespec="seconds"),
            "note": str(note or "").strip()[:200], "analysis": None, "analysis_t": None,
        }
        photos.append(record)
        self._event("photo", f"Foto: {batch.get('name')}")
        error = None
        if analyze:
            try:
                await self._analyze_photo(record, full)
            except GeminiError as err:
                error = str(err)
        await self._save_now()
        await self.async_refresh()
        return {"photo": record, "analysis_error": error}

    async def _analyze_photo(self, record: dict[str, Any], jpeg: bytes) -> None:
        batch = next((b for b in self.stored["batches"] if b["id"] == record["batch_id"]), None)
        today = dt_util.now().date()
        fert = self.settings["fertilizer"]
        views = [logic.batch_view(b, today, fert) for b in self.stored["batches"]]
        view = logic.batch_view(batch, today, fert) if batch else {}
        previous = next(
            (p for p in sorted(self.stored["photos"], key=lambda p: p["t"], reverse=True)
             if p["batch_id"] == record["batch_id"] and p["id"] != record["id"]
             and p.get("analysis") and p["t"] < record["t"]),
            None,
        )
        prompt = build_prompt(
            photo_prompt(
                view.get("name", "piante"), view.get("species_label", ""),
                STAGE_LABELS.get(view.get("stage"), ""), view.get("age_days"),
                record["t"][:10], previous,
            ),
            build_context(views, self._readings, STAGE_LABELS),
        )
        conf = self.config
        text = await async_generate(
            self.hass, conf.get(CONF_GEMINI_KEY) or "",
            conf.get(CONF_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL, prompt,
            image_b64=base64.b64encode(jpeg).decode("ascii"), mime="image/jpeg",
        )
        record["analysis"] = text
        record["analysis_t"] = dt_util.now().isoformat(timespec="seconds")

    async def async_analyze_photo(self, photo_id: str) -> dict[str, Any]:
        record = next((p for p in self.stored["photos"] if p["id"] == photo_id), None)
        if record is None or not _PHOTO_ID.match(photo_id):
            raise ServiceValidationError("Foto non trovata")
        images = await self.async_photo_images([photo_id], False)
        if photo_id not in images:
            raise ServiceValidationError("Il file della foto non c'è più")
        await self._analyze_photo(record, base64.b64decode(images[photo_id]))
        await self._save_now()
        return record

    async def async_delete_photo(self, photo_id: str) -> None:
        before = len(self.stored["photos"])
        self.stored["photos"] = [p for p in self.stored["photos"] if p["id"] != photo_id]
        if len(self.stored["photos"]) == before:
            raise ServiceValidationError("Foto non trovata")
        await self.hass.async_add_executor_job(_remove_photo_files, self._photo_dir(), [photo_id])
        await self._save_now()
        await self.async_refresh()

    # ------------------------------------------------------------------ Gemini
    async def async_ask(
        self, question: str, image_b64: str | None = None, mime: str = "image/jpeg",
        batch_id: str | None = None,
    ) -> str:
        question = (question or "").strip()
        if not question and not image_b64:
            raise ServiceValidationError("Scrivi una domanda o allega una foto")
        conf = self.config
        today = dt_util.now().date()
        views = [logic.batch_view(b, today, self.settings["fertilizer"]) for b in self.stored["batches"]]
        context = build_context(views, self._readings, STAGE_LABELS)
        prompt = build_prompt(question or "Cosa vedi in questa foto e come sta la pianta?", context)
        if batch_id:
            batch = next((b for b in self.stored["batches"] if b["id"] == batch_id), None)
            if batch:
                prompt += f"\nLa domanda riguarda le piante: {batch.get('name')}"
        text = await async_generate(
            self.hass, conf.get(CONF_GEMINI_KEY) or "",
            conf.get(CONF_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL, prompt,
            image_b64=image_b64, mime=mime,
        )
        stamp = dt_util.now().isoformat(timespec="seconds")
        chat = self.stored["chat"]
        chat.append({"role": "user", "text": question or "(foto)", "photo": bool(image_b64), "t": stamp})
        chat.append({"role": "model", "text": text, "t": stamp})
        del chat[:-CHAT_KEPT]
        self._schedule_save()
        return text

    async def async_clear_chat(self) -> None:
        self.stored["chat"] = []
        await self._save_now()

    async def async_variety(self, name: str) -> dict[str, Any]:
        name = (name or "").strip()[:60]
        if not name:
            raise ServiceValidationError("Scrivi il nome della varietà")
        conf = self.config
        text = await async_generate(
            self.hass, conf.get(CONF_GEMINI_KEY) or "",
            conf.get(CONF_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL,
            VARIETY_PROMPT.format(name=name.replace('"', "'")), json_mode=True,
        )
        return parse_variety(text)


type PepperFarmConfigEntry = ConfigEntry[PepperFarmCoordinator]
