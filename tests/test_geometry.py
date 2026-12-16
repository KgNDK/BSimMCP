import shutil
from collections import Counter
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import geometry as G
from bsim_mcp.adapter.constructions import Database
from bsim_mcp.adapter.model import NULL, Model, ModelError, field_text

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
OFFICE = {"id": "Office", "width": 3.6, "depth": 6.0, "height": 3.0,
          "adiabatic": ["west", "east", "north", "floor", "ceiling"]}
OFFICE_WINDOWS = [{"room": "Office", "wall": "south", "width": 1.8, "height": 1.2, "sill": 1.0, "offset": 0.25,
                   "type": "31.01.10", "overhang": {"depth": 0.2, "distance": 0.1}},
                  {"room": "Office", "wall": "south", "width": 0.7, "height": 1.2, "sill": 1.0, "offset": 2.2,
                   "type": "31.01.10", "overhang": {"depth": 0.2, "distance": 0.1}}]
OFFICE_CONS = {"external_wall": "21.10.12", "internal_wall": "22.10.02", "internal_floor": "21.10.04"}


@pytest.fixture
def template(tmp_path):
    shutil.copy2(EXAMPLES / "Office2.disxml", tmp_path / "Office2.disxml")
    shutil.copy2(EXAMPLES / "SBIDATA.disdb", tmp_path / "SBIDATA.disdb")
    return tmp_path / "Office2.disxml"


def _office(windows=OFFICE_WINDOWS, adiabatic_as="self"):
    m = Model.load(EXAMPLES / "Office2.disxml")
    r = G.build(m, [OFFICE], windows, OFFICE_CONS, 1.0, Database(EXAMPLES / "SBIDATA.disdb"), adiabatic_as)
    return m, r


def test_topology_is_what_bsim_needs():
    m, r = _office()
    assert m.validate() == [] and r["zones"] == ["Office"]
    assert {o.tag for o in m.objects()} >= {"ROOM", "CELL", "FACE", "WINDOOR", "RELATIVE_POSITION"}
    assert not m.objects("SYSTEM")  # the template's systems are not copied
    for cell in m.objects("CELL"):
        faces = [m.refs(s, "has_face")[0] for s in m.refs(cell, "bounded_by")]
        assert len(faces) == 6
        # closed: every edge is used by exactly two of the cell's faces
        uses = Counter(e for f in faces for e in field_text(f, "has_edge").split())
        assert set(uses.values()) == {2}
        for s in m.refs(cell, "bounded_by"):
            assert field_text(s, "faces_cell") == cell.get("rid")
    for c in m.objects("CONSTRUCTION") + m.objects("WINDOOR"):
        face = m.refs(c, "represented_by")[0]
        sides = field_text(face, "has_face_side").split()
        assert len(sides) == 2 and field_text(c, "of_type") != NULL
        assert [field_text(f, "represented_by") for f in m.refs(c, "has_finish")] == sides  # finish k on side k
    south = m.by_id("Office_south")[0]
    wins = m.refs(south, "includes_segments")
    assert [field_text(w, "id") for w in wins] == ["Office_win1", "Office_win2"]
    host = field_text(m.refs(south, "represented_by")[0], "has_face_side").split()
    for w in wins:  # the window's sides face the same cells as the wall's, in the same order
        ws = field_text(m.refs(w, "represented_by")[0], "has_face_side").split()
        assert [field_text(m.by_rid(s), "faces_cell") for s in ws] == [field_text(m.by_rid(s), "faces_cell") for s in host]
    zone = m.by_id("Office")[0].get("rid")
    assert field_text(m.by_id("Office_room")[0], "behave_like") == zone
    assert len(m.objects("ROOM")) == 1  # no neighbour rooms: the adiabatic sides face the zone itself
    for side in ("west", "east", "north", "floor", "ceiling"):
        c = m.by_id(f"Office_{side}")[0]
        fins = m.refs(c, "has_finish")
        assert [field_text(f, "facing") for f in fins] == [NULL, zone]  # the outside side faces Office
        assert field_text(m.by_rid(field_text(fins[1], "represented_by")), "faces_cell") == NULL
        assert m.boundary(c) == "facing zone (Office)"
    assert field_text(m.refs(m.by_id("Office_south")[0], "has_finish")[1], "facing") == NULL
    roles = {f["construction"]: f["role"] for f in r["faces"]}
    assert roles["Office_west"] == "internal_wall" and roles["Office_floor"] == "internal_floor"
    assert roles["Office_south"] == "external_wall"
    assert [f.get("facing") for f in r["faces"]].count("Office") == 5


def test_neighbour_rooms_on_request():
    m, r = _office(adiabatic_as="neighbour")
    assert m.validate() == [] and len(m.objects("ROOM")) == 6
    assert field_text(m.by_id("Office_adj_west")[0], "behave_like") == m.by_id("Office")[0].get("rid")
    assert not any(field_text(f, "facing") not in ("", NULL) for f in m.objects("FINISH"))


@pytest.mark.parametrize("adiabatic_as", ["self", "neighbour"])
def test_net_size_matches_bsims_inner_shell(adiabatic_as):
    # BSim's own inner shell of Office2's office: floor 19.587 m², volume 54.8437 m³
    _, r = _office(windows=None, adiabatic_as=adiabatic_as)
    room = r["rooms"][0]
    assert room["net_floor_area"] == 19.587 and room["net_volume"] == pytest.approx(54.8437, abs=1e-3)


@pytest.mark.parametrize("rooms, windows, msg", [
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}, {"id": "B", "x": 2, "width": 4, "depth": 4, "height": 3}],
     None, "overlap"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}, {"id": "B", "x": 4, "width": 4, "depth": 6, "height": 3}],
     None, "touch only partly"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3, "adiabatic": ["east"]},
      {"id": "B", "x": 4, "width": 4, "depth": 4, "height": 3}], None, "adiabatic but 'B' is behind it"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3, "adiabatic": ["south"]}],
     [{"room": "A", "wall": "south", "width": 1, "height": 1}], "is adiabatic; windows go in outside walls"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3, "adiabatic": ["up"]}], None, "Unknown side"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}], [{"room": "A", "wall": "south", "width": 5, "height": 1}],
     "does not fit"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}],
     [{"room": "A", "wall": "south", "width": 1, "height": 1, "offset": 1},
      {"room": "A", "wall": "south", "width": 1, "height": 1, "offset": 1.5}], "overlap"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}, {"id": "B", "x": 4, "width": 4, "depth": 4, "height": 3}],
     [{"room": "A", "wall": "east", "width": 1, "height": 1}], "not an outside wall"),
    ([{"id": "A", "width": 4, "depth": 4, "height": 3}], [{"room": "X", "wall": "south", "width": 1, "height": 1}],
     "unknown room"),
    ([{"id": "A B", "width": 4, "depth": 4, "height": 3}], None, "without spaces"),
])
def test_refusals(rooms, windows, msg):
    m = Model.load(EXAMPLES / "Office2.disxml")
    with pytest.raises(ModelError, match=msg):
        G.build(m, rooms, windows)


def test_refusals_with_neighbour_rooms():
    m = Model.load(EXAMPLES / "Office2.disxml")
    with pytest.raises(ModelError, match="overlap"):
        G.build(m, [{"id": "A", "width": 4, "depth": 4, "height": 3, "adiabatic": ["east"]},
                    {"id": "B", "x": 4, "width": 4, "depth": 4, "height": 3}], adiabatic_as="neighbour")
    with pytest.raises(ModelError, match="adiabatic_as must be"):
        G.build(m, [OFFICE], adiabatic_as="mirror")


def test_window_placement_seen_from_outside():
    box = G.Box("A", (0, 0, 0), (10, 5, 3), "A")
    (_, south, _), = G.window_rects(box, {"wall": "syd", "width": 2, "height": 1, "sill": 1, "offset": 1})
    assert min(p[0] for p in south) == 1  # from the west end
    (_, north, _), = G.window_rects(box, {"wall": "north", "width": 2, "height": 1, "offset": 1})
    assert max(p[0] for p in north) == 9  # from the east end
    evenly = G.window_rects(box, {"wall": "south", "width": 2, "height": 1, "count": 3})
    assert [min(p[0] for p in pts) for _, pts, _ in evenly] == pytest.approx([1, 4, 7])


def test_two_zones_share_a_wall(template, tmp_path):
    r = server.build_model(str(template), str(tmp_path / "plan.disxml"),
                           rooms=[{"id": "Storrum", "width": 15, "depth": 8, "height": 3},
                                  {"id": "Gang", "y": 8, "width": 15, "depth": 2, "height": 3}],
                           windows=[{"room": "Storrum", "wall": "south", "width": 2.4, "height": 1.8, "count": 5}])
    assert r["ok"], r
    roles = {c["construction"]: c["role"] for c in r["constructions"]}
    assert roles["Storrum_north__Gang"] == "internal_wall" and roles["Storrum_floor"] == "ground_floor"
    assert roles["Gang_ceiling"] == "roof" and r["zones"] == ["Storrum", "Gang"] and not r["neighbour_rooms"]
    assert len(r["windows"]) == 5
    m = Model.load(r["output"])
    assert m.validate() == [] and len(m.objects("THERMAL_ZONE")) == 2
    again = server.build_model(str(template), r["output"], rooms=[OFFICE])
    assert not again["ok"] and "already exists" in again["error"]


@pytest.mark.bsim
@pytest.mark.parametrize("adiabatic_as", ["self", "neighbour"])
def test_rebuilt_office_simulates_like_bsims_own(template, tmp_path, adiabatic_as):
    """Office2's office without systems, and the same office built from a box with the same surface
    resistances, give the same operative temperature every hour of the year: with the adiabatic
    sides facing the zone itself and with neighbour rooms behind them."""
    orig = Model.load(template)
    for z in orig.objects("THERMAL_ZONE"):
        z.find("has_service").text = ""
    for w in orig.objects("WINDOOR"):
        w.find("has_service").text = ""
    for c in orig.objects("CONSTRUCTION"):  # the two interior windows to the corridor are left out
        segs = field_text(c, "includes_segments").split()
        if "#73" in segs:
            c.find("includes_segments").text = " ".join(s for s in segs if s not in ("#73", "#74"))
    for rid in ("#73", "#74"):
        orig._remove_element(orig.by_rid(rid))
    orig.save_as(tmp_path / "orig.disxml")

    built, _ = _office(adiabatic_as=adiabatic_as)
    want = {"Office_floor": ("0.13", "0.12"), "Office_ceiling": ("0.13", "0.13"), "Office_south": ("0.13", "0.04"),
            "Office_west": ("0.13", "0.13"), "Office_east": ("0.13", "0.13"), "Office_north": ("0.13", "0.13")}
    for c in built.objects("CONSTRUCTION"):
        key = field_text(c, "id").split("__")[0]
        if key in want:
            sides = field_text(built.refs(c, "represented_by")[0], "has_face_side").split()
            for fin in built.refs(c, "has_finish"):
                fin.find("r").text = want[key][sides.index(field_text(fin, "represented_by"))]
    for w in built.objects("WINDOOR"):
        for fin in built.refs(w, "has_finish"):
            fin.find("r").text = "0.04"
    built.save_as(tmp_path / "built.disxml")

    from bsim_mcp.adapter import results as R
    tops = []
    for name in ("orig", "built"):
        run = server.run_simulation(str(tmp_path / f"{name}.disxml"), variables=["Top"])
        assert run["ok"], run
        res = R.read_results(next(Path(run["run_dir"]).glob("*_res.txt")))
        tops.append([c for c in res.columns if c.variable == "Top"][0].values)
    assert len(tops[0]) == len(tops[1]) > 8000
    assert max(abs(a - b) for a, b in zip(*tops)) < 1e-9
