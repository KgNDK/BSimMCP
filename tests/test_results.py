import pytest

from bsim_mcp.adapter import results as R
from conftest import REPO

FIXTURE = REPO / "tests" / "data" / "results_48h_Testroom.txt"  # first 48 h of a real BSimCLI run (not test*.txt: pytest would collect it as a doctest)


@pytest.fixture(scope="module")
def res():
    return R.read_results(FIXTURE)


def test_reads_time_and_columns(res):
    assert res.hours == 48
    assert res.times[0] == (2011, 1, 1, 1)
    assert res.times[-1] == (2011, 1, 2, 24)
    assert len(res.columns) == 35  # 39 header cells minus Year/Month/Day/Hour
    assert res.period == {"first": "2011-01-01 h1", "last": "2011-01-02 h24", "hours": 48}


def test_parses_column_names_with_degree_sign(res):
    top = next(c for c in res.columns if c.name == "Top(ThermalZone183)°C")
    assert (top.variable, top.object, top.unit, top.kind) == ("Top", "ThermalZone183", "°C", "temperature")
    assert "Construction6" in res.objects()
    assert {"Top", "qSunIn", "qFaceBal"} <= set(res.variables())


def test_decimal_comma_values(res):
    top = next(c for c in res.columns if c.name == "Top(ThermalZone183)°C")
    assert top.values[0] == 6.00 and top.values[1] == 5.84


def test_temperature_stats_and_hours_above(res):
    s = R.summarize(res, variable="Top", obj="ThermalZone183", thresholds=(5.5, 26))
    stats = s["objects"]["ThermalZone183"]["Top"]
    # expected values computed independently with the csv module
    assert stats["min"] == 3.79 and stats["max"] == 6.06 and stats["mean"] == 5.242
    assert stats["hours_above"] == {"5.5": 22, "26": 0}


def test_power_stats_are_energy_sums(res):
    s = R.summarize(res, variable="qConvGap", obj="ThermalZone183")
    stats = s["objects"]["ThermalZone183"]["qConvGap"]
    assert stats["unit"] == "kW"
    assert stats["sum_kWh"] == pytest.approx(0.8, abs=0.05)
    assert stats["negative_kWh"] == pytest.approx(-0.8, abs=0.05)


def test_all_zero_columns_are_listed_not_summarized(res):
    s = R.summarize(res, obj="ThermalZone183")["objects"]["ThermalZone183"]
    assert s["zero_all_period"] == ["qHeatBal"] and "qHeatBal" not in s
    assert "Top" in s and "qConvGap" in s


def test_filters_are_case_insensitive(res):
    s = R.summarize(res, variable="top")
    assert set(s["objects"]) == {"ThermalZone183", "ThermalZone351"}


def test_missing_file_and_wrong_header(tmp_path):
    with pytest.raises(R.ResultsError, match="not found"):
        R.read_results(tmp_path / "x.txt")
    bad = tmp_path / "bad.txt"
    bad.write_text("a\tb\n1\t2\n", encoding="cp1252")
    with pytest.raises(R.ResultsError, match="expected"):
        R.read_results(bad)
