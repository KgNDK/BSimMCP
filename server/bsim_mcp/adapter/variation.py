"""Parameter variation: many variants of one baseline model, simulated in parallel, results aggregated.

Ported from the BSim Parameter Variation (local version) Excel/AutoIt workflow; see
docs/parameter-variation.md for the sources and how each part maps.

Layout of a variation folder:
    variation.json      spec, values per model and run state (the single source of truth)
    input_matrix.csv    model id + one column per parameter
    models/0000.<ext>   the baseline, unchanged; 0001.<ext>, ... the variants
    runs/<id>_<time>/   one BSimCLI run per model
"""
from __future__ import annotations

import ast
import csv
import json
import math
import re
import threading
import time
import warnings
from datetime import date, datetime
from pathlib import Path
from statistics import NormalDist, median

from bsim_mcp.adapter import cli
from bsim_mcp.adapter.model import Model, ModelError, diff

SPEC_FILE = "variation.json"
MAX_SAMPLES = 10000
KINDS = ("range", "values", "normal", "table", "expression", "value")
RAW_SUFFIXES = (".g97", ".s97")
GEOMETRY = {"VERTEX", "EDGE", "FACE", "FACE_SIDE", "CELL", "RELATIVE_POSITION"}  # only counted by model.diff


class VariationError(ValueError):
    pass


# ---- parameters -------------------------------------------------------------------------------------

_FUNCS = {"min": min, "max": max, "abs": abs, "round": round, "ceil": math.ceil, "floor": math.floor,
          "sqrt": math.sqrt, "log": math.log, "exp": math.exp,
          "norm_inv": lambda p, mean=0.0, std=1.0: NormalDist(mean, std).inv_cdf(min(max(p, 1e-12), 1 - 1e-12))}
_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name, ast.Load, ast.Call, ast.IfExp,
          ast.Compare, ast.BoolOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
          ast.USub, ast.UAdd, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq, ast.And, ast.Or, ast.Not)


def _compile(expr: str, name: str):
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise VariationError(f"{name}: expression '{expr}' is not valid ({e.msg})") from None
    for node in ast.walk(tree):
        if not isinstance(node, _NODES):
            raise VariationError(f"{name}: '{type(node).__name__}' is not allowed in an expression; use numbers, "
                                 f"+ - * / ** %, comparisons, 'a if c else b' and {sorted(_FUNCS)}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in _FUNCS):
            raise VariationError(f"{name}: only these functions are allowed: {sorted(_FUNCS)}")
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - set(_FUNCS)
    return compile(tree, f"<{name}>", "eval"), names


def _pick(seq: list, s: float):
    """Excel's INDEX(list, IF(s=0, 1, ROUNDUP(s*n, 0)))."""
    n = len(seq)
    i = 1 if s <= 0 else min(n, math.ceil(s * n - 1e-12))
    return seq[i - 1]


class Parameter:
    def __init__(self, spec: dict, index: int):
        if not isinstance(spec, dict):
            raise VariationError(f"Parameter {index + 1} must be an object with name, xpath and a distribution")
        self.spec = spec
        self.name = str(spec.get("name") or "").strip()
        if not self.name:
            raise VariationError(f"Parameter {index + 1} has no name")
        x = spec.get("xpath")
        self.xpaths = [] if x in (None, "") else [x] if isinstance(x, str) else list(x)
        self.xpaths = [p if p.startswith("/") else "/" + p for p in self.xpaths]
        kinds = [k for k in KINDS if k in spec]
        if len(kinds) != 1:
            raise VariationError(f"{self.name}: give exactly one of {', '.join(KINDS)} (got {kinds or 'none'})")
        self.kind = kinds[0]
        self.decimals = spec.get("decimals")
        self.step = spec.get("step")
        dim = spec.get("dim")
        self.dims: list[int] = [] if dim is None else [dim] if isinstance(dim, int) else list(dim)
        if any(not isinstance(d, int) or d < 1 for d in self.dims):
            raise VariationError(f"{self.name}: dim must be a positive whole number (or a list of two for a table)")
        self.code, self.names = None, set()
        v = spec[self.kind]
        if self.kind == "range":
            if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(a, (int, float)) for a in v)):
                raise VariationError(f"{self.name}: range must be [min, max]")
            if self.step is not None:
                if not (isinstance(self.step, (int, float)) and self.step > 0):
                    raise VariationError(f"{self.name}: step must be a positive number")
                n = int(round((v[1] - v[0]) / self.step)) + 1
                self.levels = [v[0] + i * self.step for i in range(n) if v[0] + i * self.step <= v[1] + 1e-9]
        elif self.kind == "values":
            if not (isinstance(v, list) and v):
                raise VariationError(f"{self.name}: values must be a non-empty list")
            self.levels = list(v)
        elif self.kind == "normal":
            if not (isinstance(v, dict) and {"mean", "std", "min", "max"} <= set(v) and v["std"] > 0 and v["min"] < v["max"]):
                raise VariationError(f"{self.name}: normal needs mean, std (> 0), min and max (min < max)")
        elif self.kind == "table":
            if not (isinstance(v, list) and v and all(isinstance(r, list) and r for r in v)):
                raise VariationError(f"{self.name}: table must be a list of rows, e.g. [[5.4, 5.6], [5.8, 1.2]]")
            if len({len(r) for r in v}) != 1:
                raise VariationError(f"{self.name}: all table rows must have the same length")
            if self.dims and len(self.dims) != 2:
                raise VariationError(f"{self.name}: a table needs two dims, [row dim, column dim]")
        elif self.kind == "expression":
            self.code, self.names = _compile(str(v), self.name)
        if self.kind not in ("table",) and len(self.dims) > 1:
            raise VariationError(f"{self.name}: only a table takes two dims")

    @property
    def uses_seed(self) -> bool:
        return self.kind in ("range", "values", "normal", "table") or "s" in self.names

    @property
    def n_seeds(self) -> int:
        return 2 if self.kind == "table" else 1 if self.uses_seed else 0

    def grid_levels(self) -> int | None:
        if self.kind in ("values",) or (self.kind == "range" and self.step is not None):
            return len(self.levels)
        return None

    def value(self, seeds: list[float], dims_seed: dict[int, float], known: dict):
        v = self.spec[self.kind]
        s = seeds[0] if seeds else None
        if self.kind == "value":
            out = v
        elif self.kind == "range":
            out = _pick(self.levels, s) if self.step is not None else v[0] + s * (v[1] - v[0])
        elif self.kind == "values":
            out = _pick(self.levels, s)
        elif self.kind == "normal":
            out = v["min"] if s <= 0 else v["max"] if s >= 1 else \
                min(max(NormalDist(v["mean"], v["std"]).inv_cdf(s), v["min"]), v["max"])
        elif self.kind == "table":
            out = _pick(_pick(v, seeds[0]), seeds[1])
        else:
            env = {**known, **{f"d{d}": x for d, x in dims_seed.items()}}
            if s is not None:
                env["s"] = s
            missing = self.names - set(env)
            if missing:
                raise VariationError(f"{self.name}: unknown name(s) {sorted(missing)} in the expression; use other "
                                     "parameters' names, s (own seed) or d1, d2, ... (seed of a dim)")
            try:
                out = eval(self.code, {"__builtins__": {}, **_FUNCS}, env)  # AST checked in _compile
            except Exception as e:  # noqa: BLE001 - user expression
                raise VariationError(f"{self.name}: expression failed ({e})") from None
        if self.decimals is not None and isinstance(out, (int, float)) and not isinstance(out, bool):
            out = round(out, int(self.decimals))
        return out


def fmt(v) -> str:
    """A value as BSim XML text: decimal point, whole numbers without '.0'."""
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float):
        if v.is_integer() and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.10g}"
    return str(v).replace(",", ".") if re.fullmatch(r"[-+]?\d+,\d+", str(v).strip()) else str(v)


def parse_parameters(specs: list[dict]) -> list[Parameter]:
    if not specs:
        raise VariationError("No parameters: give a list like [{'name': ..., 'xpath': ..., 'range': [a, b]}]")
    params = [Parameter(s, i) for i, s in enumerate(specs)]
    names = [p.name for p in params]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise VariationError(f"Parameter names must be unique: {dup}")
    # automatic dims: one new dim per seed-using parameter without dim, after the highest given one
    nxt = max((d for p in params for d in p.dims), default=0) + 1
    for p in params:
        while len(p.dims) < p.n_seeds:
            p.dims.append(nxt)
            nxt += 1
    # evaluation order: expressions after the parameters they name
    order, done = [], set()
    pending = list(params)
    while pending:
        ready = [p for p in pending if not (p.names & set(names)) - done - {p.name}]
        if not ready:
            raise VariationError(f"Expressions refer to each other in a circle: {[p.name for p in pending]}")
        for p in ready:
            if p.name in p.names:
                raise VariationError(f"{p.name}: an expression cannot use its own name")
            order.append(p)
            done.add(p.name)
            pending.remove(p)
    return order


def all_dims(params: list[Parameter]) -> list[int]:
    return sorted({d for p in params for d in p.dims})


# ---- sampling ---------------------------------------------------------------------------------------

def sample(params: list[Parameter], n: int, method: str = "sobol", seed: int = 0, start_row: int = 1) -> list[dict[int, float]]:
    """One {dim: seed in [0, 1]} per model."""
    dims = all_dims(params)
    method = method.lower()
    if method == "grid":
        levels: dict[int, int] = {}
        for p in params:
            for d in p.dims:
                g = p.grid_levels()
                if g is None:
                    raise VariationError(f"{p.name}: grid sampling needs discrete levels (values, or range with step)")
                if levels.setdefault(d, g) != g:
                    raise VariationError(f"dim {d} is shared by parameters with different numbers of levels")
        rows = [{}]
        for d in dims:
            rows = [{**r, d: (i + 0.5) / levels[d]} for r in rows for i in range(levels[d])]
        if len(rows) > MAX_SAMPLES:
            raise VariationError(f"The grid has {len(rows)} combinations; at most {MAX_SAMPLES}")
        return rows
    if not 1 <= n <= MAX_SAMPLES:
        raise VariationError(f"samples must be 1-{MAX_SAMPLES}")
    if start_row < 1:
        raise VariationError("start_row must be 1 or more")
    if not dims:
        return [{} for _ in range(n)]
    if method == "sobol":
        from scipy.stats import qmc
        eng = qmc.Sobol(len(dims), scramble=True, seed=seed)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # balance warning for n not a power of 2
            if start_row > 1:
                eng.fast_forward(start_row - 1)
            m = eng.random(n)
    elif method == "random":
        import numpy as np
        m = np.random.default_rng(seed).random((start_row - 1 + n, len(dims)))[start_row - 1:]
    else:
        raise VariationError(f"sampling must be sobol, random or grid, not '{method}'")
    return [{d: float(row[j]) for j, d in enumerate(dims)} for row in m]


def values_for(params: list[Parameter], seeds: dict[int, float]) -> dict:
    known: dict = {}
    for p in params:
        known[p.name] = p.value([seeds[d] for d in p.dims], seeds, known)
    return known


# ---- generating models ------------------------------------------------------------------------------

def model_id(i: int) -> str:
    return f"{i:04d}"


def _baseline_values(model: Model, params: list[Parameter]) -> dict:
    out = {}
    for p in params:
        if not p.xpaths:
            out[p.name] = None
            continue
        texts = []
        for x in p.xpaths:
            try:
                hits = model.xpath(x)
            except Exception as e:  # lxml XPath syntax error
                raise VariationError(f"{p.name}: XPath '{x}' is not valid ({e})") from None
            if not isinstance(hits, list) or not hits:
                raise VariationError(f"{p.name}: XPath '{x}' selects nothing in the baseline model")
            texts += [(h.text or "").strip() for h in hits if hasattr(h, "text")]
        uniq = sorted(set(texts))
        out[p.name] = uniq[0] if len(uniq) == 1 else f"{len(uniq)} forskellige ({', '.join(uniq[:3])}...)"
    return out


def create(source: str | Path, parameters: list[dict], samples: int = 20, sampling: str = "sobol",
           seed: int = 0, start_row: int = 1, include_baseline: bool = True,
           output_dir: str | Path | None = None) -> dict:
    src_path = Path(source).expanduser().resolve()
    base = Model.load(src_path)
    raw = src_path.read_bytes()
    params = parse_parameters(parameters)
    baseline = _baseline_values(base, params)
    rows = sample(params, samples, sampling, seed, start_row)
    values = [values_for(params, r) for r in rows]

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(output_dir).expanduser() if output_dir else src_path.parent / "variations"
    vdir = root / f"{src_path.stem}_{stamp}"
    n = 2
    while vdir.exists():
        vdir = root / f"{src_path.stem}_{stamp}_{n}"
        n += 1
    (vdir / "models").mkdir(parents=True)
    ext = src_path.suffix
    base_issues = {json.dumps(i, sort_keys=True) for i in base.validate()}

    models = []
    if include_baseline:
        p0 = vdir / "models" / f"{model_id(0)}{ext}"
        p0.write_bytes(raw)
        models.append({"id": model_id(0), "file": p0.name, "baseline": True, "values": baseline})
    first = start_row if sampling.lower() != "grid" else 1
    for k, (seeds, vals) in enumerate(zip(rows, values)):
        mid = model_id(first + k)
        changes = [(x, fmt(vals[p.name])) for p in params for x in p.xpaths]
        target = write_variant(src_path, raw, base, base_issues, changes, vdir / "models" / f"{mid}{ext}", mid)
        models.append({"id": mid, "file": target.name, "seeds": {str(d_): round(s, 6) for d_, s in seeds.items()},
                       "values": {k_: (v if isinstance(v, (int, float, str)) or v is None else str(v))
                                  for k_, v in vals.items()}})

    warnings_ = []
    stored_db = base.project().get("database", "")
    if stored_db and cli.resolve_database(src_path, stored_db) is None:
        warnings_.append(f"The database '{stored_db}' is neither at that path nor next to the model; "
                         "BSimCLI will fail with 'Database not found'. Put the database next to the model.")
    spec = {"version": 1, "created": stamp, "source": str(src_path), "sampling": sampling.lower(), "seed": seed,
            "start_row": start_row, "parameters": parameters, "dims": {p.name: p.dims for p in params},
            "baseline_values": baseline, "models": models, "runs": {}}
    save_spec(vdir, spec)
    write_input_matrix(vdir, spec)
    return {"dir": vdir, "spec": spec, "params": params, "warnings": warnings_}


def write_variant(src_path: Path, raw: bytes, base: Model, base_issues: set[str], changes: list[tuple[str, str]],
                  target: Path, label: str) -> Path:
    """Write a copy of the source model with the given (xpath, value) changes and verify it: no new
    validation issues, and it differs from the source in exactly the changed fields."""
    m = Model(src_path, raw)
    expected = set()
    try:
        for x, v in changes:
            for c in m.set_value(x, v):
                if c["old"] != c["new"]:
                    expected.add((c["rid"], c["object"], c["field"]))
    except ModelError as e:
        raise VariationError(f"Model {label}: {e}") from None
    target = m.save_as(target)
    check = Model.load(target)
    new_issues = [i for i in check.validate() if json.dumps(i, sort_keys=True) not in base_issues]
    d = diff(base, check, limit=len(expected) + 10)
    want = {(r, f) for r, o, f in expected if o not in GEOMETRY}
    want_geo = sum(1 for _, o, _ in expected if o in GEOMETRY)
    actual = {(x["object"].split()[0], x["field"]) for x in d["changed"] if "field" in x}
    s = d["summary"]
    if (new_issues or actual != want or s["changed_fields"] != len(want) or s["changed_geometry_fields"] != want_geo
            or s["added_objects"] or s["removed_objects"]):
        target.unlink(missing_ok=True)
        raise VariationError(f"Model {label} failed verification (validation {new_issues[:3]}, "
                             f"changed {s['changed_fields']} fields, expected {len(want)}); stopped")
    return target


def save_spec(vdir: Path, spec: dict) -> None:
    from bsim_mcp.adapter import jsonfile
    jsonfile.write(vdir / SPEC_FILE, spec)


def load_spec(vdir: str | Path) -> tuple[Path, dict]:
    vdir = Path(vdir).expanduser()
    if vdir.is_file():
        vdir = vdir.parent
    f = vdir / SPEC_FILE
    if not f.exists():
        raise VariationError(f"{vdir} is not a variation folder (no {SPEC_FILE})")
    from bsim_mcp.adapter import jsonfile
    return vdir, jsonfile.read(f)


def write_input_matrix(vdir: Path, spec: dict) -> Path:
    names = [p["name"] for p in spec["parameters"]]
    out = vdir / "input_matrix.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["model", *names])
        for m in spec["models"]:
            w.writerow([m["id"], *[m["values"].get(n) for n in names]])
    return out


# ---- running ----------------------------------------------------------------------------------------

_LOCK = threading.Lock()
_START_LOCK = threading.Lock()
_JOBS: dict[str, threading.Thread] = {}

# BSimCLI started at the same moment as others (sharing one Access database) has been seen to hang
# before reading the model: empty log, no result, until the timeout. It could not be reproduced on
# demand, so starts are spread out, and a run that has used almost no CPU after HANG_AFTER_S is
# stopped and started again (the log is not a usable sign: BSimCLI buffers it, CliContext.h:66-67).
# A run whose results are all 'nan' (cli status NAN_RESULTS, random in BSimCLI) is also run again.
STAGGER_S = 0.5
HANG_AFTER_S = 60.0
HANG_CPU_S = 1.0
ATTEMPTS = 3


def cpu_seconds(proc) -> float | None:
    """User + kernel CPU time of a process (Windows GetProcessTimes), None if unknown."""
    try:
        import ctypes
        from ctypes import wintypes
        c, e, k, u = (wintypes.FILETIME() for _ in range(4))
        ok = ctypes.windll.kernel32.GetProcessTimes(wintypes.HANDLE(int(proc._handle)), ctypes.byref(c),
                                                    ctypes.byref(e), ctypes.byref(k), ctypes.byref(u))
        if not ok:
            return None
        ticks = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime
        return (ticks(k) + ticks(u)) / 1e7
    except Exception:  # noqa: BLE001 - not Windows, or the process is gone
        return None


def _simulate(model: Path, runs_root: Path, **kw):
    """One BSimCLI run with a staggered start and the hang watchdog. Returns (RunResult, attempts)."""
    import shutil
    for attempt in range(1, ATTEMPTS + 1):
        with _START_LOCK:
            r = cli.start(model, runs_root, **kw)
            time.sleep(STAGGER_S)
        hung = False
        while True:
            res = cli.wait(r, timeout=2)
            if res is not None:
                break
            if r.elapsed > HANG_AFTER_S:
                cpu = cpu_seconds(r.proc)
                if cpu is not None and cpu < HANG_CPU_S:
                    hung = True
                    r.proc.kill()
                    res = cli.wait(r)
                    break
        if not hung and res.status != "NAN_RESULTS" or res.status == "CANCELLED":
            return res, attempt
        if attempt < ATTEMPTS:
            shutil.rmtree(r.run_dir, ignore_errors=True)
    if hung:
        res.status, res.ok = "HANG", False
        res.message = (f"BSimCLI hung at start-up {ATTEMPTS} times (no CPU use after {HANG_AFTER_S:g} s); "
                       "try fewer workers")
    else:
        res.message = f"{res.message} (tried {ATTEMPTS} times)"
    return res, ATTEMPTS


def select_models(spec: dict, models: str | list | None) -> list[dict]:
    allm = spec["models"]
    if models in (None, "", "all"):
        return allm
    wanted: set[str] = set()
    items = models if isinstance(models, list) else str(models).split(",")
    for it in items:
        it = str(it).strip()
        if re.fullmatch(r"\d+\s*-\s*\d+", it):
            a, b = (int(x) for x in it.split("-"))
            wanted |= {model_id(i) for i in range(a, b + 1)}
        elif it.isdigit():
            wanted.add(model_id(int(it)))
        else:
            raise VariationError(f"models: '{it}' is not a number or a range like 1-5")
    out = [m for m in allm if m["id"] in wanted]
    if not out:
        raise VariationError(f"None of the models {sorted(wanted)[:5]} exist in this variation")
    return out


def is_running(vdir: Path) -> bool:
    t = _JOBS.get(str(vdir.resolve()))
    return t is not None and t.is_alive()


def run(vdir: str | Path, models: str | list | None = None, workers: int = 4, variables: list[str] | None = None,
        params: str | None = None, keep_raw: bool = False, timeout: float = cli.DEFAULT_TIMEOUT_S,
        rerun: bool = False, wait: bool = False) -> dict:
    """Start simulating the variation's models in the background (wait=True blocks; for tests)."""
    vdir, spec = load_spec(vdir)
    if is_running(vdir):
        raise VariationError("This variation is already running; use get_variation_status")
    if not 1 <= workers <= 16:
        raise VariationError("workers must be 1-16")
    chosen = select_models(spec, models)
    if not rerun:
        chosen = [m for m in chosen if spec["runs"].get(m["id"], {}).get("status") != "OK"]
    cli.find_cli()  # fail early when BSimCLI is not configured
    cli.release_group(vdir)
    with _LOCK:
        for m in chosen:
            spec["runs"][m["id"]] = {"status": "QUEUED"}
        spec["job"] = {"started": datetime.now().isoformat(timespec="seconds"), "workers": workers,
                       "models": [m["id"] for m in chosen], "variables": variables, "params": params,
                       "keep_raw": keep_raw}
        save_spec(vdir, spec)

    def one(m: dict) -> None:
        if cli.group_stopped(vdir):
            with _LOCK:
                spec["runs"][m["id"]] = {"status": "CANCELLED", "ok": False, "error": "the variation was stopped"}
                save_spec(vdir, spec)
            return
        with _LOCK:
            spec["runs"][m["id"]] = {"status": "RUNNING", "since": time.time()}
            save_spec(vdir, spec)
        try:
            res, attempts = _simulate(vdir / "models" / m["file"], vdir / "runs", params=params,
                                      variables=variables, timeout=timeout, database_from=Path(spec["source"]),
                                      group=vdir)
            entry = {"status": res.status, "ok": res.ok, "seconds": round(res.seconds, 1),
                     "run_dir": str(res.run_dir.relative_to(vdir))}
            if attempts > 1:
                entry["attempts"] = attempts
            if not res.ok:
                entry["error"] = res.message[:300]
            elif not keep_raw:
                for f in res.run_dir.iterdir():
                    if f.suffix.lower() in RAW_SUFFIXES:
                        f.unlink(missing_ok=True)
        except cli.Cancelled:
            entry = {"status": "CANCELLED", "ok": False, "error": "the variation was stopped"}
        except Exception as e:  # noqa: BLE001 - one model must not stop the batch
            entry = {"status": "ERROR", "ok": False, "error": str(e)[:300]}
        with _LOCK:
            spec["runs"][m["id"]] = entry
            save_spec(vdir, spec)

    def batch() -> None:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, chosen))
        with _LOCK:
            spec["job"]["finished"] = datetime.now().isoformat(timespec="seconds")
            save_spec(vdir, spec)

    t = threading.Thread(target=batch, name=f"variation-{vdir.name}", daemon=True)
    _JOBS[str(vdir.resolve())] = t
    t.start()
    if wait:
        t.join()
    return {"dir": vdir, "queued": len(chosen), "workers": workers}


def status(vdir: str | Path) -> dict:
    vdir, spec = load_spec(vdir)
    running = is_running(vdir)
    counts: dict[str, int] = {}
    failed = []
    secs = []
    for m in spec["models"]:
        st = spec["runs"].get(m["id"], {}).get("status", "NOT_RUN")
        if st in ("RUNNING", "QUEUED") and not running:
            st = "INTERRUPTED"
        counts[st] = counts.get(st, 0) + 1
        e = spec["runs"].get(m["id"], {})
        if e.get("seconds") and e.get("ok"):
            secs.append(e["seconds"])
        if e.get("ok") is False:
            failed.append({"model": m["id"], "status": st, "error": e.get("error", "")[:160]})
    out = {"running": running, "models": len(spec["models"]), "counts": counts}
    left = counts.get("QUEUED", 0) + counts.get("RUNNING", 0)
    if running and secs and left:
        w = spec.get("job", {}).get("workers", 1)
        out["eta_minutes"] = round(left * (sum(secs) / len(secs)) / w / 60, 1)
    if secs:
        out["seconds_per_model"] = round(sum(secs) / len(secs), 1)
    if failed:
        out["failed"] = failed[:10]
        if len(failed) > 10:
            out["failed_more"] = len(failed) - 10
    if "job" in spec:
        out["job"] = {k: spec["job"].get(k) for k in ("started", "finished", "workers")}
    return out


# ---- results ----------------------------------------------------------------------------------------

EVALUATIONS = ("sum", "max", "min", "mean", "hours_above", "hours_below")
_DAYS = {"man": 1, "tir": 2, "ons": 3, "tor": 4, "fre": 5, "lør": 6, "søn": 7,
         "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6, "sun": 7}


def time_filter(spec) -> tuple:
    """Returns (predicate over (year, month, day, hour), description).

    'all', 'inuse' (Mon-Fri, hours 9-16 = 08:00-16:00, as the old script), or a dict:
    {"weekdays": [1..7] (1 = Monday), "hours": [first, last] (hour n ends at n:00, both included),
     "exclude": [["07-01", "08-15"], ...] (dates, both included), "reverse": false}
    """
    if spec in (None, "", "all", "All"):
        return (lambda t: True), "alle timer"
    if isinstance(spec, str) and spec.lower() == "inuse":
        spec = {"weekdays": [1, 2, 3, 4, 5], "hours": [9, 16]}
    if not isinstance(spec, dict):
        raise VariationError("time must be 'all', 'inuse' or {weekdays, hours, exclude, reverse}")
    days = set()
    for d in spec.get("weekdays", [1, 2, 3, 4, 5, 6, 7]):
        dd = _DAYS.get(str(d).lower()[:3], d)
        if dd not in range(1, 8):
            raise VariationError(f"weekday '{d}' must be 1-7 (1 = Monday) or a day name")
        days.add(dd)
    h0, h1 = spec.get("hours", [1, 24])
    if not (1 <= h0 <= h1 <= 24):
        raise VariationError("hours must be [first, last] within 1-24 (hour 9 is 08:00-09:00)")
    excl = []
    for pair in spec.get("exclude", []):
        try:
            a, b = (tuple(int(x) for x in str(p).split("-")) for p in pair)
        except (ValueError, TypeError):
            raise VariationError(f"exclude period {pair} must be ['MM-DD', 'MM-DD']") from None
        excl.append((a, b))
    rev = bool(spec.get("reverse"))

    def pred(t) -> bool:
        y, mo, d, h = t
        ok = date(y, mo, d).isoweekday() in days and h0 <= h <= h1
        if ok:
            for a, b in excl:
                md = (mo, d)
                if (a <= md <= b) if a <= b else (md >= a or md <= b):
                    ok = False
                    break
        return ok != rev
    desc = f"dage {sorted(days)}, time {h0}-{h1}" + (f", uden {len(excl)} perioder" if excl else "") + (", omvendt" if rev else "")
    return pred, desc


def _metric_name(m: dict, col) -> str:
    ev = m["evaluation"]
    if ev in ("hours_above", "hours_below"):
        return f"{ev}_{fmt(m['value'])}__{col.name}"
    return f"{ev}__{col.name}"


def _evaluate(m: dict, values: list[float]) -> float | None:
    if not values or any(v != v for v in values):  # empty, or NaN: no valid number
        return None
    ev = m["evaluation"]
    if ev == "sum":
        return sum(values)
    if ev == "max":
        return max(values)
    if ev == "min":
        return min(values)
    if ev == "mean":
        return sum(values) / len(values)
    lim = m["value"]
    return float(sum(1 for v in values if (v > lim if ev == "hours_above" else v < lim)))


def default_metrics(results) -> list[dict]:
    out = []
    zones = sorted({c.object for c in results.columns if c.variable in ("Top", "TopMean")})
    for z in zones:
        var = "Top" if any(c.variable == "Top" and c.object == z for c in results.columns) else "TopMean"
        out += [{"variable": var, "object": z, "evaluation": "hours_above", "value": 26},
                {"variable": var, "object": z, "evaluation": "hours_above", "value": 27},
                {"variable": var, "object": z, "evaluation": "max"}]
        for q in ("qHeating", "qCooling"):
            if any(c.variable == q and c.object == z for c in results.columns):
                out.append({"variable": q, "object": z, "evaluation": "sum"})
    return out


def _find_column(results, m: dict):
    var, obj = m.get("variable"), m.get("object")
    cols = [c for c in results.columns if c.variable == var and (obj is None or c.object == obj)]
    if len(cols) == 1:
        return cols[0]
    if not cols:
        have = sorted({f"{c.variable}({c.object})" for c in results.columns})
        raise VariationError(f"{var}({obj or '?'}) is not in the results; available: {have[:15]}")
    raise VariationError(f"{var} exists for several objects {[c.object for c in cols][:8]}; give object")


def _rank(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x: list[float], y: list[float]) -> float | None:
    if len(x) < 3:
        return None
    rx, ry = _rank(x), _rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if sx == 0 or sy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (sx * sy)


def _numeric_input(param: dict, v):
    """Numbers as they are; listed text values by their position in the list (marked categorical)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v), False
    levels = param.get("values")
    if isinstance(levels, list) and v in levels:
        return float(levels.index(v) + 1), True
    try:
        return float(str(v).replace(",", ".")), False
    except (TypeError, ValueError):
        return None, True


def aggregate(vdir: str | Path, metrics: list[dict] | None = None, time_spec=None, name: str = "resultater") -> dict:
    from bsim_mcp.adapter.results import read_results

    vdir, spec = load_spec(vdir)
    if not re.fullmatch(r"[\w\-. æøåÆØÅ]+", name):
        raise VariationError("name may only contain letters, digits, space, - _ and .")
    pred, tdesc = time_filter(time_spec)
    done = [m for m in spec["models"] if spec["runs"].get(m["id"], {}).get("ok")]
    if not done:
        raise VariationError("No model has run OK yet; run_variation first")
    rows, missing = [], []
    metrics_used = None
    colnames: list[str] = []
    for m in spec["models"]:
        e = spec["runs"].get(m["id"], {})
        if not e.get("ok"):
            missing.append(m["id"])
            rows.append((m, None))
            continue
        res = read_results(cli.find_results(vdir / e["run_dir"]))
        idx = [i for i, t in enumerate(res.times) if pred(t)]
        if metrics_used is None:
            metrics_used = list(metrics) if metrics else default_metrics(res)
            for mt in metrics_used:
                if mt.get("evaluation") not in EVALUATIONS:
                    raise VariationError(f"evaluation must be one of {EVALUATIONS}: {mt}")
                if mt["evaluation"] in ("hours_above", "hours_below") and not isinstance(mt.get("value"), (int, float)):
                    raise VariationError(f"{mt['evaluation']} needs a number in 'value': {mt}")
            colnames = [_metric_name(mt, _find_column(res, mt)) for mt in metrics_used]
        out = []
        for mt in metrics_used:
            col = _find_column(res, mt)
            out.append(_evaluate(mt, [col.values[i] for i in idx if i < len(col.values)]))
        rows.append((m, out))
    if not metrics_used:
        raise VariationError("No metrics")

    pnames = [p["name"] for p in spec["parameters"]]
    header = ["model", *pnames, *colnames]
    table = []
    for m, out in rows:
        table.append([m["id"], *[m["values"].get(n) for n in pnames], *(out or [None] * len(colnames))])

    xlsx = _write_xlsx(vdir / f"{name}.xlsx", header, table, spec, metrics_used, tdesc)
    txt = vdir / f"{name}_dataexplorer.txt"
    with txt.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(header[1:])
        for r in table:
            if r[len(pnames) + 1] is not None or not colnames:
                w.writerow(["" if v is None else (fmt(v) if isinstance(v, float) else v) for v in r[1:]])

    # compact summary; the baseline row is shown separately and kept out of the statistics
    samples = [(m, out) for m, out in rows if out is not None and not m.get("baseline")]
    base = next(((m, out) for m, out in rows if m.get("baseline") and out is not None), None)
    summary = []
    for j, cname in enumerate(colnames):
        vals = [(m["id"], out[j]) for m, out in samples if out[j] is not None]
        if not vals:
            continue
        nums = [v for _, v in vals]
        lo, hi = min(vals, key=lambda t: t[1]), max(vals, key=lambda t: t[1])
        entry = {"nøgletal": cname, "min": round(lo[1], 2), "min_model": lo[0], "median": round(median(nums), 2),
                 "maks": round(hi[1], 2), "maks_model": hi[0]}
        if base:
            entry["basis"] = round(base[1][j], 2) if base[1][j] is not None else None
        sens = []
        for p in spec["parameters"]:
            xs, ys, cat = [], [], False
            for m, out in samples:
                x, c = _numeric_input(p, m["values"].get(p["name"]))
                if x is not None and out[j] is not None:
                    xs.append(x)
                    ys.append(out[j])
                    cat = cat or c
            rho = spearman(xs, ys)
            if rho is not None:
                sens.append({"parameter": p["name"], "rho": round(rho, 2), **({"kategorisk": True} if cat else {})})
        sens.sort(key=lambda s: -abs(s["rho"]))
        entry["sensitivitet"] = sens[:5]
        summary.append(entry)
    return {"xlsx": xlsx, "dataexplorer": txt, "rows": len(table), "ok_models": len(done), "missing": missing,
            "time": tdesc, "metrics": colnames, "summary": summary,
            "_table": {"header": header, "rows": table, "parameters": spec["parameters"], "outputs": colnames,
                       "source": spec["source"], "baseline": [m.get("baseline", False) for m, _ in rows]}}


def _write_xlsx(path: Path, header, table, spec, metrics, tdesc) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "Resultater"
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in table:
        ws.append(r)
    ws.freeze_panes = "B2"
    info = wb.create_sheet("Opsætning")
    info.append(["Basismodel", spec["source"]])
    info.append(["Sampling", f"{spec['sampling']} (seed {spec['seed']}, start_row {spec['start_row']})"])
    info.append(["Tidsfilter", tdesc])
    info.append([])
    info.append(["Parameter", "XPath", "Fordeling", "Dim", "Basisværdi"])
    for p in spec["parameters"]:
        kind = next((k for k in KINDS if k in p), "")
        info.append([p["name"], json.dumps(p.get("xpath"), ensure_ascii=False), f"{kind}: {json.dumps(p.get(kind), ensure_ascii=False)}",
                     json.dumps(spec["dims"].get(p["name"])), spec["baseline_values"].get(p["name"])])
    info.append([])
    info.append(["Nøgletal"])
    for m in metrics:
        info.append([json.dumps(m, ensure_ascii=False)])
    target = path
    n = 2
    while True:
        try:
            wb.save(target)
            return target
        except PermissionError:  # open in Excel
            target = path.with_name(f"{path.stem}_{n}{path.suffix}")
            n += 1
            if n > 20:
                raise
