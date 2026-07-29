from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from PIL import Image

from steam_profile_workshop.build import build_media
from steam_profile_workshop.config import BuildConfig
from steam_profile_workshop.inspect import NOT_READY, READY, READY_WITH_WARNING, inspect_output


def test_inspect_complete_build_reports_all_ten_gif_variants(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(
            layout="community-150",
            variant="both",
            preserve_timing=True,
            optimize=False,
        ),
    )

    report = inspect_output(result.output_dir)
    payload = report.to_dict()

    assert report.status == READY
    assert len(report.files) == 10
    assert not report.errors
    assert payload["status"] == READY
    assert len(payload["files"]) == 10


def test_inspect_missing_path_returns_an_error_report(tmp_path: Path) -> None:
    report = inspect_output(tmp_path / "missing")

    assert report.status == NOT_READY
    assert report.errors
    assert report.to_dict()["errors"]


def test_inspect_preserves_manifest_build_warnings(layout_gif_factory, tmp_path: Path) -> None:
    source = layout_gif_factory("exact-gap")
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(
            layout="exact-gap",
            preserve_timing=True,
            optimize=False,
        ),
    )

    report = inspect_output(result.output_dir)

    assert report.status == READY_WITH_WARNING
    assert any("experimental" in warning.lower() for warning in report.warnings)


def test_inspect_rejects_a_manifest_with_invalid_nested_types(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "manifest.json").write_text('{"config": "invalid"}', encoding="utf-8")

    report = inspect_output(bundle)

    assert report.status == NOT_READY
    assert any("config must be an object" in error for error in report.errors)


def test_inspect_rejects_non_looping_standard_gifs(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    standard = bundle / "standard"
    standard.mkdir(parents=True)
    for index in range(1, 6):
        Image.new("RGB", (150, 20), (index, 2, 3)).save(standard / f"{index:02d}.gif")

    report = inspect_output(bundle)

    assert report.status == NOT_READY
    assert any("loop forever" in error for error in report.errors)


def test_inspect_detects_manifest_hash_tampering(layout_gif_factory, tmp_path: Path) -> None:
    source = layout_gif_factory()
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(preserve_timing=True, optimize=False),
    )
    manifest_path = Path(result.manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["standard"][0]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = inspect_output(result.output_dir)

    assert report.status == NOT_READY
    assert any("SHA-256" in error for error in report.errors)


def test_inspect_detects_a_manifest_omitting_an_existing_file(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(preserve_timing=True, optimize=False),
    )
    manifest_path = Path(result.manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["files"]["standard"].pop()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    report = inspect_output(result.output_dir)

    assert report.status == NOT_READY
    assert any("omits an existing file" in error for error in report.errors)


def test_inspect_rejects_inconsistent_manifest_schema_fields(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(preserve_timing=True, optimize=False),
    )
    manifest_path = Path(result.manifest_path)
    original = json.loads(manifest_path.read_text(encoding="utf-8"))

    mutations = (
        lambda value: value.__setitem__("files", "invalid"),
        lambda value: value.pop("files"),
        lambda value: value["files"]["standard"][0].__setitem__("frames", 999),
        lambda value: value["layout"].__setitem__("name", "legacy-126"),
        lambda value: value["encoding"].__setitem__("loop", 1),
    )
    for mutate in mutations:
        changed = deepcopy(original)
        mutate(changed)
        manifest_path.write_text(json.dumps(changed), encoding="utf-8")

        report = inspect_output(result.output_dir)

        assert report.status == NOT_READY
        assert report.errors


def test_inspect_can_fully_validate_a_steam_only_bundle(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()
    result = build_media(
        source,
        tmp_path / "bundle",
        BuildConfig(
            variant="steam",
            preserve_timing=True,
            optimize=False,
        ),
    )

    report = inspect_output(result.output_dir)

    assert report.status == READY
    assert len(report.files) == 5
    assert {item.frames for item in report.files} == {3}
    assert {item.loop for item in report.files} == {0}
