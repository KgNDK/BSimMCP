"""Evaluation tooling (tools/): fault injection, the findings format and scoring."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import evallib as E  # noqa: E402
import inject_faults as I  # noqa: E402

from bsim_mcp import server  # noqa: E402

FACIT = {
    "variant": "T", "faults": [
        {"id": "F1", "zone_aliases": ["ThermalZone246", "OfficeCell"], "fields": ["HEATING_CTRL/set_point"]},
        {"id": "F2", "zone_aliases": ["ThermalZone246", "OfficeCell"], "fields": ["LIGHTING/general"]},
        {"id": "F3", "zone_aliases": None, "fields": ["SITE/weather_file"]},
    ],
    "known_findings": [{"zone_aliases": None, "fields": ["SITE/co2"], "note": "co2"}],
}


def test_parse_findings_takes_last_block():
    text = ('først <fund>{"fund": []}</fund> så\n<fund>\n```json\n{"fund": [{"zone": "null", "felt": "SITE/co2", '
            '"problem": "x"}, {"zone": "Z1", "felt": "A/b"}]}\n```\n</fund>')
    found, err = E.parse_findings(text)
    assert err is None and found == [{"zone": None, "felt": "SITE/co2", "problem": "x"},
                                     {"zone": "Z1", "felt": "A/b", "problem": ""}]
    assert E.parse_findings("ingen blok")[1].startswith("no <fund>")
    assert "not valid JSON" in E.parse_findings("<fund>{oops</fund>")[1]


def test_field_and_zone_matching():
    assert E.field_matches(["HEATING_CTRL/set_point"], "HEATING_CTRL HeatingCtrl578 set_point = 21")
    assert not E.field_matches(["HEATING_CTRL/set_point"], "VENTING_CTRL/set_point")
    assert E.field_matches(["HEATING"], "Tilføj et HEATING-system")
    assert E.zone_matches(["ThermalZone246", "OfficeCell"], "officecell (ThermalZone246)")
    assert not E.zone_matches(["ThermalZone246"], None) and E.zone_matches(None, None)


def test_score_counts_tp_fp_duplicates_and_known():
    findings = [
        {"zone": "ThermalZone246", "felt": "HEATING_CTRL/set_point", "problem": ""},
        {"zone": "ThermalZone246", "felt": "HEATING_CTRL/set_point", "problem": "igen"},  # duplicate
        {"zone": None, "felt": "SITE/co2", "problem": ""},  # known in the base model
        {"zone": "ThermalZone246", "felt": "EQUIPMENT/heat_load", "problem": ""},  # false positive
        {"zone": None, "felt": "SITE weather_file", "problem": ""},
    ]
    s = E.score(findings, FACIT)
    assert (s["tp"], s["fp"], s["fn"], s["dubletter"], s["kendte"]) == (2, 1, 1, 1, 1)
    assert s["fejl"] == {"F1": True, "F2": False, "F3": True}
    assert s["precision"] == round(2 / 3, 3) and s["recall"] == round(2 / 3, 3)
    assert [r["vurdering"] for r in s["vurdering"]] == ["tp", "dublet", "kendt", "fp", "tp"]


def test_score_pairs_by_maximum_matching():
    facit = {"faults": [{"id": "A", "zone_aliases": None, "fields": ["LIGHTING"]},
                        {"id": "B", "zone_aliases": None, "fields": ["LIGHTING/general"]}]}
    # the first finding fits both faults, the second only B: both must be found
    s = E.score([{"zone": None, "felt": "LIGHTING/general"}, {"zone": None, "felt": "LIGHTING general"}], facit)
    s2 = E.score([{"zone": None, "felt": "LIGHTING/general"}, {"zone": None, "felt": "LIGHTING active"}], facit)
    assert s["tp"] == 2 or s2["tp"] == 2
    assert s2["fejl"] == {"A": True, "B": True}


def test_score_without_findings():
    s = E.score(None, FACIT, "no <fund> block in the answer")
    assert not s["valid"] and s["tp"] == 0 and s["fn"] == 3 and s["precision"] is None and s["f1"] == 0


def test_check_model_findings_have_fields():
    r = server.check_model(str(E.REPO / "examples" / "Office2.disxml"), {"ThermalZone246": "kontor"})
    found = E.findings_from_check_model(r)
    assert {"zone": None, "felt": "SITE/co2 = 400"} == {k: found[1][k] for k in ("zone", "felt")}
    assert all(f["felt"] for f in found) and len(found) == r["antal"]["fejl"] + r["antal"]["advarsel"]


def test_catalogue_is_consistent():
    cat = E.load_catalogue()
    assert cat["bsim_version"] and cat["variants"]


def test_injection_is_reproducible_and_scores_itself(tmp_path):
    cat = E.load_catalogue()
    a = I.build_all(cat, cat["variants"], tmp_path / "a")
    b = I.build_all(cat, cat["variants"], tmp_path / "b")
    assert a == b
    for v in cat["variants"]:
        facit = json.loads((tmp_path / "a" / f"{v['id']}.facit.json").read_text(encoding="utf-8"))
        model = tmp_path / "a" / facit["file"]
        assert hashlib.sha256(model.read_bytes()).hexdigest() == facit["sha256"]
        assert server.validate_model(str(model))["ok"]
        # the answer key, written as findings, scores perfectly
        perfect = [{"zone": f["zone"], "felt": f["fields"][0], "problem": f["problem"]} for f in facit["faults"]]
        s = E.score(perfect, facit)
        assert s["recall"] == 1 and s["precision"] == 1, v["id"]
    assert (tmp_path / "a" / "SBIDATA.disdb").is_file()


def test_faults_change_what_they_say(tmp_path):
    cat = E.load_catalogue()
    f = next(x for x in cat["faults"] if x["id"] == "F01")
    facit = I.build(cat, f["model"], ["F01"], "one", tmp_path)
    d = server.diff_models(str(E.model_source(cat, f["model"])), str(tmp_path / facit["file"]))
    assert d["summary"]["changed_fields"] == 1


def test_bad_catalogue_is_refused(tmp_path):
    cat = json.loads((E.EVAL / "faults.json").read_text(encoding="utf-8"))
    cat["variants"].append({"id": "VX", "model": "office2", "faults": ["NOPE"]})
    p = tmp_path / "faults.json"
    p.write_text(json.dumps(cat), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown fault NOPE"):
        E.load_catalogue(p)


def test_fejlfind_prompt_names_no_tools_and_asks_for_the_format():
    from bsim_mcp import extras
    text = extras.fejlfind("C:/m/Office2.disxml", "ThermalZone246=kontor")
    assert "C:/m/Office2.disxml" in text and "ThermalZone246=kontor" in text and "<fund>" in text
    assert not any(t in text for t in server.TOOL_KINDS if len(t) > 6)  # works with and without the plugin


def test_eval_score_cli(tmp_path, capsys):
    import eval_score
    facit = tmp_path / "f.json"
    facit.write_text(json.dumps(FACIT), encoding="utf-8")
    run = tmp_path / "run"
    run.mkdir()
    (run / "result.txt").write_text('Svar.\n<fund>{"fund": [{"zone": "ThermalZone246", "felt": "LIGHTING/general", '
                                    '"problem": "for meget lys"}]}</fund>', encoding="utf-8")
    assert eval_score.main([str(run), str(facit)]) == 0
    s = json.loads((run / "score.json").read_text(encoding="utf-8"))
    assert s["tp"] == 1 and s["fejl"]["F2"] and json.loads((run / "fund.json").read_text(encoding="utf-8"))


# ---- harness (no agent sessions: the 'regler' condition, command lines and transcript parsing) ----

import eval_harness as H  # noqa: E402


def _args(**kw):
    import argparse
    d = dict(claude="claude", model="opus", effort=None, max_turns=None, dry_run=True, timeout_minutes=1,
             nan_retries=1)
    d.update(kw)
    return argparse.Namespace(**d)


def test_commands_isolate_the_conditions(tmp_path):
    mcp = H.claude_command("mcp", tmp_path, _args())
    xml = H.claude_command("xml", tmp_path, _args())
    for cmd in (mcp, xml):
        assert "--strict-mcp-config" in cmd and cmd[cmd.index("--tools") + 1] == "Read,Grep,Glob"
        assert cmd[cmd.index("--setting-sources") + 1] == "project" and cmd[cmd.index("--model") + 1] == "opus"
    assert "--plugin-dir" in mcp and "--mcp-config" in mcp and "--plugin-dir" not in xml and "--mcp-config" not in xml
    cfg = json.loads((tmp_path / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["bsim"]
    assert cfg["env"][server.LOG_ENV] == str(tmp_path / "tools.jsonl")


def test_parse_transcript(tmp_path):
    lines = [{"type": "system", "subtype": "init", "model": "m", "tools": ["Read"], "mcp_servers": [], "plugins": [{"name": "p"}]},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__bsim__check_model"},
                                                           {"type": "text", "text": "x"}]}},
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__bsim__check_model"}]}},
             {"type": "result", "result": "svar", "total_cost_usd": 0.5, "num_turns": 3, "usage": {"output_tokens": 7},
              "is_error": False}]
    f = tmp_path / "t.jsonl"
    f.write_text("\n".join(json.dumps(l) for l in lines) + "\nnot json\n", encoding="utf-8")
    t = H.parse_transcript(f)
    assert t["result"] == "svar" and t["cost_usd"] == 0.5 and t["tool_calls"] == {"mcp__bsim__check_model": 2}
    assert t["init"]["plugins"] == ["p"] and t["usage"]["output_tokens"] == 7


def test_nan_in_log():
    assert H.nan_in_log([{"tool": "get_simulation_status", "status": "NAN_RESULTS"}])
    assert not H.nan_in_log([{"tool": "run_simulation", "status": "OK"}])


def test_rules_condition_end_to_end(tmp_path):
    cat = E.load_catalogue()
    models = tmp_path / "models"
    I.build_all(cat, cat["variants"][:1], models)
    assert H.main(["--models", str(models), "--conditions", "regler", "xml", "--reps", "2", "--out", str(tmp_path / "runs"),
                   "--dry-run"]) == 0
    root = next((tmp_path / "runs").iterdir())
    vid = cat["variants"][0]["id"]
    rep = root / vid / "regler" / "rep2"
    s = json.loads((rep / "score.json").read_text(encoding="utf-8"))
    assert s["valid"] and s["tp"] >= 1
    assert (root / vid / "xml" / "rep1" / "command.json").is_file()
    assert "<fund>" in (rep / "prompt.txt").read_text(encoding="utf-8")
    out = H.summarize(root)
    rows = out.read_text(encoding="utf-8-sig").splitlines()
    assert len(rows) == 3 and rows[0].startswith("variant;condition;rep")
