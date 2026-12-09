import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import constructions as K
from bsim_mcp.adapter.model import Model, field_text

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DB = EXAMPLES / "SBIDATA.disdb"


@pytest.fixture
def office(tmp_path):
    shutil.copy2(EXAMPLES / "Office2.disxml", tmp_path / "Office2.disxml")
    shutil.copy2(DB, tmp_path / "SBIDATA.disdb")
    return tmp_path / "Office2.disxml"


def test_database_matches_the_values_bsim_stored():
    # BSim stored resistance/thickness from this database when the model was saved
    db, m = K.Database(DB), Model.load(EXAMPLES / "Office2.disxml")
    for e in m.objects("CONSTRUCTION_ELEMENT"):
        d = db.element(field_text(e, "sfb"))
        assert d["resistance"] == pytest.approx(float(field_text(e, "resistance")), rel=1e-5)
        assert d["thickness"] == pytest.approx(float(field_text(e, "thickness")))
    wall = db.element("21.10.12")
    assert [l["material"] for l in wall["layers"]] == ["Concrete reinf.", "Min. wool 39", "Concrete reinf."]
    assert wall["opaque"] and wall["complete"]
    assert not db.is_opaque("31.01.10")  # a door with glazing
    with pytest.raises(K.DatabaseError):
        K.Database(EXAMPLES / "Office2.disxml")


def test_list_and_search(office):
    els = server.list_constructions(str(office), database=str(DB))["elements"]
    wall = next(e for e in els if e["sfb"] == "21.10.12" and e["used_by"] == 17)
    assert wall["u_values_in_model"] == [0.307] and len(wall["layers"]) == 3 and "note" not in wall
    hits = server.search_constructions(str(office), "21.10", database=str(DB))["build_ups"]
    assert {"sfb": "21.10.04", "name": "Concrete 200", "thickness": 0.2, "R": 0.095238, "layers": 1} in hits
    assert all(h["sfb"].startswith("21.10") for h in hits)


def test_set_construction_reuse_and_add(office):
    before = office.read_bytes()
    d = server.set_construction(str(office), "21.10.12", from_element="21.10.04")
    assert d["ok"], d
    assert office.read_bytes() == before and not d["new_element"] and d["changed"] == 2
    assert {c["u_after"] for c in d["constructions"]} <= {0.291, 0.292}
    m = Model.load(d["output"])
    c = m.by_id("Construction56")[0]
    assert field_text(c, "of_type") == "#204" and field_text(c, "thickness") == "0.32"
    # a build-up not in the model yet is added as a new element
    d = server.set_construction(str(office), "21.10.11", constructions=["Construction56"])
    assert d["ok"] and d["new_element"] and d["build_up"]["R"] == pytest.approx(2.659341)
    m = Model.load(d["output"])
    el = m.by_rid(field_text(m.by_id("Construction56")[0], "of_type"))
    assert (field_text(el, "sfb"), field_text(el, "resistance"), field_text(el, "composed_of")) == ("21.10.11", "2.65934", "")
    assert d["constructions"][0]["u_after"] == 0.343


@pytest.mark.parametrize("kw, msg", [
    ({"build_up": "21.10.12", "constructions": ["WinS"]}, "window/door"),
    ({"build_up": "99.99", "from_element": "21.10.04"}, "No building element"),
    ({"build_up": "31.01.10", "from_element": "21.10.04"}, "not an opaque"),
    ({"build_up": "21.10.12", "constructions": ["Construction152"]}, "already use"),
    ({"build_up": "21.10.12"}, "No constructions selected"),
])
def test_set_construction_refusals(office, kw, msg):
    r = server.set_construction(str(office), **kw)
    assert not r["ok"] and msg in r["error"], r


@pytest.mark.bsim
def test_bsimcli_agrees_and_heating_follows(office, tmp_path):
    import subprocess
    d = server.set_construction(str(office), "21.10.04", from_element="21.10.12")
    assert d["ok"] and d["changed"] == 18
    out = tmp_path / "resaved.disxml"
    subprocess.run([str(server.cli.find_cli()), "--model", d["output"], "--resave", str(out), "--quiet"], check=True)
    ours, bsim = Model.load(d["output"]), Model.load(out)
    pairs = list(zip(ours.objects("CONSTRUCTION"), bsim.objects("CONSTRUCTION")))  # resave renumbers
    assert len(pairs) == 31 and all(field_text(a, "id") == field_text(b, "id") for a, b in pairs)
    assert [field_text(a, "u_value") for a, _ in pairs] == [field_text(b, "u_value") for _, b in pairs]

    def zone(p):
        r = server.run_simulation(str(p))
        assert r["ok"], r
        z = server.summarize_results(r["run_dir"])["objects"]["ThermalZone246"]
        return z["qHeating"]["sum_kWh"], z["Top"]["mean"]

    (h0, t0), (h1, t1) = zone(office), zone(d["output"])
    # the 1 kW heater is already at its limit in winter, so heating rises a little and the zone gets colder
    assert h1 > h0 and t1 < t0 - 0.3
