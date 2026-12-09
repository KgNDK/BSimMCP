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
