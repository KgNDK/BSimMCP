"""JSON state files (run.json, variation.json, search.json) written by worker threads while other
threads read them.

On Windows os.replace fails with 'Access is denied' while another thread has the target open for
reading, and an open can fail in the instant of a replace. Both are retried for up to RETRY_S
(seen in v0.4: a status read right after run_variation killed the variation's worker thread)."""

from __future__ import annotations

import json
import time
from pathlib import Path

RETRY_S = 5.0


def _retry(fn):
    end = time.monotonic() + RETRY_S
    while True:
        try:
            return fn()
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.02)


def write(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    _retry(lambda: tmp.replace(path))


def read(path: Path) -> dict:
    return json.loads(_retry(lambda: path.read_text(encoding="utf-8")))
