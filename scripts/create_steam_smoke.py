#!/usr/bin/env python3
"""Generate a deterministic, low-entropy GIF for the final Steam smoke test."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH = 750
HEIGHT = 430
TILE_WIDTH = 150
FRAME_COUNT = 45
FRAME_DURATIONS_MS = (70, 70, 60) * 15  # exactly 3 seconds, approximately 15 FPS
COLORS = (
    (24, 45, 72),
    (33, 66, 58),
    (69, 44, 77),
    (76, 56, 31),
    (34, 57, 82),
)


def create_fixture(output: Path) -> Path:
    """Write a five-column alignment and animation fixture."""

    output.parent.mkdir(parents=True, exist_ok=True)
    number_font = ImageFont.load_default(size=64)
    label_font = ImageFont.load_default(size=18)
    frames: list[Image.Image] = []

    for frame_index in range(FRAME_COUNT):
        image = Image.new("RGB", (WIDTH, HEIGHT), "black")
        draw = ImageDraw.Draw(image)
        for tile_index, color in enumerate(COLORS):
            left = tile_index * TILE_WIDTH
            draw.rectangle((left, 0, left + TILE_WIDTH - 1, HEIGHT - 1), fill=color)
            draw.rectangle((left, 0, left + TILE_WIDTH - 1, HEIGHT - 1), outline="white")
            draw.text(
                (left + TILE_WIDTH // 2, 75),
                str(tile_index + 1),
                font=number_font,
                fill="white",
                anchor="mm",
            )
            draw.text(
                (left + TILE_WIDTH // 2, HEIGHT - 35),
                f"{left:03d}-{left + TILE_WIDTH - 1:03d}",
                font=label_font,
                fill=(225, 225, 225),
                anchor="mm",
            )

        for y in (160, 215, 270):
            draw.line((0, y, WIDTH - 1, y), fill=(180, 180, 180), width=1)
        position = round(frame_index * (WIDTH - 1) / (FRAME_COUNT - 1))
        draw.ellipse(
            (position - 12, 203, position + 12, 227),
            fill=(255, 75, 75),
            outline="white",
            width=2,
        )
        draw.text(
            (WIDTH // 2, 18),
            "SteamProfileWorkshop smoke test - columns 1 to 5",
            font=label_font,
            fill="white",
            anchor="mm",
        )
        frames.append(image)

    frames[0].save(
        output,
        save_all=True,
        append_images=frames[1:],
        duration=list(FRAME_DURATIONS_MS),
        loop=0,
        disposal=2,
        optimize=True,
    )
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output",
        nargs="?",
        type=Path,
        default=Path("steam-smoke.gif"),
        help="output GIF path (default: ./steam-smoke.gif)",
    )
    args = parser.parse_args()
    path = create_fixture(args.output.expanduser())
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
