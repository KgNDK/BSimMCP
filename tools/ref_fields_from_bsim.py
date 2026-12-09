"""Regenerate server/bsim_mcp/adapter/ref_fields.json from BSim's source (read only).

    uv run python tools/ref_fields_from_bsim.py C:/Development/BSim/DISMDL

For each XML tag (registered in DISMDL/*.cpp as  "TAG", PopClass, PushClass) the reference
fields of the class and its base classes are listed: a 'STEPaggr *' member is a reference list
('#1 #2'), a 'Class *' or 'STEPselect' member a single reference. Only members named in the
class's field list (_p[]) are XML fields. The result is checked against examples/.
"""
import json
import re
import sys
from pathlib import Path

from lxml import etree

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "server" / "bsim_mcp" / "adapter" / "ref_fields.json"
NOT_REFS = {"char", "STEPstring", "double", "int", "float", "void"}


def parse(src: Path):
    text = {p.name: p.read_text(encoding="latin-1") for p in src.iterdir() if p.suffix.lower() in (".h", ".cpp")}
    classes, tags = {}, {}
    for t in text.values():
        for m in re.finditer(r"class\s+(?:STEP_EXPORT\s+)?(\w+)\s*:\s*public\s+(\w+)\s*\{(.*?)\n\};", t, re.S):
            cls, base, body = m.groups()
            members = {mm.group(2): mm.group(1) for mm in re.finditer(r"^\s*(\w+)\s*\*\s*(\w+)\s*;", body, re.M)}
            members.update({mm.group(1): "STEPselect" for mm in re.finditer(r"^\s*STEPselect\s+(\w+)\s*;", body, re.M)})
            fields = re.search(r"_p\[\]\s*=\s*\{(.*?)\}", body, re.S)
            classes[cls] = {"base": base, "members": members,
                            "fields": re.findall(r'"(\w+)"', fields.group(1)) if fields else []}
        for m in re.finditer(r'"([A-Z0-9_]+)"\s*,\s*Pop(\w+)\s*,\s*Push\w+', t):
            tags[m.group(1)] = m.group(2)
    return classes, tags


def table(classes, tags):
    def chain(cls):
        while cls in classes:
            yield cls
            cls = classes[cls]["base"]

    out = {}
    for tag, cls in sorted(tags.items()):
        if cls not in classes:
            raise SystemExit(f"class {cls} for {tag} not found")
        fields = {f for c in chain(cls) for f in classes[c]["fields"]}
        refs = {}
        for c in chain(cls):
            for name, typ in classes[c]["members"].items():
                if name in fields and typ not in NOT_REFS:
                    refs.setdefault(name, "list" if typ == "STEPaggr" else "single")
        out[tag] = refs
    return out


def check(t):
    ref = re.compile(r"^#\d+(\s+#\d+)*$")
    bad = set()
    for p in (REPO / "examples").glob("*.*xml"):
        for o in etree.parse(str(p)).getroot():
            if not isinstance(o.tag, str):
                continue
            for f in o:
                v = (f.text or "").strip()
                if ref.match(v):
                    k = t.get(o.tag, {}).get(f.tag)
                    if k is None or (k == "single" and len(v.split()) > 1):
                        bad.add((p.name, o.tag, f.tag, k))
    return sorted(bad)


if __name__ == "__main__":
    t = table(*parse(Path(sys.argv[1])))
    problems = check(t)
    if problems:
        raise SystemExit(f"table disagrees with examples: {problems[:10]}")
    OUT.write_text(json.dumps(t, indent=1, sort_keys=True), encoding="utf-8")
    print(f"{len(t)} object types written to {OUT}")
