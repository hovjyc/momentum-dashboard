"""Non-régression sur des séries identiques à celles du 9 décembre."""

from pathlib import Path
import os
import sys
from zipfile import ZipFile

import numpy as np
import pandas as pd
import pytest

from momentum.indicators import metrics
from momentum.strategy import exclusions, score_for


REFERENCE_111 = {
    "PEA": {"months": (3, 6, 12), "alpha": .25},
    "PER": {"months": (6, 9, 12), "alpha": 0},
    "CTO": {"months": (1, 3, 6, 12), "alpha": 0},
}


def test_reference_111(tmp_path, monkeypatch):
    default = Path.home() / "Dropbox" / "Finance" / "Reference_MM200_Codex_2026-12-09.zip"
    path = Path(os.environ.get("MOMENTUM_REFERENCE_ZIP", default))
    if not path.is_file():
        pytest.skip("Indiquer MOMENTUM_REFERENCE_ZIP pour tester la variante 111.")
    if os.name == 'nt':
        tmp_path = Path(chr(92) * 2 + '?' + chr(92) + str(tmp_path.resolve()))
    with ZipFile(path) as archive:
        for entry in archive.namelist():
            if entry.startswith("codex_reference_MM200/dbfinance/"):
                archive.extract(entry, tmp_path)
        with archive.open("codex_reference_MM200/exports/signaux_mensuels_111.csv") as handle:
            expected = pd.read_csv(handle, parse_dates=["date_signal", "date_price"])
    root = tmp_path / "codex_reference_MM200" / "dbfinance"
    monkeypatch.syspath_prepend(str(root / "project" / "Backtests rotation"))
    monkeypatch.syspath_prepend(str(root / "project" / "Backtest janvier 2020"))
    original = root / "run_stops.py"
    scope = {"__file__": str(original)}
    exec(compile(original.read_text(encoding="utf-8").split("results=[];trades=[];curves=[]")[0],
                 str(original), "exec"), scope)

    def verify(actual, value):
        if pd.isna(value):
            assert actual is None
        else:
            assert actual == pytest.approx(float(value), abs=1e-10, rel=1e-10)

    count = 0
    for (period, name), group in expected.groupby(["period", "env"], sort=False):
        bounds = next(item for item in scope["periods"] if item[0] == period)
        inputs = scope["data"](bounds, name, False)
        rules = REFERENCE_111[name]
        history = {}
        for label, series in inputs["signals"].items():
            series = series.dropna().sort_index()
            history[label] = series[~series.index.duplicated(keep="last") & (series > 0)]
        for (day, btc), ranks in group.groupby(["date_signal", "btc"], sort=False):
            index = inputs["cal"].get_loc(day)
            assert all(ranks.first_signal_before_start == (day < pd.Timestamp(bounds[1])))
            assert all(ranks.last_signal_not_executed == (index == len(inputs["cal"]) - 1))
            threshold = None
            if name == "CTO":
                threshold = metrics(history["Refuge"], day, rules["months"])["raw"]
            best, best_score = "Refuge", -np.inf
            for line in ranks.itertuples(index=False):
                if line.asset not in history:
                    assert line.refuge and not line.eligible
                    continue
                m = metrics(history[line.asset], day, rules["months"], 365 if line.asset == "Bitcoin" else 252)
                score = score_for(m["raw"], m["volatility"], rules["alpha"])
                verify(m["raw"], line.raw_momentum)
                verify(score, line.score_before_filter)
                verify(m["price"], line.price)
                verify(m["mm200"], line.mm200)
                verify(m["volatility"], line.vol63)
                verify(threshold, line.refuge_score)
                assert m["date"] == (None if pd.isna(line.date_price) else line.date_price.date().isoformat())
                for month in rules["months"]:
                    verify(m["returns"].get(month, {}).get("value"), getattr(line, f"R{month}"))
                # Le protocole historique applique des contraintes propres à cette simulation.
                support = inputs["vals"][index, inputs["keys"].index(line.asset)]
                early_sp500 = inputs["early"] and name == "PEA" and line.asset == "SP500" and day < pd.Timestamp("2006-05-31")
                eligible = (not line.refuge and (btc or line.asset != "Bitcoin") and np.isfinite(support)
                            and not early_sp500 and not exclusions(m, score, threshold, name == "CTO"))
                assert eligible == line.eligible
                verify(score if eligible else None, line.score_eligible)
                if eligible and score > best_score:
                    best, best_score = line.asset, score
            assert ranks.loc[ranks.selected, "asset"].tolist() == [best]
            count += len(ranks)
    assert count == len(expected) == 8366
    sys.modules.pop("backtest", None)
    sys.modules.pop("calculer", None)

