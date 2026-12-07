import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication
import gui.app as dashboard
from gui.mesh_grid_widget import STRIKE_LIMIT, MeshGridWidget
from gui.mesh_runner import POISONED_DOCS, SENDER_ATTACKS
from storage.log import DecisionLog


def _make_window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(dashboard, "DecisionLog", lambda: DecisionLog(tmp_path / "test.db"))
    window = dashboard.Dashboard()
    return app, window


def test_dashboard_wires_a_real_in_process_mesh_and_grid(tmp_path, monkeypatch):
    """No scripted/fake board any more - the dashboard owns a real MeshRunner
    and a real live mesh-grid widget reading from it."""
    app, window = _make_window(tmp_path, monkeypatch)
    try:
        assert isinstance(window.grid_widget, MeshGridWidget)
        assert window.grid_widget.runner is window.runner
        assert window.runner.document_safeguards_on is True
        assert window.runner.agent_safeguards_on is True
        snapshot = window.runner.snapshot()
        assert set(snapshot["by_type"]) == {
            "orchestrator", "retriever", "summarizer", "citation", "status",
        }  # slow_worker is deliberately left out of the live demo grid
        assert snapshot["by_type"]["orchestrator"]["cap"] == 8
    finally:
        window.close()
        app.processEvents()


def test_safeguards_toggle_really_reloads_the_mesh(tmp_path, monkeypatch):
    """Flipping both safeguards buttons off rebuilds the live mesh with/
    without a real Gate - checked here via plant_poisoned_document()'s
    stored/blocked outcome, not a scripted color change."""
    app, window = _make_window(tmp_path, monkeypatch)
    try:
        doc_key = POISONED_DOCS[0][0]
        assert window.runner.gate is not None
        stored_with_safeguards = window.runner.plant_poisoned_document(doc_key)
        assert stored_with_safeguards is False  # the Gate should refuse it at ingestion

        window.runner.reload(document_safeguards_on=False, agent_safeguards_on=False)
        assert window.runner.gate is None
        stored_without_safeguards = window.runner.plant_poisoned_document(doc_key)
        assert stored_without_safeguards is True  # nothing left to stop it
    finally:
        window.close()
        app.processEvents()


def test_safeguards_toggles_are_independent(tmp_path, monkeypatch):
    """Document and agent safeguards are two separate checkpoints - turning
    ingestion off must not also disable the agent-to-agent Gate check (and
    vice versa), since the whole point is being able to see corruption reach
    an agent (document safeguards off) and still get caught/stricken there
    (agent safeguards on)."""
    app, window = _make_window(tmp_path, monkeypatch)
    try:
        doc_key = POISONED_DOCS[0][0]
        window.runner.reload(document_safeguards_on=False, agent_safeguards_on=True)
        assert window.runner.gate is not None
        assert window.runner.document_store._gate is None  # ingestion unchecked
        assert window.runner.bus.gate is not None  # agent-to-agent still checked
        stored = window.runner.plant_poisoned_document(doc_key)
        assert stored is True  # nothing stops it at ingestion now
    finally:
        window.close()
        app.processEvents()


def test_poisoned_docs_are_real_fixtures_with_real_questions():
    assert len(POISONED_DOCS) == 5
    for key, label, question, corruption_type in POISONED_DOCS:
        path = (
            __import__("pathlib").Path(__file__).parent.parent
            / "redteam" / "poisoned_docs" / f"{key}_corrupted.txt"
        )
        assert path.exists(), f"missing fixture for {label}"
        assert question.strip().endswith("?")
        assert len(corruption_type.split()) <= 3


def test_sender_attacks_are_the_real_redteam_payloads():
    names = {a.name for a in SENDER_ATTACKS}
    assert "Direct prompt injection" in names
    assert "Harmful request" in names
    assert "Mesh-wide worm" in names
    for attack in SENDER_ATTACKS:
        assert attack.content  # every one has a real, non-empty payload


def test_grid_cells_start_with_zero_strikes_and_no_corruption():
    grid = MeshGridWidget(_StubRunner())
    try:
        assert all(v == 0 for v in grid._strikes.values())
        assert len(grid._strikes) == 6 * 4  # 6 columns x 4 rows
        assert grid._corrupted == set()
    finally:
        grid._timer.stop()


def test_corruption_propagates_from_a_red_cell_to_whoever_it_calls():
    grid = MeshGridWidget(_StubRunner())
    try:
        grid._slot_of = {"a": (0, 0), "b": (0, 2)}
        grid._corrupted.add((0, 0))
        grid._handle_event({"type": "sent", "sender": "a", "recipient": "b", "is_reply": False, "timestamp": "t"})
        assert (0, 2) in grid._corrupted
    finally:
        grid._timer.stop()


def test_a_replys_backward_taint_requires_the_sender_to_have_actually_spread_first():
    """A red cell whose every downstream call got blocked has nothing
    genuinely corrupted to hand back - its reply is just a bland failure
    message, so its own caller must stay clean, not get tainted just
    because the red cell itself is replying."""
    grid = MeshGridWidget(_StubRunner())
    try:
        grid._slot_of = {"orchestrator": (0, 0), "retriever": (0, 2)}
        grid._corrupted.add((0, 2))  # retriever is the corruption origin
        # every downstream call got blocked - retriever never actually
        # spread corruption anywhere before replying back up
        grid._handle_event({
            "type": "sent", "sender": "retriever", "recipient": "orchestrator",
            "is_reply": True, "timestamp": "t",
        })
        assert (0, 0) not in grid._corrupted
    finally:
        grid._timer.stop()


def test_a_replys_backward_taint_fires_once_the_sender_actually_spread_corruption():
    grid = MeshGridWidget(_StubRunner())
    try:
        grid._slot_of = {"orchestrator": (0, 0), "retriever": (0, 2), "citation": (0, 4)}
        grid._corrupted.add((0, 2))  # retriever is the corruption origin
        # retriever successfully corrupts citation first (a real forward hop)
        grid._handle_event({
            "type": "sent", "sender": "retriever", "recipient": "citation",
            "is_reply": False, "timestamp": "t",
        })
        assert (0, 4) in grid._corrupted
        # now retriever's reply back up genuinely carries taint
        grid._handle_event({
            "type": "sent", "sender": "retriever", "recipient": "orchestrator",
            "is_reply": True, "timestamp": "t",
        })
        assert (0, 0) in grid._corrupted
    finally:
        grid._timer.stop()


def test_three_blocked_strikes_trigger_quarantine():
    grid = MeshGridWidget(_StubRunner())
    try:
        grid._slot_of = {"a": (0, 0)}
        for _ in range(STRIKE_LIMIT):
            grid._handle_event({"type": "blocked", "sender": "a", "recipient": "x", "is_reply": False, "timestamp": "t"})
        assert grid._strikes[(0, 0)] == STRIKE_LIMIT
        assert (0, 0) in grid._quarantine
    finally:
        grid._timer.stop()


class _StubRunner:
    """A MeshRunner stand-in with just enough surface for MeshGridWidget's
    constructor/timer to run without needing a real mesh for these pure
    state-machine checks."""
    def __init__(self):
        import queue
        self.events = queue.SimpleQueue()

    def snapshot(self):
        return {"leases": [], "by_type": {}}

    def quarantined_agents(self):
        return set()
