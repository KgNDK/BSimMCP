"""Adding a system to a zone: the SYSTEM, its component (PEOPLE_LOAD, EQUIPMENT, ...), a control,
a time definition and, for people, a person type (PEOPLE).

BSim's own models only ever change by copying (copy_object), which needs an object to copy. A new
model from BSim 8.26 has every system as an inactive placeholder with no component
(has_component = $, an empty SCHEDULE), and older models may lack the system altogether. This
module fills such a placeholder, or adds a new system, from templates.

Templates follow BSim 8.26's field order (the _p[] lists in DISMDL/CMPCTL2.h and SYST.h). When
the model already holds objects of a type, a new one copies their field list instead, so a model
from an older BSim stays uniform (BSim fills fields missing from a file with its defaults,
e.g. People::NormalizeLegacyFields). Units and which control belongs to which system:
docs/bsim-systems.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from lxml import etree

from bsim_mcp.adapter.model import NULL, REF_LIST, Model, ModelError, field_text, value_kind
from bsim_mcp.adapter.schedule_tools import _check_profile, _check_tokens
from bsim_mcp.adapter.schedules import TimeDef

# Ordered fields with default values (BSim 8.26 layout).
TEMPLATES: dict[str, list[tuple[str, str]]] = {
    "SYSTEM": [("id", ""), ("active", "1"), ("has_component", NULL), ("has_schedule", ""), ("system_type", "")],
    "SCHEDULE": [("id", ""), ("has_control", NULL), ("has_time_definition", NULL)],
    "TIME_DEFINITION": [("id", ""), ("hour", ""), ("day", ""), ("week", ""), ("month", ""),
                        ("tariff_class", "0"), ("protect", "0")],
    "DAY_PROFILE": [("id", ""), ("hour", "100%1-24"), ("percent", "100"), ("protect", "0")],
    # The person BSim 8.26 creates (examples/Testroom_8.26.12.1.bsimxml): 100 W dry heat,
    # 0.06 kg/h moisture, 20.4 l/h CO2 (= 204 x person_heat, CMPCTL2.h), latent 41 W.
    "PEOPLE": [("id", "Standard person"), ("person_heat", "0.1"), ("person_moist", "0.06"), ("protect", "0"),
               ("person_co2", "20.4"), ("person_lat_heat", "0.041")],
    "PEOPLE_LOAD": [("id", ""), ("number_of_people", ""), ("people_type", NULL)],
    "EQUIPMENT": [("id", ""), ("heat_load", ""), ("part_to_air", "0.5")],
    "INFILTRATION": [("id", ""), ("basic_air_change", ""), ("temp_factor", "0"), ("temp_power", "0.5"),
                     ("wind_factor", "0")],
    "LIGHTING": [("id", ""), ("task", "0"), ("general", ""), ("general_lux", "200"), ("light_type", "1"),
                 ("daylight_limit", "0.12"), ("exhaust_part", "0")],
    "LIGHT_CTRL": [("id", ""), ("factor", "1"), ("sun_limit", "0.1"), ("temp_max", "26"), ("solar_limit", "0")],
    "HEATING": [("id", ""), ("max_power", ""), ("fixed_part", "0"), ("part_to_air", "0.6"), ("unit", "0"),
                ("central", ".F.")],
    "HEATING_CTRL": [("id", ""), ("factor", "1"), ("set_point", "20"), ("design_temp", "-12"), ("min_power", "0"),
                     ("te_min", "17"), ("sensor", NULL)],
    "COOLING": [("id", ""), ("max_power", ""), ("part_to_air", "0.6"), ("unit", "0"), ("central", ".F.")],
    "VENTING": [("id", ""), ("basic_air_change", ""), ("temp_factor", "0"), ("temp_power", "0.5"),
                ("wind_factor", "0"), ("max_air_change", ""), ("natvent", "0"), ("max_wind", "0"),
                ("has_venting_geometry", NULL), ("sensor", NULL)],
    "VENTING_CTRL": [("id", ""), ("set_point", "24"), ("factor", "1"), ("set_point_co2", "0")],
    "VENTILATION": [("id", ""), ("max_heating_power", "10"), ("max_cooling_power", "0"), ("surface_temp", "5"),
                    ("max_humidifier_output", "0"), ("central_cool", ".F."), ("central_heat", ".F."),
                    ("has_input_fan", NULL), ("has_output_fan", NULL), ("has_recovery_unit", NULL),
                    ("air_source", NULL)],
    "FAN": [("id", ""), ("supply", ""), ("pressure_rise", "900"), ("efficiency", "0.7"), ("part_to_air", "0.5")],
    "RECOVERING_UNIT": [("id", ""), ("max_heat", "0.8"), ("min_heat", "0"), ("max_cool", "0"),
                        ("max_effectiveness", "0")],
    "ZONE_TEMP_CTRL": [("id", ""), ("part_of_nom_flow", "1"), ("min_air_temp", "17"), ("max_air_temp", "40"),
                       ("heating_set_point", "20"), ("cooling_set_point", "26"), ("inlet_air_hum", "0.007"),
                       ("inlet_zone", NULL)],
}
TEMPLATES["COOLING_CTRL"] = TEMPLATES["HEATING_CTRL"]  # cooling is controlled by a HEATING_CTRL

USAGE = {"hour": "9-17", "day": "1-5", "week": "", "month": "1-12"}      # Mon-Fri 8-17
ALWAYS = {"hour": "1-24", "day": "1-7", "week": "", "month": "1-12"}


@dataclass(frozen=True)
class Kind:
    system_type: str
    name: str                    # SYSTEM/id BSim gives a new system of this type
    component: str
    control: str
    when: dict
    required: dict = field(default_factory=dict)   # field -> what it is, for the error message
    time_id: str = "Work"


KINDS: dict[str, Kind] = {
    "people": Kind(".PEOP_SYS.", "PeopleLoad", "PEOPLE_LOAD", "DAY_PROFILE", USAGE,
                   {"number_of_people": "number of people in the zone"}),
    "equipment": Kind(".EQUIP_SYS.", "Equipment", "EQUIPMENT", "DAY_PROFILE", USAGE,
                      {"heat_load": "kW for the whole zone"}),
    "lighting": Kind(".LIGHT_SYS.", "Lighting", "LIGHTING", "LIGHT_CTRL", USAGE,
                     {"general": "general lighting, kW for the whole zone"}),
    "infiltration": Kind(".INFILT_SYS.", "Infiltration", "INFILTRATION", "DAY_PROFILE", ALWAYS,
                         {"basic_air_change": "air changes per hour (h-1)"}, "AllYear"),
    "heating": Kind(".HEAT_SYS.", "Heating", "HEATING", "HEATING_CTRL", ALWAYS,
                    {"max_power": "kW (unit=0) or W/m2 floor (unit=1)"}, "AllYear"),
    "cooling": Kind(".COOL_SYS.", "Cooling", "COOLING", "HEATING_CTRL", ALWAYS,
                    {"max_power": "kW, negative (e.g. -2)"}, "AllYear"),
    "venting": Kind(".VENTING_SYS.", "Venting", "VENTING", "VENTING_CTRL", USAGE,
                    {"basic_air_change": "air changes per hour (h-1) when venting"}),
    "ventilation": Kind(".VENTILATION_SYS.", "Ventilation", "VENTILATION", "ZONE_TEMP_CTRL", USAGE,
                        {"supply": "supply air in m3/s (FAN/supply, e.g. 0.05 = 50 l/s)"}),
}

ALIASES = {
    "people": "people", "person": "people", "personer": "people", "persons": "people", "peop_sys": "people",
    "people_load": "people",
    "equipment": "equipment", "udstyr": "equipment", "equip_sys": "equipment",
    "lighting": "lighting", "light": "lighting", "lys": "lighting", "belysning": "lighting", "light_sys": "lighting",
    "infiltration": "infiltration", "infilt_sys": "infiltration",
    "heating": "heating", "heat": "heating", "varme": "heating", "opvarmning": "heating", "heat_sys": "heating",
    "cooling": "cooling", "cool": "cooling", "køling": "cooling", "koeling": "cooling", "cool_sys": "cooling",
    "venting": "venting", "udluftning": "venting", "venting_sys": "venting",
    "ventilation": "ventilation", "mekanisk ventilation": "ventilation", "ventilation_sys": "ventilation",
}
NOT_SUPPORTED = ("mixing, moisture load, shading, shutter, window opening, floor heating and heat pump: "
                 "copy one from another model or make it in BSim")


def kind_of(name: str) -> tuple[str, Kind]:
    key = ALIASES.get(name.strip().lower().strip("."))
    if key is None:
        raise ModelError(f"Unknown system kind '{name}'; use one of {sorted(KINDS)} ({NOT_SUPPORTED})")
    return key, KINDS[key]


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

    def layout(self, tag: str, template: str | None = None) -> list[tuple[str, str]]:
        """Fields and defaults of a new object. When the model already holds objects of this type,
        their field list is kept; a field the template does not know takes that object's value
        (it is BSim's default for the version the model comes from)."""
        base = dict(TEMPLATES[template or tag])
        other = next((o for o in self.m.objects(tag) if o.get("rid") not in self.added), None)
        if other is None:
            return list(base.items())
        return [(f.tag, base.get(f.tag, f.text or "")) for f in other if isinstance(f.tag, str)]

    def new(self, tag: str, values: dict[str, str], template: str | None = None) -> etree._Element:
        el = etree.Element(tag, rid=f"#{self.m._next_rid()}")
        for name, default in self.layout(tag, template):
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


def _zone(m: Model, key: str):
    found = m.find(key)
    if len(found) > 1:
        zones = [e for e in found if e.tag == "THERMAL_ZONE"]
        found = zones or found
    if len(found) != 1:
        raise ModelError(f"No single zone '{key}'" if not found else
                         f"'{key}' names {len(found)} objects; use the zone's reference (#n)")
    el = found[0]
    if el.tag == "ROOM":
        zones = [z for z in m.objects("THERMAL_ZONE") if el.get("rid") in field_text(z, "composed_of").split()]
        if len(zones) != 1:
            raise ModelError(f"Room '{key}' belongs to no single thermal zone; give the zone")
        el = zones[0]
    if el.tag != "THERMAL_ZONE":
        raise ModelError(f"'{key}' is a {el.tag}, not a thermal zone")
    return el


def _ref(m: Model, value: str, what: str) -> str:
    v = value.strip()
    if v in ("", NULL):
        return NULL
    if REF_LIST.match(v) and len(v.split()) == 1:
        if m.by_rid(v) is None:
            raise ModelError(f"{what}: no object {v}")
        return v
    found = m.find(v)
    if len(found) != 1:
        raise ModelError(f"{what}: '{v}' names {len(found)} objects; give the reference (#n)")
    return found[0].get("rid")


def _check_value(where: str, default: str, value: str) -> str:
    # a field without default (number_of_people, heat_load, max_power, supply, ...) is a number too
    if value_kind(default) in ("number", "empty") and value_kind(value) != "number":
        raise ModelError(f"{where} is a number; '{value}' is not (use a decimal point)")
    if value_kind(default) == "enum" and value not in (".T.", ".F."):
        raise ModelError(f"{where} is .T. or .F.; '{value}' is not")
    return value


REF_NAMES = {"sensor", "people_type", "air_source", "inlet_zone", "has_venting_geometry"}


def _targets(kind: Kind) -> dict[str, str]:
    """The objects a new system of this kind consists of, by role -> template."""
    targets = {"component": kind.component, "control": "COOLING_CTRL" if kind.component == "COOLING" else kind.control}
    if kind.component == "PEOPLE_LOAD":
        targets["people"] = "PEOPLE"
    if kind.component == "VENTILATION":
        targets["fan"] = "FAN"
        targets["recovery"] = "RECOVERING_UNIT"
    return targets


def _route(kind: Kind, values: dict) -> dict[str, dict[str, str]]:
    """Split the caller's values over the objects that will be made. 'TAG/field' names one object;
    a bare field must belong to exactly one of them."""
    targets = _targets(kind)
    tag_of = {"PEOPLE_LOAD": "component", "EQUIPMENT": "component", "INFILTRATION": "component",
              "LIGHTING": "component", "HEATING": "component", "COOLING": "component", "VENTING": "component",
              "VENTILATION": "component", "DAY_PROFILE": "control", "LIGHT_CTRL": "control",
              "HEATING_CTRL": "control", "VENTING_CTRL": "control", "ZONE_TEMP_CTRL": "control",
              "PEOPLE": "people", "FAN": "fan", "RECOVERING_UNIT": "recovery"}
    out: dict[str, dict[str, str]] = {k: {} for k in targets}
    for key, v in (values or {}).items():
        if "/" in key:
            tag, name = key.split("/", 1)
            target = tag_of.get(tag.strip().upper())
            if target not in targets:
                raise ModelError(f"'{key}': this system has no {tag} (it has {sorted(set(targets.values()))})")
            hits = [target]
        else:
            name = key
            hits = [t for t, tag in targets.items() if name in dict(TEMPLATES[tag])]
        name = name.strip()
        if not hits or name not in dict(TEMPLATES[targets[hits[0]]]):
            allowed = sorted({f for tag in targets.values() for f, _ in TEMPLATES[tag] if f not in ("id", "protect")})
            raise ModelError(f"'{key}' is not a field of this system; fields: {allowed}")
        if len(hits) > 1:
            raise ModelError(f"'{key}' is a field of {[targets[h] for h in hits]}; write it as TAG/{name}")
        if name == "id":
            raise ModelError("Name the system with the name argument, not with an id value")
        out[hits[0]][name] = _text(v)
    return out


def add_system(m: Model, zone_key: str, kind_name: str, values: dict | None = None, *,
               hours: str | None = None, days: str | None = None, months: str | None = None,
               weeks: str | None = None, profile: str | None = None, name: str | None = None,
               also_if_present: bool = False) -> tuple[Builder, dict]:
    key, kind = kind_of(kind_name)
    zone = _zone(m, zone_key)
    zid = field_text(zone, "id")
    b = Builder(m)
    routed = _route(kind, values or {})

    for target, vals in routed.items():
        tag = _targets(kind)[target]
        tmpl = dict(TEMPLATES[tag])
        for f, v in vals.items():
            vals[f] = _ref(m, v, f) if f in REF_NAMES else _check_value(f"{tag}/{f}", tmpl[f], v)
    comp_values = routed["component"]
    notes: list[str] = []

    # what the zone already has of this kind
    same = [s for s in m.refs(zone, "has_service")
            if s.tag == "SYSTEM" and field_text(s, "system_type") == kind.system_type]
    complete = [s for s in same if field_text(s, "has_component") not in ("", NULL)]
    if complete and not also_if_present:
        s = complete[0]
        comp = next(iter(m.refs(s, "has_component")), None)
        if comp is not None and comp.tag == "PEOPLE_LOAD" and field_text(comp, "people_type") in ("", NULL):
            return b, _repair_people(m, b, zone, s, comp, routed, notes, any((hours, days, months, weeks, profile)))
        state = "active" if field_text(s, "active") == "1" else "inactive (switch it on with set_value active=1)"
        raise ModelError(f"Zone {zid} already has a {key} system: {m.label(s)}, {state}. Change its values with "
                         "set_value, or pass also_if_present=true to add a second one")
    placeholder = next((s for s in same if field_text(s, "has_component") in ("", NULL)
                        and len(m.referrers(s.get("rid"))) == 1), None)

    missing = [f"{f} ({what})" for f, what in kind.required.items()
               if f not in comp_values and f not in routed.get("fan", {})]
    if missing:
        raise ModelError(f"The {key} system needs {', '.join(missing)}; give it in values")

    if key == "cooling":
        mp = float(comp_values["max_power"])
        if mp >= 0:
            raise ModelError("COOLING/max_power is negative in BSim (e.g. -2 for 2 kW cooling)")
        routed["control"].setdefault("set_point", "26")
        routed["control"].setdefault("design_temp", "30")
        routed["control"].setdefault("te_min", "10")
        routed["control"].setdefault("min_power", comp_values["max_power"])  # full power at any outdoor temp
    if key == "venting":
        comp_values.setdefault("max_air_change", comp_values["basic_air_change"])

    # component and what it needs
    label = f"{kind.name}-{zid}"
    if key == "people":
        comp_values["people_type"] = _person_type(m, b, comp_values, routed["people"], zid, notes)
    if key == "ventilation":
        fan = routed["fan"]
        comp_values["has_input_fan"] = b.new("FAN", fan).get("rid")
        comp_values["has_output_fan"] = b.new("FAN", fan).get("rid")
        comp_values["has_recovery_unit"] = b.new("RECOVERING_UNIT", routed["recovery"]).get("rid")
        notes.append("Balanced: supply and exhaust fan get the same values; set has_output_fan or "
                     "has_recovery_unit to $ with set_value to remove them. Only the last active "
                     "ventilation system of a zone counts in BSim.")
    if key == "infiltration":
        notes.append("Only the last active infiltration system of a zone counts in BSim.")
    comp = b.new(kind.component, {**comp_values, "id": label})

    # control and time
    ctrl_values = dict(routed["control"])
    if kind.control == "DAY_PROFILE" and profile:
        ctrl_values["hour"] = _check_profile(profile)
    elif profile:
        raise ModelError(f"A {key} system is controlled by {kind.control}, not a day profile; leave profile out")
    ctrl = b.new(kind.control, {**ctrl_values, "id": f"{kind.control.title().replace('_', '')}-{zid}"},
                 template="COOLING_CTRL" if key == "cooling" else None)
    when = dict(kind.when)
    for f, v in (("hour", hours), ("day", days), ("month", months), ("week", weeks)):
        if v is not None:
            when[f] = _check_tokens(f, str(v))
    td = next((t for t in m.objects("TIME_DEFINITION") if all(field_text(t, f) == v for f, v in when.items())), None)
    if td is None:
        td = b.new("TIME_DEFINITION", {**when, "id": kind.time_id if (hours, days, months, weeks) == (None,) * 4
                                       else f"Tid-{label}"})
        if not TimeDef.of(td).ever_active:
            raise ModelError("The time definition would never be active (BSim needs hours, days and months or weeks)")

    # schedule and system
    if placeholder is not None:
        system = placeholder
        scheds = m.refs(system, "has_schedule")
        empty = [sc for sc in scheds if field_text(sc, "has_control") in ("", NULL)
                 and field_text(sc, "has_time_definition") in ("", NULL)
                 and len(m.referrers(sc.get("rid"))) == 1]
        if empty:
            sc = empty[0]
            b.set(sc, "has_control", ctrl.get("rid"))
            b.set(sc, "has_time_definition", td.get("rid"))
        else:
            sc = b.new("SCHEDULE", {"has_control": ctrl.get("rid"), "has_time_definition": td.get("rid")})
        keep = [s.get("rid") for s in scheds if s not in empty]
        b.set(system, "has_schedule", " ".join([sc.get("rid"), *[r for r in keep if r != sc.get("rid")]]))
        for extra in empty[1:]:
            b.remove(extra)
        b.set(system, "has_component", comp.get("rid"))
        b.set(system, "active", "1")
        if name:
            b.set(system, "id", name)
    else:
        sc = b.new("SCHEDULE", {"has_control": ctrl.get("rid"), "has_time_definition": td.get("rid")})
        system = b.new("SYSTEM", {"id": name or kind.name, "active": "1", "has_component": comp.get("rid"),
                                  "has_schedule": sc.get("rid"), "system_type": kind.system_type})
        b.set(zone, "has_service", " ".join([*field_text(zone, "has_service").split(), system.get("rid")]))

    shown = lambda el: {f.tag: f.text for f in el if isinstance(f.tag, str) and f.tag != "id"}
    out = {
        "zone": m.label(zone),
        "system": m.label(system),
        "kind": key,
        "filled_placeholder": placeholder is not None,
        "component": {"object": m.label(comp), **shown(comp)},
        "control": {"object": m.label(ctrl), **shown(ctrl)},
        "time": {"object": m.label(td), "reused": td.get("rid") not in b.added,
                 **{f: field_text(td, f) for f in ("hour", "day", "week", "month")}},
        "defaults_used": sorted(f for f, _ in TEMPLATES[kind.component]
                                if f not in comp_values and f not in ("id",) and f not in kind.required),
    }
    if (hours, days, months, weeks) == (None,) * 4:
        notes.append("Time: " + ("Mon-Fri 8-17 (hours 9-17); set the room type's usage time with hours/days"
                                 if kind.when is USAGE else "all year, every hour"))
    if notes:
        out["notes"] = notes
    return b, out


def _person_type(m: Model, b: Builder, comp_values: dict, people: dict, zid: str, notes: list[str]) -> str:
    """The PEOPLE a people load points at: the one named, a new one from the given fields, the
    model's own (the one people loads use, else the first), or BSim 8.26's standard person."""
    if "people_type" in comp_values and comp_values["people_type"] != NULL:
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


def _repair_people(m: Model, b: Builder, zone, system, comp, routed: dict, notes: list[str],
                   timing: bool) -> dict:
    """A people system without person type (people_type = $): BSim then counts 0 W, 0 CO2 and 0
    moisture from the people. Give it one; the rest of the system stays as it is."""
    if routed["control"] or timing:
        raise ModelError(f"{m.label(system)} exists but has no person type; this call only gives it one. "
                         "Change its schedule afterwards with set_schedule")
    comp_values = routed["component"]
    rid = _person_type(m, b, comp_values, routed["people"], field_text(zone, "id"), notes)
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
