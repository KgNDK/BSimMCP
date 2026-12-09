import csv
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import results as R

DATA = Path(__file__).parent / "data" / "results_48h_Testroom.txt"
SKILLS = Path(__file__).resolve().parents[1] / "skills"


@pytest.fixture(scope="module")
def res():
    return R.read_results(DATA)


def test_month_temperature_and_power(res):
    t = R.series(res, "Top", aggregate="month")
    assert t["x"] == [1] and t["unit"] == "°C"
    top = t["objects"]["ThermalZone183"]
    col = next(c for c in res.columns if c.name.startswith("Top(ThermalZone183)"))
    assert top["max"] == [round(max(col.values), 2)] and top["min"][0] <= top["mean"][0] <= top["max"][0]
    q = R.series(res, "qSunRad", aggregate="month")
    for obj, v in q["objects"].items():
        c = next(c for c in res.columns if c.variable == "qSunRad" and c.object == obj)
        assert v["kWh"] == [round(sum(c.values), 1)]


def test_day_profile_duration(res):
    assert R.series(res, "Top", ["thermalzone183"], "day")["x"] == ["01-01", "01-02"]
    p = R.series(res, "Top", ["ThermalZone183"], "profile")
    assert p["x"] == list(range(1, 25)) and len(p["objects"]["ThermalZone183"]) == 24
    d = R.series(res, "Top", ["ThermalZone183"], "duration", thresholds=(5.0,))["objects"]["ThermalZone183"]
    assert d["values"] == sorted(d["values"], reverse=True) and len(d["values"]) == 48  # 48 h < 50 points
    assert "5" in d["hours_above"]


def test_hours_window_and_limits(res):
    h = R.series(res, "Top", ["ThermalZone183"], "hours", start="2011-01-02")
    assert len(h["x"]) == 24 and h["x"][0] == "01-02 01"
    with pytest.raises(R.ResultsError, match="start"):
        R.series(res, "Top", aggregate="hours")
    with pytest.raises(R.ResultsError, match="Variables"):
        R.series(res, "Nope")
    with pytest.raises(R.ResultsError, match="aggregate"):
        R.series(res, "Top", aggregate="week")


def test_export_csv(res, tmp_path):
    out = R.export_csv(res, tmp_path / "x.csv", variables=["Top"])
    rows = list(csv.reader(open(out["path"], encoding="utf-8-sig")))
    assert rows[0] == ["time", "Top(ThermalZone183)°C", "Top(ThermalZone351)°C"]
    assert rows[1][0] == "2011-01-01T00:00" and rows[-1][0] == "2011-01-02T23:00" and len(rows) == 49
    assert "," not in rows[1][1] and float(rows[1][1]) == 6.0
    with pytest.raises(R.ResultsError, match="exists"):
        R.export_csv(res, tmp_path / "x.csv")


def test_tools(tmp_path):
    import shutil
    shutil.copy2(DATA, tmp_path / "m_res.txt")
    d = server.results_series(str(tmp_path), "qSunRad", aggregate="month")
    assert d["ok"] and d["x"] == [1]
    assert not server.results_series(str(tmp_path), "Top", aggregate="hours")["ok"]
    e = server.export_results(str(tmp_path), variables=["Top"])
    assert e["ok"] and Path(e["path"]).parent == tmp_path and e["rows"] == 48


@pytest.mark.parametrize("name", ["bsim-resultater", "bsim-grafer"])
def test_skills_have_frontmatter(name):
    text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
    head = text.split("---")[1]
    assert f"name: {name}" in head and "description:" in head
