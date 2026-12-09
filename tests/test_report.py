import json
import shutil
from pathlib import Path

import pytest
from docx import Document

from bsim_mcp import server
from bsim_mcp.report import _metric, _num

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
DATA = Path(__file__).parent / "data" / "results_48h_Testroom.txt"
ZONES = {"ThermalZone183": "kontor", "ThermalZone351": "kontor"}


@pytest.fixture
def run_dir(tmp_path):
    """A finished run as run_simulation leaves it: run.json, the run copy and the result file."""
    model = tmp_path / "Testroom.disxml"
    shutil.copy2(EXAMPLES / "Testroom.disxml", model)
    rd = tmp_path / "runs" / "Testroom_x"
    rd.mkdir(parents=True)
    shutil.copy2(DATA, rd / "Testroom_res.txt")
    shutil.copy2(model, rd / "Testroom.disxml")
    (rd / "run.json").write_text(json.dumps({"ok": True, "status": "OK", "model": str(rd / "Testroom.disxml"),
                                             "source_model": str(model), "notes": ["a note"]}), encoding="utf-8")
    return rd


def headings(path, level):
    return [p.text for p in Document(str(path)).paragraphs if p.style.name == f"Heading {level}"]


def test_report_with_guideline(run_dir):
    before = (run_dir.parent.parent / "Testroom.disxml").read_bytes()
    r = server.make_report(str(run_dir), ZONES)
    assert r["ok"], r
    out = Path(r["report"])
    assert out == run_dir / "Testroom_rapport.docx" and out.stat().st_size > 20000
    assert headings(out, 1) == ["Model og forudsætninger", "Tjek af modellen", "Resultater",
                                "Vurdering mod branchevejledningen"]
    doc = Document(str(out))
    assert len(doc.inline_shapes) >= 1  # the duration curve (the 48 h file has no heating)
    text = "\n".join(p.text for p in doc.paragraphs) + "\n".join(c.text for t in doc.tables for row in t.rows
                                                               for c in row.cells)
    assert "ThermalZone183" in text and "Concrete 250" in text and "a note" in text
    assert "Figur 1. Varighedskurve" in text  # numbered from 1 when there is no heating chart
    assert (run_dir.parent.parent / "Testroom.disxml").read_bytes() == before


def test_report_without_room_types_and_refusals(run_dir, tmp_path):
    r = server.make_report(str(run_dir), output_path=str(tmp_path), title="Min rapport")
    assert r["ok"] and Path(r["report"]).parent == tmp_path
    assert headings(r["report"], 1) == ["Model og forudsætninger", "Resultater"]
    assert Document(r["report"]).paragraphs[0].text == "Min rapport"
    assert not server.make_report(str(tmp_path))["ok"]  # no run.json
    (run_dir / "run.json").write_text(json.dumps({"ok": False, "status": "NAN_RESULTS", "message": "nan"}),
                                      encoding="utf-8")
    r = server.make_report(str(run_dir))
    assert not r["ok"] and "NAN_RESULTS" in r["error"]


def test_formatting():
    assert _metric("hours_above_26__Top(ThermalZone151)°C") == "Timer over 26 °C: Top ThermalZone151"
    assert _metric("max__Top(Z1)°C") == "Maks.: Top Z1 [°C]"
    assert _metric("something else") == "something else"
    assert (_num(290.0), _num(2351.25), _num(0.08, 2), _num([18.0, 21.5]), _num(None)) == \
           ("290", "2 351,2", "0,08", "18 / 21,5", "")


@pytest.mark.bsim
def test_report_of_a_real_run(tmp_path):
    shutil.copy2(EXAMPLES / "Office2.disxml", tmp_path / "Office2.disxml")
    shutil.copy2(EXAMPLES / "SBIDATA.disdb", tmp_path / "SBIDATA.disdb")
    run = server.run_simulation(str(tmp_path / "Office2.disxml"))
    assert run["ok"], run
    r = server.make_report(run["run_dir"], {"ThermalZone246": "kontor"})
    assert r["ok"], r
    doc = Document(r["report"])
    assert len(doc.inline_shapes) == 2  # monthly heating and the duration curve
    assert "Systemer og driftstider" in headings(r["report"], 2)
