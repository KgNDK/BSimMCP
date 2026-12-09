import re
import sys

import pytest

from bsim_mcp.adapter import cli
from bsim_mcp import server


def test_unset_env_is_a_clear_error():
    with pytest.raises(cli.BSimCliNotConfigured, match="BSIM_CLI_PATH is not set"):
        cli.find_cli({})


def test_missing_file_is_a_clear_error(tmp_path):
    with pytest.raises(cli.BSimCliNotConfigured, match="not an existing file"):
        cli.find_cli({"BSIM_CLI_PATH": str(tmp_path / "nope.exe")})


def test_quoted_path_is_accepted(tmp_path):
    exe = tmp_path / "BSimCLI.exe"
    exe.write_bytes(b"")
    assert cli.find_cli({"BSIM_CLI_PATH": f'"{exe}"'}) == exe


def test_version_falls_back_to_none_without_resources(tmp_path):
    exe = tmp_path / "BSimCLI.exe"
    exe.write_bytes(b"")
    assert cli.bsim_version(exe) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows version resources")
def test_file_version_reads_a_windows_exe():
    v = cli.file_version(cli.Path(sys.executable))
    assert v is not None and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", v)


def test_tool_reports_missing_config(monkeypatch):
    monkeypatch.delenv("BSIM_CLI_PATH", raising=False)
    result = server.bsim_info()
    assert result["ok"] is False and "BSIM_CLI_PATH" in result["error"]


@pytest.mark.bsim
def test_tool_reports_real_cli(real_cli):
    result = server.bsim_info()
    assert result["ok"] is True
    assert result["cli_path"] == str(real_cli)
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", result["bsim_version"])
