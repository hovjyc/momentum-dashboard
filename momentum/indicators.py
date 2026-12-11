"""Calculs sur les observations natives, ordonnées par date."""

import numpy as np
import pandas as pd


def metrics(prices, day, horizons, annualization=252):
    """Le dernier cours et les ancres sont recherchés indépendamment."""
    day = pd.Timestamp(day)
    prices = prices.loc[:day]
    if prices.empty:
        return {"date": None, "price": None, "mm200": None, "gap": None,
                "volatility": None, "raw": None, "returns": {}}
    last_date, last_price = prices.index[-1], float(prices.iloc[-1])
    average = float(prices.iloc[-200:].mean()) if len(prices) >= 200 else None
    volatility = None
    if len(prices) >= 64:
        volatility = float(np.diff(np.log(prices.iloc[-64:])).std(ddof=1) * np.sqrt(annualization))
    returns = {}
    for months in horizons:
        target = day - pd.DateOffset(months=months)
        ix = prices.index.searchsorted(target, side="right") - 1
        start = float(prices.iloc[ix]) if ix >= 0 else None
        returns[months] = {
            "target": target.date().isoformat(),
            "start_date": prices.index[ix].date().isoformat() if ix >= 0 else None,
            "start": start, "end_date": last_date.date().isoformat(), "end": last_price,
            "value": last_price / start - 1 if start is not None else None,
        }
    values = [item["value"] for item in returns.values()]
    return {
        "date": last_date.date().isoformat(), "price": last_price, "mm200": average,
        "gap": last_price / average - 1 if average is not None else None,
        "volatility": volatility,
        "raw": float(np.mean(values)) if values and None not in values else None,
        "returns": returns,
    }


def portfolio(prices, weights, reset_dates, base=100.0):
    """Valorise les positions, puis rétablit les poids aux dates de rééquilibrage."""
    if prices.empty:
        return pd.Series(dtype=float, name="Mining")
    targets = np.asarray([weights[column] for column in prices.columns])
    holdings = targets * base
    output = [base]
    reset_dates = set(reset_dates)
    for day, relatives in prices.div(prices.shift()).iloc[1:].iterrows():
        holdings *= relatives.to_numpy()
        total = holdings.sum()
        output.append(total)
        if day in reset_dates:
            holdings = targets * total
    return pd.Series(output, index=prices.index, name="Mining")

