"""The server as an MCP client sees it: in-memory, in the current (2026-07-28) and the previous
(2025-11-25) protocol."""

import json
from pathlib import Path

import anyio
import pytest
from mcp.client import Client

from bsim_mcp import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
MODES = ["auto", "legacy"]


def call(fn, mode="auto"):
    async def main():
        async with Client(server.mcp, mode=mode) as c:
            return await fn(c)
    return anyio.run(main)


@pytest.mark.parametrize("mode", MODES)
def test_server_info_and_instructions(mode):
    async def f(c):
        return c.server_info, c.instructions, c.protocol_version
    info, instructions, version = call(f, mode)
    assert info.name == "bsim" and info.title == "BSim" and info.version == server.VERSION != ""
    assert "Never change the input model" in instructions
    assert version == ("2025-11-25" if mode == "legacy" else "2026-07-28")


def test_every_tool_has_title_and_annotations():
    tools = call(lambda c: c.list_tools()).tools
    assert {t.name for t in tools} == set(server.TOOL_KINDS)
    for t in tools:
        a, kind = t.annotations, server.TOOL_KINDS[t.name]
        assert t.title and a.title == t.title, t.name
        assert a.read_only_hint is (kind == "read"), t.name
        assert a.destructive_hint is (kind in ("delete", "stop")), t.name
        assert "ctx" not in t.input_schema.get("properties", {}), t.name
        assert a.open_world_hint is False, t.name
        json.dumps(t.input_schema)  # serialisable
        assert t.description and len(t.description) > 40, t.name
    read_only = {t.name for t in tools if t.annotations.read_only_hint}
    assert {"describe_model", "summarize_results", "check_model", "list_runs"} <= read_only
    assert not read_only & {"set_value", "run_simulation", "clean_runs", "make_report", "export_results"}


@pytest.mark.parametrize("mode", MODES)
def test_failures_are_errors(mode):
    async def f(c):
        bad = await c.call_tool("get_element", {"path": "nope.xml", "id": "x"})
        good = await c.call_tool("list_zones", {"path": str(EXAMPLES / "Office2.disxml")})
        invalid = await c.call_tool("set_value", {"path": str(EXAMPLES / "Office2.disxml")})  # missing args
        return bad, good, invalid
    bad, good, invalid = call(f, mode)
    assert bad.is_error and "Model file not found" in bad.content[0].text
    assert not good.is_error and json.loads(good.content[0].text)["ok"]
    assert invalid.is_error


def test_error_message_reaches_the_client():
    async def f(c):
        return await c.call_tool("set_period", {"path": str(EXAMPLES / "Office2.disxml"), "start": "2011-10-01",
                                                "end": "2012-04-30"})
    r = call(f)
    assert r.is_error and "same year" in r.content[0].text


def test_python_callers_still_get_dicts():
    r = server.get_element("nope.xml", "x")
    assert r == {"ok": False, "error": "Model file not found: nope.xml"}


def test_stdio_transport():
    """The server as Claude Code starts it: a separate process speaking JSON-RPC over stdio."""
    import sys
    from mcp.client.stdio import StdioServerParameters

    async def main():
        params = StdioServerParameters(command=sys.executable, args=["-m", "bsim_mcp.server"])
        async with Client(params) as c:
            tools = await c.list_tools()
            r = await c.call_tool("list_zones", {"path": str(EXAMPLES / "Office2.disxml")})
            return len(tools.tools), r
    n, r = anyio.run(main)
    assert n == len(server.TOOL_KINDS) and not r.is_error


# ---- structured output ----

PRECISE = {"bsim_info", "list_zones", "get_simulation_status", "summarize_results", "get_variation_status",
           "find_value_status", "find_value", "list_runs"}


def test_every_tool_has_an_output_schema():
    tools = call(lambda c: c.list_tools()).tools
    for t in tools:
        s = t.output_schema
        assert s and s["type"] == "object" and s.get("additionalProperties", True) is not False, t.name
        assert bool(s.get("properties")) == (t.name in PRECISE), t.name
        assert "ok" in s.get("required", ["ok"]), t.name


@pytest.mark.parametrize("mode", MODES)
def test_structured_content_is_the_answer(mode, tmp_path):
    rd = tmp_path / "runs" / "Testroom_x"
    rd.mkdir(parents=True)
    (rd / "Testroom_res.txt").write_bytes((Path(__file__).parent / "data" / "results_48h_Testroom.txt").read_bytes())
    (rd / "run.json").write_text(json.dumps({"ok": True, "status": "OK", "exit_code": 0, "run_dir": str(rd)}),
                                 encoding="utf-8")
    calls = [("list_zones", {"path": str(EXAMPLES / "Office2.disxml")}),
             ("describe_model", {"path": str(EXAMPLES / "Office2.disxml")}),
             ("get_simulation_status", {"run_dir": str(rd)}),
             ("get_simulation_status", {"run_dir": str(tmp_path / "nope")}),  # ok: false is an answer here
             ("summarize_results", {"run_dir": str(rd)}),
             ("list_runs", {"folder": str(tmp_path)})]

    async def f(c):
        return [await c.call_tool(n, a) for n, a in calls]
    for (name, _), r in zip(calls, call(f, mode)):
        assert not r.is_error, (name, r)
        assert r.structured_content == json.loads(r.content[0].text), name
    assert call(f, mode)[3].structured_content["ok"] is False
