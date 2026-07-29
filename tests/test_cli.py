from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = PROJECT_ROOT / "src"


def run_cli(*arguments: object) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        str(SRC_ROOT) if not existing else os.pathsep.join((str(SRC_ROOT), existing))
    )
    return subprocess.run(
        [sys.executable, "-m", "steam_profile_workshop", *(str(arg) for arg in arguments)],
        cwd=PROJECT_ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def combined_output(completed: subprocess.CompletedProcess[str]) -> str:
    return f"{completed.stdout}\n{completed.stderr}"


def test_cli_help_succeeds_without_processing_media() -> None:
    completed = run_cli("--help")

    assert completed.returncode == 0
    assert "build" in combined_output(completed)
    assert "inspect" in combined_output(completed)
    assert "layouts" in combined_output(completed)

    build_help = run_cli("build", "--help")
    assert build_help.returncode == 0
    assert "compact-120" in combined_output(build_help)


def test_cli_lists_all_layouts() -> None:
    completed = run_cli("layouts")

    assert completed.returncode == 0
    output = combined_output(completed)
    assert "community-150" in output
    assert "compact-120" in output
    assert "exact-gap" in output
    assert "legacy-126" in output


def test_cli_build_inspect_and_output_conflict(layout_gif_factory, tmp_path: Path) -> None:
    source = layout_gif_factory(filename="CLI 测试.gif")
    output_dir = tmp_path / "CLI output"
    build = run_cli(
        "build",
        source,
        "-o",
        output_dir,
        "--layout",
        "compact-120",
        "--variant",
        "both",
        "--preserve-timing",
        "--no-optimize",
    )

    assert build.returncode == 0, combined_output(build)
    assert output_dir.is_dir()

    inspection = run_cli("inspect", output_dir)
    assert inspection.returncode == 0, combined_output(inspection)
    assert "READY" in combined_output(inspection)

    before = {
        str(path.relative_to(output_dir)): path.read_bytes()
        for path in output_dir.rglob("*")
        if path.is_file()
    }
    conflict = run_cli(
        "build",
        source,
        "-o",
        output_dir,
        "--no-optimize",
    )
    assert conflict.returncode == 2, combined_output(conflict)
    assert "exist" in combined_output(conflict).lower()
    assert {
        str(path.relative_to(output_dir)): path.read_bytes()
        for path in output_dir.rglob("*")
        if path.is_file()
    } == before


def test_cli_argument_error_uses_exit_code_two(tmp_path: Path) -> None:
    completed = run_cli("build", tmp_path / "missing.gif", "-o", tmp_path / "out")

    assert completed.returncode == 2
    assert "does not exist" in combined_output(completed).lower()


def test_cli_rejects_unrepresentable_fps_and_an_unsafe_size_ceiling(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()

    fps = run_cli("build", source, "--fps", "101", "-o", tmp_path / "fps")
    size = run_cli(
        "build",
        source,
        "--max-bytes",
        "5242881",
        "-o",
        tmp_path / "size",
    )

    assert fps.returncode == 2
    assert size.returncode == 2


def test_cli_media_failure_uses_exit_code_one(tmp_path: Path) -> None:
    source = tmp_path / "broken.gif"
    source.write_bytes(b"GIF89a truncated")

    completed = run_cli("build", source, "-o", tmp_path / "out")

    assert completed.returncode == 1
    assert not (tmp_path / "out").exists()
