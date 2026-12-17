"""Test della logica pura (non richiedono Home Assistant)."""
from __future__ import annotations

import importlib.util
from datetime import date, datetime, time
from pathlib import Path

_PATH = Path(__file__).parent.parent / "custom_components" / "pepper_farm" / "logic.py"
_SPEC = importlib.util.spec_from_file_location("pepper_logic", _PATH)
logic = importlib.util.module_from_spec(_SPEC)
import sys  # noqa: E402

sys.modules["pepper_logic"] = logic
_SPEC.loader.exec_module(logic)  # type: ignore[union-attr]

S = logic.DEFAULT_SETTINGS


def batch(stage="germination", species="chinense", sown="2026-01-10", **extra):
    return {"id": "a", "name": "Test", "species": species, "qty": 4, "sown_on": sown,
            "stage": stage, "stage_since": sown, **extra}


# ---- VPD -------------------------------------------------------------------
def test_vpd_known_value():
    # 25 °C, 60 % UR, foglia = aria: VPD ~1.27 kPa
    assert abs(logic.vpd_kpa(25, 60, leaf_offset_c=0) - 1.27) < 0.03


def test_vpd_leaf_offset_lowers_vpd():
    assert logic.vpd_kpa(25, 60, 1.5) < logic.vpd_kpa(25, 60, 0)


def test_vpd_saturated_air_is_not_negative():
    assert logic.vpd_kpa(20, 100, 0) == 0
    assert logic.vpd_kpa(20, 100, 1.5) == 0


# ---- finestra luce -----------------------------------------------------------
def test_light_window_simple_and_wrap():
    assert logic.in_light_window(time(7, 0), time(6, 0), 16)
    assert not logic.in_light_window(time(23, 0), time(6, 0), 16)
    # a cavallo di mezzanotte: 18:00 + 16 h -> fino alle 10:00
    assert logic.in_light_window(time(2, 0), time(18, 0), 16)
    assert not logic.in_light_window(time(12, 0), time(18, 0), 16)


def test_light_window_edges():
    assert not logic.in_light_window(time(12, 0), time(6, 0), 0)
    assert logic.in_light_window(time(3, 0), time(6, 0), 24)
    assert not logic.in_light_window(time(22, 0), time(6, 0), 16)  # esattamente alla fine
    assert logic.in_light_window(time(21, 59), time(6, 0), 16)


# ---- tappetini ---------------------------------------------------------------
def mats(value, on=False, locked=False, fresh=True, want=True, target=28.0):
    return logic.decide_mats(
        want_heat=want, target_c=target, value_c=value, fresh=fresh, currently_on=on,
        hysteresis_c=1.0, hard_max_c=33.0, locked=locked,
    )


def test_mats_turn_on_below_and_off_above_band():
    assert mats(27.0).on is True
    assert mats(29.0, on=True).on is False


def test_mats_hold_inside_band():
    assert mats(28.2, on=True).on is True
    assert mats(28.2, on=False).on is False
    assert mats(28.2, on=True).reason == "hold"


def test_mats_off_without_demand():
    d = mats(10.0, want=False)
    assert d.on is False and d.reason == "no_demand" and d.alert is None


def test_mats_failsafe_on_stale_or_missing_sensor():
    assert mats(None).on is False and mats(None).alert == "mats_sensor_stale"
    d = mats(20.0, fresh=False, on=True)
    assert d.on is False and d.alert == "mats_sensor_stale"


def test_mats_overheat_latches_until_back_to_target():
    d = mats(33.5, on=True)
    assert d.on is False and d.locked is True and d.alert == "mats_overheat"
    d = mats(31.0, locked=True)
    assert d.on is False and d.locked is True and d.alert is None
    d = mats(27.5, locked=True)
    assert d.on is True and d.locked is False


# ---- riscaldatore dell'aria ----------------------------------------------------
def heater(air, on=False, locked=False, fresh=True, want=True, target=23.0, since=None, cycle=3.0):
    return logic.decide_heater(
        want=want, target_c=target, air_c=air, fresh=fresh, currently_on=on,
        hysteresis_c=2.0, hard_max_c=30.0, locked=locked,
        since_change_min=since, min_cycle_min=cycle,
    )


def test_heater_turns_on_below_and_off_above_band():
    assert heater(21.5).on is True and heater(21.5).reason == "heating"
    assert heater(24.5, on=True).on is False and heater(24.5, on=True).reason == "satisfied"
    d = heater(23.0, on=True)
    assert d.on is True and d.reason == "hold"
    assert heater(23.0, on=False).on is False


def test_heater_off_without_demand():
    d = heater(10.0, want=False)
    assert d.on is False and d.reason == "no_demand" and d.alert is None
    assert heater(10.0, target=None).on is False


def test_heater_failsafe_on_stale_or_missing_sensor():
    d = heater(None, on=True)
    assert d.on is False and d.alert == "heater_sensor_stale"
    d = heater(15.0, fresh=False, on=True)
    assert d.on is False and d.alert == "heater_sensor_stale"


def test_heater_overheat_latches_until_back_to_target():
    d = heater(31.0, on=True)
    assert d.on is False and d.locked is True and d.alert == "heater_overheat"
    d = heater(27.0, locked=True)
    assert d.on is False and d.locked is True and d.reason == "locked"
    d = heater(21.5, locked=True)
    assert d.on is True and d.locked is False


def test_heater_pause_between_switches_never_delays_safeties():
    d = heater(24.5, on=True, since=1.0)
    assert d.on is True and d.reason == "cooldown"
    d = heater(21.5, on=False, since=1.0)
    assert d.on is False and d.reason == "cooldown"
    assert heater(24.5, on=True, since=5.0).on is False
    assert heater(21.5, on=False, since=5.0).on is True
    # le sicurezze non aspettano
    assert heater(31.0, on=True, since=0.5).on is False
    assert heater(None, on=True, since=0.5).on is False
    assert heater(27.0, on=True, locked=True, since=0.5).on is False
    assert heater(10.0, on=True, want=False, since=0.5).on is False


def test_tent_demand_asks_for_air_heat_by_stage_and_override():
    def demand(*stages, **over):
        batches = [{"stage": s, "species": "annuum"} for s in stages]
        return logic.tent_demand(batches, {**S["greenhouse"], **over})

    assert demand("germination")["heater_c"] == 24.0
    assert demand("seedling")["heater_c"] == 23.0
    assert demand("vegetative")["heater_c"] == 22.0
    assert demand("hardening")["heater_c"] == 19.0
    assert demand("vegetative", "germination")["heater_c"] == 24.0  # il più esigente vince
    assert demand("vegetative", heater_target_c=26.0)["heater_c"] == 26.0
    assert demand("vegetative", heater_target_c=5.0)["heater_c"] == 22.0  # sotto 10 = secondo lo stadio
    assert demand("outdoor")["heater_c"] is None and demand("outdoor")["active"] is False


def test_germination_does_not_humidify_the_tent_but_other_stages_do():
    def demand(*stages):
        return logic.tent_demand([{"stage": st, "species": "annuum"} for st in stages], S["greenhouse"])

    d = demand("germination")
    assert d["active"] and d["humidify"] is False and d["humid_profile"] is None
    d = demand("seedling")
    assert d["humidify"] is True and d["humid_profile"]["rh_target"] == 65
    # bicchierini sotto pellicola + piantine: l'umidificatore segue le piantine
    d = demand("germination", "seedling")
    assert d["stage"] == "germination" and d["humid_profile"]["rh_target"] == 65
    assert demand("outdoor")["humid_profile"] is None


def test_heater_settings_are_validated():
    clean = logic.sanitize_settings({"greenhouse": {
        "heater_target_c": "26", "heater_auto": "sì", "heater_min_cycle_min": 4.4,
        "heater_hard_max_c": "caldo", "heater_unknown": 1,
    }})
    assert clean == {"greenhouse": {"heater_target_c": 26.0, "heater_min_cycle_min": 4}}


# ---- lampada -----------------------------------------------------------------
def lamp(now, air=None, overheated=False, hours=16.0, fresh=True):
    return logic.decide_lamp(
        now_t=now, start_t=time(6, 0), hours=hours, air_c=air, air_fresh=fresh,
        overheated=overheated, hard_max_c=32.0, resume_c=30.0,
    )


def test_lamp_follows_schedule():
    assert lamp(time(10, 0)).on is True
    assert lamp(time(23, 0)).on is False
    assert lamp(time(10, 0), hours=0).on is False


def test_lamp_overheat_cut_and_hysteresis():
    d = lamp(time(10, 0), air=32.5)
    assert d.on is False and d.overheat is True and d.alert == "lamp_overheat"
    d = lamp(time(10, 0), air=31.0, overheated=True)
    assert d.on is False and d.overheat is True
    d = lamp(time(10, 0), air=29.5, overheated=True)
    assert d.on is True and d.overheat is False


def test_lamp_ignores_stale_air_sensor_for_unlatching():
    d = lamp(time(10, 0), air=20.0, overheated=True, fresh=False)
    assert d.on is False and d.overheat is True


# ---- domanda della serra -------------------------------------------------------
def test_tent_demand_no_batches():
    d = logic.tent_demand([], S["greenhouse"])
    assert d["active"] is False and d["heat"] is False and d["light_hours"] == 0


def test_tent_demand_germination_uses_species_temperature():
    d = logic.tent_demand([batch("germination", "chinense")], S["greenhouse"])
    # guida di Semi Strani: 22-24 °C costanti, da 28 °C i semi si rovinano
    assert d["heat"] and d["substrate_c"] == 23.0 and d["light_hours"] == 0
    for species, expected in {"annuum": 22.0, "baccatum": 22.0, "frutescens": 23.0, "pubescens": 20.0}.items():
        d = logic.tent_demand([batch("germination", species)], S["greenhouse"])
        assert d["substrate_c"] == expected, species
        assert expected < S["greenhouse"]["substrate_hard_max_c"] <= 28.0


def test_tent_demand_most_demanding_wins():
    d = logic.tent_demand(
        [batch("germination", "chinense"), batch("vegetative", "annuum")], S["greenhouse"])
    assert d["substrate_c"] == 23.0 and d["light_hours"] == 16.0
    assert d["stage"] == "germination"


def test_tent_demand_vegetative_has_no_heat_and_outdoor_ignored():
    d = logic.tent_demand([batch("vegetative"), batch("outdoor")], S["greenhouse"])
    assert d["heat"] is False and d["batches"] == 1
    assert logic.tent_demand([batch("outdoor")], S["greenhouse"])["active"] is False


def test_tent_demand_overrides():
    gh = {**S["greenhouse"], "substrate_override_c": 26.0, "light_hours_override": 12}
    d = logic.tent_demand([batch("vegetative")], gh)
    assert d["heat"] and d["substrate_c"] == 26.0 and d["light_hours"] == 12.0


# ---- allarmi aria --------------------------------------------------------------
def test_air_conditions():
    veg = logic.stage_profile("vegetative")
    assert logic.air_conditions(veg, 31, 60) == ["air_hot"]
    assert logic.air_conditions(veg, 15, 80) == ["air_cold", "rh_high"]
    assert logic.air_conditions(veg, 24, 60) == []
    germ = logic.stage_profile("germination", "annuum")
    # in germinazione l'umidità alta sta sotto la pellicola dei bicchierini, non nell'aria della tenda
    assert logic.air_conditions(germ, 26, 60) == []
    assert logic.air_conditions(germ, 26, 38) == []  # aria più secca: va bene, i semi sono coperti
    assert logic.air_conditions(germ, 26, 92) == ["rh_high"]  # tenda satura: rischio muffa
    assert logic.air_conditions(veg, None, None) == []


# ---- irrigazione ----------------------------------------------------------------
IRR = S["irrigation"]


def irr(**kw):
    base = dict(today=date(2026, 5, 10), slot="main", last_wet_date=date(2026, 5, 9),
                has_outdoor_plants=True)
    base.update(kw)
    return logic.decide_irrigation(logic.IrrigationInputs(**base), IRR)


def test_irrigation_basic_run_and_cap():
    d = irr()
    assert d.run and d.minutes == 25 and d.reason == "scheduled"
    capped = logic.decide_irrigation(
        logic.IrrigationInputs(today=date(2026, 5, 10), slot="main", last_wet_date=None,
                               has_outdoor_plants=True),
        {**IRR, "minutes": 90})
    assert capped.minutes == 45


def test_irrigation_skips():
    assert irr(has_outdoor_plants=False).reason == "no_plants"
    assert irr(paused=True).reason == "paused"
    assert irr(last_wet_date=date(2026, 5, 10)).reason == "not_due"
    assert irr(rain_24h_mm=5).reason == "rain" and irr(rain_24h_mm=5).wet_today
    assert irr(forecast_rain_mm=6).reason == "rain_forecast"
    assert irr(soil_pct=70).reason == "soil_wet"
    assert irr(forecast_low_c=2).reason == "frost"


def test_irrigation_interval_and_force():
    assert irr(last_wet_date=date(2026, 5, 8)).run
    cfg = {**IRR, "every_days": 3}
    inp = logic.IrrigationInputs(today=date(2026, 5, 10), slot="main",
                                 last_wet_date=date(2026, 5, 9), has_outdoor_plants=True)
    assert logic.decide_irrigation(inp, cfg).reason == "not_due"
    inp.soil_pct = 20
    d = logic.decide_irrigation(inp, cfg)
    assert d.run and d.reason == "forced"


def test_irrigation_force_beats_rain_forecast_but_not_frost():
    assert irr(soil_pct=20, forecast_rain_mm=8).run
    assert irr(soil_pct=20, forecast_low_c=1).reason == "frost"


def test_irrigation_hot_slot():
    assert irr(slot="hot", forecast_high_c=34).run
    assert irr(slot="hot", forecast_high_c=34).minutes == 10
    assert irr(slot="hot", forecast_high_c=28).reason == "not_hot"
    assert irr(slot="hot", forecast_high_c=34, rain_24h_mm=6).reason == "rain"
    assert irr(slot="hot", temp_c=35).run  # senza previsione si usa la temperatura attuale


def test_next_slot():
    now = datetime(2026, 5, 10, 7, 0)
    nxt = logic.next_slot(now, IRR)
    assert nxt == datetime(2026, 5, 11, 6, 30)
    nxt = logic.next_slot(now, IRR, hot_possible=True)
    assert nxt == datetime(2026, 5, 10, 19, 0)


# ---- calendario e meteo ------------------------------------------------------------
def test_milestones_follow_species():
    items = {m["key"]: m for m in logic.milestones(batch(species="annuum", sown="2026-01-10"))}
    assert items["germ_check"]["date"] == date(2026, 1, 16)
    assert items["film_check"]["date"] == date(2026, 1, 14)
    assert items["transplant"]["date"] == date(2026, 3, 6)
    items = {m["key"]: m for m in logic.milestones(batch(species="chinense", sown="2026-01-10"))}
    assert items["germ_check"]["date"] == date(2026, 1, 18)
    assert items["germ_late"]["date"] == date(2026, 2, 9)  # dopo 30 giorni si riparte da capo
    assert "ripartire" in items["germ_late"]["label"]
    assert items["harvest"]["date"] > items["transplant"]["date"]


def test_autumn_milestones_follow_the_overwintering_guide():
    items = {m["key"]: m for m in logic.milestones(batch(species="chinense", sown="2026-01-10"))}
    assert items["iron_potassium"]["date"] == date(2026, 8, 1)
    assert items["overwinter"]["date"] == date(2026, 10, 15)
    assert items["iron_potassium"]["stages"] == ["outdoor", "fruiting"]
    assert "10" in items["overwinter"]["label"] and "concime" in items["overwinter"]["label"]
    # semina tardiva: la prima occasione utile è la stagione dopo
    late = {m["key"]: m for m in logic.milestones(batch(species="annuum", sown="2026-09-10"))}
    assert late["iron_potassium"]["date"] == date(2027, 8, 1)
    assert late["overwinter"]["date"] == date(2027, 10, 15)


def test_repot_label_mentions_trimming():
    items = {m["key"]: m for m in logic.milestones(batch(species="annuum", sown="2026-01-10"))}
    assert "cotiledoni" in items["repot"]["label"]


def test_guide_reminders_for_neem_mat_and_leggy_seedlings():
    items = {m["key"]: m for m in logic.milestones(batch(species="annuum", sown="2026-01-10"))}
    assert items["neem"]["date"] == date(2026, 1, 12)
    assert items["neem"]["stages"] == ["germination", "seedling"]
    assert "neem" in items["neem"]["label"] and "2–4%" in items["neem"]["label"]
    assert items["mat_off"]["date"] == date(2026, 1, 19)  # 3 giorni dopo la nascita attesa
    assert items["mat_off"]["stages"] == ["seedling"] and "tappetino" in items["mat_off"]["label"]
    assert items["leggy"]["date"] == date(2026, 1, 26)
    assert "1 cm" in items["leggy"]["label"]


def test_milestones_without_sowing_date():
    assert logic.milestones({"species": "annuum"}) == []


def test_batch_view_days_and_due_flags():
    view = logic.batch_view(batch(sown="2026-01-10"), date(2026, 1, 25))
    assert view["age_days"] == 15 and view["stage_days"] == 15
    due = {m["key"]: m["due"] for m in view["milestones"]}
    assert due["germ_check"] is True and due["transplant"] is False


def test_weather_gate():
    assert logic.weather_gate([13, 14, 12, 15, 16, 9], 12, 5)
    assert not logic.weather_gate([13, 14, 11, 15, 16], 12, 5)
    assert not logic.weather_gate([13, 14], 12, 5)  # previsioni troppo corte


def test_merge_settings_is_deep_and_does_not_mutate_defaults():
    merged = logic.merge_settings(S, {"irrigation": {"minutes": 40}})
    assert merged["irrigation"]["minutes"] == 40
    assert merged["irrigation"]["every_days"] == S["irrigation"]["every_days"]
    assert S["irrigation"]["minutes"] == 25


def test_sanitize_settings_keeps_known_and_coerces():
    clean = logic.sanitize_settings({
        "irrigation": {"minutes": "30", "times": ["06:30", "bad", "18:15"], "evil": 1,
                       "auto": False, "every_days": -2, "hot_time": "20:00"},
        "greenhouse": {"light_hours_override": None, "substrate_override_c": "27.5",
                       "lamp_start": "25:99"},
        "unknown": {"x": 1},
    })
    assert clean["irrigation"] == {"minutes": 30, "times": ["06:30", "18:15"],
                                   "auto": False, "hot_time": "20:00"}
    assert clean["greenhouse"] == {"light_hours_override": None, "substrate_override_c": 27.5}
    assert "unknown" not in clean


def test_sanitize_settings_rejects_wrong_types():
    assert logic.sanitize_settings("nope") == {}
    assert logic.sanitize_settings({"irrigation": {"auto": "yes", "times": []}}) == {}
    assert logic.sanitize_settings({"irrigation": {"minutes": float("nan")}}) == {}


def test_milestones_have_applicable_stages():
    items = {m["key"]: m for m in logic.milestones(batch())}
    assert items["germ_check"]["stages"] == ["germination"]
    assert "hardening" in items["transplant"]["stages"]


# ---------------------------------------------------------------- concimazione
from datetime import date

FERT = logic.DEFAULT_SETTINGS["fertilizer"]
TODAY = date(2026, 2, 10)


def _fb(stage="seedling", since="2026-01-10", fed=None, ground=False, reminded=None):
    return {"stage": stage, "stage_since": since, "sown_on": "2026-01-20", "fed_on": fed,
            "in_ground": ground, "fert_reminded": reminded}


def test_fertilizer_not_needed_during_germination_or_when_off():
    assert logic.fertilizer_status(_fb("germination"), FERT, TODAY) is None
    assert logic.fertilizer_status(_fb("done"), FERT, TODAY) is None
    assert logic.fertilizer_status(_fb(), {**FERT, "enabled": False}, TODAY) is None


def test_fertilizer_first_feeding_waits_a_few_days_then_is_weekly():
    # la prima dose è circa alla quarta foglia: 21 giorni dalla nascita
    fresh = logic.fertilizer_status(_fb(since="2026-02-01"), FERT, TODAY)
    assert fresh["next"] == date(2026, 2, 22) and not fresh["due"]
    assert "quarta foglia" in fresh["dose"] and "1 ml" in fresh["dose"]
    ready = logic.fertilizer_status(_fb(since="2026-01-15"), FERT, TODAY)
    assert ready["due"] and ready["overdue_days"] == 5
    fed = logic.fertilizer_status(_fb(fed="2026-02-08"), FERT, TODAY)
    assert fed["next"] == date(2026, 2, 15) and not fed["due"]
    assert fed["interval_days"] == 7


def test_fertilizer_in_ground_is_monthly_and_organic():
    st = logic.fertilizer_status(_fb("outdoor", fed="2026-02-01", ground=True), FERT, TODAY)
    assert st["in_ground"] and st["interval_days"] == 30
    assert st["next"] == date(2026, 3, 3)
    assert "stallatico" in st["kind"]
    potted = logic.fertilizer_status(_fb("outdoor", fed="2026-02-01"), FERT, TODAY)
    assert potted["interval_days"] == 7 and "stallatico" not in potted["kind"]


def test_fertilizer_reminders_are_not_spammy():
    status = logic.fertilizer_status(_fb(), FERT, TODAY)
    assert logic.fertilizer_should_remind(_fb(), status, FERT, TODAY)
    assert not logic.fertilizer_should_remind(_fb(reminded="2026-02-09"), status, FERT, TODAY)
    assert logic.fertilizer_should_remind(_fb(reminded="2026-02-07"), status, FERT, TODAY)
    not_due = logic.fertilizer_status(_fb(fed="2026-02-09"), FERT, TODAY)
    assert not logic.fertilizer_should_remind(_fb(fed="2026-02-09"), not_due, FERT, TODAY)


def test_batch_view_has_fertilizer_pot_and_hardening():
    view = logic.batch_view({**_fb("hardening", since="2026-02-08"), "species": "annuum"}, TODAY)
    assert view["fert"]["applies"] and view["pot"]["final_min_l"] == 5
    assert view["hardening"]["phase"] == "ombra totale"


# ---------------------------------------------------------------------- vaso
def test_pot_advice_per_species_matches_the_guide():
    ranges = {k: logic.pot_advice({"species": k, "stage": "outdoor"}) for k in logic.SPECIES}
    assert (ranges["annuum"]["final_min_l"], ranges["annuum"]["final_max_l"]) == (5, 12)
    assert (ranges["frutescens"]["final_min_l"], ranges["frutescens"]["final_max_l"]) == (10, 15)
    assert (ranges["baccatum"]["final_min_l"], ranges["baccatum"]["final_max_l"]) == (15, 20)
    assert (ranges["chinense"]["final_min_l"], ranges["chinense"]["final_max_l"]) == (12, 20)
    assert ranges["chinense"]["final_best_l"] == 15
    assert ranges["pubescens"]["final_min_l"] == 15


def test_pot_too_small_only_for_outdoor_plants_in_pots():
    small = {"species": "chinense", "stage": "outdoor", "pot_l": 5}
    assert logic.pot_advice(small)["too_small"]
    assert not logic.pot_advice({**small, "pot_l": 15})["too_small"]
    assert not logic.pot_advice({**small, "in_ground": True})["too_small"]
    assert not logic.pot_advice({**small, "stage": "seedling", "pot_l": 0.5})["too_small"]
    # tra il minimo assoluto (7 L per i chinense) e il consigliato (12 L): "stretto", non "troppo piccolo"
    tight = logic.pot_advice({**small, "pot_l": 10})
    assert tight["tight"] and not tight["too_small"] and tight["floor_l"] == 7
    assert not logic.pot_advice({**small, "pot_l": 12})["tight"]
    annuum = logic.pot_advice({"species": "annuum", "stage": "outdoor", "pot_l": 5})
    assert not annuum["too_small"] and not annuum["tight"]
    assert logic.pot_advice({"species": "annuum", "stage": "outdoor", "pot_l": 3})["too_small"]
    assert "7×7×10" in logic.pot_advice({"species": "annuum", "stage": "seedling"})["now"]


def test_hardening_plan_follows_the_four_day_rule():
    assert logic.hardening_plan(0)["phase"] == "ombra totale"
    assert logic.hardening_plan(3)["phase"] == "ombra totale"
    assert logic.hardening_plan(4)["phase"] == "sole filtrato"
    assert logic.hardening_plan(8)["phase"] == "sole del mattino"
    full = logic.hardening_plan(12)
    assert full["phase"] == "sole pieno" and full["done"]


# ------------------------------------------------------------- umidificatore
VEG = logic.stage_profile("vegetative", "annuum")


def _hum(**kw):
    args = dict(want=True, rh=50.0, fresh=True, profile=VEG, target_override_pct=None, band_pct=4.0,
                currently_on=False, on_minutes=None, off_minutes=10.0, max_run_min=30.0, resting=False)
    args.update(kw)
    return logic.decide_humidifier(**args)


def test_humidity_band_uses_stage_target_or_override():
    assert logic.humidity_band(VEG, None, 4.0) == (65.0, 63.0, 67.0)
    assert logic.humidity_band(VEG, 60.0, 4.0)[0] == 60.0
    assert logic.humidity_band(VEG, None, 40.0)[2] == float(VEG["rh_max"])  # mai oltre il massimo


def test_humidifier_turns_on_when_dry_and_off_when_satisfied():
    assert _hum(rh=50).on and _hum(rh=50).reason == "humidifying"
    assert not _hum(rh=68, currently_on=True, on_minutes=5).on
    assert _hum(rh=68, currently_on=True, on_minutes=5).reason == "satisfied"
    keep = _hum(rh=65, currently_on=True, on_minutes=5)
    assert keep.on and keep.reason == "hold"
    assert not _hum(rh=65).on  # in mezzo alla banda da spento resta spento


def test_humidifier_safeties():
    assert _hum(want=False).reason == "no_demand" and not _hum(want=False).on
    stale = _hum(rh=None, fresh=False)
    assert not stale.on and stale.alert == "humidifier_sensor_stale"
    assert not _hum(fresh=False).on
    assert _hum(rh=VEG["rh_max"]).reason == "too_humid"
    long_run = _hum(rh=50, currently_on=True, on_minutes=31)
    assert not long_run.on and long_run.start_rest and long_run.alert == "humidifier_long"
    resting = _hum(rh=50, resting=True)
    assert not resting.on and resting.reason == "resting"
    assert _hum(rh=50, off_minutes=1.0).reason == "cooldown"


def test_new_settings_are_sanitized():
    clean = logic.sanitize_settings({
        "fertilizer": {"seedling_days": 5, "bogus": 3, "enabled": False},
        "greenhouse": {"humidifier_target_pct": 70, "humidifier_band_pct": -4},
    })
    assert clean["fertilizer"] == {"seedling_days": 5, "enabled": False}
    assert clean["greenhouse"]["humidifier_target_pct"] == 70.0
    assert "humidifier_band_pct" not in clean["greenhouse"]


# ---- semina: ammollo e vaschette ---------------------------------------------
def test_soak_phases_follow_the_48_72_hour_window():
    from datetime import timedelta, timezone
    tz = timezone(timedelta(hours=1))
    start = datetime(2026, 1, 10, 10, 0, tzinfo=tz)
    soak = {"id": "s", "name": "Reaper", "status": "soaking", "started_at": start.isoformat()}
    view = lambda hours: logic.soak_view(soak, start + timedelta(hours=hours))  # noqa: E731
    assert view(47)["phase"] == "soaking" and view(47)["progress_pct"] == 65
    assert view(48)["phase"] == "ready" and view(72)["phase"] == "ready"
    assert view(73)["phase"] == "late" and view(100)["progress_pct"] == 100
    assert view(0)["ready_at"].startswith("2026-01-12T10:00")
    assert view(0)["late_at"].startswith("2026-01-13T10:00")
    assert logic.soak_view({**soak, "status": "sown"}, start + timedelta(hours=60))["phase"] == "sown"


def test_cell_labels_and_counts():
    assert logic.cell_label(0, 0) == "A1" and logic.cell_label(2, 5) == "C6"
    assert logic.parse_cell_key(logic.cell_key(3, 4)) == (3, 4)
    assert logic.clamp_int(0, 1, 12, 4) == 1 and logic.clamp_int(99, 1, 16, 4) == 16
    assert logic.clamp_int("x", 1, 16, 4) == 4 and logic.clamp_int("6", 1, 16, 4) == 6


def test_rows_can_have_different_lengths_like_shelves():
    assert logic.clean_row_counts([6, 5, "x", 0, 99]) == [6, 5, 4, 1, 16]
    assert logic.clean_row_counts([1] * 30) == [1] * logic.TRAY_MAX_ROWS
    assert logic.clean_row_counts("6") == [] and logic.clean_row_counts(None) == []
    # le vaschette fatte con righe × colonne diventano file tutte uguali
    assert logic.tray_row_counts({"rows": 2, "cols": 5}) == [5, 5]
    assert logic.tray_row_counts({"row_counts": [3, 7], "rows": 9, "cols": 9}) == [3, 7]
    assert logic.tray_row_counts({}) == [4, 4, 4, 4]
    assert logic.cells_outside([3, 7], ["0:2", "0:3", "1:6", "1:7", "2:0"]) == ["A4", "B8", "C1"]


def test_clean_cells_checks_free_and_inside():
    import pytest
    assert logic.clean_cells([4, 4, 4], set(), [[0, 0], [0, 1], [0, 0]]) == ["0:0", "0:1"]  # niente doppioni
    with pytest.raises(ValueError, match="occupato"):
        logic.clean_cells([4, 4, 4], {"1:1"}, [[1, 1]])
    with pytest.raises(ValueError, match="non esiste"):
        logic.clean_cells([4, 4, 4], set(), [[3, 0]])
    with pytest.raises(ValueError, match="non esiste"):  # fila corta: la colonna 5 c'è solo nelle altre
        logic.clean_cells([6, 3], set(), [[1, 4]])
    assert logic.clean_cells([6, 3], set(), [[0, 5], [1, 2]]) == ["0:5", "1:2"]
    with pytest.raises(ValueError, match="non valido"):
        logic.clean_cells([4, 4, 4], set(), [["a", 1]])
    assert logic.clean_cells([4], set(), None) == []


# ---------------------------------------------------------------- fotovoltaico
import base64  # noqa: E402

import pytest  # noqa: E402

GH = logic.DEFAULT_SETTINGS["greenhouse"]


def test_solar_surplus_needs_a_fresh_sensor_and_can_be_inverted():
    assert logic.solar_surplus(800, True, False) == 800
    assert logic.solar_surplus(-800, True, True) == 800
    assert logic.solar_surplus(800, False, False) is None
    assert logic.solar_surplus(None, True, False) is None


def test_solar_active_has_hysteresis():
    assert not logic.solar_active(400, 500, False)
    assert logic.solar_active(500, 500, False)
    assert logic.solar_active(350, 500, True)      # resta acceso fino al 60 % della soglia
    assert not logic.solar_active(290, 500, True)
    assert not logic.solar_active(None, 500, True)
    assert not logic.solar_active(-100, 500, True)


def _demand(stage="seedling", species="annuum"):
    return logic.tent_demand([batch(stage, species, sown="2026-01-10")], GH)


def test_solar_boost_raises_targets_but_never_past_the_safety_caps():
    base = _demand()
    assert base["active"] and base["substrate_c"] == 24.0
    boosted = logic.apply_solar_boost(base, GH, True)
    assert boosted["solar_boost"] and boosted["substrate_c"] == 25.0
    assert boosted["heater_c"] == 24.5 and boosted["air_heat_c"] == 24.5
    # limiti: substrato massimo 28 - isteresi 1 - 0.5, aria sotto il massimo dello stadio
    big = logic.apply_solar_boost(base, {**GH, "solar_boost_substrate_c": 20, "solar_boost_air_c": 20}, True)
    assert big["substrate_c"] <= GH["substrate_hard_max_c"] - GH["hysteresis_c"] - 0.5
    assert big["heater_c"] <= GH["heater_hard_max_c"] - GH["heater_hysteresis_c"]
    assert big["heater_c"] <= base["profile"]["air_max"] - 1.0


def test_solar_boost_off_or_idle_changes_nothing():
    base = _demand()
    off = logic.apply_solar_boost(base, GH, False)
    assert not off["solar_boost"] and off["substrate_c"] == base["substrate_c"]
    idle = logic.apply_solar_boost(logic.tent_demand([], GH), GH, True)
    assert not idle["solar_boost"]


def test_solar_boost_never_lowers_an_already_high_target():
    base = {**_demand(), "heater_c": 29.5}
    out = logic.apply_solar_boost(base, GH, True)
    assert out["heater_c"] == 29.5


# ---------------------------------------------------------------- storico
def test_series_point_keeps_valid_numbers_and_flag_mask():
    p = logic.series_point(1000.7, {"a": 24.46, "h": "bad", "s": None, "v": 1.234, "o": float("nan")},
                           {"lamp": True, "heater": True, "mats": False})
    assert p["t"] == 1000 and p["a"] == 24.5 and p["h"] is None and p["s"] is None
    assert p["v"] == 1.23 and p["o"] is None and p["f"] == 1 + 8


def test_series_prune_drops_old_and_broken_points():
    now = 10 * 86400
    pts = [{"t": 1}, {"t": now - 9 * 86400}, {"t": now - 3600}, {"t": "x"}, "oops"]
    assert logic.series_prune(pts, now) == [{"t": now - 3600}]


def test_series_view_averages_per_bucket_and_reports_gaps_and_flags():
    now = 100_000
    pts = []
    for i in range(0, 12):  # un'ora di campioni a 5 minuti, aria da 20 a 31
        pts.append({"t": now - 3600 + i * 300, "a": 20.0 + i, "h": None, "s": None, "v": None,
                    "o": None, "w": None, "f": 1 if i % 2 == 0 else 0})
    view = logic.series_view(pts, now, 2)
    assert view["n"] == len(view["a"]) and view["step"] == 300
    assert view["range"]["a"] == [20.0, 31.0]
    assert sum(1 for v in view["a"] if v is not None) == 12
    assert view["h"] == [None] * view["n"]
    assert 0 < max(x for x in view["flags"]["lamp"] if x is not None) <= 1
    # 7 giorni: meno punti, comunque sotto il limite
    week = logic.series_view(pts, now, 168)
    assert week["n"] <= 241 and week["step"] > 300
    assert len(week["a"]) == week["n"]


def test_series_view_ignores_points_out_of_range():
    now = 100_000
    pts = [{"t": now - 10 * 3600, "a": 99.0, "f": 0}, {"t": now - 60, "a": 22.0, "f": 0}]
    view = logic.series_view(pts, now, 2)
    assert view["range"]["a"] == [22.0, 22.0]


# ---------------------------------------------------------------- raccolto
T = date(2026, 8, 10)
BATCHES = [{"id": "b1", "name": "Reaper", "species": "chinense", "qty": 4},
           {"id": "b2", "name": "Jalapeño", "species": "annuum", "qty": 2}]


def test_clean_harvest_uses_the_batch_and_validates():
    h = logic.clean_harvest({"batch_id": "b1", "count": "12", "grams": "85.5"}, T, BATCHES)
    assert h["name"] == "Reaper" and h["species"] == "chinense" and h["batch_id"] == "b1"
    assert h["count"] == 12 and h["grams"] == 85.5 and h["date"] == "2026-08-10"
    free = logic.clean_harvest({"name": "  Bhut ", "species": "boh", "count": 3, "date": "2026-08-01"}, T, [])
    assert free["name"] == "Bhut" and free["species"] == logic.DEFAULT_SPECIES and free["batch_id"] is None
    for bad, text in (
        ({"count": 3}, "varietà"),
        ({"batch_id": "b1"}, "quanti"),
        ({"batch_id": "b1", "count": -1}, "negativi"),
        ({"batch_id": "b1", "count": "x"}, "non è valido"),
        ({"batch_id": "b1", "grams": float("inf")}, "negativi"),
        ({"batch_id": "b1", "count": 99999}, "grandi"),
        ({"batch_id": "b1", "count": 1, "date": "2026-09-01"}, "futuro"),
    ):
        with pytest.raises(ValueError, match=text):
            logic.clean_harvest(bad, T, BATCHES)


def test_harvest_stats_group_by_variety_and_compute_yield_per_plant():
    hs = [
        {"id": "1", "name": "Reaper", "species": "chinense", "date": "2026-08-01", "count": 10, "grams": 100},
        {"id": "2", "name": "reaper", "species": "chinense", "date": "2026-08-08", "count": 6, "grams": 60},
        {"id": "3", "name": "Jalapeño", "species": "annuum", "date": "2026-08-05", "count": 4, "grams": 0},
    ]
    st = logic.harvest_stats(hs, BATCHES)
    assert st["total_count"] == 20 and st["total_grams"] == 160 and st["entries"] == 3
    top = st["varieties"][0]
    assert top["harvests"] == 2 and top["grams"] == 160 and top["plants"] == 4
    assert top["grams_per_plant"] == 40.0 and top["last"] == "2026-08-08"
    jal = st["varieties"][1]
    assert jal["grams_per_plant"] is None and jal["count_per_plant"] == 2.0
    assert [h["id"] for h in st["recent"]] == ["2", "3", "1"]
    assert logic.harvest_stats([], [])["varieties"] == []


# ---------------------------------------------------------------- archivio semi
def test_clean_seed_pack_validates():
    p = logic.clean_seed_pack({"name": " Reaper ", "species": "chinense", "year": "2025", "qty": "20",
                               "source": "Semi Strani"}, T)
    assert p["name"] == "Reaper" and p["year"] == 2025 and p["qty"] == 20 and p["source"] == "Semi Strani"
    assert logic.clean_seed_pack({"name": "X"}, T)["year"] == 2026
    for bad, text in (({}, "nome"), ({"name": "X", "year": 1800}, "anno"), ({"name": "X", "year": 2030}, "anno"),
                      ({"name": "X", "qty": -3}, "quantità"), ({"name": "X", "qty": "abc"}, "quantità")):
        with pytest.raises(ValueError, match=text):
            logic.clean_seed_pack(bad, T)


def test_seed_shu_single_value_and_range():
    one = logic.clean_seed_pack({"name": "Reaper", "shu_min": "2200000"}, T)
    assert one["shu_min"] == 2200000 and one["shu_max"] is None
    rng = logic.clean_seed_pack({"name": "Cayenna", "shu_min": 30000, "shu_max": "50000"}, T)
    assert (rng["shu_min"], rng["shu_max"]) == (30000, 50000)
    # solo il secondo campo: diventa il valore unico
    only_max = logic.clean_seed_pack({"name": "X", "shu_max": "8000"}, T)
    assert (only_max["shu_min"], only_max["shu_max"]) == (8000, None)
    # valori uguali: un solo valore; zero è valido (peperone dolce)
    same = logic.clean_seed_pack({"name": "X", "shu_min": 5000, "shu_max": 5000}, T)
    assert (same["shu_min"], same["shu_max"]) == (5000, None)
    sweet = logic.clean_seed_pack({"name": "Dolce", "shu_min": "0"}, T)
    assert sweet["shu_min"] == 0 and logic.seed_view({**sweet, "year": 2026}, T)["shu_text"] == "0 SHU"
    # non indicati
    none = logic.clean_seed_pack({"name": "X", "shu_min": "", "shu_max": None}, T)
    assert none["shu_min"] is None and none["shu_max"] is None


def test_seed_shu_parsing_accepts_italian_writing():
    assert logic.parse_shu("30.000") == 30000
    assert logic.parse_shu("1.500.000") == 1500000
    assert logic.parse_shu(" 30 000 SHU ") == 30000
    assert logic.parse_shu("2500,7") == 2501
    assert logic.parse_shu("1.5") == 2
    assert logic.parse_shu("") is None and logic.parse_shu(None) is None and logic.parse_shu("   ") is None
    assert logic.parse_shu(8000.0) == 8000


def test_seed_shu_rejects_nonsense():
    for bad in ("abc", "-5", "6000000", "nan", "inf", True):
        with pytest.raises(ValueError, match="SHU"):
            logic.clean_seed_pack({"name": "X", "shu_min": bad}, T)
    with pytest.raises(ValueError, match="massimi"):
        logic.clean_seed_pack({"name": "X", "shu_min": 50000, "shu_max": 30000}, T)


def test_seed_view_shu_text_and_old_packs_without_shu():
    base = {"name": "R", "species": "chinense", "qty": 10, "year": 2026}
    assert logic.seed_view({**base, "shu_min": 30000, "shu_max": 50000}, T)["shu_text"] == "30.000–50.000 SHU"
    assert logic.seed_view({**base, "shu_min": 2200000}, T)["shu_text"] == "2.200.000 SHU"
    # bustina salvata dalla 1.0.3, senza i campi SHU
    old = logic.seed_view(base, T)
    assert old["shu_text"] == "" and old["shu_min"] is None and old["shu_max"] is None


def test_seed_view_ages_and_flags():
    base = {"name": "R", "species": "chinense", "qty": 10}
    assert logic.seed_view({**base, "year": 2026}, T)["status"] == "fresh"
    assert logic.seed_view({**base, "year": 2024}, T)["status"] == "fresh"
    ok = logic.seed_view({**base, "year": 2023}, T)
    assert ok["status"] == "ok" and ok["age_years"] == 3 and "qualche seme in più" in ok["status_text"]
    assert logic.seed_view({**base, "year": 2022}, T)["status"] == "ok"
    old = logic.seed_view({**base, "year": 2020}, T)
    assert old["status"] == "old" and "germinazione" in old["status_text"]
    low = logic.seed_view({**base, "year": 2026, "qty": 3}, T)
    assert low["low"] and not low["empty"]
    assert logic.seed_view({**base, "year": 2026, "qty": 0}, T)["empty"]


# ---------------------------------------------------------------- foto
def _jpeg_b64(n=10):
    return base64.b64encode(b"\xff\xd8\xff" + b"\x00" * n).decode()


def test_decode_jpeg_accepts_only_small_valid_jpegs():
    assert logic.decode_jpeg(_jpeg_b64(), 1000).startswith(b"\xff\xd8\xff")
    with pytest.raises(ValueError, match="mancante"):
        logic.decode_jpeg("", 1000)
    with pytest.raises(ValueError, match="mancante"):
        logic.decode_jpeg(None, 1000)
    with pytest.raises(ValueError, match="leggibile"):
        logic.decode_jpeg("%%%not base64%%%", 1000)
    with pytest.raises(ValueError, match="grande"):
        logic.decode_jpeg(_jpeg_b64(2000), 1000)
    with pytest.raises(ValueError, match="JPEG"):
        logic.decode_jpeg(base64.b64encode(b"\x89PNG\r\n\x1a\n").decode(), 1000)


def test_settings_saved_by_an_older_version_get_the_solar_defaults():
    merged = logic.merge_settings(logic.DEFAULT_SETTINGS, {"greenhouse": {"auto": False, "hysteresis_c": 2.0}})
    assert merged["greenhouse"]["hysteresis_c"] == 2.0 and merged["greenhouse"]["auto"] is False
    assert merged["greenhouse"]["solar_min_w"] == 500.0 and merged["greenhouse"]["solar_boost"] is True
    clean = logic.sanitize_settings({"greenhouse": {"solar_min_w": "700", "solar_invert": True, "solar_boost": "si", "solar_boost_air_c": -3}})
    assert clean == {"greenhouse": {"solar_min_w": 700.0, "solar_invert": True}}
