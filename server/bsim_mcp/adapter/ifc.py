"""Read IFC building models (IFC2X3, IFC4, IFC4X3) with IfcOpenShell, and compare them with a BSim model.

Only reading: spaces (floor area, height, volume), storeys, windows and doors (area, U, g,
orientation) and the constructions of walls, slabs and roofs (material layers, U-value, area).
Values come from the IFC's own quantity sets (Qto_*BaseQuantities) and property sets
(Pset_*Common) when the exporter wrote them; otherwise from the geometry, and each value says
where it came from ('source'). Revit files (.rvt) cannot be read: export IFC from Revit.

IFC quantities are in the project's units; everything here is converted to m, m², m³.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SUFFIXES = (".ifc", ".ifczip", ".ifcxml")
SECTORS = ["N", "NØ", "Ø", "SØ", "S", "SV", "V", "NV"]
_CACHE: dict[str, tuple[float, object]] = {}


class IfcError(Exception):
    pass


def open_ifc(path: str | Path):
    """The IFC file, cached while it is unchanged."""
    import ifcopenshell
    p = Path(path).expanduser()
    if p.suffix.lower() == ".rvt":
        raise IfcError("Revit files (.rvt) are a closed format and cannot be read. Export the model as IFC "
                       "from Revit (File > Export > IFC, IFC4 or IFC2x3 with base quantities and 'export room "
                       "geometry' on), and give that file.")
    if not p.is_file():
        raise IfcError(f"IFC file not found: {p}")
    if p.suffix.lower() not in SUFFIXES:
        raise IfcError(f"Not an IFC file ({', '.join(SUFFIXES)}): {p}")
    key, mtime = str(p.resolve()), p.stat().st_mtime
    hit = _CACHE.get(key)
    if hit and hit[0] == mtime:
        return hit[1]
    try:
        f = ifcopenshell.open(str(p))
    except Exception as e:  # noqa: BLE001 - ifcopenshell raises several kinds
        raise IfcError(f"Could not read {p.name} as IFC: {e}") from e
    _CACHE[key] = (mtime, f)
    return f


# ---- units, properties, geometry ----------------------------------------------------------------

@dataclass
class Units:
    length: float  # project length unit -> m
    area: float
    volume: float


def units(f) -> Units:
    from ifcopenshell.util.unit import calculate_unit_scale
    lu = calculate_unit_scale(f)

    def scale(kind, default):
        try:
            return calculate_unit_scale(f, kind)
        except Exception:  # noqa: BLE001 - no such unit in the file
            return default
    return Units(lu, scale("AREAUNIT", lu * lu), scale("VOLUMEUNIT", lu ** 3))


def psets(el) -> dict:
    from ifcopenshell.util.element import get_psets
    try:
        return get_psets(el)
    except Exception:  # noqa: BLE001
        return {}


def _first(ps: dict, names: list[tuple[str, str]]):
    """The first property that is set, as (value, 'Pset.Prop')."""
    for pset, prop in names:
        v = (ps.get(pset) or {}).get(prop)
        if v not in (None, ""):
            return v, f"{pset}.{prop}"
    return None, None


def _any_pset(ps: dict, prop: str, suffix: str = "Common"):
    for name, d in ps.items():
        if name.endswith(suffix) and d.get(prop) not in (None, ""):
            return d[prop], f"{name}.{prop}"
    return None, None


_SETTINGS = None


def shape(el):
    """Triangulated geometry in world coordinates (metres), or None."""
    global _SETTINGS
    import ifcopenshell.geom
    if _SETTINGS is None:
        _SETTINGS = ifcopenshell.geom.settings()
        _SETTINGS.set("use-world-coords", True)
    if not getattr(el, "Representation", None):
        return None
    try:
        return ifcopenshell.geom.create_shape(_SETTINGS, el)
    except Exception:  # noqa: BLE001 - broken or unsupported geometry
        return None


def _verts(sh) -> np.ndarray:
    return np.asarray(sh.geometry.verts, dtype=float).reshape(-1, 3)


def _geo(sh, what: str) -> float | None:
    import ifcopenshell.util.shape as S
    try:
        g = sh.geometry
        if what == "volume":
            return float(S.get_volume(g))
        if what == "footprint":
            return float(S.get_footprint_area(g))
        if what == "side":
            return float(S.get_max_side_area(g))
        if what == "height":
            v = _verts(sh)
            return float(v[:, 2].max() - v[:, 2].min())
    except Exception:  # noqa: BLE001
        return None
    return None


def true_north_deg(f) -> float:
    """Angle (degrees, clockwise) from the project's +Y axis to true north. 0 when not given."""
    for ctx in f.by_type("IfcGeometricRepresentationContext"):
        tn = getattr(ctx, "TrueNorth", None)
        if tn is not None and tn.DirectionRatios:
            x, y = tn.DirectionRatios[0], tn.DirectionRatios[1]
            return math.degrees(math.atan2(x, y))  # north = (x, y) in project coordinates
    return 0.0


def sector(azimuth: float) -> str:
    return SECTORS[int(((azimuth % 360) + 22.5) // 45) % 8]


def _outward_azimuth(sh, centre: np.ndarray, north: float) -> float | None:
    """Compass direction a window or door faces: its thinnest horizontal axis, pointing away from
    the building's centre. 0 = north, 90 = east."""
    v = _verts(sh)
    if len(v) < 3:
        return None
    xy = v[:, :2] - v[:, :2].mean(axis=0)
    w, vec = np.linalg.eigh(np.cov(xy.T))
    n = vec[:, int(np.argmin(w))]
    if np.dot(n, v[:, :2].mean(axis=0) - centre) < 0:
        n = -n
    grid = math.degrees(math.atan2(n[0], n[1]))  # clockwise from project +Y
    return (grid - north) % 360


# ---- reading -------------------------------------------------------------------------------------

def _storey(el) -> str | None:
    """The storey an element is contained in, or (spaces) aggregated into."""
    from ifcopenshell.util.element import get_aggregate, get_container
    try:
        c = get_container(el)
        while c is None and (el := get_aggregate(el)) is not None:
            c = el if el.is_a("IfcBuildingStorey") else get_container(el)
    except Exception:  # noqa: BLE001
        return None
    return getattr(c, "Name", None) if c is not None else None


def _type_name(el) -> str | None:
    from ifcopenshell.util.element import get_type
    t = get_type(el)
    return getattr(t, "Name", None) if t is not None else None


def _layers(el, u: Units) -> list[dict]:
    from ifcopenshell.util.element import get_material
    try:
        m = get_material(el, should_skip_usage=True)
    except Exception:  # noqa: BLE001
        return []
    if m is None:
        return []
    if m.is_a("IfcMaterialLayerSet"):
        return [{"material": l.Material.Name if l.Material else None,
                 "thickness_mm": round(l.LayerThickness * u.length * 1000, 1)} for l in m.MaterialLayers]
    if m.is_a("IfcMaterial"):
        return [{"material": m.Name}]
    if m.is_a("IfcMaterialList"):
        return [{"material": x.Name} for x in m.Materials]
    if m.is_a("IfcMaterialConstituentSet"):
        return [{"material": c.Material.Name if c.Material else c.Name} for c in m.MaterialConstituents or []]
    return []


def spaces(f) -> list[dict]:
    """IfcSpace: name, long name (often the use), storey, net floor area, height and volume."""
    u = units(f)
    out = []
    for s in f.by_type("IfcSpace"):
        ps = psets(s)
        area, a_src = _first(ps, [("Qto_SpaceBaseQuantities", "NetFloorArea"), ("BaseQuantities", "NetFloorArea"),
                                  ("Qto_SpaceBaseQuantities", "GrossFloorArea"), ("BaseQuantities", "GrossFloorArea")])
        vol, v_src = _first(ps, [("Qto_SpaceBaseQuantities", "NetVolume"), ("BaseQuantities", "NetVolume"),
                                 ("Qto_SpaceBaseQuantities", "GrossVolume"), ("BaseQuantities", "GrossVolume")])
        h, h_src = _first(ps, [("Qto_SpaceBaseQuantities", "Height"), ("BaseQuantities", "Height"),
                               ("Qto_SpaceBaseQuantities", "FinishCeilingHeight")])
        area = area * u.area if area is not None else None
        vol = vol * u.volume if vol is not None else None
        h = h * u.length if h is not None else None
        if area is None or vol is None or h is None:
            sh = shape(s)
            if sh is not None:
                if area is None and (x := _geo(sh, "footprint")):
                    area, a_src = x, "geometri"
                if vol is None and (x := _geo(sh, "volume")):
                    vol, v_src = x, "geometri"
                if h is None and (x := _geo(sh, "height")):
                    h, h_src = x, "geometri"
        usage, _ = _any_pset(ps, "OccupancyType")
        out.append({
            "global_id": s.GlobalId, "name": s.Name, "long_name": getattr(s, "LongName", None),
            "storey": _storey(s), "usage": usage or getattr(s, "ObjectType", None),
            "floor_area_m2": round(area, 2) if area is not None else None,
            "height_m": round(h, 2) if h is not None else None,
            "volume_m3": round(vol, 2) if vol is not None else None,
            "source": {"area": a_src, "volume": v_src, "height": h_src},
        })
    return out


def _centre(f) -> np.ndarray:
    pts = []
    for s in f.by_type("IfcSpace") or f.by_type("IfcWall"):
        sh = shape(s)
        if sh is not None:
            pts.append(_verts(sh)[:, :2].mean(axis=0))
    return np.mean(pts, axis=0) if pts else np.zeros(2)


def openings(f, centre: np.ndarray | None = None) -> list[dict]:
    """Windows and doors: area, U-value, g-value, external or not, and orientation."""
    u = units(f)
    north = true_north_deg(f)
    centre = _centre(f) if centre is None else centre
    out = []
    for kind, cls in (("vindue", "IfcWindow"), ("dør", "IfcDoor")):
        for w in f.by_type(cls):
            ps = psets(w)
            qto = "Qto_WindowBaseQuantities" if kind == "vindue" else "Qto_DoorBaseQuantities"
            area, a_src = _first(ps, [(qto, "Area"), ("BaseQuantities", "Area")])
            if area is not None:
                area *= u.area
            elif getattr(w, "OverallWidth", None) and getattr(w, "OverallHeight", None):
                area, a_src = w.OverallWidth * w.OverallHeight * u.length ** 2, "OverallWidth × OverallHeight"
            sh = shape(w)
            if area is None and sh is not None and (x := _geo(sh, "side")):
                area, a_src = x, "geometri"
            uval, _ = _any_pset(ps, "ThermalTransmittance")
            g, _ = _any_pset(ps, "SolarHeatGainTransmittance")
            ext, _ = _any_pset(ps, "IsExternal")
            az = _outward_azimuth(sh, centre, north) if sh is not None else None
            out.append({
                "global_id": w.GlobalId, "kind": kind, "name": w.Name, "type": _type_name(w), "storey": _storey(w),
                "area_m2": round(area, 2) if area is not None else None, "area_source": a_src,
                "u_value": uval, "g_value": g, "external": ext,
                "azimuth_deg": round(az) if az is not None else None,
                "orientation": sector(az) if az is not None else None,
            })
    return out


CONSTRUCTION_CLASSES = {"IfcWall": "væg", "IfcWallStandardCase": "væg", "IfcSlab": "dæk/gulv", "IfcRoof": "tag",
                        "IfcCurtainWall": "facade", "IfcCovering": "beklædning"}


def constructions(f) -> list[dict]:
    """Walls, slabs, roofs grouped by type: count, area, external, U-value and material layers."""
    u = units(f)
    groups: dict[tuple, dict] = {}
    seen = set()
    for cls, cls_kind in CONSTRUCTION_CLASSES.items():
        for el in f.by_type(cls):
            if el.id() in seen:
                continue
            seen.add(el.id())
            ps = psets(el)
            kind = "tag" if cls == "IfcSlab" and getattr(el, "PredefinedType", None) == "ROOF" else cls_kind
            area, a_src = _first(ps, [("Qto_WallBaseQuantities", "NetSideArea"), ("Qto_SlabBaseQuantities", "NetArea"),
                                      ("Qto_RoofBaseQuantities", "NetArea"), ("Qto_WallBaseQuantities", "GrossSideArea"),
                                      ("Qto_SlabBaseQuantities", "GrossArea"), ("BaseQuantities", "NetSideArea"),
                                      ("BaseQuantities", "NetArea")])
            if area is not None:
                area *= u.area
            else:
                sh = shape(el)
                if sh is not None:
                    area = _geo(sh, "side" if kind in ("væg", "facade") else "footprint")
                    a_src = "geometri" if area else None
            uval, _ = _any_pset(ps, "ThermalTransmittance")
            ext, _ = _any_pset(ps, "IsExternal")
            layers = _layers(el, u)
            tname = _type_name(el) or el.Name or "(uden type)"
            key = (kind, tname, ext, uval)
            g = groups.setdefault(key, {"kind": kind, "type": tname, "external": ext, "u_value": uval,
                                        "layers": layers, "count": 0, "area_m2": 0.0, "area_known": 0, "ids": []})
            g["count"] += 1
            if area:
                g["area_m2"] += area
                g["area_known"] += 1
            if len(g["ids"]) < 5:
                g["ids"].append(el.GlobalId)
    out = []
    for g in groups.values():
        g["area_m2"] = round(g["area_m2"], 2)
        if g["area_known"] < g["count"]:
            g["note"] = f"area known for {g['area_known']} of {g['count']}"
        del g["area_known"]
        out.append(g)
    return sorted(out, key=lambda g: (g["kind"], not g["external"], -g["area_m2"]))


def overview(f, path: Path) -> dict:
    sp = spaces(f)
    op = openings(f)
    storeys = []
    for s in sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.Elevation or 0):
        storeys.append({"name": s.Name, "elevation_m": round((s.Elevation or 0) * units(f).length, 2),
                        "spaces": sum(1 for x in sp if x["storey"] == s.Name)})
    ext = [o for o in op if o["external"] is not False]
    by_dir: dict[str, dict] = {}
    for o in ext:
        d = by_dir.setdefault(o["orientation"] or "ukendt", {"vinduer": 0, "døre": 0, "area_m2": 0.0})
        d["vinduer" if o["kind"] == "vindue" else "døre"] += 1
        d["area_m2"] = round(d["area_m2"] + (o["area_m2"] or 0), 2)
    project = (f.by_type("IfcProject") or [None])[0]
    notes = []
    missing = [s["name"] for s in sp if s["floor_area_m2"] is None]
    if not sp:
        notes.append("No IfcSpace in the file: export room geometry from the authoring tool (Revit: 'Export rooms').")
    if missing:
        notes.append(f"No floor area for {len(missing)} space(s): {', '.join(map(str, missing[:5]))}")
    if any(s["source"]["area"] == "geometri" for s in sp):
        notes.append("Some areas are computed from the geometry (no Qto_SpaceBaseQuantities); "
                     "export with base quantities for the authoring tool's own areas.")
    if any(o["external"] is None for o in op):
        notes.append("Some windows/doors have no IsExternal; they are counted as external.")
    return {
        "file": str(path), "schema": f.schema, "project": getattr(project, "Name", None),
        "true_north_deg": round(true_north_deg(f), 1),
        "storeys": storeys,
        "spaces": [{k: s[k] for k in ("name", "long_name", "storey", "usage", "floor_area_m2", "volume_m3")} for s in sp],
        "totals": {"spaces": len(sp), "floor_area_m2": round(sum(s["floor_area_m2"] or 0 for s in sp), 2),
                   "volume_m3": round(sum(s["volume_m3"] or 0 for s in sp), 2),
                   "windows": sum(1 for o in op if o["kind"] == "vindue"), "doors": sum(1 for o in op if o["kind"] == "dør")},
        "external_openings_by_orientation": dict(sorted(by_dir.items(), key=lambda kv: (SECTORS + ["ukendt"]).index(kv[0]))),
        "constructions": [{k: v for k, v in c.items() if k != "ids"} for c in constructions(f)],
        "notes": notes,
    }


def element(f, key: str) -> list[dict]:
    """Elements by GlobalId, step id (#n) or name: class, name, type, storey, materials and all properties."""
    u = units(f)
    found = []
    if key.startswith("#") and key[1:].isdigit():
        try:
            found = [f.by_id(int(key[1:]))]
        except RuntimeError:
            found = []
    else:
        try:
            found = [f.by_guid(key)]
        except RuntimeError:
            k = key.lower()
            found = [e for e in f.by_type("IfcProduct") + f.by_type("IfcTypeObject")
                     if (getattr(e, "Name", None) or "").lower() == k or (getattr(e, "LongName", None) or "").lower() == k]
    out = []
    for e in found[:10]:
        out.append({"id": f"#{e.id()}", "class": e.is_a(), "global_id": getattr(e, "GlobalId", None), "name": e.Name,
                    "long_name": getattr(e, "LongName", None), "type": _type_name(e) if e.is_a("IfcProduct") else None,
                    "storey": _storey(e) if e.is_a("IfcProduct") else None, "materials": _layers(e, u),
                    "properties": psets(e)})
    return out


# ---- compare with a BSim model -------------------------------------------------------------------

def _norm(s: str | None) -> str:
    return re.sub(r"[\s_\-.]+", "", (s or "").lower())


def _bsim_category(kind: str, boundary: str) -> str | None:
    if kind == "window_door":
        return "vinduer/døre (ude)" if boundary.startswith("external") or "roof" in boundary else None
    if boundary.startswith("external wall"):
        return "ydervæg"
    if boundary.startswith("roof"):
        return "tag"
    if boundary.startswith("floor (to outside") or boundary.startswith("floor (to ground"):
        return "gulv mod terræn/ude"
    return None


def _ifc_category(c: dict) -> str | None:
    if c["kind"] in ("væg", "facade") and c["external"] is True:
        return "ydervæg"
    if c["kind"] == "tag":
        return "tag"
    if c["kind"] == "dæk/gulv" and c["external"] is True:
        return "gulv mod terræn/ude"
    return None


def _pct(a, b):
    return round(100 * (a - b) / b, 1) if a is not None and b else None


def compare(model, f, mapping: dict[str, str] | None = None, tolerance_pct: float = 5.0) -> dict:
    """Rooms of the BSim model against the IFC spaces (floor area, volume), and the building's
    window area and U-values per construction category. Rooms are paired by the mapping
    (BSim room or zone id -> IfcSpace name, long name or GlobalId), else by equal name."""
    from bsim_mcp.adapter.model import field_text
    sp = spaces(f)
    by_key: dict[str, dict] = {}
    for s in sp:
        for k in (s["global_id"], s["name"], s["long_name"]):
            if k:
                by_key.setdefault(_norm(k), s)
    zone_of = {}
    for z in model.zones():
        for r in z.rooms:
            zone_of[r.rid] = z.id
    mapping = {_norm(k): v for k, v in (mapping or {}).items()}
    rooms, used, unmatched = [], set(), []
    for el in model.objects("ROOM"):
        info = model._room_info(el)
        zid = zone_of.get(info.rid)
        want = mapping.get(_norm(info.id)) or (mapping.get(_norm(zid)) if zid else None)
        s = by_key.get(_norm(want)) if want else (by_key.get(_norm(info.id)) or (by_key.get(_norm(zid)) if zid else None))
        if s is None:
            unmatched.append(info.id)
            continue
        used.add(s["global_id"])
        da, dv = _pct(info.floor_area, s["floor_area_m2"]), _pct(info.volume, s["volume_m3"])
        flag = [w for w, d in (("areal", da), ("volumen", dv)) if d is not None and abs(d) > tolerance_pct]
        rooms.append({"room": info.id, "zone": zid, "ifc_space": s["name"], "ifc_long_name": s["long_name"],
                      "bsim_floor_area_m2": round(info.floor_area, 2), "ifc_floor_area_m2": s["floor_area_m2"],
                      "area_diff_pct": da, "bsim_volume_m3": round(info.volume, 2), "ifc_volume_m3": s["volume_m3"],
                      "volume_diff_pct": dv, "afviger": flag})
    # constructions and windows by category
    cats: dict[str, dict] = {}
    for c in model.constructions():
        cat = _bsim_category(c["kind"], c["boundary"])
        if cat:
            d = cats.setdefault(cat, {"bsim_area_m2": 0.0, "bsim_u": set(), "ifc_area_m2": 0.0, "ifc_u": set()})
            d["bsim_area_m2"] += c["area"]
            d["bsim_u"].update(c["u_values"])
    for c in constructions(f):
        cat = _ifc_category(c)
        if cat:
            d = cats.setdefault(cat, {"bsim_area_m2": 0.0, "bsim_u": set(), "ifc_area_m2": 0.0, "ifc_u": set()})
            d["ifc_area_m2"] += c["area_m2"]
            if c["u_value"] is not None:
                d["ifc_u"].add(round(float(c["u_value"]), 3))
    for o in openings(f):
        if o["external"] is not False:
            d = cats.setdefault("vinduer/døre (ude)", {"bsim_area_m2": 0.0, "bsim_u": set(), "ifc_area_m2": 0.0, "ifc_u": set()})
            d["ifc_area_m2"] += o["area_m2"] or 0
            if o["u_value"] is not None:
                d["ifc_u"].add(round(float(o["u_value"]), 3))
    categories = []
    for name, d in cats.items():
        diff = _pct(d["bsim_area_m2"], d["ifc_area_m2"])
        categories.append({"category": name, "bsim_area_m2": round(d["bsim_area_m2"], 2),
                           "ifc_area_m2": round(d["ifc_area_m2"], 2), "area_diff_pct": diff,
                           "bsim_u_values": sorted(d["bsim_u"]), "ifc_u_values": sorted(d["ifc_u"]),
                           "afviger": diff is not None and abs(diff) > tolerance_pct})
    return {
        "rooms": rooms,
        "bsim_rooms_without_ifc_space": unmatched,
        "ifc_spaces_without_bsim_room": [s["name"] for s in sp if s["global_id"] not in used],
        "categories": sorted(categories, key=lambda c: c["category"]),
        "tolerance_pct": tolerance_pct,
        "afvigelser": sum(1 for r in rooms if r["afviger"]) + sum(1 for c in categories if c["afviger"]),
    }
