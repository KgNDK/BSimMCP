"""BSim schedules: TIME_DEFINITION, DAY_PROFILE, the calendar, and which control a system uses
in a given hour. Ported from BSim (read only), see docs/bsim-systems.md:

- TIME_DEFINITION fields are lists like "9-17 20" (CompactTime::Set, DISMDL/SYST.cpp:83-98).
  Value n sets bit n-1; the simulation tests 0-based month/week/day/hour, so token n means
  month n, week n, weekday n (1 = Monday) and hour n = the hour ending at n:00 (results 'Hour' n).
  A range n0-n1 with n1 < n0 is empty. Active = hour and day and (month or week) match;
  with neither month nor week the definition never matches (SYST.cpp:68-81, 279-289).
- DAY_PROFILE "50%1-24 100%9-15": later entries overwrite, unnamed hours are 0 %, values over
  100 are clipped, a range may wrap past midnight (SYST.cpp:440-478). An id starting '@!-' is negative.
- SYSTEM.has_schedule is ordered: the first SCHEDULE whose TIME_DEFINITION matches wins; none
  matching means the system is off that hour (SYST.cpp:323-342).
- Calendar::wDay (DISMDL/SIT2.cpp:100-166) for weeks and weekdays.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache

from bsim_mcp.adapter.model import Model, field_text

NUM = re.compile(r"\d+")


def parse_set(text: str, top: int) -> frozenset[int]:
    """'9-17 20' -> {9..17, 20}, as CompactTime::Set (no wrap-around)."""
    out: set[int] = set()
    for m in re.finditer(r"(\d+)\s*(?:-\s*(\d+))?", text or ""):
        n0 = int(m.group(1))
        n1 = int(m.group(2)) if m.group(2) else n0
        out.update(k for k in range(n0, n1 + 1) if 1 <= k <= top)
    return frozenset(out)


@dataclass(frozen=True)
class TimeDef:
    id: str
    hours: frozenset[int]
    days: frozenset[int]
    weeks: frozenset[int]
    months: frozenset[int]

    @classmethod
    def of(cls, el) -> "TimeDef":
        return cls(field_text(el, "id"), parse_set(field_text(el, "hour"), 24), parse_set(field_text(el, "day"), 7),
                   parse_set(field_text(el, "week"), 53), parse_set(field_text(el, "month"), 12))

    @classmethod
    def of_text(cls, hour: str = "", day: str = "", week: str = "", month: str = "", id: str = "") -> "TimeDef":
        return cls(id, parse_set(hour, 24), parse_set(day, 7), parse_set(week, 53), parse_set(month, 12))

    @property
    def ever_active(self) -> bool:
        return bool(self.hours and self.days and (self.months or self.weeks))

    def matches(self, month: int, week: int, weekday: int, hour: int) -> bool:
        return (hour in self.hours and weekday in self.days
                and (month in self.months or week in self.weeks))


def parse_profile(text: str) -> list[float]:
    """'100%9-12 100%14-17' -> 24 percentages (index 0 = hour 1)."""
    prof = [0.0] * 24
    pct = None
    for m in re.finditer(r"(\d+)\s*%|(\d+)\s*(?:-\s*(\d+))?", text or ""):
        if m.group(1) is not None:
            pct = min(100.0, float(m.group(1)))
            continue
        if pct is None:
            continue
        n1 = int(m.group(2))
        n2 = int(m.group(3)) if m.group(3) else n1
        if not (1 <= n1 <= 24 and 1 <= n2 <= 24):
            continue
        hours = range(n1, n2 + 1) if n2 >= n1 else [*range(n1, 25), *range(1, n2 + 1)]
        for h in hours:
            prof[h - 1] = pct
    return prof


def profile_of(el) -> list[float]:
    sign = -1.0 if field_text(el, "id").startswith("@!-") else 1.0
    return [sign * p for p in parse_profile(field_text(el, "hour"))]


@lru_cache(maxsize=8)
def _week1(year: int) -> int:
    t = 5
    y = (year - 1989) % 28
    for k in range(1, y + 1):
        t -= 1 if k % 4 else 2
        if t < 1:
            t += 7
    return t - 4


def week_and_weekday(d: date) -> tuple[int, int]:
    """Calendar::wDay: (week 1-53, weekday 1-7) for a date."""
    m = d.timetuple().tm_yday - _week1(d.year)
    if m < 1:
        return 53, m + 7
    return (m - 1) // 7 + 1, (m - 1) % 7 + 1


@dataclass(frozen=True)
class Hour:
    month: int
    day: int
    week: int
    weekday: int
    hour: int  # 1-24, the hour ending at hour:00


def year_hours(year: int, first: date | None = None, last: date | None = None) -> list[Hour]:
    d = first or date(year, 1, 1)
    last = last or date(year, 12, 31)
    out = []
    while d <= last:
        w, wd = week_and_weekday(d)
        out += [Hour(d.month, d.day, w, wd, h) for h in range(1, 25)]
        d += timedelta(days=1)
    return out


@dataclass
class Schedule:
    time: TimeDef
    control: object  # lxml element (DAY_PROFILE, HEATING_CTRL, ...) or None


def schedules_of(model: Model, system) -> list[Schedule]:
    out = []
    for s in model.refs(system, "has_schedule"):
        t = model.refs(s, "has_time_definition")
        c = model.refs(s, "has_control")
        if t:
            out.append(Schedule(TimeDef.of(t[0]), c[0] if c else None))
    return out


def control_at(schedules: list[Schedule], h: Hour):
    """The control in force this hour, or None when the system is off."""
    for s in schedules:
        if s.time.matches(h.month, h.week, h.weekday, h.hour):
            return s.control
    return None


def simulation_year(model: Model) -> int:
    m = NUM.match(model.project().get("start", "") or "")
    return int(m.group()) if m else 2011
