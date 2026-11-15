import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel
import gui.app as dashboard
from storage.log import DecisionLog


def test_simulation_is_isolated_and_reset_cancels_old_steps(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(dashboard, "DecisionLog", lambda: DecisionLog(tmp_path / "test.db"))
    monkeypatch.setattr(dashboard, "request_mesh", lambda *_: '{"leases": [], "by_type": {}}')
    window = dashboard.Dashboard()
    assert window.simulation == {name: "safe" for name in dashboard.AGENT_TYPES}
    assert window.agents_box.title().startswith("SIMULATION")
    first_tile = window.agents_layout.itemAt(0).widget()
    window.show_status({"leases": [], "by_type": {}})
    assert window.agents_layout.itemAt(0).widget() is first_tile
    scheduled = []
    monkeypatch.setattr(dashboard.QTimer, "singleShot", lambda delay, callback: scheduled.append((delay, callback)))
    window.message.setText("sample attack")
    window.start_simulation()
    target = window.target.currentText()
    assert window.simulation[target] == "infected"
    assert window.log.recent() == []
    generation = window.simulation_generation
    for _, callback in sorted(scheduled, key=lambda item: item[0]):
        callback()
    assert list(window.simulation.values()).count("quarantined") == 2
    assert "infected" not in window.simulation.values()
    labels = [label.text() for label in window.agents_box.findChildren(QLabel)]
    assert "QUARANTINED (SIMULATED)" in labels
    window.reset_simulation()
    window.simulate_step(generation, target, "infected")
    assert window.simulation is None
    window.close()
    app.processEvents()
