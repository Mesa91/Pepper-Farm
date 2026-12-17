"""Logica pura di Pepper Farm.

Nessuna dipendenza da Home Assistant: tutte le decisioni (VPD, termostato dei
tappetini, orario della luce, irrigazione, calendario delle piante) vivono qui
così si possono provare con i test senza avviare HA.
"""
from __future__ import annotations

import copy
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

# --------------------------------------------------------------------------
# Specie (valori indicativi, pensati come punto di partenza modificabile).
# Germinazione secondo la guida di Semi Strani: 22-24 °C costanti (da 28 °C i semi
# "bollono"); i rocoto (pubescens) preferiscono l'angolo meno caldo, circa 20 °C.
# --------------------------------------------------------------------------
SPECIES: dict[str, dict[str, Any]] = {
    "annuum": {
        "label": "Capsicum annuum",
        "examples": "jalapeño, cayenna, calabrese, friggitello",
        "germ_days": (6, 20),
        "germ_c": 22.0,
        "ready_days": 55,
        "harvest_days": 70,
    },
    "chinense": {
        "label": "Capsicum chinense",
        "examples": "habanero, scotch bonnet, bhut jolokia, reaper",
        "germ_days": (8, 30),
        "germ_c": 23.0,
        "ready_days": 75,
        "harvest_days": 100,
    },
    "baccatum": {
        "label": "Capsicum baccatum",
        "examples": "aji amarillo, aji limon, lemon drop",
        "germ_days": (7, 21),
        "germ_c": 22.0,
        "ready_days": 65,
        "harvest_days": 90,
    },
    "frutescens": {
        "label": "Capsicum frutescens",
        "examples": "tabasco, malagueta, piri piri",
        "germ_days": (6, 21),
        "germ_c": 23.0,
        "ready_days": 60,
        "harvest_days": 85,
    },
    "pubescens": {
        "label": "Capsicum pubescens",
        "examples": "rocoto, manzano",
        "germ_days": (7, 28),
        "germ_c": 20.0,
        "ready_days": 80,
        "harvest_days": 110,
    },
}
DEFAULT_SPECIES = "annuum"

# --------------------------------------------------------------------------
# Stadi di crescita
# --------------------------------------------------------------------------
STAGES = ["germination", "seedling", "vegetative", "hardening", "outdoor", "fruiting", "done"]
INDOOR_STAGES = {"germination", "seedling", "vegetative", "hardening"}
OUTDOOR_STAGES = {"outdoor", "fruiting"}

# substrate_c None = si usa la temperatura di germinazione della specie.
STAGE_PROFILES: dict[str, dict[str, Any]] = {
    "germination": {
        "heat": True, "substrate_c": None, "air_heat_c": 24.0, "heater_c": 24.0,
        # L'umidità alta (80-99%) serve ai semi e sta SOTTO la pellicola dei bicchierini, non
        # nell'aria della tenda: qui valgono solo limiti larghi e l'umidificatore resta fermo.
        "humidify": False,
        "air_min": 21.0, "air_max": 27.0, "rh_min": 40, "rh_max": 80, "rh_target": 55,
        "vpd_min": 0.4, "vpd_max": 1.5, "light_hours": 0.0, "light_pct": 0, "lamp_cm": "-",
    },
    "seedling": {
        "heat": True, "substrate_c": 24.0, "air_heat_c": 23.0, "heater_c": 23.0,
        "air_min": 21.0, "air_max": 27.0, "rh_min": 55, "rh_max": 75, "rh_target": 65,
        "vpd_min": 0.6, "vpd_max": 0.9, "light_hours": 16.0, "light_pct": 50, "lamp_cm": "40-60",
    },
    "vegetative": {
        "heat": False, "substrate_c": None, "air_heat_c": None, "heater_c": 22.0,
        "air_min": 20.0, "air_max": 28.0, "rh_min": 50, "rh_max": 70, "rh_target": 65,
        "vpd_min": 0.8, "vpd_max": 1.2, "light_hours": 16.0, "light_pct": 80, "lamp_cm": "30-50",
    },
    "hardening": {
        "heat": False, "substrate_c": None, "air_heat_c": None, "heater_c": 19.0,
        "air_min": 18.0, "air_max": 28.0, "rh_min": 45, "rh_max": 70, "rh_target": 55,
        "vpd_min": 0.8, "vpd_max": 1.3, "light_hours": 16.0, "light_pct": 100, "lamp_cm": "30-40",
    },
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "greenhouse": {
        "auto": True,
        "lamp_start": "06:00",
        "light_hours_override": None,
        "substrate_override_c": None,
        "hysteresis_c": 1.0,
        "substrate_hard_max_c": 28.0,
        "air_hard_max_c": 32.0,
        "air_resume_c": 30.0,
        "sensor_stale_min": 30,
        "alert_delay_min": 20,
        "leaf_offset_c": 1.5,
        "lamp_min_power_w": 20.0,
        "mats_min_power_w": 5.0,
        "indoor_soil_low_pct": 30.0,
        "humidifier_auto": True,
        "humidifier_target_pct": 0.0,  # 0 = obiettivo secondo lo stadio
        "humidifier_band_pct": 4.0,
        "humidifier_max_run_min": 30,
        "humidifier_rest_min": 10,
        "heater_auto": True,
        "heater_target_c": 0.0,  # 0 = obiettivo secondo lo stadio
        "heater_hysteresis_c": 2.0,
        "heater_hard_max_c": 30.0,
        "heater_min_cycle_min": 3,
        "heater_stale_min": 10,
        "heater_min_power_w": 20.0,
        # Fotovoltaico: con il surplus la serra si scalda un po' di più (accumulo di calore gratis).
        "solar_boost": True,
        "solar_min_w": 500.0,
        "solar_boost_air_c": 1.5,
        "solar_boost_substrate_c": 1.0,
        "solar_invert": False,  # True se il sensore dà valori negativi quando immette in rete
        "solar_stale_min": 15,
    },
    "fertilizer": {
        "enabled": True,
        "seedling_days": 7,
        "vegetative_days": 7,
        "hardening_days": 7,
        "outdoor_days": 7,
        "fruiting_days": 7,
        "ground_days": 30,
        "seedling_wait_days": 21,  # circa la quarta foglia
        "wait_days": 5,
        "remind_every_days": 3,
    },
    "irrigation": {
        "auto": True,
        "paused": False,
        "times": ["06:30"],
        "minutes": 25,
        "max_run_min": 45,
        "every_days": 1,
        "rain_skip_mm": 3.0,
        "forecast_skip_mm": 3.0,
        "soil_skip_pct": 60.0,
        "soil_force_pct": 25.0,
        "frost_skip_c": 4.0,
        "hot_c": 32.0,
        "hot_time": "19:00",
        "hot_minutes": 10,
    },
    "calendar": {
        "notify_time": "09:00",
        "transplant_min_c": 12.0,
        "transplant_days": 5,
        "hardening_min_c": 10.0,
        "cold_alert_c": 10.0,
    },
    "notifications": {
        "alerts": True,
        "milestones": True,
        "weather": True,
        "irrigation": False,
        "cooldown_h": 6.0,
    },
}


def merge_settings(base: dict[str, Any], override: dict[str, Any] | None) -> dict[str, Any]:
    """Unisce in profondità le impostazioni salvate sopra i valori predefiniti."""
    result = copy.deepcopy(base)
    if not override:
        return result
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge_settings(result[key], value)
        else:
            result[key] = value
    return result


_INVALID = object()


def _valid_hhmm(value: Any) -> bool:
    try:
        parse_hhmm(str(value))
        return True
    except (ValueError, TypeError):
        return False


def _coerce(value: Any, ref: Any) -> Any:
    """Converte `value` nel tipo dell'impostazione di riferimento, o _INVALID."""
    if isinstance(ref, bool):
        return value if isinstance(value, bool) else _INVALID
    if isinstance(ref, list):
        if not isinstance(value, list):
            return _INVALID
        times = [str(v) for v in value if _valid_hhmm(v)]
        return times[:6] if times else _INVALID
    if isinstance(ref, str):
        return str(value) if _valid_hhmm(value) else _INVALID
    if ref is None:
        if value is None:
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return _INVALID
        return number if math.isfinite(number) and 0 <= number <= 40 else _INVALID
    try:
        number = float(value)
    except (TypeError, ValueError):
        return _INVALID
    if not math.isfinite(number) or number < 0:
        return _INVALID
    return int(round(number)) if isinstance(ref, int) else number


def sanitize_settings(partial: dict[str, Any]) -> dict[str, Any]:
    """Tiene solo le impostazioni note, con il tipo giusto (arrivano dal pannello)."""
    clean: dict[str, Any] = {}
    if not isinstance(partial, dict):
        return clean
    for section, values in partial.items():
        defaults = DEFAULT_SETTINGS.get(section)
        if not isinstance(defaults, dict) or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key not in defaults:
                continue
            converted = _coerce(value, defaults[key])
            if converted is not _INVALID:
                clean.setdefault(section, {})[key] = converted
    return clean


# --------------------------------------------------------------------------
# Aria: VPD e allarmi
# --------------------------------------------------------------------------
def svp_kpa(temp_c: float) -> float:
    """Pressione di vapore saturo (kPa), formula di Tetens."""
    return 0.6108 * math.exp(17.27 * temp_c / (temp_c + 237.3))


def vpd_kpa(air_c: float, rh: float, leaf_offset_c: float = 1.5) -> float:
    """Deficit di pressione di vapore (kPa) usando la foglia più fredda dell'aria."""
    rh = max(0.0, min(100.0, rh))
    leaf_c = air_c - leaf_offset_c
    return max(0.0, svp_kpa(leaf_c) - svp_kpa(air_c) * rh / 100.0)


def air_conditions(profile: dict[str, Any], air_c: float | None, rh: float | None) -> list[str]:
    """Chiavi delle condizioni fuori soglia per lo stadio indicato."""
    found: list[str] = []
    if air_c is not None:
        if air_c > profile["air_max"] + 2:
            found.append("air_hot")
        if air_c < profile["air_min"] - 3:
            found.append("air_cold")
    if rh is not None:
        if rh > profile["rh_max"] + 5:
            found.append("rh_high")
        if rh < profile["rh_min"] - 15:
            found.append("rh_low")
    return found


# --------------------------------------------------------------------------
# Orari
# --------------------------------------------------------------------------
def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")[:2]
    return time(int(hours), int(minutes))


def in_light_window(now_t: time, start_t: time, hours: float) -> bool:
    """True se `now_t` cade nella finestra di luce (anche a cavallo di mezzanotte)."""
    if hours <= 0:
        return False
    if hours >= 24:
        return True
    start = start_t.hour * 60 + start_t.minute
    now = now_t.hour * 60 + now_t.minute
    return (now - start) % 1440 < hours * 60


# --------------------------------------------------------------------------
# Piante
# --------------------------------------------------------------------------
def to_date(value: str | date | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def species_info(key: str | None) -> dict[str, Any]:
    return SPECIES.get(key or DEFAULT_SPECIES, SPECIES[DEFAULT_SPECIES])


def stage_profile(stage: str, species_key: str | None = None) -> dict[str, Any] | None:
    """Profilo dello stadio, con la temperatura di germinazione della specie."""
    profile = STAGE_PROFILES.get(stage)
    if profile is None:
        return None
    profile = dict(profile)
    if profile["heat"] and profile["substrate_c"] is None:
        profile["substrate_c"] = species_info(species_key)["germ_c"]
    return profile


GERM_GIVE_UP_DAYS = 30


def _next_season_date(sown: date, month: int, day: int) -> date:
    """La prima data (mese/giorno) che cade almeno 60 giorni dopo la semina."""
    candidate = date(sown.year, month, day)
    if candidate < sown + timedelta(days=60):
        candidate = date(sown.year + 1, month, day)
    return candidate


def milestones(batch: dict[str, Any]) -> list[dict[str, Any]]:
    """Tappe indicative del calendario di un lotto, calcolate dalla semina."""
    sown = to_date(batch.get("sown_on"))
    if sown is None:
        return []
    info = species_info(batch.get("species"))
    gmin = info["germ_days"][0]
    ready = int(info["ready_days"])
    transplanted = to_date(batch.get("transplanted_on"))
    items = [
        {"key": "film_check", "date": sown + timedelta(days=4),
         "stages": ["germination"],
         "label": "Alza la pellicola e spruzza un po' d'acqua: terriccio umido, mai fradicio"},
        {"key": "germ_check", "date": sown + timedelta(days=gmin),
         "stages": ["germination"], "label": "Controlla se spuntano i primi germogli (togli la pellicola a quelli nati)"},
        {"key": "germ_late", "date": sown + timedelta(days=GERM_GIVE_UP_DAYS),
         "stages": ["germination"],
         "label": "30 giorni senza germogli: meglio ripartire da capo con vasetto, terriccio e temperatura nuovi"},
        # Guide Semi Strani su marciume del colletto, tappetino e piantine che filano
        {"key": "neem", "date": sown + timedelta(days=2),
         "stages": ["germination", "seedling"],
         "label": "Contro il marciume del colletto: spruzza olio di neem al 2–4% (o un fungicida "
                  "sistemico). Se un fusto vicino al terriccio diventa molle, togli subito la piantina"},
        {"key": "mat_off", "date": sown + timedelta(days=gmin + 3),
         "stages": ["seedling"],
         "label": "Piantine nate da qualche giorno: togli i bicchierini dal tappetino (o metti 3–4 "
                  "cartoni sotto): col calore continuo sotto la lampada si bruciano"},
        {"key": "leggy", "date": sown + timedelta(days=gmin + 10),
         "stages": ["seedling"],
         "label": "Piantine lunghe e sottili (filano)? Serve più luce: abbassa la lampada. Se sono già "
                  "alte, rincalza o rinvasa lasciando fuori solo 1 cm di fusto"},
        {"key": "repot", "date": sown + timedelta(days=round(ready * 0.55)),
         "stages": ["seedling", "vegetative"], "label": "Rinvaso: togli cotiledoni e foglie gialle (trimming), terriccio nuovo; vasetto 7×7×10 cm, poi 1–2 litri solo se serve"},
        {"key": "harden", "date": sown + timedelta(days=ready - 10),
         "stages": ["vegetative"], "label": "Inizia l'indurimento: 4 giorni di ombra, 4 di sole filtrato, poi sole del mattino"},
        {"key": "transplant", "date": sown + timedelta(days=ready),
         "stages": ["vegetative", "hardening"], "label": "Pronte per il giardino (se le minime lo permettono)"},
    ]
    base = transplanted or (sown + timedelta(days=ready))
    items.append({"key": "harvest", "date": base + timedelta(days=int(info["harvest_days"])),
                  "stages": ["outdoor", "fruiting"], "label": "Primi frutti attesi"})
    # Fine estate e autunno (guida allo svernamento di Semi Strani)
    items.append({
        "key": "iron_potassium", "date": _next_season_date(sown, 8, 1),
        "stages": ["outdoor", "fruiting"],
        "label": "Ferro e potassio (per esempio Sequestrene) ogni 2 settimane fino a fine settembre: "
                 "allungano la vita delle piante in vaso di 2–3 mesi",
    })
    items.append({
        "key": "overwinter", "date": _next_season_date(sown, 10, 15),
        "stages": ["outdoor", "fruiting"],
        "label": "Vuoi tenere le piante per l'anno prossimo? Pota bene, mettile in casa vicino a una "
                 "finestra luminosa, pochissima acqua e niente concime. Sotto 8–10 °C per più giorni muoiono",
    })
    return items


def batch_view(
    batch: dict[str, Any], today: date, fertilizer_cfg: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Il lotto arricchito con i campi calcolati usati dal pannello."""
    view = dict(batch)
    view["fert"] = fertilizer_view(batch, fertilizer_cfg or DEFAULT_SETTINGS["fertilizer"], today)
    view["pot"] = pot_advice(batch)
    sown = to_date(batch.get("sown_on"))
    since = to_date(batch.get("stage_since")) or sown
    view["age_days"] = (today - sown).days if sown else None
    view["stage_days"] = (today - since).days if since else None
    info = species_info(batch.get("species"))
    view["species_label"] = info["label"]
    view["germ_days"] = list(info["germ_days"])
    if batch.get("stage") == "hardening":
        view["hardening"] = hardening_plan(view["stage_days"])
    view["milestones"] = [
        {**m, "date": m["date"].isoformat(), "due": m["date"] <= today}
        for m in milestones(batch)
    ]
    return view


# Sotto questo valore l'impostazione "temperatura aria fissa" si considera spenta (0 = secondo lo stadio).
HEATER_OVERRIDE_MIN_C = 10.0


def tent_demand(batches: list[dict[str, Any]], greenhouse: dict[str, Any]) -> dict[str, Any]:
    """Cosa chiede la serra in base ai lotti al chiuso (il più esigente vince)."""
    active = [b for b in batches if b.get("stage") in INDOOR_STAGES]
    if not active:
        return {"active": False, "heat": False, "substrate_c": None, "air_heat_c": None,
                "heater_c": None, "light_hours": 0.0, "light_pct": 0, "lamp_cm": "-",
                "profile": None, "humid_profile": None, "humidify": False,
                "stage": None, "batches": 0}
    profiles = [(b, stage_profile(b["stage"], b.get("species"))) for b in active]
    profiles = [(b, p) for b, p in profiles if p is not None]
    heating = [p for _, p in profiles if p["heat"]]
    substrate = max((p["substrate_c"] for p in heating), default=None)
    air_heat = max((p["air_heat_c"] for p in heating), default=None)
    heater = max((p["heater_c"] for _, p in profiles if p.get("heater_c") is not None), default=None)
    heater_override = greenhouse.get("heater_target_c")
    if heater_override is not None and float(heater_override) >= HEATER_OVERRIDE_MIN_C:
        heater = float(heater_override)
    light_hours = max(p["light_hours"] for _, p in profiles)
    light_pct = max(p["light_pct"] for _, p in profiles)
    youngest = min(profiles, key=lambda bp: STAGES.index(bp[0]["stage"]))
    # L'umidificatore segue il lotto più giovane che ne ha bisogno (non chi è sotto pellicola).
    humid = [bp for bp in profiles if bp[1].get("humidify", True)]
    humid_profile = (
        min(humid, key=lambda bp: STAGES.index(bp[0]["stage"]))[1] if humid else None
    )
    lamp_cm = youngest[1]["lamp_cm"]
    if greenhouse.get("substrate_override_c") is not None:
        substrate = float(greenhouse["substrate_override_c"])
        air_heat = substrate - 3.0
        heating = [True]
    if greenhouse.get("light_hours_override") is not None:
        light_hours = float(greenhouse["light_hours_override"])
    return {
        "active": True,
        "heat": bool(heating),
        "substrate_c": substrate,
        "air_heat_c": air_heat,
        "heater_c": heater,
        "light_hours": light_hours,
        "light_pct": light_pct,
        "lamp_cm": lamp_cm,
        "profile": youngest[1],
        "humid_profile": humid_profile,
        "humidify": humid_profile is not None,
        "stage": youngest[0]["stage"],
        "batches": len(active),
    }


# --------------------------------------------------------------------------
# Vaso (guida alla scelta del vaso di Semi Strani) e indurimento
# --------------------------------------------------------------------------
# litri del vaso definitivo per specie: (minimo consigliato, massimo, ottimale, minimo assoluto).
# Il minimo assoluto viene dalla guida principale di Semi Strani (chinense e baccatum almeno
# 7-8 L, gli altri almeno 5 L); i valori consigliati dalla guida sulla scelta del vaso.
POT_FINAL_L: dict[str, tuple[int, int, int, int]] = {
    "annuum": (5, 12, 12, 5),
    "frutescens": (10, 15, 12, 5),
    "baccatum": (15, 20, 15, 7),
    "chinense": (12, 20, 15, 7),
    "pubescens": (15, 20, 15, 5),
}

POT_STAGE_TEXT = {
    "germination": "semenzaio o bicchierino forato sul fondo, con terriccio da semina leggero (senza concime)",
    "seedling": "vasetto 7×7×10 cm con terriccio universale, pomice e perlite per il drenaggio",
    "vegetative": "vasetto 7×7×10 cm; passa a un vaso da 1–2 litri solo se la pianta sta stretta e non può ancora uscire",
    "hardening": "vaso da 1–2 litri (più grande è il vaso, meglio regge il sole diretto)",
}


def pot_advice(batch: dict[str, Any]) -> dict[str, Any]:
    """Vaso consigliato per lo stadio e per la specie, e se quello attuale è troppo piccolo o stretto."""
    low, high, best, floor = POT_FINAL_L.get(
        batch.get("species") or DEFAULT_SPECIES, POT_FINAL_L[DEFAULT_SPECIES]
    )
    stage = batch.get("stage") or ""
    in_ground = bool(batch.get("in_ground"))
    try:
        pot_l = float(batch.get("pot_l") or 0) or None
    except (TypeError, ValueError):
        pot_l = None
    if stage in OUTDOOR_STAGES or stage == "done":
        now_text = (
            "in terra, nell'orto o nel giardino" if in_ground
            else f"vaso definitivo da {low} a {high} litri (meglio {best} o più)"
        )
    else:
        now_text = POT_STAGE_TEXT.get(stage, "")
    final_stage = stage in (OUTDOOR_STAGES | {"hardening"})
    checked = bool(pot_l and not in_ground and final_stage)
    return {
        "now": now_text,
        "final_min_l": low,
        "final_max_l": high,
        "final_best_l": best,
        "floor_l": floor,
        "pot_l": pot_l,
        "in_ground": in_ground,
        "too_small": bool(checked and pot_l < floor),
        "tight": bool(checked and floor <= pot_l < low),
    }


def hardening_plan(stage_days: int | None) -> dict[str, Any]:
    """Regola dei 4 giorni: ombra, sole filtrato, sole del mattino, sole pieno."""
    day = max(0, int(stage_days or 0))
    phases = [
        (4, "ombra totale", "Fuori tutto il giorno ma all'ombra (sotto un tavolo, dietro un muro)."),
        (8, "sole filtrato", "Fuori tutto il giorno in sole frastagliato (vicino a una ringhiera, sotto un albero)."),
        (11, "sole del mattino", "Sole diretto solo dalle 9–10 alle 12–13; poi di nuovo all'ombra."),
    ]
    for limit, name, text in phases:
        if day < limit:
            return {"day": day + 1, "phase": name, "text": text + " La sera riportale in casa se scende sotto 18–20 °C.", "done": False}
    return {"day": day + 1, "phase": "sole pieno", "text": "Pronte per il sole pieno dalla mattina alla sera.", "done": True}


# --------------------------------------------------------------------------
# Concimazione (solo promemoria: nessun dosaggio automatico)
# --------------------------------------------------------------------------
# Indicazioni di partenza (guida alla concimazione di Semi Strani e buona pratica):
# in vaso la pianta mangia solo quello che le dai, quindi una dose bassa ogni settimana
# da quando nasce, che sale piano; in terra basta un ammendante ogni tanto.
# La dose vera è sempre quella dell'etichetta del prodotto.
FERT_PLAN: dict[str, dict[str, str]] = {
    "seedling": {
        "days": "seedling_days", "wait": "seedling_wait_days",
        "kind": "fertilizzante bio liquido (per esempio Chili Focus o BioBizz Bio-Grow)",
        "dose": "dalla quarta foglia, 1 ml per litro d'acqua una volta a settimana",
    },
    "vegetative": {
        "days": "vegetative_days", "wait": "wait_days",
        "kind": "fertilizzante bio liquido (per esempio Chili Focus o BioBizz Bio-Grow)",
        "dose": "sali di 1 ml per litro a settimana, fino alla dose in etichetta quando la pianta è adulta; foglie verde molto scuro = troppo, giallino = poco",
    },
    "hardening": {
        "days": "hardening_days", "wait": "wait_days",
        "kind": "fertilizzante bio liquido",
        "dose": "la stessa dose dell'ultima volta",
    },
    "outdoor": {
        "days": "outdoor_days", "wait": "wait_days",
        "kind": "fertilizzante bio liquido",
        "dose": "la dose in etichetta, versata alla base",
    },
    "fruiting": {
        "days": "fruiting_days", "wait": "wait_days",
        "kind": "fertilizzante bio liquido",
        "dose": "la dose in etichetta, versata alla base",
    },
}

FERT_GROUND = {
    "kind": "ammendante organico (stallatico in pellet o NPK 3-3-3) alla base delle piante",
    "dose": "una manciata per pianta, leggermente interrata e poi annaffiata",
}


def fertilizer_status(
    batch: dict[str, Any], cfg: dict[str, Any], today: date
) -> dict[str, Any] | None:
    """Quando concimare un lotto; None se per il suo stadio non serve o è spento."""
    stage = batch.get("stage") or ""
    plan = FERT_PLAN.get(stage)
    if not cfg.get("enabled") or plan is None:
        return None
    in_ground = bool(batch.get("in_ground")) and stage in OUTDOOR_STAGES
    interval = int(cfg.get("ground_days" if in_ground else plan["days"], 0) or 0)
    if interval <= 0:
        return None
    last = to_date(batch.get("fed_on"))
    since = to_date(batch.get("stage_since")) or to_date(batch.get("sown_on")) or today
    earliest = since + timedelta(days=int(cfg.get(plan["wait"], 0) or 0))
    due_on = max(earliest, last + timedelta(days=interval)) if last else earliest
    text = FERT_GROUND if in_ground else plan
    return {
        "interval_days": interval,
        "last": last,
        "next": due_on,
        "due": due_on <= today,
        "overdue_days": max(0, (today - due_on).days),
        "kind": text["kind"],
        "dose": text["dose"],
        "in_ground": in_ground,
    }


def fertilizer_view(batch: dict[str, Any], cfg: dict[str, Any], today: date) -> dict[str, Any]:
    status = fertilizer_status(batch, cfg, today)
    last = to_date(batch.get("fed_on"))
    if status is None:
        return {"applies": False, "last": last.isoformat() if last else None}
    return {
        "applies": True,
        **status,
        "last": last.isoformat() if last else None,
        "next": status["next"].isoformat(),
    }


def fertilizer_should_remind(
    batch: dict[str, Any], status: dict[str, Any] | None, cfg: dict[str, Any], today: date
) -> bool:
    """True se oggi va mandato (o ripetuto) il promemoria di concimazione."""
    if not status or not status["due"]:
        return False
    reminded = to_date(batch.get("fert_reminded"))
    if reminded is None or reminded < status["next"]:
        return True
    return (today - reminded).days >= max(1, int(cfg.get("remind_every_days", 3) or 3))


# --------------------------------------------------------------------------
# Umidificatore
# --------------------------------------------------------------------------
HUMIDIFIER_MIN_OFF_MIN = 2.0


@dataclass
class HumidDecision:
    on: bool
    reason: str
    alert: str | None = None
    start_rest: bool = False


def humidity_band(
    profile: dict[str, Any], target_override_pct: float | None, band_pct: float
) -> tuple[float, float, float]:
    """(obiettivo, soglia di accensione, soglia di spegnimento) in % di umidità."""
    if target_override_pct is not None and 30 <= float(target_override_pct) <= 95:
        target = float(target_override_pct)
    elif profile.get("rh_target") is not None:
        target = float(profile["rh_target"])
    else:
        target = (profile["rh_min"] + profile["rh_max"]) / 2.0
    half = max(0.5, float(band_pct)) / 2.0
    return target, target - half, min(target + half, float(profile["rh_max"]))


def decide_humidifier(
    *,
    want: bool,
    rh: float | None,
    fresh: bool,
    profile: dict[str, Any] | None,
    target_override_pct: float | None,
    band_pct: float,
    currently_on: bool,
    on_minutes: float | None,
    off_minutes: float | None,
    max_run_min: float,
    resting: bool,
) -> HumidDecision:
    """Umidità con isteresi e sicurezze (sensore fermo, troppo umido, funzionamento troppo lungo)."""
    if not want or profile is None:
        return HumidDecision(False, "no_demand")
    if rh is None or not fresh:
        return HumidDecision(False, "sensor_stale", "humidifier_sensor_stale")
    _, low, high = humidity_band(profile, target_override_pct, band_pct)
    if rh >= float(profile["rh_max"]):
        return HumidDecision(False, "too_humid")
    if rh >= high:
        return HumidDecision(False, "satisfied")
    if currently_on and on_minutes is not None and on_minutes >= max_run_min:
        return HumidDecision(False, "max_run", "humidifier_long", True)
    if resting:
        return HumidDecision(False, "resting", "humidifier_long")
    if rh <= low:
        if not currently_on and off_minutes is not None and off_minutes < HUMIDIFIER_MIN_OFF_MIN:
            return HumidDecision(False, "cooldown")
        return HumidDecision(True, "humidifying")
    return HumidDecision(currently_on, "hold")


# --------------------------------------------------------------------------
# Tappetini riscaldanti
# --------------------------------------------------------------------------
@dataclass
class MatsDecision:
    on: bool
    reason: str
    alert: str | None
    locked: bool


def decide_mats(
    *,
    want_heat: bool,
    target_c: float | None,
    value_c: float | None,
    fresh: bool,
    currently_on: bool,
    hysteresis_c: float,
    hard_max_c: float,
    locked: bool,
) -> MatsDecision:
    """Termostato con isteresi e sicurezze.

    `value_c` è la temperatura del substrato (o dell'aria se manca la sonda,
    nel qual caso `target_c` è già quello per l'aria).
    """
    if not want_heat or target_c is None:
        return MatsDecision(False, "no_demand", None, False)
    if value_c is None or not fresh:
        return MatsDecision(False, "sensor_stale", "mats_sensor_stale", locked)
    if value_c >= hard_max_c:
        return MatsDecision(False, "overheat", "mats_overheat", True)
    if locked:
        if value_c <= target_c:
            locked = False
        else:
            return MatsDecision(False, "locked", None, True)
    half = hysteresis_c / 2.0
    if value_c <= target_c - half:
        return MatsDecision(True, "heating", None, False)
    if value_c >= target_c + half:
        return MatsDecision(False, "satisfied", None, False)
    return MatsDecision(currently_on, "hold", None, False)


# --------------------------------------------------------------------------
# Riscaldatore dell'aria
# --------------------------------------------------------------------------
HEATER_ALERTS = {"mats_sensor_stale": "heater_sensor_stale", "mats_overheat": "heater_overheat"}


@dataclass
class HeaterDecision:
    on: bool
    reason: str
    alert: str | None
    locked: bool


def decide_heater(
    *,
    want: bool,
    target_c: float | None,
    air_c: float | None,
    fresh: bool,
    currently_on: bool,
    hysteresis_c: float,
    hard_max_c: float,
    locked: bool,
    since_change_min: float | None,
    min_cycle_min: float,
) -> HeaterDecision:
    """Termostato dell'aria con isteresi, blocco per il troppo caldo e pausa tra le commutazioni.

    Come i tappetini (stesse sicurezze: sensore fermo, limite massimo con blocco fino al
    ritorno sull'obiettivo), più una pausa minima tra accensione e spegnimento per non
    stressare il relè. La pausa non vale mai per le sicurezze.
    """
    base = decide_mats(
        want_heat=want, target_c=target_c, value_c=air_c, fresh=fresh,
        currently_on=currently_on, hysteresis_c=hysteresis_c, hard_max_c=hard_max_c,
        locked=locked,
    )
    alert = HEATER_ALERTS.get(base.alert) if base.alert else None
    if (
        base.reason in ("heating", "satisfied")
        and base.on != currently_on
        and since_change_min is not None
        and since_change_min < min_cycle_min
    ):
        return HeaterDecision(currently_on, "cooldown", alert, base.locked)
    return HeaterDecision(base.on, base.reason, alert, base.locked)


# --------------------------------------------------------------------------
# Lampada
# --------------------------------------------------------------------------
@dataclass
class LampDecision:
    on: bool
    reason: str
    overheat: bool
    alert: str | None


def decide_lamp(
    *,
    now_t: time,
    start_t: time,
    hours: float,
    air_c: float | None,
    air_fresh: bool,
    overheated: bool,
    hard_max_c: float,
    resume_c: float,
) -> LampDecision:
    overheat = overheated
    if air_c is not None and air_fresh:
        if air_c >= hard_max_c:
            overheat = True
        elif air_c <= resume_c:
            overheat = False
    if hours <= 0:
        return LampDecision(False, "no_light", overheat, None)
    if not in_light_window(now_t, start_t, hours):
        return LampDecision(False, "off_hours", overheat, None)
    if overheat:
        return LampDecision(False, "overheat", True, "lamp_overheat")
    return LampDecision(True, "schedule", overheat, None)


# --------------------------------------------------------------------------
# Irrigazione
# --------------------------------------------------------------------------
@dataclass
class IrrigationInputs:
    today: date
    slot: str  # "main" oppure "hot"
    last_wet_date: date | None
    has_outdoor_plants: bool
    paused: bool = False
    rain_24h_mm: float | None = None
    forecast_rain_mm: float | None = None
    soil_pct: float | None = None
    temp_c: float | None = None
    forecast_low_c: float | None = None
    forecast_high_c: float | None = None


@dataclass
class IrrigationDecision:
    run: bool
    minutes: int
    reason: str
    wet_today: bool = False


def decide_irrigation(inp: IrrigationInputs, cfg: dict[str, Any]) -> IrrigationDecision:
    """Decide se aprire la valvola in uno degli orari programmati."""
    cap = int(cfg["max_run_min"])

    def skip(reason: str, wet: bool = False) -> IrrigationDecision:
        return IrrigationDecision(False, 0, reason, wet)

    if not inp.has_outdoor_plants:
        return skip("no_plants")
    if inp.paused:
        return skip("paused")

    rain_now = inp.rain_24h_mm is not None and inp.rain_24h_mm >= cfg["rain_skip_mm"]
    rain_soon = inp.forecast_rain_mm is not None and inp.forecast_rain_mm >= cfg["forecast_skip_mm"]

    if inp.slot == "hot":
        high = inp.forecast_high_c if inp.forecast_high_c is not None else inp.temp_c
        if high is None or high < cfg["hot_c"]:
            return skip("not_hot")
        if rain_now or rain_soon:
            return skip("rain")
        if inp.soil_pct is not None and inp.soil_pct >= cfg["soil_skip_pct"]:
            return skip("soil_wet")
        return IrrigationDecision(True, min(int(cfg["hot_minutes"]), cap), "hot")

    low = inp.forecast_low_c if inp.forecast_low_c is not None else inp.temp_c
    if low is not None and low <= cfg["frost_skip_c"]:
        return skip("frost")
    force = inp.soil_pct is not None and inp.soil_pct <= cfg["soil_force_pct"]
    days_since = None if inp.last_wet_date is None else (inp.today - inp.last_wet_date).days
    due = days_since is None or days_since >= int(cfg["every_days"])
    if not due and not force:
        return skip("not_due")
    if inp.soil_pct is not None and inp.soil_pct >= cfg["soil_skip_pct"] and not force:
        return skip("soil_wet")
    if rain_now and not force:
        return skip("rain", wet=True)
    if rain_soon and not force:
        return skip("rain_forecast")
    return IrrigationDecision(True, min(int(cfg["minutes"]), cap), "forced" if force and not due else "scheduled")


def next_slot(now: datetime, cfg: dict[str, Any], hot_possible: bool = False) -> datetime | None:
    """Prossimo orario di irrigazione programmato (solo per mostrarlo nel pannello)."""
    times = list(cfg.get("times", []))
    if hot_possible and cfg.get("hot_time"):
        times.append(cfg["hot_time"])
    best: datetime | None = None
    for raw in times:
        t = parse_hhmm(raw)
        candidate = now.replace(hour=t.hour, minute=t.minute, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        if best is None or candidate < best:
            best = candidate
    return best


# --------------------------------------------------------------------------
# Trapianto
# --------------------------------------------------------------------------
def weather_gate(lows: list[float], min_c: float, days: int) -> bool:
    """True se le minime dei prossimi `days` giorni restano tutte >= `min_c`."""
    window = lows[:days]
    return len(window) >= days and all(low >= min_c for low in window)


# --------------------------------------------------------------------------
# Semina: ammollo in camomilla e vaschette di bicchierini
# --------------------------------------------------------------------------
SOAK_MIN_H = 48  # guida Semi Strani: ammollo da 48 a 72 ore
SOAK_MAX_H = 72
TRAY_MAX_ROWS = 12
TRAY_MAX_COLS = 16
TRAY_MAX_COUNT = 8
CELL_STATES = ("sown", "germinated", "lost")
ROW_LETTERS = "ABCDEFGHIJKL"


def cell_key(row: int, col: int) -> str:
    return f"{int(row)}:{int(col)}"


def parse_cell_key(key: str) -> tuple[int, int]:
    row, col = str(key).split(":")
    return int(row), int(col)


def cell_label(row: int, col: int) -> str:
    """Nome breve di un bicchierino: lettera della fila e numero della colonna (es. B3)."""
    letter = ROW_LETTERS[row] if 0 <= row < len(ROW_LETTERS) else "?"
    return f"{letter}{col + 1}"


def clamp_int(value: Any, low: int, high: int, default: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def clean_row_counts(value: Any) -> list[int]:
    """Bicchierini per ogni fila (come le mensole di uno scaffale): 1-16 per fila, al massimo 12 file."""
    if not isinstance(value, (list, tuple)):
        return []
    return [clamp_int(v, 1, TRAY_MAX_COLS, 4) for v in value[:TRAY_MAX_ROWS]]


def tray_row_counts(tray: dict[str, Any]) -> list[int]:
    """Bicchierini per fila di una vaschetta; le vecchie vaschette righe × colonne si convertono qui."""
    counts = clean_row_counts(tray.get("row_counts"))
    if counts:
        return counts
    rows = clamp_int(tray.get("rows"), 1, TRAY_MAX_ROWS, 4)
    cols = clamp_int(tray.get("cols"), 1, TRAY_MAX_COLS, 4)
    return [cols] * rows


def cells_outside(row_counts: list[int], keys: Any) -> list[str]:
    """Nomi dei bicchierini (es. C4) che non esistono più con queste file."""
    out: list[str] = []
    for key in keys:
        row, col = parse_cell_key(key)
        if row >= len(row_counts) or col >= row_counts[row]:
            out.append(cell_label(row, col))
    return sorted(out)


def soak_view(soak: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Ammollo con le ore trascorse e la fase: in ammollo, pronto (48-72 h) o troppo lungo."""
    start = datetime.fromisoformat(str(soak["started_at"]))
    if start.tzinfo is None and now.tzinfo is not None:
        start = start.replace(tzinfo=now.tzinfo)
    hours = max(0.0, (now - start).total_seconds() / 3600)
    if soak.get("status") != "soaking":
        phase = soak.get("status", "sown")
    elif hours < SOAK_MIN_H:
        phase = "soaking"
    elif hours <= SOAK_MAX_H:
        phase = "ready"
    else:
        phase = "late"
    return {
        **soak,
        "hours": round(hours, 1),
        "phase": phase,
        "progress_pct": min(100, round(hours / SOAK_MAX_H * 100)),
        "ready_at": (start + timedelta(hours=SOAK_MIN_H)).isoformat(timespec="minutes"),
        "late_at": (start + timedelta(hours=SOAK_MAX_H)).isoformat(timespec="minutes"),
    }


def clean_cells(row_counts: list[int], occupied: set[str], cells: Any) -> list[str]:
    """Controlla i bicchierini scelti per una semina: esistono, sono liberi, niente doppioni."""
    keys: list[str] = []
    for item in cells or []:
        try:
            row, col = int(item[0]), int(item[1])
        except (TypeError, ValueError, IndexError, KeyError):
            raise ValueError("Bicchierino non valido") from None
        if not (0 <= row < len(row_counts) and 0 <= col < row_counts[row]):
            raise ValueError(f"Il bicchierino {cell_label(row, col)} non esiste in questa vaschetta")
        key = cell_key(row, col)
        if key in occupied:
            raise ValueError(f"Il bicchierino {cell_label(row, col)} è già occupato")
        if key not in keys:
            keys.append(key)
    return keys


# --------------------------------------------------------------------------
# Fotovoltaico: più calore quando c'è surplus
# --------------------------------------------------------------------------
SOLAR_OFF_RATIO = 0.6  # il boost si spegne quando il surplus scende sotto il 60% della soglia


def solar_surplus(value_w: float | None, fresh: bool, invert: bool) -> float | None:
    """Surplus in watt (positivo = energia in eccesso); None se il sensore manca o è fermo."""
    if value_w is None or not fresh:
        return None
    return -float(value_w) if invert else float(value_w)


def solar_active(surplus_w: float | None, min_w: float, currently_active: bool) -> bool:
    """Isteresi sul surplus: si accende sopra la soglia, si spegne sotto il 60% della soglia."""
    if surplus_w is None or surplus_w <= 0:
        return False
    threshold = float(min_w) * (SOLAR_OFF_RATIO if currently_active else 1.0)
    return surplus_w >= threshold


def apply_solar_boost(
    demand: dict[str, Any], greenhouse: dict[str, Any], active: bool
) -> dict[str, Any]:
    """Alza gli obiettivi di temperatura quando c'è surplus, senza mai toccare i limiti di sicurezza.

    Il boost non supera il limite massimo (meno l'isteresi) né il massimo dell'aria dello stadio.
    """
    out = dict(demand)
    out["solar_boost"] = False
    if not active or not demand.get("active"):
        return out
    air_boost = float(greenhouse.get("solar_boost_air_c") or 0)
    sub_boost = float(greenhouse.get("solar_boost_substrate_c") or 0)
    profile = demand.get("profile") or {}
    air_cap = min(
        float(greenhouse["heater_hard_max_c"]) - float(greenhouse["heater_hysteresis_c"]),
        float(profile.get("air_max", 99.0)) - 1.0,
    )
    sub_cap = (
        float(greenhouse["substrate_hard_max_c"]) - float(greenhouse["hysteresis_c"]) - 0.5
    )
    changed = False
    for key, boost, cap in (
        ("substrate_c", sub_boost, sub_cap),
        ("air_heat_c", air_boost, air_cap),
        ("heater_c", air_boost, air_cap),
    ):
        target = demand.get(key)
        if target is None or boost <= 0:
            continue
        boosted = round(max(float(target), min(float(target) + boost, cap)), 1)
        if boosted > float(target):
            out[key] = boosted
            changed = True
    out["solar_boost"] = changed
    return out


# --------------------------------------------------------------------------
# Storico della serra (campioni ogni 5 minuti, grafici a 24 ore e 7 giorni)
# --------------------------------------------------------------------------
SERIES_STEP_S = 300
SERIES_KEEP_DAYS = 8
SERIES_FLAGS = {"lamp": 1, "mats": 2, "humid": 4, "heater": 8}
SERIES_VALUES = ("a", "h", "s", "v", "o", "w")  # aria, umidità, substrato, VPD, esterna, surplus


def _num_or_none(value: Any, digits: int = 1) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(number, digits) if math.isfinite(number) else None


def series_point(
    ts: float, values: dict[str, Any], flags: dict[str, bool | None]
) -> dict[str, Any]:
    """Un campione: istante, misure (None se non valide) e maschera dei carichi accesi."""
    point: dict[str, Any] = {"t": int(ts)}
    for key in SERIES_VALUES:
        point[key] = _num_or_none(values.get(key), 2 if key == "v" else 1)
    point["f"] = sum(bit for key, bit in SERIES_FLAGS.items() if flags.get(key))
    return point


def series_prune(points: list[dict[str, Any]], now_ts: float, keep_days: int = SERIES_KEEP_DAYS) -> list[dict[str, Any]]:
    limit = int(now_ts) - keep_days * 86400
    return [p for p in points if isinstance(p, dict) and isinstance(p.get("t"), int) and p["t"] >= limit]


def series_view(
    points: list[dict[str, Any]], now_ts: float, hours: float, max_points: int = 240
) -> dict[str, Any]:
    """Serie ridotta a una media per fascia di tempo, pronta da disegnare."""
    hours = max(1.0, min(float(hours), SERIES_KEEP_DAYS * 24))
    span = int(hours * 3600)
    step = max(SERIES_STEP_S, int(math.ceil(span / max_points / SERIES_STEP_S)) * SERIES_STEP_S)
    since = int(now_ts) - span
    n = span // step + 1
    sums = {k: [0.0] * n for k in SERIES_VALUES}
    counts = {k: [0] * n for k in SERIES_VALUES}
    flag_on = {k: [0] * n for k in SERIES_FLAGS}
    total = [0] * n
    extremes: dict[str, list[float]] = {}
    for p in points:
        t = p.get("t")
        if not isinstance(t, int) or t < since or t > int(now_ts) + step:
            continue
        i = min(n - 1, (t - since) // step)
        total[i] += 1
        mask = int(p.get("f") or 0)
        for name, bit in SERIES_FLAGS.items():
            if mask & bit:
                flag_on[name][i] += 1
        for key in SERIES_VALUES:
            value = p.get(key)
            if value is None:
                continue
            sums[key][i] += value
            counts[key][i] += 1
            lo_hi = extremes.setdefault(key, [value, value])
            lo_hi[0] = min(lo_hi[0], value)
            lo_hi[1] = max(lo_hi[1], value)
    out: dict[str, Any] = {"since": since, "step": step, "hours": hours, "n": n}
    for key in SERIES_VALUES:
        digits = 2 if key == "v" else 1
        out[key] = [
            round(sums[key][i] / counts[key][i], digits) if counts[key][i] else None for i in range(n)
        ]
    out["flags"] = {
        name: [round(flag_on[name][i] / total[i], 2) if total[i] else None for i in range(n)]
        for name in SERIES_FLAGS
    }
    out["range"] = {k: [round(v[0], 2), round(v[1], 2)] for k, v in extremes.items()}
    return out


# --------------------------------------------------------------------------
# Raccolto e rese
# --------------------------------------------------------------------------
HARVEST_MAX_COUNT = 5000
HARVEST_MAX_GRAMS = 50000.0


def clean_harvest(
    payload: dict[str, Any], today: date, batches: list[dict[str, Any]]
) -> dict[str, Any]:
    """Valida un raccolto arrivato dal pannello; solleva ValueError con un testo leggibile."""
    batch = next((b for b in batches if b.get("id") == payload.get("batch_id")), None)
    name = str(payload.get("name") or "").strip()[:60]
    species = payload.get("species") if payload.get("species") in SPECIES else None
    if batch is not None:
        name = str(batch.get("name") or name)[:60]
        species = batch.get("species") if batch.get("species") in SPECIES else species
    if not name:
        raise ValueError("Scegli le piante o scrivi la varietà")
    try:
        count = int(float(payload.get("count") or 0))
    except (TypeError, ValueError):
        raise ValueError("Il numero di peperoncini non è valido") from None
    try:
        grams = float(payload.get("grams") or 0)
    except (TypeError, ValueError):
        raise ValueError("Il peso non è valido") from None
    if not math.isfinite(grams) or count < 0 or grams < 0:
        raise ValueError("Numero e peso non possono essere negativi")
    if count > HARVEST_MAX_COUNT or grams > HARVEST_MAX_GRAMS:
        raise ValueError("Numero o peso troppo grandi")
    if count == 0 and grams == 0:
        raise ValueError("Scrivi quanti peperoncini o quanto pesano")
    day = to_date(payload.get("date")) or today
    if day > today:
        raise ValueError("Il raccolto non può essere nel futuro")
    return {
        "batch_id": batch.get("id") if batch else None,
        "name": name,
        "species": species or DEFAULT_SPECIES,
        "date": day.isoformat(),
        "count": count,
        "grams": round(grams, 1),
        "note": str(payload.get("note") or "").strip()[:200],
    }


def harvest_stats(
    harvests: list[dict[str, Any]], batches: list[dict[str, Any]]
) -> dict[str, Any]:
    """Totali e resa per varietà (si raggruppa per nome, senza badare alle maiuscole)."""
    plants: dict[str, int] = {}
    for b in batches:
        key = str(b.get("name") or "").strip().lower()
        if key:
            plants[key] = plants.get(key, 0) + int(b.get("qty") or 0)
    groups: dict[str, dict[str, Any]] = {}
    for h in harvests:
        key = str(h.get("name") or "").strip().lower()
        g = groups.setdefault(key, {
            "name": h.get("name"), "species": h.get("species"), "harvests": 0,
            "count": 0, "grams": 0.0, "last": None,
        })
        g["harvests"] += 1
        g["count"] += int(h.get("count") or 0)
        g["grams"] += float(h.get("grams") or 0)
        if g["last"] is None or str(h.get("date")) > g["last"]:
            g["last"] = h.get("date")
    varieties = []
    for key, g in groups.items():
        n_plants = plants.get(key, 0)
        varieties.append({
            **g,
            "species_label": species_info(g["species"])["label"],
            "grams": round(g["grams"], 1),
            "plants": n_plants,
            "grams_per_plant": round(g["grams"] / n_plants, 1) if n_plants and g["grams"] else None,
            "count_per_plant": round(g["count"] / n_plants, 1) if n_plants and g["count"] else None,
        })
    varieties.sort(key=lambda v: (v["grams"], v["count"]), reverse=True)
    ordered = sorted(harvests, key=lambda h: (str(h.get("date")), str(h.get("id"))), reverse=True)
    return {
        "total_count": sum(int(h.get("count") or 0) for h in harvests),
        "total_grams": round(sum(float(h.get("grams") or 0) for h in harvests), 1),
        "entries": len(harvests),
        "varieties": varieties,
        "recent": ordered[:15],
    }


# --------------------------------------------------------------------------
# Archivio semi
# --------------------------------------------------------------------------
SEED_FRESH_YEARS = 2   # fino a 2 anni i semi germinano come nuovi
SEED_OK_YEARS = 4      # fino a 4 anni vanno ancora bene, con qualche seme in più
SEED_LOW_QTY = 5
SEED_MAX_QTY = 100000
SHU_MAX = 5_000_000    # oltre i 3,2 milioni dei peperoncini più forti al mondo non ha senso


def parse_shu(raw: Any) -> int | None:
    """Gli SHU (unità Scoville) scritti dall'utente: vuoto = non indicato.

    Accetta anche i punti come separatore delle migliaia ("30.000") e la virgola decimale.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("Gli SHU non sono validi")
    if isinstance(raw, (int, float)):
        value = float(raw)
    else:
        text = str(raw).strip().lower().replace("shu", "").replace(" ", "").replace("'", "")
        if not text:
            return None
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
            text = text.replace(".", "")
        try:
            value = float(text.replace(",", "."))
        except ValueError:
            raise ValueError("Gli SHU non sono validi") from None
    if math.isnan(value) or value < 0 or value > SHU_MAX:
        raise ValueError(f"Gli SHU devono essere tra 0 e {SHU_MAX:,}".replace(",", "."))
    return int(round(value))


def shu_text(shu_min: int | None, shu_max: int | None) -> str:
    """Es. «30.000–50.000 SHU» o «2.200.000 SHU»; vuoto se non indicati."""
    if shu_min is None and shu_max is None:
        return ""

    def fmt(n: int) -> str:
        return f"{n:,}".replace(",", ".")

    if shu_min is None:
        return f"{fmt(shu_max)} SHU"
    if shu_max is None or shu_max == shu_min:
        return f"{fmt(shu_min)} SHU"
    return f"{fmt(shu_min)}–{fmt(shu_max)} SHU"


def clean_seed_pack(payload: dict[str, Any], today: date) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()[:60]
    if not name:
        raise ValueError("Scrivi il nome della varietà")
    species = payload.get("species") if payload.get("species") in SPECIES else DEFAULT_SPECIES
    try:
        year = int(float(payload.get("year") or today.year))
    except (TypeError, ValueError):
        raise ValueError("L'anno non è valido") from None
    if year < 1990 or year > today.year:
        raise ValueError("L'anno dei semi non è valido")
    try:
        qty = int(float(payload.get("qty") if payload.get("qty") not in (None, "") else 0))
    except (TypeError, ValueError):
        raise ValueError("La quantità non è valida") from None
    if qty < 0 or qty > SEED_MAX_QTY:
        raise ValueError("La quantità non è valida")
    shu_min = parse_shu(payload.get("shu_min"))
    shu_max = parse_shu(payload.get("shu_max"))
    if shu_min is None and shu_max is not None:
        shu_min, shu_max = shu_max, None      # un solo valore: lo tengo come minimo
    if shu_min is not None and shu_max is not None:
        if shu_max < shu_min:
            raise ValueError("Gli SHU massimi non possono essere meno dei minimi")
        if shu_max == shu_min:
            shu_max = None
    return {
        "name": name, "species": species, "year": year, "qty": qty,
        "source": str(payload.get("source") or "").strip()[:60],
        "shu_min": shu_min, "shu_max": shu_max,
        "note": str(payload.get("note") or "").strip()[:200],
    }


def seed_view(pack: dict[str, Any], today: date) -> dict[str, Any]:
    """La bustina con età e affidabilità dei semi."""
    view = dict(pack)
    age = max(0, today.year - int(pack.get("year") or today.year))
    if age <= SEED_FRESH_YEARS:
        status, text = "fresh", "Semi freschi"
    elif age <= SEED_OK_YEARS:
        status, text = "ok", "Ancora buoni: semina qualche seme in più"
    else:
        status, text = "old", "Vecchi: fai prima una prova di germinazione"
    qty = int(pack.get("qty") or 0)
    view.update({
        "age_years": age, "status": status, "status_text": text,
        "low": qty <= SEED_LOW_QTY, "empty": qty <= 0,
        "species_label": species_info(pack.get("species"))["label"],
        "shu_min": pack.get("shu_min"), "shu_max": pack.get("shu_max"),
        "shu_text": shu_text(pack.get("shu_min"), pack.get("shu_max")),
    })
    return view


# --------------------------------------------------------------------------
# Foto delle piante
# --------------------------------------------------------------------------
PHOTO_MAX_BYTES = 1_500_000
THUMB_MAX_BYTES = 120_000


def decode_jpeg(data_b64: Any, max_bytes: int) -> bytes:
    """Decodifica una foto JPEG in base64 (il pannello la ricomprime sempre in JPEG)."""
    import base64
    import binascii

    if not isinstance(data_b64, str) or not data_b64:
        raise ValueError("Foto mancante")
    try:
        data = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("La foto non è leggibile") from None
    if len(data) > max_bytes:
        raise ValueError("La foto è troppo grande")
    if not data.startswith(b"\xff\xd8\xff"):
        raise ValueError("La foto deve essere in formato JPEG")
    return data
