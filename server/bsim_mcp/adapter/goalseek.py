"""Goal seeking: the value of one input (one or more fields set together) closest to a preferred
end of a range that still meets requirements on the results, e.g. the lowest air change that
keeps hours above 27 °C in use at or below 100.

Each round simulates a few values in parallel (the same runner as variations: staggered starts,
hang watchdog, NaN re-runs) and narrows the interval where the requirements switch from unmet to
met, until it is no wider than one step. This assumes the requirements switch once over the
range (a monotonic effect); more switches are reported, not hidden.

A search lives in <model folder>/searches/<model>_<time>/ with search.json, models/ and runs/.
"""

from __future__ import annotations

import json
import math
import shutil
import threading
import time as _time
from datetime import datetime
from pathlib import Path

from bsim_mcp.adapter import cli
from bsim_mcp.adapter import variation as pv
from bsim_mcp.adapter.model import Model, ModelError

SEARCH_FILE = "search.json"
MAX_ROUNDS = 12
_LOCK = threading.Lock()
_JOBS: dict[str, threading.Thread] = {}


class SearchError(ValueError):
    pass


def _decimals(step: float) -> int:
    s = f"{step:.10f}".rstrip("0")
    return max(0, len(s.split(".")[1]) if "." in s else 0)


def _snap(x: float, low: float, step: float, dec: int) -> float:
    return round(low + round((x - low) / step) * step, dec)


def check_constraints(constraints: list[dict]) -> list[dict]:
    if not constraints:
        raise SearchError("Give at least one requirement, e.g. {'variable': 'Top', 'object': 'Zone1', "
                          "'evaluation': 'hours_above', 'value': 27, 'max': 100}")
    out = []
    for c in constraints:
        c = dict(c)
        if c.get("evaluation") not in pv.EVALUATIONS:
            raise SearchError(f"evaluation must be one of {pv.EVALUATIONS}: {c}")
        if c["evaluation"] in ("hours_above", "hours_below") and not isinstance(c.get("value"), (int, float)):
            raise SearchError(f"{c['evaluation']} needs a number in 'value': {c}")
        if not c.get("variable"):
            raise SearchError(f"requirement without 'variable': {c}")
        if ("max" in c) == ("min" in c):
            raise SearchError(f"each requirement needs either 'max' (result <= max) or 'min' (result >= min): {c}")
        bound = c.get("max", c.get("min"))
        if not isinstance(bound, (int, float)):
            raise SearchError(f"'max'/'min' must be a number: {c}")
        out.append(c)
    return out


def _label(c: dict) -> str:
    ev = c["evaluation"] + (f"_{pv.fmt(c['value'])}" if "value" in c and c["evaluation"].startswith("hours") else "")
    target = f"{c['variable']}({c['object']})" if c.get("object") else c["variable"]
    op = f"<= {pv.fmt(c['max'])}" if "max" in c else f">= {pv.fmt(c['min'])}"
    return f"{ev} {target} {op}"


def create(source: str | Path, xpath: str | list[str], low: float, high: float, constraints: list[dict],
           time_spec="all", prefer: str = "low", step: float | None = None, output_dir: str | Path | None = None) -> Path:
    src = Path(source).expanduser().resolve()
    base = Model.load(src)
    xpaths = [xpath] if isinstance(xpath, str) else list(xpath)
    xpaths = [x if x.startswith("/") else "/" + x for x in xpaths]
    if not xpaths:
        raise SearchError("xpath is empty")
    if not (isinstance(low, (int, float)) and isinstance(high, (int, float)) and low < high):
        raise SearchError("low and high must be numbers with low < high")
    if prefer not in ("low", "high"):
        raise SearchError("prefer must be 'low' or 'high' (the end of the range you would rather have)")
    step = float(step) if step else (high - low) / 100
    if step <= 0 or step > (high - low):
        raise SearchError("step must be > 0 and not larger than high - low")
    constraints = check_constraints(constraints)
    pv.time_filter(time_spec)  # validate early
    current = []
    for x in xpaths:
        hits = base.xpath(x)
        if not isinstance(hits, list) or not hits:
            raise SearchError(f"XPath '{x}' selects nothing")
        current += [(h.text or "").strip() for h in hits]
    probe = Model(src, src.read_bytes())  # refuses non-number fields, u_value, ... before anything runs
    try:
        for x in xpaths:
            probe.set_value(x, pv.fmt(low))
    except ModelError as e:
        raise SearchError(str(e)) from None

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(output_dir).expanduser() if output_dir else src.parent / "searches"
    sdir = root / f"{src.stem}_{stamp}"
    n = 2
    while sdir.exists():
        sdir = root / f"{src.stem}_{stamp}_{n}"
        n += 1
    (sdir / "models").mkdir(parents=True)
    spec = {"version": 1, "created": stamp, "source": str(src), "xpaths": xpaths, "current": current,
            "low": low, "high": high, "step": step, "decimals": _decimals(step), "prefer": prefer,
            "constraints": constraints, "time": time_spec, "state": "created", "evaluations": []}
    save(sdir, spec)
    return sdir


def save(sdir: Path, spec: dict) -> None:
    from bsim_mcp.adapter import jsonfile
    jsonfile.write(sdir / SEARCH_FILE, spec)


def load(sdir: str | Path) -> tuple[Path, dict]:
    sdir = Path(sdir).expanduser()
    if sdir.is_file():
        sdir = sdir.parent
    f = sdir / SEARCH_FILE
    if not f.exists():
        raise SearchError(f"{sdir} is not a search folder (no {SEARCH_FILE})")
    from bsim_mcp.adapter import jsonfile
    return sdir, jsonfile.read(f)


def _evaluate_run(run_dir: Path, constraints: list[dict], pred) -> dict:
    from bsim_mcp.adapter.results import read_results
    res = read_results(cli.find_results(run_dir))
    idx = [i for i, t in enumerate(res.times) if pred(t)]
    out = {}
    met = True
    for c in constraints:
        col = pv._find_column(res, c)
        v = pv._evaluate(c, [col.values[i] for i in idx if i < len(col.values)])
        if v is None:
            raise SearchError(f"{_label(c)}: no valid values in the chosen hours")
        out[_label(c)] = round(v, 3)
        met = met and (v <= c["max"] if "max" in c else v >= c["min"])
    return {"results": out, "met": met}


def _variables(constraints: list[dict]) -> list[str]:
    return sorted({f"{c['variable']}({c['object']})" if c.get("object") else c["variable"] for c in constraints})


def _one(sdir: Path, spec: dict, x: float, base: Model, raw: bytes, base_issues: set, pred) -> dict:
    src = Path(spec["source"])
    name = f"x_{pv.fmt(x)}".replace("-", "m")
    target = sdir / "models" / f"{name}{src.suffix}"
    if not target.exists():
        pv.write_variant(src, raw, base, base_issues, [(xp, pv.fmt(x)) for xp in spec["xpaths"]], target, name)
    res, attempts = pv._simulate(target, sdir / "runs", variables=_variables(spec["constraints"]),
                                 database_from=src, group=sdir)
    e = {"value": x, "model": str(target.relative_to(sdir)), "run_dir": str(res.run_dir.relative_to(sdir)),
         "ok": res.ok, "seconds": round(res.seconds, 1)}
    if attempts > 1:
        e["attempts"] = attempts
    if not res.ok:
        e["error"] = f"{res.status}: {res.message[:200]}"
        return e
    for f in res.run_dir.iterdir():
        if f.suffix.lower() in pv.RAW_SUFFIXES:
            f.unlink(missing_ok=True)
    e.update(_evaluate_run(res.run_dir, spec["constraints"], pred))
    return e


def _next_points(spec: dict, workers: int) -> tuple[list[float], dict | None]:
    """Values to simulate next, or ([], result) when the search is finished."""
    low, high, step, dec = spec["low"], spec["high"], spec["step"], spec["decimals"]
    evals = sorted((e for e in spec["evaluations"] if e["ok"]), key=lambda e: e["value"],
                   reverse=spec["prefer"] == "high")  # ordered from the preferred end
    done = {e["value"] for e in spec["evaluations"]}
    if not evals:
        k = max(workers, 2)
        pts = [_snap(low + (high - low) * i / (k - 1), low, step, dec) for i in range(k)]
        return sorted(set(pts)), None
    met = [e["met"] for e in evals]
    switches = sum(1 for a, b in zip(met, met[1:]) if a != b)
    if met[0]:
        return [], {"found": True, "value": evals[0]["value"], "why": "the preferred end already meets the requirements"}
    if not any(met):
        return [], {"found": False, "why": "no value in the range meets the requirements"}
    i = met.index(True)
    u, s = evals[i - 1]["value"], evals[i]["value"]
    note = None if switches == 1 else f"the requirements switch {switches} times over the tested values (not monotonic)"
    if abs(s - u) <= step * 1.0001:
        r = {"found": True, "value": s, "unmet_neighbour": u}
        if note:
            r["note"] = note
        return [], r
    a, b = min(u, s), max(u, s)
    k = workers
    pts = {_snap(a + (b - a) * j / (k + 1), low, step, dec) for j in range(1, k + 1)}
    pts = sorted(p for p in pts if a < p < b and p not in done)
    if not pts:  # interval narrower than the grid allows: the satisfied side is the answer
        r = {"found": True, "value": s, "unmet_neighbour": u}
        if note:
            r["note"] = note
        return [], r
    return pts, None


def run(sdir: str | Path, workers: int = 4, wait: bool = False) -> None:
    sdir, spec = load(sdir)
    if not 1 <= workers <= 16:
        raise SearchError("workers must be 1-16")
    key = str(sdir.resolve())
    if key in _JOBS and _JOBS[key].is_alive():
        raise SearchError("This search is already running")
    cli.find_cli()
    pred, tdesc = pv.time_filter(spec["time"])
    src = Path(spec["source"])
    raw = src.read_bytes()
    base = Model(src, raw)
    base_issues = {json.dumps(i, sort_keys=True) for i in base.validate()}
    spec["time_desc"] = tdesc
    cli.release_group(sdir)

    def job() -> None:
        from concurrent.futures import ThreadPoolExecutor
        with _LOCK:
            spec["state"], spec["started"] = "running", datetime.now().isoformat(timespec="seconds")
            save(sdir, spec)
        try:
            for rnd in range(1, MAX_ROUNDS + 1):
                pts, result = _next_points(spec, workers)
                if result is not None:
                    break
                if cli.group_stopped(sdir):
                    raise cli.Cancelled("stopped on request")
                with ThreadPoolExecutor(max_workers=workers) as ex:
                    new = list(ex.map(lambda x: _one(sdir, spec, x, base, raw, base_issues, pred), pts))
                for e in new:
                    e["round"] = rnd
                with _LOCK:
                    spec["evaluations"] += new
                    spec["rounds"] = rnd
                    save(sdir, spec)
                if cli.group_stopped(sdir):
                    raise cli.Cancelled("stopped on request")
                failed = [e for e in new if not e["ok"]]
                if failed:
                    result = {"found": False, "why": f"{len(failed)} simulation(s) failed: {failed[0]['error']}"}
                    break
            else:
                result = {"found": False, "why": f"stopped after {MAX_ROUNDS} rounds"}
            if result.get("found"):
                best = next(e for e in spec["evaluations"] if e["value"] == result["value"] and e["ok"])
                result["model"] = best["model"]
                result["results"] = best["results"]
            state = "done"
        except cli.Cancelled:
            result, state = {"found": False, "why": "stopped on request"}, "cancelled"
        except Exception as e:  # noqa: BLE001 - report in the search file
            result, state = {"found": False, "why": f"error: {e}"[:300]}, "error"
        with _LOCK:
            spec["state"], spec["result"] = state, result
            spec["finished"] = datetime.now().isoformat(timespec="seconds")
            save(sdir, spec)

    t = threading.Thread(target=job, name=f"search-{sdir.name}", daemon=True)
    _JOBS[key] = t
    t.start()
    if wait:
        t.join()


def wait(sdir: str | Path, seconds: float) -> None:
    t = _JOBS.get(str(Path(sdir).resolve()))
    if t is not None:
        t.join(timeout=max(0.0, seconds))


def summary(sdir: str | Path) -> dict:
    sdir, spec = load(sdir)
    rows = sorted(spec["evaluations"], key=lambda e: e["value"])
    out = {"dir": str(sdir), "state": spec["state"], "source": spec["source"], "xpaths": spec["xpaths"],
           "current_value": spec["current"][:3], "range": [spec["low"], spec["high"]], "step": spec["step"],
           "prefer": spec["prefer"], "requirements": [_label(c) for c in spec["constraints"]],
           "time": spec.get("time_desc", spec["time"]), "rounds": spec.get("rounds", 0),
           "simulations": len(rows),
           "tested": [{"value": e["value"], **({"met": e["met"], **e["results"]} if e["ok"] else {"error": e["error"]})}
                      for e in rows][:40]}
    if spec.get("result"):
        r = dict(spec["result"])
        if r.get("model"):
            r["model"] = str(sdir / r["model"])
        out["result"] = r
    return out


def pareto(table: dict, objectives: list[dict]) -> list[int]:
    """Indices of the rows (models, baseline excluded) that no other row beats on every objective.
    objectives: [{"metric": column name, "direction": "min" | "max"}]."""
    header = table["header"]
    cols = []
    for o in objectives:
        if o.get("metric") not in header:
            raise SearchError(f"Unknown metric '{o.get('metric')}'; choose from {table['outputs']}")
        if o.get("direction", "min") not in ("min", "max"):
            raise SearchError("direction must be 'min' or 'max'")
        cols.append((header.index(o["metric"]), 1 if o.get("direction", "min") == "min" else -1))
    rows = [(i, [r[c] * s for c, s in cols]) for i, r in enumerate(table["rows"])
            if not table["baseline"][i] and all(isinstance(r[c], (int, float)) and not math.isnan(r[c]) for c, _ in cols)]
    front = []
    for i, v in rows:
        dominated = any(all(b <= a for a, b in zip(v, w)) and any(b < a for a, b in zip(v, w)) for j, w in rows if j != i)
        if not dominated:
            front.append(i)
    return front
