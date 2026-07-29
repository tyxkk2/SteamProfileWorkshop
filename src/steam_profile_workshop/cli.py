"""Command-line interface for Steam Profile Workshop."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .build import BuildResult, build_media
from .config import DEFAULT_TARGET_BYTES, STEAM_MAX_BYTES, BuildConfig
from .errors import ConfigurationError, OutputExistsError, SteamProfileWorkshopError
from .inspect import inspect_output
from .layouts import LayoutPreset, list_layouts

LOGGER = logging.getLogger("steam_profile_workshop")
READY_STATUSES = frozenset({"READY", "READY WITH WARNING", "OK", "SUCCESS"})


class CliUsageError(ValueError):
    """A cross-argument error that should use the CLI usage exit code."""


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a positive integer") from exc
    if parsed <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return parsed


def _height(value: str) -> int | None:
    if value.strip().lower() == "auto":
        return None
    return _positive_int(value)


def _gif_fps(value: str) -> int:
    parsed = _positive_int(value)
    if parsed > 100:
        raise argparse.ArgumentTypeError("must not exceed 100 for GIF output")
    return parsed


def _existing_input(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"input file does not exist: {value}")
    if path.suffix.lower() not in {".gif", ".mp4"}:
        raise argparse.ArgumentTypeError("input must be an MP4 or GIF file")
    return path


def create_parser() -> argparse.ArgumentParser:
    """Create the public argument parser without reading process globals."""

    parser = argparse.ArgumentParser(
        prog="spw",
        description="Build and inspect five-tile Steam Workshop showcase GIF packs.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=_version_text(),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build_parser = subparsers.add_parser(
        "build",
        help="build five synchronized GIF tiles from an MP4 or GIF",
    )
    build_parser.add_argument("input", type=_existing_input, metavar="INPUT")
    build_parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=None,
        metavar="DIR",
        help="bundle directory (default: <input-stem>_steam beside the input)",
    )
    build_parser.add_argument(
        "--layout",
        "--preset",
        dest="layout",
        choices=tuple(layout.name for layout in list_layouts()),
        default="community-150",
        help="crop layout (default: community-150)",
    )
    build_parser.add_argument(
        "--fps",
        type=_gif_fps,
        default=15,
        help="normalized video frame rate (default: 15)",
    )
    build_parser.add_argument(
        "--height",
        type=_height,
        default=None,
        metavar="auto|PIXELS",
        help="output height; auto preserves the source aspect ratio (default: auto)",
    )
    build_parser.add_argument(
        "--fit",
        choices=("contain", "cover", "stretch"),
        default="contain",
        help="fit behavior when --height is fixed (default: contain)",
    )
    build_parser.add_argument(
        "--variant",
        choices=("both", "standard", "steam"),
        default="both",
        help="write standard GIFs, Steam-patched copies, or both (default: both)",
    )
    build_parser.add_argument(
        "--preserve-timing",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="preserve source frame timing; auto preserves GIF timing by default",
    )
    build_parser.add_argument(
        "--target-bytes",
        type=_positive_int,
        default=DEFAULT_TARGET_BYTES,
        metavar="BYTES",
        help="preferred per-file size ceiling (default: 4950000)",
    )
    build_parser.add_argument(
        "--max-bytes",
        type=_positive_int,
        default=STEAM_MAX_BYTES,
        metavar="BYTES",
        help="exclusive hard limit; it may be lowered but not raised (default: 5242880)",
    )
    build_parser.add_argument(
        "--aggressive",
        action="store_true",
        help="allow stronger shared palette/FPS reductions when optimizing",
    )
    build_parser.add_argument(
        "--no-optimize",
        dest="optimize",
        action="store_false",
        default=True,
        help="encode once without trying smaller shared settings",
    )
    build_parser.add_argument(
        "--force",
        "--overwrite",
        dest="force",
        action="store_true",
        help="replace the exact output bundle if it already exists",
    )
    build_parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="retain temporary encoding attempts for troubleshooting",
    )
    build_parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="show diagnostic logging (repeat for more detail)",
    )
    build_parser.set_defaults(handler=_run_build)

    inspect_parser = subparsers.add_parser(
        "inspect",
        help="validate an existing output bundle",
    )
    inspect_parser.add_argument("path", type=Path, metavar="PATH")
    inspect_parser.add_argument(
        "--json",
        action="store_true",
        help="print the complete machine-readable report",
    )
    inspect_parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="show diagnostic logging",
    )
    inspect_parser.set_defaults(handler=_run_inspect)

    layouts_parser = subparsers.add_parser(
        "layouts",
        help="list built-in five-tile crop layouts",
    )
    layouts_parser.add_argument(
        "--json",
        action="store_true",
        help="print layout geometry as JSON",
    )
    layouts_parser.set_defaults(handler=_run_layouts, verbose=0)
    return parser


def _run_build(args: argparse.Namespace) -> int:
    if args.target_bytes >= args.max_bytes:
        raise CliUsageError("--target-bytes must be less than --max-bytes")
    if args.max_bytes > STEAM_MAX_BYTES:
        raise CliUsageError(
            f"--max-bytes cannot exceed the supported Steam ceiling of {STEAM_MAX_BYTES}"
        )
    if args.aggressive and not args.optimize:
        raise CliUsageError("--aggressive cannot be combined with --no-optimize")

    config = BuildConfig(
        layout=args.layout,
        fps=args.fps,
        height=args.height,
        fit=args.fit,
        variant=args.variant,
        preserve_timing=args.preserve_timing,
        target_bytes=args.target_bytes,
        max_bytes=args.max_bytes,
        aggressive=args.aggressive,
        optimize=args.optimize,
        force=args.force,
        keep_temp=args.keep_temp,
    )
    result = build_media(args.input, args.output_dir, config)
    _print_build_result(result)

    report = inspect_output(result.output_dir)
    print(report.render())
    if result.manifest_path:
        print(f"Manifest: {result.manifest_path}")
    return 0 if _status_is_ready(result.status) and _status_is_ready(report.status) else 1


def _run_inspect(args: argparse.Namespace) -> int:
    report = inspect_output(args.path.expanduser())
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(report.render())
    return 0 if _status_is_ready(report.status) else 1


def _run_layouts(args: argparse.Namespace) -> int:
    layouts = list_layouts()
    if args.json:
        payload = [_layout_dict(layout) for layout in layouts]
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    print("NAME           CANVAS  SLICES                     NOTES")
    for layout in layouts:
        slices = ", ".join(f"{item.x}:{item.width}" for item in layout.slices)
        note = "experimental" if layout.experimental else "stable"
        print(f"{layout.name:<14} {layout.canvas_width:>4}px  {slices:<26} {note}")
    return 0


def _print_build_result(result: BuildResult) -> None:
    print(f"Bundle: {result.output_dir}")
    if result.standard_files:
        print(f"Standard: {len(result.standard_files)} file(s)")
    if result.steam_files:
        print(f"Steam: {len(result.steam_files)} file(s)")
    for warning in result.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)


def _layout_dict(layout: LayoutPreset) -> dict[str, Any]:
    payload = asdict(layout)
    payload["slices"] = [asdict(item) for item in layout.slices]
    return payload


def _status_is_ready(status: object) -> bool:
    value = getattr(status, "value", status)
    normalized = str(value).strip().upper().replace("_", " ")
    return normalized in READY_STATUSES


def _version_text() -> str:
    try:
        from importlib.metadata import PackageNotFoundError, version

        return f"spw {version('steam-profile-workshop')}"
    except PackageNotFoundError:
        return "spw (source checkout)"


def _configure_logging(verbosity: int) -> None:
    level = logging.DEBUG if verbosity else logging.INFO
    root_logger = logging.getLogger()
    if root_logger.handlers:
        root_logger.setLevel(level)
        return
    handler = logging.StreamHandler()
    try:
        from colorlog import ColoredFormatter

        formatter: logging.Formatter = ColoredFormatter(
            "%(log_color)s%(levelname)s:%(reset)s %(message)s"
        )
    except ImportError:
        formatter = logging.Formatter("%(levelname)s: %(message)s")
    handler.setFormatter(formatter)
    root_logger.setLevel(level)
    root_logger.addHandler(handler)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a stable process exit code."""

    parser = create_parser()
    args = parser.parse_args(argv)
    _configure_logging(args.verbose)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        return 130
    except (CliUsageError, ConfigurationError, OutputExistsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except SteamProfileWorkshopError as exc:
        print(f"Build failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover - last-resort CLI boundary
        if args.verbose:
            LOGGER.exception("Unexpected failure")
        else:
            print(f"Unexpected failure: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover - exercised through subprocess tests
    raise SystemExit(main())
