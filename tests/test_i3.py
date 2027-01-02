"""Règles I3 et cohérence des données transmises à l'interface."""

from datetime import date, datetime
from pathlib import Path
import json
import re
import shutil

import numpy as np
import pandas as pd
import pytest

from app import create_app
from momentum.data import PARIS, calendar
from momentum.dashboard import Dashboard
from momentum.indicators import intermediate_momentum, metrics
from momentum.strategy import RULES, classify, selection_rules


def candidate(name, family="sector", raw=.2, intermediate=.1, volatility=.2):
    return {"id": name, "name": name, "family": family, "issues": [], "metrics": {
        "raw": raw, "price": 150., "volatility": volatility,
        "mm15": 110., "mm225": 100., "mm21": 110., "mm175": 100.,
        "returns": {6: {"start": 100 * (1 + intermediate)}, 12: {"start": 100.}},
    }}


def select(*rows):
    return classify("PER", list(rows), candidate("refuge"))


def test_index_preselection_uses_adjusted_score_before_final_momentum():
    sp = candidate("sp", "index", raw=.25, volatility=.16, intermediate=.9)
    nq = candidate("nq", "index", raw=.20, volatility=.01, intermediate=.1)
    gold = candidate("gold", intermediate=.2)
    result = select(sp, nq, gold)
    assert result["preselected_index"] == "nq"
    assert nq["preselection_score"] == pytest.approx(.2 / .01 ** .25)
    assert sp["eligible"] is True and sp["finalist"] is False
    assert sp["final_rank"] is None
    assert sp["reasons"] == ["Indice admissible non retenu à la présélection"]
    assert result["winner"] == "gold"
    assert [row["id"] for row in result["rows"]] == ["gold", "nq", "sp", "refuge"]


def test_family_filters_are_independent_and_sectors_ignore_volatility():
    sp = candidate("sp", "index")
    sp["metrics"]["mm21"] = 100.  # MM15 reste supérieure à MM225.
    nq = candidate("nq", "index", raw=0)
    gold = candidate("gold", intermediate=.3, volatility=None)
    gold["metrics"]["mm21"] = 90.  # Le filtre des indices ne s'applique pas.
    energy = candidate("energy", intermediate=.2, volatility=0)
    mining = candidate("mining", intermediate=.4)
    mining["metrics"]["mm15"] = 100.
    result = select(sp, nq, gold, energy, mining)
    assert result["preselected_index"] is None
    assert result["winner"] == "gold"
    assert [row["id"] for row in result["rows"] if row["finalist"]] == ["gold", "energy"]
    assert gold["preselection_score"] == .2
    assert all(row["eligible"] is False for row in (sp, nq, mining))


@pytest.mark.parametrize("family", ["index", "sector"])
@pytest.mark.parametrize("raw", [0, -.1])
def test_prescreen_raw_must_be_strictly_positive(family, raw):
    asset = candidate("asset", family, raw=raw, intermediate=.9)
    assert select(asset)["winner"] == "refuge"
    assert asset["eligible"] is False


@pytest.mark.parametrize("score", [-.2, 0, .2])
def test_final_score_has_no_positivity_filter(score):
    asset = candidate("asset", intermediate=score)
    assert select(asset)["winner"] == "asset"
    assert asset["score"] == pytest.approx(score)


def test_highest_negative_score_wins_without_volatility_adjustment():
    gold = candidate("gold", intermediate=-.1, volatility=100.)
    nq = candidate("nq", "index", intermediate=-.2, volatility=.001)
    assert select(nq, gold)["winner"] == "gold"


def test_both_ties_follow_configuration_order():
    nq = candidate("nq", "index")
    sp = candidate("sp", "index")
    gold = candidate("gold")
    result = select(gold, nq, sp)
    assert result["preselected_index"] == "nq"
    assert result["winner"] == "gold"
    assert gold["final_rank"] == 1 and nq["final_rank"] == 2
    assert select()["winner"] == "refuge"


@pytest.mark.parametrize("missing", ["history", "anchor", "mm21", "volatility", "source"])
def test_missing_index_data_preserves_incomplete_signal(missing):
    sp = candidate("sp", "index")
    if missing == "history":
        sp["metrics"]["raw"] = None
        sp["metrics"]["returns"][12]["start"] = None
    elif missing == "anchor":
        sp["metrics"]["returns"][6]["start"] = None
    elif missing == "source":
        sp["issues"].append("Cours périmés")
    else:
        sp["metrics"][missing] = None
    result = select(sp, candidate("gold"))
    assert result["winner"] is None
    assert result["issues"] == ["sp"]
    assert sp["eligible"] is None and sp["issues"]


def test_intermediate_uses_native_calendar_anchors_and_not_recent_return():
    prices = pd.Series([100., 500., 90., 600.], index=pd.to_datetime([
        "2025-03-28", "2025-04-01", "2025-09-30", "2026-03-31"]))
    m = metrics(prices, "2026-03-31", (2, 3, 6, 12))
    score = intermediate_momentum(m)
    assert score == {"start_target": "2025-03-31", "end_target": "2025-09-30",
                     "start_date": "2025-03-28", "end_date": "2025-09-30",
                     "start": 100., "end": 90., "value": pytest.approx(-.1)}
    assert score["value"] != m["returns"][6]["value"]
    assert intermediate_momentum({"returns": {}})["value"] is None


@pytest.fixture
def populated_app(tmp_path, monkeypatch):
    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    app = create_app(tmp_path, lambda: datetime(2026, 12, 29, 12, tzinfo=PARIS))
    dashboard = app.extensions["momentum"]
    dates = pd.bdate_range("2023-01-02", "2026-12-29")
    values = pd.Series(100 * np.exp(np.arange(len(dates)) * .001 +
                                   .002 * np.sin(np.arange(len(dates)))), index=dates)

    def series(key, cutoff, memo, live=False):
        # Sources contrôlées ; calcul, rendu, graphiques et archivage réels.
        return values.loc[:pd.Timestamp(cutoff.date())], {"source": "Fixture native"}, []

    monkeypatch.setattr(dashboard, "series_at", series)
    monkeypatch.setattr(dashboard, "eafe_at", lambda cutoff, *args: series("eafe", cutoff, {}))
    return app


@pytest.mark.parametrize("mode", ["current", "official", "historical"])
def test_api_family_metrics_match_engine_and_chart(populated_app, mode):
    client = populated_app.test_client()
    page = client.get("/").text
    assert "variante I3" in page
    token = re.search(r'name="local-token" content="([^"]+)', page)[1]
    response = client.post("/api/calculate", json={"mode": mode, "date": "2026-11-30"},
                           headers={"X-Local-Token": token})
    assert response.status_code == 200
    data = response.json
    assert data["strategy"] == "I3"
    for envelope, group in data["envelopes"].items():
        for row in group["rows"]:
            m = row["metrics"]
            points = data["charts"][row["chart_ids"]["signal"]]["points"]
            assert (m["date"], m["price"]) == (points[-1]["time"], points[-1]["value"])
            anchor = pd.Timestamp(m["date"] if mode == "current" else data["day"])
            horizons = selection_rules(envelope, row)["months"]
            if row.get("role") == "refuge" and envelope != "CTO":
                horizons = ()
            assert set(map(int, m["returns"])) == set(horizons)
            for month, measurement in m["returns"].items():
                target = (anchor - pd.DateOffset(months=int(month))).date().isoformat()
                first = next(point for point in reversed(points) if point["time"] <= target)
                assert measurement == {
                    "target": target, "start_date": first["time"], "start": first["value"],
                    "end_date": m["date"], "end": m["price"],
                    "value": pytest.approx(m["price"] / first["value"] - 1),
                }
    per = data["envelopes"]["PER"]
    assert per["winner"] is not None and not per["issues"]
    for row in per["rows"]:
        if row.get("role") == "refuge":
            continue
        rules = RULES["PER"]["families"][row["family"]]
        m = row["metrics"]
        assert sorted(map(int, m["returns"])) == sorted(rules["months"])
        assert m["raw"] == pytest.approx(sum(item["value"] for item in m["returns"].values()) / len(rules["months"]))
        assert row["preselection_score"] == pytest.approx(m["raw"] / m["volatility"] ** rules["alpha"])
        audit = m["intermediate"]
        assert row["score"] == pytest.approx(audit["end"] / audit["start"] - 1)
        points = {point["time"]: point for point in data["charts"][row["chart_ids"]["signal"]]["points"]}
        assert audit["start"] == points[audit["start_date"]]["value"]
        assert audit["end"] == points[audit["end_date"]]["value"]
        for window in rules["trend"]:
            assert m[f"mm{window}"] == pytest.approx(points[m["date"]][f"mm{window}"])
        if row["family"] == "index":
            pea = next(item for item in data["envelopes"]["PEA"]["rows"] if item["signal"] == row["signal"])
            assert m["raw"] == pea["metrics"]["raw"]
            assert row["preselection_score"] == pea["score"]
    if mode == "official":
        assert per["execution"] == "2026-12-02"
        assert data["envelopes"]["PEA"]["execution"] == "2026-12-01"
        assert data["envelopes"]["CTO"]["execution"] == "2026-12-01"


@pytest.mark.parametrize("mode", ["current", "official", "historical"])
def test_uso_year_end_renders_same_dates_and_vote_after_the_market_closes(populated_app, monkeypatch, mode):
    dashboard = populated_app.extensions["momentum"]
    dates = calendar("XNYS").sessions_in_range("2025-01-02", "2027-01-04")
    oil = pd.Series(np.linspace(65., 135., len(dates)), index=dates, name="close")
    anchors = {
        1: ("2026-11-30", 137.47000122070312),
        8: ("2026-04-30", 147.08999633789062),
        9: ("2026-03-31", 127.25),
        10: ("2026-02-27", 81.94999694824219),
        12: ("2025-12-31", 69.16000366210938),
    }
    for day, close in anchors.values():
        oil.loc[day] = close
    oil.loc[["2026-12-02", "2026-05-01", "2026-04-02", "2026-12-31", "2027-01-04"]] = [
        145.4600067138672, 142.8000030517578, 137.9199981689453, 136.25, 200.,
    ]
    dashboard.save_series("uso", oil.to_csv(index_label="date").encode(), "Yahoo Finance", "2027-01-02")
    fixture_series = dashboard.series_at

    def series_at(key, cutoff, memo, live=False):
        if key == "uso":
            return Dashboard.series_at(dashboard, key, cutoff, memo, live)
        return fixture_series(key, cutoff, memo, live)

    monkeypatch.setattr(dashboard, "series_at", series_at)
    report = dashboard.calculate(mode, date(2026, 12, 31), datetime(2027, 1, 2, 12, tzinfo=PARIS))
    row = next(item for item in report["envelopes"]["CTO"]["rows"] if item["id"] == "cto-oil")
    assert not row["issues"]
    for month, (start_date, start) in anchors.items():
        measurement = row["metrics"]["returns"][month]
        assert (measurement["start_date"], measurement["end_date"]) == (start_date, "2026-12-31")
        assert (measurement["start"], measurement["end"]) == (start, 136.25)
        assert measurement["value"] == pytest.approx(136.25 / start - 1)
    assert row["metrics"]["returns"][10]["target"] == "2026-02-28"
    assert row["scores"][9] == pytest.approx(.030926121578348176)
    point = report["charts"][row["chart_ids"]["signal"]]["points"][-1]
    assert (point["time"], point["value"]) == ("2026-12-31", 136.25)


def test_i_archives_survive_i3_and_remain_downloadable(populated_app):
    dashboard = populated_app.extensions["momentum"]
    folder = dashboard.paths["signals"]
    folder.mkdir(parents=True)
    old_files = {"2026-11-30-i-btc.json": b'{"strategy":"I","bitcoin":true}',
                 "2026-11-30-i.json": b'{"strategy":"I"}',
                 "2026-11-30-g.json": b'{"strategy":"G"}',
                 "2026-11-30.json": b'{"legacy":true}'}
    for name, payload in old_files.items():
        (folder / name).write_bytes(payload)
    client = populated_app.test_client()
    assert client.get("/api/archive/2026-11-30").json["strategy"] == "I"
    assert client.get("/api/archive/2026-11-30?strategy=I3").status_code == 404
    dashboard.calculate("official", None, datetime(2026, 12, 29, 12, tzinfo=PARIS))
    new_path = folder / "2026-11-30-i3-btc.json"
    before = json.loads(new_path.read_text(encoding="utf-8"))
    assert client.get("/api/archive/2026-11-30").json["strategy"] == "I3"
    assert client.get("/api/archive/2026-11-30?strategy=I").json == {"strategy": "I", "bitcoin": True}
    assert client.get("/api/archive/2026-11-30?strategy=G").json == {"strategy": "G"}
    assert client.get("/api/archive/2026-11-30?strategy=unknown").status_code == 400
    for name, payload in old_files.items():
        assert (folder / name).read_bytes() == payload
    changed = dashboard.calculate("official", None, datetime(2026, 12, 29, 12, tzinfo=PARIS))
    changed["envelopes"]["PER"]["winner"] = "per-refuge"
    chart_id = changed["envelopes"]["PER"]["rows"][0]["chart_ids"]["signal"]
    changed["charts"][chart_id]["points"][-1]["value"] = -1
    dashboard.archive(changed)
    after = json.loads(new_path.read_text(encoding="utf-8"))
    assert before["envelopes"] == after["envelopes"]
    assert before["charts"] == after["charts"]
