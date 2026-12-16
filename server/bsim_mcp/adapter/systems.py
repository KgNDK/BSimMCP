"""Adding a system to a zone or window, and changing the control of an existing one.

A system is a SYSTEM with a component (PEOPLE_LOAD, VENTILATION, SHADING, ...), objects the component
points at (person type, fans, heat-pump units), and one or more SCHEDULEs of a control and a time
definition. What exists, the defaults and which control a system accepts are in system_catalog.py.

BSim's own models only change by copying (copy_object), which needs an object to copy. A new model
from BSim 8.26 has every zone system as an inactive placeholder with no component (has_component = $,
an empty SCHEDULE), and a model may lack a system or a person type altogether. This module fills a
placeholder, or adds a new system, from the catalog. When the model already holds objects of a type,
a new one copies their field list, so a model from an older BSim stays uniform (BSim fills fields
missing from a file with its defaults, e.g. People::NormalizeLegacyFields).
"""

from __future__ import annotations

from lxml import etree

from bsim_mcp.adapter import system_catalog as C
from bsim_mcp.adapter.model import NULL, REF_LIST, Model, ModelError, field_text, value_kind
from bsim_mcp.adapter.schedule_tools import _check_profile, _check_tokens
from bsim_mcp.adapter.schedules import TimeDef

TEMPLATES = C.TEMPLATES
KINDS = C.KINDS
SHARED_TAGS = {"FAN"}                 # a bare FAN field applies to both fans
PRIMARY = {"HP_CMP": "heating"}       # a bare HP_CMP field applies to the room-heating unit


def kind_of(name: str) -> tuple[str, C.Kind]:
    key = name.strip().lower().strip(".").replace("-", "_")
    for k, kind in KINDS.items():
        if key == k or key in kind.aliases or key == kind.system_type.strip(".").lower():
            return k, kind
    if key in C.NOT_SIMULATED["window_opening"]:
        raise ModelError(C.WINDOW_OPENING_HELP)
    raise ModelError(f"Unknown system kind '{name}'; use one of {sorted(KINDS)}")


def control_of(kind_key: str, kind: C.Kind, name: str | None) -> C.Control:
    if not name:
        return kind.controls[0]
    key = name.strip().lower().replace("-", "_")
    for c in kind.controls:
        if key == c.tag.lower() or key in c.aliases:
            return c
    raise ModelError(f"A {kind_key} system takes the control(s) "
                     + "; ".join(f"{c.aliases[0]} ({c.tag}): {c.meaning}" for c in kind.controls))


def _text(v) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


class Builder:
    """Adds objects to one model and keeps track of what it adds, changes and removes."""

    def __init__(self, m: Model):
        self.m = m
        self.added: set[str] = set()
        self.removed: set[str] = set()
        self.fields: set[tuple[str, str]] = set()

    def layout(self, tag: str, role: str | None = None) -> list[tuple[str, str]]:
        """Fields and defaults of a new object. When the model already holds objects of this type,
        their field list is kept; a field the template does not know takes that object's value
        (it is BSim's default for the version the model comes from)."""
        base = {**dict(TEMPLATES[tag]), **C.ROLE_DEFAULTS.get((tag, role), {})}
        other = next((o for o in self.m.objects(tag) if o.get("rid") not in self.added), None)
        if other is None:
            return list(base.items())
        return [(f.tag, base.get(f.tag, f.text or "")) for f in other if isinstance(f.tag, str)]

    def new(self, tag: str, values: dict[str, str], role: str | None = None) -> etree._Element:
        el = etree.Element(tag, rid=f"#{self.m._next_rid()}")
        for name, default in self.layout(tag, role):
            etree.SubElement(el, name).text = values.get(name, default)
        self.m._append_object(el)
        self.added.add(el.get("rid"))
        return el

    def set(self, el, name: str, value: str) -> None:
        f = el.find(name)
        if f is None:
            raise ModelError(f"{self.m.label(el)} has no field '{name}'")
        if (f.text or "") != value:
            f.text = value
            if el.get("rid") not in self.added:
                self.fields.add((el.get("rid"), name))

    def remove(self, el) -> None:
        r = self.m.remove_object(el.get("rid"), cascade=False)
        self.removed.add(el.get("rid"))
        for label, f in r["detached"]:
            rid = label.split()[0]
            if rid not in self.added:
                self.fields.add((rid, f))

    def copy(self, el):
        c = self.m.copy_object(el.get("rid"))
        self.added.add(c.get("rid"))
        return c


# ---- where a system goes ------------------------------------------------------------------------

def _zone(m: Model, key: str):
    found = m.find(key)
    if len(found) > 1:
        found = [e for e in found if e.tag == "THERMAL_ZONE"] or found
    if len(found) != 1:
        raise ModelError(f"No zone '{key}'" if not found else
                         f"'{key}' names {len(found)} objects; use the reference (#n)")
    el = found[0]
    if el.tag == "ROOM":
        zones = [z for z in m.objects("THERMAL_ZONE") if el.get("rid") in field_text(z, "composed_of").split()]
        if len(zones) != 1:
            raise ModelError(f"Room '{key}' belongs to no single thermal zone; give the zone")
        el = zones[0]
    return el


def _in_zone(m: Model, el, zone, ctx=None) -> bool:
    """Does a construction or window bound the zone (a face side of it faces one of the zone's rooms)?"""
    ctx = ctx if ctx is not None else m._room_context()
    want = f"zone {field_text(zone, 'id')}"
    for face in m.refs(el, "represented_by"):
        for side in m.refs(face, "has_face_side"):
            if ctx.get(field_text(side, "faces_cell"), (None, None))[1] == want:
                return True
    return False


def _zone_elements(m: Model, zone, tags=("CONSTRUCTION", "WINDOOR")) -> list:
    ctx = m._room_context()
    return [e for t in tags for e in m.objects(t) if _in_zone(m, e, zone, ctx)]


def _external(m: Model, el) -> bool:
    b = m.boundary(el)
    return not (b in ("within zone", "between zones") or b.startswith(("to adjacent", "facing zone")))


def _owners(m: Model, key: str, kind: C.Kind, where: str) -> list:
    if kind.owner == "zone":
        z = _zone(m, where)
        if z.tag != "THERMAL_ZONE":
            raise ModelError(f"'{where}' is a {z.tag}; a {key} system goes on a thermal zone")
        return [z]
    found = m.find(where)
    if len(found) == 1 and found[0].tag == "WINDOOR":
        return found
    z = _zone(m, where)
    if z.tag != "THERMAL_ZONE":
        raise ModelError(f"A {key} system goes on a window (WINDOOR) or on every external window of a zone; "
                         f"'{where}' is a {z.tag}")
    wins = [w for w in _zone_elements(m, z, ("WINDOOR",)) if _external(m, w)]
    if not wins:
        raise ModelError(f"Zone {field_text(z, 'id')} has no external windows for a {key} system")
    return wins


# ---- values ---------------------------------------------------------------------------------------

def _plan(kind: C.Kind, ctrl: C.Control, with_component: bool = True) -> dict[str, str]:
    """role -> tag of every object a system of this kind and control is made of."""
    roles = {}
    if with_component:
        roles["component"] = kind.component
        roles.update(kind.parts)
    roles["control"] = ctrl.tag
    roles.update(ctrl.parts)
    if kind.component == "HEAT_PUMP" and with_component:
        roles["design"] = "DESIGN_PARM"
    return roles


def _route(roles: dict[str, str], values: dict) -> dict[str, dict[str, str]]:
    """Split the caller's values over the objects. 'X/field' names an object by role (has_output_fan,
    cool_data, heating, ...) or by tag (FAN = both fans); a bare field must belong to one object
    (fan fields go to both fans, heat-pump unit fields to the heating unit)."""
    out: dict[str, dict[str, str]] = {r: {} for r in roles}
    for key, v in (values or {}).items():
        if "/" in key:
            head, name = (s.strip() for s in key.split("/", 1))
            hits = [r for r, t in roles.items() if r.lower() == head.lower()] or \
                   [r for r, t in roles.items() if t == head.upper()]
            if head.upper() in ("CONTROL", "COMPONENT"):
                hits = [head.lower()]
            if not hits:
                raise ModelError(f"'{key}': this system has no {head}; it is made of "
                                 + ", ".join(f"{r} ({t})" for r, t in roles.items()))
        else:
            name = key.strip()
            hits = [r for r, t in roles.items() if name in dict(TEMPLATES[t])]
            tags = {roles[r] for r in hits}
            if len(tags) == 1 and len(hits) > 1:
                tag = tags.pop()
                if tag in PRIMARY:
                    hits = [PRIMARY[tag]]
                elif tag not in SHARED_TAGS:
                    raise ModelError(f"'{key}' is a field of {hits}; write it as <role>/{name}, e.g. {hits[0]}/{name}")
            elif len(tags) > 1:
                raise ModelError(f"'{key}' is a field of {sorted(tags)}; write it as TAG/{name}")
        if not hits or any(name not in dict(TEMPLATES[roles[h]]) for h in hits):
            allowed = sorted({f"{t}/{f}" for t in set(roles.values()) for f, _ in TEMPLATES[t]
                              if f not in ("id", "protect")})
            raise ModelError(f"'{key}' is not a field of this system; fields: {allowed}")
        if name == "id":
            raise ModelError("Name the system with the name argument, not with an id value")
        for h in hits:
            out[h][name] = _text(v)
    return out


def _check(m: Model, tag: str, name: str, value: str) -> str:
    where = f"{tag}/{name}"
    if name in C.REF_TARGETS or value_kind(dict(TEMPLATES[tag]).get(name, "")) == "ref" and name not in C.TEXTS:
        targets = C.REF_TARGETS.get(name)
        if targets is None:
            raise ModelError(f"{where} is made by this tool; it cannot be given")
        if value.strip() in ("", NULL):
            return NULL
        v = value.strip()
        found = [m.by_rid(v)] if REF_LIST.match(v) and m.by_rid(v) is not None else m.find(v)
        found = [e for e in found if e is not None]
        if len(found) > 1:
            found = [e for e in found if e.tag in targets] or found
        if len(found) != 1:
            raise ModelError(f"{where}: '{v}' names {len(found)} objects; give the reference (#n)")
        if found[0].tag not in targets:
            raise ModelError(f"{where} must point at a {' or '.join(targets)}; '{v}' is a {found[0].tag}")
        return found[0].get("rid")
    if (tag, name) == ("DAY_PROFILE", "hour"):
        return _check_profile(value)
    enum = C.ENUMS.get((tag, name))
    if enum:
        v = value.strip().upper()
        v = v if v.startswith(".") else f".{v}."
        if v not in enum:
            raise ModelError(f"{where} is one of {enum}; '{value}' is not")
        return v
    if name in C.BOOLS:
        v = value.strip().lower()
        if v in ("1", "true", ".t.", "t", "yes", "ja"):
            return ".T."
        if v in ("0", "false", ".f.", "f", "no", "nej"):
            return ".F."
        raise ModelError(f"{where} is true or false; '{value}' is not")
    if name in C.TEXTS:
        return value
    if value_kind(value) != "number":
        raise ModelError(f"{where} is a number; '{value}' is not (use a decimal point)")
    if name in C.INTS and not value.lstrip("-+").isdigit():
        raise ModelError(f"{where} is a whole number; '{value}' is not")
    return value


def _checked(m: Model, roles: dict[str, str], routed: dict[str, dict[str, str]]) -> None:
    for role, vals in routed.items():
        for f, v in vals.items():
            vals[f] = _check(m, roles[role], f, v)


def _required(what: str, need: dict, routed: dict, roles_of_field) -> None:
    missing = [f"{f} ({d})" for f, d in need.items() if not any(f in routed[r] for r in roles_of_field(f))]
    if missing:
        raise ModelError(f"The {what} needs {', '.join(missing)}; give it in values")


# ---- rules of particular systems and controls -----------------------------------------------------

def _rules(m: Model, b: Builder, key: str, kind: C.Kind, ctrl: C.Control, owners: list, routed: dict,
           component_values: dict, notes: list[str], adding: bool = True) -> None:
    comp, cv = routed.get("component", {}), routed["control"]
    zone = owners[0] if kind.owner == "zone" else None
    if key == "cooling":
        mp = float(component_values.get("max_power", "-1"))
        if mp >= 0:
            raise ModelError("COOLING/max_power is negative in BSim (e.g. -2 for 2 kW cooling)")
        if ctrl.tag == "HEATING_CTRL":
            cv.setdefault("min_power", component_values["max_power"])  # full power at any outdoor temperature
    if ctrl.tag in ("HEATING_CTRL", "FLOOR_HEAT_CTRL") and cv.get("design_temp") is not None \
            and cv.get("design_temp") == cv.get("te_min"):
        raise ModelError("design_temp and te_min must differ (BSim: 'Illegal Te Min = Design Temp')")
    if ctrl.tag == "FLOOR_HEAT_CTRL":
        if zone is not None:
            _check_destination(m, zone, cv["destination"], "FLOOR_HEAT_CTRL/destination")
        _check_layer(m, cv["destination"], int(cv.get("layer", "0")), "FLOOR_HEAT_CTRL", surface_ok=True)
        if float(component_values.get("max_power", "1")) < 0:
            notes.append("Negative max_power: the floor/ceiling cools; max_surf_temp is then the lowest surface "
                         "temperature")
    if not adding:
        return
    if key == "floor_heating":
        _check_destination(m, zone, comp["destination"], "FLOOR_HT/destination")
        _check_layer(m, comp["destination"], int(comp["layer"]), "FLOOR_HT", surface_ok=False)
    if key == "venting":
        comp.setdefault("max_air_change", _text(max(5.0, float(comp["basic_air_change"]))))
    if key == "mixing":
        src = m.by_rid(comp["air_source"])
        if src is zone or (src.tag == "ROOM" and src.get("rid") in field_text(zone, "composed_of").split()):
            raise ModelError("MIXING/air_source is the zone itself; give the zone the air comes from")
    if key == "moisture":
        model = int(comp.get("evap_model", "0"))
        if model not in (0, 1, 2):
            raise ModelError("MOISTURE_LOAD/evap_model is 0 (load), 1 (Shah) or 2 (Smith, swimming pool)")
        if model == 0 and float(comp.get("load", "0")) <= 0:
            raise ModelError("The moisture system needs load (kg/h for the zone) when evap_model is 0")
        if model > 0:
            if comp.get("water", NULL) == NULL:
                raise ModelError("evap_model 1/2 needs water: the construction with the water surface")
            _check_destination(m, zone, comp["water"], "MOISTURE_LOAD/water")
    if ctrl.tag == "DAYLIGHT_CTRL" and zone is not None:
        lit = [w for w in _zone_elements(m, zone, ("WINDOOR",))
               if _external(m, w) and any(float(field_text(w, f) or 0) > 0 for f in ("sf1", "sf2", "sf3"))]
        if not lit:
            raise ModelError("DAYLIGHT_CTRL needs daylight factors on the zone's windows (WINDOOR sf1-sf3 > 0), which "
                             "BSim's daylight calculation writes; none are set. Use the light control instead, or "
                             "set sf1 on the windows with set_value")
    if ctrl.tag in ("BLIND_CTRL", "GLARE_CTRL"):
        refs = ["has_ref_point"] if ctrl.tag == "BLIND_CTRL" else ["rp_eye", "rp_work"]
        for f in refs:
            rp = cv.get(f, NULL)
            if rp == NULL:
                pts = [m.label(p) for p in m.objects("REF_POINT")]
                raise ModelError(f"{ctrl.tag}/{f} must point at a REF_POINT with daylight factors for the window(s) "
                                 f"(SOLAR_LIGHT_FACTOR from BSim's daylight calculation). In the model: "
                                 f"{pts[:10] or 'none'}")
            for w in owners:
                if w is not None and not any(field_text(s, "has_ref_point") == rp
                                             and w.get("rid") in field_text(s, "belong_to").split()
                                             for s in m.objects("SOLAR_LIGHT_FACTOR")):
                    raise ModelError(f"{ctrl.tag}/{f}: no daylight factors (SOLAR_LIGHT_FACTOR) for {m.label(w)} and "
                                     f"{m.label(m.by_rid(rp))}; BSim then stops the run")


def _check_layer(m: Model, rid: str, layer: int, tag: str, surface_ok: bool) -> None:
    """The heat source lies between layer-1 and layer, counted from the zone side, so 1 <= layer <
    number of layers (BSim: 'Missing Destination, source outside the construction'). layer <= 0 on a
    FLOOR_HEAT_CTRL means heat radiated from the surface."""
    if surface_ok and layer <= 0:
        return
    if layer < 1:
        raise ModelError(f"{tag}/layer must be 1 or more: the heat source lies between layer-1 and layer, counted "
                         "from the zone side" + (" (0 = from the surface)" if surface_ok else ""))
    el = m.by_rid(rid)
    typ = next(iter(m.refs(el, "of_type")), None)
    if typ is None:
        return
    if field_text(typ, "composed_of"):
        n = len(field_text(typ, "composed_of").split())
    else:
        try:
            from bsim_mcp.adapter.constructions import database_for
            n = len(database_for(m, m.path).layers.get(field_text(typ, "sfb"), []))
        except Exception:  # noqa: BLE001 - no database at hand: BSimCLI checks it
            return
    if n and layer >= n:
        raise ModelError(f"{tag}/layer {layer}: {m.label(el)} ({field_text(typ, 'name') or field_text(typ, 'id')}) "
                         f"has {n} layer(s), so layer must be 1-{n - 1}"
                         + ("; a single-layer construction needs another build-up (set_construction)" if n < 2 else ""))


def _check_destination(m: Model, zone, rid: str, where: str) -> None:
    el = m.by_rid(rid)
    if zone is not None and not _in_zone(m, el, zone):
        cands = [f"{m.label(c)} ({m.boundary(c)})" for c in _zone_elements(m, zone)
                 if c.tag == "CONSTRUCTION" and m.boundary(c) not in ("external wall",)]
        raise ModelError(f"{where}: {m.label(el)} does not bound zone {field_text(zone, 'id')}; its floors and "
                         f"ceilings: {cands[:12]}")


# ---- building blocks ------------------------------------------------------------------------------

def _person_type(m: Model, b: Builder, comp_values: dict, people: dict, zid: str, notes: list[str]) -> str:
    """The PEOPLE a people load points at: the one named, a new one from the given fields, the
    model's own (the one people loads use, else the first), or BSim 8.26's standard person."""
    if comp_values.get("people_type", NULL) != NULL:
        if people:
            raise ModelError("Give either people_type (an existing PEOPLE) or PEOPLE fields, not both")
        return comp_values["people_type"]
    if people:
        notes.append("Person type: a new one with the given values; the rest as BSim 8.26's standard person")
        return b.new("PEOPLE", {**people, "id": f"Person-{zid}"}).get("rid")
    existing = [p for p in m.objects("PEOPLE") if p.get("rid") not in b.added]
    used = {field_text(pl, "people_type") for pl in m.objects("PEOPLE_LOAD")}
    pick = next((p for p in existing if p.get("rid") in used), None) or next(iter(existing), None)
    if pick is not None:
        notes.append(f"Person type: the model's own {m.label(pick)} "
                     f"({float(field_text(pick, 'person_heat') or 0) * 1000:g} W per person)")
        return pick.get("rid")
    notes.append("Person type: a new 'Standard person' as BSim 8.26 makes it (100 W, 0.06 kg/h moisture, "
                 "20.4 l/h CO2)")
    return b.new("PEOPLE", {}).get("rid")


def _make_control(m: Model, b: Builder, ctrl: C.Control, roles: dict, routed: dict, label: str,
                  profile: str | None, defaults: dict) -> etree._Element:
    values = {**defaults, **routed["control"]}
    if ctrl.tag == "DAY_PROFILE" and profile:
        values["hour"] = _check_profile(profile)
    for f, tag in ctrl.parts.items():
        if tag == "DAY_PROFILE":     # MIXING_CTRL/has_profile: only when asked for
            if profile:
                values[f] = b.new(tag, {"hour": _check_profile(profile), "id": f"Profile-{label}"}).get("rid")
            elif routed.get(f):
                raise ModelError(f"Give the profile of {ctrl.tag}/{f} with the profile argument")
            continue
        values[f] = b.new(tag, {**routed.get(f, {}), "id": f.split("_")[0].title()}, role=f).get("rid")
    if ctrl.tag != "DAY_PROFILE" and profile and not any(t == "DAY_PROFILE" for t in ctrl.parts.values()):
        raise ModelError(f"{ctrl.tag} has no day profile; leave profile out")
    return b.new(ctrl.tag, {**values, "id": f"{ctrl.tag.title().replace('_', '')}-{label}"})


def _time(m: Model, b: Builder, when: dict, time_id: str):
    td = next((t for t in m.objects("TIME_DEFINITION") if all(field_text(t, f) == v for f, v in when.items())), None)
    if td is None:
        td = b.new("TIME_DEFINITION", {**when, "id": time_id})
        if not TimeDef.of(td).ever_active:
            raise ModelError("The time definition would never be active (BSim needs hours, days and months or weeks)")
    return td


def _when(default: dict, hours, days, months, weeks) -> dict:
    """A time definition from the default and what is given. Weeks without months clear the
    default's months: BSim matches months OR weeks, so months 1-12 would make it run all year."""
    when = dict(default)
    if weeks not in (None, "") and months is None:
        when["month"] = ""
    for f, v in (("hour", hours), ("day", days), ("month", months), ("week", weeks)):
        if v is not None:
            when[f] = _check_tokens(f, str(v)) if str(v) else ""
    return when


def _shown(el) -> dict:
    return {f.tag: f.text for f in el if isinstance(f.tag, str) and f.tag != "id"}


# ---- add_system -----------------------------------------------------------------------------------

def add_system(m: Model, where: str, kind_name: str, values: dict | None = None, *, control: str | None = None,
               hours: str | None = None, days: str | None = None, months: str | None = None,
               weeks: str | None = None, profile: str | None = None, name: str | None = None,
               also_if_present: bool = False) -> tuple[Builder, dict]:
    key, kind = kind_of(kind_name)
    ctrl = control_of(key, kind, control)
    owners = _owners(m, key, kind, where)
    b = Builder(m)
    roles = _plan(kind, ctrl)
    if key == "people":
        roles["people_type"] = "PEOPLE"
    routed = _route(roles, values or {})
    _checked(m, roles, routed)
    notes: list[str] = []
    timing = any(v is not None for v in (hours, days, months, weeks, profile))

    # what the owners already have of this kind
    placeholders = {}
    for o in owners:
        same = [s for s in m.refs(o, "has_service")
                if s.tag == "SYSTEM" and field_text(s, "system_type") == kind.system_type]
        complete = [s for s in same if field_text(s, "has_component") not in ("", NULL)]
        if complete and (not also_if_present or kind.owner == "window"):
            s = complete[0]
            comp = next(iter(m.refs(s, "has_component")), None)
            if comp is not None and comp.tag == "PEOPLE_LOAD" and field_text(comp, "people_type") in ("", NULL):
                return b, _repair_people(m, b, o, s, comp, routed, notes, timing or control is not None)
            state = "active" if field_text(s, "active") == "1" else "inactive (switch it on with set_value active=1)"
            extra = ("change its control with set_control, its values with set_value" if kind.owner == "window" else
                     "change it with set_value/set_control, or pass also_if_present=true to add a second one")
            raise ModelError(f"{m.label(o)} already has a {key} system: {m.label(s)}, {state}; {extra}")
        placeholders[o.get("rid")] = next((s for s in same if field_text(s, "has_component") in ("", NULL)
                                           and len(m.referrers(s.get("rid"))) == 1), None)

    def roles_of(f):
        return [r for r, t in roles.items() if f in dict(TEMPLATES[t]) and r != "control" and r not in ctrl.parts]
    _required(f"{key} system", kind.required, routed, roles_of)
    _required(f"{ctrl.tag} control", ctrl.required, routed, lambda f: ["control"])
    comp_values = dict(routed["component"])
    for role, tag in kind.parts.items():   # required fields given on a part (supply, nom_eff) count too
        for f, v in routed.get(role, {}).items():
            comp_values.setdefault(f, v)
    _rules(m, b, key, kind, ctrl, owners, routed, comp_values, notes)

    first = owners[0]
    label = f"{kind.name.replace(' ', '').replace('/', '')}-{field_text(first, 'id')}"

    # component and its parts
    cvals = dict(routed["component"])
    if key == "people":
        cvals["people_type"] = _person_type(m, b, cvals, routed["people_type"], field_text(first, "id"), notes)
    for f, tag in kind.parts.items():
        if f == "people_type":
            continue
        cvals[f] = b.new(tag, {**routed.get(f, {}), "id": "" if tag == "FAN" else f"{f.title()}-{label}"}, role=f).get("rid")
    if key == "heat_pump":
        _design_parm(m, b, routed.get("design", {}), notes)
    comp = b.new(kind.component, {**cvals, "id": label})

    # control and time
    ctrl_el = _make_control(m, b, ctrl, roles, routed, label, profile, ctrl.defaults)
    base_when = ctrl.when or kind.when
    when = _when(base_when, hours, days, months, weeks)
    td = _time(m, b, when, {id(C.USAGE): "Work", id(C.ALWAYS): "AllYear", id(C.NIGHT): "Night"}[id(base_when)]
               if not timing else f"Time-{label}")

    systems = []
    for o in owners:
        ph = placeholders.get(o.get("rid"))
        systems.append(_attach(m, b, o, kind, ph, comp, ctrl_el, td, name))
    if kind.note:
        notes.append(kind.note)
    if not timing:
        notes.append("Time: " + {id(C.USAGE): "Mon-Fri 8-17 (hours 9-17); set the room type's usage time with "
                                              "hours/days",
                                 id(C.ALWAYS): "all year, every hour",
                                 id(C.NIGHT): "every night 22-07 (hours 23-24 1-7)"}[id(base_when)])
    out = {
        ("zone" if kind.owner == "zone" else "windows"): (m.label(first) if kind.owner == "zone"
                                                            else [m.label(o) for o in owners]),
        "system": m.label(systems[0]) if len(systems) == 1 else [m.label(s) for s in systems],
        "kind": key,
        "filled_placeholder": any(v is not None for v in placeholders.values()),
        "component": {"object": m.label(comp), **_shown(comp)},
        "control": {"object": m.label(ctrl_el), "type": ctrl.tag, "meaning": ctrl.meaning, **_shown(ctrl_el)},
        "time": {"object": m.label(td), "reused": td.get("rid") not in b.added,
                 **{f: field_text(td, f) for f in ("hour", "day", "week", "month")}},
    }
    parts = {f: _shown(m.by_rid(v)) for f, v in {**{f: field_text(comp, f) for f in kind.parts},
                                                   **{f: field_text(ctrl_el, f) for f in ctrl.parts}}.items()
             if v not in ("", NULL) and m.by_rid(v) is not None}
    if parts:
        out["parts"] = parts
    if len(kind.controls) > 1:
        out["other_controls"] = [f"{c.aliases[0]} ({c.tag})" for c in kind.controls if c is not ctrl]
    out["defaults_used"] = sorted(f for f, _ in TEMPLATES[kind.component]
                                  if f not in routed["component"] and f != "id" and f not in kind.parts
                                  and f not in kind.required)
    if notes:
        out["notes"] = notes
    return b, out


def _attach(m: Model, b: Builder, owner, kind: C.Kind, placeholder, comp, ctrl_el, td, name):
    if placeholder is not None:
        system = placeholder
        scheds = m.refs(system, "has_schedule")
        empty = [sc for sc in scheds if field_text(sc, "has_control") in ("", NULL)
                 and field_text(sc, "has_time_definition") in ("", NULL) and len(m.referrers(sc.get("rid"))) == 1]
        if empty:
            sc = empty[0]
            b.set(sc, "has_control", ctrl_el.get("rid"))
            b.set(sc, "has_time_definition", td.get("rid"))
        else:
            sc = b.new("SCHEDULE", {"has_control": ctrl_el.get("rid"), "has_time_definition": td.get("rid")})
        keep = [s.get("rid") for s in scheds if s not in empty]
        b.set(system, "has_schedule", " ".join([sc.get("rid"), *[r for r in keep if r != sc.get("rid")]]))
        for extra in empty[1:]:
            b.remove(extra)
        b.set(system, "has_component", comp.get("rid"))
        b.set(system, "active", "1")
        if name:
            b.set(system, "id", name)
        return system
    sc = b.new("SCHEDULE", {"has_control": ctrl_el.get("rid"), "has_time_definition": td.get("rid")})
    system = b.new("SYSTEM", {"id": name or kind.name, "active": "1", "has_component": comp.get("rid"),
                              "has_schedule": sc.get("rid"), "system_type": kind.system_type})
    b.set(owner, "has_service", " ".join([*field_text(owner, "has_service").split(), system.get("rid")]))
    return system


def _design_parm(m: Model, b: Builder, values: dict, notes: list[str]) -> None:
    proj = next(iter(m.objects("DIS_PROJECT")), None)
    if proj is None:
        raise ModelError("The model has no DIS_PROJECT; a heat pump needs the project's design parameters")
    if field_text(proj, "has_design_parm") not in ("", NULL):
        if values:
            raise ModelError("The project already has design parameters; change them with set_value")
        return
    dp = b.new("DESIGN_PARM", values)
    b.set(proj, "has_design_parm", dp.get("rid"))
    notes.append(f"Design parameters for the heat loss (DIS_PROJECT/has_design_parm) made as BSim's defaults: "
                 f"{_shown(dp)}")


def _repair_people(m: Model, b: Builder, zone, system, comp, routed: dict, notes: list[str],
                   timing: bool) -> dict:
    """A people system without person type (people_type = $): BSim then counts 0 W, 0 CO2 and 0
    moisture from the people. Give it one; the rest of the system stays as it is."""
    if routed["control"] or timing:
        raise ModelError(f"{m.label(system)} exists but has no person type; this call only gives it one. "
                         "Change its schedule afterwards with set_schedule")
    comp_values = routed["component"]
    rid = _person_type(m, b, comp_values, routed["people_type"], field_text(zone, "id"), notes)
    b.set(comp, "people_type", rid)
    if "number_of_people" in comp_values:
        b.set(comp, "number_of_people", comp_values["number_of_people"])
    shared = [m.label(o) for o, f in m.referrers(comp.get("rid")) if o is not system]
    if shared:
        notes.append(f"{m.label(comp)} is also used by {', '.join(shared[:5])}; they get the person type too")
    return {"zone": m.label(zone), "system": m.label(system), "kind": "people", "repaired": True,
            "component": {"object": m.label(comp), "number_of_people": field_text(comp, "number_of_people"),
                          "people_type": m.label(m.by_rid(rid))},
            "notes": [f"{m.label(system)} had no person type (people_type = $), so BSim counted 0 W, 0 CO2 "
                      "and 0 moisture from its people", *notes]}


# ---- set_control ----------------------------------------------------------------------------------

def _system_of(m: Model, system_key: str):
    found = m.find(system_key)
    found = [e for e in found if e.tag == "SYSTEM"] or found
    if len(found) != 1 or found[0].tag != "SYSTEM":
        raise ModelError(f"No single SYSTEM '{system_key}'" + (f" ({len(found)} match; use #n)" if found else ""))
    system = found[0]
    st = field_text(system, "system_type")
    key, kind = next(((k, kd) for k, kd in KINDS.items() if kd.system_type == st), (None, None))
    if kind is None:
        raise ModelError(f"{m.label(system)} is a {st} system; {C.WINDOW_OPENING_HELP if st == '.WINREG_SYS.' else ''}")
    comp = next(iter(m.refs(system, "has_component")), None)
    if comp is None:
        raise ModelError(f"{m.label(system)} has no component; make it with add_system")
    return system, key, kind, comp


def set_control(m: Model, system_key: str, control: str | None, values: dict | None = None, *,
                schedule: int = 1, new_schedule: bool = False, hours: str | None = None, days: str | None = None,
                months: str | None = None, weeks: str | None = None, profile: str | None = None) -> tuple[Builder, dict]:
    """Give a schedule of an existing system a new control of the chosen type (e.g. VAV instead of
    constant volume), or add a schedule with its own time and control in front of the others."""
    system, key, kind, comp = _system_of(m, system_key)
    scheds = field_text(system, "has_schedule").split()
    current = None
    if not new_schedule:
        if not 1 <= schedule <= len(scheds):
            raise ModelError(f"{m.label(system)} has {len(scheds)} schedule(s); schedule must be 1-{len(scheds)}, "
                             "or new_schedule=true")
        current = next(iter(m.refs(m.by_rid(scheds[schedule - 1]), "has_control")), None)
    ctrl = control_of(key, kind, control) if control else \
        next((c for c in kind.controls if current is not None and c.tag == current.tag), kind.controls[0])
    b = Builder(m)
    roles = _plan(kind, ctrl, with_component=False)
    routed = _route(roles, values or {})
    _checked(m, roles, routed)
    notes: list[str] = []
    timing = any(v is not None for v in (hours, days, months, weeks))
    if timing and not new_schedule:
        raise ModelError("Change the time of an existing schedule with set_schedule; hours/days/months/weeks here "
                         "only go with new_schedule=true")
    if new_schedule and not timing:
        raise ModelError("A new schedule needs its time: hours, days, months and/or weeks")
    _required(f"{ctrl.tag} control", ctrl.required, routed, lambda f: ["control"])
    comp_values = {f.tag: (f.text or "") for f in comp if isinstance(f.tag, str)}
    owners = [o for o, f in m.referrers(system.get("rid")) if f == "has_service"]
    routed["component"] = {}
    _rules(m, b, key, kind, ctrl, owners or [None], routed, comp_values, notes, adding=False)
    label = f"{field_text(system, 'id').replace(' ', '')}"
    ctrl_el = _make_control(m, b, ctrl, roles, routed, label, profile, ctrl.defaults)
    if new_schedule:
        td = _time(m, b, _when({"hour": "1-24", "day": "1-7", "week": "", "month": "1-12"}, hours, days, months, weeks),
                   f"Time-{label}")
        sc = b.new("SCHEDULE", {"has_control": ctrl_el.get("rid"), "has_time_definition": td.get("rid")})
        b.set(system, "has_schedule", " ".join([sc.get("rid"), *scheds]))
        notes.append("The new schedule is first, so it wins in its hours; the others apply outside them")
    else:
        sc = m.by_rid(scheds[schedule - 1])
        if len(m.referrers(sc.get("rid"))) > 1:
            sc = b.copy(sc)
            scheds[schedule - 1] = sc.get("rid")
            b.set(system, "has_schedule", " ".join(scheds))
            notes.append("The schedule was shared with another system; this system got its own copy")
        old = field_text(sc, "has_control")
        b.set(sc, "has_control", ctrl_el.get("rid"))
        if old not in ("", NULL) and m.by_rid(old) is not None and not m.referrers(old):
            b.remove(m.by_rid(old))
    if len(owners) > 1:
        notes.append(f"{m.label(system)} is used by {len(owners)} zones/windows; all get the new control")
    out = {"system": m.label(system), "kind": key, "schedule": m.label(sc),
           "control": {"object": m.label(ctrl_el), "type": ctrl.tag, "meaning": ctrl.meaning, **_shown(ctrl_el)},
           "other_controls": [f"{c.aliases[0]} ({c.tag})" for c in kind.controls if c is not ctrl]}
    if notes:
        out["notes"] = notes
    return b, out


# ---- set_week_schedule ----------------------------------------------------------------------------

PERIOD_KEYS = {"hours", "days", "months", "weeks", "profile", "control", "values"}


def _drop_unused(m: Model, b: Builder, el) -> None:
    """Remove an object nothing refers to any more, then the parts only it referred to."""
    if el is None or el.get("rid") in b.removed or m.referrers(el.get("rid")):
        return
    parts = [m.by_rid(r) for f in el if isinstance(f.tag, str)
             for r in (f.text or "").split() if r.startswith("#")]
    b.remove(el)
    for part in parts:   # schedule -> control, time; control -> its parts (never zones, constructions...)
        if part is not None and (part.tag in ("TIME_DEFINITION", "DAY_PROFILE", "FHT_DATA") or part.tag.endswith("_CTRL")):
            _drop_unused(m, b, part)


def set_week_schedule(m: Model, system_key: str, periods: list) -> tuple[Builder, dict]:
    """Replace all schedules of a system with the given periods, in order (the first period whose
    time matches is used; hours no period covers are off).

    Each period: hours, days, months, weeks (BSim lists; defaults every hour, every day, all year;
    weeks without months = only those weeks), and what the system does then:
    - profile: a day profile ('100%9-12 50%13-17') for systems run by a DAY_PROFILE;
    - control and/or values: a control (as add_system's control) with its values; leave control out
      to keep the system's present control type, whose values are the starting point;
    - nothing: the system's present (first) control, shared."""
    system, key, kind, comp = _system_of(m, system_key)
    if not isinstance(periods, list) or not periods:
        raise ModelError("periods must be a list of periods, e.g. [{\"days\": \"1-5\", \"hours\": \"9-17\", "
                         "\"profile\": \"100%9-17\"}, {\"days\": \"6\", \"hours\": \"11-15\"}]")
    old = m.refs(system, "has_schedule")
    current = [next(iter(m.refs(sc, "has_control")), None) for sc in old]
    first = next((c for c in current if c is not None), None)
    b = Builder(m)
    notes: list[str] = []
    owners = [o for o, f in m.referrers(system.get("rid")) if f == "has_service"]
    comp_values = {f.tag: (f.text or "") for f in comp if isinstance(f.tag, str)}
    label = field_text(system, "id").replace(" ", "") or system.get("rid")[1:]
    new_scheds, shown = [], []
    for i, per in enumerate(periods, 1):
        if not isinstance(per, dict):
            raise ModelError(f"Period {i} must be an object with hours, days, months, weeks, profile, control, values")
        unknown = set(per) - PERIOD_KEYS
        if unknown:
            raise ModelError(f"Period {i}: unknown key(s) {sorted(unknown)}; use {sorted(PERIOD_KEYS)}")
        values, profile, cname = per.get("values") or {}, per.get("profile"), per.get("control")
        if not isinstance(values, dict):
            raise ModelError(f"Period {i}: values must be an object of field: value")
        if cname is None and not values and not profile:
            if first is None:
                raise ModelError(f"Period {i}: {m.label(system)} has no control to reuse; give control/values or "
                                 "profile")
            ctrl_el, ctrl = first, next((c for c in kind.controls if c.tag == first.tag), None)
        else:
            if cname is not None:
                ctrl = control_of(key, kind, cname)
            else:
                ctrl = next((c for c in kind.controls if first is not None and c.tag == first.tag), kind.controls[0])
            roles = _plan(kind, ctrl, with_component=False)
            routed = _route(roles, values)
            _checked(m, roles, routed)
            base = {}
            if first is not None and first.tag == ctrl.tag:   # start from the present control's values
                base = {f.tag: (f.text or "") for f in first if isinstance(f.tag, str) and f.tag != "id"
                        and f.tag not in ctrl.parts}
            routed["control"] = {**base, **routed["control"]}
            _required(f"Period {i}: the {ctrl.tag} control", ctrl.required, routed, lambda f: ["control"])
            routed["component"] = {}
            _rules(m, b, key, kind, ctrl, owners or [None], routed, comp_values, notes, adding=False)
            if ctrl.tag == "DAY_PROFILE" and not profile and not routed["control"].get("hour"):
                raise ModelError(f"Period {i} needs a profile such as '100%9-17'")
            ctrl_el = _make_control(m, b, ctrl, roles, routed, f"{label}-{i}", profile, ctrl.defaults)
        when = _when({"hour": "1-24", "day": "1-7", "week": "", "month": "1-12"}, per.get("hours"), per.get("days"),
                     per.get("months"), per.get("weeks"))
        td = _time(m, b, when, f"Time-{label}-{i}")
        new_scheds.append(b.new("SCHEDULE", {"has_control": ctrl_el.get("rid"), "has_time_definition": td.get("rid")}))
        shown.append({"n": i, "time": {f: field_text(td, f) for f in ("hour", "day", "month", "week")},
                      "control": m.label(ctrl_el) + (f": {field_text(ctrl_el, 'hour')}" if ctrl_el.tag == "DAY_PROFILE"
                                                     else ""),
                      **({"reused": True} if ctrl_el is first else {})})
    b.set(system, "has_schedule", " ".join(s.get("rid") for s in new_scheds))
    for sc in old:
        _drop_unused(m, b, sc)
    hit = _hours_per_period(m, new_scheds)
    for line, n in zip(shown, hit):
        line["hours_per_year"] = n
        if n == 0:
            notes.append(f"Period {line['n']} never runs: earlier periods cover all its hours (the first match wins)")
    if len(owners) > 1:
        notes.append(f"{m.label(system)} is used by {len(owners)} zones/windows; all get this week plan")
    out = {"system": m.label(system), "kind": key, "periods": shown, "removed": sorted(b.removed)}
    if notes:
        out["notes"] = notes
    return b, out


def _hours_per_period(m: Model, scheds: list) -> list[int]:
    from bsim_mcp.adapter.schedules import simulation_year, year_hours
    tds = [TimeDef.of(m.refs(sc, "has_time_definition")[0]) for sc in scheds]
    count = [0] * len(tds)
    for h in year_hours(simulation_year(m)):
        for k, t in enumerate(tds):
            if t.matches(h.month, h.week, h.weekday, h.hour):
                count[k] += 1
                break
    return count
