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


# ---- new build-ups written into a database ---------------------------------------------------------

needs_jet = pytest.mark.skipif(not K.POWERSHELL32.is_file(), reason="needs 32-bit PowerShell (Jet 4.0 OLE DB)")
WALL = [{"material": "Concrete reinf.", "thickness": 0.1}, {"material": "m11", "thickness": 0.25},
        {"material": "Concrete reinf.", "thickness": 0.15}]


@pytest.fixture
def office_own_db(tmp_path):
    """Office2 pointing at a database next to it (the stored absolute path is replaced)."""
    shutil.copy2(DB, tmp_path / "SBIDATA.disdb")
    text = (EXAMPLES / "Office2.disxml").read_bytes()
    text = text.replace(rb"C:\Development\BSim\.testmodels\SBIDATA.disdb", str(tmp_path / "SBIDATA.disdb").encode("latin-1"))
    (tmp_path / "Office2.disxml").write_bytes(text)
    return tmp_path / "Office2.disxml"


def test_search_materials_and_plan():
    db = K.Database(DB)
    wool = K.search_materials(db, "wool")
    assert {"sfb": "m11", "name": "Min. wool 39", "lambda": 0.039, "density": 50.0, "cp": 1000.0} in wool
    p = K.plan_build_up(db, "Test", WALL)
    assert p["sfb"] == "MCP.001" and p["thickness"] == 0.5
    assert p["resistance"] == pytest.approx(0.1 / 2.1 + 0.25 / 0.039 + 0.15 / 2.1, rel=1e-6)
    assert [v["order"] for tab, v in p["rows"] if tab == "layer"] == [0, 1, 2]
    assert [tab for tab, _ in p["rows"]] == ["building_element", "layer", "layer", "layer"]
    # a new material inside a layer: material + construction_material rows, then the build-up
    p = K.plan_build_up(db, "PIR", [{"material": {"name": "PIR 022", "lambda": 0.022, "density": 30, "cp": 1400},
                                     "thickness": 0.2}])
    assert p["new_materials"][0]["sfb"] == "MCP.M001" and p["resistance"] == pytest.approx(0.2 / 0.022)
    assert [tab for tab, _ in p["rows"]] == ["material", "construction_material", "building_element", "layer"]


@pytest.mark.parametrize("layers, sfb, msg", [
    ([{"material": "nothing like this", "thickness": 0.1}], None, "No construction material"),
    ([{"material": "wool", "thickness": 0.1}], None, "matches 4 construction materials"),
    ([{"material": {"name": "X", "lambda": 0.03, "density": 30}, "thickness": 0.1}], None, "give cp"),
    ([{"material": {"name": "X", "lambda": 0, "density": 30, "cp": 1000}, "thickness": 0.1}], None, "outside"),
    ([{"material": {"name": "X", "sfb": "aX", "lambda": 0.03, "density": 30, "cp": 1000}, "thickness": 0.1}],
     None, "must not start with 'a'"),
    ([{"material": "a10", "thickness": 0.1}], None, "not a construction material"),
    ([{"material": "m11", "thickness": 250}], None, "metres"),
    ([{"material": "m11"}], None, "material and thickness"),
    ([], None, "at least one layer"),
    (WALL, "21.10.12", "already exists"),
])
def test_plan_refusals(layers, sfb, msg):
    with pytest.raises(K.DatabaseError, match=msg):
        K.plan_build_up(K.Database(DB), "Test", layers, sfb)


@needs_jet
def test_make_construction_writes_a_database_copy(office_own_db):
    src_db = office_own_db.with_name("SBIDATA.disdb")
    before_model, before_db = office_own_db.read_bytes(), src_db.read_bytes()
    d = server.make_construction(str(office_own_db), "Ydervæg 250", WALL, from_element="21.10.12")
    assert d["ok"], d
    assert office_own_db.read_bytes() == before_model and src_db.read_bytes() == before_db
    assert d["database_is_copy"] and d["build_up"]["sfb"] == "MCP.001" and d["changed"] == 18
    m = Model.load(d["output"])
    assert m.project()["database"] == d["database"] and Path(d["database"]).name == "Office2__v2.disdb"
    el = K.Database(d["database"]).element("MCP.001")
    assert el["name"] == "Ydervæg 250" and el["opaque"] and el["complete"]
    assert el["resistance"] == pytest.approx(d["build_up"]["R"])
    c = m.by_id("Construction152")[0]
    assert field_text(m.by_rid(field_text(c, "of_type")), "sfb") == "MCP.001"
    assert {x["u_after"] for x in d["constructions"]} <= {0.149, 0.151}
    # without constructions: only the database (a new copy) and the model's pointer to it change;
    # the next build-up gets the next free code and set_construction finds both through the model
    d2 = server.make_construction(d["output"], "Tag", [{"material": "m11", "thickness": 0.4}])
    assert d2["ok"] and d2["build_up"]["sfb"] == "MCP.002" and "constructions" not in d2
    d3 = server.set_construction(d2["output"], "MCP.001", constructions=["Construction56"])
    assert d3["ok"] and d3["build_up"]["R"] == pytest.approx(d["build_up"]["R"])


@needs_jet
def test_make_construction_in_place_keeps_a_backup(office_own_db):
    src_db = office_own_db.with_name("SBIDATA.disdb")
    before_db = src_db.read_bytes()
    d = server.make_construction(str(office_own_db), "Ny væg", WALL, in_place=True, sfb="99.01.01")
    assert d["ok"] and not d["database_is_copy"] and d["database"] == str(src_db.resolve())
    assert "output" not in d  # no constructions given: the model is unchanged
    assert Path(d["database_backup"]).read_bytes() == before_db
    assert K.Database(src_db).element("99.01.01")["resistance"] == pytest.approx(6.529304, rel=1e-5)
    r = server.make_construction(str(office_own_db), "Igen", WALL, in_place=True, sfb="99.01.01")
    assert not r["ok"] and "already exists" in r["error"]


@needs_jet
def test_make_construction_failure_leaves_nothing(office_own_db):
    r = server.make_construction(str(office_own_db), "X", WALL, constructions=["WinS"])
    assert not r["ok"] and "window/door" in r["error"]
    assert sorted(p.name for p in office_own_db.parent.iterdir()) == ["Office2.disxml", "SBIDATA.disdb"]


@pytest.mark.bsim
@needs_jet
def test_bsimcli_reads_the_new_build_up(office_own_db, tmp_path):
    import subprocess
    d = server.make_construction(str(office_own_db), "Ydervæg 250", WALL, from_element="21.10.12")
    assert d["ok"], d
    out = tmp_path / "resaved.disxml"
    subprocess.run([str(server.cli.find_cli()), "--model", d["output"], "--resave", str(out), "--quiet"], check=True)
    ours, bsim = Model.load(d["output"]), Model.load(out)
    pairs = list(zip(ours.objects("CONSTRUCTION"), bsim.objects("CONSTRUCTION")))
    assert [field_text(a, "u_value") for a, _ in pairs] == [field_text(b, "u_value") for _, b in pairs]
    el = next(e for e in bsim.objects("CONSTRUCTION_ELEMENT") if field_text(e, "sfb") == "MCP.001")
    assert float(field_text(el, "resistance")) == pytest.approx(6.5293, rel=1e-4)


@needs_jet
def test_make_material_then_use_it(office_own_db):
    d = server.make_material(str(office_own_db), "construction",
                             {"name": "PIR 022", "lambda": 0.022, "density": 30, "cp": 1400})
    assert d["ok"], d
    assert d["material"]["sfb"] == "MCP.M001" and d["database_is_copy"] and "next" in d
    hits = server.search_materials(d["output"], "PIR")["materials"]
    assert hits == [{"sfb": "MCP.M001", "name": "PIR 022", "lambda": 0.022, "density": 30.0, "cp": 1400.0}]
    d2 = server.make_construction(d["output"], "Væg PIR", [{"material": "PIR 022", "thickness": 0.2}],
                                  constructions=["Construction56"])
    assert d2["ok"] and d2["build_up"]["R"] == pytest.approx(0.2 / 0.022, rel=1e-5)
    r = server.make_material(str(office_own_db), "glazing", {"name": "X", "sfb": "MCP.X", "ug": 1, "g": 0.5, "lt": 0.7})
    assert not r["ok"] and "start with 'a'" in r["error"]


@needs_jet
def test_make_window_new_pane_and_frame(office_own_db):
    from bsim_mcp.adapter import windows as W
    d = server.make_window(str(office_own_db), "3-lags træ/alu",
                           glazing={"name": "3-lags 0,5", "ug": 0.5, "g": 0.45, "lt": 0.68}, psi=0.04,
                           frame={"name": "Træ/alu", "u": 1.1}, frame_width=0.1, from_type="31.01.10")
    assert d["ok"], d
    assert [x["sfb"] for x in d["new_materials"]] == ["aMCP.G001", "MCP.F001"]
    assert d["type"]["ug"] == 0.5 and d["type"]["g"] == 0.45 and d["type"]["lt"] == 0.68 and "problems" not in d["type"]
    assert d["changed"] == 18
    m, db = Model.load(d["output"]), K.Database(d["database"])
    t = W.window_type(db, "MCP.001")
    for c in m.objects("WINDOOR"):
        if field_text(m.by_rid(field_text(c, "of_type")), "sfb") == "MCP.001":
            assert float(field_text(c, "u_value")) == pytest.approx(W.window_u(m, c, t)["u"], rel=1e-5)
    # an existing pane and frame by name, with a panel: a door
    d = server.make_window(str(office_own_db), "Dør", glazing="4-9-LwE4", psi=0.06, frame="Wood, pine/fir 600",
                           frame_width=0.15, panel={"name": "Panel", "u": 0.8}, panel_percent=60)
    assert d["ok"] and "output" in d and "changed" not in d, d
    w = W.window_type(K.Database(d["database"]), d["type"]["sfb"])
    assert (w["ug"], w["ur"], w["df"], w["uf"], w["pct"]) == (2.1, 1.3, 0.15, 0.8, 60)


@pytest.mark.parametrize("kw, msg", [
    ({"glazing": "Wood, pine/fir 600"}, "No glazing material"),
    ({"glazing": "a10", "panel": {"name": "P", "u": 1}, "panel_percent": 50}, "needs a frame"),
    ({"glazing": "a10", "frame_width": 0.1}, "needs a frame material"),
    ({"glazing": "a10", "psi": 2}, "outside"),
    ({"glazing": {"name": "G", "ug": 1, "g": 1.5, "lt": 0.7}}, "outside"),
    ({"glazing": "a10", "windows": ["Construction56"]}, "not a window"),
])
def test_make_window_refusals(office_own_db, kw, msg):
    r = server.make_window(str(office_own_db), "X", **kw)
    assert not r["ok"] and msg in r["error"], r
    assert sorted(p.name for p in office_own_db.parent.iterdir()) == ["Office2.disxml", "SBIDATA.disdb"]


@pytest.mark.bsim
@needs_jet
def test_bsimcli_simulates_a_new_window_type(office_own_db, tmp_path):
    # 31.01.10 rebuilt as a new type (new pane with the same values, its frame b3 and panel c0)
    # simulates exactly as the original; with g 0.25 instead of 0.71 the sun in scales with g
    def new(g, name):
        d = server.make_window(str(office_own_db), f"Kopi {g}", glazing={"name": f"g {g}", "ug": 2.1, "g": g, "lt": 0.75},
                               psi=0.06, frame="b3", frame_width=0.15, panel="c0", panel_percent=50,
                               from_type="31.01.10", output_path=str(tmp_path / name))
        assert d["ok"], d
        return d["output"]

    def zone(p):
        r = server.run_simulation(str(p))
        assert r["ok"], r
        z = server.summarize_results(r["run_dir"])["objects"]["ThermalZone246"]
        return z["qSunRad"]["sum_kWh"], z["qHeating"]["sum_kWh"], z["Top"]["max"]

    orig, same, low = zone(office_own_db), zone(new(0.71, "same.disxml")), zone(new(0.25, "low.disxml"))
    assert same == orig
    assert low[0] == pytest.approx(orig[0] * 0.25 / 0.71, rel=0.01)
