import re
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import variables as V
from bsim_mcp.adapter.model import Model

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
V8 = EXAMPLES / "Testroom_8.26.12.1.bsimxml"
TS97STAT = Path(r"C:\Development\BSim\TSBI5\TS97STAT.CPP")


@pytest.fixture(scope="module")
def m():
    return Model.load(V8)


def test_short_names_expand_with_units(m):
    assert V.resolve(["Top"], m) == ["Top(ThermalZone183)°C", "Top(ThermalZone351)°C"]
    assert V.resolve(["ExtTmp"], m) == ["ExtTmp([Outdoor])°C"]
    assert V.resolve(["Outdoor" and "ExtTmp(Outdoor)"], m) == ["ExtTmp([Outdoor])°C"]
    assert V.resolve(["SurfTmp1(Construction6)", "NetSun(S1)kW", "T03(Construction6)"], m) == [
        "SurfTmp1(Construction6)°C", "NetSun(S1)kW", "T03(Construction6)°C"]
    assert V.resolve(["Top", "Top(ThermalZone183)"], m) == ["Top(ThermalZone183)°C", "Top(ThermalZone351)°C"]


@pytest.mark.parametrize("entry, hint", [
    ("Tzfloor", "TzFloor"),                 # the user guide's spelling
    ("SkyTemp", "SkyTmp"),
    ("Top(ThermalZone999)", "findes ikke i modellen"),
    ("SurfTmp1", "skal have et objekt"),
    ("NetSun(Construction6)", "construction"),
])
def test_wrong_names_are_refused_with_a_hint(m, entry, hint):
    with pytest.raises(V.VariableError, match=hint):
        V.resolve([entry], m)


def test_default_list(m):
    names = V.resolve(V.DEFAULT_VARIABLES, m)
    assert len(names) == 17 and names[-1] == "ExtTmp([Outdoor])°C"


@pytest.mark.skipif(not TS97STAT.is_file(), reason="BSim source not available")
def test_catalogue_matches_bsim_source():
    text = TS97STAT.read_text(encoding="cp1252")
    tables = re.split(r"StatParm \w+::param\[\] =", text)[1:]
    names = [re.findall(r'_T\("(\w+)"\)', t.split("};")[0]) for t in tables]
    # The catalogue follows the installed BSim. The BSim checkout may be newer (TopMin/TopMax came
    # after 8.26.12.1): a name only in the source must then be missing from the installed tsbi5.dll.
    import os
    dll = Path(os.environ.get("BSIM_CLI_PATH", "")).parent / "tsbi5.dll"
    installed = dll.read_bytes() if os.environ.get("BSIM_CLI_PATH") and dll.is_file() else None
    for group, src in zip(("outdoor", "zone", "construction", "windoor"), names):
        ours, src = set(V.GROUPS[group][1]), set(src)
        assert ours <= src, (group, ours - src)
        if installed is not None:
            assert not [n for n in src - ours if n.encode() + b"\x00" in installed], group


def test_list_result_variables_tool():
    d = server.list_result_variables(str(V8))
    assert d["ok"] and d["groups"]["outdoor"]["objects"] == ["[Outdoor]"]
    assert "Top" in d["groups"]["zone"]["variables"] and "S1" in d["groups"]["windoor"]["objects"]
    z = server.list_result_variables(group="zone")["groups"]["zone"]
    assert z["variables"]["Top"].startswith("°C")
    assert not server.list_result_variables(group="rooms")["ok"]
