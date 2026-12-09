"""Find and clean the plugin's own run, variation and search folders.

Only folders the plugin made are touched, recognised by their marker file:
- a run:       run.json with 'status' and 'exit_code' (cli.run / run_simulation)
- a variation: variation.json with 'models' and 'runs' (variation.create)
- a search:    search.json with 'xpaths' and 'evaluations' (goalseek.create)
Nothing that is running, or was changed in the last BUSY_MINUTES, is deleted. Input models are
never inside these folders (runs and variants are copies)."""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

RAW_SUFFIXES = (".g97", ".s97")  # BSim's binary logs; the result file (_res.txt) is what the tools read
BUSY_MINUTES = 10
MAX_DEPTH = 6
MARKERS = {"run.json": ("run", ("status", "exit_code")), "variation.json": ("variation", ("models", "runs")),
           "search.json": ("search", ("xpaths", "evaluations"))}


class HousekeepingError(ValueError):
    pass


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    total = 0
    for root, _, files in os.walk(p):
        for f in files:
            try:
                total += (Path(root) / f).stat().st_size
            except OSError:
                pass
    return total


def _newest(p: Path) -> float:
    """Newest file time. Folder times are left out: deleting a file changes them."""
    newest = 0.0
    for root, _, files in os.walk(p):
        for n in files:
            try:
                newest = max(newest, (Path(root) / n).stat().st_mtime)
            except OSError:
                pass
    return newest


def _activity(item: dict) -> float:
    """When the item last did something. For a variation or search: its spec and its runs and
    models; result tables, charts and reports written next to them do not count."""
    d = item["path"]
    if item["kind"] == "run":
        return _newest(d)
    marker = next(d / n for n in MARKERS if (d / n).is_file())
    return max([marker.stat().st_mtime] + [_newest(d / s) for s in ("runs", "models") if (d / s).is_dir()])


def _marker(d: Path) -> tuple[str, dict] | None:
    for name, (kind, keys) in MARKERS.items():
        f = d / name
        if f.is_file():
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            if isinstance(data, dict) and all(k in data for k in keys):
                return kind, data
    return None


def find(folder: str | Path) -> list[dict]:
    """The plugin's top-level folders under folder (runs inside a variation or search belong to it)."""
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise HousekeepingError(f"Not a folder: {root}")
    if root == Path(root.anchor):
        raise HousekeepingError("Give a project or model folder, not a drive root")
    out = []

    def walk(d: Path, depth: int):
        m = _marker(d)
        if m:
            out.append({"path": d, "kind": m[0], "spec": m[1]})
            return
        if depth >= MAX_DEPTH:
            return
        try:
            subs = sorted(x for x in d.iterdir() if x.is_dir() and not x.is_symlink())
        except OSError:
            return
        for s in subs:
            walk(s, depth + 1)

    walk(root, 0)
    return out


def _busy(item: dict, now: float) -> str | None:
    d, spec = item["path"], item["spec"]
    if item["kind"] == "variation":
        from bsim_mcp.adapter import variation as pv
        if pv.is_running(d) or any(r.get("status") in ("RUNNING", "QUEUED") for r in spec["runs"].values()):
            return "the variation is running or was interrupted mid-run"
    if item["kind"] == "search" and spec.get("state") == "running":
        return "the search is running"
    if now - item["newest"] < BUSY_MINUTES * 60:
        return f"changed within the last {BUSY_MINUTES} minutes"
    return None


def _stale_runs(item: dict) -> list[Path]:
    """Run folders inside a variation or search that its spec no longer points at (re-runs, retries)."""
    d, spec = item["path"], item["spec"]
    if item["kind"] == "variation":
        used = {str(Path(r["run_dir"])) for r in spec["runs"].values() if r.get("run_dir")}
    elif item["kind"] == "search":
        used = {str(Path(e["run_dir"])) for e in spec.get("evaluations", []) if e.get("run_dir")}
    else:
        return []
    runs = d / "runs"
    if not runs.is_dir():
        return []
    return [r for r in sorted(runs.iterdir())
            if r.is_dir() and _marker(r) and str(r.relative_to(d)) not in used]


def _raw_files(item: dict) -> list[Path]:
    d = item["path"]
    if item["kind"] == "run":
        dirs = [d]
    else:
        runs = d / "runs"
        dirs = [r for r in runs.iterdir() if r.is_dir() and _marker(r)] if runs.is_dir() else []
    return [f for r in dirs for f in r.iterdir() if f.is_file() and f.suffix.lower() in RAW_SUFFIXES]


def _status(item: dict) -> str:
    spec = item["spec"]
    if item["kind"] == "run":
        return spec.get("status", "")
    if item["kind"] == "search":
        return spec.get("state", "")
    counts: dict[str, int] = {}
    for m in spec["models"]:
        st = spec["runs"].get(m["id"], {}).get("status", "NOT_RUN")
        counts[st] = counts.get(st, 0) + 1
    return ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))


def _mb(b: int) -> float:
    return round(b / 1e6, 1)


def listing(folder: str | Path) -> dict:
    now = time.time()
    items = find(folder)
    rows, total = [], 0
    for it in items:
        it["newest"] = _activity(it)
        size = _size(it["path"])
        total += size
        raw = sum(f.stat().st_size for f in _raw_files(it))
        stale = _stale_runs(it)
        row = {"kind": it["kind"], "path": str(it["path"]), "status": _status(it),
               "age_days": round((now - it["newest"]) / 86400, 1), "size_mb": _mb(size)}
        if raw:
            row["raw_mb"] = _mb(raw)
        if stale:
            row["stale_runs"] = len(stale)
            row["stale_mb"] = _mb(sum(_size(s) for s in stale))
        b = _busy(it, now)
        if b:
            row["busy"] = b
        rows.append(row)
    rows.sort(key=lambda r: -r["size_mb"])
    return {"folder": str(Path(folder).expanduser().resolve()), "count": len(rows), "total_mb": _mb(total),
            "items": rows}


WHAT = ("raw", "stale", "all")


def clean(folder: str | Path, what: str = "raw", older_than_days: float = 0, dry_run: bool = True) -> dict:
    """what: 'raw' = BSim's binary logs (.g97/.s97) in finished runs (results and models stay);
    'stale' = superseded run folders inside variations and searches; 'all' = whole run, variation
    and search folders. Only items whose newest file is older than older_than_days."""
    if what not in WHAT:
        raise HousekeepingError(f"what must be one of {', '.join(WHAT)}")
    if older_than_days < 0:
        raise HousekeepingError("older_than_days must be 0 or more")
    now = time.time()
    targets: list[tuple[Path, dict]] = []
    skipped = []
    for it in find(folder):
        it["newest"] = _activity(it)
        if now - it["newest"] < older_than_days * 86400:
            continue
        b = _busy(it, now)
        if b:
            skipped.append({"path": str(it["path"]), "why": b})
            continue
        if what == "raw":
            targets += [(f, it) for f in _raw_files(it)]
        elif what == "stale":
            targets += [(r, it) for r in _stale_runs(it)]
        else:
            targets.append((it["path"], it))
    total = sum(_size(p) for p, _ in targets)
    per_item: dict[str, int] = {}
    for p, it in targets:
        per_item[str(it["path"])] = per_item.get(str(it["path"]), 0) + 1
    out = {"dry_run": dry_run, "what": what, "older_than_days": older_than_days,
           "would_delete" if dry_run else "deleted": len(targets), "mb": _mb(total),
           "from": [{"path": k, "entries": v} for k, v in sorted(per_item.items())][:30]}
    if skipped:
        out["skipped"] = skipped[:20]
    if dry_run or not targets:
        return out
    errors = []
    for p, _ in targets:
        try:
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
        except OSError as e:
            errors.append(f"{p}: {e}")
    if errors:
        out["errors"] = errors[:10]
    return out
