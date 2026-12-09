import shutil
from pathlib import Path

import pytest

from bsim_mcp.adapter import cli
from bsim_mcp.adapter.results import read_results
from conftest import EXAMPLES


def test_build_args_maps_options():
    a = cli.build_args(Path("c.exe"), Path("m.xml"), Path("r.txt"), Path("l.log"),
                       params="P1", options=1043, database=Path("d.disdb"))
    assert a == ["c.exe", "--model", "m.xml", "--results", "r.txt", "--log", "l.log",
                 "--params", "P1", "--options", "1043", "--database", "d.disdb"]
    with pytest.raises(ValueError):
        cli.build_args(Path("c"), Path("m"), Path("r"), Path("l"), options=40000)


def test_resolve_database(tmp_path):
    src = tmp_path / "proj" / "m.xml"
    src.parent.mkdir()
    db = src.parent / "DB.disdb"
    db.write_bytes(b"")
    assert cli.resolve_database(src, "DB.disdb") == db                      # relative to model
    assert cli.resolve_database(src, r"Z:\gone\DB.disdb") == db             # same name next to model
    assert cli.resolve_database(src, str(db)) == db                         # stored path exists
    assert cli.resolve_database(src, r"Z:\gone\Other.disdb") is None
    assert cli.resolve_database(src, "") is None


def test_interpret_error_uses_stderr_line_and_log_tail(tmp_path):
    log = tmp_path / "m.log"
    log.write_text("Using Params 'P'\nMissing or unreadable weather file: x.dry\n", encoding="cp1252")
    r = cli.interpret(31, "ERROR 31 Model is incomplete (database import, weather file, or simulation parameters)\n",
                      1.0, tmp_path, tmp_path / "m.xml", tmp_path / "r.txt", log)
    assert not r.ok and r.status == "MODEL_INCOMPLETE"
    assert r.message.startswith("Model is incomplete") and "weather file: x.dry" in r.message


def test_interpret_success_requires_results_file(tmp_path):
    res = tmp_path / "r.txt"
    r = cli.interpret(0, "", 1.0, tmp_path, tmp_path / "m.xml", res, tmp_path / "l.log")
    assert not r.ok  # exit 0 but nothing written is not a success
    res.write_text("Year\tMonth\tDay\tHour\n")  # header only: no data
    assert cli.interpret(0, "", 1.0, tmp_path, tmp_path / "m.xml", res, tmp_path / "l.log").status == "NO_DATA"
    res.write_text("Year\tMonth\tDay\tHour\n2011\t1\t1\t1\n")
    assert cli.interpret(0, "", 1.0, tmp_path, tmp_path / "m.xml", res, tmp_path / "l.log").ok


def test_unknown_exit_code(tmp_path):
    r = cli.interpret(99, "", 0.1, tmp_path, tmp_path / "m", tmp_path / "r", tmp_path / "l")
    assert r.status == "UNKNOWN" and "99" in r.message


@pytest.fixture
def isolated_example(tmp_path):
    """Example model in its own folder, as a user's model would be, with its database beside it."""
    src = tmp_path / "input"
    src.mkdir()
    shutil.copy2(EXAMPLES / "Testroom.disxml", src)
    shutil.copy2(EXAMPLES / "SBIDATA.disdb", src)
    return src / "Testroom.disxml"


@pytest.mark.bsim
def test_simulate_real(real_cli, isolated_example, tmp_path):
    before = isolated_example.read_bytes()
    r = cli.simulate(isolated_example, tmp_path / "runs", cli=real_cli)
    assert r.ok, r.message
    assert r.status == "OK" and r.exit_code == 0
    assert r.model.parent == r.run_dir and r.model != isolated_example
    assert isolated_example.read_bytes() == before
    assert sorted(p.name for p in isolated_example.parent.iterdir()) == ["SBIDATA.disdb", "Testroom.disxml"]
    res = read_results(r.results)
    assert res.hours == 8712
    assert "Testroom.g97" in [p.name for p in r.outputs]


@pytest.mark.bsim
def test_simulate_unknown_params(real_cli, isolated_example, tmp_path):
    r = cli.simulate(isolated_example, tmp_path / "runs", params="NoSuch", cli=real_cli)
    assert not r.ok and r.exit_code == 31 and "NoSuch" in r.message
