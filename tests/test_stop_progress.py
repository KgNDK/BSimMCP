"""Stopping runs, variations and searches, and progress over MCP (needs BSimCLI)."""

import json
import shutil
import time
from pathlib import Path

import anyio
import pytest
from mcp.client import Client

from bsim_mcp import server
from bsim_mcp.adapter import cli

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
pytestmark = pytest.mark.bsim


@pytest.fixture
def slow(tmp_path):
    """Office2 with 600 time steps per hour: a year takes ~9 s instead of ~1 s."""
    shutil.copy2(EXAMPLES / "Office2.disxml", tmp_path / "Office2.disxml")
    shutil.copy2(EXAMPLES / "SBIDATA.disdb", tmp_path / "SBIDATA.disdb")
    r = server.set_value(str(tmp_path / "Office2.disxml"), "/DIS2/DIS_PROJECT/tstep", "600")
    assert r["ok"], r
    return Path(r["output"])


def test_stop_a_run(slow):
    run = cli.start(slow, slow.parent / "runs")
    time.sleep(1.5)
    d = server.stop(str(run.run_dir))
    assert d["ok"] and d["stopped"] and d["status"] == "CANCELLED", d
    assert json.loads((run.run_dir / "run.json").read_text(encoding="utf-8"))["status"] == "CANCELLED"
    again = server.stop(str(run.run_dir))
    assert again["ok"] and not again["stopped"] and "not running" in again["note"]
    assert not server.stop(str(slow.parent))["ok"]  # not a run folder


def test_stop_a_variation_and_continue(slow):
    v = server.create_variation(str(slow), [{"name": "Lys", "xpath": "/DIS2/LIGHTING/general",
                                             "values": [0.05, 0.08, 0.1]}], samples=3, sampling="random")
    assert v["ok"], v
    server.run_variation(v["dir"], workers=1)
    time.sleep(3)
    d = server.stop(v["dir"])
    assert d["ok"] and d["stopped"] and d["counts"].get("CANCELLED", 0) >= 2, d
    st = server.get_variation_status(v["dir"])
    assert not st["running"]
    r = server.run_variation(v["dir"], models="0", workers=1, wait_seconds=60)  # continues with a cancelled one
    assert r["counts"].get("OK", 0) >= 1 and not r["running"], r


def call(fn):
    async def main():
        async with Client(server.mcp) as c:
            return await fn(c)
    return anyio.run(main)


def test_progress_over_mcp(slow):
    seen = []

    async def on_progress(p, total, message):
        seen.append((p, total, message))

    r = call(lambda c: c.call_tool("run_simulation", {"path": str(slow)}, progress_callback=on_progress))
    assert not r.is_error and json.loads(r.content[0].text)["status"] == "OK"
    assert len(seen) >= 3 and all("BSimCLI simulerer" in m for _, _, m in seen)
    assert [p for p, _, _ in seen] == sorted(p for p, _, _ in seen)


def test_cancelling_the_call_stops_bsimcli(slow):
    runs = slow.parent / "runs"

    async def f(c):
        with anyio.move_on_after(3):
            await c.call_tool("run_simulation", {"path": str(slow)})
        await anyio.sleep(2)

    call(f)
    (run_dir,) = list(runs.iterdir())
    status = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))["status"]
    assert status == "CANCELLED", status
