"""Résolution des séries et construction des résultats consultables."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import RLock

import pandas as pd
import yaml

from . import sources
from .data import (PARIS, UTC, atomic, calendar, closed_frame, execution,
                   load_json, observations, resolve_date, save_json, validate)
from .indicators import MA_WINDOWS, metrics, portfolio
from .strategy import RULES, STRATEGY, classify, selection_rules


class Dashboard:
    def __init__(self, root):
        self.root = root
        self.config = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8"))
        self.specs = self.config["sources"]
        self.paths = {name: root / "data" / name for name in ("manual", "cache", "signals")}
        self.lock = RLock()
        self.refresh_lock = RLock()
        self.intraday = {}
        self.live_refresh_at = None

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

    def refresh(self, recent=False):
        now = datetime.now().astimezone()
        timestamp = now.isoformat()

        exact_tails = {spec["exact_tail"] for spec in self.specs.values() if "exact_tail" in spec}

        def run(item):
            key, spec = item
            try:
                with self.lock:
                    old, _ = self.load_series(key, include_manual=False)
                incremental = recent and (len(old) >= 275 or key in exact_tails)
                frame, raw, source = sources.download(spec, now, recent=incremental)
                payload = frame.to_csv(index_label="date", date_format="%Y-%m-%d").encode("utf-8") if "available_at" not in frame else frame.to_csv(index_label="date").encode("utf-8")
                downloaded = validate(payload)
                with self.lock:
                    clean, _ = closed_frame(downloaded, spec, now)
                    if spec["provider"] == "yahoo":
                        today = pd.Timestamp(quote_day(spec, now))
                        if today in downloaded.index and market_open(spec, now):
                            self.intraday[key] = (today, float(downloaded.at[today, "close"]), timestamp)
                        else:
                            self.intraday.pop(key, None)
                    if clean.empty:
                        if key in self.intraday:
                            return key, {"ok": True, "message": source + " · cours en séance"}
                        raise ValueError("Aucune clôture complète reçue")
                    payload = clean.to_csv().encode("utf-8")
                    if len(old) and (clean.index[-1] < old.index[-1] or
                                     (not incremental and len(clean) < 200 and len(old) >= 200)):
                        if key in self.intraday:
                            return key, {"ok": True, "message": source + " · cours en séance"}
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

        with self.refresh_lock:
            previous = load_json(self.paths["cache"] / "refresh.json", {})
            if recent and self.live_refresh_at and (now - self.live_refresh_at).total_seconds() < 60:
                return previous.get("sources", {})
            jobs = ((key, spec) for key, spec in self.specs.items() if spec["provider"] not in {"csv", "basket"})
            with ThreadPoolExecutor(max_workers=6) as pool:
                report = dict(pool.map(run, jobs))
            self.live_refresh_at = now
            save_json(self.paths["cache"] / "refresh.json", {"time": timestamp, "sources": report})
        return report

    def chart_preferences(self):
        return load_json(self.paths["manual"] / "chart_preferences.json", {})

    def set_chart_preference(self, envelope, asset_id, periods):
        group = self.config["envelopes"].get(envelope)
        if not group or asset_id not in {a["id"] for a in [*group["assets"], group["refuge"]]}:
            raise ValueError("Actif ou enveloppe inconnue.")
        if periods is not None and (not isinstance(periods, list) or
                                    any(type(period) is not int or period not in MA_WINDOWS for period in periods)):
            raise ValueError("Moyennes mobiles invalides.")
        with self.lock:
            preferences = self.chart_preferences()
            key = f"{envelope}/{asset_id}"
            if periods is None:
                preferences.pop(key, None)
            else:
                preferences[key] = sorted(set(periods))
            save_json(self.paths["manual"] / "chart_preferences.json", preferences)

    def load_series(self, key, include_manual=True, manual_before=None):
        frames, metadata = [], {}
        for kind in (("cache", "manual") if include_manual else ("cache",)):
            folder = self.paths[kind]
            file = folder / f"{key}.csv"
            if file.exists():
                frame = validate(file.read_bytes())
                if kind == "manual" and manual_before is not None:
                    frame = frame.loc[frame.index < pd.Timestamp(manual_before)]
                if frame.empty:
                    continue
                details = load_json(folder / f"{key}.json", {"source": kind})
                if frames:
                    details = {**details, "source": details["source"] + " / " + metadata["source"]}
                metadata = details
                frames.append(frame)
        if not frames:
            return pd.DataFrame(), {}
        # Un import peut réparer une seule date sans remplacer le reste de l'historique.
        combined = pd.concat(frames).sort_index(kind="stable")
        return combined.loc[~combined.index.duplicated(keep="last")], metadata

    def eafe_at(self, cutoff, historical, manual_before=None):
        cached, metadata = self.load_series("eafe", manual_before=manual_before)
        local = sources.eafe_local()
        if not local.empty and manual_before is not None:
            local = local.loc[local.index < pd.Timestamp(manual_before)]
        if not local.empty:
            # L'export Finance est prioritaire pour ses dates. Le cache prolonge la série.
            cached = pd.concat([cached, local]).sort_index(kind="stable")
            cached = cached.loc[~cached.index.duplicated(keep="last")]
            metadata = {**metadata, "source": "MSCI · export Finance et cache officiel"}
        if not cached.empty:
            cached = cached.loc[sources.EAFE_START:]
        official, issues = observations(cached, self.specs["eafe"], cutoff)
        if historical:
            french = sources.french_ex_us()
            if not french.empty:
                proxy, _ = closed_frame(french, self.specs["eafe"], cutoff)
                if not proxy.empty:
                    if cutoff.date().isoformat() < sources.EAFE_START:
                        return proxy["close"], {
                            "source": "Kenneth French · Developed ex US (proxy USD)",
                            "ticker": "Developed ex US", "adjustment": "Indice reconstruit",
                            "warning": "Proxy historique : rendement de marché Mkt-RF + RF."}, []
                    if not official.empty and official.index[0] == pd.Timestamp(sources.EAFE_START):
                        series = proxy["close"] * (official.iloc[0] / proxy["close"].iloc[-1])
                        official = pd.concat([series, official])
                        metadata = {**metadata, "warning": "Kenneth French avant le 29/12/2000, puis MSCI officiel."}
        return official, metadata, issues

    def series_at(self, key, cutoff, memo, live=False):
        if key in memo:
            return memo[key]
        spec = self.specs[key]
        if spec["provider"] == "basket":
            parts = {part: self.series_at(part, cutoff, memo, live) for part in spec["components"]}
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
                intraday_times = [info["intraday_at"] for _, info, _ in parts.values() if info.get("intraday_at")]
                info = {"source": "Panier synthétique"}
                if intraday_times:
                    info["intraday_at"] = min(intraday_times)
                result = portfolio(aligned, spec["components"], dates), info, issues
        else:
            manual_before = quote_day(spec, cutoff) if live else None
            frame, info = self.load_series(key, manual_before=manual_before)
            if spec["provider"] == "msci":
                local = sources.msci_local(spec["ticker"])
                if manual_before is not None and not local.empty:
                    local = local.loc[local.index < pd.Timestamp(manual_before)]
                if not local.empty:
                    frame = pd.concat([frame, local]).sort_index(kind="stable")
                    frame = frame.loc[~frame.index.duplicated(keep="last")]
                    info = {**info, "source": "MSCI · export Finance et cache officiel"}
            prices, issues = observations(frame, spec, cutoff)
            live_key = key
            if (tail := spec.get("exact_tail")) and not prices.empty:
                secondary, _ = self.load_series(tail, manual_before=manual_before)
                closed, _ = closed_frame(secondary, self.specs[tail], cutoff)
                if not closed.empty and same_index_levels(prices, closed["close"]):
                    live_key = tail
                    appended = closed.loc[closed.index > prices.index[-1], ["close"]]
                    if not appended.empty:
                        merged = pd.concat([prices.to_frame("close"), appended])
                        prices, issues = observations(merged, spec, cutoff)
                        info = {**info, "source": "FRED · Nasdaq / Yahoo Finance",
                                "warning": "Historique XNDX FRED prolongé par le même indice chez Yahoo Finance."}
            if live and live_key in self.intraday and market_open(self.specs[live_key], cutoff):
                day, value, timestamp = self.intraday[live_key]
                if (day.date() == manual_before and datetime.fromisoformat(timestamp) <= cutoff and
                        (prices.empty or day > prices.index[-1])):
                    prices = pd.concat([prices, pd.Series([value], index=[day])])
                    info = {**info, "intraday_at": timestamp,
                            "source": "FRED · Nasdaq / Yahoo Finance" if live_key != key else "Yahoo Finance"}
            result = prices, info, issues
        memo[key] = result
        return result

    def asset_row(self, asset, envelope, day, cutoff, mode, memo, charts, is_refuge=False):
        target = asset["signal"]
        key = target
        live = mode == "current"
        rules = selection_rules(envelope, asset)
        minimum = max(period for period in rules["trend"] if period is not None)
        if key == "eafe":
            prices, metadata, issues = self.eafe_at(cutoff, mode == "historical", day if live else None)
        else:
            prices, metadata, issues = self.series_at(key, cutoff, memo, live)
        if asset.get("alternative"):
            alternative = asset["alternative"]
            other, details, warnings = self.series_at(alternative, cutoff, memo, live)
            if (not warnings and has_history(other, day, minimum, live) and
                    (issues or not has_history(prices, day, minimum, live)
                     or other.index[-1] > prices.index[-1])):
                key, prices, metadata, issues = alternative, other, details, warnings
        proxy = asset.get("proxy")
        candidate = None
        if proxy:
            proxy_spec = self.specs[proxy]
            source_id = f"{proxy_spec['provider']}:{proxy_spec['ticker']}:{proxy_spec['adjusted']}"
            approved = self.approvals().get(target) == source_id
            other, details, warnings = self.series_at(proxy, cutoff, memo, live)
            # Une autorisation Yahoo ne couvre pas un futur import CSV privé.
            proxy_source_ok = details.get("source", "").startswith("Yahoo Finance")
            needs_proxy = issues or not has_history(prices, day, minimum, live)
            if needs_proxy or approved:
                candidate = {**proxy_spec, "id": proxy, "target": target, "approved": approved,
                             "has_history": len(other) > 0}
                if needs_proxy and approved and proxy_source_ok and not warnings and has_history(other, day, minimum, live):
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
        compare_months = () if is_refuge and envelope != "CTO" else rules["months"]
        m = metrics(prices, day, compare_months, anchor_to_quote=live)
        if envelope == "CTO":
            # Le douzième mois contrôle la couverture, les trois scores sont calculés séparément.
            m["raw"] = None
        if asset["support"] is None:
            base = {"ticker": "", "currency": "", "calendar": None}
            support, support_info, support_issues = pd.Series(dtype=float), {}, ["Support UCITS à sélectionner"]
        else:
            base = self.specs[asset["support"]]
            support, support_info, support_issues = self.series_at(asset["support"], cutoff, memo, live)
        chart_ids = {"signal": f"{asset['id']}:signal", "support": f"{asset['id']}:support"}
        for label, series, description, details in (("signal", prices, spec, metadata),
                                                      ("support", support, base, support_info)):
            charts[chart_ids[label]] = {"points": chart_points(series), "meta": {**description, **details}}
        return {**asset, "signal_meta": {**spec, **metadata, "id": key}, "support_meta": {**base, **support_info},
                "proxy_used": key == proxy, "proxy_option": candidate, "retrospective": retrospective,
                "metrics": m, "selection_rules": rules, "issues": warnings, "support_issues": support_issues,
                "chart_ids": chart_ids,
                "components": [{**self.specs[part], "weight": weight}
                               for part, weight in spec.get("components", {}).items()]}

    def calculate(self, mode, requested, now, include_bitcoin=True):
        include_bitcoin = mode != "historical" or include_bitcoin
        day, cutoff = resolve_date(mode, requested, now)
        with self.lock:
            envelopes, memo, charts = {}, {}, {}
            for name, assets in self.config["envelopes"].items():
                rows = [self.asset_row(asset, name, day, cutoff, mode, memo, charts)
                        for asset in assets["assets"]
                        if asset["id"] != "cto-btc" or include_bitcoin]
                refuge = self.asset_row(assets["refuge"], name, day, cutoff, mode, memo, charts, True)
                result = classify(name, rows, refuge)
                winner = next((row for row in result["rows"] if row["id"] == result["winner"]), None)
                if mode == "official" and winner:
                    result["execution"], result["market_execution"] = execution(
                        day, RULES[name]["delay"], winner["support_meta"]["calendar"] or "WEEKDAY")
                    if winner["support"] is None:
                        result["market_execution"] = None
                envelopes[name] = result
            refresh = load_json(self.paths["cache"] / "refresh.json", {})
            result = {"mode": mode, "day": day.isoformat(), "cutoff": cutoff.isoformat(), "rules": RULES, "strategy": STRATEGY,
                      "refresh": refresh, "envelopes": envelopes, "charts": charts,
                      "include_bitcoin": include_bitcoin,
                      "chart_preferences": self.chart_preferences()}
            if mode == "official":
                self.archive(result)
        return result

    def archive_path(self, day):
        return self.paths["signals"] / f"{day}-{STRATEGY.lower()}-btc.json"

    def archive(self, result):
        path = self.archive_path(result["day"])
        old = load_json(path, {})
        archived = old.get("envelopes", {})
        charts = old.get("charts", {})
        for envelope, value in result["envelopes"].items():
            if envelope not in archived or archived[envelope]["winner"] is None:
                archived[envelope] = value
                for row in value["rows"]:
                    for key in row["chart_ids"].values():
                        charts[key] = result["charts"][key]
        snapshot = {key: value for key, value in result.items() if key != "chart_preferences"}
        save_json(path, {**snapshot, "envelopes": archived, "charts": charts})


def has_history(prices, day, minimum, live):
    if len(prices) < minimum:
        return False
    anchor = prices.index[-1] if live else pd.Timestamp(day)
    return prices.index[0] <= anchor - pd.DateOffset(months=12)


def same_index_levels(primary, secondary):
    overlap = pd.concat([primary, secondary], axis=1, join="inner").tail(5)
    return not overlap.empty and (overlap.iloc[:, 1].div(overlap.iloc[:, 0]).sub(1).abs() <= .0001).all()


def quote_day(spec, now):
    return now.astimezone(UTC if spec["calendar"] == "UTC24" else PARIS).date()


def market_open(spec, now):
    if spec["calendar"] == "UTC24":
        return True
    if spec["calendar"] in {"FX", "XAUS", "WEEKDAY"}:
        return False
    market = calendar(spec["calendar"])
    day = pd.Timestamp(quote_day(spec, now))
    return market.is_session(day) and market.session_open(day) <= now < market.session_close(day)


def chart_points(series):
    averages = {f"mm{window}": series.rolling(window).mean().to_numpy() for window in MA_WINDOWS}
    return [{"time": day.date().isoformat(), "value": float(value),
             **{key: float(values[index]) if pd.notna(values[index]) else None
                for key, values in averages.items()}}
            for index, (day, value) in enumerate(series.items())]

