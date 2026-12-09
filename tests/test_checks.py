from datetime import date, timedelta
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import checks, guidelines as G
from bsim_mcp.adapter import results as R
from bsim_mcp.adapter.model import Model
from bsim_mcp.adapter.schedules import TimeDef, parse_profile, parse_set, week_and_weekday

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
OFFICE = EXAMPLES / "Office2.disxml"
V8 = EXAMPLES / "Testroom_8.26.12.1.bsimxml"


def test_calendar_weekday_is_monday_first():
    for y in range(1995, 2035):
        for d in (date(y, 1, 1), date(y, 6, 15), date(y, 12, 31)):
            assert week_and_weekday(d)[1] == d.isoweekday()


def test_time_and_profile_parsing():
    assert parse_set("9-17 20", 24) == frozenset([*range(9, 18), 20])
    assert parse_set("17-9", 24) == frozenset()  # BSim: no wrap-around in time definitions
    assert not TimeDef("x", parse_set("1-24", 24), parse_set("1-7", 7), frozenset(), frozenset()).ever_active
    p = parse_profile("50%1-24 100%9-15")
    assert p[0] == 50 and p[8:15] == [100] * 7 and p[15] == 50
    assert parse_profile("100% 22-2")[:3] == [100, 100, 0] and parse_profile("150%1")[0] == 100


def test_office2_broken_references_are_found():
    d = server.check_model(str(OFFICE), {"ThermalZone246": "storrumskontor"})
    f = {x["tjek"]: x for x in d["zoner"][0]["fund"]}
    assert f["personer"]["status"] == "fejl" and "people_type = $" in f["personer"]["fund"]
    assert f["ventilation"]["status"] == "fejl" and "RECOVERING_UNIT" in f["ventilation"]["fund"]
    assert d["zoner"][0]["nøgletal"]["belysning_W_m2"] == pytest.approx(8.6, abs=0.1)
    assert {x["tjek"] for x in d["opsætning"]} == {"vejrfil", "periode", "CO₂ ude"}


def test_testroom_findings_and_missing_room_types():
    d = server.check_model(str(V8), {"ThermalZone183": "klasselokale"})
    z = d["zoner"][0]
    f = {x["tjek"]: x for x in z["fund"]}
    assert "over den øvre vintergrænse 24,5" in f["varmesætpunkt"]["fund"]
    assert sum(x["tjek"] == "inaktivt system" for x in z["fund"]) == 2
    assert d["ikke_tjekket"]["zoner"] == ["ThermalZone351"]
    assert not server.check_model(str(V8), {"ThermalZone183": "kælder"})["ok"]
    assert not server.check_model(str(V8), {"Zone9": "kontor"})["ok"]


def _results(temp_by_hour, co2=None):
    times, temps = [], []
    d = date(2011, 1, 1)
    while d.year == 2011:
        for h in range(1, 25):
            times.append((2011, d.month, d.day, h))
            temps.append(temp_by_hour(d, h))
        d += timedelta(days=1)
    cols = [R.Column("TopMean(ThermalZone183)°C", "TopMean", "ThermalZone183", "°C", temps)]
    return R.Results(Path("x"), times, cols)


def test_overtemperature_counting_and_holiday():
    m = Model.load(V8)
    zone = next(z for z in m.zones() if z.id == "ThermalZone183")
    hot_days = {date(2011, 7, 11) + timedelta(days=k) for k in range(5)}  # Mon-Fri, BSim week 28
    res = _results(lambda d, h: 27.5 if d in hot_days and 9 <= h <= 16 else 22.0)  # 40 h > 27
    c = checks.check_results(res, m, zone, "klasselokale")
    s = c["perioder"]["apr-okt"]
    assert (s["over_grænse"], s["over_grænse_plus_1"], s["status"]) == (40, 40, "fejl")  # 40 > 25
    assert c["perioder"]["nov-mar"]["status"] == "ok" and c["variabel"] == "TopMean"
    wk = week_and_weekday(date(2011, 7, 13))[0]
    h = checks.check_results(res, m, zone, "klasselokale", holiday_weeks=[wk])
    assert h["perioder"]["apr-okt"]["over_grænse"] == 0 and h["perioder"]["apr-okt"]["tilladt"] == [92, 22]


def test_rules_and_classes():
    assert G.Rules.of("Klasserum").room_type == "klasselokale"
    assert G.Rules.of("kontor", "skærpet").temperature["sommer"] == (22.5, 25.5)
    assert G.Rules.of("klasselokale", "skaerpet").klass == "standard+"
    with pytest.raises(ValueError):
        G.Rules.of("bolig", "minimum")


@pytest.mark.bsim
def test_real_run_check_results(real_cli, tmp_path):
    import shutil
    model = tmp_path / V8.name
    shutil.copy2(V8, model)
    r = server.run_simulation(str(model))
    assert r["ok"], r
    d = server.check_results(r["run_dir"], {"ThermalZone183": "kontor"}, sommerferie_uger=[28, 29, 30])
    z = d["zoner"][0]
    assert z["variabel"] == "TopMean" and z["perioder"]["apr-okt"]["tilladt"] == [76, 16]
    assert "co2" not in z  # no persons in the zone, so no usage time to judge CO2 in


def test_outdoor_co2_from_site():
    m = Model.load(V8)
    assert m.outdoor_co2() == 350  # carried over from an older model
    d = server.check_model(str(V8), {"ThermalZone183": "kontor"})
    assert any(f["tjek"] == "CO₂ ude" and "SITE/co2" in f["ret"] for f in d["opsætning"])
    m.set_value("/DIS2/SITE/co2", "0")
    assert m.outdoor_co2() == 400  # BSim's default
