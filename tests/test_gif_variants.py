from __future__ import annotations

from pathlib import Path

import pytest

from steam_profile_workshop.gif_variants import (
    create_patched_copy,
    validate_variant_pair,
)


def test_patched_copy_only_changes_gif_trailer(layout_gif_factory, tmp_path: Path) -> None:
    standard = layout_gif_factory()
    before = standard.read_bytes()
    patched = tmp_path / "steam" / "tile.gif"

    returned = create_patched_copy(standard, patched)

    assert Path(returned) == patched
    assert standard.read_bytes() == before
    assert before[-1:] == b"\x3b"
    assert patched.read_bytes()[-1:] == b"\x21"
    assert patched.stat().st_size == standard.stat().st_size
    assert patched.read_bytes()[:-1] == before[:-1]
    assert validate_variant_pair(standard, patched) is None


def test_variant_validation_rejects_more_than_a_trailer_change(
    layout_gif_factory, tmp_path: Path
) -> None:
    standard = layout_gif_factory()
    patched = tmp_path / "patched.gif"
    create_patched_copy(standard, patched)
    content = bytearray(patched.read_bytes())
    content[len(content) // 2] ^= 0x01
    patched.write_bytes(content)

    with pytest.raises(ValueError, match="differ|variant|byte"):
        validate_variant_pair(standard, patched)


def test_patching_requires_a_standard_gif_trailer(
    layout_gif_factory, tmp_path: Path
) -> None:
    source = layout_gif_factory()
    content = bytearray(source.read_bytes())
    content[-1] = 0x21
    source.write_bytes(content)

    with pytest.raises(ValueError, match="3[Bb]|trailer|standard"):
        create_patched_copy(source, tmp_path / "again.gif")


def test_variant_destination_conflict_is_not_silently_overwritten(
    layout_gif_factory, tmp_path: Path
) -> None:
    standard = layout_gif_factory()
    destination = tmp_path / "steam.gif"
    destination.write_bytes(b"user data")

    with pytest.raises(FileExistsError):
        create_patched_copy(standard, destination)
    assert destination.read_bytes() == b"user data"

