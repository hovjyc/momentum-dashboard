import pytest
from momentum.strategy import classify


def row(name, raw=.2, gap=.1, issues=None):
    return {"id": name, "name": name, "issues": issues or [],
            "metrics": {"raw": raw, "gap": gap, "mm200": 100., "volatility": .2}}


@pytest.mark.parametrize("raw,gap", [(-.02, .1), (0, .1), (.2, -.01), (.2, 0), (.03, .1), (.02, .1)])
def test_strict_cto_threshold_and_refuge(raw, gap):
    result = classify("CTO", [row("asset", raw, gap)], row("refuge", .03))
    assert result["winner"] == "refuge"
    assert result["rows"][0]["eligible"] is False


def test_order_and_tie():
    result = classify("PEA", [row("weak", .1), row("first"), row("second")], row("refuge"))
    assert [item["id"] for item in result["rows"]] == ["first", "second", "weak", "refuge"]
    assert result["winner"] == "first"


def test_incomplete_cannot_select_another_asset_or_refuge():
    result = classify("CTO", [row("a"), row("b", issues=["Historique périmé"])], row("refuge", .04))
    assert result["winner"] is None
    assert result["rows"][1]["eligible"] is None
    assert result["issues"] == ["b"]
    assert classify("CTO", [row("a")], row("refuge", None))["winner"] is None

