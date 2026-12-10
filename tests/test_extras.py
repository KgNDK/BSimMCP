"""Prompts, completions and resources over MCP."""

from pathlib import Path

import anyio
import pytest
from mcp.client import Client
from mcp.types import PromptReference

from bsim_mcp import server

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
OFFICE = str(EXAMPLES / "Office2.disxml")


def call(fn, mode="auto"):
    async def main():
        async with Client(server.mcp, mode=mode) as c:
            return await fn(c)
    return anyio.run(main)


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_prompts(mode):
    async def f(c):
        prompts = {p.name: p for p in (await c.list_prompts()).prompts}
        tjek = await c.get_prompt("tjek", {"model": OFFICE, "rumtyper": "ThermalZone246=kontor"})
        bare = await c.get_prompt("tjek", {"model": OFFICE})
        return prompts, tjek, bare
    prompts, tjek, bare = call(f, mode)
    assert set(prompts) == {"simuler", "tjek", "fejlfind", "rapport", "sammenlign", "variation", "oprydning"}
    assert all(p.title and p.description for p in prompts.values())
    assert [(a.name, a.required) for a in prompts["tjek"].arguments] == [("model", True), ("rumtyper", False),
                                                                          ("klasse", False)]
    text = tjek.messages[0].content.text
    assert OFFICE in text and "ThermalZone246=kontor" in text and "check_model" in text
    assert "spørg" in bare.messages[0].content.text


def complete(prompt, name, value, context=None):
    ref = PromptReference(type="ref/prompt", name=prompt)
    async def f(c):
        kw = {"context_arguments": context} if context else {}
        return (await c.complete(ref, {"name": name, "value": value}, **kw)).completion.values
    return call(f)


def test_path_completion(tmp_path):
    (tmp_path / "Kontor.bsimxml").write_text("x")
    (tmp_path / "noter.txt").write_text("x")
    (tmp_path / "runs" / "Kontor_1").mkdir(parents=True)
    (tmp_path / "runs" / "Kontor_1" / "run.json").write_text("{}")
    (tmp_path / "runs" / "andet").mkdir()
    assert complete("tjek", "model", str(tmp_path) + "\\") == [str(tmp_path / "Kontor.bsimxml"),
                                                                 str(tmp_path / "runs") + "\\"]
    assert complete("tjek", "model", str(tmp_path / "K")) == [str(tmp_path / "Kontor.bsimxml")]
    assert complete("rapport", "korsel", str(tmp_path / "runs") + "\\") == [str(tmp_path / "runs" / "Kontor_1"),
                                                                            str(tmp_path / "runs" / "andet") + "\\"]
    assert complete("tjek", "model", str(tmp_path / "nope" / "x")) == []
    assert "C:\\" in complete("tjek", "model", "")


def test_room_type_and_class_completion():
    assert complete("tjek", "rumtyper", "", {"model": OFFICE}) == ["ThermalZone246="]
    assert complete("tjek", "rumtyper", "ThermalZone246=kon", {"model": OFFICE}) == ["ThermalZone246=kontor"]
    assert complete("tjek", "rumtyper", "ThermalZone246=kontor, ", {"model": OFFICE}) == []  # all zones given
    assert complete("tjek", "rumtyper", "Z1=kontor, Z2=kl") == ["Z1=kontor, Z2=klasselokale"]
    assert complete("tjek", "rumtyper", "", {"model": "nope.xml"}) == []
    assert complete("tjek", "klasse", "s") == ["standard", "skaerpet", "standard+"]
    assert complete("tjek", "unknown", "x") == []


def test_resources(tmp_path):
    import json
    import shutil
    from mcp.types import ResourceTemplateReference
    rd = tmp_path / "runs" / "Testroom_x"
    rd.mkdir(parents=True)
    shutil.copy2(Path(__file__).parent / "data" / "results_48h_Testroom.txt", rd / "Testroom_res.txt")
    (rd / "run.json").write_text(json.dumps({"ok": True, "status": "OK", "exit_code": 0, "run_dir": str(rd)}),
                                 encoding="utf-8")

    async def f(c):
        uris = {str(r.uri) for r in (await c.list_resources()).resources}
        templates = {t.uri_template for t in (await c.list_resource_templates()).resource_templates}
        g = (await c.read_resource("bsim://guidelines")).contents[0].text
        doc = (await c.read_resource("bsim://docs/cli-contract")).contents[0].text
        var = json.loads((await c.read_resource("bsim://variables")).contents[0].text)
        model = json.loads((await c.read_resource("bsim://model/" + OFFICE.replace("\\", "/"))).contents[0].text)
        run = json.loads((await c.read_resource("bsim://run/" + str(rd).replace("\\", "/"))).contents[0].text)
        errors = []
        for bad in ("bsim://model/C:/nope.xml", "bsim://model/" + str(rd / "Testroom_res.txt"), "bsim://run/C:/nope"):
            try:
                await c.read_resource(bad)
            except Exception as e:  # noqa: BLE001
                errors.append(str(e))
        ref = ResourceTemplateReference(type="ref/resource", uri="bsim://model/{+path}")
        comp = (await c.complete(ref, {"name": "path", "value": str(EXAMPLES / "Off")})).completion.values
        return uris, templates, g, doc, var, model, run, errors, comp

    uris, templates, g, doc, var, model, run, errors, comp = call(f)
    assert {"bsim://guidelines", "bsim://variables", "bsim://weather", "bsim://docs/cli-contract",
            "bsim://docs/reference/branchevejledning-skoler-tal"} <= uris
    assert not any("plan-" in u or "progress" in u for u in uris)
    assert templates == {"bsim://model/{+path}", "bsim://run/{+run_dir}"}
    assert "| erhverv | standard | 22–26 | 21–26 | 21–24,5 |" in g and "s. 55 (PDF)" in g
    assert "--resave" in doc and "zone" in var
    assert model["ok"] and model["zones"][0]["id"] == "ThermalZone246"
    assert run["status"]["status"] == "OK" and run["summary"]["period"]["hours"] == 48
    assert len(errors) == 3 and all("No " in e for e in errors)
    assert comp == [OFFICE]
