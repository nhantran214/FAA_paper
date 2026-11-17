"""The synthetic Vietnamese case, copied per test."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "vi_case"


@pytest.fixture
def case(tmp_path: Path) -> Path:
    target = tmp_path / "CASE-VI-0001"
    shutil.copytree(FIXTURE, target)
    return target
