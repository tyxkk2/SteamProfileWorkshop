"""Create and verify Steam-patched copies of otherwise standard GIF files."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Final

GIF_HEADERS: Final = (b"GIF87a", b"GIF89a")
GIF_TRAILER: Final = b"\x3b"
STEAM_TRAILER: Final = b"\x21"
_COPY_CHUNK_SIZE: Final = 1024 * 1024


def _validate_header(path: Path) -> None:
    with path.open("rb") as stream:
        header = stream.read(6)
    if header not in GIF_HEADERS:
        raise ValueError(f"not a GIF87a/GIF89a file: {path}")


def gif_trailer(path: str | Path) -> bytes:
    """Return the final byte of a non-empty GIF-like file."""

    gif_path = Path(path)
    if not gif_path.is_file():
        raise FileNotFoundError(f"GIF file not found: {gif_path}")
    _validate_header(gif_path)
    with gif_path.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() <= 6:
            raise ValueError(f"GIF file is truncated: {gif_path}")
        stream.seek(-1, os.SEEK_END)
        return stream.read(1)


def create_patched_copy(
    standard_path: str | Path,
    patched_path: str | Path,
    *,
    overwrite: bool = False,
) -> Path:
    """Copy a standard GIF and change only its final byte from 3B to 21.

    The source file is opened read-only and is never modified. The destination
    is committed with ``os.replace`` only after the temporary copy is complete.
    """

    if not isinstance(overwrite, bool):
        raise TypeError("overwrite must be a boolean")

    source = Path(standard_path)
    destination = Path(patched_path)
    if not source.is_file():
        raise FileNotFoundError(f"standard GIF not found: {source}")
    if source.resolve() == destination.resolve():
        raise ValueError("standard and patched paths must be different")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"patched GIF already exists: {destination}")
    if gif_trailer(source) != GIF_TRAILER:
        raise ValueError(f"standard GIF must end with trailer byte 0x3B: {source}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            prefix=f".{destination.name}.",
            suffix=".tmp",
            dir=destination.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)

        shutil.copyfile(source, temporary_path)
        with temporary_path.open("r+b") as stream:
            stream.seek(-1, os.SEEK_END)
            stream.write(STEAM_TRAILER)
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary_path, destination)
        temporary_path = None
        validate_variant_pair(source, destination)
        return destination
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def validate_variant_pair(
    standard_path: str | Path,
    patched_path: str | Path,
) -> None:
    """Raise ``ValueError`` unless two GIFs differ only in their trailer byte."""

    standard = Path(standard_path)
    patched = Path(patched_path)
    if not standard.is_file():
        raise FileNotFoundError(f"standard GIF not found: {standard}")
    if not patched.is_file():
        raise FileNotFoundError(f"patched GIF not found: {patched}")
    _validate_header(standard)
    _validate_header(patched)

    standard_size = standard.stat().st_size
    patched_size = patched.stat().st_size
    if standard_size != patched_size:
        raise ValueError("standard and patched GIF sizes differ")
    if standard_size <= 6:
        raise ValueError("GIF file is truncated")

    remaining = standard_size - 1
    with standard.open("rb") as standard_stream, patched.open("rb") as patched_stream:
        while remaining:
            chunk_size = min(_COPY_CHUNK_SIZE, remaining)
            if standard_stream.read(chunk_size) != patched_stream.read(chunk_size):
                raise ValueError("GIF variants differ before their final byte")
            remaining -= chunk_size
        standard_trailer = standard_stream.read(1)
        patched_trailer = patched_stream.read(1)

    if standard_trailer != GIF_TRAILER:
        raise ValueError("standard GIF does not end with trailer byte 0x3B")
    if patched_trailer != STEAM_TRAILER:
        raise ValueError("patched GIF does not end with byte 0x21")


def gif_pair_is_valid(
    standard_path: str | Path,
    patched_path: str | Path,
) -> bool:
    """Return whether a standard/patched pair satisfies the byte contract."""

    try:
        validate_variant_pair(standard_path, patched_path)
    except (FileNotFoundError, OSError, ValueError):
        return False
    return True


# Backward-compatible descriptive names retained for early API consumers.
create_patched_gif = create_patched_copy
validate_gif_pair = validate_variant_pair
