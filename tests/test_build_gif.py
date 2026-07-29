from __future__ import annotations

from pathlib import Path

import pytest
from PIL import ImageChops

from steam_profile_workshop.build import build_media
from steam_profile_workshop.config import BuildConfig
from steam_profile_workshop.errors import ConfigurationError, MediaProcessingError
from steam_profile_workshop.gif_variants import validate_variant_pair
from steam_profile_workshop.inspect import READY, READY_WITH_WARNING
from steam_profile_workshop.layouts import get_layout
from tests._helpers import read_gif, snapshot_tree


def _build_config(layout: str, *, force: bool = False) -> BuildConfig:
    return BuildConfig(
        layout=layout,
        variant="both",
        preserve_timing=True,
        optimize=False,
        force=force,
    )


@pytest.mark.parametrize(
    ("layout_name", "tile_width"),
    (
        ("community-150", 150),
        ("compact-120", 120),
        ("exact-gap", 122),
        ("legacy-126", 126),
    ),
)
def test_build_gif_produces_five_exact_slices_and_two_variants(
    layout_gif_factory,
    tmp_path: Path,
    layout_name: str,
    tile_width: int,
) -> None:
    source = layout_gif_factory(layout_name, filename=f"source-{layout_name}.gif")
    source_info = read_gif(source)
    output_dir = tmp_path / f"output-{layout_name}"

    result = build_media(source, output_dir, _build_config(layout_name))

    layout = get_layout(layout_name)
    expected_status = READY_WITH_WARNING if layout.experimental else READY
    assert result.status == expected_status
    if layout.experimental:
        assert any("experimental" in warning.lower() for warning in result.warnings)
    if layout_name == "compact-120":
        assert any("compact-120" in warning for warning in result.warnings)
        assert not any("exact-gap" in warning for warning in result.warnings)
    assert Path(result.output_dir) == output_dir
    assert len(result.standard_files) == 5
    assert len(result.steam_files) == 5
    assert len(set(map(Path, result.standard_files))) == 5
    assert len(set(map(Path, result.steam_files))) == 5
    assert Path(result.manifest_path).is_file()

    reference_timing = None
    for index, (slice_spec, standard, steam) in enumerate(
        zip(layout.slices, result.standard_files, result.steam_files), start=1
    ):
        standard = Path(standard)
        steam = Path(steam)
        assert standard.is_file(), f"missing standard slice {index}"
        assert steam.is_file(), f"missing Steam slice {index}"
        assert standard.parent != steam.parent
        validate_variant_pair(standard, steam)

        info = read_gif(standard)
        assert info.size == (tile_width, source_info.size[1])
        timing = (info.frame_count, info.durations_ms, info.loop)
        if reference_timing is None:
            reference_timing = timing
        assert timing == reference_timing
        assert info.frame_count == source_info.frame_count
        assert info.durations_ms == source_info.durations_ms
        assert info.loop == 0

        for source_frame, output_frame in zip(source_info.frames, info.frames):
            expected = source_frame.crop(
                (slice_spec.x, 0, slice_spec.x + slice_spec.width, source_info.size[1])
            )
            assert ImageChops.difference(expected, output_frame).getbbox() is None


@pytest.mark.parametrize(
    "durations",
    (
        (20, 30, 50, 100, 170, 330),
        (20, 50, 130, 270),
        (30, 70, 110, 190),
        (10, 20, 30, 40),
    ),
)
def test_build_preserves_variable_frame_timing_across_every_slice(
    layout_gif_factory, tmp_path: Path, durations: tuple[int, ...]
) -> None:
    source = layout_gif_factory(
        "community-150",
        filename=f"timing-{'-'.join(map(str, durations))}.gif",
        durations_ms=durations,
    )

    result = build_media(
        source,
        tmp_path / "timing-output",
        _build_config("community-150"),
    )

    metadata = [read_gif(Path(path)) for path in result.standard_files]
    assert len(metadata) == 5
    assert {item.frame_count for item in metadata} == {len(durations)}
    assert {item.durations_ms for item in metadata} == {durations}
    assert {item.loop for item in metadata} == {0}


def test_existing_output_is_a_conflict_and_remains_unchanged(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory(filename="conflict.gif")
    output_dir = tmp_path / "published"
    build_media(source, output_dir, _build_config("community-150"))
    before = snapshot_tree(output_dir)

    with pytest.raises(FileExistsError):
        build_media(source, output_dir, _build_config("community-150"))

    assert snapshot_tree(output_dir) == before


def test_force_refuses_to_replace_an_unowned_directory(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory(filename="safe-force.gif")
    output_dir = tmp_path / "user-files"
    output_dir.mkdir()
    important = output_dir / "important.txt"
    important.write_text("keep me", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="Refusing to replace"):
        build_media(source, output_dir, _build_config("community-150", force=True))

    assert important.read_text(encoding="utf-8") == "keep me"


def test_force_failure_keeps_previous_complete_build(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory(filename="atomic.gif")
    output_dir = tmp_path / "published"
    build_media(source, output_dir, _build_config("community-150"))
    before = snapshot_tree(output_dir)

    source.write_bytes(b"GIF89a truncated")
    with pytest.raises(MediaProcessingError):
        build_media(source, output_dir, _build_config("community-150", force=True))

    assert snapshot_tree(output_dir) == before
    assert not tuple(tmp_path.glob(f".{output_dir.name}.*.tmp"))


def test_atomic_publish_restores_previous_bundle_when_final_rename_fails(
    layout_gif_factory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import steam_profile_workshop.build as build_module

    source = layout_gif_factory(filename="rename-failure.gif")
    output_dir = tmp_path / "published"
    build_media(source, output_dir, _build_config("community-150"))
    before = snapshot_tree(output_dir)
    real_replace = build_module.os.replace

    def fail_staging_publish(source_path, destination_path):
        source_candidate = Path(source_path)
        destination_candidate = Path(destination_path)
        if (
            source_candidate.parent == tmp_path
            and source_candidate.name.startswith(f".{output_dir.name}.tmp-")
            and destination_candidate == output_dir
        ):
            raise OSError("injected final rename failure")
        return real_replace(source_path, destination_path)

    monkeypatch.setattr(build_module.os, "replace", fail_staging_publish)
    with pytest.raises(OSError, match="injected final rename"):
        build_media(source, output_dir, _build_config("community-150", force=True))

    assert snapshot_tree(output_dir) == before
    assert not tuple(tmp_path.glob(f".{output_dir.name}.backup-*"))
    assert not tuple(tmp_path.glob(f".{output_dir.name}.tmp-*"))


def test_invalid_input_does_not_publish_partial_output(tmp_path: Path) -> None:
    source = tmp_path / "broken.gif"
    source.write_bytes(b"GIF89a truncated")
    output_dir = tmp_path / "never-published"

    with pytest.raises(MediaProcessingError):
        build_media(source, output_dir, _build_config("community-150"))

    assert not output_dir.exists()
    assert not tuple(tmp_path.glob(f".{output_dir.name}.*.tmp"))
