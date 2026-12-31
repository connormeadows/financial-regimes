import tomllib
from pathlib import Path

DATA = Path("data")
RAW = DATA / "raw"
OUT = DATA / "processed"


def universe():
    with open("config/universe.toml", "rb") as f:
        return tomllib.load(f)["tiingo"]
