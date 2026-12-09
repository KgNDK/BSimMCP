"""MCP server entry point. Tools stay thin: all BSim knowledge lives in bsim_mcp.adapter."""

from __future__ import annotations

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from bsim_mcp.adapter import cli
from bsim_mcp.adapter.model import Model, ModelError, decode_options

mcp = MCPServer("bsim")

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


@mcp.tool()
def bsim_info() -> dict:
    """Check the connection to BSim: returns the BSimCLI.exe path (from BSIM_CLI_PATH) and the BSim version."""
    try:
        info = cli.cli_info()
    except cli.BSimCliNotConfigured as e:
        return _error(e)
    return {"ok": True, **info.as_dict()}


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


@mcp.tool()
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


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
