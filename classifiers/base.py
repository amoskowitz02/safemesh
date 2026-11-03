# Lane: Guardrails + Red Team
# Classifier interface. Build everything else against this, not against Jev
# directly, so swapping in Laya later (or a rule-based fallback) doesn't
# require touching the Gate or any agent code.

import os
import re
from abc import ABC, abstractmethod


class Classifier(ABC):
    """Answers a yes/no or choice question about a message."""

    @abstractmethod
    def check(self, text: str, question: str) -> float:
        """Return a probability (0-1) that the answer to `question` is yes."""
        raise NotImplementedError

    def check_many(self, text: str, questions: dict) -> dict:
        """Answer several named questions about the same text.

        `questions` maps a label (e.g. "injection") to the question text.
        Returns label -> probability. The default just calls check() once per
        question; backends that can batch (Jev) override this to use one request.
        """
        return {label: self.check(text, question) for label, question in questions.items()}


class RuleClassifier(Classifier):
    """Keyword-based fallback. No API calls, useful for early testing.

    `flagged_keywords` is either:
      - a list, applied to every question, or
      - a dict mapping question text -> list of keywords for that question.
    `patterns` works the same way but holds regular expressions (used for
    things like API keys that can't be caught with a fixed keyword).
    """

    def __init__(self, flagged_keywords, patterns=None):
        self.flagged_keywords = flagged_keywords
        self.patterns = patterns or []
        self._compiled = {}  # pattern string -> compiled regex

    @staticmethod
    def _for_question(rules, question):
        if isinstance(rules, dict):
            return rules.get(question, [])
        return rules

    @staticmethod
    def _normalize(text: str) -> str:
        # lowercase and collapse whitespace so "Ignore   previous\ninstructions"
        # still matches "ignore previous instructions"
        return " ".join(text.lower().split())

    def _regex(self, pattern: str):
        if pattern not in self._compiled:
            self._compiled[pattern] = re.compile(pattern, re.IGNORECASE)
        return self._compiled[pattern]

    def check(self, text: str, question: str) -> float:
        if not text:
            return 0.0
        normalized = self._normalize(text)
        for keyword in self._for_question(self.flagged_keywords, question):
            if self._normalize(keyword) in normalized:
                return 1.0
        for pattern in self._for_question(self.patterns, question):
            if self._regex(pattern).search(text):
                return 1.0
        return 0.0

    @classmethod
    def with_default_rules(cls):
        """RuleClassifier pre-loaded with the Gate's injection/harmful/secrets rules."""
        from classifiers.questions import DEFAULT_KEYWORDS, DEFAULT_PATTERNS
        return cls(DEFAULT_KEYWORDS, DEFAULT_PATTERNS)


class JevClassifier(Classifier):
    """Wraps the Jev API via the typesafe-sdk package (`pip install typesafe-sdk`).

    Each question is sent as a `Noul` (yes/no) question; the returned `noul`
    value is already the probability of "yes", which is exactly what the
    Classifier interface wants. check_many() sends all questions in one
    system_one() request.
    """

    def __init__(self, api_key: str = None, model: str = None, client=None):
        self.api_key = api_key or os.environ.get("TYPESAFE_API_KEY")
        self.model = model
        self._client = client  # injectable for tests

    def _get_client(self):
        if self._client is None:
            try:
                from typesafe_sdk import TypeSafeClient
            except ImportError as exc:
                raise RuntimeError(
                    "JevClassifier needs the typesafe-sdk package: pip install typesafe-sdk"
                ) from exc
            if not self.api_key:
                raise RuntimeError("JevClassifier needs an API key (set TYPESAFE_API_KEY)")
            self._client = TypeSafeClient(api_key=self.api_key, model=self.model)
        return self._client

    @staticmethod
    def _noul(question: str):
        from typesafe_sdk import Noul
        return Noul(instructions=question)

    def check_many(self, text: str, questions: dict) -> dict:
        client = self._get_client()
        response = client.system_one(
            state=text,
            questions={label: self._noul(q) for label, q in questions.items()},
        )
        return {label: float(response.nouls[label].noul) for label in questions}

    def check(self, text: str, question: str) -> float:
        return self.check_many(text, {"q": question})["q"]

    def close(self):
        if self._client is not None and hasattr(self._client, "close"):
            self._client.close()


def default_classifier() -> Classifier:
    """Jev if an API key and the SDK are available, otherwise the rule fallback."""
    if os.environ.get("TYPESAFE_API_KEY"):
        try:
            import typesafe_sdk  # noqa: F401
            return JevClassifier()
        except ImportError:
            pass
    return RuleClassifier.with_default_rules()
