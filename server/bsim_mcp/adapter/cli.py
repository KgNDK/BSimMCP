"""BSimCLI adapter: locating the executable and reading its version.

See docs/cli-contract.md for the contract this module implements.
"""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path

ENV_VAR = "BSIM_CLI_PATH"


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
