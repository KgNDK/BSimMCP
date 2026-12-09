"""Reading and changing a system's schedules in plain terms. The time rules are in schedules.py
(ported from BSim, docs/bsim-systems.md); this module describes them and edits them safely:
an object shared with another system or schedule is copied first, so only the chosen system
changes."""

from __future__ import annotations

import re
from datetime import date, timedelta

from bsim_mcp.adapter.model import Model, ModelError, SYSTEM_TYPES, field_text
from bsim_mcp.adapter.schedules import (Hour, TimeDef, control_at, parse_profile, profile_of, schedules_of,
                                        simulation_year, week_and_weekday, year_hours)

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TOP = {"hour": 24, "day": 7, "week": 53, "month": 12}
TOKENS = re.compile(r"^\s*(\d+(\s*-\s*\d+)?)(\s+\d+(\s*-\s*\d+)?)*\s*$")
PROFILE = re.compile(r"^\s*(\d+(\.\d+)?\s*%\s*(\d+(\s*-\s*\d+)?\s*)+)+$")
CONTROL_SKIP = {"id", "protect", "sensor"}


# ---- describing ---------------------------------------------------------------------------------

def _clock(tokens: str) -> str:
    """BSim hour numbers -> clock times: '9-17' -> '08-17' (hour n is (n-1):00-n:00)."""
    out = []
    for m in re.finditer(r"(\d+)\s*(?:-\s*(\d+))?", tokens or ""):
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        out.append(f"{a - 1:02d}-{b:02d}")
    return " ".join(out)


def _day_names(days) -> str:
    runs, out = [], []
    for d in sorted(days):
        if runs and d == runs[-1][1] + 1:
            runs[-1][1] = d
        else:
            runs.append([d, d])
    for a, b in runs:
        out.append(DAYS[a - 1] if a == b else f"{DAYS[a - 1]}-{DAYS[b - 1]}")
    return ",".join(out)


def time_text(td) -> str:
    t = TimeDef.of(td)
    parts = [f"days {field_text(td, 'day') or '-'}" + (f" ({_day_names(t.days)})" if t.days else ""),
             f"hours {field_text(td, 'hour') or '-'} (clock {_clock(field_text(td, 'hour'))})"]
    if field_text(td, "month"):
        parts.append(f"months {field_text(td, 'month')}")
    if field_text(td, "week"):
        parts.append(f"weeks {field_text(td, 'week')}")
    text = ", ".join(parts)
    if not t.ever_active:
        text += "; NEVER ACTIVE (no hours/days, or neither months nor weeks)"
    elif t.months and t.weeks:
        text += ("; NOTE: months OR weeks match" + (" - weeks 1-53 make it active all year, whatever the months"
                                                     if len(t.weeks) >= 53 else ""))
    return text


def control_text(c) -> str:
    if c is None:
        return "no control"
    if c.tag == "DAY_PROFILE":
        neg = " (negative: id starts with '@!-')" if field_text(c, "id").startswith("@!-") else ""
        return f"DAY_PROFILE {field_text(c, 'id')}: {field_text(c, 'hour')}{neg}"
    vals = " ".join(f"{f.tag}={(f.text or '').strip()}" for f in c
                    if isinstance(f.tag, str) and f.tag not in CONTROL_SKIP and (f.text or "").strip())
    return f"{c.tag} {field_text(c, 'id')}: {vals}"


def _users(m: Model) -> dict[str, set[str]]:
    """rid of SCHEDULE / TIME_DEFINITION / control -> rids of the systems that use it."""
    out: dict[str, set[str]] = {}
    for s in m.objects("SYSTEM"):
        for sc in m.refs(s, "has_schedule"):
            out.setdefault(sc.get("rid"), set()).add(s.get("rid"))
            for f in ("has_time_definition", "has_control"):
                for o in m.refs(sc, f):
                    out.setdefault(o.get("rid"), set()).add(s.get("rid"))
    return out


def _zone_of(m: Model) -> dict[str, str]:
    return {s.get("rid"): field_text(z, "id") for z in m.objects("THERMAL_ZONE") for s in m.refs(z, "has_service")}


def operation(m: Model, system, hours: list[Hour]) -> dict:
    scheds = schedules_of(m, system)
    on, full = 0, 0.0
    prof: dict = {}
    for h in hours:
        c = control_at(scheds, h)
        if c is None:
            continue
        if c.tag == "DAY_PROFILE":
            if c not in prof:
                prof[c] = profile_of(c)
            p = prof[c][h.hour - 1]
            if p:
                on += 1
                full += abs(p) / 100
        else:
            on += 1
            full += 1
    out = {"hours_on": on}
    if prof:
        out["full_load_hours"] = round(full)
    return out


def system_summary(m: Model, system, hours: list[Hour], users=None, zones=None) -> dict:
    users = users if users is not None else _users(m)
    zones = zones if zones is not None else _zone_of(m)
    comp = next(iter(m.refs(system, "has_component")), None)
    lines = []
    for i, sc in enumerate(m.refs(system, "has_schedule"), 1):
        td = next(iter(m.refs(sc, "has_time_definition")), None)
        c = next(iter(m.refs(sc, "has_control")), None)
        line = {"n": i, "when": time_text(td) if td is not None else "NO TIME DEFINITION",
                "control": control_text(c)}
        shared = set()
        for o in (sc, td, c):
            if o is not None:
                shared |= users.get(o.get("rid"), set()) - {system.get("rid")}
        if shared:
            line["shared_with"] = sorted(m.label(m.by_rid(r)) for r in shared)[:5]
        lines.append(line)
    out = {"system": m.label(system), "zone": zones.get(system.get("rid"), "(no zone)"),
           "type": SYSTEM_TYPES.get(field_text(system, "system_type"), field_text(system, "system_type")),
           "active": field_text(system, "active") != "0",
           "component": m.label(comp) if comp is not None else None, "schedules": lines,
           **operation(m, system, hours)}
    if len(lines) > 1:
        out["rule"] = "the first schedule whose time matches is used; no match = off"
    return out


def week_profile(m: Model, system, year: int, month: int) -> dict:
    """What the system does each hour of the first full week (Mon-Sun) of a month."""
    d = date(year, month, 1)
    while d.weekday() != 0:
        d += timedelta(days=1)
    scheds = schedules_of(m, system)
    out = {}
    for k in range(7):
        day = d + timedelta(days=k)
        week, wd = week_and_weekday(day)
        vals = []
        for hr in range(1, 25):
            c = control_at(scheds, Hour(day.month, day.day, week, wd, hr))
            if c is None:
                vals.append("off")
            elif c.tag == "DAY_PROFILE":
                p = profile_of(c)[hr - 1]
                vals.append("off" if p == 0 else f"{p:g}%")
            else:
                vals.append(field_text(c, "id") or c.tag)
        runs, start = [], 0
        for hr in range(1, 25):
            if hr == 24 or vals[hr] != vals[start]:
                runs.append(f"{start:02d}-{hr:02d} {vals[start]}")
                start = hr
        out[f"{DAYS[k]} {day.isoformat()} (BSim week {week})"] = ", ".join(runs)
    return out


def describe(m: Model, system=None, zone: str | None = None, month: int | None = None) -> dict:
    year = simulation_year(m)
    hours = year_hours(year)
    users, zones = _users(m), _zone_of(m)
    if system is not None:
        out = system_summary(m, system, hours, users, zones)
        out["week"] = week_profile(m, system, year, month or 1)
        if month is None:
            jul = week_profile(m, system, year, 7)
            if list(jul.values()) != list(out["week"].values()):
                out["week_july"] = jul
        return {"year": year, **out}
    systems = []
    for z in m.objects("THERMAL_ZONE"):
        if zone and field_text(z, "id") != zone and z.get("rid") != zone:
            continue
        for s in m.refs(z, "has_service"):
            if field_text(s, "active") == "0":
                continue
            r = system_summary(m, s, hours, users, zones)
            r.pop("rule", None)
            systems.append(r)
    if zone and not systems:
        raise ModelError(f"No zone '{zone}' with active systems")
    return {"year": year, "systems": systems}


# ---- changing -----------------------------------------------------------------------------------

def _check_tokens(field: str, value: str) -> str:
    v = " ".join(value.split())
    if v == "":
        if field in ("hour", "day"):
            raise ModelError(f"{field} cannot be empty (the schedule would never be active)")
        return v
    if not TOKENS.match(v):
        raise ModelError(f"{field} '{value}': use numbers and ranges like '9-17' or '1-4 10-12'")
    for m in re.finditer(r"(\d+)\s*(?:-\s*(\d+))?", v):
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if not (1 <= a <= TOP[field] and 1 <= b <= TOP[field]):
            raise ModelError(f"{field} '{value}': values must be 1-{TOP[field]}")
        if b < a:
            raise ModelError(f"{field} '{value}': range {a}-{b} runs backwards (BSim reads it as empty); "
                             "split it, e.g. '1-4 10-12'")
    return re.sub(r"\s*-\s*", "-", v)


def _check_profile(value: str) -> str:
    v = " ".join(value.split())
    if not PROFILE.match(v):
        raise ModelError(f"profile '{value}': use '<percent>%<hours>' items like '100%9-17' or '50%1-24 100%9-15'")
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%|(\d+)\s*(?:-\s*(\d+))?", v):
        if m.group(1) is not None:
            if float(m.group(1)) > 100:
                raise ModelError(f"profile '{value}': percentages above 100 are cut to 100 by BSim")
        elif not all(1 <= int(x) <= 24 for x in m.groups()[1:] if x):
            raise ModelError(f"profile '{value}': hours must be 1-24")
    if not any(parse_profile(v)):
        raise ModelError(f"profile '{value}' is 0 % in every hour; BSim refuses such a profile "
                         "('DayProfile never active', TSBI5/SIMBUILD.CPP:247-254)")
    return v


class Editor:
    """Edits on one model that keep track of what they add and change, for verification."""

    def __init__(self, m: Model):
        self.m = m
        self.added: set[str] = set()
        self.fields: set[tuple[str, str]] = set()
        self.copied: list[str] = []

    def _set(self, el, field: str, value: str) -> None:
        f = el.find(field)
        if (f.text or "") != value:
            f.text = value
            if el.get("rid") not in self.added:
                self.fields.add((el.get("rid"), field))

    def _copy(self, el, why: str):
        c = self.m.copy_object(el.get("rid"))
        self.added.add(c.get("rid"))
        self.copied.append(f"{self.m.label(el)} -> {c.get('rid')} ({why})")
        return c

    def _current(self, system, index: int, field: str):
        refs = field_text(system, "has_schedule").split()
        if not 1 <= index <= len(refs):
            raise ModelError(f"{self.m.label(system)} has {len(refs)} schedule(s); schedule must be 1-{len(refs)}")
        el = next(iter(self.m.refs(self.m.by_rid(refs[index - 1]), field)), None)
        if el is None:
            raise ModelError(f"Schedule {index} of {self.m.label(system)} has no {field}")
        return el

    def own_schedule(self, system, index: int):
        """The system's index-th SCHEDULE (1-based), copied first if another holder uses it."""
        m = self.m
        refs = field_text(system, "has_schedule").split()
        if not 1 <= index <= len(refs):
            raise ModelError(f"{m.label(system)} has {len(refs)} schedule(s); schedule must be 1-{len(refs)}")
        sc = m.by_rid(refs[index - 1])
        holders = [(o, f) for o, f in m.referrers(sc.get("rid"))]
        if len(holders) > 1 or refs.count(sc.get("rid")) > 1:
            c = self._copy(sc, "schedule shared")
            refs[index - 1] = c.get("rid")
            self._set(system, "has_schedule", " ".join(refs))
            sc = c
        return sc

    def own_part(self, sc, field: str):
        """The schedule's time definition or control, copied first if anything else uses it."""
        m = self.m
        el = next(iter(m.refs(sc, field)), None)
        if el is None:
            raise ModelError(f"{m.label(sc)} has no {field}")
        if len(m.referrers(el.get("rid"))) > 1:
            c = self._copy(el, f"{el.tag.lower()} shared with other schedules")
            self._set(sc, field, c.get("rid"))
            el = c
        return el

    def set_time(self, system, index: int, **values) -> None:
        values = {f: _check_tokens(f, str(v)) for f, v in values.items() if v is not None}
        current = self._current(system, index, "has_time_definition")
        if all(field_text(current, f) == v for f, v in values.items()):
            return  # nothing changes: copy nothing
        sc = self.own_schedule(system, index)
        td = self.own_part(sc, "has_time_definition")
        for field, v in values.items():
            self._set(td, field, v)
        if not TimeDef.of(td).ever_active:
            raise ModelError("The new time definition would never be active (BSim needs hours, days and "
                             "months or weeks)")

    def set_profile(self, system, index: int, profile: str) -> None:
        c = self._current(system, index, "has_control")
        if c.tag != "DAY_PROFILE":
            raise ModelError(f"Schedule {index} of {self.m.label(system)} uses "
                             f"{c.tag if c is not None else 'no control'}, not a DAY_PROFILE; change its "
                             "fields (e.g. set_point) with set_value")
        profile = _check_profile(profile)
        if field_text(c, "hour") == profile:
            return
        sc = self.own_schedule(system, index)
        c = self.own_part(sc, "has_control")
        self._set(c, "hour", profile)

    def close_weeks(self, system, weeks: str, year: int) -> list[str]:
        """Switch the system off in the given BSim weeks by taking them out of its time definitions
        (no matching schedule = off). A definition that covers the whole year (months 1-12 or weeks
        1-53) becomes weeks 1-53 minus the closed ones; one that never touches the closed weeks is
        left alone; partial months that overlap them cannot be written as one BSim definition and
        are refused. (A 0 % DAY_PROFILE placed first is not possible: BSim refuses a profile that is
        0 % in every hour.) Returns a note per schedule."""
        m = self.m
        closed = TimeDef.of_text(week=_check_tokens("week", weeks)).weeks
        closed_months = {d.month for d in _days(year) if week_and_weekday(d)[0] in closed}
        notes = []
        refs = field_text(system, "has_schedule").split()
        for i in range(1, len(refs) + 1):
            td = self._current(system, i, "has_time_definition")
            t = TimeDef.of(td)
            if not t.ever_active:
                continue
            if len(t.months) == 12 or len(t.weeks) >= 53:
                new_weeks = set(range(1, 54)) - closed
            elif not (t.weeks & closed) and not (t.months & closed_months):
                notes.append(f"schedule {i}: not active in those weeks, unchanged")
                continue
            elif not t.months:
                new_weeks = t.weeks - closed
            else:
                raise ModelError(f"Schedule {i} of {m.label(system)} runs in months {field_text(td, 'month')}, which "
                                 "overlap the closed weeks; BSim cannot express 'these months except those weeks' in "
                                 "one time definition. Change its months/weeks yourself (set_schedule weeks=..., "
                                 "months='') or close other weeks")
            if not new_weeks:
                raise ModelError(f"Schedule {i} of {m.label(system)} would never be active; remove it instead")
            sc = self.own_schedule(system, i)
            own = self.own_part(sc, "has_time_definition")
            self._set(own, "week", _ranges(new_weeks))
            self._set(own, "month", "")
            notes.append(f"schedule {i}: weeks {_ranges(new_weeks)}")
        if not self.fields and not self.added:
            raise ModelError(f"{m.label(system)} is not active in weeks {weeks}; nothing to close")
        return notes


def _ranges(nums) -> str:
    out, run = [], []
    for n in sorted(nums):
        if run and n == run[-1] + 1:
            run.append(n)
        else:
            if run:
                out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
            run = [n]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return " ".join(out)


def _days(year: int) -> list[date]:
    d, out = date(year, 1, 1), []
    while d.year == year:
        out.append(d)
        d += timedelta(days=1)
    return out

def weeks_as_dates(year: int, weeks: str) -> str:
    wanted = {w for m in re.finditer(r"(\d+)\s*(?:-\s*(\d+))?", weeks)
              for w in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)}
    days = [d for d in _days(year) if week_and_weekday(d)[0] in wanted]
    return f"{days[0].isoformat()} - {days[-1].isoformat()}" if days else "no days"
