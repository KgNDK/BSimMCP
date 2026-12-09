import pytest

from bsim_mcp.adapter.model import Model, ModelError, next_version_path
from conftest import EXAMPLES

TESTROOM = EXAMPLES / "Testroom.disxml"
OFFICE = EXAMPLES / "Office2.disxml"


@pytest.mark.parametrize("path", [TESTROOM, OFFICE])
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


def test_zone_rooms_come_from_composed_of_and_behave_like():
    (z,) = Model.load(OFFICE).zones()
    assert z.id == "ThermalZone246"
    assert sorted(r.id for r in z.rooms) == sorted(
        ["OfficeCell", "Room139", "Room249", "Room358", "Room467", "Corridor"])
    assert z.floor_area == pytest.approx(90.07, abs=0.01)
    assert z.volume == pytest.approx(263.11, abs=0.01)
    assert [s["type"] for s in z.systems] == ["heating", "lighting", "people", "venting", "ventilation"]
    assert all(s["active"] for s in z.systems)


def test_project_and_params():
    m = Model.load(OFFICE)
    p = m.project()
    assert p["options"] == 5635 and p["start"] == "2011.1.1" and p["end"] == "2011.12.29"
    assert p["database"].endswith("SBIDATA.disdb")
    assert m.weather_file().endswith("Danmark.dry")
    (pl,) = m.params_lists()
    assert pl["name"] == "Param1365" and "Top(ThermalZone246)°C" in pl["variables"]


def test_constructions_grouped_by_type():
    cons = Model.load(TESTROOM).constructions()
    walls = next(c for c in cons if c["type"] == "Concrete 250")
    assert walls == {"kind": "construction", "type": "Concrete 250", "count": 6, "area": 72.8,
                     "u_values": ["5.02392"]}
    assert any(c["kind"] == "window_door" for c in cons)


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
