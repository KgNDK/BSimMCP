"""The call log (BSIM_MCP_LOG): one JSONL line per MCP tool call, nothing when the variable is unset."""

import json
from pathlib import Path

import anyio
from mcp.client import Client

from bsim_mcp import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _calls(calls):
    async def main():
        async with Client(server.mcp) as c:
            return [await c.call_tool(name, args) for name, args in calls]
    return anyio.run(main)


def _lines(f: Path) -> list[dict]:
    return [json.loads(l) for l in f.read_text(encoding="utf-8").splitlines()]


def test_one_line_per_call_with_outcome(tmp_path, monkeypatch):
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv(server.LOG_ENV, str(log))
    model = str(EXAMPLES / "Office2.disxml")
    _calls([("list_zones", {"path": model}),
            ("get_element", {"path": "nope.xml", "id": "x"}),
            ("check_model", {"path": model, "room_types": {"ThermalZone246": "kontor"}})])
    lines = _lines(log)
    assert [l["tool"] for l in lines] == ["list_zones", "get_element", "check_model"]
    first, bad, check = lines
    assert first["ok"] is True and first["args"] == {"path": model}
    assert first["seconds"] >= 0 and first["result_chars"] > 100
    assert first["session"] == bad["session"] and first["version"] == server.VERSION
    assert bad["ok"] is False and "Model file not found" in bad["error"]
    assert check["args"]["room_types"] == {"ThermalZone246": "kontor"}
    assert all(set(l) >= {"ts", "session", "tool", "args", "seconds", "ok"} for l in lines)


def test_folder_gets_one_file_per_process(tmp_path, monkeypatch):
    monkeypatch.setenv(server.LOG_ENV, str(tmp_path))
    _calls([("bsim_info", {})])
    files = list(tmp_path.glob("bsim-mcp-*.jsonl"))
    assert len(files) == 1 and _lines(files[0])[0]["tool"] == "bsim_info"


def test_no_log_without_variable(tmp_path, monkeypatch):
    monkeypatch.delenv(server.LOG_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    _calls([("list_zones", {"path": str(EXAMPLES / "Office2.disxml")})])
    assert list(tmp_path.iterdir()) == []


def test_python_callers_are_not_logged(tmp_path, monkeypatch):
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv(server.LOG_ENV, str(log))
    server.list_zones(str(EXAMPLES / "Office2.disxml"))
    assert not log.exists()


def test_unwritable_log_does_not_fail_the_call(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv(server.LOG_ENV, str(blocker / "sub" / "calls.jsonl"))  # parent is a file
    r = _calls([("list_zones", {"path": str(EXAMPLES / "Office2.disxml")})])[0]
    assert not r.is_error


def test_long_arguments_are_cut(tmp_path, monkeypatch):
    log = tmp_path / "calls.jsonl"
    monkeypatch.setenv(server.LOG_ENV, str(log))
    _calls([("xpath_query", {"path": str(EXAMPLES / "Office2.disxml"), "xpath": "/DIS2/" + "x" * 5000})])
    arg = _lines(log)[0]["args"]["xpath"]
    assert isinstance(arg, str) and len(arg) < server.LOG_ARG_CHARS + 10
