"""Classement et statut des enveloppes."""

RULES = {
    "PEA": {"months": (3, 6, 12), "alpha": .25, "delay": 1},
    "PER": {"months": (6, 9, 12), "alpha": 0, "delay": 2},
    "CTO": {"months": (1, 3, 6, 12), "alpha": 0, "delay": 1},
}


def score_for(raw, volatility, alpha):
    if raw is None:
        return None
    if not alpha:
        return raw
    return raw / volatility ** alpha if volatility and volatility > 0 else None


def exclusions(metrics, score, threshold=None, compare_refuge=False):
    reasons = []
    raw = metrics["raw"]
    if raw is None:
        reasons.append("Douze mois d’historique requis")
    elif raw <= 0:
        reasons.append("Momentum brut inférieur ou égal à zéro")
    if metrics["mm200"] is None:
        reasons.append("MM200 indisponible")
    elif metrics["gap"] <= 0:
        reasons.append("Cours inférieur ou égal à la MM200")
    if raw is not None and score is None:
        reasons.append("Volatilité inutilisable")
    if compare_refuge:
        if threshold is None:
            reasons.append("Composite IB01 indisponible")
        elif score is not None and score <= threshold:
            reasons.append("Score inférieur ou égal à celui d’IB01")
    return reasons


def classify(envelope, rows, refuge):
    alpha = RULES[envelope]["alpha"]
    threshold = refuge["metrics"]["raw"] if envelope == "CTO" else None
    issues = []
    for row in rows:
        m = row["metrics"]
        row["score"] = score_for(m["raw"], m["volatility"], alpha)
        row["reasons"] = exclusions(m, row["score"], threshold, envelope == "CTO")
        if m["raw"] is None or m["mm200"] is None or row["score"] is None:
            row["issues"].extend(reason for reason in row["reasons"] if reason in (
                "Douze mois d’historique requis", "MM200 indisponible", "Volatilité inutilisable"))
        row["issues"] = list(dict.fromkeys(row["issues"]))
        row["eligible"] = None if row["issues"] or (envelope == "CTO" and refuge["issues"]) else not row["reasons"]
        if row["issues"]:
            issues.append(row["name"])
    rows.sort(key=lambda row: (row["score"] is None, -(row["score"] or 0)))
    if envelope == "CTO" and (refuge["issues"] or threshold is None):
        issues.append(refuge["name"])
    refuge.update(score=threshold, eligible=None, reasons=["Refuge"], role="refuge")
    winner = None if issues else next((row for row in rows if row["eligible"]), refuge)
    return {
        "rows": [*rows, refuge], "winner": winner["id"] if winner else None,
        "issues": issues, "threshold": threshold,
        "reason": ("Signal incomplet" if issues else "Aucun candidat admissible" if winner is refuge
                   else "Meilleur score admissible"),
    }

