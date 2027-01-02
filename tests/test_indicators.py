import numpy as np
import pandas as pd
import pytest

from momentum.indicators import metrics, portfolio
from momentum.strategy import score_for


@pytest.mark.parametrize("horizon", [1, 2, 3, 6, 8, 9, 10, 12])
def test_calendar_months(horizon):
    prices = pd.Series(np.arange(1, 520, dtype=float), index=pd.bdate_range("2022-01-03", periods=519))
    day = pd.Timestamp("2023-08-31")
    report = metrics(prices, day, [horizon])
    start_day = prices.index.asof(day - pd.DateOffset(months=horizon))
    assert report["returns"][horizon]["start_date"] == start_day.date().isoformat()
    assert report["returns"][horizon]["value"] == pytest.approx(prices.asof(day) / prices[start_day] - 1)


def test_quote_anchor_does_not_change_explicit_historical_date():
    prices = pd.Series([100., 110., 130., 200.], index=pd.to_datetime([
        "2026-11-30", "2026-12-02", "2026-12-31", "2027-01-04"]))
    historical = metrics(prices, "2027-01-02", (1,))
    current = metrics(prices, "2027-01-02", (1,), anchor_to_quote=True)
    assert historical["returns"][1] == {
        "target": "2026-12-02", "start_date": "2026-12-02", "start": 110.,
        "end_date": "2026-12-31", "end": 130., "value": pytest.approx(130 / 110 - 1),
    }
    assert current["returns"][1] == {
        "target": "2026-11-30", "start_date": "2026-11-30", "start": 100.,
        "end_date": "2026-12-31", "end": 130., "value": pytest.approx(.30),
    }


def test_native_windows_and_vol_adjustment():
    returns = np.linspace(-.015, .034, 202)
    levels = 100 * np.exp(np.r_[0, returns.cumsum()])
    prices = pd.Series(levels, index=pd.bdate_range("2024-01-01", periods=len(levels)))
    report = metrics(prices, prices.index[-1], [1])
    assert report["mm200"] == pytest.approx(levels[-200:].mean())
    assert report["volatility"] == pytest.approx(returns[-63:].std(ddof=1) * np.sqrt(252))
    assert score_for(.11, report["volatility"], .25) == pytest.approx(.11 / report["volatility"]**.25)


def test_portfolio_weights_drift_and_reset():
    dates = pd.to_datetime(["2024-01-29", "2024-01-30", "2024-01-31", "2024-02-01"])
    prices = pd.DataFrame({"Gold": [10, 12, 12, 12], "Copper": [100, 100, 100, 100],
                          "Silver": [10, 10, 20, 20], "Platinum": [10, 10, 10, 20]}, index=dates)
    weights = {"Gold": .35, "Copper": .50, "Silver": .10, "Platinum": .05}
    assert portfolio(prices, weights, [dates[2]]).tolist() == pytest.approx([100, 107, 117, 117 * 1.05])

