import pytest

from bsim_mcp.adapter.model import Model, ModelError, next_version_path
from conftest import EXAMPLES

TESTROOM = EXAMPLES / "Testroom.disxml"
OFFICE = EXAMPLES / "Office2.disxml"
V8 = EXAMPLES / "Testroom_8.26.12.1.bsimxml"  # saved by BSim 8.26.12.1 (format="1"), 13 systems


@pytest.mark.parametrize("path", [TESTROOM, OFFICE, V8])
def test_unchanged_save_is_byte_identical(path):
    m = Model.load(path)
    assert m.to_bytes() == path.read_bytes()


def test_zones_testroom():
    zones = Model.load(TESTROOM).zones()
    assert [z.id for z in zones] == ["ThermalZone183", "ThermalZone351"]
    for z in zones:
        assert len(z.rooms) == 1
        assert z.floor_area == pytest.approx(16.54, abs=0.01)
        assert z.volume == pytest.approx(39.6846)  # inner shell = net volume
        assert z.systems == []


def test_zone_rooms_are_composed_of_only():
    # behave_like rooms are virtual zones (TSBI5 SimVirtualZone): neighbours that follow the
    # zone's temperature, not part of it.
    (z,) = Model.load(OFFICE).zones()
    assert z.id == "ThermalZone246"
    assert [r.id for r in z.rooms] == ["OfficeCell"]
    assert z.floor_area == pytest.approx(19.59, abs=0.01)
    assert z.volume == pytest.approx(54.8437)
    assert sorted(r.id for r in z.adjacent_rooms) == sorted(["Room139", "Room249", "Room358", "Room467", "Corridor"])
    assert [s["type"] for s in z.systems] == ["heating", "lighting", "people", "venting", "ventilation"]
    assert all(s["active"] for s in z.systems)


def test_all_system_types_named_and_distinguishable():
    zones = Model.load(V8).zones()
    systems = {s["id"]: s for s in zones[0].systems}
    assert len(systems) == 13
    assert systems["Heating"] == {"rid": "#129", "id": "Heating", "type": "heating", "active": True}
    assert systems["Heating2"]["type"] == "heating" and not systems["Heating2"]["active"]
    assert {s["type"] for s in systems.values()} >= {"cooling", "equipment", "floor heating/cooling", "heat pump",
                                                     "infiltration", "mixing", "moisture load"}
    assert not any(s["type"].startswith(".") for s in systems.values())
    assert zones[1].systems == []  # ThermalZone351 has no has_service in the file


def test_project_and_params():
    m = Model.load(OFFICE)
    p = m.project()
    assert p["options"] == 5635 and p["start"] == "2011.1.1" and p["end"] == "2011.12.29"
    assert p["database"].endswith("SBIDATA.disdb")
    assert m.weather_file().endswith("Danmark.dry")
    (pl,) = m.params_lists()
    assert pl["name"] == "Param1365" and "Top(ThermalZone246)°C" in pl["variables"]


def test_constructions_grouped_by_type_and_boundary():
    cons = Model.load(TESTROOM).constructions()
    walls = next(c for c in cons if c["type"] == "Concrete 250")
    assert walls["boundary"] == "external wall" and walls["count"] == 6 and walls["area"] == 72.8
    assert walls["u_values"] == [5.024]  # numbers, not strings
    slabs = {c["boundary"]: c["count"] for c in cons if c["type"] == "Slab on grd 200"}
    assert slabs == {"floor (to outside/ground)": 2, "roof (to outside)": 2}
    assert next(c for c in cons if c["type"] == "Wd 45I125 Wd")["boundary"] == "between zones"


def test_u_value_is_bsims_own_formula():
    # U = 1 / (R_element + sum of finish R), DISMDL/ENCL.cpp Construction::CalcUValue
    m = Model.load(TESTROOM)
    c = m.by_id("Construction6")[0]
    r_elem = float(m.refs(c, "of_type")[0].findtext("resistance"))
    r_fin = sum(float(f.findtext("r")) for f in m.refs(c, "has_finish"))
    assert 1 / (r_elem + r_fin) == pytest.approx(float(c.findtext("u_value")), rel=1e-5)


def test_internal_window_between_zones_v8():
    cons = Model.load(V8).constructions()
    hole = next(c for c in cons if "Hole" in c["ids"])
    assert hole["boundary"] == "between zones" and hole["u_values"] == [0.23]


def test_envelope_of_adjacent_rooms_is_marked():
    cons = Model.load(OFFICE).constructions()
    own = [c for c in cons if c["boundary"] == "external wall"]
    assert {c["kind"]: c["area"] for c in own} == {"construction": 10.8, "window_door": 3.0}
    no_type = [c for c in cons if c["type"] == "(no type)"]
    assert all("of adjacent room" in c["boundary"] and c["u_values"] == [1.0] for c in no_type)


def test_as_value():
    from bsim_mcp.adapter.model import as_value
    assert as_value("u_value", "0.993333") == 0.993333
    assert as_value("x", "-3") == -3 and as_value("x", "1e-05") == 1e-05
    assert as_value("id", "123") == "123" and as_value("sfb", "21.10") == "21.10"
    assert as_value("hour", "9-17") == "9-17" and as_value("x", ".T.") == ".T."


def test_rid_is_the_key_id_is_not_unique():
    m = Model.load(OFFICE)
    assert m.by_rid("#9").tag == "THERMAL_ZONE" and m.by_rid("9") is m.by_rid("#9")
    assert len(m.by_id("SolarShading")) == 2


def test_no_dangling_references_in_examples():
    assert Model.load(TESTROOM).dangling_references() == []
    assert Model.load(OFFICE).dangling_references() == []


def test_set_value_and_save_as_new_file(tmp_path):
    m = Model.load(OFFICE)
    changes = m.set_value("/DIS2/HEATING_CTRL[id='HeatingCtrl578']/set_point", "21")
    assert changes == [{"rid": "#692", "object": "HEATING_CTRL", "field": "set_point", "old": "20", "new": "21"}]
    out = m.save_as(tmp_path / "Office2__v2.disxml")
    before, after = OFFICE.read_bytes(), out.read_bytes()
    assert len(after) == len(before)  # one digit changed, nothing else
    diff = [i for i in range(len(before)) if before[i] != after[i]]
    assert len(diff) == 1
    again = Model.load(out)
    assert again.xpath("/DIS2/HEATING_CTRL[id='HeatingCtrl578']/set_point/text()") == ["21"]
    assert again.encoding == "ISO-8859-1"


def test_save_never_overwrites_input(tmp_path):
    m = Model.load(TESTROOM)
    with pytest.raises(ModelError, match="overwrite the input"):
        m.save_as(TESTROOM)
    target = tmp_path / "x.disxml"
    m.save_as(target)
    with pytest.raises(ModelError, match="already exists"):
        m.save_as(target)


@pytest.mark.parametrize("xpath,msg", [
    ("/DIS2/CONSTRUCTION/u_value", "cannot be set"),
    ("/DIS2/THERMAL_ZONE/id", "Renaming"),
    ("/DIS2/THERMAL_ZONE/kappa/text()", "field elements"),
    ("/DIS2/NOPE/x", "selects nothing"),
    ("/DIS2/THERMAL_ZONE", "not a field"),
])
def test_set_value_refusals(xpath, msg):
    with pytest.raises(ModelError, match=msg):
        Model.load(TESTROOM).set_value(xpath, "1")


def test_set_value_reference_fields_must_stay_valid():
    m = Model.load(TESTROOM)
    with pytest.raises(ModelError, match="do not exist"):
        m.set_value("/DIS2/BUILDING/located_on_site", "#99999")
    with pytest.raises(ModelError, match="reference field"):
        m.set_value("/DIS2/BUILDING/located_on_site", "Site93")
    m.set_value("/DIS2/BUILDING/located_on_site", "$")
    assert m.dangling_references() == []


def test_add_params_list(tmp_path):
    m = Model.load(V8)
    added = m.add_params_list("Mine", ["Top(ThermalZone183)°C", "qHeating(ThermalZone183)kW"])
    out = m.save_as(tmp_path / "v8__v2.bsimxml")
    again = Model.load(out)
    assert again.selected_params("Mine")["variables"] == ["Top(ThermalZone183)°C", "qHeating(ThermalZone183)kW"]
    assert added["rid"] in again.xpath("/DIS2/PARAM_LIST/has_params/text()")[0].split()
    assert again.dangling_references() == []
    # one new line, same layout and encoding as the rest of the file
    before, after = V8.read_bytes().split(b"\r\n"), out.read_bytes().split(b"\r\n")
    assert len(after) == len(before) + 1
    assert after[-3].startswith(b"\t<PARAMS rid=") and "°".encode("latin-1") in after[-3]
    with pytest.raises(ModelError, match="already exists"):
        m.add_params_list("mine", ["x(y)z"])


def test_next_version_path(tmp_path):
    src = tmp_path / "model.xml"
    assert next_version_path(src).name == "model__v2.xml"
    (tmp_path / "model__v2.xml").write_text("")
    assert next_version_path(src).name == "model__v3.xml"
    (tmp_path / "model__v3.xml").write_text("")
    assert next_version_path(tmp_path / "model__v3.xml").name == "model__v4.xml"  # v2 of a v3 is v4
    assert next_version_path(src, tmp_path / "work") == tmp_path / "work" / "model__v2.xml"


@pytest.mark.parametrize("suffix", [".xml", ".disxml", ".bsimxml"])
def test_all_xml_extensions_are_read(tmp_path, suffix):
    p = tmp_path / f"Office2{suffix}"
    p.write_bytes(OFFICE.read_bytes())
    m = Model.load(p)
    assert [z.id for z in m.zones()] == ["ThermalZone246"]
    out = m.save_as(tmp_path / f"Office2__v2{suffix}")
    assert out.read_bytes() == OFFICE.read_bytes()


def test_step_text_format_gives_clear_error(tmp_path):
    p = tmp_path / "old.dis"
    p.write_text("ISO-10303-21;\nHEADER;\nENDSEC;\n")
    with pytest.raises(ModelError, match=r"STEP text format \(\.dis\)"):
        Model.load(p)


def test_not_a_bsim_model(tmp_path):
    p = tmp_path / "x.xml"
    p.write_text("<root/>")
    with pytest.raises(ModelError, match="expected <DIS2>"):
        Model.load(p)
    with pytest.raises(ModelError, match="not found"):
        Model.load(tmp_path / "missing.xml")
