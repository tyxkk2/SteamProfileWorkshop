from moviepy import VideoFileClip
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

def videotoGIF(input_path: str, output_path: str, fps: int) -> None:
    """Convert an MP4 video to a GIF file.

    Args:
        input_path: Path to the input .mp4 file.
        output_path: Path to the output .gif file. If the suffix is not .gif,
            it will be replaced.
        fps: Frames per second for the output GIF. Must be > 0.

    Raises:
        AssertionError: If ``fps`` is not positive or ``input_path`` is not .mp4.
        FileNotFoundError: If the input file does not exist.
    """
    assert fps > 0, "FPS must be a positive integer"
    assert input_path.endswith(".mp4"), "Input file must be a .mp4 file"
    
    logger.info(f"Converting {input_path} to {output_path} at {fps} FPS")

    input_file = Path(input_path)
    if not input_file.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    output_file = Path(output_path)
    if output_file.suffix.lower() != ".gif":
        output_file = output_file.with_suffix(".gif")

    output_file.parent.mkdir(parents=True, exist_ok=True)

    clip = VideoFileClip(str(input_file))
    try:
        clip.write_gif(str(output_file), fps=fps)
    finally:
        clip.close()


