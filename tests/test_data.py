from datetime import date, datetime
from io import BytesIO
from pathlib import Path
import re
import shutil

import pandas as pd
import pytest

from app import create_app
from momentum.data import PARIS, UTC, closed_frame, end_of_day, execution, observations, resolve_date, validate
from momentum.indicators import metrics


def test_dates_and_holidays():
    at = datetime(2024, 4, 2, 10, tzinfo=PARIS)
    day, cutoff = resolve_date("official", None, at)
    assert day == date(2024, 3, 28)
    assert cutoff == end_of_day(day)
    assert execution(day, 1, "XPAR") == ("2024-04-02", "2024-04-02")
    assert execution(day, 2, "XPAR") == ("2024-04-03", "2024-04-03")


def test_bitcoin_excludes_same_friday_utc_and_weekend():
    frame = validate(b"date,close\n2024-08-29,100\n2024-08-30,101\n2024-08-31,400\n2024-09-01,800\n")
    spec = {"calendar": "UTC24"}
    received, warnings = observations(frame, spec, end_of_day(date(2024, 8, 30)))
    assert not warnings
    assert received.index[-1].date() == date(2024, 8, 29)
    assert received.iloc[-1] == 100
    assert metrics(received, date(2024, 8, 30), [1]) == metrics(received.iloc[:1], date(2024, 8, 30), [1])


def test_market_candle_and_recent_publication_lag_is_tolerated():
    frame = validate(b"date,close,available_at\n2024-08-29,100,2024-08-29T20:01:00Z\n2024-08-30,102,2024-08-30T22:30:00Z\n")
    spec = {"calendar": "XNYS"}
    prices, _ = observations(frame, spec, datetime(2024, 8, 30, 18, tzinfo=UTC))
    assert prices.tolist() == [100]
    prices, warnings = observations(frame, spec, end_of_day(date(2024, 8, 30)))
    assert prices.tolist() == [100]
    assert not warnings
    _, stale_warnings = observations(frame, spec, end_of_day(date(2024, 9, 9)))
    assert "périmés" in stale_warnings[0]


@pytest.mark.parametrize("payload", [
    b"date,close\n2024-01-01,1\n2024-01-01,2\n",
    b"date,close\n2024-01-01,\n",
    b"date,close\n2024-01-01,-1\n",
    b"date,close\n2024-01-01,inf\n",
    b"date,close\n2024-01-01,12,\n",
])
def test_bad_csv_rejected(payload):
    with pytest.raises(ValueError):
        validate(payload)


def test_missing_expected_session():
    specs = {"calendar": "XNYS"}
    frame = validate(b"date,close\n2024-07-02,100\n2024-07-05,102\n")
    _, warnings = observations(frame, specs, end_of_day(date(2024, 7, 5)))
    assert len(warnings) == 1
    assert "2024-07-03" in warnings[0]


def test_app_start_api_and_archive(tmp_path):
    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    app = create_app(tmp_path, lambda: datetime(2026, 12, 11, 12, tzinfo=PARIS))
    client = app.test_client()
    page = client.get("/")
    token = re.search(r'name="local-token" content="([^"]+)', page.text)[1]
    assert client.post("/api/calculate", json={}).status_code == 403
    assert 'value="current" selected' in page.text
    controls = re.findall(r'data-average="(\d+)"\s+data-default-envelopes="([^"]*)"([^>]*)>', page.text)
    assert [(int(period), defaults.strip(), bool(checked.strip())) for period, defaults, checked in controls] == [
        (15, "PER", False), (21, "PEA", True), (40, "CTO", False), (175, "PEA", True),
        (200, "", False), (225, "PER", False), (250, "", False), (275, "CTO", False),
    ]
    result = client.post("/api/calculate", json={}, headers={"X-Local-Token": token})
    assert result.status_code == 200
    assert result.json["mode"] == "current"
    assert result.json["day"] == "2026-12-11"
    assert "cto-btc" in {row["id"] for row in result.json["envelopes"]["CTO"]["rows"]}
    assert "cto-eafe" in {row["id"] for row in result.json["envelopes"]["CTO"]["rows"]}
    simulated = client.post("/api/calculate",
                            json={"mode": "historical", "date": "2026-12-11", "include_bitcoin": False},
                            headers={"X-Local-Token": token})
    assert "cto-btc" not in {row["id"] for row in simulated.json["envelopes"]["CTO"]["rows"]}
    assert all(value["winner"] is None for value in result.json["envelopes"].values())
    legacy = tmp_path / "data" / "signals" / "2026-11-30.json"
    legacy.parent.mkdir(parents=True, exist_ok=True)
    legacy.write_text('{"legacy":true}', encoding="utf-8")
    assert client.get("/api/archive/2026-11-30").json == {"legacy": True}
    official = client.post("/api/calculate", json={"mode": "official"}, headers={"X-Local-Token": token})
    assert official.status_code == 200
    assert "cto-btc" in {row["id"] for row in official.json["envelopes"]["CTO"]["rows"]}
    assert client.get("/api/archive/2026-11-30").json["strategy"] == "I3"
    assert legacy.read_text(encoding="utf-8") == '{"legacy":true}'
    assert client.get("/", headers={"Host": "outside.example"}).status_code == 400

def test_provider_calendar_respects_thanksgiving_and_open_candle():
    frame = validate(b"date,close\n2026-11-25,100\n2026-11-27,110\n2026-11-30,111\n")
    spec = {"calendar": "CMES", "expected_calendar": "XNYS"}
    prices, warnings = observations(frame, spec, end_of_day(date(2026, 11, 27)))
    assert not warnings
    assert prices.tolist() == [100, 110]
    clean, _ = closed_frame(frame, spec, datetime(2026, 11, 30, 16, tzinfo=UTC))
    assert clean["close"].tolist() == [100, 110]


def test_import_and_proxy_validation(tmp_path):
    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    app = create_app(tmp_path)
    client = app.test_client()
    token = re.search(r'name="local-token" content="([^"]+)', client.get("/").text)[1]
    headers = {"X-Local-Token": token}
    series = b"date,close\n2026-11-27,25.44\n2026-11-30,25.60\n"
    response = client.post("/api/import", headers=headers, data={
        "series": "bitc", "confirm": "on", "file": (BytesIO(series), "clotures.csv")})
    assert response.status_code == 200
    dashboard = app.extensions["momentum"]
    frame, metadata = dashboard.load_series("bitc")
    assert frame["close"].tolist() == [25.44, 25.60]
    assert metadata["source"] == "CSV manuel · clotures.csv"
    approval = client.post("/api/approval", headers=headers,
                           json={"target": "sptr", "proxy": "spy", "approved": True})
    assert approval.status_code == 200 and dashboard.approvals()["sptr"] == "yahoo:SPY:True"
    denied = client.post("/api/approval", headers=headers,
                         json={"target": "sptr", "proxy": "qqq", "approved": True})
    assert denied.status_code == 400

def test_chart_preferences_persist_and_reset_by_asset(tmp_path):
    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    app = create_app(tmp_path)
    dashboard = app.extensions["momentum"]
    dashboard.set_chart_preference("CTO", "cto-gold", [40, 200, 275])
    dashboard.set_chart_preference("CTO", "cto-silver", [])
    saved = create_app(tmp_path).extensions["momentum"]
    assert saved.chart_preferences() == {"CTO/cto-gold": [40, 200, 275], "CTO/cto-silver": []}
    saved.set_chart_preference("CTO", "cto-gold", None)
    assert dashboard.chart_preferences() == {"CTO/cto-silver": []}
    with pytest.raises(ValueError):
        saved.set_chart_preference("CTO", "cto-silver", [999])


def test_eafe_historical_proxy_and_official_cutoff(tmp_path, monkeypatch):
    import json
    from momentum.dashboard import Dashboard

    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    monkeypatch.setenv("MOMENTUM_FINANCE_DIR", str(tmp_path))
    (tmp_path / "Developed_ex_US_3_Factors_Daily.csv").write_text(
        "19900702,1.00,0,0,0.10\n20001228,2.00,0,0,0.20\n20001229,50.00,0,0,0\n",
        encoding="utf-8",
    )
    (tmp_path / "eafe2000.json").write_text(json.dumps({
        "msci_index_code": "990300", "index_variant_type": "NETR", "ISO_currency_symbol": "USD",
        "indexes": {"INDEX_LEVELS": [
            {"calc_date": 20001229, "level_eod": 1000}, {"calc_date": 20010101, "level_eod": 1010},
        ]},
    }), encoding="utf-8")
    dashboard = Dashboard(tmp_path)
    before, info, _ = dashboard.eafe_at(end_of_day(date(2000, 12, 28)), historical=True)
    assert before.iloc[0] == pytest.approx(101.1)
    assert before.iloc[-1] / before.iloc[0] == pytest.approx(1.022)
    assert "Kenneth French" in info["source"]
    after, _, _ = dashboard.eafe_at(end_of_day(date(2000, 12, 29)), historical=True)
    assert after.index[-1] == pd.Timestamp("2000-12-29")
    assert after.iloc[-1] == 1000
    assert after.iloc[-2] == pytest.approx(1000)
    official, _, _ = dashboard.eafe_at(end_of_day(date(2000, 12, 29)), historical=False)
    assert official.tolist() == [1000]
