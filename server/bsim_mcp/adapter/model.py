"""BSim model adapter: reading and changing the STEP-XML model format.

See docs/xml-structure.md. Key facts this module relies on:
- flat <DIS2> root; every object is a direct child with a unique rid="#n";
- fields are child elements; references are "#n" (lists space-separated), "$" is null;
- <id> is a name, NOT unique; rid is the key;
- ISO-8859-1, CRLF, empty fields written as <x></x>; all of this is preserved on save.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

REF_LIST = re.compile(r"^#\d+(\s+#\d+)*$")
NULL = "$"
ENUM = re.compile(r"^\.[A-Z0-9_]+\.$")
NUMBER = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")


def value_kind(text: str) -> str:
    s = (text or "").strip()
    if s == NULL or REF_LIST.match(s):
        return "ref"
    if ENUM.match(s):
        return "enum"
    if NUMBER.match(s):
        return "number"
    return "text" if s else "empty"

# Fields BSim computes itself; writing them changes nothing (or is overwritten on import).
READ_ONLY_FIELDS = {
    "u_value": "u_value is computed from the construction's build-up in the database and cannot be set; "
    "change of_type to another CONSTRUCTION_ELEMENT/COMPLETION_ELEMENT or change the database instead",
}

# All system types BSim knows (DISMDL/SYST.cpp SysTypeList).
SYSTEM_TYPES = {
    ".EQUIP_SYS.": "equipment",
    ".PEOP_SYS.": "people",
    ".LIGHT_SYS.": "lighting",
    ".MIX_SYS.": "mixing",
    ".HEAT_SYS.": "heating",
    ".COOL_SYS.": "cooling",
    ".VENTING_SYS.": "venting",
    ".INFILT_SYS.": "infiltration",
    ".VENTILATION_SYS.": "ventilation",
    ".MOISTURE_SYS.": "moisture load",
    ".SHUTTER_SYS.": "shutter",
    ".SHADING_SYS.": "shading",
    ".WINREG_SYS.": "window opening",
    ".FLOORHT_SYS.": "floor heating/cooling",
    ".HEAT_PUMP_SYS.": "heat pump",
}

# Fields shown as text even when they look like numbers.
GEOMETRY = {"VERTEX", "EDGE", "FACE", "FACE_SIDE", "CELL", "RELATIVE_POSITION"}

# Per object type, which fields are references and whether each is a list or a single reference.
# Extracted from BSim's own class declarations (DISMDL/*.h: 'STEPaggr *' = list, 'Class *' or
# 'STEPselect' = single), see docs/xml-structure.md "Referencefelter".
REF_FIELDS: dict[str, dict[str, str]] = json.loads(
    (Path(__file__).with_name("ref_fields.json")).read_text(encoding="utf-8"))

# Objects that hold the model together; copying or removing them is refused.
STRUCTURAL = GEOMETRY | {"DIS2", "DIS_PROJECT", "BUILDING", "SITE", "THERMAL_ZONE", "ROOM", "PARAM_LIST",
                         "CONSTRUCTION", "WINDOOR"}

TEXT_FIELDS = {"id", "name", "sfb", "description", "hour", "day", "week", "month"}
_NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][-+]?\d+)?$")


def as_value(name: str, text: str):
    """Field text as a JSON value: numbers become int/float, everything else stays text."""
    if name in TEXT_FIELDS or not _NUMBER.match(text):
        return text
    return int(text) if re.fullmatch(r"-?\d+", text) else float(text)


OPTION_BITS = [
    (1, "Optimized Simulation"),
    (2, "XSun Distribution"),
    (4, "Moisture Transport"),
    (8, "Longwave Rad. to Sky"),
    (16, "Longwave Radiation"),
    (32, "Latent Heat"),
    (512, "Glazing Temp"),
    (1024, "NatVent"),
    (2048, "Thermal Bridge"),
    (4096, "Auto FaceSide"),
    (8192, "Multizone Model"),
    (16384, "Reg. System Time Step"),
]
SOLAR_MODELS = {0: "Petersen", 1: "Muneer", 2: "Lund", 3: "Perez"}


def decode_options(mask: int | None) -> dict:
    """DIS_PROJECT/options -> enabled calculation options (docs/xml-structure.md)."""
    if mask is None:
        return {}
    solar = (mask >> 6) & 7
    return {
        "mask": mask,
        "enabled": [name for bit, name in OPTION_BITS if mask & bit],
        "solar_model": SOLAR_MODELS.get(solar, f"model {solar}"),
    }


class ModelError(Exception):
    """A model could not be read, queried or changed as asked."""


@dataclass
class RoomInfo:
    rid: str
    id: str
    floor_area: float
    volume: float


@dataclass
class ZoneInfo:
    """A thermal zone. `rooms` are the rooms the zone consists of (composed_of).
    `adjacent_rooms` are other rooms whose temperature follows this zone (ROOM/behave_like):
    BSim treats them as virtual zones (boundary conditions), not as part of the zone."""
    rid: str
    id: str
    rooms: list[RoomInfo] = field(default_factory=list)
    systems: list[dict] = field(default_factory=list)
    adjacent_rooms: list[RoomInfo] = field(default_factory=list)

    @property
    def floor_area(self) -> float:
        return sum(r.floor_area for r in self.rooms)

    @property
    def volume(self) -> float:
        return sum(r.volume for r in self.rooms)


class Model:
    """A loaded BSim model. Changes are made in memory and only ever saved to a new file."""

    def __init__(self, path: Path, raw: bytes):
        self.path = Path(path)
        self._raw = raw
        nl = raw.find(b"\n")
        self._crlf = nl > 0 and raw[nl - 1 : nl] == b"\r"
        self._declaration = raw[: nl + 1].rstrip(b"\r\n") if raw.startswith(b"<?xml") else None
        self._expand_empty = b"/>" not in raw
        parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, huge_tree=True)
        try:
            self.tree = etree.fromstring(raw, parser).getroottree()
        except etree.XMLSyntaxError as e:
            if raw.lstrip().startswith(b"ISO-10303-21"):
                raise ModelError(f"{path} is in BSim's STEP text format (.dis), which is not supported; "
                                 "save the model from BSim as .xml, .disxml or .bsimxml") from e
            raise ModelError(f"{path}: not readable as XML: {e}") from e
        self.root = self.tree.getroot()
        if self.root.tag != "DIS2":
            raise ModelError(f"{path}: root element is <{self.root.tag}>, expected <DIS2> (a BSim model)")
        self.encoding = self.tree.docinfo.encoding or "ISO-8859-1"
        self._by_rid = {e.get("rid"): e for e in self.root if isinstance(e.tag, str) and e.get("rid")}

    @classmethod
    def load(cls, path: str | Path) -> "Model":
        path = Path(path)
        if not path.is_file():
            raise ModelError(f"Model file not found: {path}")
        return cls(path, path.read_bytes())

    # ---- generic access -------------------------------------------------

    def objects(self, tag: str | None = None) -> list[etree._Element]:
        return [e for e in self.root if isinstance(e.tag, str) and (tag is None or e.tag == tag)]

    def by_rid(self, rid: str) -> etree._Element | None:
        rid = rid if rid.startswith("#") else f"#{rid}"
        return self._by_rid.get(rid)

    def by_id(self, ident: str) -> list[etree._Element]:
        return [e for e in self.objects() if field_text(e, "id") == ident]

    def refs(self, el: etree._Element, name: str) -> list[etree._Element]:
        return [self._by_rid[r] for r in field_text(el, name).split() if r in self._by_rid]

    def xpath(self, expr: str):
        try:
            return self.tree.xpath(expr)
        except etree.XPathError as e:
            raise ModelError(f"Invalid XPath '{expr}': {e}") from e

    def label(self, el) -> str:
        """Short human-readable reference: '#9 THERMAL_ZONE ThermalZone246'."""
        ident = field_text(el, "id")
        return f"{el.get('rid')} {el.tag}" + (f" {ident}" if ident else "")

    def element_dict(self, el) -> dict:
        """An object with its fields; references are shown with the type and id they point at."""
        fields: dict[str, object] = {}
        for f in el:
            if not isinstance(f.tag, str):
                continue
            v = (f.text or "").strip()
            if f.tag in fields:  # duplicate field (u_value): keep one, values are identical
                continue
            if REF_LIST.match(v):
                shown = [self.label(self._by_rid[r]) if r in self._by_rid else f"{r} (missing)" for r in v.split()]
                fields[f.tag] = shown if len(shown) > 1 else shown[0]
            else:
                fields[f.tag] = as_value(f.tag, v)
        return {"rid": el.get("rid"), "type": el.tag, "id": field_text(el, "id"), "fields": fields}

    def query(self, expr: str, limit: int = 50) -> dict:
        """Run an XPath and return JSON-friendly results, at most `limit` of them."""
        r = self.xpath(expr)
        if not isinstance(r, list):
            return {"count": 1, "truncated": False, "results": [r]}
        out = []
        for item in r[:limit]:
            if isinstance(item, etree._Element):
                if not isinstance(item.tag, str):
                    out.append(str(item))
                elif item.getparent() is self.root:
                    out.append(self.element_dict(item))
                elif item.getparent() is not None and item.getparent().getparent() is self.root:
                    obj = item.getparent()
                    out.append({"object": self.label(obj), "field": item.tag,
                                "value": as_value(item.tag, (item.text or "").strip())})
                else:
                    out.append({"element": item.tag, "text": (item.text or "").strip()})
            else:
                # text()/attribute results are lxml "smart strings" that know their element
                text = str(item)
                parent = item.getparent() if hasattr(item, "getparent") else None
                obj = None
                if parent is not None:
                    obj = parent if parent.getparent() is self.root else parent.getparent()
                if obj is not None and obj.getparent() is self.root and isinstance(obj.tag, str):
                    name = parent.tag if parent is not obj else ""
                    out.append({"object": self.label(obj), "value": as_value(name, text)})
                else:
                    out.append(text)
        return {"count": len(r), "truncated": len(r) > limit, "results": out}

    # ---- domain views -----------------------------------------------------

    def project(self) -> dict:
        p = next(iter(self.objects("DIS_PROJECT")), None)
        if p is None:
            return {}
        opts = field_text(p, "options")
        return {
            "database": field_text(p, "database"),
            "tstep_per_hour": _num(field_text(p, "tstep")),
            "options": int(opts) if opts.isdigit() else None,
            "start": field_text(p, "start_time"),
            "end": field_text(p, "end_time"),
        }

    def find(self, key: str) -> list[etree._Element]:
        """Look an object up by rid ('#9' or '9') or, failing that, by its <id> name (may be several)."""
        key = key.strip()
        if re.fullmatch(r"#?\d+", key):
            el = self.by_rid(key)
            if el is not None:
                return [el]
        return self.by_id(key)

    def object_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for e in self.objects():
            counts[e.tag] = counts.get(e.tag, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    def weather_file(self) -> str:
        site = next(iter(self.objects("SITE")), None)
        return field_text(site, "weather_file") if site is not None else ""

    def outdoor_co2(self) -> float:
        """Outdoor CO2 in ppm: SITE/co2, or BSim's default 400 when it is 0 or missing
        (Site::Co2Cons, DISMDL/SIT2.h:153; std_co2 = 400, SIT2.cpp:589). Models from BSim 7.16
        carry 350, and the value is kept when such a model is saved in a newer version."""
        site = next(iter(self.objects("SITE")), None)
        v = _num(field_text(site, "co2")) if site is not None else None
        return v if v and v > 0 else 400.0

    def location(self) -> dict:
        loc = next(iter(self.objects("LOCATION")), None)
        if loc is None:
            return {}
        return {k: as_value(k, field_text(loc, k)) for k in ("id", "latitude", "longitude")}

    def zones(self) -> list[ZoneInfo]:
        """Thermal zones: their rooms (composed_of), systems, and adjacent rooms that behave like them."""
        out = []
        rooms = self.objects("ROOM")
        for z in self.objects("THERMAL_ZONE"):
            rid = z.get("rid")
            info = ZoneInfo(rid=rid, id=field_text(z, "id"))
            info.rooms = [self._room_info(r) for r in self.refs(z, "composed_of")]
            members = {r.rid for r in info.rooms}
            info.adjacent_rooms = [self._room_info(r) for r in rooms
                                   if field_text(r, "behave_like") == rid and r.get("rid") not in members]
            info.systems = [self._system_info(s) for s in self.refs(z, "has_service")]
            out.append(info)
        return out

    def _room_context(self) -> dict[str, tuple[str, str]]:
        """cell rid -> (room id, what the room is: 'zone <id>', 'behaves like <id>' or 'room without zone')."""
        zone_of_room = {}
        for z in self.objects("THERMAL_ZONE"):
            for r in self.refs(z, "composed_of"):
                zone_of_room[r.get("rid")] = f"zone {field_text(z, 'id')}"
        ctx = {}
        for r in self.objects("ROOM"):
            what = zone_of_room.get(r.get("rid"))
            if what is None:
                like = self.refs(r, "behave_like")
                what = f"behaves like {field_text(like[0], 'id')}" if like else "room without zone"
            for c in self.refs(r, "represented_by_cell") + self.refs(r, "has_inner_shell"):
                ctx[c.get("rid")] = (field_text(r, "id"), what)
        return ctx

    def _face_z(self, face) -> tuple[float, float] | None:
        zs = [
            _num(field_text(g, "z"))
            for edge in self.refs(face, "has_edge")
            for v in self.refs(edge, "has_vertex")
            for g in self.refs(v, "has_geometry")
        ]
        zs = [z for z in zs if z is not None]
        return (min(zs), max(zs)) if zs else None

    def boundary(self, construction, ctx=None, room_z=None) -> str:
        """Where a construction or window sits, from the rooms on its two sides.

        One side without a room is the building envelope: 'external wall', 'roof (to outside)'
        or 'floor (to outside/ground)' by orientation. Both sides in rooms: 'between zones',
        'within zone', or 'to adjacent room (...)' when one side is a room outside any zone.
        """
        ctx = ctx if ctx is not None else self._room_context()
        face = self.refs(construction, "represented_by")
        if not face:
            return "unknown"
        sides = [field_text(s, "faces_cell") for s in self.refs(face[0], "has_face_side")]
        rooms = [ctx.get(c) for c in sides if c and c != NULL]
        rooms = [r for r in rooms if r]
        if len(rooms) >= 2:
            a, b = rooms[0][1], rooms[1][1]
            if a.startswith("zone ") and b.startswith("zone "):
                return "within zone" if a == b else "between zones"
            other = a if not a.startswith("zone ") else b
            return f"to adjacent room ({other})"
        # The outside side's finish faces a zone (BSim: finish "Facing"): heat goes to that zone,
        # not outside (SIMBUILD.CPP:866-873); a side facing its own zone is adiabatic.
        free = [s.get("rid") for s in self.refs(face[0], "has_face_side")
                if field_text(s, "faces_cell") in ("", NULL)]
        for fin in self.refs(construction, "has_finish"):
            if field_text(fin, "represented_by") in free:
                z = self.refs(fin, "facing")
                if z:
                    return f"facing zone ({field_text(z[0], 'id')})"
        # Building envelope. Envelope of a room outside any zone is marked: it does not bound a zone.
        suffix = "" if not rooms or rooms[0][1].startswith("zone ") else f" of adjacent room ({rooms[0][1]})"
        zr = self._face_z(face[0])
        if zr is None or zr[1] - zr[0] > 1e-6:
            return "external wall" + suffix
        if room_z is not None and rooms:
            lo, hi = room_z.get(rooms[0][0], (None, None))
            if lo is not None and abs(zr[0] - lo) < 1e-6:
                return "floor (to outside/ground)" + suffix
            if hi is not None and abs(zr[0] - hi) < 1e-6:
                return "roof (to outside)" + suffix
        return "horizontal (to outside)" + suffix

    def _room_z(self) -> dict[str, tuple[float, float]]:
        """room id -> (lowest z, highest z) of its outer cell."""
        out = {}
        for r in self.objects("ROOM"):
            cells = self.refs(r, "represented_by_cell")
            zs = []
            for c in cells:
                for side in self.refs(c, "bounded_by"):
                    for face in self.refs(side, "has_face"):
                        zr = self._face_z(face)
                        if zr:
                            zs += list(zr)
            if zs:
                out[field_text(r, "id")] = (min(zs), max(zs))
        return out

    def _room_info(self, room) -> RoomInfo:
        inner = self.refs(room, "has_inner_shell")
        cell = inner[0] if inner else None
        area = self._floor_area(cell) if cell is not None else 0.0
        vol = abs(_num(field_text(cell, "volume")) or 0.0) if cell is not None else 0.0
        return RoomInfo(rid=room.get("rid"), id=field_text(room, "id"), floor_area=area, volume=vol)

    def _floor_area(self, cell) -> float:
        """Sum of the horizontal faces at the lowest level of a cell (the floor)."""
        faces = []
        for side in self.refs(cell, "bounded_by"):
            for face in self.refs(side, "has_face"):
                zs = [
                    _num(field_text(g, "z"))
                    for edge in self.refs(face, "has_edge")
                    for v in self.refs(edge, "has_vertex")
                    for g in self.refs(v, "has_geometry")
                ]
                if zs:
                    faces.append((face, min(zs), max(zs)))
        if not faces:
            return 0.0
        zmin = min(lo for _, lo, _ in faces)
        return sum(
            _num(field_text(f, "area")) or 0.0
            for f, lo, hi in faces
            if hi - lo < 1e-6 and abs(lo - zmin) < 1e-6
        )

    def _system_info(self, s) -> dict:
        t = field_text(s, "system_type")
        return {
            "rid": s.get("rid"),
            "id": field_text(s, "id"),
            "type": SYSTEM_TYPES.get(t, t),
            "active": field_text(s, "active") == "1",
        }

    def constructions(self) -> list[dict]:
        """Constructions and windows/doors grouped by element type and boundary: count, area, U-values.

        U-values are BSim's own (stored, computed from the database build-up incl. surface
        resistances of the finishes). A construction without element type gets BSim's default 1.0.
        """
        ctx, room_z = self._room_context(), self._room_z()
        groups: dict[tuple, dict] = {}
        for tag, kind in (("CONSTRUCTION", "construction"), ("WINDOOR", "window_door")):
            for c in self.objects(tag):
                types = self.refs(c, "of_type")
                tname = (field_text(types[0], "name") or field_text(types[0], "id")) if types else "(no type)"
                face = self.refs(c, "represented_by")
                area = (_num(field_text(face[0], "area")) or 0.0) if face else 0.0
                where = self.boundary(c, ctx, room_z)
                g = groups.setdefault((kind, tname, where), {
                    "kind": kind, "type": tname, "boundary": where, "count": 0, "area": 0.0,
                    "u_values": set(), "ids": []})
                g["count"] += 1
                g["area"] += area
                u = _num(field_text(c, "u_value"))
                if u is not None:
                    g["u_values"].add(round(u, 3))
                if field_text(c, "id"):
                    g["ids"].append(field_text(c, "id"))
        out = []
        for g in groups.values():
            g["area"] = round(g["area"], 2)
            g["u_values"] = sorted(g["u_values"])
            out.append(g)
        return sorted(out, key=lambda g: (g["kind"], g["boundary"], -g["area"]))

    def params_lists(self) -> list[dict]:
        out = []
        for p in self.objects("PARAMS"):
            raw = field_text(p, "param")
            variables = [v.strip().strip("'") for v in raw.split(";") if v.strip()]
            out.append({"rid": p.get("rid"), "name": field_text(p, "name"), "variables": variables})
        return out

    def selected_params(self, name: str | None = None) -> dict | None:
        """The result list BSimCLI will use: the named one, else the first with a non-empty name."""
        lists = self.params_lists()
        if name:
            return next((p for p in lists if p["name"].lower() == name.lower()), None)
        return next((p for p in lists if p["name"]), None)

    def add_params_list(self, name: str, variables: list[str]) -> dict:
        """Add a result list (PARAMS) and register it in PARAM_LIST/has_params.

        Variables are written as in BSim: 'Top(ThermalZone183)°C';'qHeating(ThermalZone183)kW'.
        """
        if not variables:
            raise ModelError("A result list needs at least one variable")
        if any(p["name"].lower() == name.lower() for p in self.params_lists()):
            raise ModelError(f"A result list named '{name}' already exists")
        plist = next(iter(self.objects("PARAM_LIST")), None)
        if plist is None:
            raise ModelError("The model has no PARAM_LIST to add a result list to")
        rid = f"#{self._next_rid()}"
        el = etree.Element("PARAMS", rid=rid)
        for tag, text in (("id", name), ("name", name),
                          ("param", ";".join(f"'{v}'" for v in variables))):
            etree.SubElement(el, tag).text = text
        self._append_object(el)
        has = plist.find("has_params")
        has.text = " ".join([*(has.text or "").split(), rid])
        return {"rid": rid, "name": name, "variables": list(variables)}

    # ---- copying and removing objects ---------------------------------------

    def referrers(self, rid: str) -> list[tuple[etree._Element, str]]:
        """(object, field) for every field that references rid."""
        out = []
        for e in self.objects():
            for f in e:
                if isinstance(f.tag, str) and REF_LIST.match((f.text or "").strip()) and rid in f.text.split():
                    out.append((e, f.tag))
        return out

    def _ref_kind(self, tag: str, field: str) -> str | None:
        return REF_FIELDS.get(tag, {}).get(field)

    def copy_object(self, rid: str, changes: dict[str, str] | None = None,
                    attach: list[tuple[str, str]] | None = None,
                    deep: list[str] | None = None) -> etree._Element:
        """A copy of one object with a new rid, appended last. References in the copy point at the
        same objects as the original (a shallow copy). changes: new field values for the copy
        (the copy's <id> may be renamed). attach: (rid, field) list-reference fields to append
        the copy to, e.g. ('#9', 'has_service'). deep: reference fields whose objects are copied
        too (one level, the copy points at the new copies), e.g. ['has_component']."""
        src = self.by_rid(rid)
        if src is None:
            raise ModelError(f"No object {rid}")
        if src.tag in STRUCTURAL:
            raise ModelError(f"{src.tag} objects cannot be copied (geometry or model structure)")
        el = copy.deepcopy(src)
        new_rid = f"#{self._next_rid()}"
        el.set("rid", new_rid)
        el.tail = None
        for name, value in (changes or {}).items():
            f = el.find(name)
            if f is None:
                raise ModelError(f"{src.tag} has no field '{name}'")
            value = str(value)
            if name != "id":
                old = f.text or ""
                if REF_LIST.match(old.strip()) or self._ref_kind(src.tag, name):
                    self._check_refs(src.tag, name, value)
                else:
                    self._check_kind(f"{src.tag}/{name}", name, src.tag, old, value)
            f.text = value
        self._append_object(el)
        for name in deep or []:
            f = el.find(name)
            if f is None or not self._ref_kind(src.tag, name):
                raise ModelError(f"{src.tag}/{name} is not a reference field")
            new = []
            for r in (f.text or "").split():
                child = self.by_rid(r)
                if child is not None and child.tag in STRUCTURAL:
                    raise ModelError(f"{child.tag} objects cannot be copied (geometry or model structure)")
                new.append(self.copy_object(r).get("rid") if child is not None else r)
            f.text = " ".join(new) if new else f.text
        for owner_rid, field in attach or []:
            owner = self.by_rid(owner_rid)
            if owner is None:
                raise ModelError(f"No object {owner_rid} to attach to")
            if self._ref_kind(owner.tag, field) != "list":
                raise ModelError(f"{owner.tag}/{field} is not a reference list; use set_value for a single reference")
            f = owner.find(field)
            f.text = " ".join([*(f.text or "").split(), new_rid])
        return el

    def _check_refs(self, tag: str, field: str, value: str) -> None:
        v = value.strip()
        if v in ("", NULL):
            return
        if not REF_LIST.match(v):
            raise ModelError(f"{tag}/{field} is a reference field; give '#n' references or '$'")
        if self._ref_kind(tag, field) == "single" and len(v.split()) > 1:
            raise ModelError(f"{tag}/{field} takes one reference, not a list")
        missing = [r for r in v.split() if r not in self._by_rid]
        if missing:
            raise ModelError(f"Reference(s) {missing} do not exist in the model")

    def remove_object(self, rid: str, cascade: bool = True) -> dict:
        """Remove an object and take it out of every reference list that holds it. Refused when a
        single-reference field points at it (that would leave a dangling reference) or for
        structural objects. cascade: also remove the objects it referenced that nothing else
        references any more (e.g. a system's own schedules and component), recursively.
        Returns {'removed': [...labels], 'detached': [(owner label, field)]}."""
        el = self.by_rid(rid)
        if el is None:
            raise ModelError(f"No object {rid}")
        if el.tag in STRUCTURAL:
            raise ModelError(f"{el.tag} objects cannot be removed (geometry or model structure)")
        removed, detached = [], []
        todo = [el]
        while todo:
            e = todo.pop(0)
            r = e.get("rid")
            holders = self.referrers(r)
            single = [(o, f) for o, f in holders if self._ref_kind(o.tag, f) != "list"]
            if single:
                if e is el:
                    raise ModelError(f"{self.label(e)} is referenced by " + ", ".join(
                        f"{self.label(o)}/{f}" for o, f in single[:5]) + " (a single reference); change that first")
                continue  # a child still in use by a single reference: keep it
            if e is not el and holders:
                continue  # a child still referenced from elsewhere: keep it
            children = [] if not cascade else [
                c for f in e if isinstance(f.tag, str) and REF_LIST.match((f.text or "").strip())
                for c in self.refs(e, f.tag)]
            for o, f in holders:
                fl = o.find(f)
                fl.text = " ".join(x for x in fl.text.split() if x != r)
                detached.append((self.label(o), f))
            removed.append(self.label(e))
            self._remove_element(e)
            for c in children:
                if c.tag not in STRUCTURAL and c.get("rid") in self._by_rid and c not in todo:
                    todo.append(c)
        return {"removed": removed, "detached": detached}

    def _remove_element(self, el) -> None:
        prev = el.getprevious()
        if prev is not None:
            prev.tail = el.tail
        self.root.remove(el)
        self._by_rid.pop(el.get("rid"), None)

    def _next_rid(self) -> int:
        return max((int(r[1:]) for r in self._by_rid if r[1:].isdigit()), default=0) + 1

    def _append_object(self, el) -> None:
        """Append an object after the last one, with the same line layout as BSim writes."""
        objs = self.objects()
        last = objs[-1]
        prev_tail = objs[-2].tail if len(objs) > 1 else "\n\t"
        el.tail = last.tail
        last.tail = prev_tail
        last.addnext(el)
        self._by_rid[el.get("rid")] = el

    # ---- validation -------------------------------------------------------

    def dangling_references(self) -> list[dict]:
        """Every reference that points at a rid that does not exist."""
        bad = []
        for e in self.objects():
            for f in e:
                if not isinstance(f.tag, str):
                    continue
                v = (f.text or "").strip()
                if REF_LIST.match(v):
                    for r in v.split():
                        if r not in self._by_rid:
                            bad.append({"object": e.get("rid"), "type": e.tag, "field": f.tag, "ref": r})
        return bad

    # ---- changes ----------------------------------------------------------

    def set_value(self, expr: str, value: str) -> list[dict]:
        """Set the text of every field element the XPath selects. Returns old/new per change.

        Only field elements (direct children of an object) can be set; read-only
        fields and reference fields that would end up dangling are refused.
        """
        hits = self.xpath(expr)
        if not isinstance(hits, list) or not hits:
            raise ModelError(f"XPath '{expr}' selects nothing")
        targets = []
        for h in hits:
            if not isinstance(h, etree._Element) or not isinstance(h.tag, str):
                raise ModelError(f"XPath '{expr}' must select field elements (e.g. /DIS2/HEATING_CTRL/set_point), not text or attributes")
            obj = h.getparent()
            if obj is None or obj.getparent() is not self.root:
                raise ModelError(f"<{h.tag}> is not a field of a model object; select a field such as /DIS2/TYPE/field")
            if h.tag in READ_ONLY_FIELDS:
                raise ModelError(READ_ONLY_FIELDS[h.tag])
            if h.tag == "id":
                raise ModelError("Renaming objects (<id>) is not supported: result columns and references to names depend on it")
            targets.append(h)
        new = str(value)
        if REF_LIST.match(new.strip()):
            missing = [r for r in new.split() if r not in self._by_rid]
            if missing:
                raise ModelError(f"Reference(s) {missing} do not exist in the model")
        changes = []
        for h in targets:
            old = h.text or ""
            where = f"{h.getparent().tag}/{h.tag}"
            if REF_LIST.match(old.strip()) and not (REF_LIST.match(new.strip()) or new.strip() == NULL):
                raise ModelError(f"{where} is a reference field; the new value must be '#n' references or '$'")
            self._check_kind(where, h.tag, h.getparent().tag, old, new)
            changes.append({"rid": h.getparent().get("rid"), "object": h.getparent().tag,
                            "field": h.tag, "old": old, "new": new})
        for h in targets:
            h.text = new
        return changes

    def _check_kind(self, where: str, tag: str, otype: str, old: str, new: str) -> None:
        """A number stays a number, an enum stays one of the enum values seen for that field."""
        ko, kn = value_kind(old), value_kind(new)
        if ko == "number" and kn != "number":
            hint = " (use a decimal point, not a comma)" if re.fullmatch(r"[-+]?\d+,\d+", new.strip()) else ""
            raise ModelError(f"{where} is a number; '{new}' is not{hint}")
        if ko == "enum":
            seen = {(f.text or "").strip() for o in self.objects(otype) for f in o if f.tag == tag}
            if kn != "enum":
                raise ModelError(f"{where} is an enumeration like {sorted(seen)}; '{new}' is not")
            if new.strip() not in seen and otype != "SYSTEM":
                raise ModelError(f"{where}: '{new}' is not used anywhere in the model for this field "
                                 f"(seen: {sorted(seen)}); check the value in BSim first")

    def validate(self) -> list[dict]:
        """Problems that would stop BSim reading the model: dangling references, and objects of
        one type whose field list differs from the others of that type (a broken edit)."""
        issues = [{"problem": "dangling reference", **d} for d in self.dangling_references()]
        layouts: dict[str, dict[tuple, list[str]]] = {}
        for o in self.objects():
            sig = tuple(f.tag for f in o if isinstance(f.tag, str))
            layouts.setdefault(o.tag, {}).setdefault(sig, []).append(o.get("rid"))
        for otype, sigs in layouts.items():
            if len(sigs) > 1:
                common = max(sigs, key=lambda s: len(sigs[s]))
                for sig, rids in sigs.items():
                    if sig != common:
                        issues.append({"problem": "field list differs from other objects of this type",
                                       "type": otype, "objects": rids[:5],
                                       "missing": [f for f in common if f not in sig],
                                       "extra": [f for f in sig if f not in common]})
        dup = [r for r in self._by_rid if sum(1 for o in self.objects() if o.get("rid") == r) > 1] if len(self._by_rid) != len(self.objects()) else []
        issues += [{"problem": "duplicate rid", "ref": r} for r in dup]
        return issues

    def to_bytes(self) -> bytes:
        if self._expand_empty:
            for e in self.root.iter():
                if isinstance(e.tag, str) and e.text is None and len(e) == 0:
                    e.text = ""
        # Top-level nodes one per line, as BSim writes them: declaration, comments, root.
        parts = [] if self._declaration is None else [self._declaration]
        before = list(self.root.itersiblings(preceding=True))[::-1]
        after = list(self.root.itersiblings())
        for node in [*before, self.root, *after]:
            parts.append(etree.tostring(node, encoding=self.encoding, xml_declaration=False, with_tail=False))
        body = b"\n".join(parts)
        if not body.endswith(b"\n") and self._raw.endswith(b"\n"):
            body += b"\n"
        if self._crlf:
            body = body.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        return body

    def save_as(self, target: str | Path, overwrite: bool = False) -> Path:
        """Write the model to a NEW file. Never writes over the file it was loaded from."""
        target = Path(target)
        if target.resolve() == self.path.resolve():
            raise ModelError("Refusing to overwrite the input model; save to a new file")
        if target.exists() and not overwrite:
            raise ModelError(f"{target} already exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.to_bytes())
        return target


def diff(a: "Model", b: "Model", limit: int = 50) -> dict:
    """Differences between two models, matching objects by rid: added/removed objects and
    changed fields. Geometry objects are only counted (they are many and seldom interesting)."""
    geometry = GEOMETRY
    ra, rb = set(a._by_rid), set(b._by_rid)
    lab = lambda m, r: f"{r} {m.by_rid(r).tag} {field_text(m.by_rid(r), 'id')}".rstrip()
    added = sorted(rb - ra, key=lambda r: int(r[1:]) if r[1:].isdigit() else 0)
    removed = sorted(ra - rb, key=lambda r: int(r[1:]) if r[1:].isdigit() else 0)
    changed, geo_changed = [], 0
    for r in sorted(ra & rb, key=lambda r: int(r[1:]) if r[1:].isdigit() else 0):
        ea, eb = a.by_rid(r), b.by_rid(r)
        fa = {f.tag: (f.text or "") for f in ea if isinstance(f.tag, str)}
        fb = {f.tag: (f.text or "") for f in eb if isinstance(f.tag, str)}
        if ea.tag != eb.tag:
            changed.append({"object": r, "change": f"type {ea.tag} -> {eb.tag}"})
            continue
        for k in sorted(set(fa) | set(fb), key=lambda k: list(fa).index(k) if k in fa else 999):
            if fa.get(k) != fb.get(k):
                if ea.tag in geometry:
                    geo_changed += 1
                    continue
                changed.append({"object": lab(b, r), "field": k, "a": fa.get(k), "b": fb.get(k)})
    out = {"a": str(a.path), "b": str(b.path),
           "summary": {"changed_fields": len(changed), "added_objects": len(added),
                       "removed_objects": len(removed), "changed_geometry_fields": geo_changed},
           "changed": changed[:limit],
           "added": [lab(b, r) for r in added if b.by_rid(r).tag not in geometry][:limit],
           "removed": [lab(a, r) for r in removed if a.by_rid(r).tag not in geometry][:limit]}
    if len(changed) > limit:
        out["truncated"] = f"showing {limit} of {len(changed)} changed fields"
    out["identical"] = not (changed or added or removed or geo_changed)
    return out


def next_version_path(source: Path, workdir: Path | None = None) -> Path:
    """model.xml -> <workdir>/model__v2.xml, __v3, ... (first that does not exist)."""
    source = Path(source)
    workdir = Path(workdir) if workdir else source.parent
    stem = re.sub(r"__v\d+$", "", source.stem)
    n = 2
    while (workdir / f"{stem}__v{n}{source.suffix}").exists():
        n += 1
    return workdir / f"{stem}__v{n}{source.suffix}"


def field_text(el, name: str) -> str:
    if el is None:
        return ""
    f = el.find(name)
    return (f.text or "").strip() if f is not None else ""


def _num(s: str) -> float | None:
    try:
        return float(s)
    except (TypeError, ValueError):
        return None
