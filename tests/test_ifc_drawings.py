"""IFC models and floor plans: reading, comparison with a BSim model, and images over MCP."""

import json
from pathlib import Path

import anyio
import pytest
from mcp.client import Client
from mcp.types import ImageContent

from bsim_mcp import server
from bsim_mcp.adapter import drawings as DR
from bsim_mcp.adapter import ifc as IFC
from conftest import EXAMPLES
from drawing_fixture import make_pdf
from ifc_fixture import make_ifc


@pytest.fixture(scope="module")
def ifc_file(tmp_path_factory):
    return make_ifc(tmp_path_factory.mktemp("ifc") / "hus.ifc")


@pytest.fixture(scope="module")
def plan(tmp_path_factory):
    return make_pdf(tmp_path_factory.mktemp("plan") / "plan.pdf")


def test_overview(ifc_file):
    d = server.read_ifc(str(ifc_file))
    assert d["ok"] and d["schema"] == "IFC4" and d["project"] == "Testhus"
    assert d["storeys"] == [{"name": "Stueetage", "elevation_m": 0.0, "spaces": 2}]
    assert d["totals"]["floor_area_m2"] == 32.0 and d["totals"]["windows"] == 1 and d["totals"]["doors"] == 1
    assert d["external_openings_by_orientation"] == {"N": {"vinduer": 0, "døre": 1, "area_m2": 2.1},
                                                    "S": {"vinduer": 1, "døre": 0, "area_m2": 1.8}}
    wall = next(c for c in d["constructions"] if c["kind"] == "væg")
    assert wall["u_value"] == 0.15 and wall["external"] is True and wall["area_m2"] == 20.6
    assert [l["thickness_mm"] for l in wall["layers"]] == [108.0, 190.0, 100.0]
    assert next(c for c in d["constructions"] if c["kind"] == "tag")["area_m2"] == 32.0  # from geometry
    assert any("computed from the geometry" in n for n in d["notes"])


def test_spaces_quantities_or_geometry(ifc_file):
    s = {x["name"]: x for x in server.ifc_spaces(str(ifc_file))["spaces"]}
    assert s["1.01"]["floor_area_m2"] == 20.0 and s["1.01"]["source"]["area"] == "Qto_SpaceBaseQuantities.NetFloorArea"
    assert (s["1.02"]["floor_area_m2"], s["1.02"]["volume_m3"], s["1.02"]["height_m"]) == (12.0, 33.6, 2.8)
    assert s["1.02"]["source"]["volume"] == "geometri" and s["1.02"]["usage"] == "mødelokale"


def test_true_north_turns_orientation(tmp_path):
    f = IFC.open_ifc(make_ifc(tmp_path / "drejet.ifc", true_north=(1.0, 0.0)))  # north = project +X
    assert {o["name"]: o["orientation"] for o in IFC.openings(f)} == {"V1": "Ø", "D1": "V"}


def test_element_by_name_guid_and_id(ifc_file):
    d = server.ifc_element(str(ifc_file), "Kontor")
    assert d["ok"] and d["elements"][0]["class"] == "IfcSpace"
    gid = d["elements"][0]["global_id"]
    assert server.ifc_element(str(ifc_file), gid)["elements"][0]["name"] == "1.01"
    w = server.ifc_element(str(ifc_file), "V1")["elements"][0]
    assert w["properties"]["Pset_WindowCommon"]["ThermalTransmittance"] == 0.8
    assert server.ifc_element(str(ifc_file), w["id"])["elements"][0]["name"] == "V1"
    assert not server.ifc_element(str(ifc_file), "findes ikke")["ok"]


def test_rvt_and_bad_files_are_refused(tmp_path):
    rvt = tmp_path / "hus.rvt"
    rvt.write_bytes(b"x")
    assert "Export the model as IFC" in server.read_ifc(str(rvt))["error"]
    assert "not found" in server.read_ifc(str(tmp_path / "nej.ifc"))["error"]
    bad = tmp_path / "bad.ifc"
    bad.write_text("not ifc")
    assert not server.read_ifc(str(bad))["ok"]
    assert "print the plan to PDF" in server.read_drawing(str(rvt))["error"]


def test_compare_with_bsim(ifc_file):
    model = str(EXAMPLES / "Testroom.disxml")  # two rooms of 16.54 m², 39.68 m³
    d = server.compare_ifc(model, str(ifc_file), mapping={"Room0": "1.01", "ThermalZone351": "Mødelokale"})
    assert d["ok"] and not d["bsim_rooms_without_ifc_space"] and not d["ifc_spaces_without_bsim_room"]
    r = {x["room"]: x for x in d["rooms"]}
    assert r["Room0"]["ifc_space"] == "1.01" and r["Room0"]["area_diff_pct"] == round(100 * (16.54 - 20) / 20, 1)
    assert r["Room1"]["ifc_space"] == "1.02" and r["Room1"]["afviger"] == ["areal", "volumen"]
    cats = {c["category"]: c for c in d["categories"]}
    assert cats["ydervæg"]["ifc_u_values"] == [0.15] and cats["vinduer/døre (ude)"]["ifc_area_m2"] == 3.9
    assert d["afvigelser"] >= 2
    none = server.compare_ifc(model, str(ifc_file))
    assert none["ok"] and not none["rooms"] and "mapping" in none["next"]


def test_drawing_text_rooms_and_scale(plan):
    d = server.read_drawing(str(plan))
    assert d["ok"] and d["page_count"] == 2 and len(d["pages"]) == 2
    p1, p2 = d["pages"]
    assert p1["scale"] == ["1:100"] and p1["size_mm"] == [297, 210]
    assert {r["name"]: r["area_m2"] for r in p1["rooms"]} == {"Kontor 1.01": 20.0, "Mødelokale 1.02": 12.0}
    assert Path(p1["image"]).is_file() and max(p1["pixels"]) == DR.DEFAULT_MAX_PX
    assert p2["text_lines"] == 0 and "No text layer" in p2["note"]
    assert Path(p1["image"]).parent == plan.parent / "plan_sider"


def test_drawing_region_and_pages(plan, tmp_path):
    d = server.read_drawing(str(plan), pages="1", region=[0.1, 0.4, 0.45, 0.75], max_px=800, output_dir=str(tmp_path))
    p = d["pages"][0]
    assert d["ok"] and len(d["pages"]) == 1 and max(p["pixels"]) == 800 and p["region_mm"] == [30, 84, 134, 158]
    assert {r["name"] for r in p["rooms"]} == {"Kontor 1.01", "Mødelokale 1.02"} and p["scale"] is None
    assert "do not exist" in server.read_drawing(str(plan), pages="3")["error"]
    assert "region must be" in server.read_drawing(str(plan), region=[0.5, 0, 0.2, 1])["error"]
    assert "At most" in server.read_drawing(str(plan), pages="1,1,1,1,1")["error"]


def test_drawing_from_image(plan, tmp_path):
    png = Path(server.read_drawing(str(plan), pages="1")["pages"][0]["image"])
    d = server.read_drawing(str(png), max_px=600, output_dir=str(tmp_path))
    assert d["ok"] and d["kind"] == "image" and max(d["pages"][0]["pixels"]) == 600


def test_area_label_variants():
    lines = [{"text": t, "x0": 0, "x1": 50, "top": i * 20, "bottom": i * 20 + 8} for i, t in
             enumerate(["Bad", "4.5 m2", "Gang 7,25m²", "Areal: 12 M2"])]
    found = [(r["name"], r["area_m2"]) for r in DR._room_labels(lines)]
    assert found == [("Bad", 4.5), ("Gang", 7.25), ("Areal", 12.0)]


def test_mcp_reply_carries_the_images(plan, tmp_path, monkeypatch):
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv(server.LOG_ENV, str(log))

    async def main():
        async with Client(server.mcp) as c:
            tools = {t.name: t for t in (await c.list_tools()).tools}
            r = await c.call_tool("read_drawing", {"path": str(plan), "pages": "1-2"})
            bad = await c.call_tool("read_drawing", {"path": str(tmp_path / "nej.pdf")})
            ifc = await c.call_tool("read_ifc", {"path": str(plan)})
            return tools, r, bad, ifc
    tools, r, bad, ifc = anyio.run(main)
    assert tools["read_drawing"].annotations.read_only_hint is False and tools["read_ifc"].annotations.read_only_hint
    images = [c for c in r.content if isinstance(c, ImageContent)]
    assert not r.is_error and len(images) == 2 and images[0].mime_type == "image/png"
    assert r.structured_content["pages"][0]["rooms"] and json.loads(r.content[0].text)["ok"]
    assert bad.is_error and "not found" in bad.content[0].text
    assert ifc.is_error and "Not an IFC file" in ifc.content[0].text
    first = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert first["tool"] == "read_drawing" and first["images"] == 2 and first["result_chars"] < 20000
