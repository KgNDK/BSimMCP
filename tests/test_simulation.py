"""Background runs (start/wait/status) with a fake BSimCLI, and the simulation tools against the real one."""

import json
import shutil
import sys
import time
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter import cli
from conftest import EXAMPLES


def fake_cli(monkeypatch, body: str):
    """Replace the BSimCLI command line with a Python one-liner that gets the same paths."""
    def build_args(_cli, model, results, log, **kw):
        code = f"import sys,time,pathlib; model,results,log=sys.argv[1:4]\n{body}"
        return [sys.executable, "-c", code, str(model), str(results), str(log)]
    monkeypatch.setattr(cli, "build_args", build_args)


@pytest.fixture
def model(tmp_path):
    src = tmp_path / "input"
    src.mkdir()
    shutil.copy2(EXAMPLES / "Testroom.disxml", src)
    shutil.copy2(EXAMPLES / "SBIDATA.disdb", src)
    return src / "Testroom.disxml"


def test_background_run_reports_running_then_result(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, "time.sleep(1.5); pathlib.Path(results).write_text('Year\\tMonth\\tDay\\tHour\\n2011\\t1\\t1\\t1\\n'); "
                          "pathlib.Path(log).write_text('Simulation completed successfully')")
    run = cli.start(model, tmp_path / "runs", cli=Path("fake.exe"))
    assert cli.wait(run, 0.1) is None
    st = cli.status(run.run_dir)
    assert st["status"] == "RUNNING" and st["seconds"] >= 0
    res = cli.wait(run)
    assert res.ok and res.status == "OK"
    on_disk = json.loads((run.run_dir / cli.STATUS_FILE).read_text(encoding="utf-8"))
    assert on_disk["status"] == "OK" and on_disk["source_model"] == str(model.resolve())
    assert cli.status(run.run_dir)["status"] == "OK"
    assert "run.json" not in res.as_dict()["outputs"]


def test_error_exit_is_reported_with_reason(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, "pathlib.Path(log).write_text('Missing or unreadable weather file: x.dry\\n'); "
                          "sys.stderr.write('ERROR 31 Model is incomplete\\n'); sys.exit(31)")
    res = cli.simulate(model, tmp_path / "runs", cli=Path("fake.exe"))
    assert res.status == "MODEL_INCOMPLETE" and "weather file: x.dry" in res.message


def test_success_without_rows_is_no_data(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, "pathlib.Path(results).write_text('Year\\tMonth\\tDay\\tHour\\n')")
    res = cli.simulate(model, tmp_path / "runs", cli=Path("fake.exe"))
    assert not res.ok and res.status == "NO_DATA" and "variables" in res.message


def test_empty_result_list_gets_default_in_copy_only(monkeypatch, tmp_path):
    from bsim_mcp.adapter.model import Model
    src = tmp_path / "in"
    src.mkdir()
    model = src / "Testroom_8.26.12.1.bsimxml"
    shutil.copy2(EXAMPLES / model.name, model)
    seen = {}

    def build_args(_cli, m, results, log, params=None, **kw):
        seen["params"], seen["model"] = params, m
        return [sys.executable, "-c", "import sys,pathlib; pathlib.Path(sys.argv[1]).write_text('h\\n1\\n')", str(results)]
    monkeypatch.setattr(cli, "build_args", build_args)
    res = cli.simulate(model, tmp_path / "runs", cli=Path("fake.exe"))
    assert res.ok and seen["params"] == "MCP_results" and "is empty" in res.notes[0]
    added = Model.load(seen["model"]).selected_params("MCP_results")
    assert "Top(ThermalZone183)°C" in added["variables"] and len(added["variables"]) == 17
    assert Model.load(model).selected_params("MCP_results") is None  # input untouched


def test_bad_variable_name_is_refused(monkeypatch, tmp_path, model):
    with pytest.raises(ValueError, match="findes ikke"):
        cli.start(model, tmp_path / "runs", variables=["Temperature"], cli=Path("fake.exe"))


def test_timeout_stops_the_process(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, "time.sleep(30)")
    t = time.monotonic()
    res = cli.simulate(model, tmp_path / "runs", timeout=1, cli=Path("fake.exe"))
    assert res.status == "TIMEOUT" and time.monotonic() - t < 15


def test_run_left_by_a_stopped_server_is_interrupted(tmp_path):
    d = tmp_path / "Testroom_x"
    d.mkdir()
    (d / cli.STATUS_FILE).write_text(json.dumps({"status": "RUNNING"}), encoding="utf-8")
    assert cli.status(d)["status"] == "INTERRUPTED"
    with pytest.raises(FileNotFoundError):
        cli.status(tmp_path)


def test_tool_runs_in_runs_folder_next_to_model(monkeypatch, model):
    monkeypatch.setenv("BSIM_CLI_PATH", sys.executable)
    fake_cli(monkeypatch, "pathlib.Path(results).write_text('Year\\tMonth\\tDay\\tHour\\n2011\\t1\\t1\\t1\\n')")
    d = server.run_simulation(str(model))
    assert d["ok"] and d["status"] == "OK"
    assert Path(d["run_dir"]).parent == model.parent / "runs"
    assert d["next"].startswith("summarize_results")


def test_tool_hands_back_running_for_long_runs(monkeypatch, model):
    monkeypatch.setenv("BSIM_CLI_PATH", sys.executable)
    monkeypatch.setattr(server, "RUN_WAIT_S", 0.2)
    fake_cli(monkeypatch, "time.sleep(2); pathlib.Path(results).write_text('Year\\tMonth\\tDay\\tHour\\n2011\\t1\\t1\\t1\\n')")
    d = server.run_simulation(str(model))
    assert d["status"] == "RUNNING" and d["ok"]
    for _ in range(50):
        st = server.get_simulation_status(d["run_dir"])
        if st["status"] != "RUNNING":
            break
        time.sleep(0.2)
    assert st["status"] == "OK"


def test_tool_errors_are_answers(monkeypatch, tmp_path):
    monkeypatch.delenv("BSIM_CLI_PATH", raising=False)
    assert "BSIM_CLI_PATH" in server.run_simulation(str(EXAMPLES / "Testroom.disxml"))["error"]
    assert server.get_simulation_status(str(tmp_path))["ok"] is False
    assert server.summarize_results(str(tmp_path))["ok"] is False


def test_summarize_results_on_fixture():
    d = server.summarize_results(str(Path(__file__).parent / "data" / "results_48h_Testroom.txt"),
                                 variable="Top")
    assert d["ok"] and set(d["objects"]) == {"ThermalZone183", "ThermalZone351"}
    assert d["objects"]["ThermalZone183"]["Top"]["hours_above"] == {"26": 0, "27": 0}


# ---- against the real BSimCLI ---------------------------------------------


@pytest.mark.bsim
def test_real_run_and_summary(real_cli, model):
    before = model.read_bytes()
    d = server.run_simulation(str(model))
    assert d["ok"] and d["status"] == "OK", d
    assert model.read_bytes() == before
    assert server.get_simulation_status(d["run_dir"])["status"] == "OK"

    s = server.summarize_results(d["run_dir"])
    assert set(s["objects"]) == {"ThermalZone183", "ThermalZone351"}  # zones only by default
    assert "Construction6" in s["other_objects"]
    top = s["objects"]["ThermalZone183"]["Top"]
    assert s["period"]["hours"] == 8712
    assert top["min"] < top["mean"] < top["max"] and set(top["hours_above"]) == {"26", "27"}
    assert top["hours_above"]["26"] >= top["hours_above"]["27"]

    one = server.summarize_results(d["run_dir"], object="Construction6")
    assert list(one["objects"]) == ["Construction6"]


@pytest.mark.bsim
def test_real_run_v8_model(real_cli, tmp_path):
    src = tmp_path / "in"
    src.mkdir()
    model = src / "Testroom_8.26.12.1.bsimxml"
    shutil.copy2(EXAMPLES / model.name, model)
    before = model.read_bytes()
    d = server.run_simulation(str(model))  # its result list Param350 is empty
    assert d["ok"], d
    assert "is empty" in d["notes"][0] and model.read_bytes() == before
    s = server.summarize_results(d["run_dir"])
    assert s["period"]["hours"] == 8712
    assert set(s["objects"]) == {"ThermalZone183", "ThermalZone351", "[Outdoor]"}
    assert {"Top", "qHeating"} <= set(s["objects"]["ThermalZone183"])
    assert s["objects"]["ThermalZone183"]["qHeating"]["sum_kWh"] > 0  # Heating is active in zone 183


@pytest.mark.bsim
def test_real_run_with_explicit_variables(real_cli, model):
    d = server.run_simulation(str(model), variables=["Top", "qSunRad(ThermalZone183)kW"])
    assert d["ok"], d
    s = server.summarize_results(d["run_dir"])
    assert s["variables"] == ["Top", "qSunRad"]
    assert set(s["objects"]["ThermalZone351"]) == {"Top"}


@pytest.mark.bsim
def test_real_run_unknown_params(real_cli, model):
    d = server.run_simulation(str(model), params="NoSuch")
    assert not d["ok"] and d["exit_code"] == 31 and "NoSuch" in d["message"]


# The fake writes 'nan' results on its first `n` runs (a counter file in the run folder), then a normal row.
NAN_THEN_OK = ("c=pathlib.Path(results).with_name('count'); k=int(c.read_text()) if c.exists() else 0; "
               "c.write_text(str(k+1)); row='2011\\t1\\t1\\t1\\t-nan' if k < {n} else '2011\\t1\\t1\\t1\\t20.5'; "
               "pathlib.Path(results).write_text('Year\\tMonth\\tDay\\tHour\\tTop\\n'+row+'\\n')")


def test_nan_results_are_run_again(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, NAN_THEN_OK.format(n=1))
    run = cli.start(model, tmp_path / "runs", cli=Path("fake.exe"), nan_retries=2)
    res = cli.wait(run)
    assert res.ok and res.status == "OK" and run.attempts == 2
    assert any("run again (attempt 2)" in n for n in res.notes)
    assert (run.run_dir / "count").read_text() == "2"
    assert json.loads((run.run_dir / "run.json").read_text())["status"] == "OK"


def test_nan_results_give_up_after_retries(monkeypatch, tmp_path, model):
    fake_cli(monkeypatch, NAN_THEN_OK.format(n=9))
    res = cli.simulate(model, tmp_path / "runs", cli=Path("fake.exe"))  # default: no retries
    assert res.status == "NAN_RESULTS"
    run = cli.start(model, tmp_path / "runs", cli=Path("fake.exe"), nan_retries=2)
    res = cli.wait(run)
    assert res.status == "NAN_RESULTS" and run.attempts == 3 and "tried 3 times" in res.message


def test_run_simulation_retries_nan(monkeypatch, model):
    monkeypatch.setenv("BSIM_CLI_PATH", sys.executable)
    fake_cli(monkeypatch, NAN_THEN_OK.format(n=2))
    d = server.run_simulation(str(model))
    assert d["ok"] and d["status"] == "OK" and len(d["notes"]) == 2
