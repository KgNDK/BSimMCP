"""Make the faulty models of the evaluation from the fault catalogue, reproducibly.

    uv run python tools/inject_faults.py                 # all variants -> eval/models/
    uv run python tools/inject_faults.py --variants V01  # some of them
    uv run python tools/inject_faults.py --verify        # make them again and compare with manifest.json
    uv run python tools/inject_faults.py --map           # which faults check_model catches -> eval/mapping.md

Each fault is applied with the server's own tools (set_value, copy_object, remove_object), so a
fault is exactly a change a user of the plugin could make. Per variant the script writes the
model (<variant>.<ext>, plus the model's database next to it) and its answer key
(<variant>.facit.json). manifest.json holds the SHA-256 of every model: the same catalogue and
source models give the same bytes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402

from bsim_mcp import server  # noqa: E402
from bsim_mcp.adapter import cli  # noqa: E402
from bsim_mcp.adapter.model import Model  # noqa: E402


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def apply_fault(path: Path, fault: dict, out: Path) -> Path:
    op = fault["operation"]
    if op == "set_value":
        r = server.set_value(str(path), fault["xpath"], str(fault["value"]), output_path=str(out))
    elif op == "copy_object":
        r = server.copy_object(str(path), fault["object"], changes=fault.get("changes"), attach_to=fault.get("attach_to"),
                               deep=fault.get("deep"), output_path=str(out))
    else:
        r = server.remove_object(str(path), fault["object"], cascade=fault.get("cascade", True), output_path=str(out))
    if not r.get("ok"):
        raise RuntimeError(f"Fault {fault['id']} ({op}) failed: {r.get('error') or r.get('validation')}")
    return Path(r["output"])


def zone_aliases(model: Model, zone_id: str | None) -> list[str] | None:
    if zone_id is None:
        return None
    for z in model.zones():
        if z.id.lower() == zone_id.lower():
            return [z.id, *(r.id for r in z.rooms)]
    raise ValueError(f"Zone {zone_id} is not in {model.path}")


def build(cat: dict, model_key: str, fault_ids: list[str], name: str, out_dir: Path) -> dict:
    """Apply the faults in order to a copy of the model; write <name>.<ext> and <name>.facit.json."""
    source = E.model_source(cat, model_key)
    faults = {f["id"]: f for f in cat["faults"]}
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / f"{name}{source.suffix}"
        shutil.copy2(source, work)
        for i, fid in enumerate(fault_ids, 1):
            work = apply_fault(work, faults[fid], Path(tmp) / f"{name}_{i}{source.suffix}")
        target = out_dir / f"{name}{source.suffix}"
        shutil.copyfile(work, target)
    db = cli.resolve_database(source, Model.load(source).project().get("database", ""))
    if db is not None:
        shutil.copyfile(db, out_dir / db.name)
    m = Model.load(target)
    info = cat["models"][model_key]
    facit = {
        "variant": name, "model": model_key, "file": target.name, "source": str(source),
        "sha256": sha256(target), "bsim_version": cat.get("bsim_version"), "room_types": info["room_types"],
        "faults": [{"id": fid, "zone": faults[fid]["zone"], "zone_aliases": zone_aliases(m, faults[fid]["zone"]),
                    "fields": faults[fid]["expected"]["fields"], "problem": faults[fid]["expected"]["problem"],
                    "operation": faults[fid]["operation"]} for fid in fault_ids],
        "known_findings": [{**k, "zone_aliases": zone_aliases(m, k.get("zone"))} for k in info.get("known_findings", [])],
    }
    (out_dir / f"{name}.facit.json").write_text(json.dumps(facit, ensure_ascii=False, indent=2), encoding="utf-8")
    return facit


def build_all(cat: dict, variants: list[dict], out_dir: Path) -> dict:
    manifest = {}
    for v in variants:
        facit = build(cat, v["model"], v["faults"], v["id"], out_dir)
        manifest[v["id"]] = {"file": facit["file"], "sha256": facit["sha256"], "faults": v["faults"]}
        print(f"{v['id']}: {facit['file']} ({', '.join(v['faults'])})")
    return manifest


# ---- mapping against check_model --------------------------------------------------------------------

def _rule_findings(path: Path, room_types: dict) -> list[dict]:
    r = server.check_model(str(path), room_types)
    if not r.get("ok"):
        raise RuntimeError(f"check_model failed on {path}: {r.get('error')}")
    return E.findings_from_check_model(r)


def map_faults(cat: dict) -> str:
    """Insert each fault alone and see whether check_model reports something new that points at it."""
    rows, hits = [], {c: [] for c in E.CHECKS}
    with tempfile.TemporaryDirectory() as tmp:
        for f in cat["faults"]:
            rt = cat["models"][f["model"]]["room_types"]
            base = {(x["zone"], x["problem"]) for x in _rule_findings(E.model_source(cat, f["model"]), rt)}
            facit = build(cat, f["model"], [f["id"]], f"map_{f['id']}", Path(tmp))
            new = [x for x in _rule_findings(Path(tmp) / facit["file"], rt) if (x["zone"], x["problem"]) not in base]
            s = E.score(new, facit)
            caught = s["fejl"][f["id"]]
            checks = sorted({x["problem"][1:x["problem"].index("]")] for x in new})
            for c in checks:
                hits.setdefault(c, []).append(f["id"])
            rows.append((f, caught, checks))
    lines = ["# Fejlkatalog mod check_model", "",
             "Lavet af `tools/inject_faults.py --map`: hver fejl indsættes alene, og `check_model` køres før og "
             "efter. *Fanges* betyder, at et nyt fund peger på fejlens zone og felt (samme matchning som scoringen). "
             "*Nye tjek* er de tjek, der giver nye fund, også når de ikke peger på feltet.", "",
             "| Fejl | Model | Zone | Felt | Fanges af reglerne | Nye tjek |", "|---|---|---|---|---|---|"]
    for f, caught, checks in rows:
        lines.append(f"| {f['id']} | {f['model']} | {f['zone'] or '-'} | {', '.join(f['expected']['fields'])} | "
                     f"{'ja' if caught else 'nej (kræver skøn)'} | {', '.join(checks) or '-'} |")
    n = sum(1 for _, c, _ in rows if c)
    lines += ["", f"{n} af {len(rows)} fejl fanges af reglerne; {len(rows) - n} kræver agentens skøn.", "",
              f"## De {len(E.CHECKS)} tjek i checks.py", "", "| Tjek | Fejl, der udløser det |", "|---|---|"]
    lines += [f"| {c} | {', '.join(hits.get(c, [])) or '-'} |" for c in E.CHECKS]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalogue", default=str(E.EVAL / "faults.json"))
    ap.add_argument("--out", default=str(E.EVAL / "models"))
    ap.add_argument("--variants", nargs="*", help="variant ids (default: all)")
    ap.add_argument("--verify", action="store_true", help="build again in a temp folder and compare with manifest.json")
    ap.add_argument("--map", action="store_true", help="write eval/mapping.md: which faults check_model catches")
    a = ap.parse_args(argv)
    cat = E.load_catalogue(a.catalogue)
    if a.map:
        out = E.EVAL / "mapping.md"
        out.write_text(map_faults(cat), encoding="utf-8")
        print(f"Wrote {out}")
        return 0
    variants = [v for v in cat["variants"] if not a.variants or v["id"] in a.variants]
    out_dir = Path(a.out)
    if a.verify:
        old = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            new = build_all(cat, variants, Path(tmp))
        bad = [k for k in new if old.get(k, {}).get("sha256") != new[k]["sha256"]]
        print("Same bytes as manifest.json" if not bad else f"DIFFERENT: {', '.join(bad)}")
        return 1 if bad else 0
    manifest = build_all(cat, variants, out_dir)
    mf = out_dir / "manifest.json"
    old = json.loads(mf.read_text(encoding="utf-8")) if mf.is_file() else {}
    mf.write_text(json.dumps({**old, **manifest}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
