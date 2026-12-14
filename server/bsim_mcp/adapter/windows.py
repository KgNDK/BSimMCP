"""Window and door types (COMPLETION_ELEMENT) from BSim's database, and swapping the type a window uses.

Read from BSim's source (read only), see docs/windows.md:
- A WINDOOR points at a COMPLETION_ELEMENT (of_type) by its sfb code. BSimCLI fetches its layers
  from the database like a wall's (BSimCLI/ModelRunner.cpp ImportFromDB, DISDB5/EXPORT.CPP:274-366):
  a layer whose material sfb starts with 'a' is glazing (glazing_material), any other is frame
  material (frame_material). A layer whose material is missing from `material` gets no material.
- CompletionElement::CalcResistAndThick (DISMDL/COMP2.cpp:366-416), per layer in order:
  glazing -> ug = cnt_r_value (centre U), psi = layer thickness (W/mK, edge of the pane);
  the first frame layer -> ur = frame U, df = layer thickness (frame width, m);
  a later frame layer, once ur > 0 -> uf = panel U, pct = layer thickness (panel share, %).
- Windoor::CalcGeom (DISMDL/ENCL.cpp:714-786): atot = face area; frame area ar = atot minus the
  face shrunk inwards by df; lg = the shrunk face's perimeter (no frame: the face's own);
  panel af = pct/100 * (atot - ar); glass = atot - af - ar. WINDOOR frame_area, panel_area and
  round replace ar, af and lg when they are not 0.
- Construction::CalcUValue (DISMDL/ENCL.cpp:227):
  U = (glass*ug + lg*psi + ar*ur + af*uf) / atot. Finishes do not count for windows.
- Solar: the glazing's A-curve a0..a3 in the angle of incidence (TSBI5/WindoorTransm.cpp
  ACurveTau); at normal incidence it is a0, the total solar transmittance (g). Light
  transmittance is the column named lin_therm_resist (EXPORT.CPP:304 LightTransm).
"""

from __future__ import annotations

import math

from bsim_mcp.adapter.constructions import Database, DatabaseError
from bsim_mcp.adapter.model import Model, ModelError, _num, field_text


def is_window(db: Database, sfb: str) -> bool:
    return any(_is_glazing(l["made_of"]) for l in db.layers.get(sfb, []))


def _is_glazing(made_of: str | None) -> bool:
    return bool(made_of) and made_of[0].lower() == "a"


def window_type(db: Database, sfb: str) -> dict:
    """The type as BSimCLI builds it: glazing, frame and panel values, and what is wrong with it."""
    e = db.elements.get(sfb)
    if e is None:
        raise DatabaseError(f"No building element with sfb '{sfb}' in {db.path.name}")
    ug = psi = ur = df = uf = pct = 0.0
    glazing, frame, panel, problems = None, None, None, []
    for l in db.layers.get(sfb, []):
        m, t = l["made_of"], l["thickness"] or 0.0
        name = (db.materials.get(m) or {}).get("name")
        if m not in db.materials:
            if _is_glazing(m):
                problems.append(f"glazing '{m}' is not in the material table: BSim leaves the pane out")
            continue  # e.g. an empty '(NoType)' layer: BSim leaves it out
        if _is_glazing(m):
            g = db.glazing.get(m)
            if g is None:
                problems.append(f"glazing '{m} {name}' has no glazing data: BSim uses centre U 0 and no A-curve")
                g = {}
            ug, psi = g.get("cnt_r_value") or 0.0, t
            a = [g.get(f"a{k}") or 0.0 for k in range(4)]
            glazing = {"material": name, "material_sfb": m, "ug": ug, "g": a[0], "lt": g.get("lin_therm_resist"),
                       "diffuse_transm": g.get("diffuse_transm"), "a_curve": a, "psi": psi}
        else:
            f = db.frames.get(m)
            if f is None:
                problems.append(f"frame '{m} {name}' has no frame data: BSim uses U 0")
            u = (f or {}).get("u_value") or 0.0
            if ur > 0.0:
                uf, pct = u, t
                panel = {"material": name, "material_sfb": m, "u": uf, "percent": pct}
            else:
                ur, df = u, t
                frame = {"material": name, "material_sfb": m, "u": ur, "width_m": df}
    if glazing is None:
        problems.append("no glazing layer")
    return {"sfb": sfb, "name": e.get("name") or "", "glazing": glazing, "frame": frame, "panel": panel,
            "ug": ug, "psi": psi, "ur": ur, "df": df, "uf": uf, "pct": pct, "problems": problems}


def search(db: Database, text: str | None = None) -> list[dict]:
    out = []
    for sfb, e in sorted(db.elements.items()):
        if not is_window(db, sfb):
            continue
        hay = f"{sfb} {e.get('name') or ''}".lower()
        if text and not all(w in hay for w in text.lower().split()):
            continue
        out.append(summary(window_type(db, sfb)))
    return out


def summary(w: dict) -> dict:
    g, f, p = w["glazing"] or {}, w["frame"], w["panel"]
    out = {"sfb": w["sfb"], "name": w["name"], "glazing": g.get("material"), "ug": w["ug"], "g": g.get("g"),
           "lt": g.get("lt"), "psi": w["psi"],
           "frame": f"{f['material']}, U {f['u']:g}, {f['width_m'] * 1000:g} mm" if f and f["width_m"] > 0
           else "none (width 0)"}
    if p and p["percent"] > 0:
        out["panel"] = f"{p['material']}, U {p['u']:g}, {p['percent']:g} % of the area inside the frame"
    if w["problems"]:
        out["problems"] = w["problems"]
    return out


# ---- geometry ------------------------------------------------------------------------------------

def face_polygon(model: Model, face) -> list[tuple[float, float, float]]:
    """The face's corners in order, by chaining its edges."""
    def xyz(v):
        g = model.refs(v, "has_geometry")[0]
        return tuple(_num(field_text(g, k)) or 0.0 for k in ("x", "y", "z"))

    edges = [[v.get("rid") for v in model.refs(e, "has_vertex")] for e in model.refs(face, "has_edge")]
    edges = [e for e in edges if len(e) == 2]
    if len(edges) < 3:
        raise ModelError(f"{model.label(face)} has fewer than 3 edges")
    order, rest = list(edges[0]), edges[1:]
    while rest:
        nxt = next((e for e in rest if order[-1] in e), None)
        if nxt is None:
            raise ModelError(f"The edges of {model.label(face)} do not form one loop")
        rest.remove(nxt)
        v = nxt[1] if nxt[0] == order[-1] else nxt[0]
        if v == order[0]:
            break
        order.append(v)
    return [xyz(model.by_rid(r)) for r in order]


def _to_2d(pts):
    n = [0.0, 0.0, 0.0]  # Newell normal
    for (x1, y1, z1), (x2, y2, z2) in zip(pts, pts[1:] + pts[:1]):
        n[0] += (y1 - y2) * (z1 + z2)
        n[1] += (z1 - z2) * (x1 + x2)
        n[2] += (x1 - x2) * (y1 + y2)
    ln = math.sqrt(sum(c * c for c in n))
    if ln < 1e-12:
        raise ModelError("degenerate window face")
    n = [c / ln for c in n]
    a = [pts[1][k] - pts[0][k] for k in range(3)]
    la = math.sqrt(sum(c * c for c in a))
    u = [c / la for c in a]
    v = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]]
    o = pts[0]
    return [(sum((p[k] - o[k]) * u[k] for k in range(3)), sum((p[k] - o[k]) * v[k] for k in range(3))) for p in pts]


def _area(p) -> float:
    return 0.5 * sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1]))


def _perimeter(p) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:] + p[:1]))


def _shrink(p, d):
    """Offset every edge d inwards and intersect neighbours; None when the frame fills the face."""
    if _area(p) < 0:
        p = p[::-1]
    lines = []
    for (x1, y1), (x2, y2) in zip(p, p[1:] + p[:1]):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 1e-12:
            continue
        nx, ny = -dy / ln, dx / ln  # left = inwards for a counter-clockwise polygon
        lines.append(((x1 + nx * d, y1 + ny * d), (dx, dy)))
    out = []
    for (p1, d1), (p2, d2) in zip(lines[-1:] + lines[:-1], lines):
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-12:  # collinear edges
            out.append(p2)
            continue
        t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
        out.append((p1[0] + t * d1[0], p1[1] + t * d1[1]))
    if _area(out) <= 1e-9:
        return None
    for (a, b), (c, e) in zip(zip(p, p[1:] + p[:1]), zip(out, out[1:] + out[:1])):  # no edge flipped
        if (b[0] - a[0]) * (e[0] - c[0]) + (b[1] - a[1]) * (e[1] - c[1]) <= 0:
            return None
    return out


def window_u(model: Model, windoor, w: dict) -> dict:
    """U of one WINDOOR with type w, as Windoor::CalcGeom + Construction::CalcUValue compute it."""
    faces = model.refs(windoor, "represented_by")
    if not faces:
        raise ModelError(f"{model.label(windoor)} has no face")
    p2 = _to_2d(face_polygon(model, faces[0]))
    atot = abs(_area(p2))
    if w["df"] > 1e-6:
        inner = _shrink(p2, w["df"])
        if inner is None:
            raise ModelError(f"The frame of '{w['name']}' ({w['df']:g} m) is wider than {model.label(windoor)} allows")
        ar, lg = atot - abs(_area(inner)), _perimeter(inner)
    else:
        ar, lg = 0.0, _perimeter(p2)
    af = w["pct"] * (atot - ar) / 100.0
    for field, name in (("frame_area", "ar"), ("panel_area", "af"), ("round", "lg")):
        v = _num(field_text(windoor, field)) or 0.0
        if v:
            ar, af, lg = (v if name == "ar" else ar), (v if name == "af" else af), (v if name == "lg" else lg)
    glass = atot - af - ar
    if glass < 0:
        raise ModelError(f"Frame and panel of '{w['name']}' are larger than {model.label(windoor)}")
    u = (glass * w["ug"] + lg * w["psi"] + ar * w["ur"] + af * w["uf"]) / atot
    return {"u": u, "area": atot, "glass_area": glass, "frame_area": ar, "panel_area": af, "glass_perimeter": lg}


# ---- swapping ------------------------------------------------------------------------------------

def _pick(model: Model, windows: list[str] | None, from_type: str | None) -> list:
    chosen = []
    if from_type:
        els = [e for e in model.objects("COMPLETION_ELEMENT")
               if from_type in (e.get("rid"), field_text(e, "id"), field_text(e, "sfb"), field_text(e, "name"))]
        if not els:
            raise ModelError(f"No window/door type (COMPLETION_ELEMENT) '{from_type}' (reference, id, sfb or name) "
                             "in the model")
        rids = {e.get("rid") for e in els}
        chosen += [w for w in model.objects("WINDOOR") if field_text(w, "of_type") in rids]
    for t in windows or []:
        found = model.find(t)
        if not found:
            raise ModelError(f"No window/door '{t}'")
        if any(c.tag != "WINDOOR" for c in found):
            raise ModelError(f"'{t}' is not a window or door (WINDOOR); walls, roofs and floors: set_construction")
        chosen += found
    seen, out = set(), []
    for c in chosen:
        if c.get("rid") not in seen:
            seen.add(c.get("rid"))
            out.append(c)
    if not out:
        raise ModelError("No windows selected: give windows=[...] or from_type")
    return out


def replace(model: Model, db: Database, sfb: str, windows: list[str] | None, from_type: str | None) -> dict:
    """Point the chosen windows at the type with this sfb: a COMPLETION_ELEMENT already in the model
    with that sfb is reused, otherwise one is added (a copy of an existing one with the database's
    sfb and name). Each window's U is written as BSim computes it."""
    if not db.glazing_readable:
        raise DatabaseError(f"The glazing data in {db.path.name} cannot be read (an old Access 97 file and "
                            "no 32-bit Jet driver); use a newer database such as BSim2011.disdb from the BSim installation")
    if sfb not in db.elements:
        raise DatabaseError(f"No building element with sfb '{sfb}' in {db.path.name}")
    if not is_window(db, sfb):
        raise DatabaseError(f"'{sfb} {db.elements[sfb].get('name')}' has no glazing; it is not a window or door "
                            "type (walls: set_construction)")
    w = window_type(db, sfb)
    if w["problems"]:
        raise DatabaseError(f"'{sfb} {w['name']}' is incomplete in {db.path.name}: " + "; ".join(w["problems"])
                            + ". BSim would simulate it wrongly; choose another type or fix it in the database")
    targets = _pick(model, windows, from_type)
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

    el = next((e for e in model.objects("COMPLETION_ELEMENT") if field_text(e, "sfb") == sfb), None)
    if el is not None and field_text(el, "composed_of"):
        raise ModelError(f"{model.label(el)} has its layers stored in the model; BSimCLI would not use the "
                         "database's build-up for it")
    if el is None:
        proto = next((e for e in model.objects("COMPLETION_ELEMENT") if not field_text(e, "composed_of")), None)
        if proto is None:
            raise ModelError("The model has no window/door type (COMPLETION_ELEMENT) to copy the layout from")
        el = model.copy_object(proto.get("rid"))
        added.add(el.get("rid"))
        e = db.elements[sfb]
        for f, v in (("id", f"{sfb} - {w['name']}"), ("name", w["name"]), ("sfb", sfb), ("unit", e.get("unit") or ""),
                     ("lifetime", f"{e.get('lifetime') or 0:g}"), ("thickness", "0"), ("resistance", "1"),
                     ("composed_of", "")):
            if el.find(f) is not None:
                el.find(f).text = v
    g = lambda v: f"{v:.6g}"
    changes = []
    for c in targets:
        old = model.by_rid(field_text(c, "of_type"))
        old_u = float(field_text(c, "u_value") or 0)
        r = window_u(model, c, w)
        put(c, "of_type", el.get("rid"))
        put(c, "u_value", g(r["u"]))
        changes.append({"window": model.label(c), "from": field_text(old, "name") if old is not None else "(none)",
                        "area": round(r["area"], 3), "u_before": round(old_u, 3), "u_after": round(r["u"], 3),
                        "glass_share": round(r["glass_area"] / r["area"], 3)})
    return {"element": model.label(el), "new_element": bool(added), "type": w, "changes": changes,
            "added": added, "fields": fields}
