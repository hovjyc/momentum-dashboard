"""Résolution des séries et construction des résultats consultables."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import RLock

import pandas as pd
import yaml

from . import sources
from .data import atomic, calendar, closed_frame, execution, load_json, observations, resolve_date, save_json, validate
from .indicators import metrics, portfolio
from .strategy import RULES, classify


class Dashboard:
    def __init__(self, root):
        self.root = root
        self.config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
        self.specs = self.config["sources"]
        self.paths = {name: root / "data" / name for name in ("manual", "cache", "signals")}
        self.lock = RLock()
        self.refresh_lock = RLock()

    def save_series(self, key, payload, source, timestamp, raw=None, manual=False, warn=None):
        frame = validate(payload)
        destination = self.paths["manual" if manual else "cache"]
        with self.lock:
            atomic(destination / f"{key}.csv", frame.to_csv().encode("utf-8"))
            atomic(destination / f"{key}.raw", raw if raw is not None else payload)
            save_json(destination / f"{key}.json", {"source": source, "updated": timestamp, "warning": warn})

    def approvals(self):
        return load_json(self.paths["manual"] / "approvals.json", {})

    def set_approval(self, target, proxy, approved):
        with self.lock:
            spec = self.specs[proxy]
            identifier = f"{spec['provider']}:{spec['ticker']}:{spec['adjusted']}"
            approvals = self.approvals()
            if approved:
                approvals[target] = identifier
            else:
                approvals.pop(target, None)
            save_json(self.paths["manual"] / "approvals.json", approvals)

    def refresh(self):
        now = datetime.now().astimezone()
        timestamp = now.isoformat()

        def run(item):
            key, spec = item
            try:
                frame, raw, source = sources.download(spec, now)
                payload = frame.to_csv(index_label="date", date_format="%Y-%m-%d").encode("utf-8") if "available_at" not in frame else frame.to_csv(index_label="date").encode("utf-8")
                with self.lock:
                    old, _ = self.load_series(key, include_manual=False)
                    clean, _ = closed_frame(validate(payload), spec, now)
                    if clean.empty:
                        raise ValueError("Aucune clôture complète reçue")
                    payload = clean.to_csv().encode("utf-8")
                    if len(old) and (clean.index[-1] < old.index[-1] or (len(clean) < 200 and len(old) >= 200)):
                        raise ValueError("Historique reçu moins étendu que le cache")
                    if not old.empty:
                        previous = old.loc[:, ["close"]]
                        combined = pd.concat([previous, clean])
                        combined = combined.loc[~combined.index.duplicated(keep="last")].sort_index()
                        payload = combined.to_csv(index_label="date", date_format="%Y-%m-%d").encode("utf-8")
                    self.save_series(key, payload, source, timestamp, raw)
                return key, {"ok": True, "message": source}
            except Exception as error:
                message = str(error).splitlines()[0][:240] if str(error).strip() else type(error).__name__
                return key, {"ok": False, "message": message}

        with self.refresh_lock, ThreadPoolExecutor(max_workers=6) as pool:
            jobs = ((key, spec) for key, spec in self.specs.items() if spec["provider"] not in {"csv", "basket"})
            report = dict(pool.map(run, jobs))
            save_json(self.paths["cache"] / "refresh.json", {"time": timestamp, "sources": report})
        return report

    def load_series(self, key, include_manual=True):
        # Une série actualisée automatiquement prend priorité sur l’import de départ.
        kinds = ("cache", "manual") if include_manual else ("cache",)
        for kind in kinds:
            folder = self.paths[kind]
            file = folder / f"{key}.csv"
            if file.exists():
                return validate(file.read_bytes()), load_json(folder / f"{key}.json", {"source": kind})
        return pd.DataFrame(), {}

    def series_at(self, key, cutoff, memo):
        if key in memo:
            return memo[key]
        spec = self.specs[key]
        if spec["provider"] == "basket":
            parts = {part: self.series_at(part, cutoff, memo) for part in spec["components"]}
            issues = [f"{self.specs[part]['ticker']} : {issue}"
                      for part, result in parts.items() for issue in result[2]]
            if any(series.empty for series, _, _ in parts.values()):
                result = pd.Series(dtype=float), {"source": "Panier synthétique"}, issues
            else:
                daily = pd.concat({part: result[0] for part, result in parts.items()}, axis=1).sort_index()
                aligned = daily.ffill().dropna()
                # Valorisation aux dates où au moins un des quatre composants cote.
                # La dernière séance de Paris fixe la remise aux poids à la clôture.
                paris = calendar("XPAR").sessions_in_range(aligned.index[0], aligned.index[-1] + pd.offsets.MonthEnd())
                month_ends = paris.to_series().groupby(paris.to_period("M")).last()
                resets = aligned.index.searchsorted(month_ends, side="left")
                dates = aligned.index[resets[resets < len(aligned)]]
                result = portfolio(aligned, spec["components"], dates), {"source": "Panier synthétique"}, issues
        else:
            frame, info = self.load_series(key)
            prices, issues = observations(frame, spec, cutoff)
            result = prices, info, issues
        memo[key] = result
        return result

    def asset_row(self, asset, envelope, day, cutoff, mode, memo, charts, is_refuge=False):
        target = asset["signal"]
        key = target
        prices, metadata, issues = self.series_at(key, cutoff, memo)
        if asset.get("alternative"):
            alternative = asset["alternative"]
            other, details, warnings = self.series_at(alternative, cutoff, memo)
            if len(other) and (prices.empty or (not warnings and (issues or other.index[-1] > prices.index[-1]))):
                key, prices, metadata, issues = alternative, other, details, warnings
        proxy = asset.get("proxy")
        candidate = None
        if proxy:
            proxy_spec = self.specs[proxy]
            source_id = f"{proxy_spec['provider']}:{proxy_spec['ticker']}:{proxy_spec['adjusted']}"
            approved = self.approvals().get(target) == source_id
            other, details, warnings = self.series_at(proxy, cutoff, memo)
            # Une autorisation Yahoo ne couvre pas un futur import CSV privé.
            proxy_source_ok = details.get("source", "").startswith("Yahoo Finance")
            needs_proxy = prices.empty or issues or prices.index[0] > pd.Timestamp(day) - pd.DateOffset(months=12)
            if needs_proxy or approved:
                candidate = {**proxy_spec, "id": proxy, "target": target, "approved": approved,
                             "has_history": len(other) > 0}
                if needs_proxy and len(other) and approved and proxy_source_ok and not warnings:
                    key, prices, metadata, issues = proxy, other, details, warnings
        spec = self.specs[key]
        warnings = list(issues)
        launch = spec.get("launch")
        if launch and mode == "official":
            prices = prices.loc[launch:]
        elif launch and not prices.empty and prices.index[0] < pd.Timestamp(launch):
            retrospective = "Niveaux antérieurs au 06/07/2023 recalculés par MSCI."
        else:
            retrospective = None
        if launch and mode == "official":
            retrospective = None
        compare_months = () if is_refuge and envelope != "CTO" else RULES[envelope]["months"]
        m = metrics(prices, day, compare_months)
        base = self.specs[asset["support"]]
        support, support_info, support_issues = self.series_at(asset["support"], cutoff, memo)
        chart_ids = {"signal": f"{asset['id']}:signal", "support": f"{asset['id']}:support"}
        for label, series, description, details in (("signal", prices, spec, metadata),
                                                      ("support", support, base, support_info)):
            charts[chart_ids[label]] = {"points": chart_points(series), "meta": {**description, **details}}
        return {**asset, "signal_meta": {**spec, **metadata, "id": key}, "support_meta": {**base, **support_info},
                "proxy_used": key == proxy, "proxy_option": candidate, "retrospective": retrospective,
                "metrics": m, "issues": warnings, "support_issues": support_issues,
                "chart_ids": chart_ids,
                "components": [{**self.specs[part], "weight": weight}
                               for part, weight in spec.get("components", {}).items()]}

    def calculate(self, mode, requested, now):
        day, cutoff = resolve_date(mode, requested, now)
        with self.lock:
            envelopes, memo, charts = {}, {}, {}
            for name, assets in self.config["envelopes"].items():
                rows = [self.asset_row(asset, name, day, cutoff, mode, memo, charts) for asset in assets["assets"]]
                refuge = self.asset_row(assets["refuge"], name, day, cutoff, mode, memo, charts, True)
                result = classify(name, rows, refuge)
                winner = next((row for row in result["rows"] if row["id"] == result["winner"]), None)
                if mode == "official" and winner:
                    result["execution"], result["market_execution"] = execution(
                        day, RULES[name]["delay"], winner["support_meta"]["calendar"])
                envelopes[name] = result
            refresh = load_json(self.paths["cache"] / "refresh.json", {})
            result = {"mode": mode, "day": day.isoformat(), "cutoff": cutoff.isoformat(), "rules": RULES,
                      "refresh": refresh, "envelopes": envelopes, "charts": charts}
            if mode == "official":
                self.archive(result)
        return result

    def archive(self, result):
        path = self.paths["signals"] / f"{result['day']}.json"
        old = load_json(path, {})
        archived = old.get("envelopes", {})
        charts = old.get("charts", {})
        for envelope, value in result["envelopes"].items():
            if envelope not in archived or archived[envelope]["winner"] is None:
                archived[envelope] = value
                for row in value["rows"]:
                    for key in row["chart_ids"].values():
                        charts[key] = result["charts"][key]
        save_json(path, {**result, "envelopes": archived, "charts": charts})


def chart_points(series):
    averages = series.rolling(200).mean()
    return [{"time": day.date().isoformat(), "value": float(value),
             "mm200": None if pd.isna(average) else float(average)}
            for (day, value), average in zip(series.items(), averages)]

