import re
import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import cli
from bsim_mcp.adapter import goalseek as gs
from bsim_mcp.adapter import variation as pv

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
GENERAL = "/DIS2/LIGHTING[id='OfficeLight']/general"
REQ = [{"variable": "qLighting", "object": "ThermalZone246", "evaluation": "sum", "max": 100}]


@pytest.fixture
def office(tmp_path):
    for n in ("Office2.disxml", "SBIDATA.disdb"):
        shutil.copy2(EXAMPLES / n, tmp_path / n)
    return tmp_path / "Office2.disxml"


@pytest.fixture
def fake(monkeypatch):
    """A simulator whose result is f(value): the run folder carries the tested value."""
    state = {"f": lambda x: x, "runs": 0}

    def sim(model, runs_root, **kw):
        state["runs"] += 1
        rd = Path(runs_root) / model.stem
        rd.mkdir(parents=True, exist_ok=True)
        return cli.RunResult(True, 0, "OK", "", 0.1, rd, model, None, rd / "x.log"), 1

    def evaluate(run_dir, constraints, pred):
        x = float(re.sub(r"^x_", "", run_dir.name).replace("m", "-"))
        v = state["f"](x)
        c = constraints[0]
        return {"results": {gs._label(c): v}, "met": v <= c["max"] if "max" in c else v >= c["min"]}

    monkeypatch.setattr(pv, "_simulate", sim)
    monkeypatch.setattr(gs, "_evaluate_run", evaluate)
    monkeypatch.setattr(cli, "find_cli", lambda: Path("fake.exe"))
    return state


def search(office, low, high, step, prefer, req=REQ):
    d = gs.create(office, GENERAL, low, high, req, prefer=prefer, step=step)
    gs.run(d, workers=4, wait=True)
    return d, gs.summary(d)


def test_lowest_value_that_meets_the_requirement(office, fake):
    fake["f"] = lambda x: 300 - 200 * x  # <= 100 from x = 1.0
    d, s = search(office, 0, 2, 0.05, "low")
    assert s["state"] == "done" and s["result"]["found"], s
    assert s["result"]["value"] == 1.0 and s["result"]["unmet_neighbour"] == 0.95
    assert s["simulations"] <= 12 and "note" not in s["result"]
    model = (d / s["result"]["model"]).read_text(encoding="latin-1")
    assert "<general>1</general>" in model  # the found model really has the value
    assert office.with_name("Office2.disxml").exists() and not list(office.parent.glob("*__v*"))


def test_highest_value_and_edge_cases(office, fake):
    fake["f"] = lambda x: 10 * x  # <= 100 up to x = 10
    _, s = search(office, 1, 11, 1, "high")
    assert s["result"]["value"] == 10.0 and s["result"]["unmet_neighbour"] == 11.0
    fake["f"] = lambda x: 0.0  # everything meets it: the preferred end, one round
    _, s = search(office, 1, 11, 1, "high")
    assert s["result"]["value"] == 11.0 and s["rounds"] == 1
    fake["f"] = lambda x: 1000.0
    _, s = search(office, 1, 11, 1, "high")
    assert not s["result"]["found"] and "no value" in s["result"]["why"]


def test_non_monotonic_effect_is_reported(office, fake):
    fake["f"] = lambda x: 50 if x < 3 or 6 < x < 8 else 500  # met, unmet, met, unmet
    _, s = search(office, 0, 10, 1, "high")
    assert s["result"]["found"] and "not monotonic" in s["result"].get("note", ""), s


@pytest.mark.parametrize("args, msg", [
    ((GENERAL, 2, 1, REQ), "low < high"),
    (("/DIS2/NOPE/x", 0, 1, REQ), "selects nothing"),
    (("/DIS2/CONSTRUCTION/u_value", 0, 1, REQ), "u_value"),
    ((GENERAL, 0, 1, [{"variable": "Top", "evaluation": "max"}]), "either 'max'"),
    ((GENERAL, 0, 1, [{"variable": "Top", "evaluation": "hours_above", "max": 1}]), "needs a number"),
    ((GENERAL, 0, 1, []), "at least one requirement"),
])
def test_refused_before_anything_runs(office, args, msg):
    with pytest.raises(gs.SearchError, match=msg):
        gs.create(office, *args)
    assert not (office.parent / "searches").exists() or not any((office.parent / "searches").iterdir())


def test_pareto_front():
    t = {"header": ["model", "a", "hot", "heat"], "outputs": ["hot", "heat"],
         "baseline": [True, False, False, False, False, False],
         "rows": [["0000", 0, 0, 0],            # baseline: never part of the front
                  ["0001", 1, 10, 100],          # front
                  ["0002", 2, 20, 50],           # front
                  ["0003", 3, 30, 40],           # front
                  ["0004", 4, 25, 60],           # dominated by 0002
                  ["0005", 5, None, 1]]}         # no result: left out
    front = gs.pareto(t, [{"metric": "hot", "direction": "min"}, {"metric": "heat", "direction": "min"}])
    assert [t["rows"][i][0] for i in front] == ["0001", "0002", "0003"]
    front = gs.pareto(t, [{"metric": "hot", "direction": "max"}, {"metric": "heat", "direction": "min"}])
    assert [t["rows"][i][0] for i in front] == ["0003"]
    with pytest.raises(gs.SearchError, match="Unknown metric"):
        gs.pareto(t, [{"metric": "nope"}, {"metric": "hot"}])


@pytest.mark.bsim
def test_find_value_with_bsimcli(office):
    """Office2 lighting: 232.6 kWh/year at general 0.15 kW + task 0.018 kW. The highest general
    load that keeps the year's lighting <= 150 kWh."""
    r = server.find_value(str(office), GENERAL, 0, 0.3, [{**REQ[0], "max": 150}], prefer="high", step=0.01)
    assert r["ok"] and r["state"] == "done", r
    res = r["result"]
    assert res["found"] and res["unmet_neighbour"] == pytest.approx(res["value"] + 0.01)
    value = res["value"]
    assert 0.05 < value < 0.15
    tested = {t["value"]: t for t in r["tested"]}
    assert tested[value]["met"] and not tested[res["unmet_neighbour"]]["met"]
    assert r["simulations"] <= 16
