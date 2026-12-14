import os
import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import windows as W
from bsim_mcp.adapter.constructions import Database
from bsim_mcp.adapter.model import Model, field_text

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _installed_db() -> Path | None:
    """BSim2011.disdb from the BSim installation: SBIDATA's glazing table (Jet 3) cannot be read."""
    cli = os.environ.get("BSIM_CLI_PATH", "").strip().strip('"')
    p = Path(cli).parent / "BSim2011.disdb" if cli else None
    return p if p and p.is_file() else None


DB = _installed_db()
needs_db = pytest.mark.skipif(DB is None, reason="BSim2011.disdb from a BSim installation is not available")


@pytest.fixture
def office(tmp_path):
    """Office2 pointing at a copy of BSim2011.disdb next to it."""
    text = (EXAMPLES / "Office2.disxml").read_text(encoding="utf-8", errors="surrogateescape")
    text = text.replace(r"<database>C:\Development\BSim\.testmodels\SBIDATA.disdb", "<database>BSim2011.disdb")
    (tmp_path / "Office2.disxml").write_text(text, encoding="utf-8", errors="surrogateescape")
    shutil.copy2(DB, tmp_path / "BSim2011.disdb")
    return tmp_path / "Office2.disxml"


needs_jet = pytest.mark.skipif(not Path(r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe").is_file(),
                               reason="needs 32-bit PowerShell (Jet 4.0 OLE DB)")


@needs_jet
def test_sbidata_glazing_read_through_jet_gives_every_stored_u():
    # access-parser reads SBIDATA's (Jet 3) glazing table as empty rows; the Jet driver reads it.
    # With the model's own database every one of Office2's 20 windows has the U BSim stored.
    db, m = Database(EXAMPLES / "SBIDATA.disdb"), Model.load(EXAMPLES / "Office2.disxml")
    assert db.glazing_readable and db.glazing["a10"]["cnt_r_value"] == 2.1 and db.glazing["a10"]["a0"] == 0.71
    for c in m.objects("WINDOOR"):
        t = W.window_type(db, field_text(m.by_rid(field_text(c, "of_type")), "sfb"))
        assert not t["problems"]
        assert W.window_u(m, c, t)["u"] == pytest.approx(float(field_text(c, "u_value")), abs=1e-4)
    assert len(m.objects("WINDOOR")) == 20


@needs_db
def test_u_matches_what_bsim_stored():
    # BSim stored these U-values when the model was saved; Dør and Gangvindue were given another
    # type afterwards without BSim recomputing them, so they are left out
    db, m = Database(DB), Model.load(EXAMPLES / "Office2.disxml")
    checked = 0
    for c in m.objects("WINDOOR"):
        if field_text(c, "id") in ("Dør", "Gangvindue"):
            continue
        t = W.window_type(db, field_text(m.by_rid(field_text(c, "of_type")), "sfb"))
        assert W.window_u(m, c, t)["u"] == pytest.approx(float(field_text(c, "u_value")), abs=1e-4)
        checked += 1
    assert checked == 18


@needs_db
def test_types_from_the_database():
    db = Database(DB)
    door = W.window_type(db, "31.01.10")
    assert (door["ug"], door["psi"], door["ur"], door["df"], door["uf"], door["pct"]) == (2.1, 0.06, 1.3, 0.15, 1.6, 50)
    assert (door["glazing"]["g"], door["glazing"]["lt"], door["problems"]) == (0.65, 0.77, [])
    broken = W.window_type(db, "31.01.12")  # LavE i træramme: its pane a22 is missing from the database
    assert broken["glazing"] is None and broken["problems"]
    assert not W.is_window(db, "21.10.12")


def test_shrink_rectangle_and_l_shape():
    rect = [(0, 0), (1.8, 0), (1.8, 1.2), (0, 1.2)]
    inner = W._shrink(rect, 0.15)
    assert abs(W._area(inner)) == pytest.approx(1.5 * 0.9) and W._perimeter(inner) == pytest.approx(4.8)
    assert W._shrink(rect, 0.6) is None  # the frame fills the window
    ell = [(0, 0), (2, 0), (2, 1), (1, 1), (1, 2), (0, 2)]
    for p in (ell, ell[::-1]):  # either winding
        inner = W._shrink(p, 0.1)
        assert abs(W._area(inner)) == pytest.approx(1.8 * 0.8 + 0.8 * 1.0) and W._perimeter(inner) == pytest.approx(7.2)


@needs_db
def test_search_windows(office):
    r = server.search_windows(str(office), "31.01", windows=["WinS"])
    assert r["ok"], r
    by = {t["sfb"]: t for t in r["types"]}
    assert by["31.01.10"]["in_model"] == 18 and by["31.01.10"]["u_window"] == {"WinS": 1.777}
    assert by["31.01.14"]["u_window"] == {"WinS": 0.667} and "frame" in by["31.01.14"]
    assert "problems" in by["31.01.12"] and "u_window" not in by["31.01.12"]


@needs_db
def test_set_window_adds_type_and_writes_u(office):
    before = office.read_bytes()
    d = server.set_window(str(office), "31.01.11", from_type="Door with glazing")
    assert d["ok"], d
    assert office.read_bytes() == before and d["new_element"] and d["changed"] == 18
    m = Model.load(d["output"])
    el = m.by_rid(field_text(m.by_id("WinS")[0], "of_type"))
    assert (field_text(el, "sfb"), field_text(el, "name"), field_text(el, "composed_of")) == ("31.01.11", "SuperLavE i træramme", "")
    wins = next(w for w in d["windows"] if w["window"].endswith("WinS"))
    assert (wins["u_before"], wins["u_after"]) == (1.777, 1.291)
    assert {f.text for f in m.by_id("WinS")[0] if f.tag == "u_value"} == {"1.29096"}
    # a type already in the model is reused
    d = server.set_window(str(office), "31.01.13", windows=["WinS"])
    assert d["ok"] and not d["new_element"] and d["changed"] == 1


@needs_db
@pytest.mark.parametrize("kw, msg", [
    ({"window_type": "31.01.12", "from_type": "Door with glazing"}, "incomplete"),
    ({"window_type": "21.10.12", "from_type": "Door with glazing"}, "no glazing"),
    ({"window_type": "99.99", "windows": ["WinS"]}, "No building element"),
    ({"window_type": "31.01.10", "windows": ["Construction152"]}, "not a window"),
    ({"window_type": "31.01.10", "windows": ["WinS"]}, "already use"),
    ({"window_type": "31.01.10"}, "No windows selected"),
    ({"window_type": "31.01.10", "from_type": "Nope"}, "No window/door type"),
])
def test_set_window_refusals(office, kw, msg):
    r = server.set_window(str(office), **kw)
    assert not r["ok"] and msg in r["error"], r


@pytest.mark.bsim
@needs_db
def test_bsimcli_simulates_the_new_type(office):
    d = server.set_window(str(office), "31.01.11", from_type="Door with glazing")
    assert d["ok"], d
    r = server.run_simulation(d["output"])
    assert r["ok"], r
