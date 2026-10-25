# Lane: Guardrails + Red Team
# Classifier interface. Build everything else against this, not against Jev
# directly, so swapping in Laya later (or a rule-based fallback) doesn't
# require touching the Gate or any agent code.

from abc import ABC, abstractmethod


class Classifier(ABC):
    """Answers a yes/no or choice question about a message."""

    @abstractmethod
    def check(self, text: str, question: str) -> float:
        """Return a probability (0-1) that the answer to `question` is yes."""
        raise NotImplementedError


class RuleClassifier(Classifier):
    """Keyword-based fallback. No API calls, useful for early testing."""

    def __init__(self, flagged_keywords: list):
        self.flagged_keywords = flagged_keywords

    def check(self, text: str, question: str) -> float:
        # TODO: return 1.0 if any flagged keyword appears in text (lowercased), else 0.0
        pass


class JevClassifier(Classifier):
    """Wraps the Jev API. See https://typesafe.ai/blog/introducing-system-one-models-and-jev
    for the SDK docs — verify the current pip package name before installing."""

    def __init__(self, api_key: str):
        self.api_key = api_key

    def check(self, text: str, question: str) -> float:
        # TODO: call the Jev SDK's yes/no question type, return the probability
        pass
