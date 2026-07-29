from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageSequence

LAYOUT_GEOMETRY = {
    "community-150": (750, ((0, 150), (150, 150), (300, 150), (450, 150), (600, 150))),
    "compact-120": (600, ((0, 120), (120, 120), (240, 120), (360, 120), (480, 120))),
    "exact-gap": (626, ((0, 122), (126, 122), (252, 122), (378, 122), (504, 122))),
    "legacy-126": (630, ((0, 126), (126, 126), (252, 126), (378, 126), (504, 126))),
}

FRAME_DURATIONS_MS = (40, 80, 120)
TILE_COLORS = (
    (220, 20, 60),
    (0, 128, 0),
    (30, 80, 220),
    (255, 170, 0),
    (120, 30, 170),
)
GAP_COLOR = (255, 0, 255)


@dataclass(frozen=True)
class GifInfo:
    size: tuple[int, int]
    frames: tuple[Image.Image, ...]
    durations_ms: tuple[int, ...]
    loop: int | None

    @property
    def frame_count(self) -> int:
        return len(self.frames)


def make_layout_gif(
    path: Path,
    layout_name: str = "community-150",
    *,
    height: int = 36,
    durations_ms: Iterable[int] = FRAME_DURATIONS_MS,
) -> Path:
    """Create a tiny deterministic animation with unmistakable slice boundaries."""
    canvas_width, slices = LAYOUT_GEOMETRY[layout_name]
    durations = tuple(durations_ms)
    frames: list[Image.Image] = []

    for frame_index, _duration in enumerate(durations):
        image = Image.new("RGB", (canvas_width, height), GAP_COLOR)
        draw = ImageDraw.Draw(image)
        for tile_index, ((x, width), base_color) in enumerate(zip(slices, TILE_COLORS)):
            # Vary every full tile per frame so Pillow cannot merge frames.
            color = tuple((channel + frame_index * 7) % 256 for channel in base_color)
            draw.rectangle((x, 0, x + width - 1, height - 1), fill=color)
            # Unique left/right boundary pixels make one-pixel crop errors obvious.
            draw.line((x, 0, x, height - 1), fill=(tile_index + 1, 10, 20))
            draw.line(
                (x + width - 1, 0, x + width - 1, height - 1),
                fill=(20, tile_index + 1, 10),
            )
        frames.append(image)

    path.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        path,
        save_all=True,
        append_images=frames[1:],
        duration=list(durations),
        loop=0,
        disposal=2,
        optimize=False,
    )
    assert path.read_bytes()[-1:] == b"\x3b"
    return path


def make_test_mp4(
    path: Path,
    *,
    size: tuple[int, int] = (300, 60),
    fps: int = 10,
    frame_count: int = 6,
) -> Path:
    """Create a tiny CFR MP4 without checking a binary fixture into git."""
    import imageio_ffmpeg

    width, height = size
    writer = imageio_ffmpeg.write_frames(
        str(path),
        size,
        fps=fps,
        codec="libx264",
        macro_block_size=1,
        ffmpeg_log_level="error",
    )
    writer.send(None)
    try:
        for frame_index in range(frame_count):
            image = Image.new("RGB", size, (frame_index * 20, 30, 40))
            draw = ImageDraw.Draw(image)
            tile_width = width // 5
            for tile_index, color in enumerate(TILE_COLORS):
                left = tile_index * tile_width
                draw.rectangle(
                    (left, 0, left + tile_width - 1, height - 1),
                    fill=tuple((value + frame_index * 3) % 256 for value in color),
                )
            draw.rectangle(
                (frame_index * 5, 0, frame_index * 5 + 3, height - 1),
                fill=(255, 255, 255),
            )
            writer.send(image.tobytes())
    finally:
        writer.close()
    return path


def read_gif(path: Path) -> GifInfo:
    with Image.open(path) as image:
        frames: list[Image.Image] = []
        durations: list[int] = []
        loop = image.info.get("loop")
        size = image.size
        for frame in ImageSequence.Iterator(image):
            frames.append(frame.convert("RGBA").copy())
            durations.append(int(frame.info.get("duration", 0)))
    return GifInfo(size, tuple(frames), tuple(durations), loop)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(64 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_tree(root: Path) -> dict[str, str]:
    if not root.exists():
        return {}
    return {
        str(path.relative_to(root)): sha256(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }
