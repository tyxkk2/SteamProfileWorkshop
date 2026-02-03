import logging

from pipeline import videotoGIF,fitGIF, splitGIF

from utils.logger import configure_logging

if __name__ == "__main__":
    configure_logging(logging.INFO)
    # videotoGIF("./data/1.mp4", "./data/output_15.gif", fps=15)
    # fitGIF("./data/output.gif", "./data/output_fit.gif")
    splitGIF("./data/output_fit.gif", "./data/split_output")