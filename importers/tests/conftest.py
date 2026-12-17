from __future__ import annotations

from pathlib import Path

import pytest

SAMPLES = Path(__file__).resolve().parents[1] / "src" / "checkoutclock_importers" / "samples"


@pytest.fixture
def samples() -> Path:
    return SAMPLES
