"""Offline unit tests for the ingestion transforms (no network needed).

Run:  source .venv/bin/activate && pytest -q
"""
import numpy as np
import pandas as pd

import ingest.prices as P
import ingest.symbols as S

NASDAQ_TXT = (
    "Symbol|Security Name|Market Category|Test Issue|Financial Status|Round Lot Size|ETF|NextShares\n"
    "AAPL|Apple Inc. - Common Stock|Q|N|N|100|N|N\n"
    "QQQ|Invesco QQQ Trust|G|N|N|100|Y|N\n"
    "ZTEST|NASDAQ TEST STOCK|G|Y|N|100|N|N\n"
    "File Creation Time: 0529202602:00|||||||\n"
)
OTHER_TXT = (
    "ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol\n"
    "BRK.B|Berkshire Hathaway Inc. Class B|N|BRK.B|N|100|N|BRK.B\n"
    "SPY|SPDR S&P 500 ETF Trust|P|SPY|Y|100|N|SPY\n"
    "File Creation Time: 0529202602:00||||||\n"
)


def test_symbol_universe(monkeypatch):
    monkeypatch.setattr(
        S, "_fetch", lambda url: NASDAQ_TXT if "nasdaqlisted" in url else OTHER_TXT
    )
    u = S.build_symbol_universe()
    syms = set(u["symbol"])
    assert "ZTEST" not in syms                      # test issues dropped
    assert u.set_index("symbol").loc["BRK.B", "yahoo_symbol"] == "BRK-B"  # dot->dash
    assert bool(u.set_index("symbol").loc["QQQ", "is_etf"]) is True
    assert u.set_index("symbol").loc["AAPL", "security_type"] == "STOCK"
    assert u.set_index("symbol").loc["SPY", "exchange"] == "NYSE Arca"


def test_price_tidy_multi_ticker():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    cols = pd.MultiIndex.from_product(
        [["Open", "High", "Low", "Close", "Adj Close", "Volume"], ["AAPL", "MSFT"]]
    )
    raw = pd.DataFrame(
        np.arange(len(dates) * len(cols)).reshape(len(dates), len(cols)) * 1.0,
        index=dates,
        columns=cols,
    )
    tidy = P._tidy(raw, ["AAPL", "MSFT"])
    assert list(tidy.columns) == P.PRICE_COLUMNS
    assert set(tidy["symbol"]) == {"AAPL", "MSFT"}
    assert len(tidy) == 4


def test_filter_drops_non_common_symbols():
    # preferreds ($), warrants/units/rights (.W/.U/.R) must be dropped
    for bad in ["ACR$C", "ABR$F", "ADC$A", "ACHR.W", "AIIA.U", "AIIA.R"]:
        assert S._is_tradable_equity(bad) is False, bad
    # common stocks, ETFs and genuine share classes must survive
    for good in ["AAPL", "SPY", "QQQ", "SOXQ", "BRK.B", "BF.B"]:
        assert S._is_tradable_equity(good) is True, good


def test_price_tidy_single_ticker():
    dates = pd.to_datetime(["2024-01-02", "2024-01-03"])
    raw = pd.DataFrame(
        {c: [1, 2] for c in ["Open", "High", "Low", "Close", "Adj Close", "Volume"]},
        index=dates,
    )
    tidy = P._tidy(raw, ["AAPL"])
    assert set(tidy["symbol"]) == {"AAPL"}
    assert len(tidy) == 2
