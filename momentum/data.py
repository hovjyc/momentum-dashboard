"""Calendriers, validation et stockage local."""

from datetime import datetime, time, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo
import json
import os

import exchange_calendars as xcals
import numpy as np
import pandas as pd
from pandas.tseries.holiday import AbstractHolidayCalendar, GoodFriday, Holiday, nearest_workday

PARIS = ZoneInfo("Europe/Paris")
UTC = ZoneInfo("UTC")


class XAUSHolidays(AbstractHolidayCalendar):
    """Jours sans bougie dans l'archive XAUS, selon sa documentation."""
    rules = [Holiday("New Year", month=1, day=1, observance=nearest_workday),
             GoodFriday, Holiday("Christmas", month=12, day=25, observance=nearest_workday)]


@lru_cache(maxsize=None)
def calendar(name):
    return xcals.get_calendar(name, start="1990", end="2050")


def end_of_day(day):
    return datetime.combine(day + timedelta(days=1), time.min, PARIS) - timedelta(microseconds=1)


def resolve_date(mode, requested, now):
    today = now.astimezone(PARIS).date()
    if mode == "official":
        last_day = today.replace(day=1) - timedelta(days=1)
        day = calendar("XPAR").date_to_session(pd.Timestamp(last_day), direction="previous").date()
    elif mode == "historical":
        day = requested
        if day is None or day > today or day.year < 1990:
            raise ValueError("Choisissez une date entre 1990 et aujourd’hui.")
    elif mode == "current":
        day = today
    else:
        raise ValueError("Mode inconnu.")
    return day, min(end_of_day(day), now)


def execution(day, delay, venue):
    paris = calendar("XPAR")
    first = paris.date_to_session(day, direction="previous")
    theoretical = paris.session_offset(first, delay)
    if venue in {"UTC24", "FX", "XAUS", "WEEKDAY"}:
        return theoretical.date().isoformat(), theoretical.date().isoformat()
    support = calendar(venue)
    likely = support.date_to_session(theoretical, direction="next")
    return theoretical.date().isoformat(), likely.date().isoformat()


def dates_and_closes(name, start, end):
    if name == "XAUS":
        dates = pd.bdate_range(start, end)
        dates = dates.difference(XAUSHolidays().holidays(start, end))
        # /history : journées de 22 h à 22 h UTC, pas de bougie les jours fermés.
        return pd.Series((dates + pd.Timedelta(hours=22)).tz_localize("UTC"), index=dates)
    if name in {"UTC24", "FX", "WEEKDAY"}:
        dates = pd.date_range(start, end, freq="D" if name == "UTC24" else "B")
        if name == "UTC24":
            return pd.Series((dates + pd.Timedelta(days=1)).tz_localize("UTC"), index=dates)
        zone = "America/New_York" if name == "FX" else "Europe/Paris"
        hour = 17 if name == "FX" else 23
        clocks = (dates + pd.Timedelta(hours=hour, minutes=59)).tz_localize(zone).tz_convert("UTC")
        return pd.Series(clocks, index=dates)
    exchange = calendar(name)
    start, end = max(pd.Timestamp(start), exchange.first_session), min(pd.Timestamp(end), exchange.last_session)
    if start > end:
        return pd.Series([], dtype="datetime64[ns, UTC]")
    sessions = exchange.sessions_in_range(start, end)
    return exchange.schedule.loc[sessions, "close"]


def validate(payload):
    frame = pd.read_csv(BytesIO(payload), dtype={"date": str}, encoding="utf-8-sig", float_precision="round_trip")
    if not {"date", "close"}.issubset(frame.columns) or frame.empty:
        raise ValueError("CSV attendu avec les colonnes date et close et au moins un cours.")
    if not frame["date"].str.fullmatch(r"\d{4}-\d{2}-\d{2}").fillna(False).all():
        raise ValueError("Les dates doivent être au format AAAA-MM-JJ.")
    dates = pd.to_datetime(frame.pop("date"), format="%Y-%m-%d")
    values = pd.to_numeric(frame["close"], errors="coerce")
    if dates.duplicated().any() or not (np.isfinite(values) & (values > 0)).all():
        raise ValueError("Historique rejeté : dates en double ou clôtures manquantes, non finies ou non positives.")
    clean = pd.DataFrame({"close": values.to_numpy(dtype=float)}, index=pd.DatetimeIndex(dates, name="date"))
    if "available_at" in frame:
        if not frame["available_at"].str.contains(r"(?:Z|[+-]\d\d:\d\d)$", regex=True).fillna(False).all():
            raise ValueError("L’horodatage available_at doit inclure son fuseau.")
        known = pd.to_datetime(frame["available_at"], format="ISO8601", utc=True)
        if (known.dt.tz_localize(None).dt.normalize() < dates - pd.Timedelta(days=1)).any():
            raise ValueError("Disponibilité incompatible avec la date de clôture.")
        clean["available_at"] = known.array
    return clean.sort_index()


def atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        file.write(content)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def save_json(path, value):
    atomic(path, json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def load_json(path, default=None):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def closed_frame(frame, spec, cutoff):
    if frame.empty:
        return frame, pd.DatetimeIndex([])
    market = spec["calendar"]
    latest_day = cutoff.astimezone(PARIS).date()
    days = dates_and_closes(market, min(frame.index[0].date(), latest_day - timedelta(days=375)), latest_day)
    # Les dates des fournisseurs peuvent aller au-delà de la coupure.
    # Les observations en dehors d’une séance déclarée sont écartées.
    ready = days.reindex(frame.index)
    if "available_at" in frame:
        published = frame["available_at"]
        ready = ready.where(published.isna() | ready.ge(published), published).where(ready.notna())
    expected = days.loc[days.le(cutoff)].index
    if len(days) and spec.get("expected_calendar"):
        publication_days = dates_and_closes(spec["expected_calendar"], days.index[0], latest_day)
        until = spec.get("expected_calendar_until")
        if until:
            legacy = expected[expected <= pd.Timestamp(until)].intersection(publication_days.index)
            expected = legacy.union(expected[expected > pd.Timestamp(until)])
        else:
            expected = expected.intersection(publication_days.index)
    return frame.loc[ready.le(cutoff)], expected


# Une publication décalée de quelques séances est normale pour certaines sources.
# Au-delà, la série peut changer le classement et rend le signal incomplet.
MAX_STALE_SESSIONS = 3


def observations(frame, spec, cutoff):
    if frame.empty:
        return pd.Series(dtype=float), ["Historique indisponible"]
    closed, expected = closed_frame(frame, spec, cutoff)
    prices = closed["close"]
    latest_day = cutoff.astimezone(PARIS).date()
    if prices.empty:
        return prices, ["Aucune clôture disponible à cette date"]
    window = pd.Timestamp(latest_day) - pd.DateOffset(months=12, days=8)
    required = expected[expected >= window]
    issues = []
    if len(expected) and prices.index[-1] < expected[-1]:
        lag = len(expected[expected > prices.index[-1]])
        if lag > MAX_STALE_SESSIONS:
            issues.append(
                f"Cours périmés : {lag} séances attendues sans nouvelle clôture "
                f"(dernière le {prices.index[-1].date()}, attendue le {expected[-1].date()})"
            )
    if len(required):
        missing = required[(required >= prices.index[0]) & (required <= prices.index[-1])].difference(prices.index)
        if len(missing):
            issues.append(f"{len(missing)} clôture(s) manquante(s) depuis {window.date()}, dont le {missing[-1].date()}")
    extreme = prices.pct_change().loc[window:]
    if ((extreme > .8) | (extreme < -.55)).any():
        issues.append("Variation quotidienne atypique à vérifier")
    return prices, issues

