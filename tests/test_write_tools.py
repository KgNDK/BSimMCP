import shutil
from pathlib import Path

import pytest

from bsim_mcp import server
from bsim_mcp.adapter.model import Model

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
V8 = "Testroom_8.26.12.1.bsimxml"
HEAT = "/DIS2/HEATING_CTRL[id='HeatingCtrl578']/set_point"


@pytest.fixture
def office(tmp_path):
    p = tmp_path / "Office2.disxml"
    shutil.copy2(EXAMPLES / p.name, p)
    return p


def test_set_value_writes_new_version_only(office):
    before = office.read_bytes()
    d = server.set_value(str(office), HEAT, "21")
    assert d["ok"], d
    out = Path(d["output"])
    assert out.name == "Office2__v2.disxml" and office.read_bytes() == before
    assert d["changes"] == [{"object": "#692 HEATING_CTRL", "field": "set_point", "old": "20", "new": "21"}]
    a, b = before.split(b"\r\n"), out.read_bytes().split(b"\r\n")
    assert len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == 1  # one line differs
    assert Path(server.set_value(str(office), HEAT, "22")["output"]).name == "Office2__v3.disxml"


def test_several_changes_and_output_folder(office, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    d = server.set_value(str(office), changes=[{"xpath": HEAT, "value": 21.5},
                                               {"xpath": "/DIS2/SITE/co2", "value": "400"}], output_path=str(work))
    assert d["ok"] and Path(d["output"]).parent == work and d["changed_fields"] == 2
    diff = server.diff_models(str(office), d["output"])
    assert {(c["field"], c["a"], c["b"]) for c in diff["changed"]} == {("set_point", "20", "21.5"), ("co2", "350", "400")}
    assert diff["summary"]["added_objects"] == 0 and not diff["identical"]


@pytest.mark.parametrize("xpath, value, msg", [
    (HEAT, "21,5", "decimal point"),
    ("/DIS2/SYSTEM[1]/active", "ja", "number"),
    ("/DIS2/CONSTRUCTION[1]/u_value", "0.2", "computed"),
    ("/DIS2/HEATING_CTRL/id", "x", "Renaming"),
    ("/DIS2/HEATING_CTRL[id='nope']/set_point", "21", "selects nothing"),
    ("/DIS2/THERMAL_ZONE/has_service", "#999999", "do not exist"),
    ("/DIS2/VENTILATION/central_cool", ".MAYBE.", "not used anywhere"),
])
def test_refusals_write_nothing(office, xpath, value, msg):
    d = server.set_value(str(office), xpath, value)
    assert not d["ok"] and msg in d["error"]
    assert sorted(p.name for p in office.parent.iterdir()) == ["Office2.disxml"]


def test_validate_and_diff(office, tmp_path):
    for name in ("Office2.disxml", "Testroom.disxml", V8):
        assert server.validate_model(str(EXAMPLES / name))["ok"]
    broken = tmp_path / "broken.disxml"
    broken.write_bytes(office.read_bytes().replace(b"<has_input_fan>#759", b"<has_input_fan>#424242"))
    v = server.validate_model(str(broken))
    assert not v["ok"] and v["issues"][0]["ref"] == "#424242"
    assert server.diff_models(str(office), str(EXAMPLES / "Office2.disxml"))["identical"]


@pytest.mark.bsim
def test_changed_copy_simulates_and_differs(real_cli, tmp_path):
    model = tmp_path / V8
    shutil.copy2(EXAMPLES / V8, model)
    sp = "/DIS2/HEATING_CTRL/set_point"
    old = Model.load(model).xpath(sp)[0].text
    d = server.set_value(str(model), changes=[{"xpath": sp, "value": "21"}, {"xpath": "/DIS2/SITE/co2", "value": "400"}])
    assert d["ok"] and old != "21"
    runs = [server.run_simulation(p) for p in (str(model), d["output"])]
    assert all(r["ok"] for r in runs), runs
    heat = [server.summarize_results(r["run_dir"], variable="qHeating")["objects"]["ThermalZone183"]["qHeating"]["sum_kWh"]
            for r in runs]
    assert heat[1] < heat[0]  # 25 -> 21 °C setpoint needs less heating
