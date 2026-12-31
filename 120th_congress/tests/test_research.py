import json
from datetime import UTC, date, datetime
from io import BytesIO
from zipfile import ZipFile

import httpx
import polars as pl
import pytest

from _120th_congress.analysis.historical import combine
from _120th_congress.processing.prices import prices
from _120th_congress.processing.regimes import regimes, window
from _120th_congress.processing.returns import holding_periods
from _120th_congress.sources import cache, french, tiingo


def archive(text):
    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr("test.csv", text)
    return buf.getvalue()


def test_french():
    factors = french.parse(
        archive("notes\n,Mkt-RF,SMB,HML,RF\n19260701, 0.09,-99.99,-999,0.01\n\nfooter"),
        "factors",
    )
    assert factors["date"][0] == date(1926, 7, 1)
    assert factors["market"][0] == pytest.approx(0.001)
    assert factors["SMB"][0] is factors["HML"][0] is None
    header = "," + ",".join(french.INDUSTRIES)
    section = f"{header}\n19260701" + ",1" * 12 + "\n\n"
    industry = french.parse(
        archive(
            "Average Value Weighted Returns -- Daily\n"
            + section
            + "Average Equal Weighted Returns -- Daily\n"
            + section
        ),
        "industries",
    )
    assert industry["Hlth"].to_list() == [0.01]
    with pytest.raises(ValueError, match="calendars"):
        combine(industry, factors.head(0))


def test_congress():
    df = regimes()
    target = df.filter(pl.col("target") & (pl.col("congress") >= 69))
    assert target["congress"].to_list() == [
        84,
        85,
        86,
        91,
        92,
        93,
        94,
        100,
        101,
        102,
        110,
    ]
    assert target["episode"].n_unique() == 4
    assert df.filter(pl.col("congress") == 107).select("senate", "senate_change").row(
        0
    ) == ("R", True)
    assert df.filter(pl.col("congress") == 72)["review"][0]
    assert window(1933) == (date(1933, 3, 4), date(1933, 3, 4), date(1935, 1, 3))
    assert window(2001)[1] == date(2001, 1, 20)
    assert window(2027)[1] == date(2027, 1, 3)


def test_holding():
    term = regimes().filter(pl.col("congress") == 107)
    dates = [
        date(2001, 1, 19),
        date(2001, 1, 22),
        date(2001, 1, 23),
        date(2003, 1, 2),
        date(2003, 1, 3),
    ]
    daily = pl.DataFrame(
        {
            "date": dates,
            "market": [0.0] * 5,
            **{key: [0.0, 0.8, -0.2, 0.5, 0.9] for key in french.INDUSTRIES},
        }
    )
    r = holding_periods(term, daily).row(0, named=True)
    assert r["complete"] and r["entry"] == dates[1] and r["exit"] == dates[3]
    assert r["total_return"] == pytest.approx(0.2)
    assert r["active_pp"] == pytest.approx(20)
    assert r["max_drawdown"] == pytest.approx(-0.2)
    assert not holding_periods(term, daily.head(4))["complete"][0]


def history():
    return [
        {
            "date": f"2024-01-0{day}T00:00:00.000Z",
            "open": c,
            "close": c,
            "adjOpen": a,
            "adjClose": a,
            "volume": 100,
            "splitFactor": split,
            "divCash": div,
            "high": c,
        }
        for day, c, a, split, div in [
            (4, 50, 50, 1, 1),
            (3, 51, 50, 2, 0),
            (2, 100, 49, 1, 0),
        ]
    ]


def test_prices():
    df = prices(json.dumps(history()), "SPY")
    assert df["daily_return"].to_list() == [None, pytest.approx(50 / 49 - 1), 0.0]
    for bad in [[], [{}], history() * 2]:
        with pytest.raises(ValueError):
            prices(json.dumps(bad), "SPY")


def test_sessions():
    # Early close on the Friday following Thanksgiving
    assert tiingo.latest_close(datetime(2024, 11, 29, 17, tzinfo=UTC)) == date(
        2024, 11, 27
    )
    assert tiingo.latest_close(datetime(2024, 11, 29, 19, tzinfo=UTC)) == date(
        2024, 11, 29
    )


@pytest.mark.parametrize("status", [401, 403, 429])
def test_errors(status, monkeypatch):
    monkeypatch.setattr(cache.time, "sleep", lambda delay: None)
    with (
        httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(status))
        ) as client,
        pytest.raises(ValueError, match="quota|subscription"),
    ):
        cache.download(client, "https://example.org")


def test_pilot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        tiingo,
        "universe",
        lambda: {"benchmark": "SPY", "tickers": ["XLK"], "start_date": "1993-01-01"},
    )
    monkeypatch.setenv("TIINGO_API_TOKEN", "test-token")
    calls = []

    def handler(req):
        assert req.headers["authorization"] == "Token test-token"
        calls.append(req.url)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=history())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        tiingo.fetch_all(client, False)
        tiingo.fetch_all(client, False)
        assert len(calls) == 3
        tiingo.fetch_all(client, True)
        assert len(calls) == 5
    assert pl.read_parquet(tiingo.OUT / "etf_prices.parquet").height == 6
    for path in tiingo.RAW.rglob("*.json"):
        assert "test-token" not in path.read_text()


def test_report(tmp_path, monkeypatch):
    from datetime import timedelta

    import numpy as np

    from _120th_congress.analysis import historical

    monkeypatch.setattr(historical, "OUT", tmp_path)
    terms = regimes().filter(pl.col("congress").is_in([84, 85, 87, 91, 119]))
    dates = sorted(
        {day + timedelta(days=i) for day in terms["seated"] for i in range(-1, 6)}
    )
    random = np.random.default_rng(42)
    factors = pl.DataFrame(
        {"date": dates, "market": random.normal(0, 0.01, len(dates))}
    )
    industry = pl.DataFrame(
        {
            "date": dates,
            **{k: random.normal(0, 0.01, len(dates)) for k in french.INDUSTRIES},
        }
    )
    monkeypatch.setattr(historical, "regimes", lambda: terms)
    monkeypatch.setattr(
        french, "load", lambda k: industry if k == "industries" else factors
    )
    historical.build()
    historical.report()
    summary = pl.read_csv(tmp_path / "alignments.csv").filter(
        pl.col("alignment") == "D-D-R"
    )
    assert summary.select("terms", "episodes").row(0) == (3, 2)
    assert pl.read_csv(tmp_path / "sensitivity.csv")[
        "terms"
    ].unique().sort().to_list() == [1, 2]
    assert pl.read_csv(tmp_path / "target_residual_correlation.csv").shape == (12, 13)
    assert "119" in (tmp_path / "historical.md").read_text()
