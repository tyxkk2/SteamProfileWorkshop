"""Compatibility wrapper for the original ``python main.py -i ...`` command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent / "src"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from steam_profile_workshop.cli import main as cli_main

MODERN_COMMANDS = frozenset({"build", "inspect", "layouts"})


def _translate_legacy_args(argv: Sequence[str]) -> list[str]:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="Compatibility interface; new usage: spw build INPUT",
    )
    parser.add_argument("-i", "--input", required=True)
    parser.add_argument("-o", "--output-dir")
    parser.add_argument("-f", "--fps", type=int)
    known, remaining = parser.parse_known_args(argv)

    translated = ["build", known.input]
    if known.output_dir is not None:
        translated.extend(("--output-dir", known.output_dir))
    if known.fps is not None:
        translated.extend(("--fps", str(known.fps)))
    translated.extend(remaining)
    return translated


def main(argv: Sequence[str] | None = None) -> int:
    """Run modern commands or translate the original flag-only invocation."""

    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and (arguments[0] in MODERN_COMMANDS or arguments[0] == "--version"):
        return cli_main(arguments)
    return cli_main(_translate_legacy_args(arguments))


if __name__ == "__main__":
    raise SystemExit(main())
