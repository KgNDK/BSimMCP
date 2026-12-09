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
    assert set(prompts) == {"simuler", "tjek", "rapport", "sammenlign", "variation", "oprydning"}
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
