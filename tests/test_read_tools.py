import json

import pytest

from bsim_mcp import server
from conftest import EXAMPLES

OFFICE = str(EXAMPLES / "Office2.disxml")
TESTROOM = str(EXAMPLES / "Testroom.disxml")


def test_describe_model_office():
    d = server.describe_model(OFFICE)
    assert d["ok"]
    assert d["simulation"]["period"] == "2011.1.1 - 2011.12.29"
    assert d["simulation"]["options"]["enabled"] == [
        "Optimized Simulation", "XSun Distribution", "Glazing Temp", "NatVent", "Auto FaceSide"]
    assert d["simulation"]["options"]["solar_model"] == "Petersen"
    (z,) = d["zones"]
    assert z == {"id": "ThermalZone246", "rid": "#9", "rooms": ["OfficeCell"], "floor_area_m2": 19.59,
                 "net_volume_m3": 54.84,
                 "active_systems": ["heating (Heating)", "lighting (Lighting)", "people (PeopleLoad)",
                                    "venting (Venting)", "ventilation (Ventilation)"],
                 "inactive_systems": 0,
                 "adjacent_rooms_behaving_like_zone": ["Room139", "Room249", "Room358", "Room467", "Corridor"]}
    assert d["location"] == {"id": "Denmark dry", "latitude": 55.4, "longitude": 12.19}
    assert d["totals"]["zones"] == 1
    # 22 columns in the results file + Tfloor and Tinlet, which the simulation does not log
    assert d["result_lists"] == [{"name": "Param1365", "variables": 24}]
    assert len(json.dumps(d)) < 4000  # compact enough for a tool answer


def test_describe_model_testroom_two_zones():
    d = server.describe_model(TESTROOM)
    assert [z["id"] for z in d["zones"]] == ["ThermalZone183", "ThermalZone351"]
    assert d["totals"]["floor_area_m2"] == pytest.approx(33.08, abs=0.02)


def test_describe_model_v8_hides_inactive_systems():
    d = server.describe_model(str(EXAMPLES / "Testroom_8.26.12.1.bsimxml"))
    z183, z351 = d["zones"]
    assert z183["active_systems"] == ["heating (Heating)"] and z183["inactive_systems"] == 12
    assert z351["active_systems"] == [] and z351["inactive_systems"] == 0
    assert ".COOL_SYS." not in json.dumps(d)
    hole = next(c for c in d["constructions"] if c["ids"] == ["Hole"])
    assert hole["boundary"] == "between zones" and hole["u_values"] == [0.23]


def test_describe_missing_file():
    d = server.describe_model(str(EXAMPLES / "nope.xml"))
    assert d == {"ok": False, "error": f"Model file not found: {EXAMPLES / 'nope.xml'}"}


def test_list_zones_rooms():
    d = server.list_zones(OFFICE)
    assert [r["id"] for r in d["zones"][0]["rooms"]] == ["OfficeCell"]
    adjacent = {r["id"]: r for r in d["zones"][0]["adjacent_rooms_behaving_like_zone"]}
    assert adjacent["Corridor"] == {"id": "Corridor", "rid": "#7", "floor_area_m2": 4.21, "net_volume_m3": 12.63}
    assert {s["type"] for s in d["zones"][0]["systems"]} >= {"heating", "ventilation"}


def test_get_element_by_rid_and_name():
    by_rid = server.get_element(OFFICE, "#9")
    by_name = server.get_element(OFFICE, "ThermalZone246")
    assert by_rid["elements"] == by_name["elements"]
    z = by_rid["elements"][0]
    assert z["type"] == "THERMAL_ZONE"
    assert z["fields"]["composed_of"] == "#2 ROOM OfficeCell"
    assert z["fields"]["has_service"][0] == "#301 SYSTEM Heating"


def test_get_element_ambiguous_name_returns_all():
    d = server.get_element(OFFICE, "SolarShading")
    assert d["count"] == 2 and {e["rid"] for e in d["elements"]} == {"#112", "#131"}


def test_get_element_duplicate_field_shown_once():
    d = server.get_element(TESTROOM, "Construction6")
    fields = d["elements"][0]["fields"]
    assert fields["u_value"] == 5.70652 and fields["thickness"] == 0.2 and fields["sfb"] == ""


def test_get_element_unknown():
    assert server.get_element(OFFICE, "Nope")["ok"] is False


def test_xpath_query_shapes():
    vals = server.xpath_query(OFFICE, "/DIS2/HEATING_CTRL/set_point/text()")
    assert vals["count"] == 3
    assert vals["results"][0] == {"object": "#692 HEATING_CTRL HeatingCtrl578", "value": 20}
    fields = server.xpath_query(OFFICE, "/DIS2/DIS_PROJECT/options")
    assert fields["results"] == [{"object": "#175 DIS_PROJECT Project136", "field": "options", "value": 5635}]
    coords = server.xpath_query(OFFICE, "/DIS2/VECTOR3D[1]/z/text()")
    assert isinstance(coords["results"][0]["value"], (int, float))
    objs = server.xpath_query(OFFICE, "/DIS2/*[@rid='#9']")
    assert objs["results"][0]["id"] == "ThermalZone246"
    assert server.xpath_query(OFFICE, "count(/DIS2/ROOM)")["results"] == [6.0]


def test_xpath_query_limit_and_errors():
    r = server.xpath_query(OFFICE, "/DIS2/EDGE")
    assert r["count"] == 276 and r["truncated"] and len(r["results"]) == 50
    bad = server.xpath_query(OFFICE, "/DIS2/[")
    assert bad["ok"] is False and "Invalid XPath" in bad["error"]


def test_all_read_tools_are_registered():
    import asyncio
    tools = asyncio.run(server.mcp.list_tools())
    names = {t.name for t in tools}
    assert {"bsim_info", "describe_model", "list_zones", "get_element", "xpath_query"} <= names
