"""Shared code for the evaluation scripts: the fault catalogue, the agent's findings format and the
scoring against the answer key (facit). See docs/evaluation.md.

Findings format (the agent ends its answer with it, check_model is translated to it):

    <fund>
    {"fund": [{"zone": "ThermalZone246", "felt": "HEATING_CTRL/set_point", "problem": "..."}]}
    </fund>

zone is null for findings about the model as a whole (weather file, period, outdoor CO2).
felt names the BSim object type and field to change, the same form as 'ret' in check_model.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EVAL = REPO / "eval"

# Every check in server/bsim_mcp/adapter/checks.py (check_zone + check_setup), by the name that
# check_model reports in 'tjek'. FIELDS is the BSim field a finding points at when check_model has
# no 'ret' for it.
CHECKS = ["areal", "inaktivt system", "tidsdefinition", "personer", "varme pr. person", "brugstid", "udstyr",
          "belysning", "ventilation", "infiltration", "opvarmning", "varmesætpunkt", "udluftningssætpunkt",
          "kølingssætpunkt", "udluftning", "vejrfil", "placering", "CO₂ ude", "periode"]
CHECK_FIELDS = {
    "areal": "ROOM/floor", "personer": "PEOPLE_LOAD/number_of_people", "varme pr. person": "PEOPLE/heat",
    "brugstid": "PEOPLE_LOAD SCHEDULE/TIME_DEFINITION", "udstyr": "EQUIPMENT/heat_load", "belysning": "LIGHTING/general",
    "ventilation": "VENTILATION/FAN/supply", "infiltration": "INFILTRATION/basic_air_change",
    "opvarmning": "HEATING", "varmesætpunkt": "HEATING_CTRL/set_point", "udluftning": "VENTING_CTRL/set_point",
    "vejrfil": "SITE/weather_file", "placering": "SITE/has_location LOCATION", "CO₂ ude": "SITE/co2",
    "periode": "DIS_PROJECT/end_time",
}

FINDINGS_RE = re.compile(r"<fund>\s*(.*?)\s*</fund>", re.S | re.I)
FINDINGS_INSTRUCTION = """Afslut dit svar med alle de fejl og mangler, du har fundet i modellen, som JSON mellem <fund> og </fund>:

<fund>
{"fund": [{"zone": "<zone-id eller null>", "felt": "<OBJEKTTYPE/felt>", "problem": "<kort beskrivelse>"}]}
</fund>

- zone: id på den termiske zone (fx ThermalZone246), eller null når fundet gælder hele modellen (vejrfil, periode, CO₂ ude).
- felt: BSim-objekttypen og feltet, der skal rettes, fx HEATING_CTRL/set_point, LIGHTING/general eller SYSTEM/active. Mangler der et system, så skriv systemtypen, fx HEATING.
- Ét fund pr. problem. Tag kun fund med, du mener er reelle fejl eller mangler i modellen."""


def load_catalogue(path: str | Path | None = None) -> dict:
    path = Path(path) if path else EVAL / "faults.json"
    cat = json.loads(path.read_text(encoding="utf-8"))
    cat["_path"] = str(path.resolve())
    faults = {f["id"]: f for f in cat["faults"]}
    for v in cat["variants"]:
        for fid in v["faults"]:
            if fid not in faults:
                raise ValueError(f"Variant {v['id']} names unknown fault {fid}")
            if faults[fid]["model"] != v["model"]:
                raise ValueError(f"Fault {fid} belongs to model {faults[fid]['model']}, not {v['model']}")
    for f in cat["faults"]:
        if f["model"] not in cat["models"]:
            raise ValueError(f"Fault {f['id']} names unknown model {f['model']}")
        if f["operation"] not in ("set_value", "copy_object", "remove_object"):
            raise ValueError(f"Fault {f['id']}: unknown operation {f['operation']}")
    return cat


def model_source(cat: dict, model: str) -> Path:
    src = Path(cat["models"][model]["source"])
    return src if src.is_absolute() else (Path(cat["_path"]).parent / src).resolve()


# ---- findings -----------------------------------------------------------------------------------

def parse_findings(text: str) -> tuple[list[dict] | None, str | None]:
    """The findings of the LAST <fund> block in an answer. (None, reason) if there is none or it is
    not valid JSON."""
    blocks = FINDINGS_RE.findall(text or "")
    if not blocks:
        return None, "no <fund> block in the answer"
    raw = blocks[-1].strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, f"<fund> is not valid JSON: {e}"
    items = data.get("fund") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return None, "<fund> must hold {\"fund\": [...]}"
    out = []
    for it in items:
        if isinstance(it, dict):
            zone = it.get("zone")
            out.append({"zone": None if zone in (None, "", "null") else str(zone),
                        "felt": str(it.get("felt") or ""), "problem": str(it.get("problem") or "")})
    return out, None


def findings_from_check_model(answer: dict) -> list[dict]:
    """check_model's 'fejl' and 'advarsel' as findings in the agent's format (the rules-only condition)."""
    out = []

    def add(zone, f):
        if f["status"] in ("fejl", "advarsel"):
            felt = f.get("ret") or CHECK_FIELDS.get(f["tjek"], f["tjek"])
            out.append({"zone": zone, "felt": felt, "problem": f"[{f['tjek']}] {f['fund']}"})

    for f in answer.get("opsætning", []):
        add(None, f)
    for z in answer.get("zoner", []):
        for f in z["fund"]:
            add(z["zone"], f)
    return out


# ---- scoring ------------------------------------------------------------------------------------

def tokens(s: str | None) -> set[str]:
    return set(re.findall(r"[a-z0-9_æøå]+", (s or "").lower()))


def field_matches(accepted: list[str], felt: str) -> bool:
    """A finding's field names a fault when it contains every word of one of the accepted fields
    (object type and field name, case ignored): 'HEATING_CTRL HeatingCtrl578 set_point' matches
    'HEATING_CTRL/set_point'."""
    have = tokens(felt)
    return any(tokens(a) and tokens(a) <= have for a in accepted)


def zone_matches(aliases: list[str] | None, zone: str | None) -> bool:
    if not aliases:
        return zone is None
    if zone is None:
        return False
    have = tokens(zone)
    return any(a.lower() in have or a.lower() == zone.lower() for a in aliases)


def _match(fault: dict, finding: dict) -> bool:
    return zone_matches(fault.get("zone_aliases"), finding["zone"]) and field_matches(fault["fields"], finding["felt"])


def score(findings: list[dict] | None, facit: dict, parse_error: str | None = None) -> dict:
    """Score findings against a variant's facit. A finding and a fault are paired one to one by a
    maximum matching; further findings of an already found fault are duplicates; findings that
    match a known finding of the unmodified model are 'known'. Neither counts as false positives."""
    faults = facit["faults"]
    findings = findings or []
    cand = [[j for j, fa in enumerate(faults) if _match(fa, fi)] for fi in findings]
    owner: dict[int, int] = {}  # fault index -> finding index

    def augment(i, seen):
        for j in cand[i]:
            if j not in seen:
                seen.add(j)
                if j not in owner or augment(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    for i in range(len(findings)):
        augment(i, set())
    paired = {i: j for j, i in owner.items()}
    rows, tp, fp, dup, known = [], 0, 0, 0, 0
    for i, fi in enumerate(findings):
        if i in paired:
            verdict, ref = "tp", faults[paired[i]]["id"]
            tp += 1
        elif cand[i]:
            verdict, ref = "dublet", faults[cand[i][0]]["id"]
            dup += 1
        else:
            k = next((k for k in facit.get("known_findings", [])
                      if zone_matches(k.get("zone_aliases"), fi["zone"]) and field_matches(k["fields"], fi["felt"])), None)
            if k is not None:
                verdict, ref = "kendt", k.get("note")
                known += 1
            else:
                verdict, ref = "fp", None
                fp += 1
        rows.append({**fi, "vurdering": verdict, "fejl": ref})
    found = {faults[j]["id"] for j in owner}
    fn = len(faults) - len(found)
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / len(faults) if faults else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else 0.0
    return {
        "variant": facit.get("variant"), "valid": parse_error is None, "parse_error": parse_error,
        "tp": tp, "fp": fp, "fn": fn, "dubletter": dup, "kendte": known, "fund": len(findings),
        "precision": round(precision, 3) if precision is not None else None,
        "recall": round(recall, 3) if recall is not None else None, "f1": round(f1, 3),
        "fejl": {f["id"]: f["id"] in found for f in faults},
        "vurdering": rows,
    }
