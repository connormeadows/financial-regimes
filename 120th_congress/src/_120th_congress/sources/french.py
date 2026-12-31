from io import BytesIO
from zipfile import ZipFile

import polars as pl

from ..config import RAW
from .cache import download, fetch, read_cache

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
FILES = {
    "industries": "12_Industry_Portfolios_daily_CSV.zip",
    "factors": "F-F_Research_Data_Factors_daily_CSV.zip",
}
INDUSTRIES = [
    "NoDur",
    "Durbl",
    "Manuf",
    "Enrgy",
    "Chems",
    "BusEq",
    "Telcm",
    "Utils",
    "Shops",
    "Hlth",
    "Money",
    "Other",
]


def parse(payload, kind):
    with ZipFile(BytesIO(payload)) as archive:
        (name,) = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        lines = archive.read(name).decode("latin1").splitlines()
    columns = INDUSTRIES if kind == "industries" else ["Mkt-RF", "SMB", "HML", "RF"]
    start = 0
    if kind == "industries":
        start = next(
            (
                i
                for i, line in enumerate(lines)
                if "Average Value Weighted Returns -- Daily" in line
            ),
            None,
        )
        if start is None:
            raise ValueError("Missing daily value-weighted section")
    header = next(
        (
            i
            for i in range(start, len(lines))
            if lines[i].replace(" ", "").split(",") == ["", *columns]
        ),
        None,
    )
    if header is None:
        raise ValueError(f"Missing {kind} header")
    rows = []
    for line in lines[header + 1 :]:
        if not line.strip() or line.strip().startswith("Copyright"):
            break
        rows.append(line.replace(" ", ""))
    df = pl.read_csv(
        BytesIO("\n".join(rows).encode()),
        has_header=False,
        schema={"date": pl.String, **dict.fromkeys(columns, pl.Float64)},
        null_values=["-99.99", "-999", "-999.00"],
    ).with_columns(pl.col("date").str.to_date("%Y%m%d"), pl.col(columns) / 100)
    if (
        df["date"].n_unique() != df.height
        or not df["date"].is_sorted()
        or df["date"].null_count()
    ):
        raise ValueError("Invalid French date sequence")
    if kind == "factors":
        df = df.with_columns(market=pl.col("Mkt-RF") + pl.col("RF"))
    return df


def fetch_all(client, refresh):
    for kind, name in FILES.items():
        url = BASE + name
        fetch(
            RAW / "french" / name,
            url,
            lambda b, kind=kind: parse(b, kind),
            refresh,
            lambda url=url: download(client, url),
        )


def load(kind):
    return parse(read_cache(RAW / "french" / FILES[kind]), kind)
