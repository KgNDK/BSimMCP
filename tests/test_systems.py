"""add_system: a system with component, control, time and person type, from nothing or into
BSim 8.26's empty placeholders (docs/bsim-systems.md)."""

import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter.model import Model, field_text

from conftest import EXAMPLES


def _copy(tmp_path: Path, name: str) -> Path:
    d = tmp_path / "in"
    d.mkdir(exist_ok=True)
    shutil.copy2(EXAMPLES / name, d / name)
    if name.endswith(".disxml"):
        shutil.copy2(EXAMPLES / "SBIDATA.disdb", d / "SBIDATA.disdb")
    return d / name


def _system(m: Model, rid: str):
    s = m.by_rid(rid.split()[0])
    comp = m.refs(s, "has_component")[0]
    sc = m.refs(s, "has_schedule")[0]
    return s, comp, m.refs(sc, "has_control")[0], m.refs(sc, "has_time_definition")[0]


def test_fills_the_v8_placeholder(tmp_path):
    src = _copy(tmp_path, "Testroom_8.26.12.1.bsimxml")
    before = src.read_bytes()
    r = server.add_system(str(src), "ThermalZone183", "personer", {"number_of_people": 2})
    assert r["ok"], r
    assert src.read_bytes() == before
    assert r["filled_placeholder"] and r["system"].startswith("#135 ")  # the placeholder, kept
    m = Model.load(r["output"])
    s, comp, ctrl, td = _system(m, r["system"])
    assert field_text(s, "active") == "1"
    assert comp.tag == "PEOPLE_LOAD" and field_text(comp, "number_of_people") == "2"
    assert field_text(comp, "people_type") == "#247"  # the model's own person type
    assert ctrl.tag == "DAY_PROFILE" and td.tag == "TIME_DEFINITION"
    assert [field_text(td, f) for f in ("hour", "day", "month")] == ["9-17", "1-5", "1-12"]
    assert m.validate() == []
    zone = m.by_rid("#5")
    assert field_text(zone, "has_service") == field_text(Model.load(src).by_rid("#5"), "has_service")


def test_new_system_in_a_model_without_systems(tmp_path):
    src = _copy(tmp_path, "Testroom.disxml")
    r = server.add_system(str(src), "ThermalZone183", "people", {"number_of_people": 3, "person_heat": 0.12})
    assert r["ok"], r
    assert not r["filled_placeholder"]
    m = Model.load(r["output"])
    s, comp, _, _ = _system(m, r["system"])
    assert s.get("rid") in field_text(m.by_rid("#5"), "has_service").split()
    person = m.refs(comp, "people_type")[0]
    assert [f.tag for f in person] == ["id", "person_heat", "person_moist", "protect", "person_co2", "person_lat_heat"]
    assert field_text(person, "person_heat") == "0.12"
    assert field_text(s, "system_type") == ".PEOP_SYS." and m.validate() == []


def test_new_objects_follow_the_models_own_field_list(tmp_path):
    # A person type from an older BSim (no CO2 fields): a new one must look the same.
    src = _copy(tmp_path, "Testroom_8.26.12.1.bsimxml")
    m = Model.load(src)
    for f in ("person_co2", "person_lat_heat"):
        el = m.by_rid("#247").find(f)
        el.getparent().remove(el)
    old = tmp_path / "old.bsimxml"
    m.save_as(old)
    r = server.add_system(str(old), "ThermalZone183", "people", {"number_of_people": 1, "person_heat": 0.08})
    assert r["ok"], r
    m2 = Model.load(r["output"])
    new = m2.refs(_system(m2, r["system"])[1], "people_type")[0]
    assert [f.tag for f in new] == ["id", "person_heat", "person_moist", "protect"]


@pytest.mark.parametrize("kind,values,control", [
    ("equipment", {"heat_load": 0.2}, "DAY_PROFILE"),
    ("lighting", {"general": 0.1}, "LIGHT_CTRL"),
    ("infiltration", {"basic_air_change": 0.3}, "DAY_PROFILE"),
    ("cooling", {"max_power": -1.5}, "HEATING_CTRL"),
    ("venting", {"basic_air_change": 2}, "VENTING_CTRL"),
    ("ventilation", {"supply": 0.03}, "ZONE_TEMP_CTRL"),
])
def test_every_kind(tmp_path, kind, values, control):
    src = _copy(tmp_path, "Testroom.disxml")
    r = server.add_system(str(src), "ThermalZone183", kind, values)
    assert r["ok"], r
    m = Model.load(r["output"])
    _, comp, ctrl, _ = _system(m, r["system"])
    assert ctrl.tag == control and m.validate() == []
    if kind == "ventilation":
        fans = m.refs(comp, "has_input_fan") + m.refs(comp, "has_output_fan")
        assert [f.tag for f in fans] == ["FAN", "FAN"] and field_text(fans[0], "supply") == "0.03"
        assert m.refs(comp, "has_recovery_unit")[0].tag == "RECOVERING_UNIT"
    if kind == "cooling":
        assert field_text(ctrl, "min_power") == "-1.5" and field_text(ctrl, "set_point") == "26"


def test_time_and_control_values(tmp_path):
    src = _copy(tmp_path, "Testroom.disxml")
    r = server.add_system(str(src), "ThermalZone183", "heating", {"max_power": 2, "set_point": 21},
                          hours="7-18", days="1-5", name="Radiatorer")
    assert r["ok"], r
    m = Model.load(r["output"])
    s, _, ctrl, td = _system(m, r["system"])
    assert field_text(s, "id") == "Radiatorer" and field_text(ctrl, "set_point") == "21"
    assert field_text(td, "hour") == "7-18" and field_text(td, "day") == "1-5"
    # an identical time definition is reused, not copied
    r2 = server.add_system(r["output"], "ThermalZone351", "heating", {"max_power": 2}, hours="7-18", days="1-5")
    assert r2["time"]["reused"] and r2["time"]["object"] == r["time"]["object"]


def test_room_name_finds_its_zone(tmp_path):
    src = _copy(tmp_path, "Testroom.disxml")
    room = field_text(Model.load(src).by_rid("#2"), "id")
    r = server.add_system(str(src), room, "equipment", {"heat_load": 0.1})
    assert r["ok"] and r["zone"].startswith("#5 "), r


@pytest.mark.parametrize("kind,values,kw,error", [
    ("equipment", {}, {}, "needs heat_load"),
    ("equipment", {"heat_load": "0,3"}, {}, "decimal point"),
    ("equipment", {"heat_load": 0.3, "colour": 1}, {}, "not a field"),
    ("cooling", {"max_power": 2}, {}, "negative"),
    ("people", {"number_of_people": 1}, {"hours": "17-9"}, "backwards"),
    ("equipment", {"heat_load": 0.3}, {"profile": "0%1-24"}, "0 %"),
    ("lighting", {"general": 0.1}, {"profile": "100%9-17"}, "not a day profile"),
    ("mixing", {}, {}, "Unknown system kind"),
])
def test_refused(tmp_path, kind, values, kw, error):
    src = _copy(tmp_path, "Testroom.disxml")
    r = server.add_system(str(src), "ThermalZone183", kind, values, **kw)
    assert not r["ok"] and error in r["error"], r
    assert list(src.parent.glob("*__v*")) == []


def test_refused_when_the_zone_has_one_unless_asked(tmp_path):
    src = _copy(tmp_path, "Office2.disxml")
    r = server.add_system(str(src), "ThermalZone246", "lighting", {"general": 0.2})
    assert not r["ok"] and "already has a lighting system" in r["error"]
    r = server.add_system(str(src), "ThermalZone246", "lighting", {"general": 0.2}, also_if_present=True)
    assert r["ok"], r
    services = field_text(Model.load(r["output"]).by_rid("#9"), "has_service").split()
    assert len(services) == 6


def test_gives_a_people_system_its_missing_person_type(tmp_path):
    # Office2: PEOPLE_LOAD with people_type = $ and no PEOPLE in the model (check_model: fejl)
    src = _copy(tmp_path, "Office2.disxml")
    r = server.add_system(str(src), "ThermalZone246", "people")
    assert r["ok"] and r["repaired"], r
    m = Model.load(r["output"])
    person = m.refs(m.by_rid("#688"), "people_type")[0]
    assert person.tag == "PEOPLE" and field_text(person, "person_heat") == "0.1"
    assert field_text(m.by_rid("#688"), "number_of_people") == "0.1"  # untouched
    c = server.check_model(r["output"], room_types={"ThermalZone246": "kontor"})
    assert "people_type = $" not in str(c)


@pytest.mark.bsim
def test_real_run_with_added_systems(real_cli, tmp_path):
    path = str(_copy(tmp_path, "Testroom.disxml"))
    for kind, values in (("people", {"number_of_people": 2}), ("equipment", {"heat_load": 0.2}),
                         ("lighting", {"general": 0.1}), ("infiltration", {"basic_air_change": 0.3}),
                         ("heating", {"max_power": 1}), ("cooling", {"max_power": -1.5, "set_point": 25}),
                         ("venting", {"basic_air_change": 2}), ("ventilation", {"supply": 0.03})):
        r = server.add_system(path, "ThermalZone183", kind, values)
        assert r["ok"], r
        path = r["output"]
    d = server.run_simulation(path, variables=["Top", "qHeating", "qCooling", "qVentilat", "qVenting", "qInfilt",
                                               "qPeople", "qEquipment", "qLighting", "Co2"])
    assert d["ok"] and d["status"] == "OK", d
    z = server.summarize_results(d["run_dir"])["objects"]["ThermalZone183"]
    assert z["qPeople"]["max"] == pytest.approx(2 * (0.1 + 0.041), abs=0.002)  # dry + latent heat
    assert z["qEquipment"]["max"] == pytest.approx(0.2) and z["qLighting"]["max"] == pytest.approx(0.1)
    assert z["qCooling"]["min"] == pytest.approx(-1.5) and z["qHeating"]["max"] > 0
    assert z["qVentilat"]["max"] > 0 and z["qVenting"]["min"] < 0 and z["qInfilt"]["min"] < 0
    assert z["Co2"]["max"] > 500
