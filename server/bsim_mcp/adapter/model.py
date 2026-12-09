"""BSim model adapter: reading and changing the STEP-XML model format.

See docs/xml-structure.md. Key facts this module relies on:
- flat <DIS2> root; every object is a direct child with a unique rid="#n";
- fields are child elements; references are "#n" (lists space-separated), "$" is null;
- <id> is a name, NOT unique; rid is the key;
- ISO-8859-1, CRLF, empty fields written as <x></x>; all of this is preserved on save.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

REF_LIST = re.compile(r"^#\d+(\s+#\d+)*$")
NULL = "$"

# Fields BSim computes itself; writing them changes nothing (or is overwritten on import).
READ_ONLY_FIELDS = {
    "u_value": "u_value is computed from the construction's build-up in the database and cannot be set; "
    "change of_type to another CONSTRUCTION_ELEMENT/COMPLETION_ELEMENT or change the database instead",
}

SYSTEM_TYPES = {
    ".HEAT_SYS.": "heating",
    ".LIGHT_SYS.": "lighting",
    ".PEOP_SYS.": "people",
    ".VENTING_SYS.": "venting",
    ".VENTILATION_SYS.": "ventilation",
    ".SHADING_SYS.": "shading",
}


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
    rid: str
    id: str
    rooms: list[RoomInfo] = field(default_factory=list)
    systems: list[dict] = field(default_factory=list)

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
            if REF_LIST.match(v):
                shown = [self.label(self._by_rid[r]) if r in self._by_rid else f"{r} (missing)" for r in v.split()]
                v = shown if len(shown) > 1 else shown[0]
            if f.tag in fields:  # duplicate field (u_value): keep one, values are identical
                continue
            fields[f.tag] = v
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
                    out.append({"object": self.label(obj), "field": item.tag, "value": (item.text or "").strip()})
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
                    out.append({"object": self.label(obj), "value": text})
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

    def location(self) -> dict:
        loc = next(iter(self.objects("LOCATION")), None)
        if loc is None:
            return {}
        return {k: field_text(loc, k) for k in ("id", "latitude", "longitude")}

    def zones(self) -> list[ZoneInfo]:
        """Thermal zones with their rooms (composed_of plus rooms that behave_like the zone)."""
        out = []
        rooms = self.objects("ROOM")
        for z in self.objects("THERMAL_ZONE"):
            rid = z.get("rid")
            members = {r.get("rid"): r for r in self.refs(z, "composed_of")}
            members.update({r.get("rid"): r for r in rooms if field_text(r, "behave_like") == rid})
            info = ZoneInfo(rid=rid, id=field_text(z, "id"))
            for r in members.values():
                info.rooms.append(self._room_info(r))
            for s in self.refs(z, "has_service"):
                info.systems.append(self._system_info(s))
            out.append(info)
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
        """Opaque constructions and windows/doors grouped by element type: count, total area, U-value."""
        groups: dict[tuple, dict] = {}
        for tag, kind in (("CONSTRUCTION", "construction"), ("WINDOOR", "window_door")):
            for c in self.objects(tag):
                types = self.refs(c, "of_type")
                tname = (field_text(types[0], "name") or field_text(types[0], "id")) if types else "(no type)"
                face = self.refs(c, "represented_by")
                area = (_num(field_text(face[0], "area")) or 0.0) if face else 0.0
                key = (kind, tname)
                g = groups.setdefault(key, {"kind": kind, "type": tname, "count": 0, "area": 0.0, "u_values": set()})
                g["count"] += 1
                g["area"] += area
                g["u_values"].add(field_text(c, "u_value"))
        out = []
        for g in groups.values():
            g["area"] = round(g["area"], 2)
            g["u_values"] = sorted(v for v in g["u_values"] if v)
            out.append(g)
        return sorted(out, key=lambda g: (g["kind"], -g["area"]))

    def params_lists(self) -> list[dict]:
        out = []
        for p in self.objects("PARAMS"):
            raw = field_text(p, "param")
            variables = [v.strip().strip("'") for v in raw.split(";") if v.strip()]
            out.append({"rid": p.get("rid"), "name": field_text(p, "name"), "variables": variables})
        return out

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
            if REF_LIST.match(old.strip()) and not (REF_LIST.match(new.strip()) or new.strip() == NULL):
                raise ModelError(f"{h.getparent().tag}/{h.tag} is a reference field; the new value must be '#n' references or '$'")
            changes.append({"rid": h.getparent().get("rid"), "object": h.getparent().tag,
                            "field": h.tag, "old": old, "new": new})
        for h in targets:
            h.text = new
        return changes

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
