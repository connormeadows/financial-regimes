import json
from datetime import date
from io import BytesIO

import polars as pl

from ..config import RAW
from .cache import download, fetch, read_cache

URL = "https://voteview.com/static/data/out/members/HSall_members.csv"
SERVICE_BASE = "https://unitedstates.github.io/congress-legislators/"
MEMBERS = RAW / "voteview" / "HSall_members.csv"
SERVICE = [
    RAW / "congress_service" / f"legislators-{kind}.json"
    for kind in ("historical", "current")
]
KEY = ["congress", "chamber", "icpsr"]
SCORES = ["nominate_dim1", "nominate_dim2", "nokken_poole_dim1", "nokken_poole_dim2"]


def parse(payload):
    schema = dict.fromkeys(["congress", "icpsr", "state_icpsr"], pl.Int64)
    schema.update(dict.fromkeys(["district_code", "party_code", *SCORES], pl.Float64))
    schema.update(
        dict.fromkeys(
            [
                "chamber",
                "state_abbrev",
                "bioguide_id",
                "occupancy",
                "last_means",
                "born",
            ],
            pl.String,
        )
    )
    try:
        frame = pl.read_csv(BytesIO(payload), schema_overrides=schema)
        keys = frame.select(KEY)
        frame.select(*schema)
    except pl.exceptions.PolarsError as exc:
        raise ValueError(f"Invalid Voteview CSV: {exc}") from exc
    if (
        frame.is_empty()
        or any(keys.null_count().row(0))
        or keys.is_duplicated().any()
        or not frame["chamber"].is_in(["House", "Senate", "President"]).all()
    ):
        raise ValueError("Invalid Voteview member keys")
    for name in ("district_code", "party_code"):
        values = frame[name].drop_nulls()
        if not (values.is_finite() & (values == values.floor())).all():
            raise ValueError(f"Invalid Voteview {name}")
    return frame.with_columns(pl.col("district_code", "party_code").cast(pl.Int64))


def parse_service(payload):
    people = json.loads(payload)
    if not isinstance(people, list) or not people:
        raise ValueError("Expected a nonempty list of congressional service records")
    try:
        starts = [
            date.fromisoformat(term["start"])
            for person in people
            for term in person["terms"]
        ]
        if not starts or not all(person["id"]["bioguide"] for person in people):
            raise ValueError("Missing dated congressional service or BioGuide ID")
    except (KeyError, TypeError) as exc:
        raise ValueError("Invalid congressional service records") from exc
    return people, {"date": pl.Series(starts)}


def fetch_all(client, refresh):
    fetch(
        MEMBERS, URL, parse, refresh, lambda: download(client, URL), coverage="congress"
    )
    for path in SERVICE:
        url = SERVICE_BASE + path.name
        fetch(
            path,
            url,
            lambda b: parse_service(b)[1],
            refresh,
            lambda url=url: download(client, url),
        )


def load_members():
    return parse(read_cache(MEMBERS))


def load_service():
    return [person for path in SERVICE for person in parse_service(read_cache(path))[0]]
