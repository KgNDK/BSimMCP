import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
EXAMPLES = REPO / "examples"


def _real_cli() -> Path | None:
    raw = os.environ.get("BSIM_CLI_PATH", "").strip().strip('"')
    return Path(raw) if raw and Path(raw).is_file() else None


def pytest_collection_modifyitems(config, items):
    if _real_cli():
        return
    skip = pytest.mark.skip(reason="BSIM_CLI_PATH does not point at a BSimCLI.exe")
    for item in items:
        if "bsim" in item.keywords:
            item.add_marker(skip)


@pytest.fixture
def real_cli() -> Path:
    path = _real_cli()
    assert path is not None
    return path
