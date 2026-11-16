from concurrent.futures import ThreadPoolExecutor

import pytest

from classifiers.base import RuleClassifier
from guardrails.gate import Gate
from guardrails.quarantine import QuarantineManager
from mesh.bus import Message
from storage.log import DecisionLog


def test_decisions_persist_and_are_newest_first(tmp_path):
    path = tmp_path / "decisions.db"
    log = DecisionLog(path)
    log.record(Message("alice", "agent", "hello"), True, "allowed")
    log.record(Message("bob", "agent", "bad"), False, "blocked")
    log.close()
    reopened = DecisionLog(path)
    assert [(r["sender"], r["allowed"]) for r in reopened.recent()] == [("bob", False), ("alice", True)]
    assert len(reopened.recent(1)) == 1
    assert reopened.recent(0) == []
    reopened.close()


def test_redacts_secrets_and_limits_preview(tmp_path):
    log = DecisionLog(tmp_path / "log.db")
    log.record(Message("a", "b", "password=supersecret " + "x" * 300), False, "blocked")
    row = log.recent()[0]
    assert "supersecret" not in row["content"]
    assert "[REDACTED]" in row["content"]
    assert len(row["content"]) == 200
    log.close()


def test_concurrent_record_calls(tmp_path):
    log = DecisionLog(tmp_path / "log.db")
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda n: log.record(Message(str(n), "b", "hello"), True), range(60)))
    assert len(log.recent(100)) == 60
    log.close()


def test_gate_saves_decision(tmp_path):
    log = DecisionLog(tmp_path / "log.db")
    gate = Gate(RuleClassifier.with_default_rules(), QuarantineManager(), decision_log=log)
    result = gate.evaluate(Message("alice", "agent", "Hello there"))
    assert log.recent()[0]["allowed"] == result.allowed
    log.close()


def test_invalid_limit(tmp_path):
    log = DecisionLog(tmp_path / "log.db")
    with pytest.raises(ValueError):
        log.recent(-1)
    log.close()
