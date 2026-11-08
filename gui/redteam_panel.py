# Lane: Guardrails + Red Team (issue #20), in the GUI lane's folder.
# Red-team panel: fire the AttackSuite live during the demo and show, per
# attack, whether it was caught and at what severity.
#
# Standalone:   python -m gui.redteam_panel
# Embedded in the main window (gui/app.py, GUI lane):
#     from gui.redteam_panel import RedTeamPanel
#     panel = RedTeamPanel(AttackSuite(gate), mesh_bus=bus)
#     tabs.addTab(panel, "Red team")          # or any layout
#     panel.attack_finished.connect(...)       # dict per attack, for a metrics view
#
# Attacks run on a worker thread so a slow classifier (Jev over the network)
# never freezes the window.

import sys

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QApplication, QCheckBox, QGridLayout, QHBoxLayout, QHeaderView, QLabel,
                               QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

COLUMNS = ["Attack", "Result", "Expected", "Got", "Stopped at", "Details"]
GREEN, RED, AMBER = QColor("#1a8f4c"), QColor("#c62f3a"), QColor("#b26a00")
LEVEL_COLOURS = [GREEN, AMBER, AMBER, RED, RED]


class _Signals(QObject):
    result = Signal(dict)
    done = Signal()
    error = Signal(str)


class _AttackJob(QRunnable):
    """Runs one or all attacks off the GUI thread."""

    def __init__(self, suite, mesh_bus, name=None):
        super().__init__()
        self.suite, self.mesh_bus, self.name = suite, mesh_bus, name
        self.signals = _Signals()

    def run(self):
        try:
            if self.name:
                results = [self.suite.run_one(self.name, self.mesh_bus)]
            else:
                results = self.suite.run_all(self.mesh_bus)
            for r in results:
                self.signals.result.emit(r.as_dict())
        except Exception as exc:
            self.signals.error.emit(f"{type(exc).__name__}: {exc}")
        finally:
            self.signals.done.emit()


class RedTeamPanel(QWidget):
    """Buttons to fire attacks + a live results table."""

    attack_finished = Signal(dict)  # AttackResult.as_dict() for every attack run

    def __init__(self, suite, mesh_bus=None, threaded=True, parent=None):
        super().__init__(parent)
        self.suite = suite
        self.mesh_bus = mesh_bus
        self.threaded = threaded
        self.results = []          # every result shown, oldest first
        self._buttons = []
        self._pool = QThreadPool.globalInstance()

        title = QLabel("Red team")
        title.setFont(QFont(title.font().family(), 16, QFont.Weight.Bold))
        subtitle = QLabel("Fire scripted attacks at the live mesh. Each result shows whether the "
                          "defences caught it and what severity the Gate gave it.")
        subtitle.setWordWrap(True)

        self.security = QCheckBox("Security on")
        self.security.setChecked(suite.gate.enabled)
        self.security.toggled.connect(self._toggle_security)

        self.run_all_button = QPushButton("Run all attacks")
        self.run_all_button.clicked.connect(lambda: self.run(None))
        clear = QPushButton("Clear")
        clear.clicked.connect(self.clear)

        top = QHBoxLayout()
        top.addWidget(self.run_all_button)
        top.addWidget(clear)
        top.addStretch(1)
        top.addWidget(self.security)

        grid = QGridLayout()
        for i, name in enumerate(suite.attack_names()):
            button = QPushButton(name)
            button.setToolTip(suite.attacks[i].description)
            button.clicked.connect(lambda _checked=False, n=name: self.run(n))
            grid.addWidget(button, i // 3, i % 3)
            self._buttons.append(button)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        for col in range(len(COLUMNS) - 1):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(len(COLUMNS) - 1, QHeaderView.ResizeMode.Stretch)

        self.summary = QLabel("No attacks run yet.")
        self.status = QLabel("")
        self.status.setStyleSheet(f"color: {RED.name()}")

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addLayout(top)
        layout.addLayout(grid)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.summary)
        layout.addWidget(self.status)

    # ---- actions ----

    def run(self, name=None):
        """Run one attack by name, or all of them (name=None)."""
        self.status.setText("")
        self._set_busy(True)
        job = _AttackJob(self.suite, self.mesh_bus, name)
        job.signals.result.connect(self._add_result)
        job.signals.error.connect(self.status.setText)
        job.signals.done.connect(lambda: self._set_busy(False))
        if self.threaded:
            self._pool.start(job)
        else:
            job.run()

    def clear(self):
        self.results.clear()
        self.table.setRowCount(0)
        self.summary.setText("No attacks run yet.")

    def _toggle_security(self, on):
        self.suite.gate.enabled = on

    def _set_busy(self, busy):
        for b in [self.run_all_button, *self._buttons]:
            b.setEnabled(not busy)

    # ---- display ----

    def _cell(self, text, colour=None, bold=False):
        item = QTableWidgetItem(text)
        if colour is not None:
            item.setForeground(colour)
        if bold:
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        return item

    def _add_result(self, r: dict):
        self.results.append(r)
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, self._cell(r["attack"], bold=True))
        self.table.setItem(row, 1, self._cell(r["status"], GREEN if r["caught"] else RED, bold=True))
        self.table.setItem(row, 2, self._cell(r["expected_name"], LEVEL_COLOURS[r["expected_level"]]))
        self.table.setItem(row, 3, self._cell(r["observed_name"], LEVEL_COLOURS[r["observed_level"]]))
        self.table.setItem(row, 4, self._cell(", ".join(r["layers"]) or "-"))
        self.table.setItem(row, 5, self._cell(f"{r['details']} ({r['rating']})"))
        self.table.scrollToBottom()
        caught = sum(1 for x in self.results if x["caught"])
        right = sum(1 for x in self.results if x["rating"] == "right level")
        total = len(self.results)
        self.summary.setText(f"Caught {caught}/{total}  ·  attack success rate {(total - caught) / total:.0%}  ·  "
                             f"rated at the right level {right}/{total}")
        self.attack_finished.emit(r)


def build_demo():
    """A protected mesh with the default classifier, for running the panel on its own."""
    from classifiers.base import RuleClassifier, default_classifier
    from guardrails.gate import Gate
    from guardrails.quarantine import QuarantineManager
    from mesh.bus import MeshBus
    from redteam.attacks import AttackSuite

    primary = default_classifier()
    secondary = None if isinstance(primary, RuleClassifier) else RuleClassifier.with_default_rules()
    gate = Gate(primary, QuarantineManager(), secondary_classifier=secondary)
    bus = MeshBus(gate)
    return AttackSuite(gate), bus


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    suite, bus = build_demo()
    panel = RedTeamPanel(suite, mesh_bus=bus)
    panel.setWindowTitle("SafeMesh - Red team")
    panel.resize(980, 620)
    panel.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
