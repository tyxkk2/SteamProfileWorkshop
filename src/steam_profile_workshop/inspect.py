"""Validation and human-readable inspection for generated GIF bundles."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageSequence, UnidentifiedImageError

from .config import DEFAULT_TARGET_BYTES, STEAM_MAX_BYTES, BuildConfig
from .gif_variants import GIF_TRAILER, STEAM_TRAILER, gif_trailer, validate_gif_pair
from .layouts import get_layout
from .manifest import MANIFEST_SCHEMA_VERSION, sha256_file

READY = "READY"
READY_WITH_WARNING = "READY WITH WARNING"
NOT_READY = "NOT READY"


@dataclass(frozen=True, slots=True)
class GifInspection:
    """Metadata and validation status for one GIF file."""

    path: Path
    width: int | None
    height: int | None
    frames: int | None
    durations_ms: tuple[int, ...]
    loop: int | None
    bytes: int
    sha256: str
    tail_hex: str
    status: str

    @property
    def duration_ms(self) -> int | None:
        return sum(self.durations_ms) if self.durations_ms else None

    def to_dict(self, *, relative_to: Path | None = None) -> dict[str, Any]:
        payload = asdict(self)
        path = self.path
        if relative_to is not None:
            try:
                path = path.relative_to(relative_to)
            except ValueError:
                pass
        payload["path"] = str(path)
        payload["durations_ms"] = list(self.durations_ms)
        payload["duration_ms"] = self.duration_ms
        return payload


@dataclass(frozen=True, slots=True)
class InspectionReport:
    """Aggregate validation report for a standard/Steam output bundle."""

    output_dir: Path
    status: str
    files: tuple[GifInspection, ...]
    warnings: tuple[str, ...]
    errors: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "output_dir": str(self.output_dir),
            "status": self.status,
            "files": [item.to_dict(relative_to=self.output_dir) for item in self.files],
            "warnings": list(self.warnings),
            "errors": list(self.errors),
        }

    def render(self) -> str:
        """Return a compact terminal table without third-party dependencies."""

        lines = ["FILE  SIZE  FRAMES  BYTES  TAIL  STATUS"]
        for item in self.files:
            dimensions = (
                f"{item.width}x{item.height}"
                if item.width is not None and item.height is not None
                else "-"
            )
            frames = str(item.frames) if item.frames is not None else "-"
            try:
                label = str(item.path.relative_to(self.output_dir))
            except ValueError:
                label = str(item.path)
            lines.append(
                f"{label}  {dimensions}  {frames}  {item.bytes}  "
                f"{item.tail_hex}  {item.status}"
            )
        lines.extend(f"WARNING: {message}" for message in self.warnings)
        lines.extend(f"ERROR: {message}" for message in self.errors)
        lines.append(f"Overall: {self.status}")
        return "\n".join(lines)


def classify_size(size: int, target_bytes: int, max_bytes: int) -> str:
    """Classify an exact byte size using the current conservative thresholds."""

    if size >= max_bytes:
        return NOT_READY
    if size > target_bytes:
        return READY_WITH_WARNING
    return READY


def inspect_standard_gif(
    path: str | Path,
    *,
    target_bytes: int = DEFAULT_TARGET_BYTES,
    max_bytes: int = STEAM_MAX_BYTES,
) -> GifInspection:
    """Fully decode and inspect a standards-compliant GIF."""

    gif_path = Path(path)
    size = gif_path.stat().st_size
    try:
        if gif_trailer(gif_path) != GIF_TRAILER:
            raise ValueError("standard GIF must end in 0x3B")
        durations: list[int] = []
        with Image.open(gif_path) as image:
            if image.format != "GIF":
                raise ValueError("file is not a GIF")
            width, height = image.size
            loop_value = image.info.get("loop")
            loop = int(loop_value) if loop_value is not None else None
            for frame in ImageSequence.Iterator(image):
                frame.convert("RGBA").load()
                durations.append(int(frame.info.get("duration", 100)))
        if not durations:
            raise ValueError("GIF has no decodable frames")
    except (OSError, TypeError, UnidentifiedImageError, ValueError) as exc:
        raise ValueError(f"Invalid standard GIF {gif_path}: {exc}") from exc

    return GifInspection(
        path=gif_path,
        width=width,
        height=height,
        frames=len(durations),
        durations_ms=tuple(durations),
        loop=loop,
        bytes=size,
        sha256=sha256_file(gif_path),
        tail_hex="3B",
        status=classify_size(size, target_bytes, max_bytes),
    )


def inspect_steam_gif(
    path: str | Path,
    *,
    target_bytes: int = DEFAULT_TARGET_BYTES,
    max_bytes: int = STEAM_MAX_BYTES,
) -> GifInspection:
    """Inspect a deliberately non-standard Steam copy without decoding it."""

    gif_path = Path(path)
    if gif_trailer(gif_path) != STEAM_TRAILER:
        raise ValueError(f"Steam GIF must end in 0x21: {gif_path}")
    size = gif_path.stat().st_size
    width: int | None = None
    height: int | None = None
    frames: int | None = None
    durations: tuple[int, ...] = ()
    loop: int | None = None
    if size < STEAM_MAX_BYTES * 2:
        try:
            payload = gif_path.read_bytes()
            with Image.open(BytesIO(payload[:-1] + GIF_TRAILER)) as image:
                width, height = image.size
                loop_value = image.info.get("loop")
                loop = int(loop_value) if loop_value is not None else None
                decoded_durations: list[int] = []
                for frame in ImageSequence.Iterator(image):
                    frame.convert("RGBA").load()
                    decoded_durations.append(int(frame.info.get("duration", 100)))
            if not decoded_durations:
                raise ValueError("GIF has no decodable frames")
            durations = tuple(decoded_durations)
            frames = len(durations)
        except (OSError, TypeError, UnidentifiedImageError, ValueError) as exc:
            raise ValueError(f"Invalid Steam GIF payload {gif_path}: {exc}") from exc
    return GifInspection(
        path=gif_path,
        width=width,
        height=height,
        frames=frames,
        durations_ms=durations,
        loop=loop,
        bytes=size,
        sha256=sha256_file(gif_path),
        tail_hex="21",
        status=classify_size(size, target_bytes, max_bytes),
    )


def validate_synchronized(reports: Iterable[GifInspection]) -> list[str]:
    """Return errors when five standard slices do not share timing metadata."""

    items = list(reports)
    if len(items) != 5:
        return [f"expected exactly five standard GIFs, found {len(items)}"]
    reference = items[0]
    errors: list[str] = []
    for item in items[1:]:
        if item.height != reference.height:
            errors.append("standard GIF heights are not identical")
            break
    for attribute, description in (
        ("frames", "frame counts"),
        ("durations_ms", "per-frame durations"),
        ("loop", "loop settings"),
    ):
        if any(getattr(item, attribute) != getattr(reference, attribute) for item in items[1:]):
            errors.append(f"standard GIF {description} are not identical")
    return errors


def inspect_output(path: str | Path) -> InspectionReport:
    """Inspect a generated bundle, including cross-file byte invariants."""

    root = Path(path)
    errors: list[str] = []
    warnings: list[str] = []
    reports: list[GifInspection] = []
    if not root.is_dir():
        return InspectionReport(root, NOT_READY, (), (), (f"not a directory: {root}",))

    manifest_path = root / "manifest.json"
    manifest = _read_optional_manifest(manifest_path, errors)
    has_manifest = manifest_path.exists()
    if has_manifest:
        _validate_manifest_header(manifest, errors)
        _validate_manifest_input(manifest, errors)
    manifest_config = _manifest_config(manifest, errors, required=has_manifest)
    if has_manifest:
        _validate_manifest_config(manifest_config, errors)
    target_bytes = _manifest_positive_int(
        manifest_config, "target_bytes", DEFAULT_TARGET_BYTES, errors
    )
    max_bytes = _manifest_positive_int(
        manifest_config, "max_bytes", STEAM_MAX_BYTES, errors
    )
    if max_bytes > STEAM_MAX_BYTES:
        errors.append(
            f"manifest max_bytes exceeds the supported Steam ceiling of {STEAM_MAX_BYTES}"
        )
        max_bytes = STEAM_MAX_BYTES
    if target_bytes >= max_bytes:
        errors.append("manifest target_bytes must be less than max_bytes")
        target_bytes, max_bytes = DEFAULT_TARGET_BYTES, STEAM_MAX_BYTES
    warnings.extend(_manifest_warnings(manifest, errors))

    standard_paths = sorted((root / "standard").glob("*.gif"))
    steam_paths = sorted((root / "steam").glob("*.gif"))
    _validate_variant_directory(root / "standard", errors)
    _validate_variant_directory(root / "steam", errors)
    if not standard_paths and not steam_paths:
        errors.append("bundle contains neither standard nor Steam GIFs")
    elif not has_manifest:
        warnings.append(
            "Bundle has no manifest; layout, build settings, and recorded hashes cannot be verified."
        )
    variant = manifest_config.get("variant")
    if variant not in {None, "standard", "steam", "both"}:
        errors.append(f"manifest has an invalid variant: {variant!r}")
        variant = None
    expects_standard = variant in {"standard", "both"} if variant else bool(standard_paths)
    expects_steam = variant in {"steam", "both"} if variant else bool(steam_paths)
    if (expects_standard or standard_paths) and len(standard_paths) != 5:
        errors.append(f"expected five standard GIFs, found {len(standard_paths)}")
    if (expects_steam or steam_paths) and len(steam_paths) != 5:
        errors.append(f"expected five Steam GIFs, found {len(steam_paths)}")
    if variant and not expects_standard and standard_paths:
        errors.append("bundle contains standard GIFs excluded by its manifest variant")
    if variant and not expects_steam and steam_paths:
        errors.append("bundle contains Steam GIFs excluded by its manifest variant")
    expected_names = {f"{index:02d}.gif" for index in range(1, 6)}
    if standard_paths and {item.name for item in standard_paths} != expected_names:
        errors.append("standard GIF names must be 01.gif through 05.gif")
    if steam_paths and {item.name for item in steam_paths} != expected_names:
        errors.append("Steam GIF names must be 01.gif through 05.gif")

    standard_reports: list[GifInspection] = []
    for standard_path in standard_paths:
        try:
            report = inspect_standard_gif(
                standard_path,
                target_bytes=target_bytes,
                max_bytes=max_bytes,
            )
            standard_reports.append(report)
            reports.append(report)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))

    reports_by_standard_name = {item.path.name: item for item in standard_reports}
    steam_reports: list[GifInspection] = []
    for steam_path in steam_paths:
        try:
            report = inspect_steam_gif(
                steam_path,
                target_bytes=target_bytes,
                max_bytes=max_bytes,
            )
            standard_report = reports_by_standard_name.get(steam_path.name)
            if standard_report is not None:
                validate_gif_pair(standard_report.path, steam_path)
                report = GifInspection(
                    path=report.path,
                    width=standard_report.width,
                    height=standard_report.height,
                    frames=standard_report.frames,
                    durations_ms=standard_report.durations_ms,
                    loop=standard_report.loop,
                    bytes=report.bytes,
                    sha256=report.sha256,
                    tail_hex=report.tail_hex,
                    status=report.status,
                )
            steam_reports.append(report)
            reports.append(report)
        except (OSError, ValueError) as exc:
            errors.append(str(exc))

    errors.extend(validate_synchronized(standard_reports) if standard_paths else [])
    if standard_reports and any(item.loop != 0 for item in standard_reports):
        errors.append("all standard GIFs must loop forever (loop=0)")
    if steam_paths and not standard_paths:
        errors.extend(validate_synchronized(steam_reports))
        if steam_reports and any(item.loop != 0 for item in steam_reports):
            errors.append("all Steam GIFs must loop forever (loop=0)")
    _validate_layout_widths(manifest_config, standard_reports, errors)
    if has_manifest:
        _validate_manifest_layout(manifest, manifest_config, errors)
        _validate_manifest_encoding(manifest, reports, errors)
    _validate_manifest_files(root, manifest, reports, errors)
    for report in reports:
        if report.status == NOT_READY:
            errors.append(f"{report.path.name} is {report.bytes} bytes and reaches the hard limit")
        elif report.status == READY_WITH_WARNING:
            warnings.append(
                f"{report.path.name} is {report.bytes} bytes, above the {target_bytes}-byte target"
            )

    if errors:
        status = NOT_READY
    elif warnings:
        status = READY_WITH_WARNING
    else:
        status = READY
    recorded_status = manifest.get("status")
    if recorded_status is not None:
        if recorded_status not in {READY, READY_WITH_WARNING, NOT_READY}:
            errors.append(f"manifest has an invalid status: {recorded_status!r}")
            status = NOT_READY
        elif recorded_status != status:
            errors.append(
                f"manifest status {recorded_status!r} does not match computed status {status!r}"
            )
            status = NOT_READY
    return InspectionReport(
        output_dir=root,
        status=status,
        files=tuple(reports),
        warnings=tuple(dict.fromkeys(warnings)),
        errors=tuple(dict.fromkeys(errors)),
    )


def _validate_layout_widths(
    manifest_config: dict[str, Any],
    reports: list[GifInspection],
    errors: list[str],
) -> None:
    if not reports:
        return
    layout_name = manifest_config.get("layout")
    if not layout_name:
        return
    try:
        layout = get_layout(str(layout_name))
    except (TypeError, ValueError) as exc:
        errors.append(f"manifest has an invalid layout: {exc}")
        return
    expected = [item.width for item in layout.slices]
    actual = [item.width for item in reports]
    if actual != expected:
        errors.append(f"slice widths {actual} do not match layout {layout.name}: {expected}")


def _validate_manifest_files(
    root: Path,
    manifest: dict[str, Any],
    reports: list[GifInspection],
    errors: list[str],
) -> None:
    """Check that recorded paths, sizes and hashes still match the bundle."""

    file_groups = manifest.get("files")
    if not manifest:
        return
    if not isinstance(file_groups, dict):
        errors.append("manifest files must be an object")
        return
    actual: dict[str, GifInspection] = {}
    for report in reports:
        try:
            relative = report.path.relative_to(root).as_posix()
        except ValueError:
            continue
        actual[relative] = report
    for group_name in ("standard", "steam"):
        entries = file_groups.get(group_name, [])
        if not isinstance(entries, list):
            errors.append(f"manifest files.{group_name} must be a list")
            continue
        listed_paths: list[str] = []
        for entry in entries:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                errors.append(f"manifest files.{group_name} contains an invalid entry")
                continue
            relative = _normalize_manifest_path(entry["path"])
            listed_paths.append(relative)
            report = actual.get(relative)
            if report is None:
                errors.append(f"manifest references a missing file: {relative}")
                continue
            expected = report.to_dict(relative_to=root)
            expected["path"] = relative
            for key in (
                "width",
                "height",
                "frames",
                "durations_ms",
                "duration_ms",
                "loop",
                "bytes",
                "sha256",
                "status",
            ):
                if entry.get(key) != expected[key]:
                    label = "SHA-256" if key == "sha256" else key
                    errors.append(f"manifest {label} does not match: {relative}")
            if str(entry.get("tail_hex", "")).upper() != report.tail_hex:
                errors.append(f"manifest tail_hex does not match: {relative}")
        if len(listed_paths) != len(set(listed_paths)):
            errors.append(f"manifest files.{group_name} contains duplicate paths")
        actual_group = {
            relative
            for relative in actual
            if Path(relative).parts and Path(relative).parts[0] == group_name
        }
        listed_group = set(listed_paths)
        for relative in sorted(actual_group - listed_group):
            errors.append(f"manifest omits an existing file: {relative}")
        for relative in sorted(listed_group - actual_group):
            errors.append(f"manifest references a missing file: {relative}")


def _normalize_manifest_path(value: str) -> str:
    return value.replace("\\", "/").removeprefix("./")


def _validate_variant_directory(path: Path, errors: list[str]) -> None:
    if not path.exists():
        return
    if not path.is_dir():
        errors.append(f"expected a directory: {path.name}")
        return
    unexpected = [
        item.name
        for item in path.iterdir()
        if not item.is_file() or item.suffix.lower() != ".gif"
    ]
    if unexpected:
        errors.append(
            f"{path.name} contains unexpected entries: {', '.join(sorted(unexpected))}"
        )


def _read_optional_manifest(path: Path, errors: list[str]) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        with path.open("r", encoding="utf-8") as stream:
            payload = json.load(stream)
        if not isinstance(payload, dict):
            raise TypeError("manifest root is not an object")
        return payload
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        errors.append(f"unable to read manifest: {exc}")
        return {}


def _validate_manifest_header(manifest: dict[str, Any], errors: list[str]) -> None:
    required = {
        "schema_version",
        "tool",
        "input",
        "config",
        "layout",
        "encoding",
        "files",
        "status",
        "warnings",
    }
    missing = sorted(required - set(manifest))
    if missing:
        errors.append("manifest is missing required fields: " + ", ".join(missing))
    if manifest.get("schema_version") != MANIFEST_SCHEMA_VERSION:
        errors.append(
            f"manifest schema_version must be {MANIFEST_SCHEMA_VERSION}"
        )
    tool = manifest.get("tool")
    if not isinstance(tool, dict):
        errors.append("manifest tool must be an object")
    else:
        if tool.get("name") != "steam-profile-workshop":
            errors.append("manifest tool name is not steam-profile-workshop")
        for key in ("version", "rules_version"):
            if not isinstance(tool.get(key), str) or not tool[key].strip():
                errors.append(f"manifest tool.{key} must be a non-empty string")
    if not isinstance(manifest.get("input"), dict):
        errors.append("manifest input must be an object")


def _manifest_config(
    manifest: dict[str, Any], errors: list[str], *, required: bool = False
) -> dict[str, Any]:
    config = manifest.get("config", {})
    if not isinstance(config, dict):
        errors.append("manifest config must be an object")
        return {}
    if required and "config" not in manifest:
        errors.append("manifest config is required")
    return config


def _validate_manifest_input(manifest: dict[str, Any], errors: list[str]) -> None:
    input_data = manifest.get("input")
    if not isinstance(input_data, dict):
        return
    required = {
        "path",
        "bytes",
        "sha256",
        "width",
        "height",
        "duration_seconds",
        "fps",
        "codec",
        "audio_codec",
        "frame_count",
        "frame_durations_ms",
    }
    missing = sorted(required - set(input_data))
    if missing:
        errors.append("manifest input is missing fields: " + ", ".join(missing))
    if not isinstance(input_data.get("path"), str):
        errors.append("manifest input.path must be a string")
    byte_count = input_data.get("bytes")
    if isinstance(byte_count, bool) or not isinstance(byte_count, int) or byte_count < 0:
        errors.append("manifest input.bytes must be a non-negative integer")
    digest = input_data.get("sha256")
    if (
        not isinstance(digest, str)
        or len(digest) != 64
        or any(character not in "0123456789abcdef" for character in digest.lower())
    ):
        errors.append("manifest input.sha256 must be a 64-character hexadecimal digest")
    for key in ("width", "height"):
        value = input_data.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            errors.append(f"manifest input.{key} must be a positive integer")
    duration = input_data.get("duration_seconds")
    if duration is not None and (
        isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0
    ):
        errors.append("manifest input.duration_seconds must be non-negative or null")
    fps = input_data.get("fps")
    if fps is not None and (
        isinstance(fps, bool) or not isinstance(fps, (int, float)) or fps <= 0
    ):
        errors.append("manifest input.fps must be positive or null")
    if not isinstance(input_data.get("codec"), str):
        errors.append("manifest input.codec must be a string")
    frame_count = input_data.get("frame_count")
    durations = input_data.get("frame_durations_ms")
    if input_data.get("codec") == "gif":
        if isinstance(frame_count, bool) or not isinstance(frame_count, int) or frame_count <= 0:
            errors.append("manifest GIF input.frame_count must be a positive integer")
        if not isinstance(durations, list) or any(
            isinstance(value, bool) or not isinstance(value, int) or value < 0
            for value in durations or ()
        ):
            errors.append("manifest GIF input.frame_durations_ms must be an integer list")
        elif isinstance(frame_count, int) and len(durations) != frame_count:
            errors.append("manifest GIF frame count and duration list length differ")
        elif isinstance(duration, (int, float)) and abs(sum(durations) / 1_000 - duration) > 0.001:
            errors.append("manifest GIF duration does not match its frame durations")
    elif frame_count is not None or durations is not None:
        errors.append("manifest non-GIF frame metadata must be null")


def _validate_manifest_config(config: dict[str, Any], errors: list[str]) -> None:
    expected_keys = set(BuildConfig().to_dict())
    missing = sorted(expected_keys - set(config))
    unknown = sorted(set(config) - expected_keys)
    if missing:
        errors.append("manifest config is missing fields: " + ", ".join(missing))
    if unknown:
        errors.append("manifest config has unknown fields: " + ", ".join(unknown))
    try:
        BuildConfig.from_mapping(config)
    except (TypeError, ValueError) as exc:
        errors.append(f"manifest config is invalid: {exc}")


def _validate_manifest_layout(
    manifest: dict[str, Any], config: dict[str, Any], errors: list[str]
) -> None:
    layout_data = manifest.get("layout")
    if not isinstance(layout_data, dict):
        errors.append("manifest layout must be an object")
        return
    layout_name = config.get("layout")
    try:
        preset = get_layout(str(layout_name))
    except (TypeError, ValueError) as exc:
        errors.append(f"manifest layout cannot be resolved: {exc}")
        return
    expected_slices = [
        {"index": index, "x": item.x, "width": item.width}
        for index, item in enumerate(preset.slices, start=1)
    ]
    expected = {
        "name": preset.name,
        "canvas_width": preset.canvas_width,
        "experimental": preset.experimental,
        "slices": expected_slices,
    }
    for key, value in expected.items():
        if layout_data.get(key) != value:
            errors.append(f"manifest layout.{key} does not match config layout")


def _validate_manifest_encoding(
    manifest: dict[str, Any], reports: list[GifInspection], errors: list[str]
) -> None:
    encoding = manifest.get("encoding")
    if not isinstance(encoding, dict):
        errors.append("manifest encoding must be an object")
        return
    if encoding.get("loop") != 0:
        errors.append("manifest encoding.loop must be 0")
    if reports and any(item.loop != encoding.get("loop") for item in reports):
        errors.append("manifest encoding.loop does not match output files")
    if reports:
        reference = reports[0]
        if encoding.get("output_frame_count") != reference.frames:
            errors.append("manifest encoding.output_frame_count does not match output files")
        if encoding.get("output_duration_ms") != reference.duration_ms:
            errors.append("manifest encoding.output_duration_ms does not match output files")
        actual_average_fps = (
            round(reference.frames * 1_000 / reference.duration_ms, 6)
            if reference.frames is not None and reference.duration_ms
            else None
        )
        if encoding.get("actual_average_fps") != actual_average_fps:
            errors.append("manifest encoding.actual_average_fps does not match output files")
    colors = encoding.get("colors")
    if isinstance(colors, bool) or not isinstance(colors, int) or not 2 <= colors <= 256:
        errors.append("manifest encoding.colors must be between 2 and 256")
    preserve_timing = encoding.get("preserve_timing")
    if not isinstance(preserve_timing, bool):
        errors.append("manifest encoding.preserve_timing must be a boolean")
    fps = encoding.get("fps")
    if preserve_timing:
        if fps != "source":
            errors.append("manifest encoding.fps must be 'source' when timing is preserved")
        input_data = manifest.get("input")
        if isinstance(input_data, dict):
            source_durations = input_data.get("frame_durations_ms")
            if source_durations is not None and any(
                list(item.durations_ms) != source_durations for item in reports
            ):
                errors.append("manifest source timing does not match output files")
    elif isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 100:
        errors.append("manifest encoding.fps must be an integer from 1 to 100")
    if not isinstance(encoding.get("attempts"), list):
        errors.append("manifest encoding.attempts must be a list")


def _manifest_positive_int(
    config: dict[str, Any], key: str, default: int, errors: list[str]
) -> int:
    value = config.get(key, default)
    if isinstance(value, bool):
        errors.append(f"manifest {key} must be a positive integer")
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        errors.append(f"manifest {key} must be a positive integer")
        return default
    if parsed <= 0:
        errors.append(f"manifest {key} must be a positive integer")
        return default
    return parsed


def _manifest_warnings(manifest: dict[str, Any], errors: list[str]) -> list[str]:
    values = manifest.get("warnings", [])
    if not isinstance(values, list):
        errors.append("manifest warnings must be a list")
        return []
    warnings: list[str] = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            errors.append("manifest warnings must contain non-empty strings")
            continue
        warnings.append(value)
    return warnings


__all__ = [
    "NOT_READY",
    "READY",
    "READY_WITH_WARNING",
    "GifInspection",
    "InspectionReport",
    "classify_size",
    "inspect_output",
    "inspect_standard_gif",
    "inspect_steam_gif",
    "validate_synchronized",
]
