"""BSimCLI adapter: locating the executable, its version, and running simulations.

See docs/cli-contract.md for the contract this module implements. This is the
only module that knows BSimCLI's flags, exit codes and output files.
"""

from __future__ import annotations

import ctypes
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from bsim_mcp.adapter import variables as V
from bsim_mcp.adapter.model import Model

ENV_VAR = "BSIM_CLI_PATH"
DEFAULT_TIMEOUT_S = 600

# Exit code contract (BSimCLI/CliContext.h): code -> (name, short explanation)
EXIT_CODES = {
    0: ("OK", "simulation completed, results written"),
    10: ("BAD_ARGS", "invalid arguments, or the --log file cannot be opened"),
    20: ("LICENSE", "no valid BSim license on this machine"),
    30: ("MODEL_LOAD", "model file not found or not readable as a BSim model"),
    31: ("MODEL_INCOMPLETE", "database, weather file, simulation period or --params missing"),
    32: ("OPTIONS_UNSUPPORTED", "options need moisture data or BSimNv, which are missing"),
    40: ("SIMULATION", "the simulation stopped; see the log"),
    50: ("RESULT_WRITE", "results file cannot be written"),
    60: ("INTERNAL", "unexpected internal BSimCLI error"),
}
RESULTS_SUFFIX = "_res.txt"


class BSimCliNotConfigured(RuntimeError):
    """BSIM_CLI_PATH is unset or does not point at an existing BSimCLI.exe."""


@dataclass(frozen=True)
class CliInfo:
    path: Path
    bsim_version: str | None

    def as_dict(self) -> dict:
        return {"cli_path": str(self.path), "bsim_version": self.bsim_version}


def find_cli(env: dict[str, str] | None = None) -> Path:
    """Return the BSimCLI.exe path from BSIM_CLI_PATH, or raise BSimCliNotConfigured."""
    env = os.environ if env is None else env
    raw = env.get(ENV_VAR, "").strip().strip('"')
    if not raw:
        raise BSimCliNotConfigured(
            f"{ENV_VAR} is not set. Set it to the full path of BSimCLI.exe, "
            r"e.g. C:\Program Files (x86)\BUILD\BSim\BSim 8.26.12.1\BSimCLI.exe"
        )
    path = Path(raw)
    if not path.is_file():
        raise BSimCliNotConfigured(f"{ENV_VAR} points at '{path}', which is not an existing file")
    return path


def file_version(path: Path) -> str | None:
    """The Windows FileVersion resource of an executable, or None if it has none."""
    if sys.platform != "win32":
        return None
    ver = ctypes.windll.version  # type: ignore[attr-defined]
    size = ver.GetFileVersionInfoSizeW(str(path), None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(str(path), 0, size, buf):
        return None
    ptr = ctypes.c_void_p()
    length = ctypes.c_uint()
    if not ver.VerQueryValueW(buf, "\\", ctypes.byref(ptr), ctypes.byref(length)) or not length.value:
        return None
    # VS_FIXEDFILEINFO: dwSignature, dwStrucVersion, dwFileVersionMS, dwFileVersionLS, ...
    fixed = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32 * 4)).contents
    ms, ls = fixed[2], fixed[3]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def bsim_version(cli_path: Path) -> str | None:
    """BSim version for a BSimCLI.exe.

    BSimCLI.exe itself carries no version resource (checked on 8.26.12.1), but
    it ships in the same folder as BSim.exe, which does. Fall back to the
    CLI's own resource in case a later build adds one.
    """
    bsim_exe = cli_path.with_name("BSim.exe")
    if bsim_exe.is_file():
        v = file_version(bsim_exe)
        if v:
            return v
    return file_version(cli_path)


def cli_info(env: dict[str, str] | None = None) -> CliInfo:
    path = find_cli(env)
    return CliInfo(path=path, bsim_version=bsim_version(path))


# ---- running simulations ---------------------------------------------------


@dataclass
class RunResult:
    ok: bool
    exit_code: int | None
    status: str
    message: str
    seconds: float
    run_dir: Path
    model: Path
    results: Path | None
    log: Path
    outputs: list[Path] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        extra = {"notes": self.notes} if self.notes else {}
        return {
            **extra,
            "ok": self.ok,
            "exit_code": self.exit_code,
            "status": self.status,
            "message": self.message,
            "seconds": round(self.seconds, 1),
            "run_dir": str(self.run_dir),
            "model": str(self.model),
            "results": str(self.results) if self.results else None,
            "log": str(self.log),
            "outputs": [p.name for p in self.outputs],
        }


def resolve_database(source_model: Path, stored: str) -> Path | None:
    """Find the database the way BSimCLI would for the model at its ORIGINAL location.

    BSimCLI tries: the stored path (relative = relative to the model), then the
    same file name in the model's folder, then --database. A copy in a run
    folder loses the second step, so we resolve it here and pass --database.
    """
    if not stored:
        return None
    p = Path(stored)
    candidates = [p if p.is_absolute() else source_model.parent / p, source_model.parent / p.name]
    return next((c for c in candidates if c.is_file()), None)


def new_run_dir(runs_root: Path, model_stem: str) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    d = runs_root / f"{model_stem}_{stamp}"
    n = 2
    while d.exists():
        d = runs_root / f"{model_stem}_{stamp}_{n}"
        n += 1
    d.mkdir(parents=True)
    return d


def build_args(cli: Path, model: Path, results: Path, log: Path, *, params: str | None = None,
               options: int | None = None, database: Path | None = None) -> list[str]:
    args = [str(cli), "--model", str(model), "--results", str(results), "--log", str(log)]
    if params:
        args += ["--params", params]
    if options is not None:
        if not 0 <= int(options) <= 32767:
            raise ValueError("options must be an integer 0-32767")
        args += ["--options", str(int(options))]
    if database:
        args += ["--database", str(database)]
    return args


STATUS_FILE = "run.json"


@dataclass
class Run:
    """A BSimCLI process running in the background on a model copy in its own run folder."""
    run_dir: Path
    source: Path
    model: Path
    results: Path
    log: Path
    proc: subprocess.Popen
    started: float
    timeout: float
    notes: list[str] = field(default_factory=list)
    result: RunResult | None = None
    thread: threading.Thread | None = None
    group: str | None = None  # the variation or search folder the run belongs to
    cancelled: bool = False
    args: list[str] = field(default_factory=list)
    nan_retries: int = 0  # run BSimCLI again this many times when it writes 'nan' results
    attempts: int = 1

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started


_RUNS: dict[Path, Run] = {}
_RUNS_LOCK = threading.Lock()
_STOPPED_GROUPS: set[str] = set()


class Cancelled(RuntimeError):
    """A run was not started because its variation or search has been stopped."""


def cancel(run_dir: str | Path) -> bool:
    """Stop a running BSimCLI process; its run.json gets status CANCELLED. False if not running."""
    with _RUNS_LOCK:
        run = _RUNS.get(Path(run_dir).resolve())
    if run is None or run.result is not None:
        return False
    run.cancelled = True
    try:
        run.proc.kill()
    except OSError:
        pass
    return True


def stop_group(group: str | Path) -> int:
    """Stop every running run of a variation or search folder and refuse new ones in it until
    release_group. Returns how many processes were stopped."""
    key = str(Path(group).resolve())
    with _RUNS_LOCK:
        _STOPPED_GROUPS.add(key)
        runs = [r for r in _RUNS.values() if r.group == key and r.result is None]
    return sum(cancel(r.run_dir) for r in runs)


def release_group(group: str | Path) -> None:
    with _RUNS_LOCK:
        _STOPPED_GROUPS.discard(str(Path(group).resolve()))


def group_stopped(group: str | Path) -> bool:
    with _RUNS_LOCK:
        return str(Path(group).resolve()) in _STOPPED_GROUPS


def _free_params_name(model: Model, base: str = "MCP_results") -> str:
    names = {p["name"].lower() for p in model.params_lists()}
    name, n = base, 2
    while name.lower() in names:
        name, n = f"{base}_{n}", n + 1
    return name


def start(source_model: str | Path, runs_root: str | Path, *, params: str | None = None,
          options: int | None = None, variables: list[str] | None = None,
          timeout: float = DEFAULT_TIMEOUT_S, cli: Path | None = None,
          database_from: Path | None = None, own_database: bool = False, group: str | Path | None = None,
          nan_retries: int = 0) -> Run:
    """Copy the model into a fresh run folder and start BSimCLI on the copy, without waiting.

    database_from: resolve the database as if the model were at this path (a variation's models
    are copies of a baseline elsewhere, and the database sits next to the baseline).
    own_database: copy the database into the run folder, so parallel runs do not share one file.
    nan_retries: when BSimCLI exits with 'nan' results (NAN_RESULTS, at random in about 1-4 % of
    runs), run it again in the same folder up to this many times. Variations and searches retry
    on their own and leave it at 0.

    The input model is never touched: BSimCLI writes .g97/.s97 next to the model
    it runs, so it only ever sees the copy. When the process ends (or is stopped
    after `timeout` seconds) the outcome is written to <run_dir>/run.json.
    """
    source_model = Path(source_model).resolve()
    group = str(Path(group).resolve()) if group is not None else None
    if group is not None and group_stopped(group):
        raise Cancelled("stopped before this run started")
    cli = cli or find_cli()
    model = Model.load(source_model)
    notes: list[str] = []
    wanted = V.resolve(variables, model) if variables else None
    if wanted is None:
        selected = model.selected_params(params)
        if selected is not None and not selected["variables"]:
            wanted = V.resolve(V.DEFAULT_VARIABLES, model)
            notes.append(f"The model's result list '{selected['name']}' is empty, so BSimCLI would write no "
                         f"results; a default list ({', '.join(V.DEFAULT_VARIABLES)}) "
                         "was added to the run copy. The input model is unchanged.")
    run_dir = new_run_dir(Path(runs_root), source_model.stem)
    copy = run_dir / source_model.name
    if wanted:
        name = _free_params_name(model)
        model.add_params_list(name, wanted)
        model.save_as(copy)
        params = name
        if variables:
            notes.append(f"Result list '{name}' with {len(wanted)} variables was added to the run copy.")
    else:
        shutil.copy2(source_model, copy)
    results = run_dir / f"{source_model.stem}{RESULTS_SUFFIX}"
    log = run_dir / f"{source_model.stem}.log"
    stored = model.project().get("database", "")
    database = resolve_database(source_model, stored)
    if database is None and database_from is not None:
        database = resolve_database(Path(database_from), stored)
    if own_database and database is not None:
        local = run_dir / database.name
        shutil.copy2(database, local)
        database = local
    args = build_args(cli, copy, results, log, params=params, options=options, database=database)

    proc = subprocess.Popen(args, cwd=run_dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            text=True, encoding="cp1252", errors="replace")
    run = Run(run_dir, source_model, copy, results, log, proc, time.monotonic(), timeout, notes=notes, group=group,
              args=args, nan_retries=nan_retries)
    _write_status(run_dir, {"status": "RUNNING", "source_model": str(source_model), "run_dir": str(run_dir),
                            "started_at": datetime.now().isoformat(timespec="seconds")})
    with _RUNS_LOCK:
        _RUNS[run_dir.resolve()] = run
    run.thread = threading.Thread(target=_watch, args=(run,), daemon=True)
    run.thread.start()
    return run


def _watch(run: Run) -> None:
    try:
        while True:
            _, stderr = run.proc.communicate(timeout=max(0.0, run.timeout - run.elapsed))
            if run.cancelled:
                result = RunResult(False, run.proc.returncode, "CANCELLED", "stopped on request", run.elapsed,
                                   run.run_dir, run.model, None, run.log, _outputs(run.run_dir, run.model))
            else:
                result = interpret(run.proc.returncode, stderr, run.elapsed, run.run_dir, run.model, run.results,
                                   run.log)
            if result.status != "NAN_RESULTS" or run.attempts > run.nan_retries or run.cancelled:
                break
            # BSimCLI gave 'nan' at random: the same model run again gives normal numbers.
            run.attempts += 1
            run.notes.append(f"BSimCLI wrote 'nan' results; the model was run again (attempt {run.attempts}).")
            for f in (run.results, run.log):
                f.unlink(missing_ok=True)
            run.proc = subprocess.Popen(run.args, cwd=run.run_dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                        text=True, encoding="cp1252", errors="replace")
            if run.cancelled:  # stopped while the new process started
                run.proc.kill()
        if result.status == "NAN_RESULTS" and run.attempts > 1:
            result.message += f" (tried {run.attempts} times)"
    except subprocess.TimeoutExpired:
        run.proc.kill()
        run.proc.communicate()
        result = RunResult(False, None, "TIMEOUT", f"BSimCLI did not finish within {run.timeout:g} s and was stopped",
                           run.elapsed, run.run_dir, run.model, None, run.log, _outputs(run.run_dir, run.model))
    result.notes = run.notes + result.notes
    run.result = result
    _write_status(run.run_dir, {**result.as_dict(), "source_model": str(run.source)})


def wait(run: Run, timeout: float | None = None) -> RunResult | None:
    """Wait up to `timeout` seconds (None = until done). Returns the result, or None if still running."""
    if run.thread is not None:
        run.thread.join(timeout)
    return run.result


def status(run_dir: str | Path) -> dict:
    """Status of a run folder: RUNNING with elapsed time, or the finished result from run.json."""
    run_dir = Path(run_dir).resolve()
    with _RUNS_LOCK:
        run = _RUNS.get(run_dir)
    if run is not None and run.result is None:
        return {"status": "RUNNING", "run_dir": str(run_dir), "seconds": round(run.elapsed, 1)}
    f = run_dir / STATUS_FILE
    if not f.is_file():
        raise FileNotFoundError(f"{run_dir} is not a run folder (no {STATUS_FILE})")
    from bsim_mcp.adapter import jsonfile
    data = jsonfile.read(f)
    if data.get("status") == "RUNNING":
        # Started by an earlier server process that is gone: nobody is watching this run any more.
        data["status"] = "INTERRUPTED"
        data["message"] = "The run was started by a server process that has stopped; its outcome is unknown"
    return data


def _write_status(run_dir: Path, data: dict) -> None:
    from bsim_mcp.adapter import jsonfile
    jsonfile.write(run_dir / STATUS_FILE, data)


def simulate(source_model: str | Path, runs_root: str | Path, *, params: str | None = None,
             options: int | None = None, timeout: float = DEFAULT_TIMEOUT_S,
             cli: Path | None = None) -> RunResult:
    """Run a simulation on a copy of the model and wait for it (see start())."""
    run = start(source_model, runs_root, params=params, options=options, timeout=timeout, cli=cli)
    return wait(run)


def find_results(run_dir: str | Path) -> Path:
    """The --results file of a run folder (or the file itself if a results file is given)."""
    p = Path(run_dir)
    if p.is_file():
        return p
    found = sorted(p.glob(f"*{RESULTS_SUFFIX}"))
    if not found:
        raise FileNotFoundError(f"No *{RESULTS_SUFFIX} results file in {p}")
    return found[0]


def find_model_copy(run_dir: str | Path) -> Path | None:
    """The model copy a run folder simulated (same stem as its results file)."""
    p = Path(run_dir)
    if p.is_file():
        p = p.parent
    for res in p.glob(f"*{RESULTS_SUFFIX}"):
        stem = res.name[: -len(RESULTS_SUFFIX)]
        for ext in (".xml", ".disxml", ".bsimxml"):
            if (p / f"{stem}{ext}").is_file():
                return p / f"{stem}{ext}"
    return None


def interpret(code: int, stderr: str, seconds: float, run_dir: Path, model: Path,
              results: Path, log: Path) -> RunResult:
    name, explanation = EXIT_CODES.get(code, ("UNKNOWN", f"unknown exit code {code}"))
    error_line = next((l.strip() for l in (stderr or "").splitlines() if l.startswith("ERROR ")), "")
    message = error_line[len(f"ERROR {code} "):] if error_line.startswith(f"ERROR {code} ") else error_line
    if code != 0:
        detail = _log_tail(log)
        message = f"{message or explanation}" + (f" | log: {detail}" if detail else "")
    else:
        message = explanation
    ok = code == 0 and results.is_file()
    if ok and _data_rows(results) == 0:
        # BSimCLI reports success even when the result list is empty or none of it is logged.
        ok, name = False, "NO_DATA"
        message = ("BSimCLI finished but wrote no result rows: the result list (Params) is empty or none of "
                   "its variables are logged. Run again with `variables`.")
    elif ok:
        bad = _nan_rows(results)
        if bad:
            # BSimCLI 8.26.12.1 now and then (about 1-4 % of runs, also one at a time) exits 0 with
            # every value '-nan'; the same model run again gives normal numbers
            # (docs/parameter-variation.md).
            ok, name = False, "NAN_RESULTS"
            message = (f"BSimCLI finished but {bad} result row(s) contain 'nan' (no valid numbers). "
                       "This happens at random in BSimCLI; run the model again.")
    return RunResult(ok, code, name, message, seconds, run_dir, model,
                     results if results.is_file() else None, log, _outputs(run_dir, model))


def _nan_rows(results: Path) -> int:
    """Data rows with a 'nan' value (BSimCLI writes '-nan' / 'nan' when the calculation breaks down)."""
    n = 0
    with results.open("rb") as f:
        next(f, None)  # header: object names may contain 'nan'
        for line in f:
            if b"nan" in line.lower():
                n += 1
    return n


def _data_rows(results: Path) -> int:
    with results.open("rb") as f:
        return max(0, sum(1 for line in f if line.strip()) - 1)


def _log_tail(log: Path, lines: int = 3) -> str:
    """The last lines of the log, where BSimCLI states the specific reason (e.g. missing weather file)."""
    if not log.is_file():
        return ""
    text = log.read_text(encoding="cp1252", errors="replace").strip().splitlines()
    return " / ".join(l.strip() for l in text[-lines:])


def _outputs(run_dir: Path, model: Path) -> list[Path]:
    return sorted(p for p in run_dir.iterdir()
                  if p.is_file() and p != model and not p.name.startswith(STATUS_FILE))
