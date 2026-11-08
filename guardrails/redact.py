# Lane: Guardrails + Red Team
# Redaction: remove a leaked secret and deliver the rest of the message,
# e.g. "api_key = sk-live-abc..." -> "api_key = [REDACTED]".
#
# A pattern with a named group `secret` replaces only that group (so the
# label "api_key =" stays readable); otherwise the whole match is replaced.

import re

MASK = "[REDACTED]"

REDACTION_PATTERNS = [
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)",
    r"\b(?:password|passwd|pwd)\s*[:=]\s*(?P<secret>\S{4,})",
    r"\b(?:api[_\- ]?key|secret[_\- ]?key|access[_\- ]?token|auth[_\- ]?token)\s*[:=]\s*(?P<secret>\S{8,})",
    r"\b(?:password|passwd|api key|token)\s+(?:is|was)\s+(?P<secret>\S{4,})",
    r"\bAKIA[0-9A-Z]{16}\b",
    r"\bsk-[A-Za-z0-9_\-]{20,}",
    r"\bgh[pousr]_[A-Za-z0-9]{30,}",
    r"\bxox[abpr]-[A-Za-z0-9\-]{10,}",
]

_COMPILED = [re.compile(p, re.IGNORECASE) for p in REDACTION_PATTERNS]


def _mask(match: re.Match) -> str:
    if "secret" in match.re.groupindex and match.group("secret") is not None:
        start, end = match.span("secret")
        offset = match.start()
        whole = match.group(0)
        return whole[: start - offset] + MASK + whole[end - offset:]
    return MASK


def redact_secrets(text: str):
    """Return (redacted_text, number_of_secrets_removed)."""
    total = 0
    for regex in _COMPILED:
        text, n = regex.subn(_mask, text)
        total += n
    return text, total
