"""Initialise le cache opérationnel à partir des séries identifiées de l’archive."""

from argparse import ArgumentParser
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import json

import pandas as pd

from momentum.dashboard import Dashboard
from momentum.sources import blackrock_nav



def seed(dashboard, path):
    prefix = "codex_reference_MM200/dbfinance/"
    directory = "project/Backtests rotation/sources/"
    at = datetime.now().astimezone().isoformat()
    result = {}
    with ZipFile(path) as archive:
        def save(key, frame, raw, source, note=None):
            old, _ = dashboard.load_series(key)
            if not old.empty:
                return
            csv = frame.loc[:, ["close"]].to_csv(index_label="date", date_format="%Y-%m-%d").encode("utf-8")
            dashboard.save_series(key, csv, source + " · archive Dropbox du 9 décembre", at, raw, warn=note)
            result[key] = len(frame)

        for key, spec in dashboard.specs.items():
            ticker = spec["ticker"]
            member = prefix + directory + f"{ticker}.json"
            if key == "sxle":
                member = prefix + "SXLE.json"
            if spec["provider"] != "yahoo" or member not in archive.namelist():
                continue
            raw = archive.read(member)
            data = json.loads(raw)["chart"]["result"][0]
            meta = data["meta"]
            if meta["currency"] != spec["currency"] or meta["symbol"] != ticker:
                continue
            dates = pd.to_datetime(data["timestamp"], unit="s", utc=True).tz_convert(meta["exchangeTimezoneName"]).tz_localize(None).normalize()
            values = (data["indicators"]["adjclose"][0]["adjclose"] if spec["adjusted"]
                      else data["indicators"]["quote"][0]["close"])
            save(key, pd.DataFrame({"close": values}, index=dates).dropna(), raw, "Yahoo Finance")
        raw = archive.read(prefix + "project/Indices quotidiens USD/MSCI_753837_EM_Asia_Screened_Select_USD_NTR.csv")
        save("msci", pd.read_csv(BytesIO(raw), index_col="date", parse_dates=True).rename(
            columns={"index_level_usd": "close"}), raw, "MSCI · Net Total Return USD")
        raw = archive.read(prefix + "xauusd-since-1999.csv")
        save("spot", pd.read_csv(BytesIO(raw), index_col="Date", parse_dates=True).rename(
            columns={"Rate": "close"}), raw, "CSV XAU/USD",
            "Historique XAU/USD fourni dans la référence. Actualisation par import CSV.")
        raw = archive.read(prefix + "commodity-prices.csv")
        futures = pd.read_csv(BytesIO(raw), parse_dates=["date"])
        for key in ("copper", "silver", "platinum"):
            part = futures.loc[futures["symbol"] == dashboard.specs[key]["ticker"]].set_index("date")
            # Les doublons non horodatés restent dans le fichier brut. Le contrôle
            # de couverture signale toute observation écartée sur une période calculée.
            save(key, part.loc[~part.index.duplicated(keep=False)].dropna(subset=["close"]), raw, "Yahoo Finance")
        for key, isin, product in (("bgfgold", "LU0171305526", "229332"),
                                   ("bgfenergy", "LU0171301533", "229319"),
                                   ("bgfmining", "LU0172157280", "229342")):
            raw = archive.read(prefix + directory + f"blackrock_{product}.download")
            save(key, blackrock_nav(raw, isin), raw, "BlackRock · VL de la part")
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    arguments = parser.parse_args()
    dashboard = Dashboard(Path(__file__).resolve().parent)
    for name, count in seed(dashboard, arguments.archive).items():
        print(f"{name} · {count} observations")

