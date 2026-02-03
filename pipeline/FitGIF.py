import logging
from pathlib import Path
from typing import List

from PIL import Image, ImageSequence

logger = logging.getLogger(__name__)

# TODO: check GIF size here

def fitGIF(input_path: str, output_path: str, width: int = 126*5) -> None:
    """
    Fit a GIF to the specified width and save it to the output path.
    
    Args:
        input_path (str): Path to the input GIF file.
        output_path (str): Path to save the fitted GIF file.
        width (int): Width to resize the GIF to. Default is 126*5.
    """
    logger.info(f"Fitting GIF {input_path} to {output_path} with width {width}")

    if width <= 0:
        raise ValueError("Width must be a positive integer")

    input_file = Path(input_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")
    if input_file.suffix.lower() != ".gif":
        raise ValueError("Input file must be a .gif file")

    output_file = Path(output_path)
    if output_file.suffix.lower() != ".gif":
        output_file = output_file.with_suffix(".gif")
    output_file.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(input_file) as im:
        original_width, original_height = im.size
        if original_width == 0:
            raise ValueError("Invalid GIF width")
        scale = width / float(original_width)
        height = max(1, int(round(original_height * scale)))

        frames: List[Image.Image] = []
        durations: List[int] = []

        for frame in ImageSequence.Iterator(im):
            resized = frame.convert("RGBA").resize((width, height), Image.LANCZOS)
            frames.append(resized)
            durations.append(frame.info.get("duration", 100))

        if not frames:
            raise ValueError("No frames found in GIF")

        frames[0].save(
            output_file,
            save_all=True,
            append_images=frames[1:],
            duration=durations,
            loop=im.info.get("loop", 0),
            disposal=2,
        )