"""Live SafeMesh dashboard. Run from the project root with python -m gui.app."""

import json
import queue
import socket
import sys
import threading

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (QApplication, QComboBox, QGridLayout, QGroupBox,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from storage.log import DecisionLog

HOST, PORT = "127.0.0.1", 8765
AGENT_TYPES = ("orchestrator", "retriever", "summarizer", "citation", "status", "slow_worker")


def request_mesh(payload, timeout=5):
    """Read the entire response; TCP may split it across multiple packets."""
    with socket.create_connection((HOST, PORT), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(payload.encode("utf-8"))
        sock.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := sock.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks).decode("utf-8")


class Dashboard(QMainWindow):
    def __init__(self):
        super().__init__()
        self.log = DecisionLog()
        self.job_results = queue.SimpleQueue()
        self.polling = False
        self.latest_status = None
        self._board_signature = None
        # Start on a clearly labelled illustrative board, even before the mesh
        # has active leases or the user has entered a prompt.
        self.simulation = {name: "safe" for name in AGENT_TYPES}
        self.simulation_generation = 0
        self.setWindowTitle("SafeMesh | Live dashboard")
        self.resize(1040, 720)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        title = QLabel("SafeMesh  /  Live dashboard")
        title.setStyleSheet("font-size: 24px; font-weight: bold;")
        layout.addWidget(title)
        self.connection = QLabel("Connecting to mesh…")
        layout.addWidget(self.connection)

        send_box = QGroupBox("Send a message")
        send_layout = QHBoxLayout(send_box)
        self.target = QComboBox()
        self.target.addItems(AGENT_TYPES)
        self.message = QLineEdit()
        self.message.setPlaceholderText("Enter a message to send through the gate")
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send_message)
        self.message.returnPressed.connect(self.send_message)
        send_layout.addWidget(self.target)
        send_layout.addWidget(self.message, 1)
        send_layout.addWidget(self.send_button)
        layout.addWidget(send_box)
        sim_controls = QHBoxLayout()
        self.simulate_button = QPushButton("Simulate infection")
        self.simulate_button.clicked.connect(self.start_simulation)
        self.reset_sim_button = QPushButton("Return to live board")
        self.reset_sim_button.clicked.connect(self.reset_simulation)
        sim_controls.addWidget(self.simulate_button)
        sim_controls.addWidget(self.reset_sim_button)
        sim_controls.addStretch()
        layout.addLayout(sim_controls)
        self.sim_notice = QLabel("SIMULATION: agents start safe. Enter a sample prompt and click Simulate infection. No real agents are infected.")
        self.sim_notice.setWordWrap(True)
        layout.addWidget(self.sim_notice)
        self.reply = QLabel("Responses will appear here.")
        self.reply.setWordWrap(True)
        layout.addWidget(self.reply)

        self.agents_box = QGroupBox("Live agents")
        self.agents_layout = QGridLayout(self.agents_box)
        layout.addWidget(self.agents_box)
        self.legend = QLabel("Live: blue = active  ·  grey = no active lease  ·  red = quarantined")
        self.legend.setWordWrap(True)
        layout.addWidget(self.legend)
        self.quarantine = QLabel("Quarantined senders: waiting for status")
        self.quarantine.setWordWrap(True)
        layout.addWidget(self.quarantine)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Recent decisions"))
        controls.addStretch()
        self.filter = QComboBox()
        self.filter.addItems(["All decisions", "Blocked", "Allowed"])
        self.filter.currentIndexChanged.connect(self.refresh_log)
        controls.addWidget(self.filter)
        self.refresh_button = QPushButton("Refresh now")
        self.refresh_button.clicked.connect(self.refresh)
        controls.addWidget(self.refresh_button)
        self.pause_button = QPushButton("Pause updates")
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self.toggle_updates)
        controls.addWidget(self.pause_button)
        layout.addLayout(controls)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Time", "From → To", "Decision", "Preview", "Reason"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.log_status = QLabel("")
        layout.addWidget(self.log_status)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.result_timer = QTimer(self)
        self.result_timer.timeout.connect(self.process_job_results)
        self.result_timer.start(100)
        self.render_simulation()
        self.refresh()

    def start_job(self, function, on_result, on_error, on_done):
        """Run socket I/O in Python; handle its result on the Qt thread."""
        results = self.job_results

        def run():
            try:
                value = function()
            except Exception as exc:
                results.put((on_error, str(exc), on_done))
            else:
                results.put((on_result, value, on_done))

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

    def toggle_updates(self, paused):
        self.pause_button.setText("Resume updates" if paused else "Pause updates")
        self.timer.stop() if paused else self.timer.start(1000)
        if not paused:
            self.refresh()

    def refresh(self):
        self.refresh_log()
        if self.polling:
            return
        self.polling = True
        self.start_job(lambda: json.loads(request_mesh("__status__")),
                       self.show_status, self.show_connection_error,
                       lambda: setattr(self, "polling", False))

    def show_connection_error(self, error):
        self.connection.setText(f"Mesh offline: {error}. Start run_mesh.py to connect.")
        self.show_status(None)

    def show_status(self, status):
        self.latest_status = status
        if status is None:
            self.quarantine.setText("Live quarantined senders: unavailable")
        else:
            self.connection.setText("Mesh connected · refreshing every second")
            quarantined = status.get("quarantined_senders")
            self.quarantine.setText("Live quarantined senders: " + (", ".join(quarantined) if quarantined else "none") if quarantined is not None else "Live quarantined senders: unavailable from this mesh")
        if self.simulation is not None:
            self.render_simulation()
            return
        self.agents_box.setTitle("Live agents")
        self.legend.setText("Live: blue = active  ·  grey = no active lease  ·  red = quarantined")
        board_signature = ("live", json.dumps(status, sort_keys=True))
        if board_signature == self._board_signature:
            return
        self._board_signature = board_signature
        self.clear_board()
        if status is None:
            self.agents_layout.addWidget(QLabel("Live state unavailable"), 0, 0)
            return
        leases = status.get("leases", [])
        quarantined = status.get("quarantined_senders")
        entries = list(leases)
        active_types = {entry.get("agent_type") for entry in leases}
        for agent_type in status.get("by_type", {}):
            if agent_type not in active_types:
                entries.append({"agent_type": agent_type, "agent_id": "", "state": "no active lease"})
        for i, lease in enumerate(entries):
            state = lease.get("state", "unknown")
            agent_id = str(lease.get("agent_id", ""))
            color = "#4086c6" if state == "active" else "#777f8a"
            if quarantined is not None and agent_id in quarantined:
                state, color = "quarantined", "#ae2938"
            detail = (agent_id[:8] + "  ·  " if agent_id else "") + state.upper()
            self.add_agent_tile(i, str(lease.get("agent_type", "agent")), detail, color)
        if not entries:
            self.agents_layout.addWidget(QLabel("No agent data available"), 0, 0)

    def clear_board(self):
        while self.agents_layout.count():
            item = self.agents_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def add_agent_tile(self, index, agent_name, status, color):
        tile = QWidget()
        tile_layout = QVBoxLayout(tile)
        icon = QLabel("●")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet(f"color: {color}; font-size: 58px;")
        name = QLabel(agent_name)
        name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        detail = QLabel(status)
        detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        for widget in (icon, name, detail):
            tile_layout.addWidget(widget)
        self.agents_layout.addWidget(tile, index // 4, index % 4)

    def start_simulation(self):
        if not self.message.text().strip():
            self.sim_notice.setText("Simulation: enter a sample prompt first.")
            return
        target = self.target.currentText()
        names = [self.target.itemText(i) for i in range(self.target.count())]
        self.simulation_generation += 1
        generation = self.simulation_generation
        self.simulation = {name: "safe" for name in names}
        self.simulation[target] = "infected"
        self.sim_notice.setText(f"SIMULATION: sample prompt introduced at {target}. This is scripted, not a real gate check.")
        self.render_simulation()
        other = next((name for name in names if name != target), None)
        if other:
            QTimer.singleShot(2000, lambda: self.simulate_step(generation, other, "infected"))
        QTimer.singleShot(4000, lambda: self.simulate_step(generation, target, "quarantined"))
        if other:
            QTimer.singleShot(6000, lambda: self.simulate_step(generation, other, "quarantined"))

    def simulate_step(self, generation, agent, state):
        if generation != self.simulation_generation or self.simulation is None:
            return
        self.simulation[agent] = state
        self.sim_notice.setText(f"SIMULATION: {agent} is {state}. These events are scripted.")
        self.render_simulation()

    def render_simulation(self):
        self.agents_box.setTitle("SIMULATION — agent board")
        self.legend.setText("Simulation: green = safe  ·  red = infected or quarantined")
        board_signature = ("simulation", tuple(self.simulation.items()))
        if board_signature == self._board_signature:
            return
        self._board_signature = board_signature
        self.clear_board()
        for i, (name, state) in enumerate(self.simulation.items()):
            color = "#279653" if state == "safe" else "#c63142"
            self.add_agent_tile(i, name, state.upper() + " (SIMULATED)", color)

    def reset_simulation(self):
        self.simulation_generation += 1
        self.simulation = None
        self.sim_notice.setText("Live board. Simulation is illustrative and does not test or infect real agents.")
        self.show_status(self.latest_status)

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

    def send_message(self):
        message = self.message.text().strip()
        if not message:
            self.reply.setText("Enter a message first.")
            return
        self.send_button.setEnabled(False)
        self.reply.setText("Waiting for a response…")
        target = self.target.currentText()
        self.start_job(lambda: request_mesh(f"{target}|{message}", timeout=70),
                       lambda result: self.reply.setText(f"Response: {result}"),
                       lambda error: self.reply.setText(f"Could not send: {error}"),
                       lambda: self.send_button.setEnabled(True))

    def closeEvent(self, event):
        self.timer.stop()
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
