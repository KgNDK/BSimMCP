import re
from pathlib import Path

from bsim_mcp import server

SKILLS = Path(__file__).resolve().parents[1] / "skills"
TOOLS = {name for name in dir(server) if callable(getattr(server, name)) and not name.startswith("_")}


def test_every_skill_has_frontmatter_and_names_real_tools():
    skills = sorted(SKILLS.glob("*/SKILL.md"))
    assert {p.parent.name for p in skills} >= {"bsim-modelling", "bsim-tjek", "bsim-resultater", "bsim-grafer"}
    for p in skills:
        text = p.read_text(encoding="utf-8")
        head = text.split("---")[1]
        assert f"name: {p.parent.name}" in head and "description:" in head
        # every `tool(` mentioned in a skill must exist in the server
        for call in set(re.findall(r"`([a-z_]+)\(", text)):
            assert call in TOOLS, f"{p.parent.name} mentions unknown tool {call}"
