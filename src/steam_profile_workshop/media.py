"""Bounded-memory FFmpeg media probing and five-slice GIF encoding."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageSequence, UnidentifiedImageError

from .config import BuildConfig
from .errors import MediaProcessingError
from .layouts import LayoutPreset

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MediaInfo:
    """Metadata needed for manifests and normalization decisions."""

    width: int
    height: int
    duration_seconds: float | None
    fps: float | None
    codec: str | None
    audio_codec: str | None
    frame_count: int | None
    frame_durations_ms: tuple[int, ...] | None


@dataclass(frozen=True, slots=True)
class EncodeAttempt:
    """Description of one shared five-file encoding attempt."""

    colors: int
    fps: int | None
    files: tuple[Path, ...]


def ffmpeg_executable() -> Path:
    """Return the FFmpeg binary bundled by :mod:`imageio_ffmpeg`."""

    try:
        executable = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:  # pragma: no cover - package-specific failure
        raise MediaProcessingError(f"Unable to locate FFmpeg: {exc}") from exc
    if not executable.is_file():
        raise MediaProcessingError(f"FFmpeg executable does not exist: {executable}")
    return executable


@lru_cache(maxsize=1)
def ensure_ffmpeg_capabilities() -> None:
    """Fail early when the bundled FFmpeg lacks filters required by the build."""

    executable = ffmpeg_executable()
    completed = _run([str(executable), "-hide_banner", "-filters"], check=False)
    if completed.returncode != 0:
        raise MediaProcessingError("Unable to query FFmpeg filter capabilities")
    missing = [
        name
        for name in ("palettegen", "paletteuse", "scale", "crop", "split")
        if name not in completed.stdout
    ]
    if missing:
        raise MediaProcessingError(
            "FFmpeg is missing required filters: " + ", ".join(missing)
        )


def probe_media(path: Path) -> MediaInfo:
    """Probe an MP4 or GIF without decoding it into a Python frame list."""

    if path.suffix.lower() == ".gif":
        return _probe_gif(path)

    reader = None
    try:
        reader = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24")
        metadata = next(reader)
    except Exception as exc:
        raise MediaProcessingError(f"Unable to decode input metadata: {path}: {exc}") from exc
    finally:
        if reader is not None:
            reader.close()

    size = metadata.get("source_size") or metadata.get("size")
    if not size or len(size) != 2 or int(size[0]) <= 0 or int(size[1]) <= 0:
        raise MediaProcessingError(f"Input has invalid dimensions: {path}")
    duration = metadata.get("duration")
    fps = metadata.get("fps")
    return MediaInfo(
        width=int(size[0]),
        height=int(size[1]),
        duration_seconds=float(duration) if duration is not None else None,
        fps=float(fps) if fps is not None else None,
        codec=_clean_optional(metadata.get("codec")),
        audio_codec=_clean_optional(metadata.get("audio_codec")),
        frame_count=None,
        frame_durations_ms=None,
    )


def encode_five_gifs(
    input_path: Path,
    attempt_dir: Path,
    layout: LayoutPreset,
    config: BuildConfig,
    *,
    colors: int,
    fps: int | None,
) -> EncodeAttempt:
    """Encode five synchronized standard GIFs using one shared palette.

    FFmpeg reads the source once to calculate the palette and once to encode all
    five outputs. No decoded frame list or full-size intermediate GIF is stored.
    """

    if colors < 2 or colors > 256:
        raise ValueError("colors must be between 2 and 256")
    ensure_ffmpeg_capabilities()
    attempt_dir.mkdir(parents=True, exist_ok=False)
    palette_path = attempt_dir / "palette.png"
    normalized = normalization_filter(layout.canvas_width, config, fps=fps)
    executable = str(ffmpeg_executable())

    palette_filter = (
        f"{normalized},palettegen=max_colors={colors}:"
        "reserve_transparent=1:stats_mode=diff"
    )
    _run_checked(
        [
            executable,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            *_input_arguments(input_path),
            "-an",
            "-vf",
            palette_filter,
            "-frames:v",
            "1",
            "-update",
            "1",
            str(palette_path),
        ],
        stage="palette generation",
    )

    outputs = tuple(attempt_dir / f"{index:02d}.gif" for index in range(1, 6))
    split_labels = "".join(f"[slice{index}]" for index in range(5))
    filters = [
        f"[0:v]{normalized}[normalized]",
        "[normalized][1:v]paletteuse=dither=sierra2_4a:diff_mode=rectangle[paletted]",
        f"[paletted]split=5{split_labels}",
    ]
    for index, slice_spec in enumerate(layout.slices):
        filters.append(
            f"[slice{index}]crop=w={slice_spec.width}:h=ih:x={slice_spec.x}:y=0[out{index}]"
        )

    command: list[str] = [
        executable,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *_input_arguments(input_path),
        "-i",
        str(palette_path),
        "-filter_complex",
        ";".join(filters),
        "-an",
    ]
    for index, output in enumerate(outputs):
        command.extend(
            [
                "-map",
                f"[out{index}]",
                "-loop",
                "0",
                "-fps_mode",
                "passthrough",
                "-enc_time_base",
                "1:100",
                "-gifflags",
                "+transdiff",
                str(output),
            ]
        )
    _run_checked(command, stage="five-slice GIF encoding")
    if not all(path.is_file() for path in outputs):
        raise MediaProcessingError("FFmpeg completed without producing all five GIFs")
    return EncodeAttempt(colors=colors, fps=fps, files=outputs)


def normalization_filter(canvas_width: int, config: BuildConfig, *, fps: int | None) -> str:
    """Build an FFmpeg filter chain for timing and canvas normalization."""

    filters: list[str] = []
    if fps is not None:
        filters.append(f"fps=fps={fps}")

    if config.height is None:
        filters.append(f"scale=w={canvas_width}:h=-1:flags=lanczos")
    elif config.fit == "stretch":
        filters.append(f"scale=w={canvas_width}:h={config.height}:flags=lanczos")
    elif config.fit == "contain":
        filters.extend(
            [
                (
                    f"scale=w={canvas_width}:h={config.height}:"
                    "force_original_aspect_ratio=decrease:flags=lanczos"
                ),
                (
                    f"pad=w={canvas_width}:h={config.height}:"
                    "x=(ow-iw)/2:y=(oh-ih)/2:color=0x00000000"
                ),
            ]
        )
    elif config.fit == "cover":
        filters.extend(
            [
                (
                    f"scale=w={canvas_width}:h={config.height}:"
                    "force_original_aspect_ratio=increase:flags=lanczos"
                ),
                (
                    f"crop=w={canvas_width}:h={config.height}:"
                    "x=(iw-ow)/2:y=(ih-oh)/2"
                ),
            ]
        )
    else:  # BuildConfig validates this; retained for defensive direct calls.
        raise ValueError(f"Unsupported fit mode: {config.fit}")
    filters.extend(("setsar=1", "format=rgba"))
    return ",".join(filters)


def _run_checked(command: Sequence[str], *, stage: str) -> subprocess.CompletedProcess[str]:
    logger.debug("Running FFmpeg stage %s", stage)
    completed = _run(command, check=False)
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        if len(detail) > 4_000:
            detail = detail[-4_000:]
        raise MediaProcessingError(f"FFmpeg {stage} failed: {detail or 'unknown error'}")
    return completed


def _run(
    command: Sequence[str], *, check: bool = False
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        list(command),
        check=check,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _clean_optional(value: object) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip().rstrip(",")
    return cleaned or None


def _probe_gif(path: Path) -> MediaInfo:
    try:
        with Image.open(path) as image:
            width, height = image.size
            durations = tuple(
                int(frame.info.get("duration", 100))
                for frame in ImageSequence.Iterator(image)
            )
    except (OSError, TypeError, UnidentifiedImageError, ValueError) as exc:
        raise MediaProcessingError(f"Unable to decode GIF metadata: {path}: {exc}") from exc
    if width <= 0 or height <= 0 or not durations:
        raise MediaProcessingError(f"Input GIF has invalid dimensions or no frames: {path}")
    duration_seconds = sum(durations) / 1_000
    fps = len(durations) / duration_seconds if duration_seconds > 0 else None
    return MediaInfo(
        width=width,
        height=height,
        duration_seconds=duration_seconds,
        fps=fps,
        codec="gif",
        audio_codec=None,
        frame_count=len(durations),
        frame_durations_ms=durations,
    )


def _input_arguments(path: Path) -> list[str]:
    # FFmpeg otherwise treats one-centisecond GIF delays as invalid and silently
    # replaces them with 100ms, which violates preserve-timing semantics.
    if path.suffix.lower() == ".gif":
        return ["-min_delay", "0", "-i", str(path)]
    return ["-i", str(path)]
