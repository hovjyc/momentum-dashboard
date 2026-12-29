"""Disponibilité réelle des sources, sans prix ni séances artificiels."""

from datetime import date, datetime
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pandas as pd
import pytest

from momentum import sources
from momentum.dashboard import Dashboard
from momentum.data import UTC, closed_frame, end_of_day, observations, validate


@pytest.fixture
def dashboard(tmp_path, monkeypatch):
    shutil.copy(Path(__file__).parents[1] / "config.yaml", tmp_path)
    monkeypatch.setenv("MOMENTUM_FINANCE_DIR", str(tmp_path / "finance"))
    return Dashboard(tmp_path)


def test_xaus_legacy_holidays_and_current_christmas_are_not_missing(dashboard):
    spec = dashboard.specs["spot"]
    legacy = validate(b"date,close\n2026-01-16,100\n2026-01-20,101\n")
    prices, issues = observations(legacy, spec, end_of_day(date(2026, 1, 20)))
    assert prices.tolist() == [100, 101] and not issues
    christmas = validate(b"date,close\n2026-12-24,100\n2026-12-28,101\n")
    prices, issues = observations(christmas, spec, end_of_day(date(2026, 12, 28)))
    assert prices.tolist() == [100, 101] and not issues
    assert pd.Timestamp("2026-12-25") not in prices.index


def test_xaus_first_party_thanksgiving_and_real_holes_stay_checked(dashboard):
    spec = dashboard.specs["spot"]
    frame = validate(b"date,close\n2026-11-25,100\n2026-11-27,101\n")
    _, issues = observations(frame, spec, end_of_day(date(2026, 11, 27)))
    assert len(issues) == 1 and "2026-11-26" in issues[0]
    frame = validate(b"date,close\n2026-12-17,100\n2026-12-21,101\n")
    _, issues = observations(frame, spec, end_of_day(date(2026, 12, 21)))
    assert len(issues) == 1 and "2026-12-18" in issues[0]


def test_xaus_last_completed_candle_survives_weekends_and_holidays(dashboard, monkeypatch):
    dates = pd.bdate_range(end="2026-12-24", periods=220)
    payload = {"currency": "USD", "points": [{"d": d.date().isoformat(), "c": 100.}
                                               for d in dates]}
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload, content=b"raw")
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: response)
    downloaded, _, _ = sources.download(dashboard.specs["spot"], end_of_day(date(2026, 12, 26)))
    closed, _ = closed_frame(downloaded, dashboard.specs["spot"], end_of_day(date(2026, 12, 26)))
    assert closed.index[-1] == pd.Timestamp("2026-12-24")


def test_xaus_current_candle_waits_until_22_utc(dashboard):
    frame = validate(b"date,close\n2026-12-28,100\n2026-12-29,999\n")
    before, _ = closed_frame(frame, dashboard.specs["spot"], datetime(2026, 12, 29, 21, 59, tzinfo=UTC))
    after, _ = closed_frame(frame, dashboard.specs["spot"], datetime(2026, 12, 29, 22, tzinfo=UTC))
    assert before["close"].tolist() == [100]
    assert after["close"].tolist() == [100, 999]


def test_xaus_download_ignores_unfinished_candle_without_losing_previous_close(dashboard, monkeypatch):
    dates = pd.bdate_range(end="2026-12-29", periods=220)
    points = [{"d": d.date().isoformat(), "c": 100.} for d in dates]
    points[-1]["c"] = None  # Une bougie en cours n'est pas encore exploitable.
    payload = {"currency": "USD", "points": points}
    response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload, content=b"raw")
    monkeypatch.setattr(sources.requests, "get", lambda *a, **k: response)
    downloaded, _, _ = sources.download(dashboard.specs["spot"], datetime(2026, 12, 29, 12, tzinfo=UTC))
    assert downloaded.index[-1] == pd.Timestamp("2026-12-28")
    validate(downloaded.to_csv(index_label="date", date_format="%Y-%m-%d").encode("utf-8"))


def export(path, ticker="753837", variant="NETR", currency="USD", points=None):
    document = {"msci_index_code": ticker, "index_variant_type": variant, "ISO_currency_symbol": currency,
                "indexes": {"INDEX_LEVELS": points or [{"calc_date": 20261127, "level_eod": 100},
                                                        {"calc_date": 20261130, "level_eod": 101}]}}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def test_local_msci_exact_export_merges_with_cache_and_keeps_stale_checks(dashboard):
    export(dashboard.root / "finance" / "msci753837.json")
    dashboard.save_series("msci", b"date,close\n2026-11-26,99\n2026-11-27,98\n",
                          "MSCI", "2026-11-30")
    prices, info, issues = dashboard.series_at("msci", end_of_day(date(2026, 11, 30)), {})
    assert prices.tolist() == [99, 100, 101] and not issues
    assert "export Finance" in info["source"]
    _, _, issues = dashboard.series_at("msci", end_of_day(date(2026, 12, 29)), {})
    assert any("périmés" in reason for reason in issues)


@pytest.mark.parametrize("field,value", [("ticker", "990300"), ("variant", "STRD"), ("currency", "EUR")])
def test_local_msci_rejects_wrong_index_variant_or_currency(dashboard, field, value):
    export(dashboard.root / "finance" / "msci753837.json", **{field: value})
    with pytest.raises(ValueError, match="753837 NETR USD"):
        sources.msci_local("753837")


def test_local_msci_legacy_export_and_new_export_have_explicit_priority(dashboard):
    root = dashboard.root / "finance"
    export(root / ".collecte_indices_20261205" / "paasi.json")
    export(root / "msci753837.json", points=[{"calc_date": 20261130, "level_eod": 102},
                                            {"calc_date": 20261201, "level_eod": 103}])
    assert sources.msci_local("753837")["close"].tolist() == [100, 102, 103]
    assert sources.eafe_local().empty


def test_msci_http_403_has_actionable_export_message(dashboard, monkeypatch):
    response = SimpleNamespace(status_code=403)
    monkeypatch.setattr(sources.browser_requests, "get", lambda *a, **k: response)
    with pytest.raises(ValueError, match="msci753837.json.*MOMENTUM_FINANCE_DIR"):
        sources.download(dashboard.specs["msci"], end_of_day(date(2026, 12, 29)))


def test_msci_download_uses_browser_client_with_exact_native_parameters(dashboard, monkeypatch):
    document = {"msci_index_code": "753837", "index_variant_type": "NETR", "ISO_currency_symbol": "USD",
                "indexes": {"INDEX_LEVELS": [{"calc_date": 20261224, "level_eod": 100.123456789},
                                            {"calc_date": 20261228, "level_eod": 101.234567890}]}}
    raw = json.dumps(document).encode()
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda: document, content=raw)

    monkeypatch.setattr(sources.browser_requests, "get", get)
    frame, received, provider = sources.download(dashboard.specs["msci"], end_of_day(date(2026, 12, 29)))
    assert frame["close"].tolist() == [100.123456789, 101.234567890]
    assert frame.index.tolist() == [pd.Timestamp("2026-12-24"), pd.Timestamp("2026-12-28")]
    assert received == raw and provider == "MSCI · Net Total Return USD"
    assert len(calls) == 1
    assert calls[0][1] == {"params": {"currency_symbol": "USD", "index_variant": "NETR",
                                   "start_date": "19970131", "end_date": "20261229",
                                   "data_frequency": "DAILY", "index_codes": "753837"},
                          "impersonate": "chrome", "timeout": 15}


@pytest.mark.parametrize("field,value", [("msci_index_code", "990300"),
                                         ("index_variant_type", "STRD"), ("ISO_currency_symbol", "EUR")])
def test_msci_download_rejects_another_index_variant_or_currency(dashboard, monkeypatch, field, value):
    document = {"msci_index_code": "753837", "index_variant_type": "NETR", "ISO_currency_symbol": "USD"}
    document[field] = value
    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: document)
    monkeypatch.setattr(sources.browser_requests, "get", lambda *a, **k: response)
    with pytest.raises(ValueError, match="753837 NETR USD"):
        sources.download(dashboard.specs["msci"], end_of_day(date(2026, 12, 29)))


def test_msci_download_rejects_html_instead_of_data(dashboard, monkeypatch):
    def html_response():
        raise ValueError("No JSON")

    response = SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=html_response)
    monkeypatch.setattr(sources.browser_requests, "get", lambda *a, **k: response)
    with pytest.raises(ValueError, match="non JSON"):
        sources.download(dashboard.specs["msci"], end_of_day(date(2026, 12, 29)))


def test_manual_csv_repairs_only_supplied_dates_and_survives_refresh(dashboard):
    dashboard.save_series("ib01", b"date,close\n2026-12-17,100\n2026-12-21,102\n",
                          "Yahoo Finance", "2026-12-21")
    frame, _ = dashboard.load_series("ib01")
    assert observations(frame, dashboard.specs["ib01"], end_of_day(date(2026, 12, 21)))[1]
    dashboard.save_series("ib01", b"date,close\n2026-12-18,101\n", "CSV manuel", "2026-12-22", manual=True)
    frame, metadata = dashboard.load_series("ib01")
    assert frame["close"].tolist() == [100, 101, 102]
    assert metadata["source"].startswith("CSV manuel")
    assert not observations(frame, dashboard.specs["ib01"], end_of_day(date(2026, 12, 21)))[1]
    cached, _ = dashboard.load_series("ib01", include_manual=False)
    assert pd.Timestamp("2026-12-18") not in cached.index
    # Une actualisation du cache ne doit pas faire disparaître la correction manuelle.
    dashboard.save_series("ib01", b"date,close\n2026-12-17,100\n2026-12-21,103\n",
                          "Yahoo Finance", "2026-12-23")
    frame, _ = dashboard.load_series("ib01")
    assert frame["close"].tolist() == [100, 101, 103]


def test_manual_publication_time_does_not_hide_unannotated_cached_rows(dashboard):
    dashboard.save_series("ib01", b"date,close\n2026-12-17,100\n2026-12-21,102\n",
                          "Yahoo Finance", "2026-12-21")
    dashboard.save_series("ib01", b"date,close,available_at\n2026-12-18,101,2026-12-22T12:00:00Z\n",
                          "CSV manuel", "2026-12-22", manual=True)
    frame, _ = dashboard.load_series("ib01")
    before, _ = closed_frame(frame, dashboard.specs["ib01"], end_of_day(date(2026, 12, 21)))
    assert before["close"].tolist() == [100, 102]
    after, _ = closed_frame(frame, dashboard.specs["ib01"], end_of_day(date(2026, 12, 22)))
    assert after["close"].tolist() == [100, 101, 102]
    limited, _ = dashboard.load_series("ib01", manual_before="2026-12-18")
    assert limited["close"].tolist() == [100, 102]
