from __future__ import annotations

from dataclasses import replace

import pytest

from steam_profile_workshop.config import BuildConfig


def test_build_config_normalizes_layout_alias() -> None:
    config = BuildConfig(layout="simple_150")
    assert config.layout == "community-150"


def test_build_config_defaults_are_safe_for_steam() -> None:
    config = BuildConfig()

    assert config.target_bytes == 4_950_000
    assert config.max_bytes == 5_242_880
    assert config.target_bytes < config.max_bytes
    # None means the safe input-aware default: preserve GIF timing, normalize video.
    assert config.preserve_timing is None


@pytest.mark.parametrize(
    ("size_bytes", "expected"),
    (
        (4_950_000, "ok"),
        (4_950_001, "warning"),
        (5_242_879, "warning"),
        (5_242_880, "error"),
    ),
)
def test_exact_steam_size_boundaries(size_bytes: int, expected: str) -> None:
    config = BuildConfig()
    assert config.classify_size(size_bytes) == expected


@pytest.mark.parametrize(
    "changes",
    (
        {"fps": 0},
        {"fps": 101},
        {"height": 0},
        {"target_bytes": 0},
        {"max_bytes": 0},
        {"target_bytes": 5_242_880, "max_bytes": 5_242_880},
        {"target_bytes": 4_950_000, "max_bytes": 5_242_881},
        {"variant": "not-a-variant"},
    ),
)
def test_invalid_build_config_is_rejected(changes: dict[str, object]) -> None:
    defaults = BuildConfig()
    with pytest.raises((TypeError, ValueError)):
        replace(defaults, **changes)


def test_gif_timebase_accepts_at_most_one_hundred_fps() -> None:
    assert BuildConfig(fps=100).fps == 100
