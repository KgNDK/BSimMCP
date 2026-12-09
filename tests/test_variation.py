import json
import math
import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import variation as V
from bsim_mcp.adapter.model import Model

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
V8 = EXAMPLES / "Testroom_8.26.12.1.bsimxml"
SP = "DIS2/HEATING_CTRL[id='HeatCtrl357']/set_point"


def _params(*specs):
    return V.parse_parameters(list(specs))


def test_seed_to_value_matches_the_excel_examples():
    # Parameter_variation_formula_examples.xlsx, columns E-M
    p = _params({"name": "E", "range": [-4.5, 7.3]})[0]
    assert p.value([0.25], {}, {}) == pytest.approx(-4.5 + 0.25 * 11.8)
    p = _params({"name": "H", "range": [1, 7], "step": 1})[0]  # IF(s=0,1,ROUNDUP(s*7,0))
    for s in (0, 0.001, 1 / 7, 0.15, 0.5, 0.999, 1):
        assert p.value([s], {}, {}) == (1 if s == 0 else math.ceil(round(s * 7, 9)))
    p = _params({"name": "I", "range": [10, 65], "step": 5})[0]
    def excel_i(s):  # column I of the examples sheet
        if s == 0:
            return 10
        r = math.ceil(round(s * 60, 9))
        return r + 5 + (0 if r % 5 == 0 else 5 - r % 5)
    for s in (0, 0.05, 0.2, 0.5, 0.77, 1):
        assert p.value([s], {}, {}) == excel_i(s)
    p = _params({"name": "J", "values": [5.4, 5.8, 2.8, 7.1]})[0]  # INDEX(col, ROUNDUP(s*4))
    assert [p.value([s], {}, {}) for s in (0, 0.25, 0.26, 1)] == [5.4, 5.4, 5.8, 7.1]
    p = _params({"name": "M", "normal": {"mean": 23, "std": 1, "min": 21, "max": 25}})[0]
    assert p.value([0], {}, {}) == 21 and p.value([1], {}, {}) == 25
    assert p.value([0.5], {}, {}) == pytest.approx(23) and p.value([0.001], {}, {}) == 21  # clipped


def test_table_lookup_row_and_column():
    t = [[5.4, 5.6, 4.6], [5.8, 1.2, 7.5], [2.8, 3.4, 6.8], [7.1, 9.4, 8.8]]
    p = _params({"name": "L", "table": t})[0]
    assert p.value([0.6, 0.7], {}, {}) == t[2][2]  # ROUNDUP(2.4)=3, ROUNDUP(2.1)=3
    assert p.value([0, 0], {}, {}) == t[0][0] and p.value([1, 1], {}, {}) == t[3][2]


def test_dims_expressions_and_order():
    ps = _params(
        {"name": "Personer", "expression": "ceil(Areal / 2)", "xpath": "/DIS2/PEOPLE_LOAD/number_of_people"},
        {"name": "Areal", "range": [20, 60]},
        {"name": "Vindue_g", "values": [0.25, 0.5], "dim": 1},
        {"name": "Vindue_LT", "values": [0.46, 0.71], "dim": 1},  # same seed -> same row
        {"name": "Fast", "value": 3},
    )
    assert [p.name for p in ps][-1] == "Personer"  # after Areal
    assert {p.name: p.dims for p in ps} == {"Areal": [2], "Vindue_g": [1], "Vindue_LT": [1], "Fast": [], "Personer": []}
    v = V.values_for(ps, {1: 0.9, 2: 0.5})
    assert v == {"Areal": 40.0, "Vindue_g": 0.5, "Vindue_LT": 0.71, "Fast": 3, "Personer": 20}
    with pytest.raises(V.VariationError, match="circle"):
        _params({"name": "a", "expression": "b"}, {"name": "b", "expression": "a"})
    with pytest.raises(V.VariationError, match="allowed"):
        _params({"name": "x", "expression": "__import__('os')"})
    with pytest.raises(V.VariationError, match="exactly one"):
        _params({"name": "x", "range": [0, 1], "values": [1]})


def test_sampling_is_reproducible_and_continuable():
    ps = _params({"name": "a", "range": [0, 1]}, {"name": "b", "range": [0, 1]})
    s1 = V.sample(ps, 8, "sobol", seed=3)
    assert s1 == V.sample(ps, 8, "sobol", seed=3) and s1 != V.sample(ps, 8, "sobol", seed=4)
    assert V.sample(ps, 4, "sobol", seed=3, start_row=5) == s1[4:]  # continue the series
    r = V.sample(ps, 6, "random", seed=1)
    assert r[2:] == V.sample(ps, 4, "random", seed=1, start_row=3)
    assert all(0 <= x <= 1 for row in s1 + r for x in row.values())
    g = V.sample(_params({"name": "a", "values": [1, 2, 3]}, {"name": "b", "range": [0, 1], "step": 0.5}), 0, "grid")
    vals = [V.values_for(_params({"name": "a", "values": [1, 2, 3]}, {"name": "b", "range": [0, 1], "step": 0.5}), s) for s in g]
    assert len(g) == 9 and {(v["a"], v["b"]) for v in vals} == {(a, b) for a in (1, 2, 3) for b in (0, 0.5, 1)}
    with pytest.raises(V.VariationError, match="grid"):
        V.sample(ps, 0, "grid")


def test_create_writes_verified_models_and_never_touches_the_input(tmp_path):
    before = V8.read_bytes()
    out = V.create(V8, [
        {"name": "Sætpunkt", "xpath": SP, "range": [19, 23], "decimals": 1},
        {"name": "Effekt", "xpath": "DIS2/HEATING/max_power", "values": [0.5, 1, 2]},
        {"name": "CO2 ude", "xpath": "/DIS2/SITE/co2", "value": 400},
        {"name": "Højde", "xpath": "/DIS2/VECTOR3D[z='2.8']/z", "range": [2.6, 3.2], "step": 0.2},
    ], samples=5, seed=1, output_dir=tmp_path)
    assert V8.read_bytes() == before
    vdir = out["dir"]
    files = sorted(p.name for p in (vdir / "models").iterdir())
    assert files == [f"{i:04d}.bsimxml" for i in range(6)]
    assert (vdir / "models" / "0000.bsimxml").read_bytes() == before
    spec = json.loads((vdir / "variation.json").read_text(encoding="utf-8"))
    assert spec["baseline_values"]["Sætpunkt"] == "25" and spec["baseline_values"]["CO2 ude"] == "350"
    for m in spec["models"][1:]:
        model = Model.load(vdir / "models" / m["file"])
        assert model.xpath("/" + SP)[0].text == V.fmt(m["values"]["Sætpunkt"])
        assert 19 <= m["values"]["Sætpunkt"] <= 23 and m["values"]["Effekt"] in (0.5, 1, 2)
        assert {e.text for e in model.xpath("/DIS2/VECTOR3D[@rid='#46']/z")} == {V.fmt(m["values"]["Højde"])}
        assert model.xpath("/DIS2/SITE/co2")[0].text == "400"
    matrix = (vdir / "input_matrix.csv").read_text(encoding="utf-8-sig").splitlines()
    assert matrix[0] == "model,Sætpunkt,Effekt,CO2 ude,Højde" and len(matrix) == 7


def test_create_refuses_bad_xpaths_and_values(tmp_path):
    with pytest.raises(V.VariationError, match="selects nothing"):
        V.create(V8, [{"name": "x", "xpath": "/DIS2/NOPE/field", "range": [0, 1]}], 2, output_dir=tmp_path)
    with pytest.raises(V.VariationError, match="u_value|computed"):
        V.create(V8, [{"name": "u", "xpath": "/DIS2/WINDOOR/u_value", "range": [0.5, 1]}], 2, output_dir=tmp_path)
    with pytest.raises(V.VariationError, match="is a number"):
        V.create(V8, [{"name": "t", "xpath": SP, "values": ["varm"]}], 2, output_dir=tmp_path)


def test_time_filter_matches_the_old_script():
    inuse, _ = V.time_filter("inuse")  # Mon-Fri, hours 9-16 (08:00-16:00)
    assert inuse((2011, 1, 3, 9)) and inuse((2011, 1, 3, 16)) and not inuse((2011, 1, 3, 8))
    assert not inuse((2011, 1, 8, 12))  # Saturday
    f, desc = V.time_filter({"weekdays": ["man", "tir"], "hours": [8, 17], "exclude": [["07-01", "08-15"]], "reverse": True})
    assert not f((2011, 1, 3, 10)) and f((2011, 7, 4, 10)) and f((2011, 1, 5, 10))
    assert V.time_filter("all")[0]((2011, 1, 1, 1))


def test_spearman_and_ranks():
    assert V.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1)
    assert V.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1)
    assert V.spearman([1, 1, 1], [1, 2, 3]) is None
    assert V._rank([3, 1, 3]) == [2.5, 1, 2.5]


def _fake_run(vdir, mid, top, heat):
    rd = vdir / "runs" / f"{mid}_x"
    rd.mkdir(parents=True)
    lines = ["Year\tMonth\tDay\tHour\tTop(Zone1)°C\tqHeating(Zone1)kW"]
    for i in range(48):
        d, h = divmod(i, 24)
        lines.append(f"2011\t1\t{3 + d}\t{h + 1}\t{str(top + (1 if h >= 12 else 0)).replace('.', ',')}\t{str(heat).replace('.', ',')}")
    (rd / f"{mid}_res.txt").write_text("\n".join(lines) + "\n", encoding="cp1252")
    return {"status": "OK", "ok": True, "seconds": 1.0, "run_dir": str(rd.relative_to(vdir))}


def test_aggregate_writes_excel_and_dataexplorer_and_ranks_sensitivity(tmp_path):
    out = V.create(V8, [{"name": "Sætpunkt", "xpath": SP, "range": [19, 23]},
                        {"name": "Glas", "xpath": "/DIS2/SITE/co2", "values": [350, 400]}], 6, output_dir=tmp_path)
    vdir, spec = V.load_spec(out["dir"])
    for m in spec["models"]:
        sp = m["values"]["Sætpunkt"]
        sp = float(sp) if isinstance(sp, str) else sp
        spec["runs"][m["id"]] = _fake_run(vdir, m["id"], top=sp + 1, heat=sp / 10)
    spec["runs"]["0003"] = {"status": "MODEL_LOAD", "ok": False, "error": "x"}
    V.save_spec(vdir, spec)
    r = V.aggregate(vdir, [{"variable": "Top", "object": "Zone1", "evaluation": "hours_above", "value": 22},
                           {"variable": "qHeating", "evaluation": "sum"}], "inuse", name="test")
    assert r["missing"] == ["0003"] and r["rows"] == 7
    assert r["metrics"] == ["hours_above_22__Top(Zone1)°C", "sum__qHeating(Zone1)kW"]
    heat = r["summary"][1]
    assert heat["sensitivitet"][0]["parameter"] == "Sætpunkt" and heat["sensitivitet"][0]["rho"] == 1.0
    assert heat["basis"] == pytest.approx(2.5 * 16)  # baseline 25 °C: 2.5 kW x 16 in-use hours (Mon-Tue 9-16)
    from openpyxl import load_workbook
    ws = load_workbook(r["xlsx"])["Resultater"]
    assert [c.value for c in ws[1]] == ["model", "Sætpunkt", "Glas", *r["metrics"]]
    assert ws.max_row == 8
    txt = r["dataexplorer"].read_text(encoding="utf-8").splitlines()
    assert txt[0].split("\t")[0] == "Sætpunkt" and len(txt) == 7 and "," not in txt[1]  # failed model left out


def test_status_and_model_selection(tmp_path):
    out = V.create(V8, [{"name": "s", "xpath": SP, "range": [19, 23]}], 12, output_dir=tmp_path)
    _, spec = V.load_spec(out["dir"])
    assert [m["id"] for m in V.select_models(spec, "1-3, 10")] == ["0001", "0002", "0003", "0010"]
    st = V.status(out["dir"])
    assert st["models"] == 13 and st["counts"] == {"NOT_RUN": 13} and st["running"] is False
    with pytest.raises(V.VariationError, match="range"):
        V.select_models(spec, "a-b")


@pytest.mark.bsim
def test_real_variation_end_to_end(real_cli, tmp_path):
    model = tmp_path / V8.name
    shutil.copy2(V8, model)
    c = server.create_variation(str(model), [{"name": "Sætpunkt", "xpath": SP, "values": [18, 22, 26]},
                                             {"name": "Effekt", "xpath": "/DIS2/HEATING/max_power", "range": [0.5, 3]}],
                                samples=4, seed=2)
    assert c["ok"], c
    r = V.run(c["dir"], workers=3, wait=True)
    assert r["queued"] == 5
    st = server.get_variation_status(c["dir"])
    assert st["counts"] == {"OK": 5}, st
    assert not list(Path(c["dir"]).glob("runs/*/*.g97"))  # raw files removed after OK
    res = server.variation_results(c["dir"], time="inuse")
    assert res["ok"] and res["rows"] == 5, res
    heat = next(s for s in res["summary"] if s["nøgletal"].startswith("sum__qHeating"))
    assert heat["min"] < heat["maks"]
    assert {s["parameter"] for s in heat["sensitivitet"]} == {"Sætpunkt", "Effekt"}
    p = server.variation_pcp(c["dir"], time="inuse", tom_repetitions=20)
    assert p["ok"] and Path(p["html"]).is_file() and p["models"] == 4, p


def test_hang_watchdog_restarts_a_run_that_uses_no_cpu(tmp_path, monkeypatch):
    """A BSimCLI stand-in that sleeps (no CPU) on its first start and finishes on the second."""
    import subprocess
    import sys
    import threading
    import time as _time
    from bsim_mcp.adapter import cli
    marker = tmp_path / "started_once"
    calls = []

    def fake_start(model, runs_root, **kw):
        calls.append(1)
        rd = cli.new_run_dir(Path(runs_root), Path(model).stem)
        code = "pass" if marker.exists() else "import time; time.sleep(30)"
        marker.touch()
        proc = subprocess.Popen([sys.executable, "-c", code])
        run = cli.Run(rd, Path(model), Path(model), rd / "x_res.txt", rd / "x.log", proc, _time.monotonic(), 60)

        def watch():
            proc.wait()
            run.result = cli.RunResult(proc.returncode == 0, proc.returncode,
                                       "OK" if proc.returncode == 0 else "CRASH", "", run.elapsed, rd,
                                       Path(model), None, rd / "x.log")
        run.thread = threading.Thread(target=watch, daemon=True)
        run.thread.start()
        return run

    monkeypatch.setattr(cli, "start", fake_start)
    monkeypatch.setattr(V, "HANG_AFTER_S", 1.0)
    monkeypatch.setattr(V, "STAGGER_S", 0.0)
    res, attempts = V._simulate(tmp_path / "m.xml", tmp_path / "runs")
    assert attempts == 2 and res.ok and len(calls) == 2
    p = subprocess.Popen([sys.executable, "-c", "sum(range(10**7))"])
    _time.sleep(0.3)
    assert V.cpu_seconds(p) is not None
    p.wait()
