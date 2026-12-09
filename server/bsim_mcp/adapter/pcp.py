"""Interactive parallel coordinate plot (PCP) of a parameter variation, as one self-contained HTML file.

Ported from the local Dash tool PlotlyPCP.py (Simon Melgaard; generalised by group IE10, AAU) into a
static page: no server, opens offline by double-click. Features kept from the tool:
  - one axis per varied input and per result, one line per model, coloured by a chosen result
    (20-step green -> red scale, dark green = lowest);
  - histograms along the axes that follow the filter;
  - filtering by dragging on the axes or by min/max cells; visible count, min/max and rows;
  - text inputs (e.g. SfB codes) as numbered categories with their labels on the axis;
  - TOM sensitivity (KS distance between 'behavioural' and other runs, as _tom_rep_local in the tool):
    computed here for all data, recomputed in the browser for the visible runs.
See docs/parameter-variation.md.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path

import numpy as np

COLOR_STOPS = [
    "#006837", "#1a9850", "#43a95a", "#66bd63", "#86c96a",
    "#a6d96a", "#c0e17d", "#d9ef8b", "#edf5a8", "#ffffbf",
    "#fff1a1", "#fee08b", "#fed07d", "#fdbf6f", "#fdae61",
    "#f88a51", "#f46d43", "#e85f4f", "#e0483b", "#d73027",
]


class PcpError(ValueError):
    pass


# ---- data -------------------------------------------------------------------------------------------

def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and math.isnan(v) else float(v)
    try:
        return float(str(v).replace(",", "."))
    except ValueError:
        return None


def columns_from_table(t: dict, outputs: list[str] | None = None, include_baseline: bool = False) -> dict:
    """Axes from variation.aggregate()['_table']: varied inputs first, then results.

    Rows without results are dropped; inputs that do not vary are left out (listed in 'constant');
    text inputs become categories 1..n in the order of the parameter's 'values' list.
    """
    header, rows = t["header"], t["rows"]
    pnames = [p["name"] for p in t["parameters"]]
    outs = outputs or t["outputs"]
    unknown = [o for o in outs if o not in t["outputs"]]
    if unknown:
        raise PcpError(f"Unknown result column(s) {unknown}; available: {t['outputs']}")
    keep = [i for i, r in enumerate(rows)
            if (include_baseline or not t["baseline"][i]) and all(_num(r[header.index(o)]) is not None for o in outs)]
    if len(keep) < 2:
        raise PcpError(f"Only {len(keep)} model(s) have results; the PCP needs at least 2")
    cols, constant = [], []
    for p in t["parameters"]:
        j = header.index(p["name"])
        raw = [rows[i][j] for i in keep]
        nums = [_num(v) for v in raw]
        if all(v is not None for v in nums) and not (isinstance(p.get("values"), list)
                                                     and any(isinstance(x, str) for x in p["values"])):
            if len(set(nums)) <= 1:
                constant.append(p["name"])
                continue
            cols.append({"name": p["name"], "kind": "input", "values": nums})
        else:
            order = [str(x) for x in p["values"]] if isinstance(p.get("values"), list) else []
            labels = order + sorted({str(v) for v in raw} - set(order))
            labels = [x for x in labels if x in {str(v) for v in raw}]
            if len(labels) <= 1:
                constant.append(p["name"])
                continue
            code = {lab: k + 1 for k, lab in enumerate(labels)}
            cols.append({"name": p["name"], "kind": "input", "values": [float(code[str(v)]) for v in raw],
                         "ticks": {"vals": list(range(1, len(labels) + 1)), "text": labels}})
    if not cols:
        raise PcpError("No input varies between the models with results")
    for o in outs:
        j = header.index(o)
        cols.append({"name": o, "kind": "output", "values": [_num(rows[i][j]) for i in keep]})
    return {"ids": [rows[i][0] for i in keep], "columns": cols, "constant": constant}


# ---- TOM sensitivity (port of PlotlyPCP.py: _ks2_distance, _tom_rep_local, TOM) --------------------

def ks2(a: np.ndarray, b: np.ndarray) -> float:
    a, b = np.sort(a), np.sort(b)
    if len(a) == 0 or len(b) == 0:
        return 0.0
    allv = np.concatenate([a, b])
    d = np.searchsorted(a, allv, side="right") / len(a) - np.searchsorted(b, allv, side="right") / len(b)
    return max(float(np.clip(-d.min(), 0, 1)), float(d.max()))


def tom(X: np.ndarray, Y: np.ndarray, reps: int = 300, dummy: bool = True, seed: int = 0) -> np.ndarray:
    """Share (%) of the total sensitivity of each input, per output: shape (outputs, inputs[+dummy]).

    For each repetition and output, a window of N/2 runs is taken from the runs sorted by that
    output at a random start (wrapping around, as in the tool); each input's KS distance between
    the runs inside and outside the window is averaged over the repetitions and normalised per output.
    """
    rng = np.random.default_rng(seed)
    n = X.shape[0]
    if dummy:
        X = np.column_stack([X, rng.integers(0, 100, n) / 100.0])
    q = int(n / 2)
    ks = np.zeros((Y.shape[1], X.shape[1]))
    order = [np.argsort(Y[:, k], kind="stable") for k in range(Y.shape[1])]
    for _ in range(reps):
        for k in range(Y.shape[1]):
            start = int(rng.integers(0, n + 1))  # random.randint(0, N) includes N
            if start + q <= n:
                beh = order[k][start:start + q]
            else:
                end = int(-1 * (n - (start + q))) + 1
                beh = np.concatenate([order[k][start:], order[k][:end]])
            mask = np.zeros(n, bool)
            mask[beh] = True
            for i in range(X.shape[1]):
                ks[k, i] += ks2(X[mask, i], X[~mask, i])
    ks /= reps
    tot = ks.sum(axis=1, keepdims=True)
    tot[tot == 0] = 1
    return ks / tot * 100


# ---- page -------------------------------------------------------------------------------------------

def build(table: dict, target: Path, *, outputs: list[str] | None = None, color_by: str | None = None,
          reps: int = 300, reps_interactive: int = 100, min_n: int = 30, dummy: bool = True,
          title: str = "", time_desc: str = "") -> dict:
    data = columns_from_table(table, outputs)
    cols = data["columns"]
    ins = [c for c in cols if c["kind"] == "input"]
    outs = [c for c in cols if c["kind"] == "output"]
    color = color_by or outs[0]["name"]
    if color not in [c["name"] for c in outs]:
        raise PcpError(f"color_by must be one of the result columns: {[c['name'] for c in outs]}")
    X = np.array([c["values"] for c in ins], float).T
    Y = np.array([c["values"] for c in outs], float).T
    pct = tom(X, Y, reps, dummy)
    inputs_tom = [c["name"] for c in ins] + (["Dummy"] if dummy else [])
    payload = {
        "title": title, "time": time_desc, "ids": data["ids"], "columns": cols, "constant": data["constant"],
        "color": color, "stops": COLOR_STOPS,
        "tom": {"inputs": inputs_tom, "outputs": [c["name"] for c in outs],
                "pct": [[round(float(v), 2) for v in row] for row in pct], "reps": reps},
        "settings": {"repsInteractive": reps_interactive, "minN": min_n, "dummy": dummy},
    }
    from plotly.offline import get_plotlyjs
    template = Path(__file__).with_name("pcp_template.html").read_text(encoding="utf-8")
    # data before the library, so nothing inside plotly.js can be mistaken for a placeholder
    page = (template.replace("__TITLE__", html.escape(title or "Parametervariation"))
            .replace("__DATA__", json.dumps(payload, ensure_ascii=False).replace("</", "<\\/"))
            .replace("__PLOTLYJS__", get_plotlyjs()))
    target.write_text(page, encoding="utf-8")
    top = []
    for k, o in enumerate(payload["tom"]["outputs"]):
        ranked = sorted(zip(inputs_tom, pct[k]), key=lambda t: -t[1])
        top.append({"nøgletal": o, "tom_pct": [{"parameter": n, "pct": round(float(v), 1)} for n, v in ranked[:4]],
                    **({"dummy_pct": round(float(pct[k][-1]), 1)} if dummy else {})})
    return {"html": target, "models": len(data["ids"]), "inputs": [c["name"] for c in ins],
            "outputs": [c["name"] for c in outs], "constant_inputs": data["constant"], "color_by": color,
            "tom": top}
