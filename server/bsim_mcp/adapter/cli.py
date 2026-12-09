"""BSimCLI adapter: locating the executable, its version, and running simulations.

See docs/cli-contract.md for the contract this module implements. This is the
only module that knows BSimCLI's flags, exit codes and output files.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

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

    def as_dict(self) -> dict:
        return {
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


def simulate(source_model: str | Path, runs_root: str | Path, *, params: str | None = None,
             options: int | None = None, timeout: float = DEFAULT_TIMEOUT_S,
             cli: Path | None = None) -> RunResult:
    """Copy the model into a fresh run folder and simulate the copy with BSimCLI.

    The input model is never touched: BSimCLI writes .g97/.s97 next to the model
    it runs, so it only ever sees the copy.
    """
    source_model = Path(source_model).resolve()
    cli = cli or find_cli()
    model = Model.load(source_model)
    run_dir = new_run_dir(Path(runs_root), source_model.stem)
    copy = run_dir / source_model.name
    shutil.copy2(source_model, copy)
    results = run_dir / f"{source_model.stem}{RESULTS_SUFFIX}"
    log = run_dir / f"{source_model.stem}.log"
    database = resolve_database(source_model, model.project().get("database", ""))
    args = build_args(cli, copy, results, log, params=params, options=options, database=database)

    start = time.monotonic()
    try:
        proc = subprocess.run(args, cwd=run_dir, capture_output=True, text=True,
                              timeout=timeout, encoding="cp1252", errors="replace")
    except subprocess.TimeoutExpired:
        return RunResult(False, None, "TIMEOUT", f"BSimCLI did not finish within {timeout:g} s and was stopped",
                         time.monotonic() - start, run_dir, copy, None, log, _outputs(run_dir, copy))
    seconds = time.monotonic() - start
    return interpret(proc.returncode, proc.stderr, seconds, run_dir, copy, results, log)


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
    return RunResult(ok, code, name, message, seconds, run_dir, model,
                     results if results.is_file() else None, log, _outputs(run_dir, model))


def _log_tail(log: Path, lines: int = 3) -> str:
    """The last lines of the log, where BSimCLI states the specific reason (e.g. missing weather file)."""
    if not log.is_file():
        return ""
    text = log.read_text(encoding="cp1252", errors="replace").strip().splitlines()
    return " / ".join(l.strip() for l in text[-lines:])


def _outputs(run_dir: Path, model: Path) -> list[Path]:
    return sorted(p for p in run_dir.iterdir() if p.is_file() and p != model)
