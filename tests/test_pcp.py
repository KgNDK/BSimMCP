import json
import re

import numpy as np
import pytest
from scipy.stats import ks_2samp

from bsim_mcp.adapter import cli, pcp
from bsim_mcp.adapter import variation as V


def _table(n=60, seed=0):
    rng = np.random.default_rng(seed)
    a, b = rng.random(n), rng.random(n)
    glas = [["31.01.100", "31.01.101", "31.01.102"][i % 3] for i in range(n)]
    y1 = 100 * a + 5 * b + rng.normal(0, 1, n)  # a dominates
    header = ["model", "A", "B", "Glas", "Fast", "hours_above_26__Top(Z)°C", "sum__qHeating(Z)kW"]
    rows = [["0000", 0.5, 0.5, "31.01.100", 3, 50.0, 10.0]]
    rows += [[f"{i + 1:04d}", float(a[i]), float(b[i]), glas[i], 3, float(y1[i]), float(10 * b[i])] for i in range(n)]
    rows[5][5] = None  # a model without results
    params = [{"name": "A", "range": [0, 1]}, {"name": "B", "range": [0, 1]},
              {"name": "Glas", "values": ["31.01.102", "31.01.100", "31.01.101"]}, {"name": "Fast", "value": 3}]
    return {"header": header, "rows": rows, "parameters": params, "outputs": header[5:], "source": "x.xml",
            "baseline": [True] + [False] * n}


def test_columns_drop_baseline_missing_and_constant_and_code_text_inputs():
    d = pcp.columns_from_table(_table())
    assert len(d["ids"]) == 59 and "0000" not in d["ids"] and "0005" not in d["ids"]
    assert [c["name"] for c in d["columns"]] == ["A", "B", "Glas", "hours_above_26__Top(Z)°C", "sum__qHeating(Z)kW"]
    assert d["constant"] == ["Fast"]
    glas = d["columns"][2]
    assert glas["ticks"]["text"] == ["31.01.102", "31.01.100", "31.01.101"]  # order of 'values'
    assert set(glas["values"]) == {1.0, 2.0, 3.0}
    with pytest.raises(pcp.PcpError, match="Unknown"):
        pcp.columns_from_table(_table(), outputs=["nope"])


def test_ks2_matches_scipy():
    rng = np.random.default_rng(3)
    a, b = rng.random(40), rng.random(55) + 0.2
    assert pcp.ks2(a, b) == pytest.approx(ks_2samp(a, b).statistic)


def test_tom_ranks_the_dominant_input_first_and_dummy_low():
    d = pcp.columns_from_table(_table(200))
    ins = [c for c in d["columns"] if c["kind"] == "input"]
    outs = [c for c in d["columns"] if c["kind"] == "output"]
    X = np.array([c["values"] for c in ins]).T
    Y = np.array([c["values"] for c in outs]).T
    pct = pcp.tom(X, Y, reps=100)
    assert pct.shape == (2, 4) and np.allclose(pct.sum(axis=1), 100)
    assert pct[0].argmax() == 0 and pct[0][0] > 50  # A drives hours above
    assert pct[1].argmax() == 1  # B drives heating
    assert pct[0][3] < pct[0][0] / 3  # Dummy far below the real driver
    assert np.allclose(pcp.tom(X, Y, reps=20, seed=5), pcp.tom(X, Y, reps=20, seed=5))  # reproducible


def test_build_writes_one_offline_page_with_the_data(tmp_path):
    out = pcp.build(_table(), tmp_path / "pcp.html", color_by="sum__qHeating(Z)kW", reps=30, title="Test")
    page = (tmp_path / "pcp.html").read_text(encoding="utf-8")
    assert "<script src=" not in page and "parcoords" in page  # plotly.js inlined, no CDN
    data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S).group(1))
    assert data["color"] == "sum__qHeating(Z)kW" and len(data["ids"]) == 59
    assert data["tom"]["inputs"] == ["A", "B", "Glas", "Dummy"]
    assert out["tom"][0]["tom_pct"][0]["parameter"] == "A" and out["constant_inputs"] == ["Fast"]
    with pytest.raises(pcp.PcpError, match="color_by"):
        pcp.build(_table(), tmp_path / "x.html", color_by="A", reps=10)


def test_nan_results_are_not_ok(tmp_path):
    res = tmp_path / "m_res.txt"
    res.write_text("Year\tMonth\tDay\tHour\tTop(Banana)°C\n2011\t1\t1\t1\t-nan\n2011\t1\t1\t2\t21,5\n", encoding="cp1252")
    r = cli.interpret(0, "", 1.0, tmp_path, tmp_path / "m.xml", res, tmp_path / "m.log")
    assert not r.ok and r.status == "NAN_RESULTS" and "1 result row" in r.message
    res.write_text("Year\tMonth\tDay\tHour\tTop(Banana)°C\n2011\t1\t1\t1\t21,5\n", encoding="cp1252")
    assert cli.interpret(0, "", 1.0, tmp_path, tmp_path / "m.xml", res, tmp_path / "m.log").ok  # 'nan' in a name
    assert V._evaluate({"evaluation": "hours_above", "value": 26}, [27.0, float("nan")]) is None


def test_variation_reruns_a_model_with_nan_results(tmp_path, monkeypatch):
    statuses = iter(["NAN_RESULTS", "NAN_RESULTS", "OK"])

    class FakeRun:
        def __init__(self, rd):
            self.run_dir, self.elapsed, self.proc = rd, 0.0, None

    def fake_start(model, runs_root, **kw):
        rd = cli.new_run_dir(runs_root, "m")
        return FakeRun(rd)

    def fake_wait(run, timeout=None):
        st = next(statuses)
        return cli.RunResult(st == "OK", 0, st, "", 1.0, run.run_dir, tmp_path / "m.xml", None, tmp_path / "m.log")

    monkeypatch.setattr(cli, "start", fake_start)
    monkeypatch.setattr(cli, "wait", fake_wait)
    monkeypatch.setattr(V, "STAGGER_S", 0.0)
    res, attempts = V._simulate(tmp_path / "m.xml", tmp_path / "runs")
    assert res.ok and attempts == 3
    assert len(list((tmp_path / "runs").iterdir())) == 1  # failed attempts' folders removed
