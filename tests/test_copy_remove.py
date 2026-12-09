import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter.model import REF_FIELDS, Model

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ZONE = [{"object": "ThermalZone246", "field": "has_service"}]


@pytest.fixture
def office(tmp_path):
    for n in ("Office2.disxml", "SBIDATA.disdb"):
        shutil.copy2(EXAMPLES / n, tmp_path / n)
    return tmp_path / "Office2.disxml"


def test_reference_table_matches_every_example():
    """REF_FIELDS comes from BSim's headers; every reference in the examples must be in it,
    and no single-reference field may hold a list."""
    for p in EXAMPLES.glob("*.*xml"):
        m = Model.load(p)
        for o in m.objects():
            for f in o:
                v = (f.text or "").strip()
                if v.startswith("#"):
                    kind = REF_FIELDS[o.tag][f.tag]
                    assert kind == "list" or len(v.split()) == 1, (p.name, o.tag, f.tag)
    assert REF_FIELDS["SYSTEM"] == {"has_component": "single", "has_schedule": "list"}


def test_copy_object_shallow_and_attach(office):
    before = office.read_bytes()
    d = server.copy_object(str(office), "Lighting", {"id": "Lighting2"}, ZONE)
    assert d["ok"], d
    assert office.read_bytes() == before and d["copy"] == "#1112 SYSTEM Lighting2"
    m = Model.load(d["output"])
    new, old = m.by_rid("#1112"), m.by_rid("#302")
    assert new.find("has_component").text == old.find("has_component").text  # shallow
    assert m.by_rid("#9").find("has_service").text.split()[-1] == "#1112"
    # layout: one line per object, CRLF kept, the new object is the last line before </DIS2>
    lines = Path(d["output"]).read_bytes().rstrip(b"\r\n").split(b"\r\n")
    assert lines[-2].startswith(b"\t<SYSTEM rid=\"#1112\">") and lines[-1] == b"</DIS2>"


def test_copy_object_deep_gives_independent_parts(office):
    d = server.copy_object(str(office), "#302", attach_to=ZONE, deep=["has_component", "has_schedule"])
    assert d["ok"], d
    assert d["also_copied"] == ["#1113 LIGHTING OfficeLight", "#1114 SCHEDULE"]
    m = Model.load(d["output"])
    assert m.by_rid("#1112").find("has_component").text == "#1113"
    # the copied schedule still points at the shared time definition (one level only)
    assert m.by_rid("#1114").find("has_time_definition").text == m.by_rid("#687").find("has_time_definition").text


@pytest.mark.parametrize("key, kw, msg", [
    ("SolarShading", {}, "names 2 objects"),
    ("ThermalZone246", {}, "cannot be copied"),
    ("#302", {"attach_to": [{"object": "#301", "field": "has_component"}]}, "not a reference list"),
    ("#302", {"changes": {"active": "x"}}, "is a number"),
    ("#302", {"changes": {"has_component": "#99999"}}, "do not exist"),
    ("#302", {"changes": {"nope": "1"}}, "has no field"),
])
def test_copy_object_refusals(office, key, kw, msg):
    d = server.copy_object(str(office), key, **kw)
    assert not d["ok"] and msg in d["error"], d
    assert not list(office.parent.glob("*__v*"))


def test_remove_object_cascades_but_keeps_shared(office):
    d = server.remove_object(str(office), "Lighting")
    assert d["ok"], d
    assert d["removed"] == ["#302 SYSTEM Lighting", "#686 LIGHTING OfficeLight", "#687 SCHEDULE",
                            "#697 LIGHT_CTRL LightCtrl584"]
    assert d["taken_out_of"] == ["#9 THERMAL_ZONE ThermalZone246/has_service"]
    m = Model.load(d["output"])
    assert m.by_rid("#698") is not None  # time definition shared with other schedules: kept
    assert m.validate() == []
    d = server.remove_object(str(office), "Lighting", cascade=False)
    assert d["removed"] == ["#302 SYSTEM Lighting"]


def test_remove_object_refusals(office):
    d = server.remove_object(str(office), "ThermalZone246")
    assert not d["ok"] and "cannot be removed" in d["error"]
    d = server.remove_object(str(office), "#683")  # the heating component: SYSTEM.has_component is single
    assert not d["ok"] and "single reference" in d["error"], d


@pytest.mark.bsim
def test_bsimcli_simulates_copied_and_removed_systems(office):
    """Copy of the lighting system doubles qLighting; removing it gives none (docs/xml-structure.md)."""
    def light(p):
        r = server.run_simulation(str(p), variables=["qLighting"])
        assert r["ok"], r
        o = server.summarize_results(r["run_dir"])["objects"]["ThermalZone246"]
        return o["qLighting"]["sum_kWh"] if "qLighting" in o else 0.0

    base = light(office)
    two = light(server.copy_object(str(office), "Lighting", attach_to=ZONE)["output"])
    none = light(server.remove_object(str(office), "Lighting")["output"])
    assert base > 100 and two == pytest.approx(2 * base, rel=0.002) and none == 0.0
