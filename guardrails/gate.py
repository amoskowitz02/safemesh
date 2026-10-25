# Lane: Guardrails + Red Team
# The single checkpoint every message passes through. The Mesh lane calls
# gate.check(message) and nothing else needs to know what's inside this file.

from classifiers.base import Classifier


class Gate:
    """Checks a message for injection/harmful content/leaked secrets before delivery."""

    def __init__(self, classifier: Classifier, quarantine_manager):
        self.classifier = classifier
        self.quarantine_manager = quarantine_manager

    def check(self, message) -> bool:
        """Return True if the message is safe to deliver, False if it should be blocked."""
        # TODO: ask the classifier the relevant questions (injection? harmful? secrets?),
        # log the decision (storage lane's DecisionLog), and flag the sender for
        # quarantine via self.quarantine_manager if it fails
        pass
