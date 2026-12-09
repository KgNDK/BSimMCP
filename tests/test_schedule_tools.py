import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import cli
from bsim_mcp.adapter.model import Model
from bsim_mcp.adapter.results import read_results

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


@pytest.fixture
def office(tmp_path):
    for n in ("Office2.disxml", "SBIDATA.disdb"):
        shutil.copy2(EXAMPLES / n, tmp_path / n)
    return tmp_path / "Office2.disxml"


def test_describe_all_systems_in_words(office):
    d = server.describe_schedules(str(office))
    assert d["ok"] and d["year"] == 2011
    by = {s["system"]: s for s in d["systems"]}
    assert list(by) == ["#301 SYSTEM Heating", "#302 SYSTEM Lighting", "#303 SYSTEM PeopleLoad",
                        "#304 SYSTEM Venting", "#305 SYSTEM Ventilation"]
    heat = by["#301 SYSTEM Heating"]["schedules"]
    assert heat[0]["when"] == "days 1-5 (Mon-Fri), hours 4-17 (clock 03-17), months 1-4 10-12"
    assert "weeks 1-53 make it active all year" in heat[1]["when"]  # months OR weeks (SYST.cpp:285)
    people = by["#303 SYSTEM PeopleLoad"]
    assert people["hours_on"] == 1820 and people["full_load_hours"] == 1820  # profile 9-12,14-17 within 9-16
    assert people["schedules"][0]["shared_with"] == ["#302 SYSTEM Lighting", "#304 SYSTEM Venting"]
    assert "full_load_hours" not in by["#301 SYSTEM Heating"]


def test_describe_one_system_week(office):
    d = server.describe_schedules(str(office), "Heating")
    assert d["week"]["Mon 2011-01-03 (BSim week 1)"] == "00-03 Set back, 03-17 HeatingCtrl578, 17-24 Set back"
    assert d["week"]["Sat 2011-01-08 (BSim week 1)"] == "00-24 Set back"
    assert set(d["week_july"].values()) == {"00-24 Set back"}
    assert not server.describe_schedules(str(office), "SolarShading")["ok"]  # two systems share the name


def test_set_hours_copies_a_shared_time_definition(office):
    before = office.read_bytes()
    d = server.set_schedule(str(office), "PeopleLoad", hours="8-18")
    assert d["ok"], d
    assert office.read_bytes() == before
    assert d["copied"] == ["#698 TIME_DEFINITION Work -> #1112 (time_definition shared with other schedules)"]
    assert d["before"]["hours_on"] == 1820 and d["after"]["hours_on"] == 2080
    m = Model.load(d["output"])
    assert m.by_rid("#689").find("has_time_definition").text == "#1112"
    assert m.by_rid("#687").find("has_time_definition").text == "#698"  # lighting keeps the original
    assert m.by_rid("#698").find("hour").text == "9-16" and m.by_rid("#1112").find("hour").text == "8-18"


def test_set_profile_and_refusals(office):
    d = server.set_schedule(str(office), "PeopleLoad", profile="100%9-12 50%13-17")
    assert d["ok"] and d["after"]["full_load_hours"] == 1560, d  # (4 + 0.5*4) h * 260 days
    for kw, msg in [
        ({"profile": "100%9-12 100%14-17"}, "already has these values"),
        ({"profile": "0%1-24"}, "BSim refuses such a profile"),
        ({"profile": "150%9-17"}, "above 100"),
        ({"hours": "17-9"}, "runs backwards"),
        ({"hours": "9-25"}, "1-24"),
        ({"days": ""}, "cannot be empty"),
        ({"hours": "9-16"}, "already has these values"),
        ({"schedule": 2, "hours": "9-17"}, "schedule must be 1-1"),
    ]:
        r = server.set_schedule(str(office), "PeopleLoad", **kw)
        assert not r["ok"] and msg in r["error"], (kw, r)
    r = server.set_schedule(str(office), "Heating", profile="100%1-24")
    assert not r["ok"] and "not a DAY_PROFILE" in r["error"]
    r = server.set_schedule(str(office), "Ventilation", weeks="", months="")
    assert not r["ok"] and "never be active" in r["error"]
    assert sorted(p.name for p in office.parent.glob("*__v*")) == ["Office2__v2.disxml"]


def test_close_weeks(office):
    d = server.set_schedule(str(office), "Heating", close_weeks="28-31")
    assert d["ok"], d
    assert d["closed"] == "2011-07-11 - 2011-08-07"
    assert d["schedules_changed"] == ["schedule 1: not active in those weeks, unchanged",
                                      "schedule 2: weeks 1-27 32-53"]
    assert d["after"]["hours_on"] == 8760 - 28 * 24
    r = server.set_schedule(str(office), "Ventilation", close_weeks="1-53")
    assert not r["ok"] and "never be active" in r["error"]
    # partial months that overlap the closed weeks cannot be expressed
    summer = server.set_schedule(str(office), "Lighting", months="6-8")["output"]
    r = server.set_schedule(summer, "Lighting", close_weeks="28-31")
    assert not r["ok"] and "cannot express" in r["error"], r


@pytest.mark.bsim
def test_bsimcli_follows_changed_hours_and_closed_weeks(office):
    def light(path):
        r = server.run_simulation(str(path), variables=["qLighting"])
        assert r["ok"], r
        res = read_results(cli.find_results(Path(r["run_dir"])))
        col = next(c for c in res.columns if c.variable == "qLighting")
        return dict(zip(res.times, col.values))

    base = light(office)
    longer = light(server.set_schedule(str(office), "Lighting", hours="8-18")["output"])
    mon = lambda v, h: v[(2011, 1, 3, h)]
    assert [mon(base, h) > 0 for h in (8, 9, 16, 17)] == [False, True, True, False]  # '9-16' = 08-16
    assert [mon(longer, h) > 0 for h in (8, 17, 18, 19)] == [True, True, True, False]  # '8-18' = 07-18
    closed = light(server.set_schedule(str(office), "Lighting", close_weeks="28-31")["output"])
    inside = lambda t: (7, 11) <= (t[1], t[2]) <= (8, 7)
    assert sum(v for t, v in base.items() if inside(t)) > 10
    assert sum(v for t, v in closed.items() if inside(t)) == 0
    assert all(closed[t] == v for t, v in base.items() if not inside(t))
