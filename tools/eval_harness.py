"""Run the evaluation: for each variant, condition and repetition a fresh headless agent session
with the same prompt; transcript, server log and findings in one folder per run; findings scored
against the answer key. See docs/evaluation.md.

    uv run python tools/inject_faults.py                      # make eval/models/ first
    uv run python tools/eval_harness.py --reps 5              # all variants, all conditions
    uv run python tools/eval_harness.py --variants V01 --conditions mcp regler --reps 3 --model opus
    uv run python tools/eval_harness.py --dry-run             # show the commands only
    uv run python tools/eval_harness.py --summarize eval/runs/<stamp>   # rebuild summary.csv

Conditions:
  mcp     Claude Code headless with this plugin only: its MCP server (BSIM_MCP_LOG set) and skills,
          plus the read-only file tools Read, Grep, Glob.
  xml     The same client and prompt without any MCP server or plugin: only Read, Grep, Glob on
          the model file.
  regler  check_model alone, no LLM: its 'fejl' and 'advarsel' in the findings format.

Folder per run: eval/runs/<stamp>/<variant>/<condition>/rep<n>/ with model/ (the model and its
database), prompt.txt, command.json, transcript.jsonl, stderr.txt, tools.jsonl (server log),
result.txt (final answer), fund.json, score.json and meta.json (tokens, cost, time, turns,
versions). summary.csv in <stamp>/ has one line per run.

A run in which a simulation still ended with NAN_RESULTS (BSimCLI, at random) is marked invalid
and run again (--nan-retries), so it is not counted as an agent error.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402

from bsim_mcp import findings, server  # noqa: E402
from bsim_mcp.adapter import cli  # noqa: E402

CONDITIONS = ("mcp", "xml", "regler")
READ_TOOLS = "Read,Grep,Glob"
MCP_NAME = "bsim"


# ---- setup ----------------------------------------------------------------------------------------

def room_types_text(rt: dict) -> str:
    return ", ".join(f"{z}={t}" for z, t in rt.items())


def prepare(run_dir: Path, models_dir: Path, facit: dict) -> Path:
    """Copy the variant's model (and its database) into the run folder; the agent works on that copy."""
    mdir = run_dir / "model"
    mdir.mkdir(parents=True, exist_ok=True)
    for f in models_dir.iterdir():
        if f.name == facit["file"] or f.suffix.lower() in (".disdb", ".mdb", ".accdb"):
            shutil.copy2(f, mdir / f.name)
    return mdir / facit["file"]


def mcp_config(log: Path) -> dict:
    """The plugin's own server (as .mcp.json starts it), with the call log switched on."""
    return {"mcpServers": {MCP_NAME: {"command": "uv", "args": ["run", "--quiet", "--project", str(E.REPO), "bsim-mcp"],
                                      "env": {server.LOG_ENV: str(log)}}}}


def claude_command(condition: str, run_dir: Path, args) -> list[str]:
    """claude -p with only what the condition allows. --setting-sources project leaves out the
    user's own plugins and settings (the run folder has no project settings); --strict-mcp-config
    leaves out every MCP server not given here (also claude.ai connectors)."""
    exe = shutil.which(args.claude) or args.claude
    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose", "--setting-sources", "project",
           "--strict-mcp-config", "--tools", READ_TOOLS, "--no-session-persistence"]
    if args.model:
        cmd += ["--model", args.model]
    if args.effort:
        cmd += ["--effort", args.effort]
    if args.max_turns:
        cmd += ["--max-turns", str(args.max_turns)]
    if condition == "mcp":
        cfg = run_dir / "mcp.json"
        cfg.write_text(json.dumps(mcp_config(run_dir / "tools.jsonl"), indent=2), encoding="utf-8")
        cmd += ["--mcp-config", str(cfg), "--plugin-dir", str(E.REPO), "--allowedTools", f"mcp__{MCP_NAME}"]
    return cmd


# ---- one run --------------------------------------------------------------------------------------

def parse_transcript(path: Path) -> dict:
    """Final answer, usage and tool calls from a stream-json transcript."""
    out = {"result": "", "tool_calls": {}, "init": {}}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("type") == "system" and d.get("subtype") == "init":
            out["init"] = {k: d.get(k) for k in ("model", "tools", "mcp_servers", "claude_code_version", "session_id")}
            out["init"]["plugins"] = [p.get("name") for p in d.get("plugins", [])]
        elif d.get("type") == "assistant":
            for block in (d.get("message") or {}).get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    out["tool_calls"][block["name"]] = out["tool_calls"].get(block["name"], 0) + 1
        elif d.get("type") == "result":
            out.update(result=d.get("result") or "", is_error=d.get("is_error"), subtype=d.get("subtype"),
                       cost_usd=d.get("total_cost_usd"), usage=d.get("usage") or {}, num_turns=d.get("num_turns"),
                       duration_ms=d.get("duration_ms"), duration_api_ms=d.get("duration_api_ms"),
                       session_id=d.get("session_id"))
    return out


def read_log(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def nan_in_log(log: list[dict]) -> bool:
    """A simulation the agent relied on ended NAN_RESULTS (after the server's own retries)."""
    return any(l.get("status") == "NAN_RESULTS" for l in log)


def run_agent(condition: str, run_dir: Path, model: Path, prompt: str, args) -> dict:
    cmd = claude_command(condition, run_dir, args)
    (run_dir / "command.json").write_text(json.dumps(cmd, indent=2), encoding="utf-8")
    if args.dry_run:
        print(f"[dry-run] cd {run_dir} && claude {' '.join(cmd[1:])} < prompt.txt")
        return {"dry_run": True}
    env = {**os.environ}
    env.pop("CLAUDECODE", None)  # a session started from inside Claude Code is still a fresh session
    t0 = time.perf_counter()
    with (run_dir / "transcript.jsonl").open("w", encoding="utf-8") as out, \
            (run_dir / "stderr.txt").open("w", encoding="utf-8") as err:
        try:
            proc = subprocess.run(cmd, input=prompt, stdout=out, stderr=err, cwd=run_dir, env=env, text=True,
                                  encoding="utf-8", timeout=args.timeout_minutes * 60)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = "TIMEOUT"
    wall = time.perf_counter() - t0
    t = parse_transcript(run_dir / "transcript.jsonl")
    log = read_log(run_dir / "tools.jsonl")
    (run_dir / "result.txt").write_text(t["result"], encoding="utf-8")
    u = t.get("usage") or {}
    return {
        "exit_code": code, "wall_seconds": round(wall, 1), "is_error": t.get("is_error"), "subtype": t.get("subtype"),
        "cost_usd": t.get("cost_usd"), "num_turns": t.get("num_turns"), "duration_ms": t.get("duration_ms"),
        "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
        "cache_read_tokens": u.get("cache_read_input_tokens"), "cache_creation_tokens": u.get("cache_creation_input_tokens"),
        "tool_calls": t["tool_calls"], "tool_calls_total": sum(t["tool_calls"].values()),
        "mcp_calls": len(log), "mcp_seconds": round(sum(l.get("seconds", 0) for l in log), 1),
        "mcp_errors": sum(1 for l in log if not l.get("ok")), "nan_results": nan_in_log(log),
        "session": t.get("init"),
    }


def run_rules(model: Path, room_types: dict) -> tuple[str, dict]:
    t0 = time.perf_counter()
    r = server.check_model(str(model), room_types)
    found = E.findings_from_check_model(r) if r.get("ok") else []
    text = "check_model alene.\n\n<fund>\n" + json.dumps({"fund": found}, ensure_ascii=False, indent=1) + "\n</fund>\n"
    return text, {"wall_seconds": round(time.perf_counter() - t0, 2), "check_model_ok": r.get("ok"),
                  "tool_calls_total": 1, "cost_usd": 0}


def one_run(job: dict, args, versions: dict) -> dict:
    variant, condition, rep, models_dir, root = job["variant"], job["condition"], job["rep"], job["models_dir"], job["root"]
    facit = json.loads((models_dir / f"{variant}.facit.json").read_text(encoding="utf-8"))
    for attempt in range(1, args.nan_retries + 2):
        run_dir = root / variant / condition / f"rep{rep}"
        if run_dir.exists():
            shutil.rmtree(run_dir)
        run_dir.mkdir(parents=True)
        model = prepare(run_dir, models_dir, facit)
        prompt = findings.task(str(model), room_types_text(facit["room_types"]))
        (run_dir / "prompt.txt").write_text(prompt, encoding="utf-8")
        if condition == "regler":
            text, meta = run_rules(model, facit["room_types"])
            (run_dir / "result.txt").write_text(text, encoding="utf-8")
        else:
            meta = run_agent(condition, run_dir, model, prompt, args)
            if meta.get("dry_run"):
                return {"variant": variant, "condition": condition, "rep": rep, "dry_run": True}
        if not meta.get("nan_results") or attempt > args.nan_retries:
            break
        print(f"{variant}/{condition}/rep{rep}: NAN_RESULTS in a simulation; running again")
    found, err = E.parse_findings((run_dir / "result.txt").read_text(encoding="utf-8"))
    s = E.score(found, facit, err)
    (run_dir / "fund.json").write_text(json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
    (run_dir / "score.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    valid = not meta.get("nan_results") and meta.get("exit_code", 0) == 0 and not meta.get("is_error")
    meta.update(variant=variant, condition=condition, rep=rep, attempts=attempt, valid_run=valid,
                model_sha256=facit["sha256"], started=job["started"], **versions)
    (run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{variant}/{condition}/rep{rep}: TP {s['tp']} FP {s['fp']} FN {s['fn']} F1 {s['f1']}"
          + ("" if s["valid"] else f" ({s['parse_error']})") + ("" if valid else " [ugyldig kørsel]"))
    return run_dir


# ---- summary ----------------------------------------------------------------------------------------

SUMMARY_FIELDS = ["variant", "condition", "rep", "valid_run", "findings_valid", "tp", "fp", "fn", "dubletter", "kendte",
                  "precision", "recall", "f1", "wall_seconds", "cost_usd", "input_tokens", "output_tokens",
                  "cache_read_tokens", "cache_creation_tokens", "num_turns", "tool_calls_total", "mcp_calls",
                  "mcp_seconds", "mcp_errors", "nan_results", "attempts", "faults_found", "model", "bsim_mcp", "git"]


def summarize(root: Path) -> Path:
    rows = []
    for meta_file in sorted(root.glob("*/*/rep*/meta.json")):
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        s = json.loads((meta_file.parent / "score.json").read_text(encoding="utf-8"))
        rows.append({**{k: meta.get(k) for k in SUMMARY_FIELDS}, **{k: s.get(k) for k in
                     ("tp", "fp", "fn", "dubletter", "kendte", "precision", "recall", "f1")},
                     "findings_valid": s["valid"], "model": (meta.get("session") or {}).get("model"),
                     "faults_found": " ".join(k for k, v in s["fejl"].items() if v)})
    out = root / "summary.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS, delimiter=";")
        w.writeheader()
        w.writerows(rows)
    return out


def versions(args) -> dict:
    def git(*a):
        try:
            return subprocess.run(["git", *a], cwd=E.REPO, capture_output=True, text=True).stdout.strip()
        except OSError:
            return None
    try:
        bsim = cli.cli_info().as_dict().get("version")
    except Exception:  # noqa: BLE001
        bsim = None
    claude = None
    if not args.dry_run:
        try:
            claude = subprocess.run([shutil.which(args.claude) or args.claude, "--version"], capture_output=True,
                                    text=True).stdout.strip()
        except OSError:
            pass
    return {"bsim_mcp": server.VERSION, "git": git("rev-parse", "--short", "HEAD"),
            "git_dirty": bool(git("status", "--porcelain")), "bsim_version": bsim, "claude_code": claude}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", default=str(E.EVAL / "models"), help="folder from inject_faults.py")
    ap.add_argument("--variants", nargs="*", help="variant ids (default: all in the folder)")
    ap.add_argument("--conditions", nargs="*", default=list(CONDITIONS), choices=CONDITIONS)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--out", default=str(E.EVAL / "runs"))
    ap.add_argument("--jobs", type=int, default=1, help="agent sessions at the same time")
    ap.add_argument("--model", help="Claude model for the sessions (default: the client's)")
    ap.add_argument("--effort", help="effort level for the sessions")
    ap.add_argument("--max-turns", type=int)
    ap.add_argument("--timeout-minutes", type=float, default=45)
    ap.add_argument("--nan-retries", type=int, default=1)
    ap.add_argument("--claude", default="claude", help="the Claude Code executable")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--summarize", metavar="RUN_FOLDER", help="only rebuild summary.csv of an earlier run")
    a = ap.parse_args(argv)
    if a.summarize:
        print(f"Wrote {summarize(Path(a.summarize))}")
        return 0
    models_dir = Path(a.models)
    facits = sorted(models_dir.glob("*.facit.json"))
    variants = [f.name[: -len(".facit.json")] for f in facits]
    if a.variants:
        missing = set(a.variants) - set(variants)
        if missing:
            print(f"Not in {models_dir}: {', '.join(sorted(missing))}. Run tools/inject_faults.py first.")
            return 2
        variants = [v for v in variants if v in a.variants]
    if not variants:
        print(f"No variants in {models_dir}. Run tools/inject_faults.py first.")
        return 2
    started = datetime.now().strftime("%Y%m%d-%H%M%S")
    root = Path(a.out) / started
    vers = versions(a)
    if vers["git_dirty"]:
        print("Note: the repository has uncommitted changes; meta.json records git_dirty = true.")
    jobs = [{"variant": v, "condition": c, "rep": r, "models_dir": models_dir, "root": root, "started": started}
            for r in range(1, a.reps + 1) for v in variants for c in a.conditions]
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        list(ex.map(lambda j: one_run(j, a, vers), jobs))
    if not a.dry_run:
        print(f"Wrote {summarize(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
