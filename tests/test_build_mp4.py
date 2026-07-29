from __future__ import annotations

from pathlib import Path

from steam_profile_workshop.build import build_media
from steam_profile_workshop.config import BuildConfig
from steam_profile_workshop.gif_variants import validate_variant_pair
from tests._helpers import read_gif


def test_build_mp4_creates_five_synchronized_infinite_gifs(
    tiny_mp4: Path, tmp_path: Path
) -> None:
    result = build_media(
        tiny_mp4,
        tmp_path / "mp4-output",
        BuildConfig(
            layout="community-150",
            fps=10,
            variant="both",
            preserve_timing=False,
            optimize=False,
        ),
    )

    assert len(result.standard_files) == 5
    assert len(result.steam_files) == 5
    metadata = [read_gif(Path(path)) for path in result.standard_files]
    assert {item.size for item in metadata} == {(150, 150)}
    assert {item.frame_count for item in metadata} == {6}
    assert len({item.durations_ms for item in metadata}) == 1
    assert {item.loop for item in metadata} == {0}
    for standard, steam in zip(result.standard_files, result.steam_files):
        validate_variant_pair(standard, steam)


def test_compact_120_builds_mp4_at_exactly_25_fps(
    tiny_mp4: Path, tmp_path: Path
) -> None:
    result = build_media(
        tiny_mp4,
        tmp_path / "compact-25fps",
        BuildConfig(
            layout="compact-120",
            fps=25,
            variant="standard",
            preserve_timing=False,
            optimize=False,
        ),
    )

    metadata = [read_gif(Path(path)) for path in result.standard_files]
    assert {item.size for item in metadata} == {(120, 120)}
    assert {item.frame_count for item in metadata} == {15}
    assert {item.durations_ms for item in metadata} == {(40,) * 15}
    assert {item.loop for item in metadata} == {0}
    assert any("compact-120" in warning for warning in result.warnings)
