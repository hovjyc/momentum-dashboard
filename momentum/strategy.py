"""Classement et statut des enveloppes."""

from .indicators import intermediate_momentum


STRATEGY = "I3"
CTO_VOTERS = (8, 9, 10)
RULES = {
    "PEA": {"months": (2, 3, 6, 12), "alpha": .25, "delay": 1, "trend": (21, 175)},
    # Union des horizons pour le tableau ; les composites utilisent les familles.
    "PER": {"months": (2, 3, 6, 9, 12), "delay": 2, "families": {
        "index": {"months": (2, 3, 6, 12), "alpha": .25, "trend": (21, 175)},
        "sector": {"months": (6, 9, 12), "alpha": 0, "trend": (15, 225)},
    }},
    "CTO": {"months": (1, *CTO_VOTERS, 12), "voters": CTO_VOTERS,
            "alpha": 0, "delay": 1, "trend": (40, 275)},
}


def selection_rules(envelope, asset):
    return (RULES["PER"]["families"][asset.get("family", "sector")]
            if envelope == "PER" else RULES[envelope])


def score_for(raw, volatility, alpha):
    if raw is None:
        return None
    if not alpha:
        return raw
    return raw / volatility ** alpha if volatility and volatility > 0 else None


def trend_values(metrics, trend):
    short, long = trend
    return metrics["price" if short is None else f"mm{short}"], metrics[f"mm{long}"]


def exclusions(metrics, score, threshold=None, compare_refuge=False, trend=(None, 200)):
    reasons = []
    raw = metrics["raw"]
    if raw is None:
        reasons.append("Douze mois d’historique requis")
    elif raw <= 0:
        reasons.append("Momentum brut inférieur ou égal à zéro")
    short, long = trend
    left, right = trend_values(metrics, trend)
    left_label = "Cours" if short is None else f"MM{short}"
    if left is None or right is None:
        reasons.extend(f"{label} indisponible" for value, label in
                       ((left, left_label), (right, f"MM{long}")) if value is None)
    elif left <= right:
        comparison = "inférieur ou égal" if short is None else "inférieure ou égale"
        reasons.append(f"{left_label} {comparison} à la MM{long}")
    if raw is not None and score is None:
        reasons.append("Volatilité inutilisable")
    if compare_refuge:
        if threshold is None:
            reasons.append("Composite IB01 indisponible")
        elif score is not None and score <= threshold:
            reasons.append("Score inférieur ou égal à celui d’IB01")
    return reasons


def classify(envelope, rows, refuge):
    if envelope == "PER":
        return classify_per(rows, refuge)
    if envelope == "CTO":
        return classify_cto(rows, refuge)
    rules = RULES[envelope]
    issues = []
    for row in rows:
        m = row["metrics"]
        row["score"] = score_for(m["raw"], m["volatility"], rules["alpha"])
        row["reasons"] = exclusions(m, row["score"], trend=rules["trend"])
        if m["raw"] is None or None in trend_values(m, rules["trend"]) or row["score"] is None:
            row["issues"].extend(reason for reason in row["reasons"] if
                                 (reason.endswith(" indisponible") and reason != "Composite IB01 indisponible")
                                 or reason in ("Douze mois d’historique requis", "Volatilité inutilisable"))
        row["issues"] = list(dict.fromkeys(row["issues"]))
        row["eligible"] = None if row["issues"] else not row["reasons"]
        if row["issues"]:
            issues.append(row["name"])
    rows.sort(key=lambda row: (row["score"] is None, -(row["score"] or 0)))
    refuge.update(score=None, eligible=None, reasons=["Refuge"], role="refuge")
    winner = None if issues else next((row for row in rows if row["eligible"]), refuge)
    return {
        "rows": [*rows, refuge], "winner": winner["id"] if winner else None,
        "issues": issues, "threshold": None,
        "reason": ("Signal incomplet" if issues else "Aucun candidat admissible" if winner is refuge
                   else "Meilleur score admissible"),
    }


def classify_per(rows, refuge):
    """Présélections indépendantes, puis rendement réalisé entre t−12 et t−6."""
    issues = []
    for row in rows:
        rules = selection_rules("PER", row)
        m = row["metrics"]
        row["family"] = row.get("family", "sector")
        row["selection_rules"] = rules
        row["preselection_score"] = score_for(m["raw"], m["volatility"], rules["alpha"])
        row["reasons"] = exclusions(m, row["preselection_score"], trend=rules["trend"])
        m["intermediate"] = intermediate_momentum(m)
        row["score"] = m["intermediate"]["value"]
        if row["score"] is None:
            row["reasons"].append("Momentum intermédiaire indisponible")
        row["issues"].extend(reason for reason in row["reasons"] if
                             reason.endswith(" indisponible") or reason in
                             ("Douze mois d’historique requis", "Volatilité inutilisable"))
        row["issues"] = list(dict.fromkeys(row["issues"]))
        row["eligible"] = None if row["issues"] else not row["reasons"]
        row.update(finalist=False, final_rank=None)
        if row["issues"]:
            issues.append(row["name"])
    # max conserve le premier élément en cas d'égalité : ordre de configuration.
    indices = [row for row in rows if row["family"] == "index" and row["eligible"]]
    best_index = max(indices, key=lambda row: row["preselection_score"], default=None)
    for row in rows:
        row["finalist"] = bool(row["eligible"] and (row["family"] == "sector" or row is best_index))
        if row["eligible"] and not row["finalist"]:
            row["reasons"].append("Indice admissible non retenu à la présélection")
    finalists = sorted((row for row in rows if row["finalist"]), key=lambda row: -row["score"])
    for rank, row in enumerate(finalists, 1):
        row["final_rank"] = rank
    rows = sorted(rows, key=lambda row: (not row["finalist"], row["final_rank"] or 0))
    refuge.update(score=None, preselection_score=None, eligible=None, finalist=False,
                  final_rank=None, reasons=["Refuge"], role="refuge")
    winner = None if issues else (finalists[0] if finalists else refuge)
    return {"rows": [*rows, refuge], "winner": winner["id"] if winner else None,
            "issues": issues, "threshold": None,
            "preselected_index": best_index["id"] if best_index else None,
            "reason": "Signal incomplet" if issues else "Aucun candidat admissible" if winner is refuge
            else "Meilleur momentum intermédiaire (t−12 → t−6 mois)"}



def cto_composites(metrics):
    def value(month):
        return metrics["returns"].get(month, {}).get("value")

    first = value(1)
    scores = {}
    for month in CTO_VOTERS:
        last = value(month)
        scores[month] = (first + last) / 2 if first is not None and last is not None else None
    return scores


def classify_cto(rows, refuge):
    thresholds = cto_composites(refuge["metrics"])
    if any(value is None for value in thresholds.values()):
        refuge["issues"].append("Composites IB01 indisponibles")
    for row in [*rows, refuge]:
        row.update(scores=cto_composites(row["metrics"]), ranks={}, votes=0, reasons=[], voter_reasons={}, score=None)
    refuge.update(eligible=None, reasons=["Refuge"], role="refuge")
    for row in rows:
        m = row["metrics"]
        full_year = m["returns"].get(12, {}).get("start") is not None
        for month, score in row["scores"].items():
            check = {**m, "raw": score if full_year else None}
            reasons = exclusions(check, score, thresholds[month], True, RULES["CTO"]["trend"])
            row["voter_reasons"][month] = reasons
            if reasons:
                row["reasons"].append(f"1/{month} · " + " · ".join(reasons))
            row["ranks"][month] = None
        if full_year and None in trend_values(m, RULES["CTO"]["trend"]):
            row["issues"].append("Historique insuffisant pour les moyennes mobiles du CTO")
    issues = [row["name"] for row in [*rows, refuge] if row["issues"]]
    penalty = len(rows) + 2
    for month in CTO_VOTERS:
        eligible = sorted(
            (row for row in rows if not row["issues"] and
             not row["voter_reasons"][month]),
            key=lambda row: -row["scores"][month],
        )
        for rank, row in enumerate([*eligible, refuge], 1):
            row["ranks"][month] = rank
        if not issues:
            (eligible[0] if eligible else refuge)["votes"] += 1
    for row in [*rows, refuge]:
        row["rank_mean"] = sum(rank if rank is not None else penalty
                               for rank in row["ranks"].values()) / len(CTO_VOTERS)
    for row in rows:
        row["eligible"] = None if row["issues"] or refuge["issues"] else any(
            rank is not None for rank in row["ranks"].values())
    ranked = sorted([*rows, refuge], key=lambda row: (-row["votes"], row["rank_mean"]))
    winner = None if issues else ranked[0]
    return {"rows": ranked, "winner": winner["id"] if winner else None,
            "issues": issues, "thresholds": thresholds,
            "reason": "Signal incomplet" if issues else "Vainqueur du vote CTO"}
