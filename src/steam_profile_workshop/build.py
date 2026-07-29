"""Orchestrate atomic, validated five-GIF bundle builds."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from . import __version__
from .config import BuildConfig
from .errors import (
    ConfigurationError,
    OutputExistsError,
    SizeLimitError,
    ValidationError,
)
from .gif_variants import create_patched_copy, validate_variant_pair
from .inspect import (
    NOT_READY,
    READY,
    READY_WITH_WARNING,
    GifInspection,
    inspect_output,
    inspect_standard_gif,
    validate_synchronized,
)
from .layouts import LayoutPreset, get_layout
from .manifest import MANIFEST_SCHEMA_VERSION, read_manifest, sha256_file, write_manifest
from .media import EncodeAttempt, MediaInfo, encode_five_gifs, probe_media

logger = logging.getLogger(__name__)

_COLOR_LADDER = (256, 192, 128, 96, 64)
_AGGRESSIVE_FPS_LADDER = (12, 10, 8)


@dataclass(frozen=True, slots=True)
class BuildResult:
    """Paths and aggregate status returned after a successful atomic build."""

    output_dir: Path
    standard_files: tuple[Path, ...]
    steam_files: tuple[Path, ...]
    manifest_path: Path
    status: str
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Candidate:
    attempt: EncodeAttempt
    reports: tuple[GifInspection, ...]

    @property
    def largest_bytes(self) -> int:
        return max(item.bytes for item in self.reports)


@dataclass(frozen=True, slots=True)
class _OutputIdentity:
    device: int
    inode: int
    modified_ns: int
    manifest_sha256: str | None


@dataclass(frozen=True, slots=True)
class _InputSnapshot:
    bytes: int
    modified_ns: int
    sha256: str


def build_media(
    input_path: str | Path,
    output_dir: str | Path | None = None,
    config: BuildConfig | None = None,
) -> BuildResult:
    """Build a complete bundle and publish it only after all checks pass."""

    build_config = config or BuildConfig()
    source = Path(input_path).expanduser()
    _validate_input(source)
    source = source.resolve()
    target = _resolve_output(source, output_dir)
    target_identity = _validate_output_target(source, target, force=build_config.force)
    target.parent.mkdir(parents=True, exist_ok=True)

    layout = get_layout(build_config.layout)
    staging = Path(
        tempfile.mkdtemp(prefix=f".{target.name}.tmp-", dir=str(target.parent))
    )
    published = False
    try:
        result = _build_in_staging(source, staging, target, layout, build_config)
        _publish_atomic(
            staging,
            target,
            force=build_config.force,
            expected_identity=target_identity,
        )
        published = True
        return BuildResult(
            output_dir=target,
            standard_files=tuple(target / "standard" / path.name for path in result.standard_files),
            steam_files=tuple(target / "steam" / path.name for path in result.steam_files),
            manifest_path=target / "manifest.json",
            status=result.status,
            warnings=result.warnings,
        )
    finally:
        if not published and staging.exists():
            shutil.rmtree(staging, ignore_errors=True)


def _build_in_staging(
    source: Path,
    staging: Path,
    final_target: Path,
    layout: LayoutPreset,
    config: BuildConfig,
) -> BuildResult:
    input_snapshot = _capture_input_snapshot(source)
    info = probe_media(source)
    warnings: list[str] = []
    if info.duration_seconds is not None and info.duration_seconds > 10:
        warnings.append(
            f"Input duration is {info.duration_seconds:.2f}s; loops over 10s are commonly harder to fit."
        )
    if layout.experimental:
        warnings.append(
            "The exact-gap layout is experimental and deliberately discards four 4px gaps."
        )

    preserve_timing = _resolve_preserve_timing(source, config)
    base_fps = None if preserve_timing else config.fps
    if base_fps is not None and base_fps > 30:
        warnings.append(
            f"Requested {base_fps} FPS; rates above 30 substantially increase GIF size."
        )
    work_dir = staging / "_work"
    work_dir.mkdir()
    attempts_manifest: list[dict[str, Any]] = []
    selected: _Candidate | None = None
    fallback: _Candidate | None = None

    attempt_number = 0
    for fps in _fps_candidates(base_fps, config.aggressive):
        for colors in _color_candidates(config.optimize):
            attempt_number += 1
            attempt = encode_five_gifs(
                source,
                work_dir / f"attempt-{attempt_number:02d}-fps-{fps or 'source'}-c-{colors}",
                layout,
                config,
                colors=colors,
                fps=fps,
            )
            _assert_input_unchanged(source, input_snapshot)
            reports = tuple(
                inspect_standard_gif(
                    path,
                    target_bytes=config.target_bytes,
                    max_bytes=config.max_bytes,
                )
                for path in attempt.files
            )
            expected_durations = (
                info.frame_durations_ms
                if preserve_timing and attempt.fps is None
                else None
            )
            errors = _validate_attempt(
                reports, layout, expected_durations=expected_durations
            )
            if errors:
                raise ValidationError("; ".join(errors))
            candidate = _Candidate(attempt=attempt, reports=reports)
            attempts_manifest.append(
                {
                    "colors": colors,
                    "fps": fps if fps is not None else "source",
                    "sizes": [item.bytes for item in reports],
                    "largest_bytes": candidate.largest_bytes,
                    "within_target": candidate.largest_bytes <= config.target_bytes,
                    "within_hard_limit": candidate.largest_bytes < config.max_bytes,
                }
            )
            if candidate.largest_bytes <= config.target_bytes:
                selected = candidate
                if fallback is not None and not config.keep_temp:
                    _discard_candidate(fallback)
                break
            if candidate.largest_bytes < config.max_bytes and fallback is None:
                fallback = candidate
            elif not config.keep_temp:
                _discard_candidate(candidate)
        if selected is not None:
            break

    if selected is None and fallback is not None:
        # Every candidate here is uploadable but above the preferred target.
        # Keep the first (highest-quality) viable attempt rather than degrading
        # color depth/FPS merely to make an already-warning-sized file smaller.
        selected = fallback
    if selected is None:
        attempted = ", ".join(
            f"{item['colors']} colors/{item['fps']} fps: {item['largest_bytes']} bytes"
            for item in attempts_manifest
        )
        raise SizeLimitError(
            f"No five-file encoding fit below {config.max_bytes} bytes per file. "
            f"Attempts: {attempted}"
        )

    if selected.largest_bytes > config.target_bytes:
        warnings.append(
            f"Largest slice is {selected.largest_bytes} bytes: below the hard limit "
            f"but above the {config.target_bytes}-byte target."
        )
    selected_preserves_timing = preserve_timing and selected.attempt.fps is None
    if selected_preserves_timing:
        actual_timing: int | str = "source"
    else:
        actual_timing = selected.attempt.fps or config.fps
    if preserve_timing and not selected_preserves_timing:
        warnings.append(
            f"Aggressive optimization resampled source timing to {actual_timing} FPS."
        )

    standard_dir = staging / "standard"
    standard_dir.mkdir()
    standard_paths = tuple(standard_dir / f"{index:02d}.gif" for index in range(1, 6))
    for source_file, destination in zip(selected.attempt.files, standard_paths, strict=True):
        shutil.copy2(source_file, destination)

    standard_reports = tuple(
        inspect_standard_gif(
            path,
            target_bytes=config.target_bytes,
            max_bytes=config.max_bytes,
        )
        for path in standard_paths
    )
    validation_errors = _validate_attempt(
        standard_reports,
        layout,
        expected_durations=(
            info.frame_durations_ms if selected_preserves_timing else None
        ),
    )
    if validation_errors:
        raise ValidationError("; ".join(validation_errors))
    _validate_duration_drift(info, standard_reports[0], actual_timing)
    _assert_input_unchanged(source, input_snapshot, verify_hash=True)

    steam_paths: tuple[Path, ...] = ()
    if config.variant in {"steam", "both"}:
        steam_dir = staging / "steam"
        steam_dir.mkdir()
        steam_paths = tuple(steam_dir / path.name for path in standard_paths)
        for standard_path, steam_path in zip(standard_paths, steam_paths, strict=True):
            create_patched_copy(standard_path, steam_path)
            validate_variant_pair(standard_path, steam_path)

    manifest_standard_reports = standard_reports if config.variant in {"standard", "both"} else ()
    manifest_steam_reports = (
        tuple(_steam_manifest_report(path, standard) for path, standard in zip(steam_paths, standard_reports, strict=True))
        if steam_paths
        else ()
    )
    if config.variant == "steam":
        shutil.rmtree(standard_dir)
        published_standard_paths: tuple[Path, ...] = ()
    else:
        published_standard_paths = standard_paths

    if not config.keep_temp:
        shutil.rmtree(work_dir)
    else:
        work_dir.rename(staging / "work")

    build_status = (
        READY
        if selected.largest_bytes <= config.target_bytes and not warnings
        else READY_WITH_WARNING
    )
    manifest_data = _build_manifest(
        source=source,
        input_snapshot=input_snapshot,
        final_target=final_target,
        info=info,
        config=config,
        layout=layout,
        preserve_timing=selected_preserves_timing,
        actual_timing=actual_timing,
        colors=selected.attempt.colors,
        attempts=attempts_manifest,
        standard_reports=manifest_standard_reports,
        steam_reports=manifest_steam_reports,
        status=build_status,
        warnings=warnings,
        staging=staging,
    )
    manifest_path = write_manifest(staging / "manifest.json", manifest_data)
    inspection = inspect_output(staging)
    if inspection.status == NOT_READY:
        raise ValidationError("Generated bundle failed final inspection: " + "; ".join(inspection.errors))
    warnings.extend(inspection.warnings)

    final_status = build_status if inspection.status == READY else inspection.status
    return BuildResult(
        output_dir=staging,
        standard_files=published_standard_paths,
        steam_files=steam_paths,
        manifest_path=manifest_path,
        status=final_status,
        warnings=tuple(dict.fromkeys(warnings)),
    )


def _build_manifest(
    *,
    source: Path,
    input_snapshot: _InputSnapshot,
    final_target: Path,
    info: MediaInfo,
    config: BuildConfig,
    layout: LayoutPreset,
    preserve_timing: bool,
    actual_timing: int | str,
    colors: int,
    attempts: list[dict[str, Any]],
    standard_reports: tuple[GifInspection, ...],
    steam_reports: tuple[GifInspection, ...],
    status: str,
    warnings: list[str],
    staging: Path,
) -> dict[str, Any]:
    output_report = (standard_reports or steam_reports)[0]
    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "tool": {
            "name": "steam-profile-workshop",
            "version": __version__,
            "rules_version": "community-2026-07",
        },
        "created_at": datetime.now(UTC).isoformat(),
        "output_dir": str(final_target),
        "input": {
            "path": str(source),
            "bytes": input_snapshot.bytes,
            "sha256": input_snapshot.sha256,
            "width": info.width,
            "height": info.height,
            "duration_seconds": info.duration_seconds,
            "fps": info.fps,
            "codec": info.codec,
            "audio_codec": info.audio_codec,
            "frame_count": info.frame_count,
            "frame_durations_ms": info.frame_durations_ms,
        },
        "config": config.to_dict(),
        "layout": {
            "name": layout.name,
            "canvas_width": layout.canvas_width,
            "experimental": layout.experimental,
            "slices": [
                {"index": index, "x": item.x, "width": item.width}
                for index, item in enumerate(layout.slices, start=1)
            ],
        },
        "encoding": {
            "preserve_timing": preserve_timing,
            "fps": actual_timing,
            "colors": colors,
            "loop": 0,
            "output_frame_count": output_report.frames,
            "output_duration_ms": output_report.duration_ms,
            "actual_average_fps": _actual_average_fps(output_report),
            "attempts": attempts,
        },
        "files": {
            "standard": [item.to_dict(relative_to=staging) for item in standard_reports],
            "steam": [item.to_dict(relative_to=staging) for item in steam_reports],
        },
        "status": status,
        "warnings": list(dict.fromkeys(warnings)),
    }


def _steam_manifest_report(path: Path, standard: GifInspection) -> GifInspection:
    return GifInspection(
        path=path,
        width=standard.width,
        height=standard.height,
        frames=standard.frames,
        durations_ms=standard.durations_ms,
        loop=standard.loop,
        bytes=path.stat().st_size,
        sha256=sha256_file(path),
        tail_hex="21",
        status=standard.status,
    )


def _validate_attempt(
    reports: tuple[GifInspection, ...],
    layout: LayoutPreset,
    *,
    expected_durations: tuple[int, ...] | None = None,
) -> list[str]:
    errors = validate_synchronized(reports)
    expected_widths = [item.width for item in layout.slices]
    actual_widths = [item.width for item in reports]
    if actual_widths != expected_widths:
        errors.append(
            f"encoded widths {actual_widths} do not match {layout.name}: {expected_widths}"
        )
    if any(item.loop != 0 for item in reports):
        errors.append("all standard GIFs must loop forever (loop=0)")
    if expected_durations is not None and any(
        item.durations_ms != expected_durations for item in reports
    ):
        errors.append("encoded GIF timing does not match the source GIF timing")
    if any(item.status == NOT_READY for item in reports):
        # The candidate selection may still reject this attempt and try another;
        # width/timing failures are fatal, size is handled by the caller.
        pass
    return errors


def _resolve_preserve_timing(source: Path, config: BuildConfig) -> bool:
    if config.preserve_timing is not None:
        return config.preserve_timing
    return source.suffix.lower() == ".gif"


def _capture_input_snapshot(source: Path) -> _InputSnapshot:
    before = source.stat()
    digest = sha256_file(source)
    after = source.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValidationError("Input changed while its initial hash was being calculated")
    return _InputSnapshot(
        bytes=after.st_size,
        modified_ns=after.st_mtime_ns,
        sha256=digest,
    )


def _assert_input_unchanged(
    source: Path, snapshot: _InputSnapshot, *, verify_hash: bool = False
) -> None:
    try:
        stat = source.stat()
    except OSError as exc:
        raise ValidationError(f"Input became unavailable during the build: {exc}") from exc
    if (stat.st_size, stat.st_mtime_ns) != (snapshot.bytes, snapshot.modified_ns):
        raise ValidationError("Input changed during the build; no output was published")
    if verify_hash and sha256_file(source) != snapshot.sha256:
        raise ValidationError("Input content changed during the build; no output was published")


def _validate_duration_drift(
    info: MediaInfo, report: GifInspection, actual_timing: int | str
) -> None:
    if actual_timing == "source" or info.duration_seconds is None:
        return
    output_duration = report.duration_ms
    if output_duration is None:
        raise ValidationError("Unable to determine output GIF duration")
    nominal_fps = int(actual_timing)
    allowed_drift_ms = 1_000 / nominal_fps + 10
    drift_ms = abs(output_duration - info.duration_seconds * 1_000)
    if drift_ms > allowed_drift_ms + 0.001:
        raise ValidationError(
            f"Output duration drifted by {drift_ms:.1f}ms; allowed drift is "
            f"{allowed_drift_ms:.1f}ms at {nominal_fps} FPS"
        )


def _actual_average_fps(report: GifInspection) -> float | None:
    if report.frames is None or not report.duration_ms:
        return None
    return round(report.frames * 1_000 / report.duration_ms, 6)


def _color_candidates(optimize: bool) -> tuple[int, ...]:
    return _COLOR_LADDER if optimize else (_COLOR_LADDER[0],)


def _fps_candidates(base_fps: int | None, aggressive: bool) -> tuple[int | None, ...]:
    values: list[int | None] = [base_fps]
    if aggressive:
        for fps in _AGGRESSIVE_FPS_LADDER:
            if base_fps is None or fps < base_fps:
                values.append(fps)
    return tuple(dict.fromkeys(values))


def _validate_input(source: Path) -> None:
    if not source.is_file():
        raise FileNotFoundError(f"Input file does not exist: {source}")
    if source.suffix.lower() not in {".gif", ".mp4"}:
        raise ConfigurationError("Input must be an MP4 or GIF file")


def _resolve_output(source: Path, output_dir: str | Path | None) -> Path:
    if output_dir is None:
        return (source.parent / f"{source.stem}_steam").resolve()
    return Path(output_dir).expanduser().resolve()


def _validate_output_target(
    source: Path, target: Path, *, force: bool
) -> _OutputIdentity | None:
    try:
        source.relative_to(target)
    except ValueError:
        pass
    else:
        raise ConfigurationError("Output directory must not contain the input file")
    if target.exists() and not target.is_dir():
        raise OutputExistsError(f"Output target exists and is not a directory: {target}")
    if target.exists() and not force:
        raise OutputExistsError(
            f"Output bundle already exists: {target}; use --force to replace it"
        )
    if target.exists() and force and not _is_owned_bundle_or_empty(target):
        raise ConfigurationError(
            "Refusing to replace a directory that is not an empty directory or a "
            "SteamProfileWorkshop bundle with a valid manifest"
        )
    return _capture_output_identity(target) if target.exists() else None


def _publish_atomic(
    staging: Path,
    target: Path,
    *,
    force: bool,
    expected_identity: _OutputIdentity | None,
) -> None:
    if not target.exists():
        os.replace(staging, target)
        return
    if not force:
        raise OutputExistsError(f"Output bundle already exists: {target}")
    if not _is_owned_bundle_or_empty(target):
        raise ConfigurationError(
            "Output target changed during the build and is no longer safe to replace"
        )
    current_identity = _capture_output_identity(target)
    if expected_identity is None or current_identity != expected_identity:
        raise OutputExistsError("Output target appeared or changed during the build")

    backup = target.parent / f".{target.name}.backup-{uuid4().hex}"
    os.replace(target, backup)
    try:
        os.replace(staging, target)
    except BaseException:
        os.replace(backup, target)
        raise
    else:
        try:
            shutil.rmtree(backup)
        except OSError as exc:
            logger.warning(
                "Published the new bundle, but could not remove backup %s: %s",
                backup,
                exc,
            )


def _discard_candidate(candidate: _Candidate) -> None:
    shutil.rmtree(candidate.attempt.files[0].parent)


def _capture_output_identity(target: Path) -> _OutputIdentity:
    stat = target.stat()
    manifest_path = target / "manifest.json"
    manifest_sha256 = sha256_file(manifest_path) if manifest_path.is_file() else None
    return _OutputIdentity(
        device=stat.st_dev,
        inode=stat.st_ino,
        modified_ns=stat.st_mtime_ns,
        manifest_sha256=manifest_sha256,
    )


def _is_owned_bundle_or_empty(target: Path) -> bool:
    try:
        children = tuple(target.iterdir())
        if not children:
            return True
        if any(
            child.name not in {"standard", "steam", "manifest.json", "work"}
            for child in children
        ):
            return False
        manifest = read_manifest(target / "manifest.json")
    except (OSError, TypeError, ValueError):
        return False
    tool = manifest.get("tool")
    if not isinstance(tool, dict) or tool.get("name") != "steam-profile-workshop":
        return False
    return inspect_output(target).status != NOT_READY


__all__ = ["BuildResult", "build_media"]
