from pathlib import Path
import argparse

def _valid_input_file(value: str) -> Path:
    """Validate that the provided path exists and is an mp4 or gif."""
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"Input file does not exist: {value}")

    if path.suffix.lower() not in {".mp4", ".gif"}:
        raise argparse.ArgumentTypeError("Input must be an mp4 or gif file")

    return path


def _positive_int(value: str) -> int:
    """Validate that the provided value is a positive integer."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Sample frame must be an integer") from exc

    if number <= 0:
        raise argparse.ArgumentTypeError("Sample frame must be greater than 0")

    return number