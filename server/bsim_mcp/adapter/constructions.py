"""Construction build-ups from BSim's database and swapping the build-up a construction uses.

Read from BSim's source (read only), see docs/constructions.md:
- The database (.disdb) is an Access 97/2000 (Jet 3/4) file. It is read with the pure-Python
  'access-parser' (cross-checked row by row against Microsoft's Jet ODBC driver: identical for
  building_element, layer, material, construction_material, finish_material, frame_material;
  glazing_material is NOT read correctly from Jet 3 files; from Jet 4 files such as BSim2011.disdb it
  is identical to Jet ODBC. Windows and doors are built up in adapter/windows.py).
- BSimCLI fetches the layers of every building element whose composed_of is empty from the
  database by its sfb code (BSimCLI/ModelRunner.cpp:177-189, DISDB5/EXPORT.CPP:61-101), then
  recomputes resistance, thickness and each construction's U (ModelRunner.cpp:191-195).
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
        # access-parser reads glazing_material of a Jet 3 file (e.g. SBIDATA) as empty rows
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
        out["note"] = "its layers are stored in the model, so BSimCLI does not fetch them from the database"
    elif db is not None:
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
    if el is not None and field_text(el, "composed_of"):
        raise ModelError(f"{model.label(el)} has its layers stored in the model; BSimCLI would not use the "
                         "database's build-up for it")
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
