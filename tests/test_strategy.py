import pandas as pd
import pytest

from momentum.indicators import metrics
from momentum.strategy import RULES, classify, selection_rules


def row(name, raw=.2, gap=.1, issues=None):
    return {"id": name, "name": name, "issues": issues or [],
            "metrics": {"raw": raw, "price": 100. * (1 + gap), "gap": gap, "mm200": 100.,
                        "mm15": 101., "mm21": 101., "mm175": 100., "mm225": 100., "volatility": .2,
                        "returns": {6: {"start": 110.}, 12: {"start": 100.}}}}


def test_order_and_tie():
    result = classify("PEA", [row("weak", .1), row("first"), row("second")], row("refuge"))
    assert [item["id"] for item in result["rows"]] == ["first", "second", "weak", "refuge"]
    assert result["winner"] == "first"


@pytest.mark.parametrize("envelope,horizons,alpha", [
    ("PEA", (2, 3, 6, 12), .25),
    ("PER", (6, 9, 12), 0),
])
def test_preserved_composite(envelope, horizons, alpha):
    dates = pd.bdate_range("2025-01-01", "2026-03-31")
    prices = pd.Series([100 + i + i % 7 for i in range(len(dates))], index=dates, dtype=float)
    day = dates[-1]
    # Le composite historique du PER reste celui de la famille secteurs dans I3.
    measured = metrics(prices, day, selection_rules(envelope, {"family": "sector"})["months"])
    expected = sum(prices.iloc[-1] / prices.asof(day - pd.DateOffset(months=h)) - 1
                   for h in horizons) / len(horizons)
    assert tuple(measured["returns"]) == horizons
    assert measured["raw"] == pytest.approx(expected)
    result = classify(envelope, [{**row("asset"), "metrics": measured}], row("refuge", .03))
    field = "preselection_score" if envelope == "PER" else "score"
    assert result["rows"][0][field] == pytest.approx(expected / measured["volatility"] ** alpha)
    assert result["winner"] == "asset"


@pytest.mark.parametrize("envelope,short,long", [("PEA", "mm21", "mm175"), ("PER", "mm15", "mm225")])
@pytest.mark.parametrize("short_value,expected", [(101., "asset"), (100., "refuge"), (99., "refuge"), (None, None)])
def test_preserved_moving_average_filter(envelope, short, long, short_value, expected):
    asset = row("asset", gap=-.1)
    asset["metrics"].update({short: short_value, long: 100.})
    assert classify(envelope, [asset], row("refuge"))["winner"] == expected

def cto_row(name, r8=.2, r9=.2, r10=.2, mm40=105, covered=True):
    asset = row(name)
    asset["metrics"].update(mm40=mm40, mm275=100., returns={
        horizon: {"value": value, "start": start}
        for horizon, value, start in [(1, 0., 100), (8, r8, 100), (9, r9, 100),
                                      (10, r10, 100), (12, .2, 100 if covered else None)]
    })
    return asset


@pytest.mark.parametrize("asset,eligible", [
    (lambda: cto_row("asset"), True),
    (lambda: cto_row("asset", .06, .06, .06), False),
    (lambda: cto_row("asset", 0, 0, 0), False),
    (lambda: cto_row("asset", mm40=100), False),
    (lambda: cto_row("asset", covered=False), False),
])
def test_cto_strict_eligibility(asset, eligible):
    risky = asset()
    refuge = cto_row("refuge", .06, .06, .06)
    result = classify("CTO", [risky], refuge)
    assert result["winner"] == ("asset" if eligible else "refuge")
    assert risky["eligible"] is eligible
    assert result["thresholds"] == {8: .03, 9: .03, 10: .03}


def test_cto_composites_from_calendar_returns():
    dates = pd.bdate_range("2024-01-01", "2026-03-31")
    series = pd.Series(range(100, 100 + len(dates)), index=dates, dtype=float)
    ref = cto_row("refuge", 0, 0, 0)
    asset = {**row("asset"), "metrics": metrics(series, dates[-1], RULES["CTO"]["months"])}
    result = classify("CTO", [asset], ref)
    monthly = lambda n: series.iloc[-1] / series.asof(dates[-1] - pd.DateOffset(months=n)) - 1
    assert asset["scores"] == pytest.approx({h: (monthly(1) + monthly(h)) / 2 for h in (8, 9, 10)})
    assert asset["metrics"]["mm40"] == series.iloc[-40:].mean()
    assert asset["metrics"]["mm275"] == series.iloc[-275:].mean()
    assert result["winner"] == "asset"


def test_cto_majority_and_tiebreaks():
    refuge = lambda: cto_row("refuge", .06, .06, .06)
    a, b = cto_row("a", .3, .3, .04), cto_row("b", .2, .2, .3)
    assert classify("CTO", [a, b], refuge())["winner"] == "a"
    assert (a["votes"], b["votes"]) == (2, 1)
    c = cto_row("c", .15, .12, .3)
    a, b = cto_row("a", .3, .04, .2), cto_row("b", .2, .3, .1)
    assert classify("CTO", [a, b, c], refuge())["winner"] == "b"
    assert a["ranks"][9] is None
    assert {a["votes"], b["votes"], c["votes"]} == {1}
    a, b, c = cto_row("a", .3, .1, .2), cto_row("b", .2, .3, .1), cto_row("c", .1, .2, .3)
    assert classify("CTO", [a, b, c], refuge())["winner"] == "a"


def test_cto_incomplete_data_blocks_final_vote():
    broken = cto_row("asset")
    broken["issues"].append("Historique périmé")
    result = classify("CTO", [broken], cto_row("refuge", .06, .06, .06))
    assert result["winner"] is None
    assert result["issues"] == ["asset"]
