"""Build a model's geometry from box-shaped rooms: rooms, cells, faces, constructions and windows.

What BSim needs in the file and what it computes itself, read in BSim's source (read only),
see docs/geometry.md:
- BSimCLI rebuilds the derived geometry before simulating (Building::Initialize,
  DISMDL/SPAC2.cpp:334-346; Cell::Initialize, DISMDL/TOP3D.cpp:339-385): face area and
  perimeter, edge lengths, cell volume, the face sides' inward normals and every room's inner
  shell (Room::CalcInnerShell discards the stored one, SPAC2.cpp:830-834).
- What the file must hold: shared VERTEX objects (corners are matched by object, not by
  coordinates, SPAC2.cpp:113), EDGEs whose vertices close each face's loop, two FACE_SIDEs per
  FACE, the room's sides in CELL/bounded_by with faces_cell set, an outside side with
  faces_cell empty, one CONSTRUCTION with of_type on every face (SIMBUILD.CPP:831 has no null
  check), and the finishes in has_finish in the same order as the face's sides
  (TSBI5/SIMFACE.CPP pairs finish k with side k).
- A window is its own FACE in the wall's plane, not a hole in the wall: the wall's construction
  lists it in includes_segments and the simulation subtracts its area (SIMBUILD.CPP:890-901,
  997-1033). Its sides take the cells of the wall's sides in list order (TOP3D.cpp:359-377).
- An adiabatic side faces its own zone: one face whose outside FACE_SIDE has no cell and whose
  FINISH there has facing = the zone (BSim's GUI: finish "Facing"). SimBuilding registers every
  thermal zone among its cells (SIMBUILD.CPP:739) so the face's other side resolves to the zone
  (:859-873, :1079-1083): both sides then exchange heat with the same zone, as an internal wall
  within a zone does. The inner shell takes half the thickness (SPAC2.cpp InwardOffset) and the
  outside surface resistance is an inside one, floor and roof swapped (ENCL.cpp Finish::Rcomb).
  The alternative (adiabatic_as="neighbour"): a room in no thermal zone with behave_like = the
  zone behind the side, as BSim's example Office2 does (SIMBUILD.CPP:668-689, 1262-1275).
- Overhangs are numbers only: RELATIVE_POSITION depth and distance (SIMWIN.CPP:138-153).
Directions: x east, y north, z up (BSim's model axes with BUILDING rotation 0).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from bsim_mcp.adapter.model import NULL, GEOMETRY, Model, ModelError, field_text

# BSim's default surface resistances (DISMDL/ENCL.h:37-41), used when a finish has r = 0
R_INS, R_ROOF, R_FLOOR, R_OUT = 0.13, 0.10, 0.17, 0.04

SIDES = ("west", "east", "south", "north", "floor", "ceiling")
ALIASES = {"vest": "west", "øst": "east", "oest": "east", "syd": "south", "nord": "north", "gulv": "floor",
           "loft": "ceiling", "tag": "ceiling", "roof": "ceiling", "w": "west", "e": "east", "s": "south",
           "n": "north", "v": "west", "ø": "east"}
ROLES = ("external_wall", "internal_wall", "roof", "ground_floor", "internal_floor", "window")
# objects a template keeps besides what they reference
KEEP_ROOTS = ("DIS_PROJECT", "SITE", "DEFAULTS", "PARAM_LIST", "BUILDING", "CONSTRUCTION_ELEMENT",
              "COMPLETION_ELEMENT", "GROUND")
REBUILT = GEOMETRY | {"ROOM", "CELL", "THERMAL_ZONE", "CONSTRUCTION", "WINDOOR", "FINISH", "RELATIVE_POSITION",
                      "SYSTEM"}
EPS = 1e-6


def side_name(s: str) -> str:
    k = str(s).strip().lower()
    k = ALIASES.get(k, k)
    if k not in SIDES:
        raise ModelError(f"Unknown side '{s}'; use one of {', '.join(SIDES)} (or syd, nord, øst, vest, gulv, loft)")
    return k


@dataclass
class Box:
    id: str
    lo: tuple[float, float, float]
    hi: tuple[float, float, float]
    zone: str | None  # None: a neighbour room that behaves like `like`
    like: str | None = None
    adiabatic: set = field(default_factory=set)

    def face(self, side: str) -> tuple[int, float, tuple[float, float, float, float]]:
        """(axis, plane coordinate, (u0, u1, v0, v1)) of one side; u, v are the other axes in order."""
        axis, end = {"west": (0, 0), "east": (0, 1), "south": (1, 0), "north": (1, 1),
                     "floor": (2, 0), "ceiling": (2, 1)}[side]
        u, v = [a for a in range(3) if a != axis]
        return axis, (self.lo, self.hi)[end][axis], (self.lo[u], self.hi[u], self.lo[v], self.hi[v])

    def overlaps(self, o: "Box") -> bool:
        return all(min(self.hi[a], o.hi[a]) - max(self.lo[a], o.lo[a]) > EPS for a in range(3))


def _num(d: dict, key: str, default=None, positive=False) -> float:
    v = d.get(key, default)
    if v is None:
        raise ModelError(f"Room '{d.get('id')}' needs '{key}'")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ModelError(f"Room '{d.get('id')}': '{key}' must be a number, not {v!r}") from None
    if positive and v <= 0:
        raise ModelError(f"Room '{d.get('id')}': '{key}' must be > 0")
    return v


ADIABATIC_AS = ("self", "neighbour")


def plan(rooms: list[dict], neighbour_depth: float = 1.0, adiabatic_as: str = "self") -> list[Box]:
    """The boxes: the rooms, plus (adiabatic_as="neighbour") a neighbour box behind every adiabatic side."""
    if adiabatic_as not in ADIABATIC_AS:
        raise ModelError(f"adiabatic_as must be one of {', '.join(ADIABATIC_AS)}, not {adiabatic_as!r}")
    if not rooms:
        raise ModelError("Give at least one room")
    boxes, ids = [], set()
    for r in rooms:
        rid = str(r.get("id") or "").strip()
        if not rid or " " in rid:
            raise ModelError(f"Every room needs an id without spaces, got {r.get('id')!r}")
        if rid in ids:
            raise ModelError(f"Two rooms are called '{rid}'")
        ids.add(rid)
        x, y, z = _num(r, "x", 0.0), _num(r, "y", 0.0), _num(r, "z", 0.0)
        w, d, h = _num(r, "width", positive=True), _num(r, "depth", positive=True), _num(r, "height", positive=True)
        zone = str(r.get("zone") or rid)
        boxes.append(Box(rid, (x, y, z), (x + w, y + d, z + h), zone,
                         adiabatic={side_name(s) for s in r.get("adiabatic") or []}))
    for b in list(boxes) if adiabatic_as == "neighbour" else []:
        for s in sorted(b.adiabatic):
            lo, hi = list(b.lo), list(b.hi)
            axis, end = {"west": (0, 0), "east": (0, 1), "south": (1, 0), "north": (1, 1),
                         "floor": (2, 0), "ceiling": (2, 1)}[s]
            if end == 0:
                hi[axis], lo[axis] = b.lo[axis], b.lo[axis] - neighbour_depth
            else:
                lo[axis], hi[axis] = b.hi[axis], b.hi[axis] + neighbour_depth
            boxes.append(Box(f"{b.id}_adj_{s}", tuple(lo), tuple(hi), None, like=b.zone))
    for i, a in enumerate(boxes):
        for o in boxes[i + 1:]:
            if a.overlaps(o) and not (a.zone is None and o.zone is None):
                raise ModelError(f"'{a.id}' and '{o.id}' overlap; rooms must only touch"
                                 + (" (an adiabatic side has a neighbour box behind it, "
                                    f"{neighbour_depth:g} m deep: is another room there?)"
                                    if a.zone is None or o.zone is None else ""))
    return boxes


def _faces(boxes: list[Box]) -> list[dict]:
    """Every face once: a face two rooms share exactly gets both; partial contact is refused
    between real rooms (BSim would need split faces)."""
    out, seen = [], {}
    for b in boxes:
        for s in SIDES:
            axis, c, rect = b.face(s)
            key = (axis, round(c, 6), tuple(round(t, 6) for t in rect))
            if key in seen:
                f = seen[key]
                f["boxes"].append((b, s))
                continue
            f = {"axis": axis, "c": c, "rect": rect, "boxes": [(b, s)]}
            seen[key] = f
            out.append(f)
    for i, f in enumerate(out):
        for g in out[i + 1:]:
            if f["axis"] != g["axis"] or abs(f["c"] - g["c"]) > EPS:
                continue
            (a0, a1, b0, b1), (c0, c1, d0, d1) = f["rect"], g["rect"]
            if min(a1, c1) - max(a0, c0) > EPS and min(b1, d1) - max(b0, d0) > EPS:
                bf, bg = f["boxes"][0][0], g["boxes"][0][0]
                if bf.zone is None and bg.zone is None:
                    continue  # two neighbour boxes: both stay outside faces
                raise ModelError(f"'{bf.id}' {f['boxes'][0][1]} and '{bg.id}' {g['boxes'][0][1]} touch only partly. "
                                 "Rooms that touch must share whole sides (same width and height); split a room in two")
    return out


# ---- writing ---------------------------------------------------------------------------------------

class Writer:
    def __init__(self, model: Model, protos: dict):
        self.m, self.protos = model, protos
        self.vertices: dict[tuple, str] = {}
        self.edges: dict[frozenset, str] = {}

    def new(self, tag: str, fields: dict, id_prefix: str | None = None):
        if tag not in self.protos:
            raise ModelError(f"The template has no {tag} object to copy the field layout from")
        el = copy.deepcopy(self.protos[tag])
        rid = f"#{self.m._next_rid()}"
        el.set("rid", rid)
        el.tail = None
        if el.find("id") is not None:
            el.find("id").text = fields.pop("id", None) or f"{id_prefix or tag.title()}{rid[1:]}"
        for name, value in fields.items():
            hits = [f for f in el if f.tag == name]
            if not hits:
                raise ModelError(f"{tag} has no field '{name}'")
            for f in hits:
                f.text = value
        self.m._append_object(el)
        return el

    def vertex(self, p) -> str:
        key = tuple(round(c, 6) for c in p)
        if key not in self.vertices:
            g = self.new("VECTOR3D", {"x": f"{p[0]:.6g}", "y": f"{p[1]:.6g}", "z": f"{p[2]:.6g}"}, "Geometry")
            self.vertices[key] = self.new("VERTEX", {"has_geometry": g.get("rid")}, "Vertex").get("rid")
        return self.vertices[key]

    def face(self, pts, share_edges=True) -> "object":
        vs = [self.vertex(p) for p in pts]
        es = []
        for i, (a, b) in enumerate(zip(vs, vs[1:] + vs[:1])):
            k = frozenset((a, b))
            if share_edges and k in self.edges:
                es.append(self.edges[k])
                continue
            ln = sum((pts[i][j] - pts[(i + 1) % len(pts)][j]) ** 2 for j in range(3)) ** 0.5
            e = self.new("EDGE", {"edge_length": f"{ln:.6g}", "has_vertex": f"{a} {b}"}, "Edge").get("rid")
            if share_edges:
                self.edges[k] = e
            es.append(e)
        return es

    def vector(self, n) -> str:
        return self.new("VECTOR3D", {"x": f"{n[0]:g}", "y": f"{n[1]:g}", "z": f"{n[2]:g}"}, "Normal").get("rid")


def _corners(axis: int, c: float, rect) -> list[tuple]:
    u, v = [a for a in range(3) if a != axis]
    u0, u1, v0, v1 = rect
    out = []
    for uu, vv in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
        p = [0.0, 0.0, 0.0]
        p[axis], p[u], p[v] = c, uu, vv
        out.append(tuple(p))
    return out


def _inward(side: str) -> tuple:
    return {"west": (1, 0, 0), "east": (-1, 0, 0), "south": (0, 1, 0), "north": (0, -1, 0),
            "floor": (0, 0, 1), "ceiling": (0, 0, -1)}[side]


def _self_facing(f: dict) -> bool:
    """A free side the room lists as adiabatic (with adiabatic_as="self" no box is behind it)."""
    return len(f["boxes"]) == 1 and f["boxes"][0][1] in f["boxes"][0][0].adiabatic


def _role(f: dict) -> str:
    cells = [b for b, _ in f["boxes"]]
    inside = len(cells) == 2 or _self_facing(f)
    if f["axis"] != 2:
        return "internal_wall" if inside else "external_wall"
    if inside:
        return "internal_floor"
    return "ground_floor" if f["boxes"][0][1] == "floor" else "roof"


def _surface_r(side: str | None, facing_of: str | None = None) -> float:
    """BSim's default surface resistance of a face side (Finish::Rcomb). side None: the outside;
    facing_of: the room's side when the outside faces a zone (an inside one, floor and roof swapped)."""
    if side is None:
        if facing_of is None:
            return R_OUT
        return R_ROOF if facing_of == "floor" else R_FLOOR if facing_of == "ceiling" else R_INS
    return R_FLOOR if side == "floor" else R_ROOF if side == "ceiling" else R_INS


def window_rects(box: Box, w: dict) -> list[tuple]:
    """Window rectangles (corners) on a room's outer wall. offset: from the left end of the wall
    seen from outside; without it, count windows are spaced evenly."""
    side = side_name(w.get("wall") or w.get("side") or "")
    if side in ("floor", "ceiling"):
        raise ModelError("Windows go in walls (north, south, east, west); skylights are not supported")
    try:
        width, height, sill = float(w["width"]), float(w["height"]), float(w.get("sill", 0.9))
    except (KeyError, TypeError, ValueError):
        raise ModelError(f"Window in '{box.id}' needs width, height and (optionally) sill in metres") from None
    count = int(w.get("count", 1))
    axis, c, rect = box.face(side)
    u0, u1, v0, v1 = rect  # u: the horizontal axis along the wall, v: z
    length = u1 - u0
    if "offset" in w and w["offset"] is not None:
        gap = float(w.get("spacing", 0.0))
        starts = [float(w["offset"]) + i * (width + gap) for i in range(count)]
    else:
        gap = (length - count * width) / (count + 1)
        starts = [gap + i * (width + gap) for i in range(count)]
    # seen from outside, the wall's left end is: south -> west (u0), north -> east (u1),
    # east -> south (u0), west -> north (u1)
    flip = side in ("north", "west")
    out = []
    for s in starts:
        a, b = (u1 - s - width, u1 - s) if flip else (u0 + s, u0 + s + width)
        z0, z1 = v0 + sill, v0 + sill + height
        if a < u0 - EPS or b > u1 + EPS or z0 < v0 - EPS or z1 > v1 + EPS or width <= 0 or height <= 0:
            raise ModelError(f"A {width:g} x {height:g} m window at sill {sill:g} m does not fit in the "
                             f"{length:g} x {v1 - v0:g} m {side} wall of '{box.id}'")
        out.append((side, _corners(axis, c, (a, b, z0, z1)), width * height))
    return out


def strip_template(m: Model) -> dict:
    """Keep the project, site, defaults, result list and element types of a template; remove its
    rooms, geometry, constructions, windows and systems. Returns a prototype of each object type
    (for the field layout)."""
    protos = {}
    for e in m.objects():
        if e.tag not in protos:
            protos[e.tag] = copy.deepcopy(e)
    for tag in ("BUILDING",):
        if not m.objects(tag):
            raise ModelError(f"The template has no {tag}")
    b = m.objects("BUILDING")[0]
    for f in ("composed_of", "has_thermal_zones"):
        if b.find(f) is not None:
            b.find(f).text = ""
    keep, todo = set(), [e.get("rid") for e in m.objects() if e.tag in KEEP_ROOTS]
    while todo:
        r = todo.pop()
        if r in keep or m.by_rid(r) is None:
            continue
        keep.add(r)
        e = m.by_rid(r)
        if e.tag in REBUILT and e.tag != "BUILDING":
            continue
        for f in e:
            for t in (f.text or "").split():
                if t.startswith("#") and t not in keep:
                    todo.append(t)
    for e in m.objects():
        if e.get("rid") not in keep and e.tag not in ("DIS2",):
            m._remove_element(e)
    # the result list named the template's zones and constructions
    for p in m.objects("PARAMS"):
        if p.find("param") is not None:
            p.find("param").text = "''"
    return protos


def element_for(m: Model, db, role: str, sfb: str | None, defaults: dict) -> str:
    """rid of the CONSTRUCTION_ELEMENT / COMPLETION_ELEMENT to use for a role."""
    tag = "COMPLETION_ELEMENT" if role == "window" else "CONSTRUCTION_ELEMENT"
    if sfb:
        el = next((e for e in m.objects(tag) if sfb in (field_text(e, "sfb"), field_text(e, "id"), field_text(e, "name"))),
                  None)
        if el is not None:
            return el.get("rid")
        if db is None:
            raise ModelError(f"'{sfb}' is not in the template and its database could not be read")
        if sfb not in db.elements:
            raise ModelError(f"No {('window type' if role == 'window' else 'build-up')} '{sfb}' in the template "
                             f"or in {db.path.name}")
        proto = next((e for e in m.objects(tag)), None)
        if proto is None:
            raise ModelError(f"The template has no {tag} to copy")
        el = m.copy_object(proto.get("rid"))
        e = db.elements[sfb]
        vals = {"id": f"{sfb} - {e.get('name') or ''}", "name": e.get("name") or "", "sfb": sfb,
                "unit": e.get("unit") or "", "lifetime": f"{e.get('lifetime') or 0:g}", "composed_of": ""}
        if role == "window":
            vals.update(thickness="0", resistance="1")
        else:
            d = db.element(sfb)
            if not d["opaque"] or not d["complete"]:
                raise ModelError(f"'{sfb} {d['name']}' is not a complete opaque build-up")
            vals.update(thickness=f"{d['thickness']:.6g}", resistance=f"{d['resistance']:.6g}")
        for k, v in vals.items():
            if el.find(k) is not None:
                el.find(k).text = v
        return el.get("rid")
    default_field = {"external_wall": "ext_construction", "internal_wall": "int_construction",
                     "roof": "roof", "ground_floor": "ext_floor", "internal_floor": "int_floor",
                     "window": "ext_completion"}[role]
    fallback = {"roof": ["int_floor", "ext_construction"], "ground_floor": ["int_floor", "ext_construction"],
                "internal_floor": ["ext_construction"], "internal_wall": ["ext_construction"]}.get(role, [])
    for f in [default_field, *fallback]:
        r = defaults.get(f)
        if r and r != NULL and m.by_rid(r) is not None and m.by_rid(r).tag == tag:
            return r
    el = next(iter(m.objects(tag)), None)
    if el is None:
        raise ModelError(f"The template has no {tag}; give constructions={{'{role}': '<sfb>'}}")
    return el.get("rid")


def build(m: Model, rooms: list[dict], windows: list[dict] | None = None, constructions: dict | None = None,
          neighbour_depth: float = 1.0, db=None, adiabatic_as: str = "self") -> dict:
    """Replace the template's building with box rooms. Returns a summary. Adiabatic sides face
    their own zone (adiabatic_as="self") or get a neighbour room behind them ("neighbour")."""
    from bsim_mcp.adapter import windows as W

    constructions = {k: v for k, v in (constructions or {}).items() if v}
    bad = set(constructions) - set(ROLES)
    if bad:
        raise ModelError(f"Unknown construction role(s) {sorted(bad)}; use {', '.join(ROLES)}")
    boxes = plan(rooms, neighbour_depth, adiabatic_as)
    faces = _faces(boxes)
    for f in faces:
        if len(f["boxes"]) == 2:
            for (b, s), (o, _) in (f["boxes"], f["boxes"][::-1]):
                if s in b.adiabatic and o.zone is not None:
                    raise ModelError(f"The {s} side of '{b.id}' is adiabatic but '{o.id}' is behind it; "
                                     "a side shared with another room is an internal wall or floor already")
    by_id = {b.id: b for b in boxes}
    wins = []
    for w in windows or []:
        b = by_id.get(str(w.get("room")))
        if b is None or b.zone is None:
            raise ModelError(f"Window for unknown room {w.get('room')!r}")
        for side, pts, area in window_rects(b, w):
            if side in b.adiabatic:
                raise ModelError(f"The {side} wall of '{b.id}' is adiabatic; windows go in outside walls")
            wins.append({"box": b, "side": side, "pts": pts, "area": area, "spec": w})
    _check_window_overlaps(wins)

    protos = strip_template(m)
    for tag in ("ROOM", "CELL", "FACE", "FACE_SIDE", "EDGE", "VERTEX", "VECTOR3D", "CONSTRUCTION", "FINISH",
                "THERMAL_ZONE"):
        if tag not in protos:
            raise ModelError(f"The template has no {tag}; use a BSim model with at least one room as template")
    if wins and "WINDOOR" not in protos:
        raise ModelError("The template has no window (WINDOOR) to copy the field layout from")
    defaults = {}
    for d in m.objects("DEFAULTS"):
        defaults = {f.tag: (f.text or "").strip() for f in d}
    wr = Writer(m, protos)
    building = m.objects("BUILDING")[0]

    # zones and rooms
    zones, cells, room_els = {}, {}, []
    for b in boxes:
        if b.zone and b.zone not in zones:
            zones[b.zone] = wr.new("THERMAL_ZONE", {"id": b.zone, "composed_of": "", "has_service": ""})
    for b in boxes:
        vol = (b.hi[0] - b.lo[0]) * (b.hi[1] - b.lo[1]) * (b.hi[2] - b.lo[2])
        cell = wr.new("CELL", {"volume": f"{-vol:.6g}", "bounded_by": ""}, "Cell")
        cells[b.id] = cell
        like = zones[b.zone] if b.zone else zones[b.like]
        room_id = f"{b.id}_room" if b.zone == b.id else b.id  # the zone keeps the name results use
        fields = {"id": room_id, "represented_by_cell": cell.get("rid"), "has_inner_shell": NULL,
                  "behave_like": like.get("rid"), "has_temp": NULL,
                  "has_type": ".HEATED." if b.zone else ".UNKNOWN_TYPE."}
        for k in ("ref_x", "ref_y", "ref_z"):
            fields[k] = "0"
        fields = {k: v for k, v in fields.items() if protos["ROOM"].find(k) is not None}
        room = wr.new("ROOM", fields)
        room_els.append(room)
        if b.zone:
            z = zones[b.zone]
            z.find("composed_of").text = " ".join([*(z.find("composed_of").text or "").split(), room.get("rid")])
    building.find("composed_of").text = " ".join(r.get("rid") for r in room_els)
    building.find("has_thermal_zones").text = " ".join(z.get("rid") for z in zones.values())

    # faces with their sides, constructions and finishes
    el_cache: dict[str, str] = {}

    def element(role):
        if role not in el_cache:
            el_cache[role] = element_for(m, db, role, constructions.get(role), defaults)
        return el_cache[role]

    host_of, offsets = {}, {}
    summary_faces = []
    for f in faces:
        pts = _corners(f["axis"], f["c"], f["rect"])
        edges = wr.face(pts)
        u0, u1, v0, v1 = f["rect"]
        area, rnd = (u1 - u0) * (v1 - v0), 2 * ((u1 - u0) + (v1 - v0))
        face = wr.new("FACE", {"area": f"{area:.6g}", "round": f"{rnd:.6g}", "has_edge": " ".join(edges),
                               "has_face_side": ""}, "Face")
        sides, finishes = [], []
        for b, s in f["boxes"]:
            side = wr.new("FACE_SIDE", {"locked": "0", "has_normal": wr.vector(_inward(s)),
                                        "faces_cell": cells[b.id].get("rid"), "has_face": face.get("rid")}, "FaceSide")
            c = cells[b.id].find("bounded_by")
            c.text = " ".join([*(c.text or "").split(), side.get("rid")])
            sides.append((side, s))
        facing = zones[f["boxes"][0][0].zone] if _self_facing(f) else None
        if len(sides) == 1:
            out = wr.new("FACE_SIDE", {"locked": "0", "has_normal": NULL, "faces_cell": NULL,
                                       "has_face": face.get("rid")}, "FaceSide")
            sides.append((out, None))
        face.find("has_face_side").text = " ".join(s.get("rid") for s, _ in sides)
        role = _role(f)
        of_type = element(role)
        names = [f"{b.id}_{s}" for b, s in f["boxes"]]
        cons = wr.new("CONSTRUCTION", {"id": names[0] if len(names) == 1 else f"{names[0]}__{f['boxes'][1][0].id}",
                                       "represented_by": face.get("rid"), "of_type": of_type,
                                       "includes_segments": "", "has_finish": "", "exposure": "0",
                                       "displacement": "0", "hz0": "0"})
        for s, sname in sides:
            fin = wr.new("FINISH", {"r": "0", "z": "0", "rc": "0", "filtration": "0", "represented_by": s.get("rid"),
                                    "made_of": NULL,
                                    "facing": facing.get("rid") if facing is not None and sname is None else NULL},
                         "Finish")
            finishes.append(fin.get("rid"))
        cons.find("has_finish").text = " ".join(finishes)
        te = m.by_rid(of_type)
        R = float(field_text(te, "resistance") or 0)
        u = 1.0 / (R + sum(_surface_r(sn, f["boxes"][0][1] if facing is not None else None) for _, sn in sides))
        for x in cons:
            if x.tag == "u_value":
                x.text = f"{u:.6g}"
            if x.tag == "thickness":
                x.text = field_text(te, "thickness") or "0"
        thick = float(field_text(te, "thickness") or 0)
        if db is not None and field_text(te, "sfb") in db.elements:
            try:
                thick = db.element(field_text(te, "sfb"))["thickness"]
            except Exception:  # noqa: BLE001 - keep the stored thickness
                pass
        for b, s in f["boxes"]:
            host_of[(b.id, s)] = (cons, face, sides)
            # Room::CalcInnerShell: the full thickness towards outside, half towards another room
            offsets[(b.id, s)] = thick if len(f["boxes"]) == 1 and facing is None else thick / 2
        summary_faces.append({"construction": field_text(cons, "id"), "role": role, "area": round(area, 3),
                              "type": field_text(te, "name") or field_text(te, "id"),
                              **({"facing": field_text(facing, "id")} if facing is not None else {})})

    # windows
    win_out = []
    counter: dict[str, int] = {}
    for w in wins:
        b, s = w["box"], w["side"]
        cons, host_face, host_sides = host_of[(b.id, s)]
        if len(host_sides) == 2 and host_sides[1][1] is not None:
            raise ModelError(f"The {s} wall of '{b.id}' is not an outside wall; windows go in outside walls")
        counter[b.id] = counter.get(b.id, 0) + 1
        wid = w["spec"].get("id") or f"{b.id}_win{counter[b.id]}"
        edges = wr.face(w["pts"], share_edges=False)
        face = wr.new("FACE", {"area": f"{w['area']:.6g}", "round": "0", "has_edge": " ".join(edges),
                               "has_face_side": ""}, "Face")
        sides = []
        for hs, sname in host_sides:  # same order and cells as the wall's sides
            fs = wr.new("FACE_SIDE", {"locked": "0", "has_normal": wr.vector(_inward(sname)) if sname else NULL,
                                      "faces_cell": field_text(hs, "faces_cell"), "has_face": face.get("rid")},
                        "FaceSide")
            sides.append(fs)
        face.find("has_face_side").text = " ".join(x.get("rid") for x in sides)
        fins = [wr.new("FINISH", {"r": "0", "z": "0", "rc": "0", "filtration": "0", "represented_by": x.get("rid"),
                                  "made_of": NULL, "facing": NULL}, "Finish").get("rid") for x in sides]
        ov = w["spec"].get("overhang")
        ov_rid = NULL
        if ov:
            if "RELATIVE_POSITION" not in protos:
                raise ModelError("The template has no RELATIVE_POSITION (overhang) to copy")
            ov_rid = wr.new("RELATIVE_POSITION", {"depth": f"{float(ov['depth']):g}",
                                                  "distance": f"{float(ov.get('distance', 0)):g}"}).get("rid")
        wtype = element_for(m, db, "window", w["spec"].get("type") or constructions.get("window"), defaults)
        fields = {"id": wid, "represented_by": face.get("rid"), "of_type": wtype, "has_finish": " ".join(fins),
                  "includes_segments": "", "has_service": "", "overhang": ov_rid, "left_sidefin": NULL,
                  "right_sidefin": NULL, "frame_area": "0", "panel_area": "0", "round": "0", "offset": "0",
                  "exposure": "0", "displacement": "0", "hz0": "0", "thickness": "0"}
        fields = {k: v for k, v in fields.items() if protos["WINDOOR"].find(k) is not None}
        win = wr.new("WINDOOR", fields)
        cons.find("includes_segments").text = " ".join([*(cons.find("includes_segments").text or "").split(),
                                                       win.get("rid")])
        u = None
        if db is not None and db.glazing_readable:
            t = m.by_rid(wtype)
            try:
                u = W.window_u(m, win, W.window_type(db, field_text(t, "sfb")))["u"]
            except Exception:  # noqa: BLE001 - BSim computes U when simulating anyway
                u = None
        for x in win:
            if x.tag == "u_value":
                x.text = f"{u:.6g}" if u is not None else "1"
        win_out.append({"window": wid, "room": b.id, "wall": s, "area": round(w["area"], 3),
                        "type": field_text(m.by_rid(wtype), "name"), "u": None if u is None else round(u, 3),
                        **({"overhang": ov} if ov else {})})

    rooms_out = []
    for b in boxes:
        dx, dy, dz = (b.hi[i] - b.lo[i] for i in range(3))
        nx = dx - offsets[(b.id, "west")] - offsets[(b.id, "east")]
        ny = dy - offsets[(b.id, "south")] - offsets[(b.id, "north")]
        nz = dz - offsets[(b.id, "floor")] - offsets[(b.id, "ceiling")]
        rooms_out.append({"room": f"{b.id}_room" if b.zone == b.id else b.id, "zone": b.zone,
                          **({"behaves_like": b.like} if b.like else {}),
                          "origin": list(b.lo), "size": [dx, dy, dz], "gross_floor_area": round(dx * dy, 3),
                          "gross_volume": round(dx * dy * dz, 3),
                          "net_size": [round(nx, 4), round(ny, 4), round(nz, 4)],
                          "net_floor_area": round(nx * ny, 3), "net_volume": round(nx * ny * nz, 3)})
    return {"zones": list(zones), "rooms": rooms_out, "faces": summary_faces, "windows": win_out}


def _check_window_overlaps(wins: list[dict]) -> None:
    for i, a in enumerate(wins):
        for b in wins[i + 1:]:
            if a["box"] is not b["box"] or a["side"] != b["side"]:
                continue
            lo_a = [min(p[k] for p in a["pts"]) for k in range(3)]
            hi_a = [max(p[k] for p in a["pts"]) for k in range(3)]
            lo_b = [min(p[k] for p in b["pts"]) for k in range(3)]
            hi_b = [max(p[k] for p in b["pts"]) for k in range(3)]
            inside = [k for k in range(3) if hi_a[k] - lo_a[k] > EPS]
            if all(min(hi_a[k], hi_b[k]) - max(lo_a[k], lo_b[k]) > EPS for k in inside):
                raise ModelError(f"Two windows overlap in the {a['side']} wall of '{a['box'].id}'")
