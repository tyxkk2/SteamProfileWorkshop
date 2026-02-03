import logging
from pathlib import Path
from typing import List

from PIL import Image, ImageSequence

logger = logging.getLogger(__name__)

def splitGIF(input_path: str, output_dir: str) -> list[str]:
	"""Split a 630px-wide GIF into five 126px-wide GIFs.

	The output files will be named as: {input_name}_1.gif ... {input_name}_5.gif
	and saved in the provided output directory.
	"""
	input_file = Path(input_path)
	if not input_file.is_file():
		raise FileNotFoundError(f"Input file not found: {input_path}")
	if input_file.suffix.lower() != ".gif":
		raise ValueError("Input file must be a .gif file")

	out_dir = Path(output_dir)
	out_dir.mkdir(parents=True, exist_ok=True)

	base_name = input_file.stem

	output_files: list[str] = []
	with Image.open(input_file) as im:
		width, height = im.size
		if width % 5 != 0:
			raise ValueError("Input GIF width must be divisible by 5")
		if width != 126 * 5:
			raise ValueError("Input GIF width must be 126*5 pixels")

		frames_by_part: List[List[Image.Image]] = [[] for _ in range(5)]
		durations: List[int] = []

		for frame in ImageSequence.Iterator(im):
			frame_rgba = frame.convert("RGBA")
			for idx in range(5):
				left = idx * 126
				right = left + 126
				crop = frame_rgba.crop((left, 0, right, height))
				frames_by_part[idx].append(crop)
			durations.append(frame.info.get("duration", 100))

		loop = im.info.get("loop", 0)
		for idx, frames in enumerate(frames_by_part, start=1):
			if not frames:
				raise ValueError("No frames found in GIF")
			output_file = out_dir / f"{base_name}_{idx}.gif"
			frames[0].save(
				output_file,
				save_all=True,
				append_images=frames[1:],
				duration=durations,
				loop=loop,
				disposal=2,
			)
			output_files.append(str(output_file))

	return output_files

