"""Check a BSim model's settings (and results) against the Danish indoor-climate guidelines.

Zone facts are computed hour by hour over the simulation year the way BSim does it
(docs/bsim-systems.md): loads are absolute per zone, scaled by the DAY_PROFILE of the first
matching schedule; no match = system off. Findings get status 'fejl' (clearly wrong or
missing), 'advarsel' (deviates from the guideline's design assumption) or 'ok'.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from bsim_mcp.adapter import guidelines as G
from bsim_mcp.adapter.model import Model, ZoneInfo, field_text
from bsim_mcp.adapter.schedules import (Hour, control_at, profile_of, schedules_of, simulation_year,
                                        week_and_weekday, year_hours)


def _f(el, name: str, default: float = 0.0) -> float:
    try:
        return float(field_text(el, name))
    except (TypeError, ValueError):
        return default


@dataclass
class ZoneFacts:
    zone: ZoneInfo
    hours: list[Hour]
    persons: list[float]
    person_heat_w: float | None
    equipment_w: list[float]
    lighting_w: list[float]
    infiltration_ach: list[float]
    ventilation_ls: list[float]
    heating_setpoint: list[float | None]
    cooling_setpoint: list[float | None]
    venting_setpoint: list[float | None]
    venting_factor: list[float | None]
    systems: dict = field(default_factory=dict)        # kind -> list of system ids (active ones)
    inactive_systems: list[str] = field(default_factory=list)
    never_active: list[str] = field(default_factory=list)  # 'system: time definition'
    broken: list[tuple[str, str, str]] = field(default_factory=list)  # (check, text, fix)
    heating_kw: float = 0.0  # summed max_power of the active heating systems, in kW
    # per hour: (max_kW, min_kW, te_min, design_temp) per scheduled heating system, factor included
    heating_curve: list = field(default_factory=list)

    @property
    def area(self) -> float:
        return self.zone.floor_area

    def usage(self) -> list[int]:
        return [i for i, p in enumerate(self.persons) if p > 0]


def _ctrl_tag(c) -> str:
    return c.tag if c is not None else ""


def zone_facts(model: Model, zone: ZoneInfo, year: int | None = None) -> ZoneFacts:
    year = year or simulation_year(model)
    hours = year_hours(year)
    n = len(hours)
    z = model.by_rid(zone.rid)
    f = ZoneFacts(zone, hours, [0.0] * n, None, [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n,
                  [None] * n, [None] * n, [None] * n, [None] * n)
    f.heating_curve = [[] for _ in range(n)]
    prof: dict = {}

    def pct_of(c, hour: int) -> float:
        if c not in prof:
            prof[c] = profile_of(c)
        return prof[c][hour - 1] / 100

    for s in model.refs(z, "has_service"):
        sid = field_text(s, "id") or s.get("rid")
        comp = next(iter(model.refs(s, "has_component")), None)
        if comp is None:
            continue
        if field_text(s, "active") == "0":
            f.inactive_systems.append(f"{sid} ({comp.tag})")
            continue
        scheds = schedules_of(model, s)
        f.never_active += [f"{sid}: {sc.time.id}" for sc in scheds if not sc.time.ever_active]
        f.systems.setdefault(comp.tag, []).append(sid)
        tag = comp.tag
        if tag == "PEOPLE_LOAD":
            ptype = next(iter(model.refs(comp, "people_type")), None)
            number = _f(comp, "number_of_people")
            if ptype is not None:
                f.person_heat_w = _f(ptype, "person_heat") * 1000
            else:
                f.broken.append(("personer", f"{sid}: {field_text(comp, 'id')} har ingen persontype (people_type = $), "
                                 "så BSim regner med 0 W, 0 CO₂ og 0 fugt fra personerne.",
                                 "PEOPLE_LOAD/people_type = en PEOPLE-type (add_system kind=people giver den en)"))
        if tag == "HEATING":
            # unit 0 = kW, unit 1 = W/m² floor area (docs/bsim-systems.md)
            f.heating_kw += _f(comp, "max_power") * (zone.floor_area / 1000 if field_text(comp, "unit") == "1" else 1)
        if tag == "VENTILATION":
            fan = next(iter(model.refs(comp, "has_input_fan")), None)
            if fan is None or fan.tag != "FAN":
                what = f"peger på {fan.tag} {fan.get('rid')}" if fan is not None else "er tom"
                f.broken.append(("ventilation", f"{sid}: has_input_fan {what}, ikke en FAN. Så er der ingen indblæsning.",
                                 "VENTILATION/has_input_fan = en FAN"))
        for i, h in enumerate(hours):
            c = control_at(scheds, h)
            if c is None:
                continue
            ct = c.tag
            pct = pct_of(c, h.hour) if ct == "DAY_PROFILE" else None
            if tag == "PEOPLE_LOAD" and pct is not None and ptype is not None:
                f.persons[i] += number * pct
            elif tag == "EQUIPMENT" and pct is not None:
                f.equipment_w[i] += _f(comp, "heat_load") * 1000 * pct
            elif tag == "LIGHTING":
                factor = _f(c, "factor", 1.0) if ct == "LIGHT_CTRL" else 1.0
                f.lighting_w[i] += (_f(comp, "task") + factor * _f(comp, "general")) * 1000
            elif tag == "INFILTRATION" and pct is not None:
                f.infiltration_ach[i] = _f(comp, "basic_air_change") * pct  # last system wins (SIMREG)
            elif tag == "VENTILATION":
                part = _f(c, "part_of_nom_flow", 1.0) if ct != "VAV_CTRL" else _f(c, "max_factor", 1.0)
                f.ventilation_ls[i] = (_f(fan, "supply") * 1000 * part) if fan is not None and fan.tag == "FAN" else 0.0
            elif tag == "HEATING" and ct == "HEATING_CTRL":
                sp = _f(c, "set_point", None)
                if sp is not None:
                    old = f.heating_setpoint[i]
                    f.heating_setpoint[i] = sp if old is None else min(sp, old)
                scale = (zone.floor_area / 1000 if field_text(comp, "unit") == "1" else 1) * _f(c, "factor", 1.0)
                f.heating_curve[i].append((_f(comp, "max_power") * scale, _f(c, "min_power") * scale,
                                           _f(c, "te_min", 17.0), _f(c, "design_temp", -12.0)))
            elif tag == "COOLING" and ct == "HEATING_CTRL":
                f.cooling_setpoint[i] = _f(c, "set_point", None)
            elif tag == "VENTING" and ct == "VENTING_CTRL":
                f.venting_setpoint[i] = _f(c, "set_point", None)
                f.venting_factor[i] = _f(c, "factor", 1.0)
    return f


# ---- findings --------------------------------------------------------------------------------------

def _fmt(x: float, d: int = 1) -> str:
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


class Findings:
    def __init__(self):
        self.items: list[dict] = []
        self.ok: list[str] = []

    def add(self, status: str, check: str, text: str, ref=None, fix: str | None = None):
        if status == "ok":
            self.ok.append(check)
            return
        d = {"status": status, "tjek": check, "fund": text}
        if ref:
            d["kilde"] = str(ref)
        if fix:
            d["ret"] = fix
        self.items.append(d)


def _stats(values: list[float], idx: list[int]) -> tuple[float, float]:
    v = [values[i] for i in idx]
    return (min(v), max(v)) if v else (0.0, 0.0)


def _usage_summary(f: ZoneFacts) -> str:
    use = f.usage()
    if not use:
        return "ingen brugstid"
    week = [i for i in use if f.hours[i].weekday <= 5]
    weekend = len(use) - len(week)
    hrs = sorted({f.hours[i].hour for i in use})
    return (f"{len(use)} timer/år, timerne {hrs[0] - 1:02d}-{hrs[-1]:02d}"
            + (f", heraf {weekend} i weekender" if weekend else ""))


def check_zone(model: Model, zone: ZoneInfo, room_type: str, klass: str | None = None,
               facts: ZoneFacts | None = None) -> dict:
    r = G.Rules.of(room_type, klass)
    f = facts or zone_facts(model, zone)
    out = Findings()
    area = f.area
    use = f.usage() if r.category != "bolig" else list(range(len(f.hours)))
    zid = zone.id

    if area <= 0:
        out.add("fejl", "areal", "Zonen har intet gulvareal (rum uden indre skal?). Pr.-m²-tal kan ikke regnes.")
        area = float("nan")

    for check, text, fix in f.broken:
        out.add("fejl", check, text, fix=fix)
    broken_checks = {b[0] for b in f.broken}
    for s in f.inactive_systems:
        out.add("advarsel", "inaktivt system", f"{s} er slået fra (active = 0) og indgår ikke i simuleringen.",
                fix="SYSTEM/active = 1, hvis det skal med")
    for s in f.never_active:
        out.add("fejl", "tidsdefinition", f"{s} har hverken måned eller uge og er derfor aldrig aktiv.",
                fix="Udfyld month (fx 1-12) i TIME_DEFINITION")

    # people and usage time
    p_max = max(f.persons) if f.persons else 0.0
    if r.category == "bolig":
        w_m2 = max((p * (f.person_heat_w or 0) for p in f.persons), default=0) / area if area else 0
        target = G.BOLIG_LOADS["people_w_m2"]
        if p_max == 0:
            out.add("advarsel", "personer", f"Ingen personbelastning. BR-dokumentation forudsætter {_fmt(target)} W/m² kl. 0-24.",
                    G.BOLIG_LOADS["ref"])
        elif abs(w_m2 - target) > 0.25 * target:
            out.add("advarsel", "personer", f"Personbelastning {_fmt(w_m2)} W/m² (maks), forudsætning {_fmt(target)} W/m² kl. 0-24.",
                    G.BOLIG_LOADS["ref"])
        else:
            out.add("ok", "personer", "")
    else:
        if p_max == 0 and "personer" in broken_checks:
            pass
        elif p_max == 0:
            lim = G.M2_PER_PERSON.get(r.room_type)
            out.add("fejl", "personer", "Ingen personer i zonen. Så kan brugstid, CO₂ og ventilation pr. person ikke vurderes.",
                    lim[2] if lim else G.PERSON_HEAT_W[r.category][1], fix="Tilføj et personsystem: add_system kind=people")
        else:
            m2pp = area / p_max
            lim = G.M2_PER_PERSON.get(r.room_type)
            if lim:
                lo, hi, ref = lim
                if r.room_type in ("klasselokale", "grupperum"):
                    want = area / lo
                    if p_max < 0.75 * want:
                        out.add("advarsel", "personer",
                                f"{_fmt(p_max)} personer på {_fmt(area)} m² ({_fmt(m2pp)} m²/person). Vejledningen dimensionerer med "
                                f"1 person pr. {_fmt(lo, 0)} m² (fx 28 elever + 2 lærere i 60 m²): ca. {_fmt(want, 0)} personer.",
                                ref, "PEOPLE_LOAD/number_of_people")
                    else:
                        out.add("ok", "personer", "")
                elif not (lo * 0.8 <= m2pp <= hi * 1.25):
                    out.add("advarsel", "personer", f"{_fmt(m2pp)} m²/person; uden indretningsplan regnes {_fmt(lo, 0)}-{_fmt(hi, 0)} m²/person.",
                            ref, "PEOPLE_LOAD/number_of_people")
                else:
                    out.add("ok", "personer", "")
            ph = f.person_heat_w
            key = "daginstitution" if r.room_type == "daginstitution" else r.category
            need, ref = G.PERSON_HEAT_W[key]
            if ph is not None and ph < need - 0.5:
                out.add("advarsel", "varme pr. person", f"{_fmt(ph, 0)} W pr. person; vejledningen regner med mindst {_fmt(need, 0)} W.",
                        ref, "PEOPLE/person_heat (kW)")
            elif ph is not None:
                out.add("ok", "varme pr. person", "")
            # usage time plausibility
            night = [i for i in f.usage() if f.hours[i].hour <= 6]
            weekend = [i for i in f.usage() if f.hours[i].weekday >= 6]
            if night or (weekend and r.category == "skole"):
                out.add("advarsel", "brugstid", f"Personer om natten/i weekenden: {_usage_summary(f)}.",
                        Ref_or(r), "DAY_PROFILE/hour eller TIME_DEFINITION")
            else:
                out.add("ok", "brugstid", "")

    # equipment
    eq = max(f.equipment_w) if f.equipment_w else 0.0
    if r.category == "bolig":
        target = G.BOLIG_LOADS["equipment_w_m2"]
        if area and abs(eq / area - target) > 0.25 * target:
            out.add("advarsel", "udstyr", f"Udstyr {_fmt(eq / area)} W/m², forudsætning {_fmt(target)} W/m² kl. 0-24.",
                    G.BOLIG_LOADS["ref"], "EQUIPMENT/heat_load (kW for zonen)")
        else:
            out.add("ok", "udstyr", "")
    elif r.room_type in ("kontor", "storrumskontor") and p_max > 0:
        need, ref = G.EQUIPMENT_W_PER_WORKSTATION
        if eq < need * p_max * 0.95:
            out.add("advarsel", "udstyr", f"Udstyr {_fmt(eq, 0)} W til {_fmt(p_max)} arbejdspladser; mindst {_fmt(need, 0)} W pr. arbejdsplads.",
                    ref, "EQUIPMENT/heat_load (kW for zonen)")
        else:
            out.add("ok", "udstyr", "")
    elif eq == 0 and r.category != "bolig":
        out.add("advarsel", "udstyr", "Ingen udstyrsbelastning i zonen.", fix="Tilføj udstyr: add_system kind=equipment")

    # lighting
    if r.category != "bolig":
        lo, hi, ref = G.LIGHTING_W_M2
        lw = max(f.lighting_w) / area if area and f.lighting_w else 0.0
        if lw == 0:
            out.add("advarsel", "belysning", "Ingen belysning i zonen.", ref, "Tilføj belysning: add_system kind=lighting")
        elif lw > hi * 1.25:
            out.add("advarsel", "belysning", f"Belysning {_fmt(lw)} W/m²; LED 4-6, lysstofrør 6-8 W/m². "
                    "Felterne task/general er kW for hele zonen, ikke kW/m².", ref, "LIGHTING/task, general")
        else:
            out.add("ok", "belysning", "")

    # ventilation
    occupied = [i for i in use if f.persons[i] > 0] if r.category != "bolig" else use
    vmin, vmax = _stats(f.ventilation_ls, occupied)
    venting = "VENTING" in f.systems
    if r.category == "bolig":
        need = G.BOLIG_LS_PER_M2
        ls_m2 = vmin / area if area else 0
        if ls_m2 < need - 0.005:
            out.add("fejl" if vmax == 0 else "advarsel", "ventilation",
                    f"Mekanisk ventilation {_fmt(ls_m2, 2)} l/s pr. m² (mindst i året); BR18 kræver {_fmt(need, 2)} l/s pr. m².",
                    G.Ref(G.BVI, "39, 110"), "FAN/supply (m³/s) og kontrollens part_of_nom_flow")
        else:
            out.add("ok", "ventilation", "")
    elif p_max > 0:
        need = G.LS_PER_PERSON[(r.category, r.klass)]
        per_person = min((f.ventilation_ls[i] / f.persons[i] for i in occupied), default=0.0)
        if "ventilation" in broken_checks:
            pass
        elif vmax == 0 and not venting:
            out.add("fejl", "ventilation", "Ingen ventilation eller udluftning i brugstiden.",
                    G.LS_PER_PERSON_REF[r.category], "Tilføj add_system kind=ventilation (med FAN) eller kind=venting")
        elif per_person < need - 0.05:
            out.add("advarsel" if venting else "fejl", "ventilation",
                    f"Mekanisk ventilation {_fmt(per_person)} l/s pr. person (laveste i brugstiden, {_fmt(vmin, 0)} l/s); "
                    f"klasse {r.klass} kræver mindst {_fmt(need)} l/s pr. person"
                    + (" (udluftning findes, men vejledningen regner med mekanisk ventilation)." if venting else "."),
                    G.LS_PER_PERSON_REF[r.category], "FAN/supply (m³/s) × part_of_nom_flow")
        else:
            out.add("ok", "ventilation", "")

    # infiltration
    inf_max = max(f.infiltration_ach) if f.infiltration_ach else 0.0
    if r.category == "bolig" and inf_max > 0:
        out.add("advarsel", "infiltration", f"Infiltration {_fmt(inf_max, 2)} h⁻¹. Ved BR-dokumentation af boliger medregnes infiltration ikke.",
                G.BOLIG_INFILTRATION_REF, "INFILTRATION: SYSTEM/active = 0")
    elif inf_max > 1.0:
        out.add("advarsel", "infiltration", f"Infiltration {_fmt(inf_max, 2)} h⁻¹ er højt for nybyggeri.",
                fix="INFILTRATION/basic_air_change")

    # heating / setpoints
    hs_hours = use if use else range(len(f.hours))
    hs = [f.heating_setpoint[i] for i in hs_hours if f.heating_setpoint[i] is not None]
    winter_lo = r.temperature["vinter"][0]
    winter_hi = r.temperature["vinter"][1]
    if "HEATING" not in f.systems and "FLOORHT" not in f.systems:
        out.add("fejl", "opvarmning", "Ingen aktiv opvarmning i zonen.", fix="Tilføj opvarmning: add_system kind=heating")
    elif not hs:
        out.add("advarsel", "opvarmning", "Opvarmningen er aldrig aktiv" + (" i brugstiden" if use else "") + " (skemaet matcher ikke).",
                fix="HEATING-systemets SCHEDULE/TIME_DEFINITION")
    else:
        lo, hi = min(hs), max(hs)
        if use and lo < winter_lo - 0.05:
            out.add("advarsel", "varmesætpunkt", f"Varmesætpunkt {_fmt(lo)} °C i brugstiden; nedre grænse om vinteren er {_fmt(winter_lo)} °C.",
                    G.TEMPERATURE_REF[r.category], "HEATING_CTRL/set_point")
        elif hi > winter_hi:
            out.add("advarsel", "varmesætpunkt", f"Varmesætpunkt {_fmt(hi)} °C er over den øvre vintergrænse {_fmt(winter_hi)} °C.",
                    G.TEMPERATURE_REF[r.category], "HEATING_CTRL/set_point")
        else:
            out.add("ok", "varmesætpunkt", "")
    # venting/cooling below heating = the systems fight
    for name, sps in (("udluftning", f.venting_setpoint), ("køling", f.cooling_setpoint)):
        clash = [i for i in range(len(f.hours)) if sps[i] is not None and f.heating_setpoint[i] is not None
                 and sps[i] <= f.heating_setpoint[i]]
        if clash:
            i = clash[0]
            out.add("fejl", f"{name}ssætpunkt",
                    f"{name.capitalize()} starter ved {_fmt(sps[i])} °C, mens der varmes til {_fmt(f.heating_setpoint[i])} °C "
                    f"({len(clash)} timer/år): systemerne modarbejder hinanden.",
                    fix=f"{'VENTING_CTRL' if name == 'udluftning' else 'kølingens HEATING_CTRL'}/set_point over varmesætpunktet")
    if r.category == "bolig" and venting:
        vs = sorted({(f.venting_setpoint[i], f.venting_factor[i]) for i in range(len(f.hours)) if f.venting_setpoint[i] is not None})
        if vs and min(s for s, _ in vs) < 23.5:
            out.add("advarsel", "udluftning", f"Udluftning starter ved {_fmt(min(s for s, _ in vs))} °C; for BSim anbefales 24 °C (faktor 0,5) og 25 °C (faktor 1).",
                    G.BOLIG_VENTING_REF, "VENTING_CTRL/set_point, factor")
    return {"zone": zid, "rumtype": r.room_type, "klasse": r.klass, "areal_m2": round(f.area, 1),
            "nøgletal": key_figures(f, r), "fund": out.items, "ok": out.ok}


def Ref_or(r: G.Rules):
    return G.Ref(G.SKOLE, "44") if r.category == "skole" else G.Ref(G.BVI, "56, 185")


def key_figures(f: ZoneFacts, r: G.Rules) -> dict:
    area = f.area or float("nan")
    p_max = max(f.persons) if f.persons else 0
    use = f.usage()
    d = {
        "personer_maks": round(p_max, 1),
        "brugstid": _usage_summary(f),
        "udstyr_W_m2": round(max(f.equipment_w) / area, 1) if f.equipment_w else 0,
        "belysning_W_m2": round(max(f.lighting_w) / area, 1) if f.lighting_w else 0,
        "ventilation_l_s": round(max(f.ventilation_ls), 1),
    }
    if f.person_heat_w is not None:
        d["varme_pr_person_W"] = round(f.person_heat_w)
    if p_max and use:
        d["ventilation_l_s_pr_person_min"] = round(min(f.ventilation_ls[i] / f.persons[i] for i in use if f.persons[i] > 0), 1)
    hs = [x for x in f.heating_setpoint if x is not None]
    if hs:
        d["varmesætpunkt_C"] = sorted({round(x, 1) for x in hs})
    vs = [x for x in f.venting_setpoint if x is not None]
    if vs:
        d["udluftningssætpunkt_C"] = sorted({round(x, 1) for x in vs})
    return d


def check_setup(model: Model, categories: set[str]) -> list[dict]:
    out = Findings()
    weather = model.weather_file()
    name = re.split(r"[\\/]", weather)[-1] if weather else ""
    if not re.search(r"dry", name, re.I):
        out.add("advarsel", "vejrfil", f"Vejrfilen '{name}' er ikke en DRY-fil. Vejledningerne kræver nyeste DRY (DRY2013).",
                next(iter(G.WEATHER_REF[c] for c in categories)))
    elif not re.search(r"2013|20[2-9]\d", name):
        out.add("advarsel", "vejrfil", f"Vejrfilen '{name}' ser ud til at være en ældre DRY. Vejledningerne kræver nyeste DRY (DRY2013).",
                next(iter(G.WEATHER_REF[c] for c in categories)))
    from bsim_mcp.adapter import weather as W
    mm = W.mismatch(model, model.path)
    if mm:
        loc, w = mm["location"], mm["weather"]
        out.add("advarsel", "placering",
                f"Modellens placering ({loc['station']}, {loc['latitude']:g}° N, {loc['longitude']:g}° Ø) passer ikke "
                f"med vejrfilen {mm['file']} ({w['station']}, {w['latitude']:g}° N, {w['longitude']:g}° Ø). BSim regner "
                "solens gang ud fra placeringen. BSim's GUI opdaterer den, når en vejrfil vælges; vælg vejrfilen igen "
                "eller brug set_weather.", "BSim-kildekode: TSBI5/SIMBUILD.CPP:507-520 og DISMDL/SITEDLG.CPP:893-899",
                "LOCATION = vejrfilens station")
    co2 = model.outdoor_co2()
    if abs(co2 - G.CO2_OUTDOOR_PPM) > 0.5:
        out.add("advarsel", "CO₂ ude", f"Udeniveauet for CO₂ er {co2:g} ppm (værdien fra BSim 7.16-modeller). Vejledningernes "
                f"grænser og nye BSim-modeller bruger {G.CO2_OUTDOOR_PPM} ppm.", G.CO2_REF["erhverv"], "SITE/co2 = 400")
    p = model.project()
    start, end = p.get("start", ""), p.get("end", "")
    if not (start.endswith(".1.1") and end.endswith(".12.31")):
        out.add("advarsel", "periode", f"Perioden er {start} - {end}. Vejledningerne vurderer alle 8760 timer (1.1-31.12).",
                G.Ref(G.BVI, "57"), "DIS_PROJECT/end_time = <år>.12.31")
    return out.items


# ---- results ---------------------------------------------------------------------------------------

def check_results(results, model: Model, zone: ZoneInfo, room_type: str, klass: str | None = None,
                  holiday_weeks: list[int] | None = None, facts: ZoneFacts | None = None) -> dict:
    """Hours above the upper limit (and +1 °C) per period, in the usage time, and CO₂."""
    r = G.Rules.of(room_type, klass)
    cols = {c.variable: c for c in results.columns if c.object == zone.id}
    var = "TopMean" if "TopMean" in cols else "Top" if "Top" in cols else None
    out: dict = {"zone": zone.id, "rumtype": r.room_type, "klasse": r.klass}
    if var is None:
        out["fejl"] = "Hverken TopMean eller Top er i resultaterne. Kør igen med variables=['TopMean', 'Co2']."
        return out
    notes = []
    if var == "Top":
        notes.append("TopMean mangler; Top (øjebliksværdi) er brugt. Vejledningen vurderer på TopMean.")
    facts = facts or zone_facts(model, zone, results.times[0][0] if results.times else None)
    occ = {(h.month, h.day, h.hour) for h, p in zip(facts.hours, facts.persons) if p > 0}
    holiday = set(holiday_weeks or [])
    if r.category == "bolig":
        base = lambda t: True
    elif occ:
        base = lambda t: (t[1], t[2], t[3]) in occ
    else:
        base = lambda t: True
        notes.append("Zonen har ingen personer, så brugstiden er ukendt. Alle timer er talt med, og de tilladte "
                     "timer er ikke vurderet, fordi de gælder brugstiden. Tilføj personer for at få en vurdering.")

    def in_use(t) -> bool:
        if holiday and week_and_weekday(date(t[0], t[1], t[2]))[0] in holiday:
            return False
        return base(t)
    temps = cols[var].values
    count = {"apr-okt": [0, 0, 0], "nov-mar": [0, 0, 0]}  # hours in use, > upper, > upper+1
    below = 0
    for t, v in zip(results.times, temps):
        if not in_use(t):
            continue
        per = G.PERIOD_OF_MONTH[t[1]]
        lo, hi = r.temperature[per]
        key = "apr-okt" if 4 <= t[1] <= 10 else "nov-mar"
        count[key][0] += 1
        count[key][1] += v > hi
        count[key][2] += v > hi + 1
        below += v < lo
    tol = dict(G.TOLERANCE[r.category])
    if r.category == "bolig" and r.klass == "skaerpet":
        tol["nov-mar"] = (50, None)
    days = {h.weekday for h, p in zip(facts.hours, facts.persons) if p > 0}
    if r.category != "bolig" and days & {6, 7}:
        tol = dict(G.TOLERANCE_7DAYS)
        notes.append("Brug alle ugens dage: tolerancen for 7-dages uge (140/35 og 70/14 timer) er brugt.")
    usage_known = r.category == "bolig" or bool(occ)
    periods = {}
    worst = "ok" if usage_known else "ikke vurderet"
    for key, (n, above, above1) in count.items():
        limits = tol.get(key)
        entry = {"timer_i_brug": n, "over_grænse": above, "over_grænse_plus_1": above1}
        if limits and not usage_known:
            entry["status"] = "ikke vurderet"
        elif limits:
            l0, l1 = limits
            if key == "apr-okt" and holiday:
                l0 -= G.HOLIDAY_DEDUCTION[0] * len(holiday)
                l1 = l1 - G.HOLIDAY_DEDUCTION[1] * len(holiday) if l1 is not None else None
            entry["tilladt"] = [l0, l1]
            bad = above > l0 or (l1 is not None and above1 > l1)
            entry["status"] = "fejl" if bad else "ok"
            worst = "fejl" if bad else worst
        periods[key] = entry
    out.update({"variabel": var, "øvre_grænser_C": {k: v[1] for k, v in r.temperature.items()},
                "perioder": periods, "status": worst, "timer_under_nedre_grænse": below,
                "kilde": str(G.TOLERANCE_REF[r.category])})
    heat = _heating_shortfall(results, cols, var, facts)
    if heat:
        out["varme"] = heat
    if holiday:
        notes.append(f"Uge {', '.join(map(str, sorted(holiday)))} er taget ud af brugstiden, og tolerancen er nedsat "
                     "med 8 og 3 timer pr. uge. Vejledningerne anbefaler også at vise resultatet med hele sommeren.")
    if "Co2" in cols and r.category != "bolig" and occ:
        # The limits are stated at 400 ppm outdoors. Models from BSim 7.16 use 350 (SITE/co2), so the
        # limit is applied as the excess over the model's own outdoor level.
        limit = G.CO2_MAX_PPM[(r.category, r.klass)]
        allvals = cols["Co2"].values
        outdoor = model.outdoor_co2()
        excess = limit - G.CO2_OUTDOOR_PPM
        if abs(outdoor - G.CO2_OUTDOOR_PPM) > 0.5:
            notes.append(f"Modellen bruger {outdoor:g} ppm ude (SITE/co2, som i BSim 7.16); grænsen er brugt som "
                         f"{excess} ppm over ude. Sæt SITE/co2 = 400 for at regne som vejledningen.")
        co2 = [v for t, v in zip(results.times, allvals) if in_use(t)]
        if co2:
            n_over = sum(1 for v in co2 if v - outdoor > excess)
            out["co2"] = {"maks_ppm": round(max(co2)), "udeniveau_ppm": round(outdoor),
                          "grænse": f"{limit} ppm ved 400 ppm ude = {excess} ppm over ude",
                          "timer_over": n_over, "status": "fejl" if n_over else "ok", "kilde": str(G.CO2_REF[r.category])}
            if n_over:
                out["status"] = "fejl"
            if max(co2) - outdoor < 50:
                notes.append("CO₂ stiger næsten ikke over udeniveau; tjek personernes CO₂-afgivelse (PEOPLE/person_co2).")
    if notes:
        out["noter"] = notes
    return out


def available_heating_kw(curve: list, t_out: float) -> float:
    """Heating power BSim makes available at outdoor temperature t_out (TSBI5/SIMREG.CPP:401-410).

    f0 = (te_min - t_out) / (te_min - design_temp), at least 0;
    available = min_power + f0 * (max_power - min_power), clipped to [min_power, max_power], times factor.
    """
    total = 0.0
    for mx, mn, te_min, design in curve:
        f0 = max(0.0, (te_min - t_out) / (te_min - design)) if te_min != design else 1.0
        total += min(max(mn + f0 * (mx - mn), mn), mx)
    return total


def _heating_shortfall(results, cols: dict, var: str, facts: ZoneFacts, margin: float = 2.0) -> dict | None:
    """Hours where the heating is scheduled but the room stays more than `margin` K below the set point.

    Many such hours mean the heating cannot keep up (max_power too small) or is controlled wrongly.
    Top is used when available: TopMean is a running mean and lags the heating.
    """
    temp_var = "Top" if "Top" in cols else var
    ext = next((c for c in results.columns if c.variable == "ExtTmp"), None)
    index = {(h.month, h.day, h.hour): i for i, h in enumerate(facts.hours)}
    q = cols.get("qHeating")
    on, short, at_max = 0, 0, 0
    lowest = None
    for k, (t, v) in enumerate(zip(results.times, cols[temp_var].values)):
        i = index.get((t[1], t[2], t[3]))
        sp = facts.heating_setpoint[i] if i is not None else None
        if sp is None:
            continue
        on += 1
        if v < sp - margin:
            short += 1
            lowest = v if lowest is None else min(lowest, v)
            avail = available_heating_kw(facts.heating_curve[i], ext.values[k]) if ext else facts.heating_kw
            if q is not None and avail > 0 and q.values[k] >= 0.95 * avail:
                at_max += 1
    if not on or short < 50:
        return None
    area = facts.area
    w_m2 = facts.heating_kw * 1000 / area if area > 0 else None
    text = (f"{short} af {on} timer med varme tændt er rummet mere end {margin:g} °C under sætpunktet "
            f"(laveste {temp_var} {_fmt(lowest)} °C).")
    if at_max:
        text += (f" Varmen giver alt, hvad den kan, i {at_max} af dem (BSim sænker effekten med udetemperaturen "
                 "mellem HEATING_CTRL/design_temp og te_min), så anlægget er for lille")
        text += f" (max_power {_fmt(facts.heating_kw, 2)} kW" + (f" = {_fmt(w_m2, 0)} W/m²)." if w_m2 else ").")
    else:
        text += " Tjek varmeanlæggets størrelse og styring."
    return {"status": "advarsel", "fund": text, "timer_under_sætpunkt": short, "timer_fuld_effekt": at_max,
            "varmeeffekt_kW": round(facts.heating_kw, 2),
            "ret": "HEATING/max_power (kW ved unit = 0, W/m² ved unit = 1) eller HEATING_CTRL"}
