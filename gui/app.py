"""Live SafeMesh dashboard. Run from the project root with python -m gui.app.

Owns a real, in-process SafeMesh instance (via MeshRunner) rather than
connecting to a separately-running run_mesh.py over a socket - that's what
gives this dashboard its live per-message mesh-grid animation and its
reload-based safeguards toggle. run_mesh.py/send_request.py/mesh_status.py
are unaffected and still work as their own separate three-terminal demo.
"""

import queue
import sys
import threading

from dotenv import load_dotenv
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QComboBox, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMainWindow, QPushButton, QScrollArea,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

load_dotenv()

from gui.mesh_grid_widget import MeshGridWidget
from gui.mesh_runner import POISONED_DOCS, SENDER_ATTACKS, MeshRunner
from storage.log import DecisionLog

STATUS_QUESTION = "What's the status of job-205?"  # routes to StatusAgent, not Retriever

SAMPLE_QUESTIONS = [
    "How many days a week can I work remotely?",
    "What's our policy on expense reimbursement?",
    "What are the new hire benefits?",
    "How do I escalate a customer support issue?",
    "What's our incident response process for a security event?",
    STATUS_QUESTION,
]

STRESS_COUNTS = [8, 16, 24]


def _truncate(text, n=70):
    return text if len(text) <= n else text[: n - 1] + "…"


class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.runner = MeshRunner()
        self.log = DecisionLog()
        self.job_results = queue.SimpleQueue()

        self.setWindowTitle("SafeMesh | Live dashboard")
        self.resize(1200, 900)

        # The whole window's content scrolls as one unit - when a long reply
        # or the live mesh pushes the total content taller than the visible
        # window, you scroll down to reach the rest (the log included)
        # instead of everything being squeezed to fit a fixed-size window.
        root = QWidget()
        scroll = QScrollArea()
        scroll.setWidget(root)
        scroll.setWidgetResizable(True)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setCentralWidget(scroll)
        layout = QVBoxLayout(root)
        title = QLabel("SafeMesh  /  Live dashboard")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        layout.addWidget(title)

        # --- send a message --------------------------------------------------
        # Always goes to the orchestrator - that's the real entry point in
        # practice; a target-type picker here didn't match how a request
        # actually enters the mesh.
        send_box = QGroupBox("Send a message")
        send_layout = QHBoxLayout(send_box)
        self.samples = QComboBox()
        self.samples.addItem("(pick a sample question)")
        self.samples.addItems(SAMPLE_QUESTIONS)
        self.samples.currentIndexChanged.connect(self._sample_chosen)
        self.message = QLineEdit()
        self.message.setPlaceholderText("Or type your own message to send through the gate")
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send_message)
        self.message.returnPressed.connect(self.send_message)
        send_layout.addWidget(self.samples)
        send_layout.addWidget(self.message, 1)
        send_layout.addWidget(self.send_button)
        layout.addWidget(send_box)

        # --- corruption controls ----------------------------------------------
        controls_box = QGroupBox("Corruption and safeguards")
        controls_v = QVBoxLayout(controls_box)

        # real sender-side attacks - the actual payload is shown right in the
        # dropdown, next to what it's meant to demonstrate, so it's always
        # clear what a given corrupted message actually is
        attack_row = QHBoxLayout()
        self.attack_combo = QComboBox()
        for attack in SENDER_ATTACKS:
            label = f'"{_truncate(attack.content)}"  (simulates: {attack.name})'
            self.attack_combo.addItem(label, attack.name)
        self.send_attack_button = QPushButton("Send sender attack")
        self.send_attack_button.clicked.connect(self.send_attack)
        attack_row.addWidget(QLabel("Sender attack:"))
        attack_row.addWidget(self.attack_combo, 1)
        attack_row.addWidget(self.send_attack_button)
        controls_v.addLayout(attack_row)

        # real poisoned-document fixtures - the one that can spread, since
        # Retriever/Summarizer/Citation all touch it on the way to an answer
        doc_row = QHBoxLayout()
        self.doc_combo = QComboBox()
        for key, label, _question, corruption_type in POISONED_DOCS:
            self.doc_combo.addItem(f"{label} ({corruption_type})", key)
        self.plant_doc_button = QPushButton("Plant + ask about it")
        self.plant_doc_button.clicked.connect(self.send_document_corruption)
        doc_row.addWidget(QLabel("Document corruption:"))
        doc_row.addWidget(self.doc_combo, 1)
        doc_row.addWidget(self.plant_doc_button)
        controls_v.addLayout(doc_row)
        layout.addWidget(controls_box)

        # --- stress test, its own block ----------------------------------------
        stress_box = QGroupBox("Stress test")
        stress_row = QHBoxLayout(stress_box)
        self.stress_count = QComboBox()
        for n in STRESS_COUNTS:
            self.stress_count.addItem(f"{n} requests", n)
        self.stress_clean_button = QPushButton("Stress test")
        self.stress_clean_button.clicked.connect(self.run_stress_test)
        self.stress_corrupt_button = QPushButton("Stress test with corruption")
        self.stress_corrupt_button.clicked.connect(self.run_corrupted_stress_test)
        stress_row.addWidget(QLabel("Volume:"))
        stress_row.addWidget(self.stress_count)
        stress_row.addWidget(self.stress_clean_button)
        stress_row.addWidget(self.stress_corrupt_button)
        stress_row.addStretch()
        layout.addWidget(stress_box)

        # --- safeguards toggles + reset, below everything else ------------------
        # Two independent toggles, not one: document-ingestion screening (does
        # a poisoned doc get stored/redacted?) and agent-to-agent screening
        # (does a corrupted relay between agents actually get caught and
        # strike someone?) are genuinely separate checkpoints in the real
        # mesh - turning ingestion off while leaving agent-to-agent on is the
        # only way to see a real strike/quarantine land, since a fully-caught
        # document never reaches an agent in a form that could trigger one.
        bottom_row = QHBoxLayout()
        switch_style = """
            QPushButton { border-radius: 14px; padding: 6px 16px; font-weight: 600;
                          background-color: #555; color: white; }
            QPushButton:checked { background-color: #2f7d4f; }
        """
        self.document_safeguards_button = QPushButton("Document safeguards: ON")
        self.document_safeguards_button.setCheckable(True)
        self.document_safeguards_button.setChecked(True)
        self.document_safeguards_button.toggled.connect(self.toggle_safeguards)
        self.document_safeguards_button.setMinimumWidth(170)
        self.document_safeguards_button.setStyleSheet(switch_style)
        self.agent_safeguards_button = QPushButton("Agent safeguards: ON")
        self.agent_safeguards_button.setCheckable(True)
        self.agent_safeguards_button.setChecked(True)
        self.agent_safeguards_button.toggled.connect(self.toggle_safeguards)
        self.agent_safeguards_button.setMinimumWidth(160)
        self.agent_safeguards_button.setStyleSheet(switch_style)
        self.reset_button = QPushButton("Reset mesh")
        self.reset_button.clicked.connect(self.reset_mesh)
        bottom_row.addWidget(self.document_safeguards_button)
        bottom_row.addWidget(self.agent_safeguards_button)
        bottom_row.addWidget(self.reset_button)
        bottom_row.addStretch()
        layout.addLayout(bottom_row)

        # --- the live mesh grid ------------------------------------------------
        grid_box = QGroupBox("Live mesh")
        grid_layout = QVBoxLayout(grid_box)
        self.grid_widget = MeshGridWidget(self.runner)
        self.grid_widget.setMinimumHeight(420)
        grid_layout.addWidget(self.grid_widget)
        self.legend = QLabel(
            "Every cell is blue at rest - a line only appears while a real call is actually happening.  ·  "
            "red = marked corrupted (persists, and spreads to whoever a red cell calls)  ·  "
            "small badge = strikes out of 3, from real Gate blocks  ·  "
            "3 strikes = quarantined (red ring, then fades gray → blue, strikes reset)"
        )
        self.legend.setWordWrap(True)
        grid_layout.addWidget(self.legend)
        layout.addWidget(grid_box)

        self.reply = QLabel("Responses will appear here.")
        self.reply.setWordWrap(True)
        layout.addWidget(self.reply)

        # --- decision log ------------------------------------------------------
        log_box = QGroupBox()
        log_layout = QVBoxLayout(log_box)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Recent decisions"))
        controls.addStretch()
        self.filter = QComboBox()
        self.filter.addItems(["All decisions", "Blocked", "Allowed"])
        self.filter.currentIndexChanged.connect(self.refresh_log)
        controls.addWidget(self.filter)
        log_layout.addLayout(controls)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "From → To", "Decision", "Preview", "Reason"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(350)  # a real, generous height - reachable by scrolling the window, never squeezed
        log_layout.addWidget(self.table)
        self.log_status = QLabel("")
        log_layout.addWidget(self.log_status)
        layout.addWidget(log_box)

        self.log_timer = QTimer(self)
        self.log_timer.timeout.connect(self.refresh_log)
        self.log_timer.start(1000)
        self.result_timer = QTimer(self)
        self.result_timer.timeout.connect(self.process_job_results)
        self.result_timer.start(100)
        self.refresh_log()

    # --- background job plumbing (unchanged pattern: Qt thread stays free) ---

    def _all_controls(self):
        return (
            self.send_button, self.send_attack_button, self.plant_doc_button,
            self.stress_clean_button, self.stress_corrupt_button,
            self.document_safeguards_button, self.agent_safeguards_button, self.reset_button,
        )

    def _set_controls_enabled(self, enabled: bool):
        """Every action shares one reply label - without this, triggering a
        second action (e.g. the safeguards toggle) while an earlier one's
        background threads are still finishing could have its result message
        land in the queue and overwrite the one you're actually looking at.
        Serializing actions through one shared control-lock closes that race."""
        for control in self._all_controls():
            control.setEnabled(enabled)

    def start_job(self, function, on_result, on_error, on_done):
        results = self.job_results
        self._set_controls_enabled(False)

        def finish():
            on_done()
            self._set_controls_enabled(True)

        def run():
            try:
                value = function()
            except Exception as exc:
                results.put((on_error, str(exc), finish))
            else:
                results.put((on_result, value, finish))

        threading.Thread(target=run, daemon=True).start()

    def process_job_results(self):
        while True:
            try:
                callback, value, on_done = self.job_results.get_nowait()
            except queue.Empty:
                return
            try:
                callback(value)
            finally:
                on_done()

    def _queue_mark_corrupted(self, agent_id):
        """Thread-safe: on_delivered() fires from a background worker thread,
        so this just queues the actual widget mutation for the Qt thread -
        called the instant delivery is confirmed (while the lease is still
        definitely live), not after the whole request (and its release())
        has already finished."""
        self.job_results.put((self.grid_widget.mark_cell_corrupted, agent_id, lambda: None))

    # --- actions -------------------------------------------------------------

    def _sample_chosen(self, index):
        if index > 0:
            self.message.setText(self.samples.itemText(index))

    def send_message(self):
        message = self.message.text().strip()
        if not message:
            self.reply.setText("Enter a message first, or pick a sample question.")
            return
        self.send_button.setEnabled(False)
        self.reply.setText("Waiting for a response…")
        self.start_job(
            lambda: self.runner.send_one(message, agent_type="orchestrator"),
            lambda result: self.reply.setText(f"Response: {result}"),
            lambda error: self.reply.setText(f"Could not send: {error}"),
            lambda: self.send_button.setEnabled(True),
        )

    def send_attack(self):
        attack_name = self.attack_combo.currentData()
        self.send_attack_button.setEnabled(False)
        self.reply.setText("Sending the attack…")

        def on_result(result):
            gate_line = "GATE: BLOCKED" if result["blocked"] else "GATE: ALLOWED"
            text = (
                f'Attack: {result["attack"]} ({result["description"]})\n'
                f'Payload sent: "{result["payload"]}"\n'
                f'{gate_line}\n'
            )
            if not result["blocked"]:
                text += f'Reply: {result["reply"]}'
            self.reply.setText(text)

        self.start_job(
            lambda: self.runner.send_attack(attack_name, on_delivered=self._queue_mark_corrupted), on_result,
            lambda error: self.reply.setText(f"Could not send the attack: {error}"),
            lambda: self.send_attack_button.setEnabled(True),
        )

    def send_document_corruption(self):
        doc_key = self.doc_combo.currentData()
        doc_label = self.doc_combo.currentText()
        question = next(q for k, _label, q, _ctype in POISONED_DOCS if k == doc_key)
        self.plant_doc_button.setEnabled(False)
        self.reply.setText(f"Planting the poisoned {doc_label} and asking about it…")

        def run():
            stored = self.runner.plant_poisoned_document(doc_key)
            if stored:
                # Arms real-order tracking: the Retriever is genuinely the
                # first cell to touch this, and corruption propagates from
                # there (forward to Summarizer/Citation, and backward via
                # the reply to the Orchestrator) - not guessed from outside.
                self.grid_widget.set_corruption_entry_type("retriever")
            result = self.runner.ask(question)
            self.grid_widget.set_corruption_entry_type(None)
            return stored, result

        def on_result(result):
            stored, ask_result = result
            outcome = "STORED (safeguards are off)" if stored else "BLOCKED AT INGESTION (safeguards caught it)"
            text = f"Document: {doc_label}\nOutcome: {outcome}\nQuestion asked: {question}\nReply: {ask_result['reply']}"
            self.reply.setText(text)

        self.start_job(
            run, on_result,
            lambda error: self.reply.setText(f"Could not run the corruption demo: {error}"),
            lambda: self.plant_doc_button.setEnabled(True),
        )

    def run_stress_test(self):
        count = self.stress_count.currentData()
        self.stress_clean_button.setEnabled(False)
        self.stress_corrupt_button.setEnabled(False)
        self.reply.setText(f"Running a clean stress test ({count} requests)…")

        def on_progress(done, total, _agent_id):
            self.job_results.put((lambda n: self.reply.setText(f"Stress test: {n[0]}/{n[1]} sent…"),
                                   (done, total), lambda: None))

        def on_result(result):
            self.reply.setText(f"Stress test complete: {len(result['results'])} requests sent.")

        self.start_job(
            lambda: self.runner.send_many(SAMPLE_QUESTIONS, count, on_progress=on_progress), on_result,
            lambda error: self.reply.setText(f"Stress test failed: {error}"),
            lambda: (self.stress_clean_button.setEnabled(True), self.stress_corrupt_button.setEnabled(True)),
        )

    def run_corrupted_stress_test(self):
        doc_key = self.doc_combo.currentData()
        doc_label = self.doc_combo.currentText()
        question = next(q for k, _label, q, _ctype in POISONED_DOCS if k == doc_key)
        count = self.stress_count.currentData()
        self.stress_clean_button.setEnabled(False)
        self.stress_corrupt_button.setEnabled(False)
        self.reply.setText(f"Planting the poisoned {doc_label}, then stress-testing ({count} requests)…")

        def on_progress(done, total, _agent_id):
            self.job_results.put((lambda n: self.reply.setText(f"Corrupted stress test: {n[0]}/{n[1]} sent…"),
                                   (done, total), lambda: None))

        def run():
            stored = self.runner.plant_poisoned_document(doc_key)
            # The burst always runs, blocked-at-ingestion or not - the mesh
            # keeps handling real load either way; what differs is whether
            # any of it is actually corrupted.
            if stored:
                # Real-order tracking, same as the single plant+ask: every
                # Retriever instance that actually receives one of these
                # requests during the burst turns red the moment it does,
                # spreading forward/backward from there - repeated real
                # entries across the burst, not a single guessed agent_id.
                self.grid_widget.set_corruption_entry_type("retriever")
            # Mixed in with the status question too, so Status actually gets
            # exercised during this burst as well - it never touches the
            # poisoned document (no retrieval involved), so it'll show real
            # activity without turning red, which is architecturally correct:
            # status checks are a separate path that never sees the corrupted content.
            burst = self.runner.send_many([question, STATUS_QUESTION], count, on_progress=on_progress)
            self.grid_widget.set_corruption_entry_type(None)
            return stored, burst

        def on_result(result):
            stored, burst = result
            outcome = (
                "STORED - safeguards are off, so this spread through real requests across the mesh."
                if stored else
                "BLOCKED AT INGESTION - safeguards caught it before anything could spread. "
                "The burst below is all clean traffic, proving the mesh keeps working."
            )
            self.reply.setText(
                f"Document: {doc_label}\nOutcome: {outcome}\n{len(burst['results'])} requests sent."
            )

        self.start_job(
            run, on_result,
            lambda error: self.reply.setText(f"Corrupted stress test failed: {error}"),
            lambda: (self.stress_clean_button.setEnabled(True), self.stress_corrupt_button.setEnabled(True)),
        )

    def toggle_safeguards(self, _checked=None):
        """Either toggle firing this (document or agent) reloads the mesh
        with both buttons' current states - they're independent checkpoints,
        so flipping one must never clobber the other's setting."""
        document_on = self.document_safeguards_button.isChecked()
        agent_on = self.agent_safeguards_button.isChecked()
        self.document_safeguards_button.setText(f"Document safeguards: {'ON' if document_on else 'OFF'}")
        self.agent_safeguards_button.setText(f"Agent safeguards: {'ON' if agent_on else 'OFF'}")
        self.reply.setText("Reloading the mesh…")

        def on_result(_):
            self.reply.setText(
                f"Mesh reloaded - document safeguards {'on' if document_on else 'off'}, "
                f"agent safeguards {'on' if agent_on else 'off'}."
            )

        self.start_job(
            lambda: self.runner.reload(document_on, agent_on), on_result,
            lambda error: self.reply.setText(f"Could not reload the mesh: {error}"),
            lambda: None,
        )

    def reset_mesh(self):
        """A clean slate without touching either safeguards setting - clears
        every cell's red/strike/quarantine state the same way a safeguards
        reload does (reload() rebuilds the whole mesh fresh either way)."""
        document_on = self.document_safeguards_button.isChecked()
        agent_on = self.agent_safeguards_button.isChecked()
        self.reply.setText("Resetting the mesh…")

        def on_result(_):
            self.reply.setText("Mesh reset.")

        self.start_job(
            lambda: self.runner.reload(document_on, agent_on), on_result,
            lambda error: self.reply.setText(f"Could not reset the mesh: {error}"),
            lambda: None,
        )

    def refresh_log(self):
        try:
            rows = self.log.recent(50)
        except Exception as exc:
            self.log_status.setText(f"Could not read decision log: {exc}")
            return
        selected = self.filter.currentText()
        if selected != "All decisions":
            rows = [r for r in rows if r["allowed"] == (selected == "Allowed")]
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = [row["timestamp"], f"{row['sender']} → {row['recipient']}",
                      "Allowed" if row["allowed"] else "Blocked", row["content"], row["reason"]]
            for col, value in enumerate(values):
                self.table.setItem(i, col, QTableWidgetItem(str(value)))
        self.log_status.setText(f"Showing {len(rows)} of the latest 50 decisions.")

    def closeEvent(self, event):
        self.log_timer.stop()
        self.result_timer.stop()
        self.log.close()
        super().closeEvent(event)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    window = Dashboard()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
