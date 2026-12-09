"""Results adapter: reading a BSimCLI --results file and summarising it.

Format (docs/cli-contract.md): tab-separated, cp1252, decimal comma, one header
row then one row per hour: Year, Month, Day, Hour, then "<var>(<object>)<unit>".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ENCODING = "cp1252"
TIME_COLUMNS = ("Year", "Month", "Day", "Hour")
COLUMN = re.compile(r"^(?P<var>[^()]+)\((?P<obj>.*)\)(?P<unit>[^()]*)$")
DEFAULT_THRESHOLDS = (26.0, 27.0)


class ResultsError(Exception):
    """A results file could not be read."""


@dataclass
class Column:
    name: str
    variable: str
    object: str
    unit: str
    values: list[float]

    @property
    def kind(self) -> str:
        if self.unit == "°C":
            return "temperature"
        if self.unit == "kW":
            return "power"
        return "other"


@dataclass
class Results:
    path: Path
    times: list[tuple[int, int, int, int]]
    columns: list[Column]

    @property
    def hours(self) -> int:
        return len(self.times)

    @property
    def period(self) -> dict:
        if not self.times:
            return {}
        fmt = lambda t: f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d} h{t[3]}"
        return {"first": fmt(self.times[0]), "last": fmt(self.times[-1]), "hours": self.hours}

    def objects(self) -> list[str]:
        return sorted({c.object for c in self.columns})

    def variables(self) -> list[str]:
        return sorted({c.variable for c in self.columns})


def _float(s: str) -> float:
    return float(s.strip().replace(",", "."))


def read_results(path: str | Path) -> Results:
    path = Path(path)
    if not path.is_file():
        raise ResultsError(f"Results file not found: {path}")
    lines = path.read_text(encoding=ENCODING).splitlines()
    if not lines:
        raise ResultsError(f"{path} is empty")
    header = lines[0].split("\t")
    if tuple(header[:4]) != TIME_COLUMNS:
        raise ResultsError(f"{path}: first columns are {header[:4]}, expected {list(TIME_COLUMNS)}")
    names = header[4:]
    parsed = []
    for n in names:
        m = COLUMN.match(n.strip())
        parsed.append((n, m["var"], m["obj"], m["unit"]) if m else (n, n, "", ""))
    times, data = [], [[] for _ in names]
    for i, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        cells = line.split("\t")
        if len(cells) < 4 + len(names):
            raise ResultsError(f"{path}:{i}: {len(cells)} cells, expected {4 + len(names)}")
        try:
            times.append(tuple(int(c) for c in cells[:4]))
            for k in range(len(names)):
                data[k].append(_float(cells[4 + k]))
        except ValueError as e:
            raise ResultsError(f"{path}:{i}: {e}") from e
    cols = [Column(n, v, o, u, data[k]) for k, (n, v, o, u) in enumerate(parsed)]
    return Results(path=path, times=times, columns=cols)


def column_stats(col: Column, thresholds=DEFAULT_THRESHOLDS) -> dict:
    v = col.values
    if not v:
        return {"unit": col.unit}
    out = {"unit": col.unit, "min": round(min(v), 3), "max": round(max(v), 3), "mean": round(sum(v) / len(v), 3)}
    if col.kind == "temperature":
        out["hours_above"] = {f"{t:g}": sum(1 for x in v if x > t) for t in thresholds}
    elif col.kind == "power":
        # Each row is an hourly mean in kW, so the sum is energy in kWh.
        out["sum_kWh"] = round(sum(v), 1)
        neg = sum(x for x in v if x < 0)
        if neg:
            out["positive_kWh"] = round(sum(x for x in v if x > 0), 1)
            out["negative_kWh"] = round(neg, 1)
    return out


def summarize(results: Results, variable: str | None = None, obj: str | None = None,
              thresholds=DEFAULT_THRESHOLDS, only_objects: set[str] | None = None) -> dict:
    """Key figures per object (zone/construction): {object: {variable: stats}}.

    `only_objects` restricts the default view (e.g. to the model's zones); an explicit
    `obj` always wins. Objects left out are listed by name so they can be asked for.
    """
    by_obj: dict[str, dict] = {}
    skipped: set[str] = set()
    for c in results.columns:
        if variable and c.variable.lower() != variable.lower():
            continue
        if obj:
            if c.object.lower() != obj.lower():
                continue
        elif only_objects is not None and c.object not in only_objects:
            skipped.add(c.object)
            continue
        entry = by_obj.setdefault(c.object, {})
        if c.values and all(x == 0 for x in c.values):
            entry.setdefault("zero_all_period", []).append(c.variable)  # keep answers short
        else:
            entry[c.variable] = column_stats(c, thresholds)
    out = {"period": results.period, "objects": by_obj}
    if skipped:
        out["other_objects"] = sorted(skipped)
    return out


# ---- compact series for charts -------------------------------------------------------

AGGREGATES = ("month", "day", "profile", "duration", "hours")
MAX_HOURS = 336  # two weeks of raw hours at most
DURATION_POINTS = 50


def _select(results: Results, variable: str, objects: list[str] | None) -> list[Column]:
    cols = [c for c in results.columns if c.variable.lower() == variable.lower()]
    if objects:
        wanted = {o.lower() for o in objects}
        cols = [c for c in cols if c.object.lower() in wanted]
    if not cols:
        raise ResultsError(f"No column for variable '{variable}'"
                           + (f" and objects {objects}" if objects else "")
                           + f". Variables: {', '.join(results.variables())}")
    return cols


def _r(x: float) -> float:
    return round(x, 2)


def _groups(results: Results, key) -> list[tuple[object, list[int]]]:
    out: dict = {}
    for i, t in enumerate(results.times):
        out.setdefault(key(t), []).append(i)
    return list(out.items())


def _agg(col: Column, idx: list[int]) -> dict:
    v = [col.values[i] for i in idx]
    if col.kind == "power":
        return {"kWh": round(sum(v), 1)}
    if col.kind == "temperature":
        return {"mean": _r(sum(v) / len(v)), "min": _r(min(v)), "max": _r(max(v))}
    return {"mean": round(sum(v) / len(v), 4)}


def _parse_date(s: str) -> tuple[int, int, int]:
    try:
        y, m, d = (int(p) for p in s.strip().split("-"))
        return y, m, d
    except ValueError as e:
        raise ResultsError(f"Date '{s}': use YYYY-MM-DD") from e


def series(results: Results, variable: str, objects: list[str] | None = None, aggregate: str = "month",
           month: int | None = None, start: str | None = None, end: str | None = None,
           thresholds=DEFAULT_THRESHOLDS) -> dict:
    """Short, chart-ready series for one variable and one or more objects.

    month    -> one row per month (kWh for kW, mean/min/max for °C)
    day      -> one row per day (optionally within `month`)
    profile  -> mean per hour of day 1-24 (optionally within `month`): a typical day
    duration -> sorted values (duration curve) sampled at 50 points, plus hours above thresholds
    hours    -> raw hourly values from `start` to `end` (YYYY-MM-DD), at most 336 hours
    """
    if aggregate not in AGGREGATES:
        raise ResultsError(f"aggregate must be one of {', '.join(AGGREGATES)}")
    cols = _select(results, variable, objects)
    idx_all = [i for i, t in enumerate(results.times) if month is None or t[1] == month]
    if not idx_all:
        raise ResultsError(f"No hours in month {month}")
    out: dict = {"variable": cols[0].variable, "unit": cols[0].unit, "aggregate": aggregate}
    if month:
        out["month"] = month
    data: dict = {}
    if aggregate in ("month", "day"):
        key = (lambda t: t[1]) if aggregate == "month" else (lambda t: f"{t[1]:02d}-{t[2]:02d}")
        keep = set(idx_all)
        sub = [(k, [i for i in ix if i in keep]) for k, ix in _groups(results, key)]
        sub = [(k, ix) for k, ix in sub if ix]
        out["x"] = [k for k, _ in sub]
        for c in cols:
            rows = [_agg(c, ix) for _, ix in sub]
            data[c.object] = {f: [r[f] for r in rows] for f in rows[0]}
    elif aggregate == "profile":
        out["x"] = list(range(1, 25))
        hours: dict[int, list[int]] = {}
        for i in idx_all:
            hours.setdefault(results.times[i][3], []).append(i)
        for c in cols:
            data[c.object] = [_r(sum(c.values[i] for i in hours[h]) / len(hours[h])) if h in hours else None
                              for h in out["x"]]
    elif aggregate == "duration":
        n = len(idx_all)
        pos = sorted({round(k * (n - 1) / (DURATION_POINTS - 1)) for k in range(DURATION_POINTS)})
        out["x_hours"] = [p + 1 for p in pos]
        for c in cols:
            v = sorted((c.values[i] for i in idx_all), reverse=True)
            entry = {"values": [_r(v[p]) for p in pos]}
            if c.kind == "temperature":
                entry["hours_above"] = {f"{t:g}": sum(1 for x in v if x > t) for t in thresholds}
            data[c.object] = entry
    else:  # hours
        if not start:
            raise ResultsError("aggregate='hours' needs start (and end) as YYYY-MM-DD")
        s, e = _parse_date(start), _parse_date(end or start)
        ix = [i for i, t in enumerate(results.times) if s <= t[:3] <= e]
        if not ix:
            raise ResultsError(f"No hours between {start} and {end or start}")
        if len(ix) > MAX_HOURS:
            raise ResultsError(f"{len(ix)} hours asked for; at most {MAX_HOURS} (two weeks). "
                               "Use 'day' or 'profile' for longer periods")
        out["x"] = [f"{results.times[i][1]:02d}-{results.times[i][2]:02d} {results.times[i][3]:02d}" for i in ix]
        for c in cols:
            data[c.object] = [_r(c.values[i]) for i in ix]
    out["objects"] = data
    return out


def export_csv(results: Results, target: Path, variables: list[str] | None = None,
               objects: list[str] | None = None) -> dict:
    """Write a clean CSV (UTF-8, decimal point, ISO time) for Excel/plotting. Never overwrites."""
    cols = results.columns
    if variables:
        v = {x.lower() for x in variables}
        cols = [c for c in cols if c.variable.lower() in v]
    if objects:
        o = {x.lower() for x in objects}
        cols = [c for c in cols if c.object.lower() in o]
    if not cols:
        raise ResultsError("No columns matched")
    target = Path(target)
    if target.exists():
        raise ResultsError(f"{target} exists already")
    with target.open("w", encoding="utf-8-sig", newline="") as f:
        f.write(",".join(["time"] + [f'"{c.name}"' for c in cols]) + "\n")
        for i, t in enumerate(results.times):
            # BSim hour 1-24 = the hour ending at that time; written as its start, hour 0-23
            f.write(f"{t[0]:04d}-{t[1]:02d}-{t[2]:02d}T{t[3] - 1:02d}:00," +
                    ",".join(f"{c.values[i]:g}" for c in cols) + "\n")
    return {"path": str(target), "columns": len(cols), "rows": results.hours}
