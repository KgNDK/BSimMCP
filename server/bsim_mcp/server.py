"""MCP server entry point. Tools stay thin: all BSim knowledge lives in bsim_mcp.adapter."""

from __future__ import annotations

from pathlib import Path

import base64
import functools
import inspect
from typing import Annotated, Any
import json
from importlib.metadata import PackageNotFoundError, version as _pkg_version

import os
import threading
import time
from datetime import datetime

import anyio
import anyio.to_thread
from mcp.server.elicitation import AcceptedElicitation, ElicitationResult
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.resolve import Elicit, Resolve
from pydantic import BaseModel, Field
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, ImageContent, TextContent, ToolAnnotations

from bsim_mcp import schemas as SC
from bsim_mcp.adapter import checks, cli, guidelines, variables
from bsim_mcp.adapter import drawings as DR
from bsim_mcp.adapter import ifc as IFC
from bsim_mcp.adapter import systems as SYS
from bsim_mcp.adapter import variation as pv
from bsim_mcp.adapter.model import Model, ModelError, decode_options, diff, field_text, next_version_path
from bsim_mcp.adapter.results import (DEFAULT_THRESHOLDS, ResultsError, export_csv, read_results, series,
                                     summarize)

try:
    VERSION = _pkg_version("bsim-mcp")
except PackageNotFoundError:  # running from a source tree that is not installed
    VERSION = "0.0.0"

INSTRUCTIONS = """BSim building-performance models (.xml/.disxml/.bsimxml) read, changed and simulated with
BSimCLI on Windows. Always work from the model's full path.
- Never change the input model: every change tool writes a new file (model__v2, __v3, ...) and
  returns its path; continue from that path. Simulations run on a copy in runs/ next to the model.
- Typical flow: describe_model -> change a copy (set_value, set_schedule, set_construction, ...) ->
  run_simulation -> summarize_results / results_series -> compare the variants.
- Before check_model/check_results ask the user what each zone is (room types, e.g. kontor or
  klasselokale); give the guideline source of every limit you quote.
- u_value cannot be set; change the build-up (search_constructions + set_construction; a new
  build-up: search_materials + make_construction, new materials inline or with make_material;
  a new window type with its own Ug, g, LT and frame: make_window) or, for
  windows and doors, the type (search_windows shows each pane's U, g and light transmittance,
  and the U it gives a given window; set_window applies it).
- Every BSim system can be made with add_system (zone systems, and shading/shutters on windows),
  person type, fans etc. included, also into BSim's empty placeholders; set_control switches an
  existing system to any control BSim accepts; set_week_schedule gives a system a whole week plan
  (periods with their own time and profile/control) in one call. Nothing has to be made in BSim first.
- Project basis: read_ifc / compare_ifc for an IFC model (Revit: export IFC), read_drawing for PDF
  floor plans (page images + text, scale and room areas). It does not draw geometry from them;
  build_model draws a new model from box-shaped rooms given by their sizes (zones, shared walls,
  adiabatic sides, windows, overhangs), with project, weather and types from a template model.
- Hour n in a schedule is (n-1):00-n:00; a schedule is active when hours AND days AND
  (months OR weeks) match; the first matching schedule wins.
- Long runs continue in the background: poll get_simulation_status / get_variation_status /
  find_value_status, or stop them with stop.
- clean_runs deletes files: show its dry run to the user and get a yes before dry_run=false.
- Answer briefly, in the user's language, with Danish number format when the user writes Danish."""

mcp = MCPServer("bsim", title="BSim", version=VERSION, instructions=INSTRUCTIONS,
                website_url="https://github.com/KgNDK/BSimMCP")

# What a tool does to files, as MCP tool annotations. 'write' tools only create new files (a new
# model version, a run, a table); none of them changes an input model.
KIND_ANNOTATIONS = {
    "read": dict(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False),
    "write": dict(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "run": dict(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False),
    "delete": dict(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False),
    "stop": dict(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False),
}
TOOL_KINDS: dict[str, str] = {}


def _raise_on_failure(name: str, out):
    """MCP reports a failed call with isError; the Python function keeps returning its dict."""
    if isinstance(out, dict) and out.get("ok") is False:
        extra = {k: v for k, v in out.items() if k not in ("ok", "error")}
        msg = str(out.get("error") or f"{name} failed")
        if extra:
            msg += "\n" + json.dumps(extra, ensure_ascii=False, default=str)
        raise ToolError(msg)
    return out


LOG_ENV = "BSIM_MCP_LOG"
LOG_ARG_CHARS = 2000  # longer argument values are cut in the log
_SESSION = f"{os.getpid()}-{datetime.now().strftime('%Y%m%dT%H%M%S')}"
_LOG_LOCK = threading.Lock()


def _log_file() -> Path | None:
    """Where the call log goes: BSIM_MCP_LOG as a .jsonl file, or a folder that gets one file per
    server process. None (no log) when the variable is not set."""
    target = os.environ.get(LOG_ENV, "").strip()
    if not target:
        return None
    p = Path(target).expanduser()
    if p.suffix.lower() in (".jsonl", ".log", ".txt"):
        return p
    return p / f"bsim-mcp-{_SESSION}.jsonl"


_NOT_ARGUMENTS = ("ctx", "answer")  # the MCP context and the elicitation answer of clean_runs


def _log_value(v):
    s = json.dumps(v, ensure_ascii=False, default=str)
    return v if len(s) <= LOG_ARG_CHARS else s[:LOG_ARG_CHARS] + "..."


def log_call(tool_name: str, kwargs: dict, started: datetime, seconds: float, out=None,
             exc: BaseException | None = None) -> None:
    """One JSONL line per tool call: when, which tool, arguments, duration and outcome. Never
    raises: a log that cannot be written must not fail the call."""
    try:
        f = _log_file()
        if f is None:
            return
        args = {k: _log_value(v) for k, v in kwargs.items() if k not in _NOT_ARGUMENTS}
        if "answer" in kwargs and kwargs["answer"] is not None:
            args["user_answer"] = type(kwargs["answer"]).__name__
        line = {"ts": started.isoformat(timespec="milliseconds"), "session": _SESSION, "version": VERSION,
                "tool": tool_name, "args": args, "seconds": round(seconds, 3)}
        if exc is not None:
            cancelled = isinstance(exc, anyio.get_cancelled_exc_class())
            line.update(ok=False, error=("cancelled" if cancelled else f"{type(exc).__name__}: {exc}")[:500])
        else:
            if isinstance(out, CallToolResult):  # a reply with images: log its data, not the pictures
                line["images"] = sum(1 for c in out.content if isinstance(c, ImageContent))
                out = out.structured_content
            failed = isinstance(out, dict) and out.get("ok") is False
            line["ok"] = not failed
            if failed:
                line["error"] = str(out.get("error"))[:500]
            if isinstance(out, dict) and "status" in out:
                line["status"] = out["status"]
            line["result_chars"] = len(json.dumps(out, ensure_ascii=False, default=str))
        text = json.dumps(line, ensure_ascii=False, default=str) + "\n"
        with _LOG_LOCK:
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("a", encoding="utf-8") as fh:
                fh.write(text)
    except Exception:  # noqa: BLE001 - logging is best effort
        pass


def tool(kind: str, title: str, name: str | None = None, errors: bool = True, output=None):
    """Register a function as an MCP tool with its title and annotations. The function itself is
    returned unchanged, so Python callers (tests, report.py) still get the {'ok': ...} dict.
    errors=False: 'ok: false' is an answer, not a failed call (e.g. the status of a failed run).
    output: a schema from schemas.py; default an open object. Either way the answer is also sent
    as structuredContent. Every MCP call is logged when BSIM_MCP_LOG is set (log_call)."""
    def register(fn):
        tool_name = name or fn.__name__
        check = _raise_on_failure if errors else (lambda _n, out: out)
        if getattr(fn, "__code__", None) and fn.__code__.co_flags & 0x80:  # coroutine function
            @functools.wraps(fn)
            async def wrapper(*a, **kw):
                started, t0, out = datetime.now(), time.perf_counter(), None
                try:
                    out = await fn(*a, **kw)
                except BaseException as e:
                    log_call(tool_name, kw, started, time.perf_counter() - t0, exc=e)
                    raise
                log_call(tool_name, kw, started, time.perf_counter() - t0, out)
                return check(tool_name, out)
        else:
            @functools.wraps(fn)
            def wrapper(*a, **kw):
                started, t0, out = datetime.now(), time.perf_counter(), None
                try:
                    out = fn(*a, **kw)
                except BaseException as e:
                    log_call(tool_name, kw, started, time.perf_counter() - t0, exc=e)
                    raise
                log_call(tool_name, kw, started, time.perf_counter() - t0, out)
                return check(tool_name, out)
        returns = output or dict[str, Any]
        wrapper.__annotations__ = {**fn.__annotations__, "return": returns}
        wrapper.__signature__ = inspect.signature(fn, eval_str=True).replace(return_annotation=returns)
        TOOL_KINDS[tool_name] = kind
        mcp.tool(name=tool_name, title=title, structured_output=True,
                 annotations=ToolAnnotations(title=title, **KIND_ANNOTATIONS[kind]))(wrapper)
        return fn
    return register

XPATH_LIMIT = 50


def _load(path: str) -> Model:
    return Model.load(Path(path).expanduser())


def _error(e: Exception) -> dict:
    return {"ok": False, "error": str(e)}


def _short(items: list[str], n: int = 5) -> list[str]:
    return items if len(items) <= n else [*items[:n], f"... {len(items) - n} more"]


def _room(r) -> dict:
    return {"id": r.id, "rid": r.rid, "floor_area_m2": round(r.floor_area, 2), "net_volume_m3": round(r.volume, 2)}


def _zone_summary(z) -> dict:
    active = [s for s in z.systems if s["active"]]
    out = {
        "id": z.id,
        "rid": z.rid,
        "rooms": [r.id for r in z.rooms],
        "floor_area_m2": round(z.floor_area, 2),
        "net_volume_m3": round(z.volume, 2),
        "active_systems": [f"{s['type']} ({s['id']})" for s in active],
        "inactive_systems": len(z.systems) - len(active),
    }
    if z.adjacent_rooms:
        out["adjacent_rooms_behaving_like_zone"] = [r.id for r in z.adjacent_rooms]
    return out


@tool("read", "BSim-installation", output=SC.BsimInfo)
def bsim_info() -> dict:
    """Check the connection to BSim: returns the BSimCLI.exe path (from BSIM_CLI_PATH) and the BSim version."""
    try:
        info = cli.cli_info()
    except cli.BSimCliNotConfigured as e:
        return _error(e)
    return {"ok": True, **info.as_dict()}


@tool("read", "Beskriv model")
def describe_model(path: str) -> dict:
    """Compact overview of a BSim model (.xml/.disxml/.bsimxml): simulation period and options,
    weather file, database, thermal zones (floor area, net volume, systems), constructions and
    windows grouped by type (count, area, U-value), and result lists (Params).
    Start here before looking at details with list_zones, get_element or xpath_query."""
    try:
        m = _load(path)
    except ModelError as e:
        return _error(e)
    project = m.project()
    zones = m.zones()
    return {
        "ok": True,
        "file": str(m.path),
        "simulation": {
            "period": f"{project.get('start')} - {project.get('end')}",
            "time_steps_per_hour": project.get("tstep_per_hour"),
            "options": decode_options(project.get("options")),
        },
        "weather_file": m.weather_file(),
        "database": project.get("database"),
        "location": m.location(),
        "zones": [_zone_summary(z) for z in zones],
        "totals": {
            "zones": len(zones),
            "floor_area_m2": round(sum(z.floor_area for z in zones), 2),
            "net_volume_m3": round(sum(z.volume for z in zones), 2),
        },
        "constructions": [
            {"kind": c["kind"], "type": c["type"], "boundary": c["boundary"], "count": c["count"],
             "area_m2": c["area"], "u_values": c["u_values"], "ids": _short(c["ids"])}
            for c in m.constructions()
        ],
        "notes": [
            "U-values are BSim's own, computed from the database build-up incl. surface resistances; "
            "a construction without element type gets BSim's default U = 1.0.",
            "floor_area/net_volume are of the zone's own rooms; adjacent_rooms only follow the zone's temperature.",
        ],
        "result_lists": [{"name": p["name"], "variables": len(p["variables"])} for p in m.params_lists()],
    }


@tool("read", "Zoner", output=SC.ListZones)
def list_zones(path: str) -> dict:
    """Thermal zones of a BSim model with their rooms (floor area, net volume) and systems
    (heating, lighting, people, venting, ventilation, shading; active or not)."""
    try:
        m = _load(path)
    except ModelError as e:
        return _error(e)
    return {
        "ok": True,
        "zones": [
            {
                "id": z.id,
                "rid": z.rid,
                "floor_area_m2": round(z.floor_area, 2),
                "net_volume_m3": round(z.volume, 2),
                "rooms": [_room(r) for r in z.rooms],
                "adjacent_rooms_behaving_like_zone": [_room(r) for r in z.adjacent_rooms],
                "systems": z.systems,
            }
            for z in m.zones()
        ],
    }


@tool("read", "Vis objekt")
def get_element(path: str, id: str) -> dict:
    """One object of a BSim model with all its fields. `id` is either a reference number
    ('#9' or '9', always unique) or an object name such as 'ThermalZone246' (names are not
    always unique; if several objects share it, all are returned). References in the fields
    are shown as '#n TYPE name' so they can be followed with another get_element call."""
    try:
        m = _load(path)
    except ModelError as e:
        return _error(e)
    found = m.find(id)
    if not found:
        return _error(ModelError(f"No object with reference or name '{id}'"))
    return {"ok": True, "count": len(found), "elements": [m.element_dict(e) for e in found[:XPATH_LIMIT]]}


@tool("read", "XPath-opslag")
def xpath_query(path: str, xpath: str) -> dict:
    """Generic XPath lookup in a BSim model, at most 50 results. The model is flat: every object
    is a direct child of /DIS2 with a unique @rid and fields as child elements, e.g.
    /DIS2/HEATING_CTRL/set_point, /DIS2/THERMAL_ZONE[id='ThermalZone246'], /DIS2/*[@rid='#9'].
    References are '#n' (space-separated lists), '$' is empty."""
    try:
        m = _load(path)
        r = m.query(xpath, limit=XPATH_LIMIT)
    except ModelError as e:
        return _error(e)
    return {"ok": True, **r}


@tool("read", "Resultatvariabler")
def list_result_variables(path: str | None = None, group: str | None = None) -> dict:
    """Result variables BSim can write, for run_simulation(variables=...).
    Groups: outdoor, zone, construction, windoor. Without group: the names per group; with a group:
    unit and meaning of each. With path: also the model's object ids to put in parentheses."""
    try:
        m = _load(path) if path else None
        return {"ok": True, "groups": variables.catalogue(m, group),
                "usage": "'Top' (all zones), 'ExtTmp' (outdoor), 'Var(Object)' for one object; names are case sensitive"}
    except (ModelError, ValueError) as e:
        return _error(e)


NAN_RETRIES = 2  # BSimCLI writes "nan" results at random (1-4 % of runs): run again up to twice
RUN_WAIT_S = 50  # answer within the tool call if the run finishes this fast, else hand back RUNNING
DEFAULT_RUNS_SUBDIR = "runs"


def run_simulation(path: str, params: str | None = None, options: int | None = None,
                   variables: list[str] | None = None, runs_dir: str | None = None,
                   timeout_minutes: float = 60) -> dict:
    """Simulate a BSim model with BSimCLI. The model itself is never changed: it is copied into a
    new run folder (default: a 'runs' folder next to the model) and the copy is simulated.
    params: name of the result list (Params) to write; default is the model's first one.
    variables: write these results instead, via a result list added to the run copy (the input
    model is not changed). 'Top' = Top for every zone, 'ExtTmp' = outdoor temperature,
    'SurfTmp1(Construction6)' = one object. Units are added automatically. See
    list_result_variables for the names. If the model's result list is empty, a default list
    is added automatically (see 'notes').
    options: override the model's calculation options for this run (bitmask, see describe_model).
    Returns status, run time and paths. If the run takes longer than ~50 s it continues in the
    background and status RUNNING is returned: poll get_simulation_status(run_dir).
    Afterwards use summarize_results(run_dir) for key figures."""
    try:
        run = _start_run(path, params, options, variables, runs_dir, timeout_minutes)
    except (cli.BSimCliNotConfigured, ModelError, ValueError, OSError) as e:
        return _error(e)
    cli.wait(run, RUN_WAIT_S)
    return _run_reply(run)


def _start_run(path, params, options, variables, runs_dir, timeout_minutes) -> cli.Run:
    source = Path(path).expanduser()
    root = Path(runs_dir).expanduser() if runs_dir else source.resolve().parent / DEFAULT_RUNS_SUBDIR
    return cli.start(source, root, params=params, options=options, variables=variables,
                     timeout=timeout_minutes * 60, nan_retries=NAN_RETRIES)


def _run_reply(run: cli.Run) -> dict:
    if run.result is None:
        return {"ok": True, "status": "RUNNING", "run_dir": str(run.run_dir), "seconds": round(run.elapsed, 1),
                "next": "call get_simulation_status(run_dir) until it is no longer RUNNING; stop(run_dir) stops it"}
    return _run_answer(run.result.as_dict())


async def _progress(ctx: Context | None, done: float, total: float | None, message: str) -> None:
    """Progress to the client, when it asked for it (a progress token); never fails the call."""
    if ctx is None:
        return
    try:
        await ctx.report_progress(done, total, message)
    except Exception:  # noqa: BLE001 - progress is a courtesy
        pass


async def _run_simulation_mcp(path: str, params: str | None = None, options: int | None = None,
                              variables: list[str] | None = None, runs_dir: str | None = None,
                              timeout_minutes: float = 60, ctx: Context | None = None) -> dict:
    try:
        run = await anyio.to_thread.run_sync(
            lambda: _start_run(path, params, options, variables, runs_dir, timeout_minutes))
    except (cli.BSimCliNotConfigured, ModelError, ValueError, OSError) as e:
        return _error(e)
    try:
        while run.result is None and run.elapsed < RUN_WAIT_S:
            await _progress(ctx, round(run.elapsed), None, f"BSimCLI simulerer ({run.elapsed:.0f} s)")
            await anyio.sleep(0.5)
    except anyio.get_cancelled_exc_class():
        cli.cancel(run.run_dir)  # the client cancelled the call: stop BSimCLI too
        raise
    return _run_reply(run)


_run_simulation_mcp.__doc__ = run_simulation.__doc__ + (
    " Sends progress while it waits; cancelling the call stops the simulation.")
tool("run", "Simulér model", name="run_simulation")(_run_simulation_mcp)


@tool("read", "Status for simulering", errors=False, output=SC.SimulationStatus)
def get_simulation_status(run_dir: str) -> dict:
    """Status of a simulation started with run_simulation: RUNNING (with elapsed seconds),
    or the finished result (OK or the BSimCLI error with its reason)."""
    try:
        return _run_answer(cli.status(Path(run_dir).expanduser()))
    except (FileNotFoundError, ValueError) as e:
        return _error(e)


def _run_answer(d: dict) -> dict:
    out = {"ok": d.get("status") in ("OK", "RUNNING"), **{k: v for k, v in d.items() if k != "outputs"}}
    if d.get("status") == "OK":
        out["next"] = "summarize_results(run_dir) for key figures; results_series for charts"
    return out


@tool("read", "Nøgletal", output=SC.SummarizeResults)
def summarize_results(run_dir: str, variable: str | None = None, object: str | None = None,
                      thresholds_c: list[float] | None = None) -> dict:
    """Key figures from a finished simulation (run folder or results file): per zone and variable
    min/max/mean; for temperatures (°C) the hours above thresholds (default 26 and 27 °C); for
    powers (kW, hourly means) the energy sum in kWh. By default only thermal zones are shown;
    other objects (e.g. constructions) are listed and can be asked for with `object`.
    `variable` filters on a variable name such as 'Top' or 'qHeating'."""
    try:
        res_path = cli.find_results(Path(run_dir).expanduser())
        results = read_results(res_path)
        zones = None
        model_copy = cli.find_model_copy(res_path)
        if model_copy is not None:
            zones = {z.id for z in Model.load(model_copy).zones()} | {variables.OUTDOOR}
        thresholds = tuple(thresholds_c) if thresholds_c else DEFAULT_THRESHOLDS
        s = summarize(results, variable=variable, obj=object, thresholds=thresholds, only_objects=zones)
    except (FileNotFoundError, ResultsError, ModelError) as e:
        return _error(e)
    s["results"] = str(res_path)
    s["variables"] = results.variables()
    if not s["objects"]:
        s["note"] = "nothing matched; check variable/object against 'variables' and 'other_objects'"
    return {"ok": True, **s}


MAX_SERIES_OBJECTS = 8


@tool("read", "Serier til grafer")
def results_series(run_dir: str, variable: str, objects: list[str] | None = None, aggregate: str = "month",
                   month: int | None = None, start: str | None = None, end: str | None = None,
                   thresholds_c: list[float] | None = None) -> dict:
    """Chart-ready series of one variable (e.g. 'Top', 'qHeating', 'ExtTmp') from a finished run.
    aggregate: 'month' (12 rows: kWh for kW, mean/min/max for °C), 'day' (one row per day, use
    month= to limit), 'profile' (mean per hour of day 1-24 = typical day, month= optional),
    'duration' (duration curve, 50 points, plus hours above thresholds), 'hours' (raw hourly
    values from start to end, YYYY-MM-DD, at most two weeks). objects: zone ids etc.; default
    all objects that have the variable (at most 8)."""
    try:
        results = read_results(cli.find_results(Path(run_dir).expanduser()))
        thresholds = tuple(thresholds_c) if thresholds_c else DEFAULT_THRESHOLDS
        s = series(results, variable, objects, aggregate, month, start, end, thresholds)
    except (FileNotFoundError, ResultsError) as e:
        return _error(e)
    names = list(s["objects"])
    if len(names) > MAX_SERIES_OBJECTS:
        s["objects"] = {k: s["objects"][k] for k in names[:MAX_SERIES_OBJECTS]}
        s["more_objects"] = names[MAX_SERIES_OBJECTS:]
    return {"ok": True, **s}


@tool("write", "Eksportér resultater (CSV)")
def export_results(run_dir: str, variables: list[str] | None = None, objects: list[str] | None = None,
                   name: str | None = None) -> dict:
    """Write the hourly results as a clean CSV (UTF-8, decimal point, ISO time, one column per
    'Var(Object)unit') into the run folder, for Excel or plotting scripts. Filter with variables
    (e.g. ['Top']) and objects. Returns the path only; the data is not returned."""
    try:
        res_path = cli.find_results(Path(run_dir).expanduser())
        target = res_path.parent / (name or f"{res_path.stem}_export.csv")
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")
        return {"ok": True, **export_csv(read_results(res_path), target, variables, objects)}
    except (FileNotFoundError, ResultsError) as e:
        return _error(e)


def _room_types(m: Model, room_types: dict[str, str] | None) -> tuple[list, list[str]]:
    zones = m.zones()
    given = {k.lower(): v for k, v in (room_types or {}).items()}
    known = {z.id.lower() for z in zones}
    unknown = [k for k in given if k not in known]
    if unknown:
        raise ValueError(f"Zone(r) findes ikke: {', '.join(unknown)}. Zoner: {', '.join(z.id for z in zones)}")
    pairs = [(z, given[z.id.lower()]) for z in zones if z.id.lower() in given]
    missing = [z.id for z in zones if z.id.lower() not in given]
    return pairs, missing


@tool("read", "Tjek model mod branchevejledning")
def check_model(path: str, room_types: dict[str, str], klasse: str = "standard") -> dict:
    """Check a model's settings against the Danish indoor-climate industry guidelines
    (Branchevejledning for indeklima: nybyggeri/renovering, and skoler) to catch obvious errors:
    persons, heat per person, equipment, lighting, ventilation per person or m², infiltration,
    heating/venting/cooling setpoints, usage time, schedules that never run, broken references,
    weather file and period. Values are computed hour by hour the way BSim does.
    room_types: zone id -> room type, one of klasselokale, grupperum, kontor, storrumskontor,
    mødelokale, daginstitution, bolig. The model does not say what a zone is used for: ask the
    user. klasse: standard (default), minimum, renovering, skaerpet (skole: br18, standard+).
    Findings: 'fejl' = clearly wrong or missing, 'advarsel' = differs from the guideline's design
    assumptions; each with source page and the BSim field to change."""
    try:
        m = _load(path)
        pairs, missing = _room_types(m, room_types)
        zones = [checks.check_zone(m, z, rt, klasse) for z, rt in pairs]
        cats = {guidelines.ROOM_TYPES[guidelines.normalize_room_type(rt)] for _, rt in pairs} or {"erhverv"}
        setup = checks.check_setup(m, cats)
    except (ModelError, ValueError) as e:
        return _error(e)
    out = {"ok": True, "opsætning": setup, "zoner": zones,
           "antal": {s: sum(1 for z in zones for f in z["fund"] if f["status"] == s) + sum(1 for f in setup if f["status"] == s)
                     for s in ("fejl", "advarsel")}}
    if missing:
        out["ikke_tjekket"] = {"zoner": missing, "hvorfor": "rumtype ikke angivet; spørg brugeren"}
    out["næste"] = "Efter en kørsel: check_results(run_dir, room_types) vurderer overtemperatur og CO₂ i brugstiden"
    return out


@tool("read", "Vurdér resultater mod branchevejledning")
def check_results(run_dir: str, room_types: dict[str, str], klasse: str = "standard",
                  sommerferie_uger: list[int] | None = None) -> dict:
    """Assess a finished run against the guidelines' thermal and CO₂ criteria: hours above the
    upper operative-temperature limit and limit + 1 °C in April-October and November-March,
    counted in the usage time (hours with persons in the zone; all hours for dwellings), using
    TopMean as the guidelines require (Top if TopMean was not logged), and CO₂ above the class
    limit. sommerferie_uger: week numbers taken out of the usage time as summer holiday, e.g.
    [27, 28, 29, 30, 31, 32]; the tolerance is then reduced by 8 h and 3 h per week (the guidelines
    recommend showing the full-summer result as well). room_types and klasse as in check_model.
    Without persons in a zone the usage time is unknown: all hours are counted and the periods get
    status 'ikke vurderet' with no allowed hours. 'varme' appears when the room stays > 2 °C below
    the heating set point in ≥ 50 heated hours, with how many of them the heating delivered all the
    power BSim makes available (outdoor-compensated, SIMREG.CPP:401-410), i.e. an undersized heater."""
    try:
        res_path = cli.find_results(Path(run_dir).expanduser())
        results = read_results(res_path)
        model_copy = cli.find_model_copy(res_path)
        if model_copy is None:
            raise FileNotFoundError("The run folder has no model copy, so the usage time cannot be found")
        m = Model.load(model_copy)
        pairs, missing = _room_types(m, room_types)
        zones = []
        for z, rt in pairs:
            zones.append(checks.check_results(results, m, z, rt, klasse, sommerferie_uger))
    except (FileNotFoundError, ResultsError, ModelError, ValueError) as e:
        return _error(e)
    out = {"ok": True, "periode": results.period, "zoner": zones}
    if missing:
        out["ikke_tjekket"] = missing
    return out


MAX_CHANGES_SHOWN = 20


@tool("write", "Ændr værdier (kopi)")
def set_value(path: str, xpath: str | None = None, value: str | None = None,
              changes: list[dict] | None = None, output_path: str | None = None) -> dict:
    """Change field values in a COPY of a model. The input model is never changed: the result is
    written to a new file, by default '<model>__v2.<ext>' next to it (__v3, ... if taken), or to
    output_path (a new file, or a folder to put the next version in).
    Give one change with xpath + value, or several with changes=[{"xpath": ..., "value": ...}].
    xpath must select field elements, e.g. /DIS2/HEATING_CTRL[id='HeatingCtrl578']/set_point
    or /DIS2/SITE/co2; it may select several (all are set). Numbers use a decimal point.
    Refused: u_value (computed by BSim from the construction build-up), <id>, references to
    objects that do not exist, a non-number in a number field, an unknown enum value.
    Afterwards the new file is read back, validated (references, field lists) and compared with
    the input so that only the intended fields differ."""
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        todo = list(changes or [])
        if xpath is not None:
            todo.insert(0, {"xpath": xpath, "value": value})
        if not todo:
            raise ModelError("Nothing to change: give xpath and value, or changes")
        done = []
        for c in todo:
            if "xpath" not in c or c.get("value") is None:
                raise ModelError(f"Each change needs 'xpath' and 'value': {c}")
            done += m.set_value(c["xpath"], str(c["value"]))
        if output_path:
            out = Path(output_path).expanduser()
            target = next_version_path(source, out) if out.is_dir() else out
        else:
            target = next_version_path(source)
        saved = m.save_as(target)
        check = Model.load(saved)
        issues = check.validate()
        d = diff(Model.load(source), check, limit=len(done) + 10)
        expected = {(c["rid"], c["field"]) for c in done if c["old"] != c["new"]}
        actual = {(x["object"].split()[0], x["field"]) for x in d["changed"] if "field" in x}
        if actual != expected or d["summary"]["added_objects"] or d["summary"]["removed_objects"] or d["summary"]["changed_geometry_fields"]:
            saved.unlink()
            raise ModelError(f"Verification failed: the saved file differs from the input in other places than "
                             f"the requested fields ({d['summary']}); nothing was kept")
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    out = {"ok": not issues, "output": str(saved), "input_unchanged": str(source), "changed_fields": len(done),
           "changes": [{"object": f"{c['rid']} {c['object']}", "field": c["field"], "old": c["old"], "new": c["new"]}
                       for c in done[:MAX_CHANGES_SHOWN]]}
    if len(done) > MAX_CHANGES_SHOWN:
        out["more"] = f"{len(done) - MAX_CHANGES_SHOWN} more changes not shown"
    unchanged = [c for c in done if c["old"] == c["new"]]
    if unchanged:
        out["note"] = f"{len(unchanged)} field(s) already had that value"
    if issues:
        out["validation"] = issues[:10]
    out["next"] = "check_model or run_simulation on the new file; diff_models(input, output) to compare"
    return out


def _one(m: Model, key: str):
    """Exactly one object by reference ('#9') or by a name that is unique."""
    found = m.find(key)
    if not found:
        raise ModelError(f"No object with reference or name '{key}'")
    if len(found) > 1:
        raise ModelError(f"'{key}' names {len(found)} objects ("
                         + ", ".join(m.label(e) for e in found[:5]) + "); use the reference (#n)")
    return found[0]


def _save_structural(source: Path, m: Model, output_path: str | None, added: set[str], removed: set[str],
                     fields: set[tuple[str, str]]) -> tuple[Path, list[dict], dict]:
    """Save to a new file and check that it differs from the input in exactly the expected
    objects and fields; otherwise delete it."""
    if output_path:
        out = Path(output_path).expanduser()
        target = next_version_path(source, out) if out.is_dir() else out
    else:
        target = next_version_path(source)
    saved = m.save_as(target)
    check = Model.load(saved)
    issues = check.validate()
    a = Model.load(source)
    d = diff(a, check, limit=100000)
    got_fields = {(x["object"].split()[0], x["field"]) for x in d["changed"] if "field" in x}
    got_added = set(check._by_rid) - set(a._by_rid)
    got_removed = set(a._by_rid) - set(check._by_rid)
    if (got_added, got_removed, got_fields) != (added, removed, fields) or d["summary"]["changed_geometry_fields"] or issues:
        saved.unlink()
        raise ModelError(f"Verification failed: the saved file differs from the input in other ways than "
                         f"intended ({d['summary']}, issues {issues[:3]}); nothing was kept")
    return saved, issues, d


@tool("write", "Kopiér objekt (kopi)")
def copy_object(path: str, id: str, changes: dict[str, str] | None = None, attach_to: list[dict] | None = None,
                deep: list[str] | None = None, output_path: str | None = None) -> dict:
    """Copy one object (e.g. a SYSTEM, SCHEDULE, TIME_DEFINITION, DAY_PROFILE, a control or a
    component) in a COPY of the model (new file as set_value). The copy gets a new reference
    number; its references point at the same objects as the original (shallow copy) unless
    the field is named in deep: those objects are copied too (one level), e.g. deep=["has_component"]
    to give a copied system its own load/power that can then be changed without touching the
    original, or deep=["has_time_definition"] for a schedule. id: '#n' or a unique name. changes: field values for the
    copy, e.g. {"id": "Lighting2"} (renaming the copy is allowed). attach_to: reference lists to
    add the copy to, e.g. [{"object": "ThermalZone246", "field": "has_service"}] for a system,
    or [{"object": "#301", "field": "has_schedule"}] for a schedule (BSim uses the first matching
    schedule, so a new one added last only applies where the others do not).
    Refused: geometry, zones, rooms, constructions and other model structure.
    Verified: BSimCLI simulates a copied system as an extra system (docs/xml-structure.md)."""
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        src = _one(m, id)
        attach = []
        for a in attach_to or []:
            if "object" not in a or "field" not in a:
                raise ModelError(f"attach_to items need 'object' and 'field': {a}")
            attach.append((_one(m, a["object"]).get("rid"), a["field"]))
        before = set(m._by_rid)
        el = m.copy_object(src.get("rid"), changes, attach, deep)
        new = set(m._by_rid) - before
        saved, issues, _ = _save_structural(source, m, output_path, new, set(), set(attach))
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), "copy": m.label(el),
            "of": m.label(src), **({"also_copied": sorted(m.label(m.by_rid(r)) for r in new - {el.get("rid")})}
                                  if len(new) > 1 else {}), "attached_to": [f"{m.label(m.by_rid(r))}/{f}" for r, f in attach],
            "next": "set_value on the copy's fields (reference " + el.get("rid") + "), then run_simulation"}


@tool("write", "Tilføj system (kopi)")
def add_system(path: str, zone: str, kind: str, values: dict[str, Any] | None = None, control: str | None = None,
               hours: str | None = None, days: str | None = None, months: str | None = None,
               weeks: str | None = None, profile: str | None = None, name: str | None = None,
               also_if_present: bool = False, output_path: str | None = None) -> dict:
    """Add a system in a COPY of the model (new file as set_value), with everything it needs:
    component, control, time definition, and parts (person type, fans, heat-pump units, floor-heating
    water data). Fills BSim 8.26's empty placeholders (a system with no component) and switches them
    on. Nothing has to be made in BSim first.
    kind and the main value(s) in values, which must come from the user or a guideline, never a guess:
    people number_of_people (persons in the zone); equipment heat_load (kW for the zone); lighting
    general (kW for the zone); infiltration basic_air_change (h-1); heating max_power (kW) +
    set_point; cooling max_power (kW, negative) + set_point; venting basic_air_change (h-1, natvent
    1-5 = natural ventilation through the windows' a_frac); ventilation supply (m3/s, both fans);
    mixing air_flow (m3/s) + air_source (zone); moisture load (kg/h) or evap_model 1/2 + water
    (construction); floor_heating destination (floor/ceiling construction of the zone) + layer (>= 1);
    heat_pump nom_eff (kW) + nom_cop; shading and shutter need none.
    zone: the zone (or a room in it); for shading and shutter a window (WINDOOR), or a zone = every
    external window of it.
    control: the control type, default the first: lighting light|daylight; heating thermostat|floor
    (FLOOR_HEAT_CTRL, needs destination); cooling thermostat|fan_coil; ventilation
    zone_temp|inlet|vav|vav2|moisture|night_cool|rac|nvvk; shading shading|sensor|blind|glare
    (blind/glare need REF_POINTs from BSim's daylight calculation). Refused choices list the options.
    values may also set any other field of the component, control or parts; write role/field when a
    name is ambiguous (has_output_fan/pressure_rise, cool_data/set_point, dhw/nom_cop) or TAG/field.
    Time: people, equipment, lighting, venting, ventilation Mon-Fri 8-17 (hours 9-17, hour n =
    (n-1):00-n:00), the rest all year; set the room type's with hours/days/months/weeks. profile: day
    profile ('100%9-12 50%13 100%14-17') for people, equipment, infiltration, moisture, heat pump and
    mixing. Refused when the zone/window already has a complete system of the kind (use set_value /
    set_control; also_if_present=true for a second one in a zone). A people system without person
    type gets one. Window opening (WINREG) is not simulated by BSim: use venting with natvent."""
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        b, out = SYS.add_system(m, zone, kind, values, control=control, hours=hours, days=days, months=months,
                                weeks=weeks, profile=profile, name=name, also_if_present=also_if_present)
        saved, issues, _ = _save_structural(source, m, output_path, b.added, b.removed, b.fields)
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), **out,
            **({"validation": issues[:10]} if issues else {}),
            "next": "check_model or run_simulation on the new file; change values with set_value, the control "
                    "with set_control, the time with set_schedule"}


@tool("write", "Skift styring (kopi)")
def set_control(path: str, system: str, control: str | None = None, values: dict[str, Any] | None = None,
                schedule: int = 1, new_schedule: bool = False, hours: str | None = None, days: str | None = None,
                months: str | None = None, weeks: str | None = None, profile: str | None = None,
                output_path: str | None = None) -> dict:
    """Give an existing system a new control in a COPY of the model (new file as set_value): any
    control BSim accepts for the system, e.g. ventilation zone_temp -> vav (CO2 with co2_set_point),
    night_cool, inlet, moisture, rac, nvvk, vav2; heating thermostat -> floor; cooling -> fan_coil;
    lighting -> daylight; shading -> sensor/blind/glare. system: '#n' or a unique SYSTEM name.
    control: the type (as add_system); omitted = a new control of the current type with the given
    values. schedule: which of the system's schedules (1 = first) gets it; its time is kept.
    new_schedule=true instead adds a schedule FIRST with its own time (hours/days/months/weeks) and
    this control, e.g. night cooling at night or a heating set-back; BSim uses the first schedule
    that matches an hour. A schedule shared with another system is copied first."""
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        b, out = SYS.set_control(m, system, control, values, schedule=schedule, new_schedule=new_schedule,
                                 hours=hours, days=days, months=months, weeks=weeks, profile=profile)
        saved, issues, _ = _save_structural(source, m, output_path, b.added, b.removed, b.fields)
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), **out,
            **({"validation": issues[:10]} if issues else {}),
            "next": "run_simulation on the new file; describe_schedules shows when each control applies"}


@tool("write", "Ugeplan for system (kopi)")
def set_week_schedule(path: str, system: str, periods: list[dict[str, Any]], close_weeks: str | None = None,
                      output_path: str | None = None) -> dict:
    """Give ONE system a whole week plan in one go, in a COPY of the model (new file as set_value).
    It replaces all the system's schedules with the periods, in order. BSim uses the FIRST period
    whose time matches an hour, so put exceptions (Saturday, night set-back, summer) before the
    general rule. Hours that no period covers are off. system: '#n' or a unique SYSTEM name.
    periods: a list where each period has:
    - time: hours, days, months, weeks as BSim lists. Hour n = (n-1):00-n:00, so 08-17 is '9-17';
      day 1 = Monday. Each is all if left out; weeks without months = only those weeks;
    - profile: a day profile such as '100%9-12 50%13 100%14-17', for people, equipment,
      infiltration, moisture and heat pump;
    - control and/or values: a control (as add_system) and its values, e.g. heating
      {"values": {"set_point": 17}}. Without control the system's present control type is kept,
      and its values are the starting point;
    - nothing but a time: the system's present control.
    Example (people, office): [{"days": "1-5", "hours": "9-17", "profile": "100%9-12 50%13 100%14-17"},
    {"days": "6", "hours": "11-15", "profile": "50%11-15"}].
    Example (heating with night set-back): [{"hours": "1-6 23-24", "values": {"set_point": 17}},
    {"values": {"set_point": 21}}].
    close_weeks: e.g. '28-31' then switches the system off in those BSim weeks (holiday).
    Old schedules, controls and times nothing else uses are removed. Returns the hours per year
    of each period and a note when a period never runs."""
    from bsim_mcp.adapter import schedule_tools as st
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        year = st.simulation_year(m)
        hrs = st.year_hours(year)
        s0 = SYS._system_of(m, system)[0]
        before = st.system_summary(m, s0, hrs)
        b, out = SYS.set_week_schedule(m, system, periods)
        added, fields = set(b.added), set(b.fields)
        if close_weeks:
            ed = st.Editor(m)
            out["closed"] = st.weeks_as_dates(year, close_weeks)
            out["schedules_changed"] = ed.close_weeks(s0, close_weeks, year)
            added |= ed.added
            fields |= {f for f in ed.fields if f[0] not in added}
            for line, n in zip(out["periods"], SYS._hours_per_period(m, m.refs(s0, "has_schedule"))):
                line["hours_per_year"] = n
        after = st.system_summary(m, s0, hrs)
        saved, issues, _ = _save_structural(source, m, output_path, added, b.removed, fields)
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    pick = lambda d: {k: d[k] for k in ("schedules", "hours_on", "full_load_hours") if k in d}
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), **out,
            "before": pick(before), "after": pick(after),
            **({"validation": issues[:10]} if issues else {}),
            "next": "describe_schedules(system=...) shows the week hour by hour; then run_simulation"}


@tool("write", "Fjern objekt (kopi)")
def remove_object(path: str, id: str, cascade: bool = True, output_path: str | None = None) -> dict:
    """Remove one object (e.g. a SYSTEM from a zone, or a SCHEDULE from a system) in a COPY of
    the model (new file as set_value). It is taken out of every reference list that holds it.
    cascade=True also removes what it referenced that nothing else uses any more (a system's
    own schedules, controls and component); shared objects are kept. Refused when a single
    reference points at it (change that first with set_value) and for geometry, zones, rooms,
    constructions and other model structure. To switch a system off without removing it,
    set_value its 'active' field to 0 instead."""
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        el = _one(m, id)
        before = set(m._by_rid)
        r = m.remove_object(el.get("rid"), cascade=cascade)
        removed = before - set(m._by_rid)
        fields = {(lab.split()[0], f) for lab, f in r["detached"] if lab.split()[0] not in removed}
        saved, issues, _ = _save_structural(source, m, output_path, set(), removed, fields)
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), "removed": r["removed"][:20],
            "taken_out_of": sorted({f"{lab}/{f}" for lab, f in r["detached"]
                                    if lab.split()[0] not in removed})[:20]}


@tool("read", "Validér model")
def validate_model(path: str) -> dict:
    """Check that a model is consistent: every reference points at an existing object, and all
    objects of one type have the same fields (as BSim writes them). No XSD exists for BSim's XML,
    so this is the structural check used after every change."""
    try:
        m = _load(path)
    except ModelError as e:
        return _error(e)
    issues = m.validate()
    return {"ok": not issues, "objects": len(m.objects()), "issues": issues[:20],
            **({"more_issues": len(issues) - 20} if len(issues) > 20 else {})}


@tool("read", "Sammenlign modeller")
def diff_models(path_a: str, path_b: str) -> dict:
    """Differences between two models (e.g. a model and its __v2 copy): changed fields with old
    (a) and new (b) value, added and removed objects. Objects are matched by their reference
    (#n). Geometry changes are only counted. At most 50 items per list."""
    try:
        return {"ok": True, **diff(_load(path_a), _load(path_b))}
    except ModelError as e:
        return _error(e)



# ---- schedules -------------------------------------------------------------------------------------

@tool("read", "Skemaer og driftstider")
def describe_schedules(path: str, system: str | None = None, zone: str | None = None,
                       month: int | None = None) -> dict:
    """When the systems run, in plain terms. Without system: every active system (or those of
    one zone) with its ordered schedules (time definition + control in words), hours on per
    year, full-load hours for DAY_PROFILE systems and which other systems share the same
    schedule objects. With system ('#n' or a unique name): also an hour-by-hour week (first full
    week of month, default January; a July week is added when it differs).
    BSim rules (docs/bsim-systems.md): hour n is (n-1):00-n:00 so '9-17' = 08-17; day 1 = Monday;
    a time definition matches hours AND days AND (months OR weeks); the FIRST matching schedule
    is used and no match means off. Notes in 'when' flag definitions that are never active or
    that weeks 1-53 make active all year."""
    from bsim_mcp.adapter import schedule_tools as st
    try:
        m = _load(path)
        if month is not None and not 1 <= month <= 12:
            raise ModelError("month must be 1-12")
        s = _one(m, system) if system else None
        if s is not None and s.tag != "SYSTEM":
            raise ModelError(f"{m.label(s)} is not a SYSTEM")
        return {"ok": True, **st.describe(m, s, zone, month)}
    except ModelError as e:
        return _error(e)


@tool("write", "Ændr skema (kopi)")
def set_schedule(path: str, system: str, schedule: int = 1, hours: str | None = None, days: str | None = None,
                 months: str | None = None, weeks: str | None = None, profile: str | None = None,
                 close_weeks: str | None = None, output_path: str | None = None) -> dict:
    """Change when ONE system runs, in a COPY of the model (new file as set_value). system: '#n'
    or a unique name; schedule: which of its schedules (1 = first, see describe_schedules).
    hours/days/months/weeks: BSim lists like '9-17' or '1-4 10-12' (hour n = (n-1):00-n:00, so
    working hours 08-17 are '9-17'; day 1 = Monday; '' clears months or weeks). profile: new
    DAY_PROFILE text such as '100%9-12 50%13-17' (only for DAY_PROFILE controls).
    close_weeks: e.g. '28-31' switches the system off in those BSim weeks (holiday) by taking
    them out of its time definitions (no match = off); works for every system type. A definition
    in partial months that overlap the weeks is refused (BSim cannot say 'months except weeks').
    Shared objects are copied first, so other systems keep their schedule ('copied' lists it).
    Returns the schedule before and after and the hours on per year."""
    from bsim_mcp.adapter import schedule_tools as st
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        s = _one(m, system)
        if s.tag != "SYSTEM":
            raise ModelError(f"{m.label(s)} is not a SYSTEM")
        if all(v is None for v in (hours, days, months, weeks, profile, close_weeks)):
            raise ModelError("Nothing to change: give hours, days, months, weeks, profile or close_weeks")
        year = st.simulation_year(m)
        hrs = st.year_hours(year)
        before = st.system_summary(m, s, hrs)
        ed = st.Editor(m)
        if any(v is not None for v in (hours, days, months, weeks)):
            ed.set_time(s, schedule, hour=hours, day=days, month=months, week=weeks)
        if profile is not None:
            ed.set_profile(s, schedule, profile)
        notes = ed.close_weeks(s, close_weeks, year) if close_weeks is not None else []
        if not ed.fields and not ed.added:
            raise ModelError("The schedule already has these values; nothing changed")
        after = st.system_summary(m, s, hrs)
        saved, _, _ = _save_structural(source, m, output_path, ed.added, set(), ed.fields)
    except (ModelError, ValueError, OSError) as e:
        return _error(e)
    pick = lambda d: {k: d[k] for k in ("schedules", "hours_on", "full_load_hours") if k in d}
    out = {"ok": True, "output": str(saved), "input_unchanged": str(source), "system": before["system"],
           "before": pick(before), "after": pick(after)}
    if ed.copied:
        out["copied"] = ed.copied
    if close_weeks:
        out["closed"] = st.weeks_as_dates(year, close_weeks)
        out["schedules_changed"] = notes
    return out



# ---- weather and period ------------------------------------------------------------------------------

@tool("read", "Vejrfiler")
def list_weather_files(folder: str | None = None) -> dict:
    """BSim weather files (.dry/.try) in the installation's Climate folder (next to BSimCLI.exe)
    and optionally another folder: station name, latitude/longitude, time zone, elevation, format
    and the days covered, read from each file's header. A name from this list can be given to
    set_weather. .epw files must first be imported in the BSim GUI (BSimCLI reads only .dry/.try)."""
    from bsim_mcp.adapter import weather as W
    files, problems = W.list_files(folder)
    out = {"ok": True, "climate_folder": str(W.climate_dir()) if W.climate_dir() else None, "files": files}
    if problems:
        out["problems"] = problems[:10]
    if W.climate_dir() is None:
        out["note"] = "BSIM_CLI_PATH is not set or has no Climate folder; only 'folder' was searched"
    return out


@tool("write", "Skift vejrfil (kopi)")
def set_weather(path: str, weather_file: str, update_location: bool = True, output_path: str | None = None) -> dict:
    """Use another weather file, in a COPY of the model (new file as set_value). weather_file: a
    name from list_weather_files (looked up in the Climate folder or next to the model) or a full
    path; the full path is stored. update_location=True also copies the station's latitude,
    longitude, time zone and elevation into the model's LOCATION, as the BSim GUI does when a
    weather file is chosen; the simulation computes the sun from LOCATION, not from the file."""
    from bsim_mcp.adapter import weather as W
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        f = W.resolve(weather_file, source)
        if f is None:
            raise W.WeatherError(f"Weather file '{weather_file}' not found (as a path, in the Climate folder or "
                                 "next to the model); see list_weather_files")
        if f.suffix.lower() not in W.SUFFIXES:
            raise W.WeatherError(f"{f.name}: BSimCLI reads .dry/.try files; import .epw in the BSim GUI first")
        head = W.read_header(f)
        before = {"weather_file": m.weather_file(), "location": W.location_dict(W.location(m)[1])}
        changed = W.set_weather(m, f, update_location)
        if not changed:
            raise ModelError("The model already uses this weather file and location")
        after = {"weather_file": m.weather_file(), "location": W.location_dict(W.location(m)[1])}
        saved, _, _ = _save_structural(source, m, output_path, set(), set(), set(changed))
    except (W.WeatherError, ModelError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), "before": before, "after": after,
            "weather": {k: head[k] for k in ("station", "format", "days", "first", "last")}}


@tool("write", "Sæt periode (kopi)")
def set_period(path: str, start: str, end: str, output_path: str | None = None) -> dict:
    """Set the simulation period, in a COPY of the model (new file as set_value). start/end:
    '2011-01-01' or BSim's '2011.1.1' (both days included), within ONE year: BSimCLI's result
    file only covers the first calendar year. Weekdays, and so schedules, follow that year's
    calendar. The guidelines assess a whole year (1.1-31.12)."""
    from bsim_mcp.adapter import weather as W
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        p = m.project()
        before = {"start": p.get("start", ""), "end": p.get("end", "")}
        changed, info = W.set_period(m, start, end)
        if not changed:
            raise ModelError("The model already has this period")
        saved, _, _ = _save_structural(source, m, output_path, set(), set(), set(changed))
    except (W.WeatherError, ModelError, OSError) as e:
        return _error(e)
    out = {"ok": True, "output": str(saved), "input_unchanged": str(source), "before": before, "after": info}
    s = W.parse_date(info["start"])
    if before["start"][:4] != info["start"][:4]:
        out["note"] = (f"The year changed: weekdays move (1 January {s.year} is a {s.strftime('%A')}), "
                       "so schedules with days and BSim weeks fall on other dates")
    if not (info["start"].endswith(".1.1") and info["end"].endswith(".12.31")):
        out["guideline"] = "not a single whole year: the guidelines assess 1.1-31.12"
    return out


# ---- constructions ---------------------------------------------------------------------------------

@tool("read", "Konstruktioner og lag")
def list_constructions(path: str, database: str | None = None) -> dict:
    """The build-ups (CONSTRUCTION_ELEMENT) the model's walls, roofs and floors use, with their
    layers (material, thickness, lambda, R) read from BSim's database (.disdb, the model's own
    unless database is given), how many constructions use each and their U-values. BSimCLI
    fetches the layers from the database by sfb code when simulating."""
    from bsim_mcp.adapter import constructions as K
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        db, problem = None, None
        try:
            db = K.database_for(m, source, database)
        except K.DatabaseError as e:
            problem = str(e)
        els = [K.element_in_model(m, e, db) for e in m.objects("CONSTRUCTION_ELEMENT")]
    except (ModelError, OSError) as e:
        return _error(e)
    out = {"ok": True, "database": str(db.path) if db else None, "elements": els}
    if problem:
        out["database_problem"] = problem
    return out


@tool("read", "Søg i konstruktionsdatabase")
def search_constructions(path: str, text: str | None = None, database: str | None = None,
                         include_windows: bool = False) -> dict:
    """Search the build-ups in BSim's database (the model's own .disdb unless database is given)
    by sfb code or name words, e.g. "wool" or "21.10". Gives sfb, name, total thickness and R
    (layers only, without surface resistances). Compare build-ups by R: U = 1 / (R + surface
    resistances, about 0.17 m²K/W for an outer wall). Apply one with set_construction."""
    from bsim_mcp.adapter import constructions as K
    try:
        source = Path(path).expanduser().resolve()
        db = K.database_for(_load(str(source)), source, database)
        hits = db.search(text, opaque_only=not include_windows)
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    return {"ok": True, "database": str(db.path), "count": len(hits), "build_ups": hits[:60],
            **({"note": f"showing 60 of {len(hits)}; narrow the text"} if len(hits) > 60 else {})}


@tool("write", "Skift opbygning (kopi)")
def set_construction(path: str, build_up: str, constructions: list[str] | None = None,
                     from_element: str | None = None, output_path: str | None = None) -> dict:
    """Give walls, roofs or floors another build-up from the model's database, in a COPY of the
    model (new file as set_value). build_up: the sfb code from search_constructions, e.g.
    "21.10.12". Choose what to change with from_element (every construction now using that
    build-up: its sfb, id or reference) and/or constructions (CONSTRUCTION names or references).
    An element with that sfb already in the model is reused, otherwise one is added. Thickness,
    resistance and U are written as BSim computes them (verified identical to BSimCLI --resave).
    Opaque build-ups only; windows and doors: search_windows + set_window."""
    from bsim_mcp.adapter import constructions as K
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        db = K.database_for(m, source)
        r = K.replace(m, db, build_up, constructions, from_element)
        if not r["fields"] and not r["added"]:
            raise ModelError("The chosen constructions already use this build-up")
        saved, _, _ = _save_structural(source, m, output_path, r["added"], set(), r["fields"])
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    b = r["build_up"]
    out = {"ok": True, "output": str(saved), "input_unchanged": str(source), "element": r["element"],
           "new_element": r["new_element"],
           "build_up": {"sfb": b["sfb"], "name": b["name"], "thickness": b["thickness"], "R": b["resistance"],
                        "layers": [f"{l['material']} {l['thickness_m'] * 1000:g} mm" for l in b["layers"]]},
           "changed": len(r["changes"]), "constructions": r["changes"][:20]}
    if r["u_left_to_bsim"]:
        out["note"] = ("U not written for " + ", ".join(r["u_left_to_bsim"][:5]) + ": a surface resistance is "
                       "left to BSim's defaults; BSimCLI computes U when simulating")
    return out


@tool("read", "Søg materialer")
def search_materials(path: str, text: str | None = None, kind: str = "construction",
                     database: str | None = None) -> dict:
    """Search the materials in BSim's database (the model's own .disdb unless database is given)
    by sfb code or name words, e.g. "wool" or "concrete". kind: construction (lambda W/mK,
    density, cp; layers of walls, roofs, floors), glazing (panes: centre U ug, g, light
    transmittance lt), frame (frames and panels: U) or all. Use them in make_construction and
    make_window; make a new one with make_material."""
    from bsim_mcp.adapter import constructions as K
    try:
        source = Path(path).expanduser().resolve()
        db = K.database_for(_load(str(source)), source, database)
        hits = K.search_materials(db, text, kind)
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    return {"ok": True, "database": str(db.path), "count": len(hits), "materials": hits[:80],
            **({"note": f"showing 80 of {len(hits)}; narrow the text"} if len(hits) > 80 else {})}


def _write_database(path: str, plan_fn, in_place: bool, output_path: str | None, apply_fn=None) -> dict:
    """Shared by make_material / make_construction / make_window. plan_fn(db) -> plan with rows;
    the rows go into a copy of the model's database next to the new model (which then points at
    it), or with in_place into the model's own database after a backup. apply_fn(model, db) may
    change the model further and returns (result, added, fields). A copy is removed on failure."""
    import shutil
    from datetime import datetime
    from bsim_mcp.adapter import constructions as K
    new_db = None
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        db = K.database_for(m, source)
        plan = plan_fn(db)
        if output_path:
            out = Path(output_path).expanduser()
            target = next_version_path(source, out) if out.is_dir() else out
        else:
            target = next_version_path(source)
        added, fields, backup = set(), set(), None
        if in_place:
            backup = db.path.with_name(f"{db.path.name}.bak-{datetime.now():%Y%m%d-%H%M%S}")
            try:
                shutil.copy2(db.path, backup)
            except OSError as e:
                raise K.DatabaseError(f"Cannot back up {db.path} ({e}); give in_place=false to write a copy") from None
            K.write_rows(db.path, plan)
            target_db = db.path
        else:
            new_db = target.with_suffix(".disdb")
            if new_db.exists():
                raise ModelError(f"{new_db} already exists; give another output_path")
            shutil.copy2(db.path, new_db)
            K.write_rows(new_db, plan)
            target_db = new_db
            proj = m.objects("DIS_PROJECT")[0]
            proj.find("database").text = str(new_db)
            fields.add((proj.get("rid"), "database"))
        written = K.Database(target_db)
        result = apply_fn(m, written) if apply_fn else None
        if result:
            added |= result["added"]
            fields |= result["fields"]
        saved = None
        if fields or added:
            saved, _, _ = _save_structural(source, m, str(target), added, set(), fields)
    except (K.DatabaseError, ModelError, OSError) as e:
        if new_db is not None and new_db.exists():
            new_db.unlink()
        return _error(e)
    out = {"ok": True, "database": str(target_db), "database_is_copy": not in_place, "_plan": plan,
           "_result": result, "_db": written}
    if backup:
        out["database_backup"] = str(backup)
    if saved:
        out.update({"output": str(saved), "input_unchanged": str(source)})
    return out


def _finish(out: dict, extra: dict, next_hint: str) -> dict:
    out.pop("_plan", None), out.pop("_result", None), out.pop("_db", None)
    out.update(extra)
    if "output" not in out:
        out["next"] = "the model is unchanged; " + next_hint
    elif "changed" not in out:
        out["next"] = "the new model points at the database copy; " + next_hint
    return out


@tool("write", "Nyt materiale i databasen (kopi)")
def make_material(path: str, kind: str, material: dict, in_place: bool = False,
                  output_path: str | None = None) -> dict:
    """Add a NEW material to BSim's database. kind and material:
    - construction: {"name": "PIR 022", "lambda": 0.022 (W/mK), "density": 30 (kg/m³), "cp": 1400 (J/kgK)}
    - glazing (a pane): {"name": "3-lags 0,5", "ug": 0.5 (centre U, W/m²K), "g": 0.5, "lt": 0.7,
      "diffuse_transm": 0 (optional)}; g is used at all angles, as for every pane in BSim's databases
    - frame (frame or panel): {"name": "Alu/træ", "u": 1.1 (W/m²K)}
    Optional "sfb" (default MCP.M001 / aMCP.G001 / MCP.F001; glazing must start with 'a', the
    others must not: that is how BSim tells panes from frames). Where it is written: as in
    make_construction (default a copy of the model's database next to a new model version that
    points at it; in_place=true: the model's own database after a backup). Use the material in
    make_construction or make_window."""
    from bsim_mcp.adapter import constructions as K
    out = _write_database(path, lambda db: K.plan_material(db, kind, material), in_place, output_path)
    if not out["ok"]:
        return out
    pl = out["_plan"]
    return _finish(out, {"material": {k: v for k, v in pl.items() if k not in ("rows", "absent")}},
                   "use the material in make_construction or make_window on that model")


@tool("write", "Ny opbygning i databasen (kopi)")
def make_construction(path: str, name: str, layers: list[dict], constructions: list[str] | None = None,
                      from_element: str | None = None, sfb: str | None = None, in_place: bool = False,
                      output_path: str | None = None) -> dict:
    """Make a NEW build-up (wall, roof, floor) from materials, write it into a database and
    optionally give it to constructions in a COPY of the model.
    name: up to 50 characters, e.g. "Ydervæg 250 mm mineraluld". layers, outside (or top) first:
    [{"material": "m11" or a name from search_materials, or a NEW material
    {"name", "lambda", "density", "cp"}, "thickness": 0.25 (metres), "resistance": 0 (optional
    extra m²K/W, e.g. for a cavity)}]. sfb: the new code (default MCP.001, MCP.002, ...).
    BSimCLI always takes build-ups from the database by sfb (layers in the model are thrown away
    before a run), so the build-up is written as rows in building_element and layer:
    - default: into a copy of the model's database next to the new model (<model>__vN.disdb), and
      the new model points at that copy; the original database is not changed;
    - in_place=true: into the model's own database (a backup .bak-<time> is made first), so
      other models using it see the new build-up too. Refused if the file cannot be written.
    constructions / from_element as in set_construction; without them the build-up is only added
    to the database (use set_construction later). R, thickness and U are computed as BSim does."""
    from bsim_mcp.adapter import constructions as K
    targets = bool(constructions or from_element)
    sfbs = []

    def plan(db):
        pl = K.plan_build_up(db, name, layers, sfb)
        sfbs.append(pl["sfb"])
        if targets:  # fail before anything is written
            K._pick_targets(_load(str(Path(path).expanduser().resolve())), constructions, from_element)
        return pl

    def apply(m, db):
        return K.replace(m, db, sfbs[0], constructions, from_element) if targets else None

    out = _write_database(path, plan, in_place, output_path, apply)
    if not out["ok"]:
        return out
    pl, r = out["_plan"], out["_result"]
    extra = {"build_up": {"sfb": pl["sfb"], "name": pl["name"], "thickness": pl["thickness"],
                          "R": pl["resistance"], "layers": pl["layers"]}}
    if pl["new_materials"]:
        extra["new_materials"] = pl["new_materials"]
    if r:
        extra.update({"element": r["element"], "changed": len(r["changes"]), "constructions": r["changes"][:20]})
        if r["u_left_to_bsim"]:
            extra["note"] = ("U not written for " + ", ".join(r["u_left_to_bsim"][:5]) + ": a surface resistance "
                             "is left to BSim's defaults; BSimCLI computes U when simulating")
    return _finish(out, extra, "give the build-up to constructions with set_construction")


@tool("write", "Ny vinduestype i databasen (kopi)")
def make_window(path: str, name: str, glazing: str | dict, psi: float = 0.0, frame: str | dict | None = None,
                frame_width: float = 0.0, panel: str | dict | None = None, panel_percent: float = 0.0,
                windows: list[str] | None = None, from_type: str | None = None, sfb: str | None = None,
                in_place: bool = False, output_path: str | None = None) -> dict:
    """Make a NEW window or door type, write it into a database and optionally give it to windows
    in a COPY of the model. glazing: an existing pane (sfb or name, search_materials kind=glazing)
    or a new one {"name", "ug" (centre U), "g", "lt"}. psi: the pane edge's linear loss (W/mK).
    frame: an existing frame material or a new one {"name", "u"}, with frame_width (m, seen from
    outside). panel (doors): a frame-kind material or {"name", "u"} covering panel_percent % of
    the area inside the frame. sfb: default MCP.001, MCP.002, ...
    Written as rows in building_element and layer (glazing, frame, panel: the layer order BSim
    reads) and, for new materials, in material and glazing_material / frame_material. Where it
    is written: as in make_construction (default a copy of the database next to the new model;
    in_place=true: the model's own database after a backup). windows / from_type as in
    set_window; each window's U is then written as BSim computes it from its size."""
    from bsim_mcp.adapter import constructions as K
    from bsim_mcp.adapter import windows as W
    targets = bool(windows or from_type)
    sfbs = []

    def plan(db):
        pl = K.plan_window(db, name, glazing, psi, frame, frame_width, panel, panel_percent, sfb)
        sfbs.append(pl["sfb"])
        if targets:
            W._pick(_load(str(Path(path).expanduser().resolve())), windows, from_type)
        return pl

    def apply(m, db):
        w = W.window_type(db, sfbs[0])
        if w["problems"]:
            raise K.DatabaseError("The new type reads back with problems: " + "; ".join(w["problems"]))
        return W.replace(m, db, sfbs[0], windows, from_type) if targets else None

    out = _write_database(path, plan, in_place, output_path, apply)
    if not out["ok"]:
        return out
    pl, r = out["_plan"], out["_result"]
    extra = {"type": W.summary(W.window_type(out["_db"], pl["sfb"]))}
    if pl["new_materials"]:
        extra["new_materials"] = pl["new_materials"]
    if r:
        extra.update({"element": r["element"], "changed": len(r["changes"]), "windows": r["changes"][:30]})
    return _finish(out, extra, "give the type to windows with set_window")


# ---- windows and doors ---------------------------------------------------------------------------

@tool("read", "Søg vinduestyper")
def search_windows(path: str, text: str | None = None, windows: list[str] | None = None,
                   database: str | None = None) -> dict:
    """Window and door types (COMPLETION_ELEMENT) in BSim's database (the model's own .disdb
    unless database is given), searched by sfb or name words (text, e.g. "SuperLavE" or "31.01").
    Per type: the pane's centre U (ug, W/m²K), total solar transmittance g and light transmittance
    lt (both at normal incidence), psi of the pane edge (W/mK), the frame (material, U, width) and
    a panel share if any. A type with 'problems' is incomplete in the database and is refused by
    set_window. The whole-window U depends on the window's size: give windows (WINDOOR names or
    references) to get the U each type would give them, computed as BSim does
    (U = (A_glass*ug + perimeter*psi + A_frame*U_frame + A_panel*U_panel) / A).
    Types already in the model are marked with in_model and how many windows use them."""
    from bsim_mcp.adapter import constructions as K
    from bsim_mcp.adapter import windows as W
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        db = K.database_for(m, source, database)
        if not db.glazing_readable:
            raise K.DatabaseError(f"The glazing data in {db.path.name} cannot be read (an old Access 97 file and no "
                                  "32-bit Jet driver); give database=<a newer .disdb such as BSim2011.disdb from the BSim installation>")
        hits = W.search(db, text)
        used: dict[str, int] = {}
        for w in m.objects("WINDOOR"):
            t = m.by_rid(field_text(w, "of_type"))
            if t is not None:
                used[field_text(t, "sfb")] = used.get(field_text(t, "sfb"), 0) + 1
        targets = []
        for t in windows or []:
            found = [c for c in m.find(t) if c.tag == "WINDOOR"]
            if not found:
                raise ModelError(f"No window/door '{t}'")
            targets += found
        for h in hits:
            if h["sfb"] in used:
                h["in_model"] = used[h["sfb"]]
            if targets and not h.get("problems"):
                wt = W.window_type(db, h["sfb"])
                us = {}
                for c in targets:
                    try:
                        us[field_text(c, "id")] = round(W.window_u(m, c, wt)["u"], 3)
                    except ModelError as e:
                        us[field_text(c, "id")] = str(e)
                h["u_window"] = us
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    return {"ok": True, "database": str(db.path), "count": len(hits), "types": hits[:60],
            **({"note": f"showing 60 of {len(hits)}; narrow the text"} if len(hits) > 60 else {})}


@tool("write", "Skift vinduestype (kopi)")
def set_window(path: str, window_type: str, windows: list[str] | None = None, from_type: str | None = None,
               output_path: str | None = None) -> dict:
    """Give windows and doors another type (pane + frame) from the model's database, in a COPY of
    the model (new file as set_value). window_type: the sfb code from search_windows, e.g.
    "31.01.13". Choose what to change with from_type (every window now using that type: its sfb,
    name, id or reference, e.g. "Door with glazing") and/or windows (WINDOOR names or references).
    A type with that sfb already in the model is reused, otherwise one is added. Each window's U
    is written as BSim computes it from its size; BSimCLI fetches the pane's g-value, light
    transmittance and U from the database by sfb when simulating. Geometry, shading and
    venting of the windows are not changed. Types that are incomplete in the database are refused."""
    from bsim_mcp.adapter import constructions as K
    from bsim_mcp.adapter import windows as W
    try:
        source = Path(path).expanduser().resolve()
        m = _load(str(source))
        db = K.database_for(m, source)
        r = W.replace(m, db, window_type, windows, from_type)
        if not r["fields"] and not r["added"]:
            raise ModelError("The chosen windows already use this type")
        saved, _, _ = _save_structural(source, m, output_path, r["added"], set(), r["fields"])
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    return {"ok": True, "output": str(saved), "input_unchanged": str(source), "element": r["element"],
            "new_element": r["new_element"], "type": W.summary(r["type"]),
            "changed": len(r["changes"]), "windows": r["changes"][:30]}


# ---- geometry ------------------------------------------------------------------------------------

@tool("write", "Byg model af rum (ny fil)")
def build_model(template: str, output_path: str, rooms: list[dict], windows: list[dict] | None = None,
                constructions: dict[str, str] | None = None, adiabatic_as: str = "self",
                neighbour_depth: float = 1.0) -> dict:
    """Draw a NEW model from box-shaped rooms, for when there is no BSim drawing, IFC or floor
    plan to start from. template: an existing BSim model; its project, site, weather file,
    database, defaults and element types are kept, its rooms, geometry and systems are not (the
    template itself is not changed). output_path: the new file (must not exist).
    rooms: [{"id": "Klasse", "x": 0, "y": 0, "z": 0, "width": 8.4, "depth": 7.2, "height": 3.0,
    "zone": "Klasse", "adiabatic": ["north", "east", "west", "floor", "ceiling"]}]. Axes: x east,
    y north, z up; width is along x, depth along y; sizes in metres, measured to the middle of the
    walls as BSim draws them (BSim subtracts the walls itself for floor area and volume). Each
    room is its own thermal zone unless several share a zone name. Rooms that touch must share
    whole sides (same size); that side becomes an internal wall or floor. A side listed in
    adiabatic (one inside the building, towards rooms not modelled) faces the room's own zone:
    its outside finish has Facing = the zone, so both sides exchange heat with the zone and no
    heat leaves (internal_wall/internal_floor build-up, half its thickness off the room as for a
    shared wall). adiabatic_as="neighbour" instead puts a neighbour room behind the side
    (neighbour_depth deep) that follows the zone's temperature, as BSim's example Office2 does.
    All other free sides face outside (walls, roof, floor to outside air).
    windows: [{"room": "Klasse", "wall": "south", "width": 2.2, "height": 1.8, "sill": 0.9,
    "count": 3}] spaced evenly, or with "offset" (m from the wall's left end seen from outside;
    with count, "spacing" between them), optional "type" (window type sfb, see search_windows),
    "overhang": {"depth": 1.2, "distance": 0.3} (m; distance above the window's top), "id".
    constructions: role -> sfb (or name) for external_wall, internal_wall, roof, ground_floor,
    internal_floor, window; unset roles use the template's DEFAULTS. Change any of them afterwards
    with set_construction / set_window. No systems are made: add them with add_system.
    Verified: Office2's office rebuilt with this tool simulates hour by hour identically to the
    original, both ways (docs/geometry.md)."""
    from bsim_mcp.adapter import constructions as K
    from bsim_mcp.adapter import geometry as G
    try:
        source = Path(template).expanduser().resolve()
        target = Path(output_path).expanduser().resolve()
        if target.exists():
            raise ModelError(f"{target} already exists; give a new file name")
        if target.suffix.lower() not in (".xml", ".disxml", ".bsimxml"):
            raise ModelError("output_path must end in .xml, .disxml or .bsimxml")
        m = _load(str(source))
        db = None
        try:
            db = K.database_for(m, source)
        except K.DatabaseError:
            db = None
        r = G.build(m, rooms, windows, constructions, float(neighbour_depth), db, adiabatic_as)
        if db is not None and target.parent != source.parent:  # keep the database findable from the new place
            for p in m.objects("DIS_PROJECT"):
                if p.find("database") is not None:
                    p.find("database").text = str(db.path.resolve())
        saved = m.save_as(target)
        check = Model.load(saved)
        issues = check.validate()
        if issues:
            saved.unlink()
            raise ModelError(f"The built model did not validate ({issues[:3]}); nothing was kept")
    except (K.DatabaseError, ModelError, OSError) as e:
        return _error(e)
    zone_rooms = [x for x in r["rooms"] if x["zone"]]
    return {"ok": True, "output": str(saved), "template_unchanged": str(source), "zones": r["zones"],
            "rooms": zone_rooms, "neighbour_rooms": [x["room"] for x in r["rooms"] if not x["zone"]],
            "constructions": r["faces"][:60], "windows": r["windows"][:60],
            "next": "add systems with add_system (the template's systems are not copied), then check_model"}


# ---- parameter variation -------------------------------------------------------------------------

@tool("write", "Opret parametervariation")
def create_variation(path: str, parameters: list[dict], samples: int = 20, sampling: str = "sobol",
                     seed: int = 0, start_row: int = 1, include_baseline: bool = True,
                     output_dir: str | None = None) -> dict:
    """Make a parameter variation: many variants of one baseline model (the input is never changed).
    Writes <model folder>/variations/<model>_<time>/models/0000 (baseline), 0001, ... plus
    input_matrix.csv and variation.json. Next: run_variation.
    parameters: list of {"name", "xpath" (str or list; field elements, all hits are set, e.g.
    "DIS2/INFILTRATION/basic_air_change" or "/DIS2/HEATING_CTRL[id='HeatCtrl357']/set_point"; omit
    for a helper used only in expressions), exactly one of:
      "range": [min, max]            continuous; with "step": n discrete levels min, min+step, ...
      "values": [a, b, ...]          one of the listed values (numbers or text like '31.01.100')
      "normal": {"mean","std","min","max"}  normal distribution cut at min/max
      "table": [[..], [..]]          row and column picked by two seeds ("dim": [row_dim, col_dim])
      "expression": "ceil(Areal/2)"  from other parameters' names, s (own seed), d1, d2 (dim seeds);
                                     functions min max abs round ceil floor sqrt log exp norm_inv
      "value": x                     the same value in all models
    optional "dim": n (parameters with the same dim share one seed and vary together, like
    'Parameter Dim.' in the Excel sheet), "decimals": n (rounding)}.
    sampling: sobol (scrambled, scipy) | random | grid (all combinations of discrete levels; samples
    ignored). seed and start_row make the series reproducible and continuable (start_row=21 gives
    the next 20 after a first run of 20). Each model is validated and compared with the baseline."""
    try:
        out = pv.create(path, parameters, samples, sampling, seed, start_row, include_baseline, output_dir)
    except (pv.VariationError, ModelError, OSError) as e:
        return _error(e)
    spec = out["spec"]
    names = [p["name"] for p in spec["parameters"]]
    rows = spec["models"]
    preview = [{"model": m["id"], **{n: m["values"].get(n) for n in names}} for m in rows[:6]]
    ranges = {}
    for n in names:
        vals = [m["values"].get(n) for m in rows if not m.get("baseline")]
        nums = [v for v in vals if isinstance(v, (int, float))]
        ranges[n] = ({"min": min(nums), "max": max(nums)} if len(nums) == len(vals) and nums
                     else {"distinct": len({str(v) for v in vals})})
    extra = {"warnings": out["warnings"]} if out["warnings"] else {}
    return {"ok": True, **extra, "dir": str(out["dir"]), "models": len(rows), "baseline_included": include_baseline,
            "sampling": spec["sampling"], "dims": spec["dims"], "baseline_values": spec["baseline_values"],
            "ranges": ranges, "preview": preview,
            "next": "run_variation(dir, models='0-3') to test a few first, then run_variation(dir) for the rest"}


def run_variation(variation_dir: str, models: str | None = None, workers: int = 4,
                  variables: list[str] | None = None, params: str | None = None, keep_raw: bool = False,
                  timeout_minutes: float = 60, rerun: bool = False, wait_seconds: float = 0) -> dict:
    """Simulate the models of a variation with BSimCLI, several at a time (workers, 1-16; one per CPU
    core is a good maximum). Runs in the background: returns at once; follow with
    get_variation_status. models: e.g. '0-3' or '1-100, 150' (default: all not yet OK); models that
    ran OK are skipped unless rerun=True. variables/params as in run_simulation (an empty result list
    in the model gets the default variables). The large .g97/.s97 files are deleted after an OK run
    unless keep_raw=True. wait_seconds: wait up to this long (max 3000) and return the status.
    stop(dir) stops it; models not yet simulated then get status CANCELLED, and run_variation
    later continues with them."""
    try:
        r = pv.run(variation_dir, models, workers, variables, params, keep_raw, timeout_minutes * 60, rerun)
    except (pv.VariationError, cli.BSimCliNotConfigured, OSError) as e:
        return _error(e)
    if wait_seconds > 0:
        t = pv._JOBS.get(str(Path(r["dir"]).resolve()))
        if t is not None:
            t.join(min(wait_seconds, 3000))
    return _variation_reply(r)


def _variation_reply(r: dict) -> dict:
    out = {"ok": True, "dir": str(r["dir"]), "queued": r["queued"], "workers": r["workers"]}
    st = pv.status(r["dir"])
    out.update({k: st[k] for k in ("running", "counts") if k in st})
    out["next"] = ("get_variation_status(dir) until running is false, then variation_results(dir)" if st["running"]
                   else "variation_results(dir)")
    return out


def _variation_done(vdir: Path, queued: int) -> int:
    counts = pv.status(vdir)["counts"]
    return max(0, queued - counts.get("QUEUED", 0) - counts.get("RUNNING", 0))


async def _run_variation_mcp(variation_dir: str, models: str | None = None, workers: int = 4,
                             variables: list[str] | None = None, params: str | None = None,
                             keep_raw: bool = False, timeout_minutes: float = 60, rerun: bool = False,
                             wait_seconds: float = 0, ctx: Context | None = None) -> dict:
    try:
        r = await anyio.to_thread.run_sync(
            lambda: pv.run(variation_dir, models, workers, variables, params, keep_raw, timeout_minutes * 60, rerun))
    except (pv.VariationError, cli.BSimCliNotConfigured, OSError) as e:
        return _error(e)
    vdir, end = Path(r["dir"]), time.monotonic() + min(max(wait_seconds, 0), 3000)
    try:
        while pv.is_running(vdir) and time.monotonic() < end:
            done = await anyio.to_thread.run_sync(lambda: _variation_done(vdir, r["queued"]))
            await _progress(ctx, done, r["queued"], f"{done} af {r['queued']} modeller simuleret")
            await anyio.sleep(1)
    except anyio.get_cancelled_exc_class():
        cli.stop_group(vdir)  # the client cancelled while waiting: stop the variation
        raise
    return _variation_reply(r)


_run_variation_mcp.__doc__ = run_variation.__doc__ + (
    " While it waits it sends progress (models done of queued); cancelling the call stops the variation.")
tool("run", "Kør parametervariation", name="run_variation")(_run_variation_mcp)


@tool("read", "Status for variation", output=SC.VariationStatus)
def get_variation_status(variation_dir: str) -> dict:
    """Progress of a variation: counts per status (OK, RUNNING, QUEUED, NOT_RUN, failures,
    INTERRUPTED if the server stopped mid-run: run_variation again continues), estimated minutes
    left, and up to 10 failed models with the reason."""
    try:
        return {"ok": True, **pv.status(variation_dir)}
    except (pv.VariationError, OSError) as e:
        return _error(e)


@tool("write", "Resultater af variation")
def variation_results(variation_dir: str, metrics: list[dict] | None = None, time: str | dict = "all",
                      name: str = "resultater") -> dict:
    """Aggregate the variation's results: one row per model with its input values and key figures.
    Writes <name>.xlsx and <name>_dataexplorer.txt (tab-separated, decimal point, for
    buildingdesign.moe.dk/dataexplorer) in the variation folder; returns per key figure min,
    median, max (with model ids), the baseline value and a sensitivity ranking (Spearman rho of
    each input against the key figure; text values are ranked by their order in 'values').
    metrics: list of {"variable": "Top", "object": "ThermalZone1", "evaluation": sum|max|min|mean|
    hours_above|hours_below, "value": 27 (for hours_above/below; the limit itself is not counted)}.
    Default: per zone hours above 26 and 27 °C and max of Top, and kWh of qHeating/qCooling.
    time: 'all' | 'inuse' (Mon-Fri hours 9-16 = 08:00-16:00) | {"weekdays": [1..7 or 'man'..],
    "hours": [first, last] (hour n ends at n:00), "exclude": [["07-01", "08-15"]], "reverse": false}."""
    try:
        r = pv.aggregate(variation_dir, metrics, time, name)
    except (pv.VariationError, ResultsError, OSError) as e:
        return _error(e)
    out = {"ok": True, **{k: (str(v) if isinstance(v, Path) else v) for k, v in r.items() if not k.startswith("_")}}
    if r["missing"]:
        out["missing"] = _short(r["missing"], 10)
    return out


@tool("write", "Parallelkoordinatplot")
def variation_pcp(variation_dir: str, metrics: list[dict] | None = None, time: str | dict = "all",
                  outputs: list[str] | None = None, color_by: str | None = None, name: str = "pcp",
                  tom_repetitions: int = 300, open_in_browser: bool = False) -> dict:
    """Interactive parallel coordinate plot (PCP) of a variation as ONE self-contained HTML file
    (<variation>/<name>.html; works offline, no server). One axis per varied input and per key
    figure, one line per model coloured by color_by (green = lowest); histograms on the axes;
    filter by dragging on the axes or typing min/max; tables of the visible models and their min/max;
    CSV export of the visible models; TOM sensitivity (share of each input in the total sensitivity
    per key figure, with a random Dummy input as noise reference) for all data and, in the page, for
    the visible models only. metrics and time as in variation_results (the same key figures are
    computed and also written to <name>_data.xlsx); outputs: which result columns to show (default
    all), color_by: one of them. Inputs that do not vary are left out; text inputs become categories.
    Returns the path and the TOM ranking; open_in_browser=True opens the file."""
    from bsim_mcp.adapter import pcp
    try:
        if not 10 <= tom_repetitions <= 5000:
            raise pcp.PcpError("tom_repetitions must be 10-5000")
        r = pv.aggregate(variation_dir, metrics, time, name + "_data")
        vdir = Path(r["xlsx"]).parent
        out = pcp.build(r["_table"], vdir / f"{name}.html", outputs=outputs, color_by=color_by,
                        reps=tom_repetitions, title=f"Parametervariation: {Path(r['_table']['source']).name}",
                        time_desc=r["time"])
    except (pv.VariationError, pcp.PcpError, ResultsError, OSError) as e:
        return _error(e)
    if open_in_browser:
        import webbrowser
        webbrowser.open(out["html"].as_uri())
    res = {"ok": True, **{k: (str(v) if isinstance(v, Path) else v) for k, v in out.items()},
           "data_xlsx": str(r["xlsx"])}
    if out["models"] < 30:
        res["note"] = (f"Only {out['models']} models: TOM is unreliable below about 30 "
                       "(the page recomputes it for at least 30 visible models)")
    return res



# ---- goal seeking and trade-offs ---------------------------------------------------------------------

def find_value(path: str, xpath: str | list[str], low: float, high: float, requirements: list[dict],
               prefer: str = "low", step: float | None = None, time: str | dict = "all", workers: int = 4,
               wait_seconds: float = 300, output_dir: str | None = None) -> dict:
    """Goal seek: the value of one input closest to the preferred end of [low, high] that still
    meets every requirement, found by simulating a few values per round in parallel and
    narrowing down to one step. Example: the lowest basic air change that keeps hours above
    27 °C in use <= 100 -> xpath "/DIS2/INFILTRATION/basic_air_change", low 0.1, high 2,
    prefer "low", step 0.05, time "inuse", requirements [{"variable": "Top", "object":
    "ThermalZone1", "evaluation": "hours_above", "value": 27, "max": 100}].
    xpath: field(s) set to the value (all hits; a list moves several together). requirements:
    variable/object/evaluation/value as in variation_results plus "max" (result <= max) or
    "min" (result >= min); all must hold. time: as in variation_results. Assumes the effect is
    monotonic; if the tested values switch between met and unmet more than once it says so.
    Runs in the background; waits up to wait_seconds, then returns the progress. Follow up with
    find_value_status(dir). The input model is never changed; every tested model and run is in
    <model folder>/searches/<model>_<time>/, and result.model is the model with the found value."""
    from bsim_mcp.adapter import goalseek as gs
    try:
        sdir = gs.create(path, xpath, low, high, requirements, time, prefer, step, output_dir)
        gs.run(sdir, workers)
        gs.wait(sdir, min(max(wait_seconds, 0), 3000))
        return {"ok": True, **gs.summary(sdir)}
    except (gs.SearchError, pv.VariationError, ModelError, cli.BSimCliNotConfigured, OSError) as e:
        return _error(e)


async def _find_value_mcp(path: str, xpath: str | list[str], low: float, high: float, requirements: list[dict],
                          prefer: str = "low", step: float | None = None, time: str | dict = "all",
                          workers: int = 4, wait_seconds: float = 300, output_dir: str | None = None,
                          ctx: Context | None = None) -> dict:
    from bsim_mcp.adapter import goalseek as gs
    import time as _time
    try:
        sdir = await anyio.to_thread.run_sync(
            lambda: gs.create(path, xpath, low, high, requirements, time, prefer, step, output_dir))
        await anyio.to_thread.run_sync(lambda: gs.run(sdir, workers))
    except (gs.SearchError, pv.VariationError, ModelError, cli.BSimCliNotConfigured, OSError) as e:
        return _error(e)
    end, key = _time.monotonic() + min(max(wait_seconds, 0), 3000), str(Path(sdir).resolve())
    try:
        while gs._JOBS.get(key) is not None and gs._JOBS[key].is_alive() and _time.monotonic() < end:
            s = await anyio.to_thread.run_sync(lambda: gs.summary(sdir))
            await _progress(ctx, s["rounds"], gs.MAX_ROUNDS,
                            f"runde {s['rounds']}, {s['simulations']} simuleringer")
            await anyio.sleep(1)
    except anyio.get_cancelled_exc_class():
        cli.stop_group(sdir)  # the client cancelled while waiting: stop the search
        raise
    return {"ok": True, **gs.summary(sdir)}


_find_value_mcp.__doc__ = find_value.__doc__ + (
    " While it waits it sends progress (rounds); cancelling the call stops the search; stop(dir) too.")
tool("run", "Målsøgning", name="find_value", output=SC.SearchStatus)(_find_value_mcp)


@tool("read", "Status for målsøgning", output=SC.SearchStatus)
def find_value_status(search_dir: str, wait_seconds: float = 0) -> dict:
    """Progress or result of a find_value search: state (running/done/error), every tested
    value with its results, and the result (value, model, results) when done."""
    from bsim_mcp.adapter import goalseek as gs
    try:
        gs.wait(search_dir, min(max(wait_seconds, 0), 3000))
        return {"ok": True, **gs.summary(search_dir)}
    except gs.SearchError as e:
        return _error(e)


@tool("write", "Pareto-front")
def variation_pareto(variation_dir: str, objectives: list[dict], metrics: list[dict] | None = None,
                     time: str | dict = "all", max_rows: int = 20) -> dict:
    """Trade-offs in a run variation: the models that no other model beats on every objective
    (the Pareto front), e.g. fewest hours above 27 °C AND least heating. objectives:
    [{"metric": "<column name from variation_results>", "direction": "min" | "max"}, ...] (2 or
    more). metrics and time as in variation_results (they define the columns). Returns the
    front sorted by the first objective, with inputs and objective values, and writes
    <variation>/pareto.csv."""
    import csv
    from bsim_mcp.adapter import goalseek as gs
    try:
        if len(objectives) < 2:
            raise gs.SearchError("Give at least two objectives (one objective has a single best model)")
        r = pv.aggregate(variation_dir, metrics, time, "pareto_data")
        tbl = r["_table"]
        front = gs.pareto(tbl, objectives)
    except (gs.SearchError, pv.VariationError, ResultsError, OSError) as e:
        return _error(e)
    h = tbl["header"]
    params = [p["name"] for p in tbl["parameters"]]
    obj_cols = [o["metric"] for o in objectives]
    first = h.index(obj_cols[0])
    sign = 1 if objectives[0].get("direction", "min") == "min" else -1
    front.sort(key=lambda i: sign * tbl["rows"][i][first])
    rows = [{"model": tbl["rows"][i][0], **{p: tbl["rows"][i][h.index(p)] for p in params},
             **{c: round(tbl["rows"][i][h.index(c)], 2) for c in obj_cols}} for i in front]
    out_csv = Path(r["xlsx"]).parent / "pareto.csv"
    with out_csv.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]) if rows else ["model"], delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return {"ok": True, "models_compared": sum(1 for b in tbl["baseline"] if not b), "front_size": len(rows),
            "objectives": [f"{o['metric']} ({o.get('direction', 'min')})" for o in objectives],
            "front": rows[:max_rows], "csv": str(out_csv),
            **({"more": f"{len(rows) - max_rows} more in the csv"} if len(rows) > max_rows else {})}


@tool("write", "Word-rapport")
def make_report(run_dir: str, room_types: dict[str, str] | None = None, klasse: str = "standard",
                variation_dir: str | None = None, title: str | None = None, output_path: str | None = None) -> dict:
    """Write a Word report (.docx, Danish) of a finished run: model and assumptions (period,
    weather, zones, constructions, systems and their schedules in plain text), the model check
    and the assessment against the indoor-climate guideline (needs room_types as for
    check_model), key results per zone with a monthly heating/cooling chart and a temperature
    duration curve, and optionally a parameter variation's spread and sensitivity
    (variation_dir). Saved in the run folder unless output_path is given."""
    from bsim_mcp import report
    try:
        return report.build(run_dir, room_types, klasse, variation_dir, title, output_path)
    except (report.ReportError, ModelError, ResultsError, OSError) as e:
        return _error(e)


# ---- stop ---------------------------------------------------------------------------------------

# ---- IFC and floor plans --------------------------------------------------------------------------

@tool("read", "Læs IFC-model")
def read_ifc(path: str) -> dict:
    """Overview of an IFC building model (.ifc/.ifczip, IFC2X3/IFC4) as a basis for building or
    checking a BSim model: storeys, spaces (name, long name/use, floor area, volume), external
    windows and doors by orientation (N, NØ, Ø, ... from the geometry and true north), and the
    constructions of walls, roofs and slabs by type (external or not, U-value, material layers with
    thickness, area). Values come from the IFC's quantity and property sets when present, else from
    the geometry. Revit (.rvt) cannot be read: export IFC from Revit. Details: ifc_spaces,
    ifc_element; comparison with a BSim model: compare_ifc."""
    try:
        f = IFC.open_ifc(path)
        return {"ok": True, **IFC.overview(f, Path(path).expanduser())}
    except IFC.IfcError as e:
        return _error(e)


@tool("read", "IFC-rum")
def ifc_spaces(path: str) -> dict:
    """Every IfcSpace of an IFC file with GlobalId, name, long name, storey, use (OccupancyType),
    floor area, height and volume, and where each value came from (quantity set or geometry).
    Use the use/long name to suggest room types for check_model (ask the user to confirm)."""
    try:
        return {"ok": True, "spaces": IFC.spaces(IFC.open_ifc(path))}
    except IFC.IfcError as e:
        return _error(e)


@tool("read", "IFC-element")
def ifc_element(path: str, id: str) -> dict:
    """One IFC element by GlobalId, step id ('#123') or name (a space's long name also works):
    class, type, storey, material layers and all property and quantity sets (e.g. U-value,
    g-value, IsExternal, areas)."""
    try:
        found = IFC.element(IFC.open_ifc(path), id)
    except IFC.IfcError as e:
        return _error(e)
    if not found:
        return _error(ValueError(f"No element with GlobalId, #id or name '{id}'"))
    return {"ok": True, "count": len(found), "elements": found}


@tool("read", "Sammenlign BSim-model med IFC")
def compare_ifc(path: str, ifc_path: str, mapping: dict[str, str] | None = None, tolerance_pct: float = 5) -> dict:
    """Compare a BSim model with the IFC model of the building, to find where the BSim model does
    not match the design: per room floor area and volume (BSim room vs IfcSpace), and per
    construction category (external wall, roof, floor to ground, external windows/doors) total
    area and U-values. Rooms are paired by equal name (BSim room or zone id = IfcSpace name or long
    name) unless mapping gives {"<BSim room or zone id>": "<IfcSpace name, long name or GlobalId>"}.
    Differences above tolerance_pct are listed in 'afviger'. Areas are not defined the same way
    everywhere: BSim floor areas are inside the room's inner shell and wall areas may include
    windows, so a few percent is normal; a large difference is a sign of an error."""
    try:
        m = _load(path)
        f = IFC.open_ifc(ifc_path)
        out = IFC.compare(m, f, mapping, tolerance_pct)
    except (ModelError, IFC.IfcError) as e:
        return _error(e)
    out["ok"] = True
    if not out["rooms"]:
        out["next"] = ("No room was paired: give mapping, e.g. {\"Room1\": \"1.01\"} (list_zones for BSim rooms, "
                       "ifc_spaces for IFC names)")
    return out


def read_drawing(path: str, pages: str | None = None, region: list[float] | None = None,
                 max_px: int = DR.DEFAULT_MAX_PX, output_dir: str | None = None) -> dict:
    """Read a floor plan or other drawing (PDF, or an image: PNG, JPG, TIF) so you can see it.
    Each page comes back as an image, and from a vector PDF also its text with positions (mm from
    the top left), the scale (e.g. 1:100) and the room labels with their areas ('Kontor 1.12',
    19.6 m²), which are exact. pages: '1', '2-3' or '1,4' (at most 4 per call; default the first
    pages). region: [x0, y0, x1, y1] as fractions of the page from the top left, to zoom in on a
    part for a sharper image, e.g. [0.5, 0, 1, 0.5] for the top right quarter. max_px: longest
    image edge (default 1568). The images are also saved as PNG in output_dir (default a folder
    '<name>_sider' next to the drawing). Use the room areas and names to check or build the BSim
    model (compare with list_zones); measure from the image only as a rough check."""
    try:
        return {"ok": True, **DR.read(path, pages, region, max_px, output_dir)}
    except (DR.DrawingError, OSError, ValueError) as e:
        return _error(e)


def _read_drawing_mcp(path: str, pages: str | None = None, region: list[float] | None = None,
                      max_px: int = DR.DEFAULT_MAX_PX, output_dir: str | None = None):
    """The same, with the page images attached to the reply so Claude can look at them."""
    out = read_drawing(path, pages, region, max_px, output_dir)
    if not out.get("ok"):
        return out
    content = [TextContent(type="text", text=json.dumps(out, ensure_ascii=False, indent=1))]
    for pg in out["pages"]:
        data = Path(pg["image"]).read_bytes()
        content.append(ImageContent(type="image", data=base64.b64encode(data).decode("ascii"), mime_type="image/png"))
    return CallToolResult(content=content, structured_content=out)


_read_drawing_mcp.__doc__ = read_drawing.__doc__
tool("write", "Læs plantegning", name="read_drawing")(_read_drawing_mcp)


@tool("stop", "Stop kørsel")
def stop(folder: str) -> dict:
    """Stop a running simulation, parameter variation or find_value search, given its folder
    (run_dir, variation dir or search dir). BSimCLI processes are ended. A stopped simulation
    gets status CANCELLED; in a variation the models not yet simulated get CANCELLED and
    run_variation continues with them later; a search gets state 'cancelled'. Finished work is
    kept. Only runs started by this server process can be stopped."""
    from bsim_mcp.adapter import goalseek as gs
    from bsim_mcp.adapter import housekeeping as H
    d = Path(folder).expanduser().resolve()
    m = H._marker(d) if d.is_dir() else None
    kind = m[0] if m else ("run" if (d / cli.STATUS_FILE).is_file() else None)
    if kind is None:
        return _error(ValueError(f"{d} is not a run, variation or search folder of this plugin"))
    if kind == "run":
        stopped = cli.cancel(d)
        if stopped:
            cli.wait(cli._RUNS[d], 10)
        out = {"ok": True, "kind": kind, "stopped": stopped, "status": cli.status(d).get("status")}
    else:
        jobs = pv._JOBS if kind == "variation" else gs._JOBS
        job = jobs.get(str(d))
        running = job is not None and job.is_alive()
        n = cli.stop_group(d)
        if running:
            job.join(30)
        out = {"ok": True, "kind": kind, "stopped": running, "simulations_stopped": n}
        if kind == "variation":
            out["counts"] = pv.status(d)["counts"]
        else:
            out["state"] = gs.summary(d)["state"]
    if not out["stopped"]:
        out["note"] = "it was not running in this server (finished, or started by another session)"
    return out


# ---- housekeeping ----------------------------------------------------------------------------------

@tool("read", "Kørsler og pladsforbrug", output=SC.ListRuns)
def list_runs(folder: str) -> dict:
    """The plugin's runs, variations and searches under a folder (e.g. the model's folder), largest
    first: kind, status, age in days (newest file), size, the size of BSim's raw binary logs
    (raw_mb) and of superseded re-runs inside variations/searches (stale_runs, stale_mb). 'busy'
    marks folders that are running or changed in the last 10 minutes; clean_runs leaves them alone."""
    from bsim_mcp.adapter import housekeeping as H
    try:
        d = H.listing(folder)
    except (H.HousekeepingError, OSError) as e:
        return _error(e)
    rows = d.pop("items")
    return {"ok": True, **d, "items": rows[:40], **({"note": f"showing the 40 largest of {len(rows)}"}
                                                   if len(rows) > 40 else {})}


def clean_runs(folder: str, what: str = "raw", older_than_days: float = 0, dry_run: bool = True) -> dict:
    """Free disk space in the plugin's own run, variation and search folders under folder. what:
    'raw' = BSim's binary logs (.g97/.s97; the plugin's tools read only the _res.txt result file,
    but BSim's GUI result viewer needs them), 'stale' = superseded re-runs inside variations and
    searches (the spec no longer points at them), 'all' = whole run/variation/search folders.
    older_than_days: only folders whose newest file is older. dry_run=True (default) only reports
    what would be deleted and how much: show that to the user and get a yes before dry_run=False.
    Only folders recognised by run.json/variation.json/search.json are touched; running or
    recently changed ones are skipped; input models are never inside them."""
    from bsim_mcp.adapter import housekeeping as H
    try:
        return {"ok": True, **H.clean(folder, what, older_than_days, dry_run)}
    except (H.HousekeepingError, OSError) as e:
        return _error(e)


class ConfirmDelete(BaseModel):
    slet: bool = Field(title="Slet", description="Ja: slet det viste. Nej: slet intet.")


WHAT_DA = {"raw": "BSim's binære logfiler (.g97/.s97)", "stale": "forældede genkørsler",
           "all": "hele kørsels-, variations- og søgemapper"}


def _ask_clean(folder: str, what: str = "raw", older_than_days: float = 0, dry_run: bool = True,
               ctx: Context | None = None):
    """Before a real delete, show the user what goes and ask, when the client can ask."""
    caps = ctx.client_capabilities if ctx is not None else None
    if dry_run or caps is None or caps.elicitation is None:
        return None
    preview = clean_runs(folder, what, older_than_days, dry_run=True)
    if not preview.get("ok") or not preview.get("would_delete"):
        return None  # an error or nothing to delete: the tool reports it
    lines = [f"Slet {preview['would_delete']} elementer ({preview['mb']} MB): {WHAT_DA.get(what, what)} i {folder}?"]
    lines += [f"  {Path(f['path']).name}: {f['entries']}" for f in preview["from"][:10]]
    if len(preview["from"]) > 10:
        lines.append(f"  ... og {len(preview['from']) - 10} mapper mere")
    return Elicit("\n".join(lines), ConfirmDelete)


async def _clean_runs_mcp(folder: str, what: str = "raw", older_than_days: float = 0, dry_run: bool = True,
                          answer: Annotated[ElicitationResult[ConfirmDelete], Resolve(_ask_clean)] = None
                          ) -> dict:
    # not asked (preview, nothing to delete, or a client that cannot ask): None, or accepted without data
    asked = answer is not None and not (isinstance(answer, AcceptedElicitation) and answer.data is None)
    if asked and not (isinstance(answer, AcceptedElicitation) and answer.data.slet):
        return {"ok": True, "deleted": 0, "dry_run": False, "note": "the user said no; nothing was deleted"}
    out = await anyio.to_thread.run_sync(lambda: clean_runs(folder, what, older_than_days, dry_run))
    if asked and out.get("ok"):
        out["confirmed_by_user"] = True
    return out


_clean_runs_mcp.__doc__ = clean_runs.__doc__ + (
    " If the client supports elicitation, dry_run=False itself shows the user what will be deleted and"
    " asks; a no deletes nothing.")
tool("delete", "Ryd op i kørsler", name="clean_runs")(_clean_runs_mcp)


from bsim_mcp import extras as _extras  # noqa: E402,F401 - registers prompts, completions and resources


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
