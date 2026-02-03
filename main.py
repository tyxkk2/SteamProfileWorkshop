import argparse
import logging
from pathlib import Path

from pipeline import videotoGIF, fitGIF, splitGIF, changeGIFByte
from utils.logger import configure_logging
from utils.validation import _valid_input_file, _positive_int


def parse_args():
    parser = argparse.ArgumentParser(description="Steam profile media tool")
    parser.add_argument(
        "-i",
        "--input",
        required=True,
        type=_valid_input_file,
        help="Input file path (mp4 or gif), e.g. ./data/1.mp4",
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=str,
        help="Output directory path, e.g. ./data/",
        default=None,
    )
    parser.add_argument(
        "-f",
        "--fps",
        type=_positive_int,
        help="FPS for output gif (only for mp4 input)",
        default=24,
    )

    return parser.parse_args()

def main():
    configure_logging(logging.DEBUG)
    logger = logging.getLogger(__name__)

    args = parse_args()

    input_path = args.input
    output_dir = args.output_dir

    if not output_dir:
        output_dir = input_path.parent

    fps = args.fps

    if input_path.suffix.lower() == ".mp4":
        logger.info("Processing mp4...")
        output_path = Path(output_dir) / (input_path.stem + ".gif")
        videotoGIF(str(input_path), str(output_path), fps=fps)
        output_fit_path = Path(output_dir) / (input_path.stem + "_fit.gif")
        fitGIF(str(output_path), str(output_fit_path))
        output_files = splitGIF(str(output_fit_path), output_dir=output_dir)
        changeGIFByte(output_files)
        
    elif input_path.suffix.lower() == ".gif":
        print("Processing gif...")
        # TODO: Add fitGIF and splitGIF calls here
        # VideotoGIF.videotoGIF()
    else:
        print("Unsupported file type.")

if __name__ == "__main__":
    main()