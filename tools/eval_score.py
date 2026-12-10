"""Score an agent's answer against a variant's answer key.

    uv run python tools/eval_score.py <answer.txt | run folder> <variant>.facit.json

A run folder from eval_harness.py holds result.txt (the agent's final answer); the findings are
the last <fund> block in it. Prints and (for a run folder) writes score.json and fund.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evallib as E  # noqa: E402


def score_answer(text: str, facit: dict) -> tuple[list[dict] | None, dict]:
    found, err = E.parse_findings(text)
    return found, E.score(found, facit, err)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__)
        return 2
    src, facit = Path(argv[0]), json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    text = (src / "result.txt" if src.is_dir() else src).read_text(encoding="utf-8")
    found, s = score_answer(text, facit)
    if src.is_dir():
        (src / "fund.json").write_text(json.dumps(found, ensure_ascii=False, indent=2), encoding="utf-8")
        (src / "score.json").write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in s.items() if k != "vurdering"}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
