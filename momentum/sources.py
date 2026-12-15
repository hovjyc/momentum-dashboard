"""Adaptateurs de téléchargement. Les erreurs remontent au registre local."""

from io import StringIO
from pathlib import Path
import json
import os
from datetime import timedelta
from xml.etree import ElementTree
import re

import pandas as pd
import requests
import yfinance as yf


def download(spec, now, recent=False):
    provider = spec["provider"]
    ticker = spec["ticker"]
    if provider == "yahoo":
        instrument = yf.Ticker(ticker)
        start = (now.date() - timedelta(days=10)).isoformat() if recent else "1998-01-01"
        history = instrument.history(start=start, end=(now.date() + timedelta(days=2)).isoformat(),
                                     auto_adjust=False, actions=False, raise_errors=True, timeout=12)
        metadata = instrument.history_metadata
        if metadata.get("currency") != spec["currency"]:
            raise ValueError(f"Devise reçue : {metadata.get('currency')}, attendue : {spec['currency']}")
        column = "Adj Close" if spec["adjusted"] else "Close"
        if column not in history or history.empty:
            raise ValueError("Série ou champ de clôture indisponible")
        out = history[[column]].dropna().rename(columns={column: "close"})
        out.index = out.index.tz_localize(None).normalize()
        return out, history.to_csv().encode("utf-8"), "Yahoo Finance"
    if provider == "xaus":
        response = requests.get(spec["download_url"], timeout=20)
        response.raise_for_status()
        document = response.json()
        points = document.get("points", [])
        if len(points) < 200:
            raise ValueError("Historique quotidien XAU/USD insuffisant")
        # XAUS indique que le dernier point de /history est la journée en cours.
        # On ne l’utilise pas comme clôture avant sa fin complète.
        completed = points[:-1]
        dates = pd.to_datetime([point["d"] for point in completed])
        prices = pd.to_numeric(pd.Series([point["c"] for point in completed]), errors="coerce")
        out = pd.DataFrame({"close": prices.to_numpy()}, index=dates)
        if document.get("currency") != spec["currency"]:
            raise ValueError("Devise du flux XAU/USD inattendue")
        return out, response.content, "XAUS · historique quotidien XAU/USD"
    if provider == "fred":
        response = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv",
                                params={"id": ticker}, timeout=15)
        response.raise_for_status()
        frame = pd.read_csv(StringIO(response.text), index_col=0, parse_dates=True, na_values=".")
        out = frame[[ticker]].dropna().rename(columns={ticker: "close"})
        return out, response.content, "FRED · Nasdaq"
    if provider == "msci":
        response = requests.get("https://app2.msci.com/products/service/index/indexmaster/getLevelDataForGraph",
                                params={"currency_symbol": "USD", "index_variant": "NETR",
                                        "start_date": "20001229" if ticker == "990300" else "19970131", "end_date": now.strftime("%Y%m%d"),
                                        "data_frequency": "DAILY", "index_codes": ticker}, timeout=15)
        response.raise_for_status()
        nodes = response.json()
        while isinstance(nodes, dict):
            key = next((name for name in ("indexes", "INDEX_LEVELS", "indexLevels", "data", "levelData")
                        if name in nodes), None)
            if key is None:
                raise ValueError("Format des données MSCI non reconnu")
            nodes = nodes[key]
        if len(nodes) == 1 and isinstance(nodes[0], dict):
            nodes = next((value for value in nodes[0].values() if isinstance(value, list)), nodes)
        frame = pd.DataFrame(nodes)
        fields = {}
        for target, names in {"date": ("calc_date", "date", "calcDate"),
                              "close": ("level_eod", "level", "indexLevel", "value")}.items():
            fields[target] = next((name for name in names if name in frame), None)
        if any(value is None for value in fields.values()):
            raise ValueError("Niveaux quotidiens MSCI absents de la réponse")
        dates = pd.to_datetime(frame[fields["date"]].astype(str), format="%Y%m%d")
        out = pd.DataFrame({"close": frame[fields["close"]].to_numpy()}, index=dates)
        return out, response.content, "MSCI · Net Total Return USD"
    if provider in {"blackrock", "euronext"}:
        response = requests.get(spec["download_url"], timeout=20)
        response.raise_for_status()
        if provider == "blackrock":
            return blackrock_nav(response.content, ticker), response.content, "BlackRock · VL de la part"
        raw = pd.DataFrame(response.json())
        dates = pd.to_datetime(raw["time"]).dt.normalize()
        values = pd.to_numeric(raw["price"])
        split = pd.Timestamp("2021-06-28")
        # Euronext publie CSH2 sans corriger le fractionnement 10:1.
        before = values.loc[dates < split]
        after = values.loc[dates >= split]
        if len(before) and len(after) and 0.08 < after.iloc[0] / before.iloc[-1] < .12:
            values = values.where(dates >= split, values / 10)
        out = pd.DataFrame({"close": values.to_numpy()}, index=pd.DatetimeIndex(dates))
        return out, response.content, "Euronext · fractionnements ajustés"
    raise ValueError("Import CSV requis")


def blackrock_nav(raw, isin):
    namespace = "urn:schemas-microsoft-com:office:spreadsheet"
    sheet = re.search(rb'<ss:Worksheet ss:Name="Historical NAVs">.*?</ss:Worksheet>', raw, re.S)
    if not sheet or isin.encode() not in raw:
        raise ValueError(f"Part ou historique introuvable : {isin}")
    xml = ElementTree.fromstring(f'<data xmlns:ss="{namespace}">'.encode() + sheet[0] + b"</data>")
    observations = []
    for row in xml.findall(f".//{{{namespace}}}Row"):
        cells = [cell.text for cell in row.findall(f".//{{{namespace}}}Data")]
        if len(cells) == 2 and cells[0] and re.match(r"^\d{2}/", cells[0]):
            date, price = cells
            observations.append((pd.to_datetime(date.replace("Sept", "Sep"), format="%d/%b/%Y"),
                                 float(price.replace(",", ""))))
    return pd.DataFrame(observations, columns=["date", "close"]).set_index("date")


EAFE_START = "2000-12-29"


def finance_file(name):
    configured = os.environ.get("MOMENTUM_FINANCE_DIR")
    roots = [Path(configured)] if configured else [
        Path.home() / "Dropbox" / "Finance", Path.home() / "Documents" / "ChatGPT" / "Finance"]
    return next((root / name for root in roots if (root / name).is_file()), None)


def eafe_local():
    path = finance_file("eafe2000.json")
    if path is None:
        return pd.DataFrame()
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if (str(document["msci_index_code"]), document["index_variant_type"],
            document["ISO_currency_symbol"]) != ("990300", "NETR", "USD"):
        raise ValueError("Le fichier EAFE local ne correspond pas à MSCI 990300 NETR USD.")
    frame = pd.DataFrame(document["indexes"]["INDEX_LEVELS"])
    dates = pd.to_datetime(frame["calc_date"].astype(str), format="%Y%m%d")
    return pd.DataFrame({"close": frame["level_eod"].to_numpy()},
                        index=pd.DatetimeIndex(dates, name="date")).sort_index().loc[EAFE_START:]


def french_ex_us():
    path = finance_file("Developed_ex_US_3_Factors_Daily.csv")
    if path is None:
        return pd.DataFrame()
    lines = [line for line in path.read_text(encoding="utf-8-sig").splitlines()
             if re.match(r"^\d{8}\s*,", line)]
    frame = pd.read_csv(StringIO("\n".join(lines)), names=["date", "market_excess", "SMB", "HML", "RF"])
    frame = frame.loc[(frame[["market_excess", "RF"]] > -99).all(axis=1)]
    dates = pd.to_datetime(frame["date"].astype(str), format="%Y%m%d")
    daily = pd.Series((frame["market_excess"] + frame["RF"]).to_numpy() / 100,
                      index=pd.DatetimeIndex(dates, name="date")).sort_index()
    return ((1 + daily.loc["1990-07-01":]).cumprod() * 100).to_frame("close").loc[
        lambda levels: levels.index < EAFE_START]
