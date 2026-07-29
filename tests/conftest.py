from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests._helpers import make_layout_gif, make_test_mp4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))


@pytest.fixture
def layout_gif_factory(tmp_path: Path):
    def factory(
        layout_name: str = "community-150",
        *,
        filename: str | None = None,
        height: int = 36,
        durations_ms=(40, 80, 120),
    ) -> Path:
        name = filename or f"{layout_name}.gif"
        return make_layout_gif(
            tmp_path / name,
            layout_name,
            height=height,
            durations_ms=durations_ms,
        )

    return factory


@pytest.fixture
def tiny_mp4(tmp_path: Path) -> Path:
    return make_test_mp4(tmp_path / "tiny.mp4")
