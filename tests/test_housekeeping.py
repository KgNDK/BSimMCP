import json
import os
import time
from pathlib import Path

import pytest

from bsim_mcp import server

OLD = time.time() - 40 * 86400


def put(path: Path, data=b"x" * 1000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else json.dumps(data).encode())
    return path


def age(root: Path, t: float = OLD):
    for r, dirs, files in os.walk(root):
        for n in files + dirs:
            os.utime(Path(r) / n, (t, t))
    os.utime(root, (t, t))


def run_folder(d: Path, status="OK"):
    put(d / "run.json", {"ok": status == "OK", "status": status, "exit_code": 0})
    put(d / "m.xml"), put(d / "m_res.txt"), put(d / "m.g97", b"g" * 5000), put(d / "m.s97", b"s" * 5000)
    return d


@pytest.fixture
def project(tmp_path):
    model = put(tmp_path / "m.xml", b"<DIS2/>")
    run_folder(tmp_path / "runs" / "m_1")
    v = tmp_path / "variations" / "m_v"
    put(v / "models" / "0000.xml")
    run_folder(v / "runs" / "0000_a")  # superseded re-run
    run_folder(v / "runs" / "0000_b")
    put(v / "variation.json", {"models": [{"id": "0000", "file": "0000.xml"}],
                               "runs": {"0000": {"status": "OK", "ok": True, "run_dir": str(Path("runs/0000_b"))}}})
    s = tmp_path / "searches" / "m_s"
    run_folder(s / "runs" / "x_1")
    put(s / "search.json", {"xpaths": ["/a"], "state": "done", "evaluations": [{"run_dir": str(Path("runs/x_1"))}]})
    put(tmp_path / "other" / "run.json", {"something": "else"})  # not ours: no status/exit_code
    put(tmp_path / "other" / "big.g97", b"g" * 5000)
    age(tmp_path)
    return tmp_path, model


def files(root):
    return sorted(str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_file())


def test_list_runs(project):
    root, _ = project
    d = server.list_runs(str(root))
    assert d["ok"] and d["count"] == 3
    kinds = {Path(i["path"]).name: i for i in d["items"]}
    assert kinds["m_v"]["kind"] == "variation" and kinds["m_v"]["status"] == "OK 1"
    assert kinds["m_v"]["stale_runs"] == 1 and kinds["m_v"]["raw_mb"] == 0.0
    assert kinds["m_1"]["status"] == "OK" and kinds["m_s"]["status"] == "done" and "busy" not in kinds["m_1"]
    assert kinds["m_1"]["age_days"] >= 39


def test_dry_run_deletes_nothing(project):
    root, _ = project
    before = files(root)
    for what, n in (("raw", 8), ("stale", 1), ("all", 3)):
        d = server.clean_runs(str(root), what)
        assert d["ok"] and d["dry_run"] and d["would_delete"] == n, d
    assert files(root) == before


def test_clean_raw_then_stale_then_all(project):
    root, model = project
    d = server.clean_runs(str(root), "raw", dry_run=False)
    assert d["deleted"] == 8 and not [f for f in files(root) if f.endswith((".g97", ".s97")) and "other" not in f]
    assert (root / "runs/m_1/m_res.txt").is_file() and (root / "other/big.g97").is_file()
    d = server.clean_runs(str(root), "stale", dry_run=False)
    assert d["deleted"] == 1 and not (root / "variations/m_v/runs/0000_a").exists()
    assert (root / "variations/m_v/runs/0000_b/run.json").is_file()
    d = server.clean_runs(str(root), "all", dry_run=False)
    assert d["deleted"] == 3
    assert files(root) == ["m.xml", "other/big.g97", "other/run.json"]
    assert model.read_bytes() == b"<DIS2/>"


def test_age_and_busy_are_respected(project):
    root, _ = project
    assert server.clean_runs(str(root), "all", older_than_days=60)["would_delete"] == 0
    put(root / "runs" / "m_1" / "new.txt")  # just changed
    v = root / "variations" / "m_v" / "variation.json"
    spec = json.loads(v.read_text())
    spec["runs"]["0000"]["status"] = "RUNNING"
    put(v, spec)
    age(root / "variations")
    d = server.clean_runs(str(root), "all", dry_run=False)
    assert d["deleted"] == 1 and {Path(s["path"]).name for s in d["skipped"]} == {"m_1", "m_v"}
    assert (root / "runs/m_1").is_dir() and (root / "variations/m_v").is_dir()
    assert server.list_runs(str(root))["items"][0].get("busy")


def test_result_tables_next_to_a_variation_do_not_block(project):
    root, _ = project
    put(root / "variations" / "m_v" / "resultater.xlsx")  # variation_results just wrote this
    put(root / "searches" / "m_s" / "rapport.docx")
    d = server.clean_runs(str(root), "stale", dry_run=False)
    assert d["deleted"] == 1 and "skipped" not in d


def test_refusals(project, tmp_path):
    root, _ = project
    assert not server.clean_runs(str(root), "everything")["ok"]
    assert not server.clean_runs(str(root), older_than_days=-1)["ok"]
    assert not server.list_runs(str(root / "nope"))["ok"]
    assert "drive root" in server.clean_runs(Path(tmp_path).anchor)["error"]


# ---- clean_runs over MCP: the server asks the user itself (elicitation) ----

def _mcp_clean(root, answer=None, mode="auto", **args):
    import anyio
    from mcp.client import Client
    from mcp.types import ElicitResult
    asked = []

    async def cb(context, params):
        asked.append(params.message)
        return answer

    async def main():
        kw = {"elicitation_callback": cb} if answer is not None else {}
        async with Client(server.mcp, mode=mode, **kw) as c:
            r = await c.call_tool("clean_runs", {"folder": str(root), **args})
            assert not r.is_error, r
            return json.loads(r.content[0].text), asked
    return anyio.run(main)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_clean_asks_and_a_no_deletes_nothing(project, mode):
    from mcp.types import ElicitResult
    root, _ = project
    before = files(root)
    for answer in (ElicitResult(action="decline"), ElicitResult(action="accept", content={"slet": False}),
                   ElicitResult(action="cancel")):
        r, asked = _mcp_clean(root, answer, mode, dry_run=False)
        assert r["deleted"] == 0, r
        assert len(asked) == 1 and "Slet 8 elementer" in asked[0] and "m_1: 2" in asked[0]
    assert files(root) == before


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_clean_asks_and_a_yes_deletes(project, mode):
    from mcp.types import ElicitResult
    root, _ = project
    r, asked = _mcp_clean(root, ElicitResult(action="accept", content={"slet": True}), mode, dry_run=False)
    assert r["deleted"] == 8 and r["confirmed_by_user"]
    assert len(asked) == 1
    assert not any(f.endswith((".g97", ".s97")) for f in files(root) if not f.startswith("other/"))


def test_clean_without_elicitation_or_on_dry_run_does_not_ask(project):
    from mcp.types import ElicitResult
    root, _ = project
    r, asked = _mcp_clean(root, ElicitResult(action="decline"), dry_run=True)  # a preview is never asked about
    assert asked == [] and r["would_delete"] == 8
    r, _ = _mcp_clean(root, None, dry_run=False)  # client cannot ask: today's rule (preview first) applies
    assert r["deleted"] == 8 and "confirmed_by_user" not in r
