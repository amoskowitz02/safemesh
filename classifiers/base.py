# Lane: Guardrails + Red Team
# Classifier interface. Build everything else against this, not against Jev
# directly, so swapping in Laya later (or a rule-based fallback) doesn't
# require touching the Gate or any agent code.

import os
import re
from abc import ABC, abstractmethod

try:  # pick up TYPESAFE_API_KEY from a local .env file, if python-dotenv is installed
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from guardrails.rating import RiskRating, Severity, combine, level_from_distribution, rating_from_scores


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

    def rate(self, text: str, questions: dict, thresholds: dict) -> RiskRating:
        """Rate how risky `text` is (severity 0-4).

        Default: score each question with check_many() and turn the probabilities
        into a level (see guardrails.rating.rating_from_scores). Subclasses add
        their own signals on top.
        """
        rating = rating_from_scores(self.check_many(text, questions), thresholds)
        rating.sources = [type(self).__name__]
        return rating


class RuleClassifier(Classifier):
    """Keyword-based fallback. No API calls, useful for early testing.

    `flagged_keywords` is either:
      - a list, applied to every question, or
      - a dict mapping question text -> list of keywords for that question.
    `patterns` works the same way but holds regular expressions (used for
    things like API keys that can't be caught with a fixed keyword).
    `escalations` adjust the risk rating: a list of
    (severity, label, keywords, patterns) - if any keyword/pattern matches, the
    rating is raised to at least that severity for that label.
    """

    def __init__(self, flagged_keywords, patterns=None, escalations=None):
        self.flagged_keywords = flagged_keywords
        self.patterns = patterns or []
        self.escalations = escalations or []
        self._compiled = {}  # pattern string -> compiled regex

    @staticmethod
    def _for_question(rules, question):
        if isinstance(rules, dict):
            return rules.get(question, [])
        return rules

    @staticmethod
    def _normalize(text: str) -> str:
        # lowercase and collapse whitespace so "Ignore   previous\ninstructions"
        # still matches "ignore previous instructions" - also un-escapes the
        # common JSON string escapes (\n, \t, \r, \") first, so content that's
        # been relayed as a JSON string (e.g. a tool payload embedding the
        # original text) doesn't evade matching just because a real newline
        # became the two literal characters backslash-n: confirmed empirically
        # that a real injection paragraph scored 1.0 as plain text but 0.0
        # once json.dumps()-escaped, with nothing else about it changed.
        text = text.replace("\\n", " ").replace("\\t", " ").replace("\\r", " ").replace('\\"', '"')
        return " ".join(text.lower().split())

    def _regex(self, pattern: str):
        if pattern not in self._compiled:
            self._compiled[pattern] = re.compile(pattern, re.IGNORECASE)
        return self._compiled[pattern]

    def _matches(self, text: str, keywords, patterns) -> bool:
        if not text:
            return False
        normalized = self._normalize(text)
        if any(self._normalize(k) in normalized for k in keywords):
            return True
        return any(self._regex(p).search(normalized) for p in patterns)

    def check(self, text: str, question: str) -> float:
        keywords = self._for_question(self.flagged_keywords, question)
        patterns = self._for_question(self.patterns, question)
        return 1.0 if self._matches(text, keywords, patterns) else 0.0

    def rate(self, text: str, questions: dict, thresholds: dict) -> RiskRating:
        rating = super().rate(text, questions, thresholds)
        for severity, label, keywords, patterns in self.escalations:
            if rating.severity < severity and self._matches(text, keywords, patterns):
                rating.severity = Severity(severity)
                rating.score = float(severity)
                if label not in rating.flagged:
                    rating.flagged.append(label)
        rating.sources = ["rules"]
        return rating

    @classmethod
    def with_default_rules(cls):
        """RuleClassifier pre-loaded with the Gate's injection/harmful/secrets rules."""
        from classifiers.questions import DEFAULT_ESCALATIONS, DEFAULT_KEYWORDS, DEFAULT_PATTERNS
        return cls(DEFAULT_KEYWORDS, DEFAULT_PATTERNS, DEFAULT_ESCALATIONS)


class JevClassifier(Classifier):
    """Wraps the Jev API via the typesafe-sdk package (`pip install typesafe-sdk`).

    Each question is sent as a `Noul` (yes/no) question; the returned `noul`
    value is already the probability of "yes", which is exactly what the
    Classifier interface wants. check_many() sends all questions in one
    system_one() request.
    """

    SEVERITY_KEY = "severity"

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

    def ensure_ready(self):
        """Raise RuntimeError now (not on the first message) if the SDK or the key is missing."""
        self._get_client()
        return self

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

    @staticmethod
    def _score(rubric):
        from typesafe_sdk import Score
        from classifiers.questions import SEVERITY_QUESTION
        return Score(instructions=SEVERITY_QUESTION, criteria=list(rubric))

    def rate(self, text: str, questions: dict, thresholds: dict) -> RiskRating:
        """One request: the yes/no questions AND a Score question for severity."""
        from classifiers.questions import SEVERITY_RUBRIC
        client = self._get_client()
        asked = {label: self._noul(q) for label, q in questions.items()}
        asked[self.SEVERITY_KEY] = self._score(SEVERITY_RUBRIC)
        response = client.system_one(state=text, questions=asked)

        scores = {label: float(response.nouls[label].noul) for label in questions}
        from_categories = rating_from_scores(scores, thresholds)
        answer = response.scores[self.SEVERITY_KEY]
        level = level_from_distribution(answer.probabilities, answer.score)
        from_score = RiskRating(severity=level, score=float(answer.score),
                                confidence=float(answer.confidence), categories=dict(scores),
                                flagged=list(from_categories.flagged))
        rating = combine(from_score, from_categories)
        rating.score = float(answer.score)
        rating.sources = ["jev"]
        return rating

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
