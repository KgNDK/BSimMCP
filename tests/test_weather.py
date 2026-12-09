import shutil
import struct
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import weather as W
from bsim_mcp.adapter.model import Model

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
V8 = "Testroom_8.26.12.1.bsimxml"
ZONES = {"ThermalZone183": "kontor", "ThermalZone351": "kontor"}


def dry(path: Path, fmt: str, ident: str, lat: float, lon: float, tz: float = 1.0, alt: float = 0.0,
        days: int = 365) -> Path:
    """A weather file with the header layout of DISMDL/SIT2.h and empty day records."""
    if fmt == "old":
        head = ident.encode("latin-1").ljust(16, b"\0") + struct.pack("<2d", lat, (lon - 15) * 4)
        rec = 242
    else:
        head = fmt.encode() + b"\0" + ident.encode("latin-1").ljust(32, b"\0") + b"\0" * 3
        head += struct.pack("<4d", lat, lon, tz, alt)
        rec = 386 if fmt == "@DXY" else 290
    body = b""
    for k in range(days):
        m, d = divmod(k, 28)  # any month*32+day pattern will do for the reader
        body += struct.pack("<h", (m % 12 + 1) * 32 + d + 1).ljust(rec, b"\0")
    path.write_bytes(head + body)
    return path


@pytest.fixture
def room(tmp_path):
    shutil.copy2(EXAMPLES / V8, tmp_path / V8)
    return tmp_path / V8


@pytest.mark.parametrize("fmt", ["@DXY", "@DRY", "old"])
def test_read_header_all_formats(tmp_path, fmt):
    h = W.read_header(dry(tmp_path / "x.dry", fmt, "Station", 56.25, 10.5, 1.0, 12.0 if fmt != "old" else 0.0))
    assert (h["station"], h["latitude"], h["longitude"], h["time_zone"], h["days"]) == ("Station", 56.25, 10.5, 1.0, 365)
    assert h["format"] == fmt and h["first"] == "1.1"
    (tmp_path / "bad.dry").write_bytes(b"hello world" * 10)
    with pytest.raises(W.WeatherError):
        W.read_header(tmp_path / "bad.dry")


def test_set_weather_updates_location_like_the_gui(room):
    f = dry(room.parent / "Aarhus.dry", "@DXY", "AARHUS, DNK", 56.08, 10.13, 1.0, 50.0)
    before = room.read_bytes()
    d = server.set_weather(str(room), "Aarhus.dry")
    assert d["ok"], d
    assert room.read_bytes() == before
    assert d["after"]["weather_file"] == str(f.resolve())
    assert d["after"]["location"] == {"station": "AARHUS, DNK", "latitude": 56.08, "longitude": 10.13,
                                      "time_zone": 1.0, "elevation": 50.0}
    assert W.mismatch(Model.load(d["output"]), Path(d["output"])) is None
    d = server.set_weather(str(room), str(f), update_location=False)
    assert d["after"]["location"]["station"] == "Denmark dry"
    m = W.mismatch(Model.load(d["output"]), Path(d["output"]))
    assert set(m["differs"]) == {"latitude", "longitude"}
    r = server.set_weather(str(room), "nope.dry")
    assert not r["ok"] and "not found" in r["error"]
    (room.parent / "x.epw").write_text("LOCATION,x", encoding="utf-8")
    r = server.set_weather(str(room), str(room.parent / "x.epw"))
    assert not r["ok"] and "epw" in r["error"]


def test_location_mismatch_is_a_finding(room):
    dry(room.parent / "Far.dry", "@DXY", "FAR AWAY", 40.0, -3.7)
    far = server.set_weather(str(room), "Far.dry", update_location=False)["output"]
    findings = server.check_model(far, ZONES)
    assert "placering" in str(findings) and "FAR AWAY" in str(findings)
    near = server.set_weather(str(room), "Far.dry")["output"]
    assert "FAR AWAY" not in str(server.check_model(near, ZONES))


def test_set_period(room):
    d = server.set_period(str(room), "2011-06-01", "2011-08-31")
    assert d["ok"], d
    assert d["before"] == {"start": "2011.1.1", "end": "2011.12.29"}
    assert d["after"]["start"] == "2011.6.1" and d["after"]["hours"] == 92 * 24 and "guideline" in d
    p = Model.load(d["output"]).project()
    assert (p["start"], p["end"]) == ("2011.6.1", "2011.8.31")
    d = server.set_period(str(room), "2013.1.1", "2013.12.31")
    assert "note" in d and "Tuesday" in d["note"] and "guideline" not in d
    for a, b, msg in [("2011-10-01", "2012-04-30", "same year"), ("2011-02-30", "2011-03-01", "day"),
                      ("2011-05-01", "2011-04-01", "before start"), ("1.1.2011", "2011-12-31", "not a date"),
                      ("2011.1.1", "2011.12.29", "already has")]:
        r = server.set_period(str(room), a, b)
        assert not r["ok"] and msg in r["error"], (a, b, r)


@pytest.mark.bsim
def test_installed_weather_files_and_bsimcli(room):
    files = server.list_weather_files()["files"]
    assert any(f["file"] == "Danmark_2013.dry" and f["latitude"] == 55.793 for f in files)
    assert all(f["days"] == 365 for f in files)

    def run(path):
        r = server.run_simulation(str(path), variables=["ExtTmp", "qSunRad"])
        assert r["ok"], r
        return server.summarize_results(r["run_dir"])

    base = run(room)
    new = run(server.set_weather(str(room), "Danmark_2013.dry")["output"])
    old_loc = run(server.set_weather(str(room), "Danmark_2013.dry", update_location=False)["output"])
    t = lambda s: s["objects"]["[Outdoor]"]["ExtTmp"]["mean"]
    sun = lambda s: s["objects"]["ThermalZone183"]["qSunRad"]["sum_kWh"]
    assert t(base) != t(new) and t(new) == t(old_loc)  # the file is used
    assert sun(new) != sun(old_loc)  # and the sun follows LOCATION
    s = run(server.set_period(str(room), "2011-06-01", "2011-08-31")["output"])
    assert s["period"] == {"first": "2011-06-01 h1", "last": "2011-08-31 h24", "hours": 2208}
