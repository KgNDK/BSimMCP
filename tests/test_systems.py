"""add_system and set_control: every BSim system type and every control the simulation accepts
(docs/bsim-systems.md), from nothing or into BSim 8.26's empty placeholders."""

import shutil
from pathlib import Path

import pytest
from lxml import etree

from bsim_mcp import server
from bsim_mcp.adapter import system_catalog as C
from bsim_mcp.adapter.model import Model, field_text, next_version_path
from bsim_mcp.adapter.results import read_results

from conftest import EXAMPLES

Z = "ThermalZone183"   # Testroom: windows S2 and E1, floor Construction6 (one layer), zone 351 next door


def _copy(tmp_path: Path, name: str = "Testroom.disxml") -> Path:
    d = tmp_path / "in"
    d.mkdir(exist_ok=True)
    shutil.copy2(EXAMPLES / name, d / name)
    if name.endswith(".disxml"):
        shutil.copy2(EXAMPLES / "SBIDATA.disdb", d / "SBIDATA.disdb")
    return d / name


def _ok(r):
    assert r["ok"], r
    return r["output"]


def _system(m: Model, label: str):
    s = m.by_rid(label.split()[0])
    comp = m.refs(s, "has_component")[0]
    sc = m.refs(s, "has_schedule")[0]
    return s, comp, m.refs(sc, "has_control")[0], m.refs(sc, "has_time_definition")[0]


def _ref_points(path: str) -> str:
    """Two reference points with daylight factors for window S2, as BSim's daylight calculation
    writes them (hand-made here, only to exercise BLIND_CTRL and GLARE_CTRL)."""
    m = Model.load(path)
    win = next(w for w in m.objects("WINDOOR") if field_text(w, "id") == "S2")
    rps = []
    for i, (z, nz) in enumerate(((0.85, 1), (1.2, 0)), 1):
        rp = etree.Element("REF_POINT", rid=f"#{m._next_rid()}")
        for k, v in (("id", f"RP{i}"), ("x", "1"), ("y", "1"), ("z", str(z)), ("nx", "0"), ("ny", str(1 - nz)),
                     ("nz", str(nz))):
            etree.SubElement(rp, k).text = v
        m._append_object(rp)
        rps.append(rp.get("rid"))
        sl = etree.Element("SOLAR_LIGHT_FACTOR", rid=f"#{m._next_rid()}")
        for k, v in (("id", f"SLF{i}"), ("sf1", "2"), ("sf2", "1"), ("sf3", "0.5"), ("has_ref_point", rp.get("rid")),
                     ("belong_to", win.get("rid"))):
            etree.SubElement(sl, k).text = v
        m._append_object(sl)
    m.by_rid("#2").find("has_refpoint").text = " ".join(rps)
    out = next_version_path(Path(path))
    m.save_as(out)
    return str(out)


# Each case: steps on Testroom, then (variable, object) that must not be all zero after a BSimCLI run.
PEOPLE = ("add_system", (Z, "people", {"number_of_people": 2}), {})
HEAT = ("add_system", (Z, "heating", {"max_power": 2, "set_point": 20}), {})
FLOOR = ("set_construction", ("23.10.10", ["Construction6"]), {})   # concrete + insulation: 2 layers
CASES = {
    "people": ([PEOPLE], [("qPeople", Z), ("Co2", Z)]),
    "equipment": ([("add_system", (Z, "equipment", {"heat_load": 0.3}), {})], [("qEquipment", Z)]),
    "infiltration": ([("add_system", (Z, "infiltration", {"basic_air_change": 0.5}), {})], [("qInfilt", Z)]),
    "moisture": ([("add_system", (Z, "moisture", {"load": 0.5}), {})], [("xLoad", Z)]),
    "lighting/light": ([("add_system", (Z, "lighting", {"general": 0.2}), {})], [("qLighting", Z)]),
    "lighting/daylight": ([("set_value", ("/DIS2/WINDOOR[id='S2']/sf1", "2"), {}),
                           ("add_system", (Z, "lighting", {"general": 0.2}), {"control": "daylight"})],
                          [("qLighting", Z)]),
    "heating/thermostat": ([HEAT], [("qHeating", Z)]),
    "heating/floor-surface": ([("add_system", (Z, "heating", {"max_power": 2, "set_point": 20,
                                                              "destination": "Construction6"}), {"control": "floor"})],
                              [("qHeating", Z)]),
    "heating/floor-layer": ([FLOOR, ("add_system", (Z, "heating", {"max_power": 2, "set_point": 20, "layer": 1,
                                                                   "destination": "Construction6"}),
                                     {"control": "floor"})], [("qHeating", Z)]),
    "cooling/thermostat": ([("add_system", (Z, "cooling", {"max_power": -2, "set_point": 25}), {})], [("qCooling", Z)]),
    "cooling/fan_coil": ([("add_system", (Z, "cooling", {"max_power": -2, "set_point": 25}), {"control": "fan_coil"})],
                         [("qCooling", Z)]),
    "venting/empirical": ([("add_system", (Z, "venting", {"basic_air_change": 3}), {})], [("qVenting", Z)]),
    "venting/natural": ([("set_value", ("/DIS2/WINDOOR[id='S2']/a_frac", "0.5"), {}),
                         ("add_system", (Z, "venting", {"basic_air_change": 3, "natvent": 2, "max_wind": 15}), {})],
                        [("qVenting", Z), ("VentOfrac", "S2")]),
    "mixing": ([("add_system", (Z, "mixing", {"air_flow": 0.05, "air_source": "ThermalZone351"}), {})], [("qMixing", Z)]),
    "floor_heating": ([FLOOR, ("add_system", (Z, "floor_heating", {"destination": "Construction6", "layer": 1}), {})],
                      [("WaterTempSupply", "Construction6"), ("qHeatCool", "Construction6")]),
    "heat_pump": ([HEAT, ("add_system", (Z, "heat_pump", {"nom_eff": 3, "nom_cop": 3.5}), {})],
                  [("qHeatPump", Z), ("qHeatPumpEl", Z)]),
    "shading/shading": ([("add_system", ("S2", "shading"), {})], [("SolarShd", "S2")]),
    "shading/sensor": ([("add_system", ("S2", "shading"), {"control": "sensor"})], [("SolarShd", "S2")]),
    "shading/blind": ([("ref_points", (), {}), ("add_system", ("S2", "shading", {"has_ref_point": "RP1",
                                                                                 "has_shading_type": "SH_VB"}),
                                                {"control": "blind"})], [("SolarShd", "S2"), ("vbAngle", "S2")]),
    "shading/glare": ([("ref_points", (), {}), ("add_system", ("S2", "shading", {"rp_eye": "RP1", "rp_work": "RP2"}),
                                                {"control": "glare"})], [("SolarShd", "S2")]),
    "shading/zone": ([("add_system", (Z, "shading"), {})], [("SolarShd", "S2"), ("SolarShd", "E1")]),
    "shutter": ([("add_system", ("S2", "shutter", {"temp_limit": 10}), {"hours": "18-24 1-6"})], [("Shutter", "S2")]),
}
for _v in ("zone_temp", "inlet", "vav", "vav2", "moisture", "night_cool", "rac", "nvvk"):
    CASES[f"ventilation/{_v}"] = ([PEOPLE, ("add_system", (Z, "ventilation", {
        "supply": 0.05, **({"min_supply_ratio": 0.5} if _v == "rac" else {})}), {"control": _v})], [("InVol", Z)])


def _build(tmp_path, steps) -> str:
    p = str(_copy(tmp_path))
    for fn, args, kw in steps:
        p = _ref_points(p) if fn == "ref_points" else _ok(getattr(server, fn)(p, *args, **kw))
    return p


def test_every_kind_and_control_is_in_a_case():
    covered = {(c.split("/")[0], C.KINDS[c.split("/")[0]].controls[0].tag if "/" not in c else None) for c in CASES}
    for key, kind in C.KINDS.items():
        for ctrl in kind.controls:
            name = f"{key}/{ctrl.aliases[0]}"
            assert name in CASES or key in CASES or any(n.startswith(f"{key}/") and ctrl.aliases[0] in n
                                                         for n in CASES), name
    assert covered


@pytest.mark.parametrize("case", sorted(CASES))
def test_builds_a_valid_model(tmp_path, case):
    p = _build(tmp_path, CASES[case][0])
    assert Model.load(p).validate() == []


def test_fills_the_v8_placeholder(tmp_path):
    src = _copy(tmp_path, "Testroom_8.26.12.1.bsimxml")
    before = src.read_bytes()
    r = server.add_system(str(src), Z, "personer", {"number_of_people": 2})
    assert r["ok"], r
    assert src.read_bytes() == before
    assert r["filled_placeholder"] and r["system"].startswith("#135 ")  # the placeholder, kept
    m = Model.load(r["output"])
    s, comp, ctrl, td = _system(m, r["system"])
    assert field_text(s, "active") == "1"
    assert comp.tag == "PEOPLE_LOAD" and field_text(comp, "number_of_people") == "2"
    assert field_text(comp, "people_type") == "#247"  # the model's own person type
    assert ctrl.tag == "DAY_PROFILE" and [field_text(td, f) for f in ("hour", "day", "month")] == ["9-17", "1-5", "1-12"]
    assert m.validate() == []
    assert field_text(m.by_rid("#5"), "has_service") == field_text(Model.load(src).by_rid("#5"), "has_service")


def test_new_system_and_person_type(tmp_path):
    src = _copy(tmp_path)
    r = server.add_system(str(src), Z, "people", {"number_of_people": 3, "person_heat": 0.12})
    m = Model.load(_ok(r))
    s, comp, _, _ = _system(m, r["system"])
    assert s.get("rid") in field_text(m.by_rid("#5"), "has_service").split()
    person = m.refs(comp, "people_type")[0]
    assert [f.tag for f in person] == ["id", "person_heat", "person_moist", "protect", "person_co2", "person_lat_heat"]
    assert field_text(person, "person_heat") == "0.12"


def test_new_objects_follow_the_models_own_field_list(tmp_path):
    src = _copy(tmp_path, "Testroom_8.26.12.1.bsimxml")
    m = Model.load(src)
    for f in ("person_co2", "person_lat_heat"):   # a person type from an older BSim
        el = m.by_rid("#247").find(f)
        el.getparent().remove(el)
    old = tmp_path / "old.bsimxml"
    m.save_as(old)
    r = server.add_system(str(old), Z, "people", {"number_of_people": 1, "person_heat": 0.08})
    m2 = Model.load(_ok(r))
    new = m2.refs(_system(m2, r["system"])[1], "people_type")[0]
    assert [f.tag for f in new] == ["id", "person_heat", "person_moist", "protect"]


def test_ventilation_parts_and_role_values(tmp_path):
    r = server.add_system(str(_copy(tmp_path)), Z, "ventilation",
                          {"supply": 0.04, "has_output_fan/pressure_rise": 500, "max_heat": 0.85}, control="vav")
    m = Model.load(_ok(r))
    _, comp, ctrl, _ = _system(m, r["system"])
    fin, fout = m.refs(comp, "has_input_fan")[0], m.refs(comp, "has_output_fan")[0]
    assert field_text(fin, "supply") == field_text(fout, "supply") == "0.04"
    assert field_text(fin, "pressure_rise") == "900" and field_text(fout, "pressure_rise") == "500"
    assert field_text(m.refs(comp, "has_recovery_unit")[0], "max_heat") == "0.85"
    assert ctrl.tag == "VAV_CTRL" and field_text(ctrl, "inlet_air_hum") == "0.007"


def test_floor_heating_water_data_and_night_cooling_time(tmp_path):
    p = _build(tmp_path, [FLOOR])
    r = server.add_system(p, Z, "floor_heating", {"destination": "Construction6", "layer": 1,
                                                 "cool_data/set_point": 25, "heat_data/max_water_temp": 35})
    m = Model.load(_ok(r))
    _, _, ctrl, _ = _system(m, r["system"])
    heat, cool = m.refs(ctrl, "heat_data")[0], m.refs(ctrl, "cool_data")[0]
    assert field_text(heat, "max_water_temp") == "35" and field_text(cool, "set_point") == "25"
    assert field_text(cool, "max_water_temp") == "23"   # the GUI's cooling curve
    r = server.add_system(str(_copy(tmp_path)), Z, "ventilation", {"supply": 0.05}, control="night_cool")
    assert r["time"]["hour"] == "1-7 23-24" and r["time"]["day"] == "1-7"


def test_heat_pump_makes_the_design_parameters(tmp_path):
    r = server.add_system(str(_copy(tmp_path)), Z, "heat_pump", {"nom_eff": 3, "nom_cop": 3.5, "tu": -15})
    m = Model.load(_ok(r))
    dp = m.refs(m.objects("DIS_PROJECT")[0], "has_design_parm")[0]
    assert dp.tag == "DESIGN_PARM" and field_text(dp, "tu") == "-15" and field_text(dp, "ti") == "20"
    hp = _system(m, r["system"])[1]
    assert field_text(m.refs(hp, "heating")[0], "nom_cop") == "3.5"
    assert field_text(m.refs(hp, "dhw")[0], "nom_cop") == "0"


def test_window_systems_on_every_external_window_of_a_zone(tmp_path):
    r = server.add_system(str(_copy(tmp_path)), Z, "shading", {"coefficient": 0.3})
    p = _ok(r)
    assert [w.split()[-1] for w in r["windows"]] == ["S2", "E1"] and len(r["system"]) == 2
    m = Model.load(p)
    for w in ("S2", "E1"):
        win = next(x for x in m.objects("WINDOOR") if field_text(x, "id") == w)
        assert m.refs(win, "has_service")[0].tag == "SYSTEM"
    r = server.add_system(p, "S2", "shading")
    assert not r["ok"] and "already has a shading system" in r["error"]


def test_time_and_control_values(tmp_path):
    src = _copy(tmp_path)
    r = server.add_system(str(src), Z, "heating", {"max_power": 2, "set_point": 21}, hours="7-18", days="1-5",
                          name="Radiatorer")
    m = Model.load(_ok(r))
    s, _, ctrl, td = _system(m, r["system"])
    assert field_text(s, "id") == "Radiatorer" and field_text(ctrl, "set_point") == "21"
    assert field_text(td, "hour") == "7-18" and field_text(td, "day") == "1-5"
    r2 = server.add_system(r["output"], "ThermalZone351", "heating", {"max_power": 2, "set_point": 20},
                           hours="7-18", days="1-5")
    assert r2["time"]["reused"] and r2["time"]["object"] == r["time"]["object"]


def test_room_name_finds_its_zone(tmp_path):
    src = _copy(tmp_path)
    room = field_text(Model.load(src).by_rid("#2"), "id")
    r = server.add_system(str(src), room, "equipment", {"heat_load": 0.1})
    assert r["ok"] and r["zone"].startswith("#5 "), r


@pytest.mark.parametrize("kind,values,kw,error", [
    ("equipment", {}, {}, "needs heat_load"),
    ("equipment", {"heat_load": "0,3"}, {}, "decimal point"),
    ("equipment", {"heat_load": 0.3, "colour": 1}, {}, "not a field"),
    ("heating", {"max_power": 2}, {}, "needs set_point"),
    ("cooling", {"max_power": 2, "set_point": 25}, {}, "negative"),
    ("people", {"number_of_people": 1}, {"hours": "17-9"}, "backwards"),
    ("equipment", {"heat_load": 0.3}, {"profile": "0%1-24"}, "0 %"),
    ("lighting", {"general": 0.1}, {"profile": "100%9-17"}, "no day profile"),
    ("lighting", {"general": 0.1}, {"control": "daylight"}, "daylight factors"),
    ("lighting", {"general": 0.1}, {"control": "vav"}, "takes the control(s)"),
    ("ventilation", {"supply": 0.05}, {"control": "rac"}, "min_supply_ratio"),
    ("ventilation", {"supply": 0.05, "pressure_rise": 500, "control/max_factor": 2}, {}, "not a field"),
    ("floor_heating", {"destination": "Construction6", "layer": 1}, {}, "has 1 layer(s)"),
    ("floor_heating", {"destination": "Construction188", "layer": 1}, {}, "does not bound zone"),
    ("heating", {"max_power": 2, "set_point": 20}, {"control": "floor"}, "needs destination"),
    ("mixing", {"air_flow": 0.05, "air_source": Z}, {}, "the zone itself"),
    ("mixing", {"air_flow": 0.05, "air_source": "Construction6"}, {}, "must point at"),
    ("moisture", {"evap_model": 1}, {}, "needs water"),
    ("moisture", {}, {}, "needs load"),
    ("shading", {}, {"control": "blind"}, "REF_POINT"),
    ("window opening", {}, {}, "natvent"),
    ("sauna", {}, {}, "Unknown system kind"),
])
def test_refused(tmp_path, kind, values, kw, error):
    src = _copy(tmp_path)
    where = "S2" if kind == "shading" else Z
    r = server.add_system(str(src), where, kind, values, **kw)
    assert not r["ok"] and error in r["error"], r
    assert list(src.parent.glob("*__v*")) == []


def test_refused_when_the_zone_has_one_unless_asked(tmp_path):
    src = _copy(tmp_path, "Office2.disxml")
    r = server.add_system(str(src), "ThermalZone246", "lighting", {"general": 0.2})
    assert not r["ok"] and "already has a lighting system" in r["error"]
    r = server.add_system(str(src), "ThermalZone246", "lighting", {"general": 0.2}, also_if_present=True)
    assert len(field_text(Model.load(_ok(r)).by_rid("#9"), "has_service").split()) == 6


def test_gives_a_people_system_its_missing_person_type(tmp_path):
    # Office2: PEOPLE_LOAD with people_type = $ and no PEOPLE in the model (check_model: fejl)
    r = server.add_system(str(_copy(tmp_path, "Office2.disxml")), "ThermalZone246", "people")
    assert r["ok"] and r["repaired"], r
    m = Model.load(r["output"])
    person = m.refs(m.by_rid("#688"), "people_type")[0]
    assert person.tag == "PEOPLE" and field_text(person, "person_heat") == "0.1"
    assert field_text(m.by_rid("#688"), "number_of_people") == "0.1"  # untouched
    assert "people_type = $" not in str(server.check_model(r["output"], room_types={"ThermalZone246": "kontor"}))


def test_set_control_switches_and_adds_schedules(tmp_path):
    p = str(_copy(tmp_path, "Office2.disxml"))
    r = server.set_control(p, "Ventilation", "vav", {"co2_set_point": 800})
    p = _ok(r)
    m = Model.load(p)
    sched = m.refs(m.by_rid("#305"), "has_schedule")
    assert [m.refs(s, "has_control")[0].tag for s in sched] == ["VAV_CTRL"]
    assert not m.objects("ZONE_TEMP_CTRL")       # the old control, used by nothing else, is gone
    r = server.set_control(p, "Heating", None, {"set_point": 17}, new_schedule=True, hours="1-6 23-24", days="1-7")
    m = Model.load(_ok(r))
    first = m.refs(m.by_rid("#301"), "has_schedule")[0]
    assert field_text(m.refs(first, "has_control")[0], "set_point") == "17"
    assert field_text(m.refs(first, "has_time_definition")[0], "hour") == "1-6 23-24"
    assert len(m.refs(m.by_rid("#301"), "has_schedule")) == 3


@pytest.mark.parametrize("args,kw,error", [
    (("Heating", "vav"), {}, "takes the control(s)"),
    (("Heating", "thermostat", {"set_point": 21}), {"schedule": 9}, "schedule must be 1-2"),
    (("Heating", None, {"set_point": 17}), {"new_schedule": True}, "needs its time"),
    (("Heating", None, {"set_point": 17}), {"hours": "1-6"}, "set_schedule"),
    (("Heating", "thermostat"), {}, "needs set_point"),
    (("ThermalZone246", "vav"), {}, "No single SYSTEM"),
])
def test_set_control_refused(tmp_path, args, kw, error):
    r = server.set_control(str(_copy(tmp_path, "Office2.disxml")), *args, **kw)
    assert not r["ok"] and error in r["error"], r


@pytest.mark.bsim
@pytest.mark.parametrize("case", sorted(CASES))
def test_real_run(real_cli, tmp_path, case):
    steps, want = CASES[case]
    p = _build(tmp_path, steps)
    d = server.run_simulation(p, variables=[f"{v}({o})" for v, o in want])
    assert d["ok"] and d["status"] == "OK", d
    res = read_results(next(Path(d["run_dir"]).glob("*_res.txt")))
    cols = {(c.variable, c.object): c.values for c in res.columns}
    for v, o in want:
        assert any(abs(x) > 1e-6 for x in cols[(v, o)]), f"{v}({o}) is zero all year"


def test_week_schedule_replaces_the_schedules_in_order(tmp_path):
    p = str(_copy(tmp_path, "Office2.disxml"))
    r = server.set_week_schedule(p, "Heating", [{"hours": "1-6 23-24", "values": {"set_point": 17}},
                                               {"values": {"set_point": 21}}], close_weeks="28-31")
    m = Model.load(_ok(r))
    scheds = m.refs(m.by_rid("#301"), "has_schedule")
    ctrls = [m.refs(s, "has_control")[0] for s in scheds]
    assert [field_text(c, "set_point") for c in ctrls] == ["17", "21"]
    assert field_text(ctrls[0], "design_temp") == "-12"           # the old control's values kept
    tds = [m.refs(s, "has_time_definition")[0] for s in scheds]
    assert [field_text(t, "week") for t in tds] == ["1-27 32-53"] * 2 and field_text(tds[0], "month") == ""
    assert [x["hours_per_year"] for x in r["periods"]] == [2696, 5392]
    assert m.by_rid("#693") is None   # the old time definition, used by nothing else
    assert m.validate() == []


def test_week_schedule_profiles_controls_and_reuse(tmp_path):
    p = _build(tmp_path, [PEOPLE, ("add_system", (Z, "ventilation", {"supply": 0.05}), {})])
    m = Model.load(p)
    people = next(s for s in m.objects("SYSTEM") if field_text(s, "system_type") == ".PEOP_SYS.").get("rid")
    vent = next(s for s in m.objects("SYSTEM") if field_text(s, "system_type") == ".VENTILATION_SYS.").get("rid")
    r = server.set_week_schedule(p, people, [{"days": "1-5", "hours": "9-17", "profile": "100%9-12 50%13 100%14-17"},
                                             {"days": "6", "hours": "11-15", "profile": "50%11-15"}])
    assert [x["hours_per_year"] for x in r["periods"]] == [2340, 265], r
    r = server.set_week_schedule(r["output"], vent, [
        {"control": "night_cool", "hours": "1-6 23-24", "months": "5-9", "values": {"top_set_point": 22}},
        {"days": "1-5", "hours": "8-18"}])
    m = Model.load(_ok(r))
    ctrls = [m.refs(s, "has_control")[0].tag for s in m.refs(m.by_rid(vent), "has_schedule")]
    assert ctrls == ["NIGHT_COOL_CTRL", "ZONE_TEMP_CTRL"] and r["periods"][1].get("reused")
    assert m.validate() == []


@pytest.mark.parametrize("periods,error", [
    ([], "list of periods"),
    ([{"day": "1-5"}], "unknown key"),
    ([{"days": "1-5", "profile": "0%1-24"}], "0 %"),
    ([{"days": "1-5", "control": "vav"}], "takes the control(s)"),
    ([{"hours": "17-9", "profile": "100%9-17"}], "backwards"),
])
def test_week_schedule_refused(tmp_path, periods, error):
    r = server.set_week_schedule(str(_copy(tmp_path, "Office2.disxml")), "PeopleLoad", periods)
    assert not r["ok"] and error in r["error"], r


def test_week_schedule_flags_a_period_that_never_runs(tmp_path):
    r = server.set_week_schedule(str(_copy(tmp_path, "Office2.disxml")), "Heating", [{"days": "1-7"}, {"days": "6-7"}])
    assert r["ok"] and "Period 2 never runs" in " ".join(r["notes"]), r


@pytest.mark.bsim
def test_week_schedule_real_run(real_cli, tmp_path):
    p = _build(tmp_path, [PEOPLE])
    people = next(s for s in Model.load(p).objects("SYSTEM") if field_text(s, "system_type") == ".PEOP_SYS.")
    p = _ok(server.set_week_schedule(p, people.get("rid"), [{"days": "1-5", "hours": "9-17", "profile": "100%9-17"},
                                                           {"days": "6", "hours": "11-15", "profile": "50%11-15"}]))
    d = server.run_simulation(p, variables=[f"qPeople({Z})"])
    assert d["ok"] and d["status"] == "OK", d
    q = next(c.values for c in read_results(next(Path(d["run_dir"]).glob("*_res.txt"))).columns
             if c.variable == "qPeople")
    full = max(q)
    assert full > 0 and any(abs(x - full / 2) < 1e-4 for x in q)   # Saturday at 50 %
