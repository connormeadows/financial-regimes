import re
from datetime import date

import polars as pl

from ..sources.congress import rows

TARGET = "D-D-R"


def party(label):
    match = re.match(r"(Democrat|Republican)s?(?:\d|\s|$)", label)
    return match[1][0] if match else "?"


def term_start(year):
    return date(year, 1, 3) if year >= 1935 else date(year, 3, 4)


def window(year):
    start = term_start(year)
    seated = date(year, 1, 20) if year >= 1937 and year % 4 == 1 else start
    return start, seated, term_start(year + 2)


def regimes():
    data = []
    previous = None
    for number, year, row in rows():
        start, seated, end = window(year)
        labels = [row[f"cell_{i}"] for i in range(2, 5)]
        house, senate, president = map(party, labels)
        # The House did not organize until December 1931, after special
        # elections changed the balance. Avoid using that result in March.
        if number == 72:
            house = "?"
        alignment = f"{house}-{senate}-{president}"
        if previous != alignment:
            episode = number
        previous = alignment
        data.append(
            {
                "congress": number,
                "term_start": start,
                "seated": seated,
                "term_end": end,
                "house": house,
                "senate": senate,
                "president": president,
                "alignment": alignment,
                "target": alignment == TARGET,
                "episode": episode,
                "review": "?" in alignment or ("/" in labels[1] and number != 107),
                "senate_change": "/" in labels[1],
                "succession": "/" in labels[2],
                "source_row": row["row_index"],
                "raw_cells": row["raw_cells"],
            }
        )
    return pl.DataFrame(data).sort("congress")
