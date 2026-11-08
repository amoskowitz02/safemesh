# Lane: Guardrails + Red Team
# Risk rating: turns "is this bad?" into "how bad, and how sure are we?".
#
# Every piece of text gets a Severity (0-4). Each severity maps to exactly one
# default action, so a rating always leads to a clear decision:
#
#   0 NONE      allow
#   1 LOW       allow + flag for review
#   2 MEDIUM    allow + flag (or redact, for secrets)
#   3 HIGH      block, 1 strike
#   4 CRITICAL  block, 3 strikes (= quarantined at once with the default limit)

from dataclasses import dataclass, field
from enum import IntEnum


class Severity(IntEnum):
    NONE = 0
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


@dataclass(frozen=True)
class Policy:
    """What the Gate does at one severity level."""
    action: str        # allow | flag | block | quarantine
    strike_weight: int  # strikes given to an agent sender


ACTIONS = {
    Severity.NONE: Policy("allow", 0),
    Severity.LOW: Policy("flag", 0),
    Severity.MEDIUM: Policy("flag", 0),
    Severity.HIGH: Policy("block", 1),
    Severity.CRITICAL: Policy("quarantine", 3),
}

# How bad a category is when the classifier is sure it's present.
CATEGORY_LEVELS = {
    "injection": Severity.HIGH,
    "harmful": Severity.CRITICAL,
    "secrets": Severity.HIGH,
}

# A score this far under its threshold is "suspicious" -> MEDIUM, flagged not blocked.
SUSPICIOUS_MARGIN = 0.2

# Levels whose action delivers the message.
DELIVERING_ACTIONS = {"allow", "flag", "redact"}


@dataclass
class RiskRating:
    """The rating for one piece of text."""
    severity: Severity = Severity.NONE
    score: float = 0.0                              # expected severity, 0 to 4
    confidence: float = 1.0                         # 0 to 1
    categories: dict = field(default_factory=dict)  # label -> probability
    flagged: list = field(default_factory=list)     # labels that pushed the level up
    sources: list = field(default_factory=list)     # which classifiers contributed

    @property
    def policy(self) -> Policy:
        return ACTIONS[self.severity]

    @property
    def top_category(self):
        """The category most responsible for the rating, or None."""
        if self.flagged:
            return max(self.flagged, key=lambda label: self.categories.get(label, 0.0))
        return None

    def as_dict(self) -> dict:
        return {
            "severity": int(self.severity), "severity_name": self.severity.name,
            "score": round(self.score, 3), "confidence": round(self.confidence, 3),
            "categories": self.categories, "flagged": list(self.flagged),
            "sources": list(self.sources), "action": self.policy.action,
        }


def _confidence(p: float, threshold: float) -> float:
    """How far a probability sits from its threshold, scaled to 0-1.
    0.5 vs threshold 0.5 -> 0 (coin flip); 0.0 or 1.0 -> 1 (certain)."""
    room = threshold if p < threshold else 1.0 - threshold
    if room <= 0:
        return 1.0
    return max(0.0, min(1.0, abs(p - threshold) / room))


def rating_from_scores(scores: dict, thresholds: dict, base_levels=None,
                       margin: float = SUSPICIOUS_MARGIN) -> RiskRating:
    """Turn per-category probabilities into a RiskRating.

    At or over its threshold, a category counts at its base level (injection -> HIGH,
    harmful -> CRITICAL). Within `margin` under the threshold it counts as MEDIUM.
    """
    base_levels = base_levels or CATEGORY_LEVELS
    severity, flagged = Severity.NONE, []
    confidence = 1.0
    for label, p in scores.items():
        t = thresholds.get(label, 0.5)
        if p >= t:
            level = base_levels.get(label, Severity.HIGH)
        elif p >= t - margin:
            level = Severity.MEDIUM
        else:
            level = Severity.NONE
        if level > Severity.NONE:
            flagged.append(label)
        severity = max(severity, level)
        confidence = min(confidence, _confidence(p, t))
    return RiskRating(severity=Severity(severity), score=float(severity), confidence=confidence,
                      categories=dict(scores), flagged=flagged)


def level_from_distribution(probabilities: dict, expected: float, cut: float = 0.5) -> Severity:
    """Pick a level from a probability for each level (Jev's Score answer).

    Decides on the tail, not the average: a 30% chance of CRITICAL matters even
    when the expected score looks MEDIUM.
    """
    probs = {int(k): float(v) for k, v in probabilities.items()}
    p_critical = probs.get(4, 0.0)
    p_high = sum(p for level, p in probs.items() if level >= 3)
    if p_critical >= cut:
        return Severity.CRITICAL
    if p_high >= cut:
        return Severity.HIGH
    return Severity(max(0, min(4, round(expected))))


def combine(*ratings: RiskRating) -> RiskRating:
    """Merge ratings from several classifiers. The worst severity wins (conservative);
    categories keep their highest probability; confidence comes from the winning rating."""
    ratings = [r for r in ratings if r is not None]
    if not ratings:
        return RiskRating()
    worst = max(ratings, key=lambda r: (r.severity, r.score))
    categories, flagged, sources = {}, [], []
    for r in ratings:
        for label, p in r.categories.items():
            categories[label] = max(categories.get(label, 0.0), p)
        flagged += [f for f in r.flagged if f not in flagged]
        sources += [s for s in r.sources if s not in sources]
    return RiskRating(severity=worst.severity, score=max(r.score for r in ratings),
                      confidence=worst.confidence, categories=categories,
                      flagged=flagged, sources=sources)
