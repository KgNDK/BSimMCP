"""Construction build-ups from BSim's database and swapping the build-up a construction uses.

Read from BSim's source (read only), see docs/constructions.md:
- The database (.disdb) is an Access 97/2000 (Jet 3/4) file. It is read with the pure-Python
  'access-parser' (cross-checked row by row against Microsoft's Jet ODBC driver: identical for
  building_element, layer, material, construction_material, finish_material, frame_material;
  glazing_material is NOT read correctly from Jet 3 files (empty rows); then it is read through the
  32-bit Jet driver (jet_read). From Jet 4 files such as BSim2011.disdb access-parser is identical. Windows and doors are built up in adapter/windows.py).
- BSimCLI first deletes any layers and materials stored in the model (Building::RemoveDBElements,
  DISMDL/SPAC2.cpp:456), then fetches the layers of every building element from the database by
  its sfb code (BSimCLI/ModelRunner.cpp:196-212, DISDB5/EXPORT.CPP:61-101) and recomputes
  resistance, thickness and each construction's U.
- ConstructionElement::CalcResistAndThick (DISMDL/COMP2.cpp:303-331): thickness = sum of all
  layers; R = sum over layers whose material has lambda > 0 and thickness > 0 of
  (layer.resistance + thickness / lambda).
- Construction::CalcUValue (DISMDL/ENCL.cpp:209-238): U = 1 / (R + sum of finish Rcomb), where
  Rcomb is the finish's r when r > 0, otherwise a default by surface type (ENCL.cpp:505).
"""

from __future__ import annotations

import copy
import re
from functools import lru_cache
from pathlib import Path

from bsim_mcp.adapter import cli
from bsim_mcp.adapter.model import Model, ModelError, field_text

TABLES = ("building_element", "layer", "material", "construction_material")
OPTIONAL_TABLES = ("glazing_material", "frame_material")  # windows and doors (adapter/windows.py)


class DatabaseError(ValueError):
    pass


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> dict:
    import logging
    from access_parser import AccessParser
    logging.getLogger("access_parser").setLevel(logging.CRITICAL)  # it logs per unreadable record
    db = AccessParser(path)
    out = {}
    for t in TABLES:
        if t not in db.catalog:
            raise DatabaseError(f"{Path(path).name} has no table '{t}'; is it a BSim database?")
        d = db.parse_table(t)
        out[t] = [dict(zip(d, r)) for r in zip(*d.values())]
    for t in OPTIONAL_TABLES:
        out[t] = []
        if t in db.catalog:
            try:
                d = db.parse_table(t)
                out[t] = [dict(zip(d, r)) for r in zip(*d.values())]
            except Exception:  # noqa: BLE001 - windows are then reported as unreadable, walls still work
                pass
            if not any(r.get("made_of") for r in out[t]):
                # access-parser reads glazing_material of a Jet 3 (Access 97) file as empty rows; the
                # Jet driver reads it right (cross-checked, docs/constructions.md)
                try:
                    out[t] = jet_read(Path(path), t)
                except Exception:  # noqa: BLE001 - no 32-bit Jet here: windows stay unreadable
                    pass
    return out


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise DatabaseError(f"Database not found: {self.path}")
        try:
            t = _load(str(self.path.resolve()), self.path.stat().st_mtime)
        except DatabaseError:
            raise
        except Exception as e:  # noqa: BLE001 - a broken or foreign file
            raise DatabaseError(f"{self.path.name} could not be read as a BSim database: {e}") from None
        self.elements = {r["sfb"]: r for r in t["building_element"] if r.get("sfb")}
        self.materials = {r["sfb"]: r for r in t["material"] if r.get("sfb")}
        self.lam = {r["made_of"]: r for r in t["construction_material"] if r.get("made_of")}
        self.layers: dict[str, list[dict]] = {}
        for r in t["layer"]:
            self.layers.setdefault(r["part_of"], []).append(r)
        for ls in self.layers.values():
            ls.sort(key=lambda r: r["order"] or 0)
        self.glazing = {r["made_of"]: r for r in t["glazing_material"] if r.get("made_of")}
        self.frames = {r["made_of"]: r for r in t["frame_material"] if r.get("made_of")}
        # False only when neither access-parser nor the Jet driver could read the glazing data
        self.glazing_readable = bool(self.glazing)

    def is_opaque(self, sfb: str) -> bool:
        """A build-up of construction materials (walls, roofs, floors), not a window or door."""
        ls = self.layers.get(sfb, [])
        return bool(ls) and all(l["made_of"] in self.lam for l in ls)

    def element(self, sfb: str) -> dict:
        e = self.elements.get(sfb)
        if e is None:
            raise DatabaseError(f"No building element with sfb '{sfb}' in {self.path.name}")
        layers, R, d, complete = [], 0.0, 0.0, True
        for l in self.layers.get(sfb, []):
            m = self.lam.get(l["made_of"])
            lam = m["lambda"] if m else None
            t = l["thickness"] or 0.0
            d += t
            r = None
            if lam and lam > 0 and t > 0:
                r = (l["resistance"] or 0.0) + t / lam
                R += r
            elif t < 0 or m is None:
                complete = False
            layers.append({"material": self.materials.get(l["made_of"], {}).get("name", l["made_of"]),
                           "material_sfb": l["made_of"], "thickness_m": t, "lambda": lam,
                           **({"density": self.materials[l["made_of"]]["density"]}
                              if self.materials.get(l["made_of"], {}).get("density") else {}),
                           **({"cp": m["cp"]} if m and m.get("cp") else {}),
                           "R": None if r is None else round(r, 5)})
        return {"sfb": sfb, "name": e.get("name") or "", "unit": e.get("unit") or "",
                "lifetime": e.get("lifetime") or 0, "thickness": round(d, 6), "resistance": round(R, 6),
                "opaque": self.is_opaque(sfb), "complete": complete and bool(layers), "layers": layers}

    def search(self, text: str | None = None, opaque_only: bool = True) -> list[dict]:
        out = []
        for sfb, e in sorted(self.elements.items()):
            if opaque_only and not self.is_opaque(sfb):
                continue
            hay = f"{sfb} {e.get('name') or ''}".lower()
            if text and not all(w in hay for w in text.lower().split()):
                continue
            el = self.element(sfb)
            out.append({"sfb": sfb, "name": el["name"], "thickness": el["thickness"],
                        "R": el["resistance"], "layers": len(el["layers"])})
        return out


def database_for(model: Model, model_path: Path, given: str | None = None) -> Database:
    if given:
        return Database(given)
    stored = model.project().get("database", "")
    p = cli.resolve_database(model_path, stored) if stored else None
    if p is None:
        raise DatabaseError(f"The model's database '{stored}' was found neither at that path nor next to the "
                            "model; give database=<path to the .disdb>")
    return Database(p)


def finish_r(model: Model, construction) -> tuple[float, bool]:
    """Sum of the finishes' r and whether all were given (r > 0); otherwise BSim uses defaults."""
    total, exact = 0.0, True
    for f in model.refs(construction, "has_finish"):
        r = float(field_text(f, "r") or 0)
        if r > 0:
            total += r
        else:
            exact = False
    return total, exact


def users(model: Model, element) -> list:
    rid = element.get("rid")
    return [c for c in model.objects("CONSTRUCTION") if field_text(c, "of_type") == rid]


def element_in_model(model: Model, el, db: Database | None) -> dict:
    sfb = field_text(el, "sfb")
    out = {"element": model.label(el), "sfb": sfb, "name": field_text(el, "name"),
           "resistance_in_model": float(field_text(el, "resistance") or 0),
           "thickness_in_model": float(field_text(el, "thickness") or 0)}
    cons = users(model, el)
    out["used_by"] = len(cons)
    out["used_by_ids"] = [field_text(c, "id") for c in cons][:8]
    us = sorted({round(float(field_text(c, "u_value") or 0), 3) for c in cons})
    if us:
        out["u_values_in_model"] = us
    if field_text(el, "composed_of"):
        out["note"] = "it has layers stored in the model; BSimCLI deletes them and uses the database's build-up"
    if db is not None:
        if sfb in db.elements:
            d = db.element(sfb)
            out["layers"] = d["layers"]
            out["resistance_db"] = d["resistance"]
            if abs(d["resistance"] - out["resistance_in_model"]) > 1e-4:
                out["note"] = "the database differs from the stored value; BSimCLI uses the database when simulating"
        else:
            out["note"] = f"sfb '{sfb}' is not in the database {db.path.name}; BSimCLI cannot build it up"
    return out


def _pick_targets(model: Model, targets: list[str] | None, from_element: str | None) -> list:
    chosen = []
    if from_element:
        els = [e for e in model.objects("CONSTRUCTION_ELEMENT")
               if from_element in (e.get("rid"), field_text(e, "id"), field_text(e, "sfb"))]
        if not els:
            raise ModelError(f"No CONSTRUCTION_ELEMENT '{from_element}' (reference, id or sfb) in the model")
        for e in els:
            chosen += users(model, e)
    for t in targets or []:
        found = [c for c in model.find(t) if c.tag in ("CONSTRUCTION", "WINDOOR")]
        if not found:
            raise ModelError(f"No construction '{t}'")
        if any(c.tag == "WINDOOR" for c in found):
            raise ModelError(f"'{t}' is a window/door; this tool swaps opaque build-ups only (windows: set_window)")
        chosen += found
    seen, out = set(), []
    for c in chosen:
        if c.get("rid") not in seen:
            seen.add(c.get("rid"))
            out.append(c)
    if not out:
        raise ModelError("No constructions selected: give constructions=[...] or from_element")
    return out


def replace(model: Model, db: Database, sfb: str, targets: list[str] | None, from_element: str | None) -> dict:
    """Point the chosen constructions at the build-up with this sfb: an element already in the
    model with that sfb is reused, otherwise one is added (a copy of an existing
    CONSTRUCTION_ELEMENT with the database's sfb, name, thickness and resistance). Thickness,
    resistance and U are written as BSim computes them, so the file reads right before a run
    (BSimCLI recomputes them anyway). Returns what changed."""
    d = db.element(sfb)
    if not d["opaque"]:
        raise DatabaseError(f"'{sfb} {d['name']}' is not an opaque build-up of construction materials "
                            "(window, door or unknown materials); not supported here")
    if not d["complete"]:
        raise DatabaseError(f"'{sfb} {d['name']}' has layers BSim would not count (negative thickness or "
                            "materials without lambda); check it in the BSim database")
    cons = _pick_targets(model, targets, from_element)
    added, fields = set(), set()

    def put(el, field, value):
        hits = [f for f in el if f.tag == field]
        if not hits:
            raise ModelError(f"{el.tag} has no field '{field}'")
        for f in hits:  # u_value appears twice; both hold the same value
            if (f.text or "") != value:
                f.text = value
                if el.get("rid") not in added:
                    fields.add((el.get("rid"), field))

    el = next((e for e in model.objects("CONSTRUCTION_ELEMENT") if field_text(e, "sfb") == sfb), None)
    if el is None:
        proto = next((e for e in model.objects("CONSTRUCTION_ELEMENT") if not field_text(e, "composed_of")), None)
        if proto is None:
            raise ModelError("The model has no CONSTRUCTION_ELEMENT to copy the layout from")
        el = model.copy_object(proto.get("rid"))
        added.add(el.get("rid"))
        for f, v in (("id", f"{sfb} - {d['name']}"), ("name", d["name"]), ("sfb", sfb), ("unit", d["unit"]),
                     ("lifetime", f"{d['lifetime']:g}"), ("composed_of", "")):
            if el.find(f) is not None:
                el.find(f).text = v
    g = lambda v: f"{v:.6g}"
    put(el, "thickness", g(d["thickness"]))
    put(el, "resistance", g(d["resistance"]))
    changes, inexact = [], []
    for c in cons:
        old_el = model.by_rid(field_text(c, "of_type"))
        old_u = float(field_text(c, "u_value") or 0)
        put(c, "of_type", el.get("rid"))
        put(c, "thickness", g(d["thickness"]))
        rf, exact = finish_r(model, c)
        new_u = 1.0 / (d["resistance"] + rf) if d["resistance"] + rf > 0 else 1.0
        if exact:
            put(c, "u_value", g(new_u))
        else:
            inexact.append(field_text(c, "id"))
        changes.append({"construction": model.label(c),
                        "from": (field_text(old_el, "id") if old_el is not None else "(none)"),
                        "u_before": round(old_u, 3), "u_after": round(new_u, 3) if exact else None})
    return {"element": model.label(el), "new_element": bool(added), "build_up": d, "changes": changes,
            "added": added, "fields": fields, "u_left_to_bsim": inexact}


# ---- writing to the database -----------------------------------------------------------------------
# BSimCLI throws away any layers stored in the model before it runs (Building::RemoveDBElements,
# DISMDL/SPAC2.cpp:456, called at BSimCLI/ModelRunner.cpp:200) and fetches every build-up from the
# database by sfb. New build-ups, window types and materials therefore go into a database: rows in
# building_element + layer (DISDB5/EXPORT.CPP ExportBuildElemConst / ExportBuildElemCompl) and in
# material + construction_material / glazing_material / frame_material. The file is read and written
# through the 32-bit Jet 4.0 OLE DB provider (in every Windows) by dbwrite.ps1.

POWERSHELL32 = Path(r"C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe")
SFB_PREFIX = "MCP."
# material sfb prefixes: BSim takes a window layer whose material sfb starts with 'a' as glazing and
# any other as frame (EXPORT.CPP), so glazing must start with 'a' and the others must not
MATERIAL_PREFIX = {"construction": "MCP.M", "frame": "MCP.F", "glazing": "aMCP.G"}
COLUMNS = {
    "building_element": {"sfb": "s", "name": "s", "unit": "s", "lifetime": "d"},
    "layer": {"part_of": "s", "made_of": "s", "resistance": "d", "thickness": "d", "order": "i"},
    "material": {"sfb": "s", "unit": "s", "density": "d", "name": "s"},
    "construction_material": {"made_of": "s", "cp": "d", "lambda": "d"},
    "glazing_material": {"made_of": "s", "diffuse_transm": "d", "cnt_r_value": "d", "lin_therm_resist": "d",
                         "a0": "d", "a1": "d", "a2": "d", "a3": "d"},
    "frame_material": {"made_of": "s", "u_value": "d"},
}
KEY = {"building_element": "sfb", "material": "sfb", "construction_material": "made_of",
       "glazing_material": "made_of", "frame_material": "made_of", "layer": "part_of"}


def _jet(payload: dict, timeout: float = 120) -> dict:
    import json
    import subprocess
    import tempfile
    if not POWERSHELL32.is_file():
        raise DatabaseError(f"32-bit PowerShell not found ({POWERSHELL32}); it is needed to use the Jet driver")
    with tempfile.TemporaryDirectory() as tmp:
        pf = Path(tmp) / "payload.json"
        pf.write_text(json.dumps(payload), encoding="utf-8")
        p = subprocess.run([str(POWERSHELL32), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                            "-File", str(Path(__file__).with_name("dbwrite.ps1")), "-Payload", str(pf)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    line = next((s for s in reversed(p.stdout.splitlines()) if s.strip().startswith("{")), "")
    try:
        res = json.loads(line)
    except ValueError:
        raise DatabaseError(f"The Jet driver failed: {(p.stderr or p.stdout).strip()[:400]}") from None
    if not res.get("ok"):
        raise DatabaseError(f"The Jet driver failed: {res.get('error')}")
    return res


def jet_read(db_path: Path, table: str) -> list[dict]:
    rows = _jet({"mode": "read", "db": str(Path(db_path).resolve()), "table": table})["rows"]
    return [rows] if isinstance(rows, dict) else list(rows or [])


def write_rows(db_path: Path, plan: dict) -> None:
    """Insert the plan's rows (one transaction); every key in plan['absent'] must not exist yet."""
    rows = []
    for table, values in plan["rows"]:
        cols = COLUMNS[table]
        rows.append({"table": table, "values": [[c, values[c], cols[c]] for c in cols if c in values]})
    absent = [{"table": t, "column": KEY[t], "value": v} for t, v in plan["absent"]]
    _jet({"mode": "write", "db": str(Path(db_path).resolve()), "absent": absent, "rows": rows})
    _load.cache_clear()


def _next_free(taken, prefix: str) -> str:
    n = 1
    while f"{prefix}{n:03d}" in taken:
        n += 1
    return f"{prefix}{n:03d}"


def _num_in(spec: dict, key: str, lo: float, hi: float, what: str, default: float | None = None) -> float:
    v = spec.get(key, default)
    if v is None:
        raise DatabaseError(f"{what}: give {key}")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise DatabaseError(f"{what}: {key} must be a number") from None
    if not lo <= v <= hi:
        raise DatabaseError(f"{what}: {key} {v:g} is outside {lo:g}-{hi:g}")
    return v


def material_kind(db: Database, sfb: str) -> str | None:
    if sfb in db.glazing or (sfb[:1].lower() == "a" and sfb in db.materials):
        return "glazing"
    if sfb in db.frames:
        return "frame"
    if sfb in db.lam:
        return "construction"
    return None


def search_materials(db: Database, text: str | None = None, kind: str = "construction") -> list[dict]:
    """Materials by sfb or name words. kind: construction (lambda, density, cp), glazing
    (ug, g, lt), frame (u) or all."""
    if kind not in ("construction", "glazing", "frame", "all"):
        raise DatabaseError("kind must be construction, glazing, frame or all")
    out = []
    for sfb, m in sorted(db.materials.items()):
        k = material_kind(db, sfb)
        if k is None or (kind != "all" and k != kind):
            continue
        hay = f"{sfb} {m.get('name') or ''}".lower()
        if text and not all(w in hay for w in text.lower().split()):
            continue
        row = {"sfb": sfb, "name": m.get("name") or ""}
        if kind == "all":
            row["kind"] = k
        if k == "construction":
            c = db.lam[sfb]
            row.update({"lambda": c.get("lambda"), "density": m.get("density"), "cp": c.get("cp")})
        elif k == "glazing":
            g = db.glazing.get(sfb) or {}
            row.update({"ug": g.get("cnt_r_value"), "g": g.get("a0"), "lt": g.get("lin_therm_resist")})
        else:
            row["u"] = db.frames[sfb].get("u_value")
        out.append(row)
    return out


def find_material(db: Database, given: str, kind: str = "construction") -> str:
    """The sfb of a material of this kind given by sfb, exact name or name words (unique)."""
    g = given.strip()
    if g in db.materials:
        if material_kind(db, g) != kind:
            raise DatabaseError(f"Material '{g}' is not a {kind} material")
        return g
    hits = search_materials(db, None, kind)
    exact = [h for h in hits if h["name"].lower() == g.lower()]
    if len(exact) == 1:
        return exact[0]["sfb"]
    words = [h for h in hits if all(w in f"{h['sfb']} {h['name']}".lower() for w in g.lower().split())]
    if len(words) == 1:
        return words[0]["sfb"]
    if not words:
        raise DatabaseError(f"No {kind} material '{given}' in {db.path.name}; see search_materials")
    raise DatabaseError(f"'{given}' matches {len(words)} {kind} materials: "
                        + "; ".join(f"{h['sfb']} {h['name']}" for h in words[:8]) + "; give the sfb")


class Plan:
    """Rows to add to a database, with the keys that must not exist yet."""

    def __init__(self, db: Database):
        self.db = db
        self.rows: list[tuple[str, dict]] = []
        self.absent: list[tuple[str, str]] = []
        self.new_materials: list[dict] = []
        self._taken = set(db.materials) | set(db.elements)

    def as_dict(self) -> dict:
        return {"rows": self.rows, "absent": self.absent}

    def material(self, spec, kind: str, what: str) -> tuple[str, dict]:
        """An existing material (sfb or name) or a new one (dict); returns its sfb and values."""
        if isinstance(spec, str):
            sfb = find_material(self.db, spec, kind)
            name = self.db.materials[sfb].get("name") or sfb
            if kind == "construction":
                return sfb, {"name": name, "lambda": self.db.lam[sfb].get("lambda") or 0.0}
            if kind == "glazing":
                g = self.db.glazing.get(sfb) or {}
                return sfb, {"name": name, "ug": g.get("cnt_r_value") or 0.0, "g": g.get("a0") or 0.0,
                             "lt": g.get("lin_therm_resist")}
            return sfb, {"name": name, "u": self.db.frames[sfb].get("u_value") or 0.0}
        if not isinstance(spec, dict):
            raise DatabaseError(f"{what}: give a material sfb/name or a new material as an object")
        name = str(spec.get("name") or "").strip()
        if not 0 < len(name) <= 50:
            raise DatabaseError(f"{what}: a new material needs a name of 1-50 characters")
        sfb = str(spec.get("sfb") or "").strip() or _next_free(self._taken, MATERIAL_PREFIX[kind])
        if len(sfb) > 50:
            raise DatabaseError(f"{what}: sfb must be at most 50 characters")
        if (sfb[:1].lower() == "a") != (kind == "glazing"):
            raise DatabaseError(f"{what}: BSim takes a window layer whose material sfb starts with 'a' as glazing; "
                                f"a {kind} material's sfb must {'' if kind == 'glazing' else 'not '}start with 'a'")
        if sfb in self._taken:
            raise DatabaseError(f"{what}: sfb '{sfb}' already exists in {self.db.path.name}; choose another")
        self._taken.add(sfb)
        density = _num_in(spec, "density", 0, 25000, what, 0.0 if kind != "construction" else None)
        self.rows.append(("material", {"sfb": sfb, "unit": "m3", "density": density, "name": name}))
        self.absent.append(("material", sfb))
        if kind == "construction":
            vals = {"lambda": _num_in(spec, "lambda", 0.001, 500, what), "cp": _num_in(spec, "cp", 1, 10000, what)}
            self.rows.append(("construction_material", {"made_of": sfb, **vals}))
            out = {"name": name, "lambda": vals["lambda"], "density": density, "cp": vals["cp"]}
        elif kind == "glazing":
            ug = _num_in(spec, "ug", 0.05, 25, what)
            g = _num_in(spec, "g", 0, 1, what)
            lt = _num_in(spec, "lt", 0, 1, what)
            dt = _num_in(spec, "diffuse_transm", 0, 1, what, 0.0)
            self.rows.append(("glazing_material", {"made_of": sfb, "diffuse_transm": dt, "cnt_r_value": ug,
                                                   "lin_therm_resist": lt, "a0": g, "a1": 0.0, "a2": 0.0, "a3": 0.0}))
            out = {"name": name, "ug": ug, "g": g, "lt": lt, "diffuse_transm": dt}
        elif kind == "frame":
            u = _num_in(spec, "u", 0.01, 25, what)
            self.rows.append(("frame_material", {"made_of": sfb, "u_value": u}))
            out = {"name": name, "u": u}
        else:
            raise DatabaseError(f"unknown material kind '{kind}'")
        self.new_materials.append({"sfb": sfb, "kind": kind, **out})
        return sfb, out

    def element(self, name: str, sfb: str | None, layers: list[dict]) -> str:
        if not name or len(name) > 50:
            raise DatabaseError("name must be 1-50 characters")
        sfb = (sfb or "").strip() or _next_free(self._taken, SFB_PREFIX)
        if len(sfb) > 50:
            raise DatabaseError("sfb must be at most 50 characters")
        if sfb in self.db.elements or sfb in self.db.layers or sfb in self._taken:
            raise DatabaseError(f"sfb '{sfb}' already exists in {self.db.path.name} "
                                f"({self.db.elements.get(sfb, {}).get('name', '')}); choose another")
        self._taken.add(sfb)
        self.rows.append(("building_element", {"sfb": sfb, "name": name, "unit": "", "lifetime": 0.0}))
        self.absent += [("building_element", sfb), ("layer", sfb)]
        for i, l in enumerate(layers):
            self.rows.append(("layer", {"part_of": sfb, "order": i, **l}))
        return sfb


def plan_material(db: Database, kind: str, spec: dict) -> dict:
    p = Plan(db)
    sfb, vals = p.material(spec, kind, "material")
    return {"sfb": sfb, "kind": kind, **vals, **p.as_dict()}


def plan_build_up(db: Database, name: str, layers: list[dict], sfb: str | None = None) -> dict:
    """Check a new build-up and compute it as BSim does (CalcResistAndThick). layers, outside
    first: [{"material": sfb, name or a new material {name, lambda, density, cp},
    "thickness": m, "resistance": m²K/W (optional, extra)}]."""
    if not layers:
        raise DatabaseError("Give at least one layer")
    p, rows, out_layers, R, d = Plan(db), [], [], 0.0, 0.0
    for i, l in enumerate(layers):
        what = f"Layer {i + 1}"
        if not isinstance(l, dict) or "material" not in l or "thickness" not in l:
            raise DatabaseError(f"{what}: give material and thickness (m)")
        t = _num_in(l, "thickness", 1e-5, 2, what + " (thickness is in metres)")
        r_extra = _num_in(l, "resistance", 0, 20, what, 0.0)
        ms, vals = p.material(l["material"], "construction", what)
        lam = vals["lambda"]
        if lam <= 0:
            raise DatabaseError(f"{what}: material {ms} has lambda {lam}; BSim would not count it")
        r = r_extra + t / lam
        R, d = R + r, d + t
        rows.append({"made_of": ms, "thickness": t, "resistance": r_extra})
        out_layers.append({"material": vals["name"], "material_sfb": ms, "thickness_m": t, "lambda": lam,
                           "R": round(r, 5)})
    if not name or len(name) > 50:
        raise DatabaseError("name must be 1-50 characters")
    sfb = p.element(name, sfb, rows)
    return {"sfb": sfb, "name": name, "thickness": round(d, 6), "resistance": round(R, 6),
            "layers": out_layers, "new_materials": p.new_materials, **p.as_dict()}


def plan_window(db: Database, name: str, glazing, psi: float = 0.0, frame=None, frame_width: float = 0.0,
                panel=None, panel_percent: float = 0.0, sfb: str | None = None) -> dict:
    """A new window/door type: glazing layer (thickness = psi), frame layer (thickness = frame
    width in m) and an optional panel layer (thickness = % of the area inside the frame), the
    layer meanings of CompletionElement::CalcResistAndThick (DISMDL/COMP2.cpp:366-416).
    glazing / frame / panel: an existing material (sfb or name) or a new one
    (glazing {name, ug, g, lt}, frame and panel {name, u})."""
    p = Plan(db)
    psi = _num_in({"psi": psi}, "psi", 0, 1, "glazing edge")
    gs, gv = p.material(glazing, "glazing", "glazing")
    layers = [{"made_of": gs, "thickness": psi, "resistance": 0.0}]
    fv = pv = None
    if frame is not None:
        df = _num_in({"frame_width": frame_width}, "frame_width", 0, 0.5, "frame (width in metres)")
        fs, fv = p.material(frame, "frame", "frame")
        layers.append({"made_of": fs, "thickness": df, "resistance": 0.0})
        fv = {"material_sfb": fs, **fv, "width_m": df}
    elif frame_width:
        raise DatabaseError("frame_width needs a frame material")
    if panel is not None:
        if fv is None or fv["u"] <= 0:
            raise DatabaseError("A panel needs a frame with U > 0 (BSim reads the layer after the frame as the panel)")
        pct = _num_in({"panel_percent": panel_percent}, "panel_percent", 0, 100, "panel")
        ps, pv = p.material(panel, "frame", "panel")
        layers.append({"made_of": ps, "thickness": pct, "resistance": 0.0})
        pv = {"material_sfb": ps, **pv, "percent": pct}
    elif panel_percent:
        raise DatabaseError("panel_percent needs a panel material")
    sfb = p.element(name, sfb, layers)
    return {"sfb": sfb, "name": name, "glazing": {"material_sfb": gs, **gv, "psi": psi}, "frame": fv,
            "panel": pv, "new_materials": p.new_materials, **p.as_dict()}
