"""BSim weather files (.dry/.try, BSim's own binary format) and the simulation period.

Read from BSim's source (read only), see docs/weather-period.md:
- Header (DISMDL/SIT2.h, default MSVC packing): '@DXY' or '@DRY' stamp (5 bytes), id[32],
  then doubles latitude, longitude, time zone, altitude at offset 40 (72 bytes). Files without a
  stamp are the old format: id[16], latitude, 'stedtidstillaeg' at 16/24 (32 bytes); longitude =
  stedt/4 + 15, time zone 1, altitude 0 (SIT2.cpp:396-405).
- One record per day: month*32+day (short) and 24 hours; 386 bytes for @DXY, 290 for @DRY,
  242 for the old format (SIT2.cpp:342-360).
- BSimCLI finds the file at its stored path, else <BSimCLI folder>/Climate/<file name>
  (BSimCLI/ModelRunner.cpp:53-90). .epw is only imported by the BSim GUI (DISVIEW/Weather.cpp).
- The simulation uses the model's LOCATION when it has one (TSBI5/SIMBUILD.CPP:507-520); the GUI
  overwrites LOCATION from the header when a weather file is chosen (DISMDL/SITEDLG.CPP:893-899).
- Period: DIS_PROJECT start_time/end_time 'YYYY.M.D' (BSimCLI/ModelRunner.cpp:256-272). BSim can
  run into later years, but each later year is logged to its own '<model>#YY.g97', and BSimCLI's
  --results file is written from the first year's log only (ModelRunner::SaveResult); verified:
  2011.10.1-2012.4.30 gave results to 2011-12-31 only. Periods are therefore kept within one year.
"""

from __future__ import annotations

import re
import struct
from datetime import date
from pathlib import Path

from bsim_mcp.adapter import cli
from bsim_mcp.adapter.model import Model, ModelError, field_text

SUFFIXES = (".dry", ".try")


class WeatherError(ValueError):
    pass


def read_header(path: str | Path) -> dict:
    p = Path(path)
    b = p.read_bytes()
    if b[:4] in (b"@DXY", b"@DRY"):
        ident = b[5:37].split(b"\0")[0].decode("latin-1").strip()
        lat, lon, tz, alt = struct.unpack_from("<4d", b, 40)
        head, rec, fmt = 72, (386 if b[:4] == b"@DXY" else 290), b[:4].decode()
    else:
        if len(b) < 32:
            raise WeatherError(f"{p.name} is too short to be a BSim weather file")
        ident = b[:16].split(b"\0")[0].decode("latin-1").strip()
        lat, stedt = struct.unpack_from("<2d", b, 16)
        lon, tz, alt = stedt / 4 + 15, 1.0, 0.0
        head, rec, fmt = 32, 242, "old"
    days = (len(b) - head) / rec
    if days < 1 or days != int(days) or not -90 <= lat <= 90:
        raise WeatherError(f"{p.name} is not a BSim weather file this tool can read")
    days = int(days)
    md = lambda k: struct.unpack_from("<h", b, head + k * rec)[0]
    first, last = md(0), md(days - 1)
    return {"file": p.name, "path": str(p), "station": ident, "format": fmt, "latitude": round(lat, 4),
            "longitude": round(lon, 4), "time_zone": round(tz, 2), "elevation": round(alt, 1), "days": days,
            "first": f"{first >> 5}.{first & 31}", "last": f"{last >> 5}.{last & 31}"}


def climate_dir() -> Path | None:
    try:
        d = cli.find_cli().parent / "Climate"
    except cli.BSimCliNotConfigured:
        return None
    return d if d.is_dir() else None


def list_files(extra: str | Path | None = None) -> tuple[list[dict], list[str]]:
    folders = [d for d in (climate_dir(), Path(extra).expanduser() if extra else None) if d is not None]
    out, problems = [], []
    for d in folders:
        if not d.is_dir():
            problems.append(f"{d} is not a folder")
            continue
        for f in sorted(d.iterdir(), key=lambda f: f.name.lower()):
            if f.suffix.lower() in SUFFIXES:
                try:
                    out.append(read_header(f))
                except (WeatherError, OSError, struct.error) as e:
                    problems.append(f"{f.name}: {e}")
    return out, problems


def resolve(name: str, model_path: Path | None = None) -> Path | None:
    """As BSimCLI: the path as given, else <BSimCLI folder>/Climate/<name>; also the model's folder."""
    p = Path(name).expanduser()
    if p.is_file():
        return p.resolve()
    leaf = re.split(r"[\\/]", name)[-1]
    for d in (climate_dir(), model_path.parent if model_path else None):
        if d is not None and (d / leaf).is_file():
            return (d / leaf).resolve()
    return None


def location(model: Model):
    site = next(iter(model.objects("SITE")), None)
    loc = next(iter(model.refs(site, "has_location")), None) if site is not None else None
    return site, loc


def location_dict(loc) -> dict | None:
    if loc is None:
        return None
    return {"station": field_text(loc, "id"), **{k: float(field_text(loc, k) or 0)
                                                 for k in ("latitude", "longitude", "time_zone", "elevation")}}


def mismatch(model: Model, model_path: Path) -> dict | None:
    """The model's LOCATION against its weather file's header (None when they agree or the file
    cannot be found)."""
    site, loc = location(model)
    if loc is None:
        return None
    f = resolve(model.weather_file(), model_path)
    if f is None:
        return None
    try:
        h = read_header(f)
    except (WeatherError, OSError, struct.error):
        return None
    m = location_dict(loc)
    off = {k: (m[k], h[k]) for k in ("latitude", "longitude", "time_zone")
           if abs(m[k] - h[k]) > (0.05 if k != "time_zone" else 0.01)}
    return {"location": m, "weather": {k: h[k] for k in ("station", "latitude", "longitude", "time_zone", "elevation")},
            "file": h["file"], "differs": off} if off else None


def set_weather(model: Model, file: Path, update_location: bool = True) -> list[tuple[str, str]]:
    """Point SITE/weather_file at file and, as the BSim GUI does, copy the header's place into
    LOCATION. Returns the (rid, field) pairs changed."""
    h = read_header(file)
    site, loc = location(model)
    if site is None:
        raise ModelError("The model has no SITE")
    changed = []

    def put(el, field, value):
        f = el.find(field)
        if f is None:
            raise ModelError(f"{el.tag} has no field '{field}'")
        if (f.text or "") != value:
            f.text = value
            changed.append((el.get("rid"), field))

    put(site, "weather_file", str(file))
    if update_location and loc is not None:
        g = lambda v: f"{v:.6g}"
        put(loc, "id", h["station"])
        put(loc, "latitude", g(h["latitude"]))
        put(loc, "longitude", g(h["longitude"]))
        put(loc, "time_zone", g(h["time_zone"]))
        put(loc, "elevation", g(h["elevation"]))
    return changed


DATE = re.compile(r"^\s*(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})\s*$")


def parse_date(text: str) -> date:
    m = DATE.match(str(text))
    if not m:
        raise WeatherError(f"'{text}' is not a date; use 2011-01-01 or 2011.1.1")
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError as e:
        raise WeatherError(f"'{text}': {e}") from None


def bsim_date(d: date) -> str:
    return f"{d.year}.{d.month}.{d.day}"


def set_period(model: Model, start: str, end: str) -> tuple[list[tuple[str, str]], dict]:
    s, e = parse_date(start), parse_date(end)
    if e < s:
        raise WeatherError("end is before start")
    if e.year != s.year:
        raise WeatherError("start and end must be in the same year: BSimCLI writes results for the first "
                           "calendar year only (later years go to separate log files it does not export). "
                           "Split a heating season into two runs, or simulate the whole year")
    proj = next(iter(model.objects("DIS_PROJECT")), None)
    if proj is None:
        raise ModelError("The model has no DIS_PROJECT")
    changed = []
    for field, v in (("start_time", bsim_date(s)), ("end_time", bsim_date(e))):
        f = proj.find(field)
        if (f.text or "") != v:
            f.text = v
            changed.append((proj.get("rid"), field))
    info = {"start": bsim_date(s), "end": bsim_date(e), "days": (e - s).days + 1,
            "hours": ((e - s).days + 1) * 24, "years": e.year - s.year + 1}
    return changed, info
