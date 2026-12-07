# Lane: Mesh + Agents + RAG (Adam)
# QPainter widget: the live 6-column mesh grid. Every cell is always blue at
# rest - activity is shown only by the connection line while a real call is
# happening, not by the node's own color (real agent instances are
# ephemeral: a lease ends, its context is gone, so there's nothing stable to
# show "idle" vs "warm" on). Corruption ("red") and strike-count state live
# per GRID CELL, independent of whatever lease actually occupies that cell
# underneath, and persist across the whole run - a fresh instance that lands
# on a cell we've marked red inherits that red, by design, for the demo.
# AI Assistance: Code and wording co-developed with Claude (Anthropic); analysis, review, and testing are Adam Moskowitz's own.

import math
import queue
import random
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

# label, agent_type, first column, last column (inclusive), subtle tint -
# Orchestrator spans 2 columns (8 slots, same tint across both), every other
# type gets 1 column (4 slots). SlowWorker is demo-only lifecycle
# infrastructure (lifecycle_demo.py/stress_test.py still use it elsewhere) -
# left out of this live-demo grid entirely, not just hidden.
COLUMN_INFO = [
    ("Orchestrator", "orchestrator", 0, 1, QColor(60, 90, 140)),
    ("Retriever", "retriever", 2, 2, QColor(60, 120, 90)),
    ("Summarizer", "summarizer", 3, 3, QColor(140, 100, 50)),
    ("Citation", "citation", 4, 4, QColor(110, 70, 130)),
    ("Status", "status", 5, 5, QColor(50, 120, 120)),
]
COLS, ROWS = 6, 4
COLUMN_TINT_ALPHA = 28  # very subtle - just enough to tell columns apart

BLUE = QColor(80, 170, 255)
RED = QColor(255, 70, 55)
GRAY = QColor(140, 144, 154)
IDLE_BORDER = QColor(110, 118, 132, 110)
BG = QColor(5, 7, 15)
HEADER_INK = QColor(170, 185, 212)
COUNT_INK = QColor(120, 132, 155)

SEND_DURATION = 900.0      # ms for a dot to travel one full connection
BLOCK_DURATION = 1500.0    # ms for the reach-midpoint / flash / block-mark sequence
STRIKE_LIMIT = 3
QUARANTINE_DURATION = 3000.0  # ms: red hold -> gray -> blue, then strikes reset


def _type_cells(col_start, col_end):
    return [(row, col) for col in range(col_start, col_end + 1) for row in range(ROWS)]


def _lerp(a, b, t):
    return a + (b - a) * max(0.0, min(1.0, t))


def _lerp_color(c1: QColor, c2: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor(
        round(_lerp(c1.red(), c2.red(), t)),
        round(_lerp(c1.green(), c2.green(), t)),
        round(_lerp(c1.blue(), c2.blue(), t)),
    )


def _lerp_point(a: QPointF, b: QPointF, t: float) -> QPointF:
    return QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)


class MeshGridWidget(QWidget):
    def __init__(self, runner, parent=None):
        super().__init__(parent)
        self.runner = runner
        self.setMinimumHeight(340)
        self.setAutoFillBackground(True)

        self._type_cell_positions = {t: _type_cells(c0, c1) for _, t, c0, c1, _tint in COLUMN_INFO}
        self._type_of_cell = {pos: t for t, cells in self._type_cell_positions.items() for pos in cells}
        self._type_occupancy = {t: [None] * len(cells) for t, cells in self._type_cell_positions.items()}
        self._slot_of: dict[str, tuple[int, int]] = {}      # agent_id -> (row, col), while leased
        self._owner_of: dict[str, str] = {}                  # agent_id -> owner agent_id, while leased (drives persistent lines)
        self._by_type: dict[str, dict] = {}                  # agent_type -> {"active","cap","warm","cold","queue_length"}
        self._active_anims: list[dict] = []

        # Per-cell state, keyed by (row, col), independent of lease lifecycle:
        self._strikes: dict[tuple[int, int], int] = {pos: 0 for cells in self._type_cell_positions.values() for pos in cells}
        self._corrupted: set[tuple[int, int]] = set()
        # Cells that have actually succeeded in spreading corruption FORWARD
        # to at least one other cell - a reply only carries taint backward to
        # its caller if the reply is coming from a cell that's genuinely in
        # this set, not merely because the cell itself happens to be red. A
        # red cell every one of whose downstream calls got blocked has
        # nothing actually corrupted to hand back; its reply is just a bland
        # failure message, so its caller must stay clean.
        self._spread_from: set[tuple[int, int]] = set()
        self._quarantine: dict[tuple[int, int], dict] = {}   # (row,col) -> {"start": t}

        # While set, the next (or every, for a stress-test run) cell of this
        # agent_type to actually RECEIVE a message gets marked corrupted the
        # instant it does - this is how document corruption's real order
        # (Retriever touches it first, then Summarizer, then Citation, then
        # finally the Orchestrator once the corrupted reply flows back up)
        # gets reflected correctly, instead of guessing from the outside.
        self._corruption_entry_type: str | None = None

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)  # ~30fps

    # --- public API for the Dashboard to drive the corruption narrative ----

    def mark_cell_corrupted(self, agent_id: str):
        """Called by the Dashboard right after a real send that should read as
        'corruption got in' - resolves the cell via the live slot mapping.
        Used for sender attacks, where the orchestrator itself is genuinely
        the first thing to receive the bad content."""
        pos = self._slot_of.get(agent_id)
        if pos is not None:
            self._corrupted.add(pos)

    def set_corruption_entry_type(self, agent_type: str | None):
        """Arms (or disarms, with None) real-order corruption tracking for
        document-based corruption: the next cell(s) of `agent_type` to
        receive a message get marked corrupted the moment they do, driven by
        the live event stream rather than a single guessed agent_id."""
        self._corruption_entry_type = agent_type

    # --- state upkeep -----------------------------------------------------

    def _assign_slot(self, agent_type):
        occ = self._type_occupancy.get(agent_type)
        cells = self._type_cell_positions.get(agent_type)
        if occ is None:
            return None
        free = [i for i, taken in enumerate(occ) if not taken]
        if not free:
            return None  # no free slot - shouldn't happen if caps match the grid, but don't crash if it does
        i = random.choice(free)  # a random free cell, not always the first - every column was visually always filling top-down
        occ[i] = True
        return cells[i]

    def _free_slot(self, agent_type, row, col):
        occ = self._type_occupancy.get(agent_type)
        cells = self._type_cell_positions.get(agent_type)
        if occ is None or cells is None:
            return
        try:
            occ[cells.index((row, col))] = None
        except ValueError:
            pass

    def _refresh_snapshot(self):
        """Maintains the agent_id -> cell mapping (for resolving events), the
        header counts, and the owner mapping that drives the PERSISTENT lease
        lines - cell color no longer depends on lease state, but the
        connection line does: it's real-lease-backed, not animation-backed."""
        snapshot = self.runner.snapshot()
        leases = snapshot.get("leases", [])
        self._by_type = snapshot.get("by_type", {})
        seen = set()
        self._owner_of = {}

        for lease in leases:
            agent_id, agent_type = lease["agent_id"], lease["agent_type"]
            seen.add(agent_id)
            if agent_id not in self._slot_of:
                pos = self._assign_slot(agent_type)
                if pos is None:
                    continue
                self._slot_of[agent_id] = pos
            self._owner_of[agent_id] = lease.get("owner")

        gone = set(self._slot_of) - seen
        for agent_id in gone:
            row, col = self._slot_of.pop(agent_id)
            agent_type = next((t for t, cells in self._type_cell_positions.items() if (row, col) in cells), None)
            if agent_type is not None:
                self._free_slot(agent_type, row, col)

    def _drain_events(self):
        while True:
            try:
                event = self.runner.events.get_nowait()
            except queue.Empty:
                return
            self._handle_event(event)

    def _handle_event(self, event):
        if event.get("type") == "reload":
            self._slot_of.clear()
            self._active_anims.clear()
            self._corrupted.clear()
            self._spread_from.clear()
            self._quarantine.clear()
            for pos in self._strikes:
                self._strikes[pos] = 0
            for occ in self._type_occupancy.values():
                for i in range(len(occ)):
                    occ[i] = None
            return

        now = time.monotonic() * 1000.0

        if event["type"] == "blocked":
            from_pos = self._slot_of.get(event["sender"])
            to_pos = self._slot_of.get(event["recipient"])
            # The sender is very often the external client bridge (not a grid
            # cell at all) - e.g. a single sender-attack's very first hop.
            # The recipient, though, was already leased (request_lease()
            # happens before the Gate check) - charge the strike there
            # instead, so the common real case still shows up.
            charge_pos = from_pos if from_pos is not None else to_pos
            if charge_pos is None:
                return  # neither end is a grid cell - nothing to charge
            self._strikes[charge_pos] = self._strikes.get(charge_pos, 0) + 1
            self._active_anims.append({
                "start": now, "duration": BLOCK_DURATION, "kind": "blocked", "from": from_pos or charge_pos, "to": to_pos,
            })
            if self._strikes[charge_pos] >= STRIKE_LIMIT and charge_pos not in self._quarantine:
                self._quarantine[charge_pos] = {"start": now}
            return

        from_pos = self._slot_of.get(event["sender"])
        to_pos = self._slot_of.get(event["recipient"])
        if from_pos is None or to_pos is None:
            return  # an external hop (the client bridge, not on the grid) - nothing to animate between

        self._active_anims.append({"start": now, "duration": SEND_DURATION, "kind": "sent", "from": from_pos, "to": to_pos})

        if to_pos not in self._quarantine:
            if (self._corruption_entry_type is not None and self._type_of_cell.get(to_pos) == self._corruption_entry_type):
                self._corrupted.add(to_pos)  # this is where document corruption actually enters - e.g. Retriever fetching it
            elif event.get("is_reply"):
                # Backward propagation via a reply: once Retriever is red and
                # successfully corrupts Citation, Citation's reply (and then
                # Retriever's own reply) carries that taint back up to the
                # Orchestrator, matching the real order (Retriever ->
                # Citation -> Orchestrator), not the request's outgoing
                # order. But only if the sender actually spread corruption to
                # someone first - a red cell whose every downstream call got
                # blocked has nothing genuinely corrupted to reply with, so
                # its own caller must stay clean rather than getting tainted
                # just because the cell itself happens to be red.
                if from_pos in self._corrupted and from_pos in self._spread_from:
                    self._corrupted.add(to_pos)
            elif from_pos in self._corrupted:
                self._corrupted.add(to_pos)  # corruption propagates onward: a red cell's call corrupts whoever it calls
                self._spread_from.add(from_pos)

    def _tick(self):
        self._refresh_snapshot()
        self._drain_events()
        now = time.monotonic() * 1000.0
        self._active_anims = [a for a in self._active_anims if now - a["start"] < a["duration"]]
        for pos, state in list(self._quarantine.items()):
            if now - state["start"] >= QUARANTINE_DURATION:
                del self._quarantine[pos]
                self._strikes[pos] = 0
                self._corrupted.discard(pos)
                self._spread_from.discard(pos)
        self.update()

    # --- layout -------------------------------------------------------------

    def _layout(self):
        w, h = self.width(), self.height()
        margin_x = w * 0.07
        margin_y = h * 0.22
        grid_w = max(1.0, w - margin_x * 2)
        grid_h = max(1.0, h - margin_y - h * 0.1)
        cell_w = grid_w / (COLS - 1)
        cell_h = grid_h / (ROWS - 1)
        cell_r = max(8.0, min(22.0, min(cell_w, cell_h) * 0.28))
        header_y = margin_y - min(cell_w, cell_h) * 0.55
        return margin_x, margin_y, cell_w, cell_h, cell_r, header_y

    # --- painting -------------------------------------------------------------

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), BG)

        margin_x, margin_y, cell_w, cell_h, cell_r, header_y = self._layout()

        def pos(row, col):
            return QPointF(margin_x + col * cell_w, margin_y + row * cell_h)

        # subtle per-column background tint
        painter.setPen(Qt.PenStyle.NoPen)
        for _label, _t, c0, c1, tint in COLUMN_INFO:
            x0 = pos(0, c0).x() - cell_w * 0.5
            x1 = pos(0, c1).x() + cell_w * 0.5
            band = QColor(tint)
            band.setAlpha(COLUMN_TINT_ALPHA)
            painter.setBrush(QBrush(band))
            painter.drawRect(QRectF(x0, header_y - 20, x1 - x0, margin_y + (ROWS - 1) * cell_h - header_y + 40))

        # column headers + live active/warm/cold/queued counts
        count_font = QFont("Arial", 9)
        for label, t, c0, c1, _tint in COLUMN_INFO:
            cx = (pos(0, c0).x() + pos(0, c1).x()) / 2
            painter.setPen(HEADER_INK)
            painter.setFont(QFont("Arial", 11, QFont.Weight.DemiBold))
            painter.drawText(QRectF(cx - 90, header_y - 12, 180, 20), Qt.AlignmentFlag.AlignCenter, label.upper())
            counts = self._by_type.get(t)
            if counts:
                painter.setPen(COUNT_INK)
                painter.setFont(count_font)
                text = f"{counts['active']}/{counts['cap']} active · {counts['warm']} warm · {counts['cold']} cold · {counts['queue_length']} queued"
                painter.drawText(QRectF(cx - 110, header_y + 10, 220, 14), Qt.AlignmentFlag.AlignCenter, text)

        now = time.monotonic() * 1000.0

        # PERSISTENT lease lines: present the instant one agent leases
        # another, gone only when that lease ends - unconditional, not tied
        # to any animation. A dot (below) travels over this line per message;
        # the line itself never appears/disappears per-message.
        painter.setPen(QPen(QColor(120, 170, 255, 150), 1.6))
        for agent_id, owner_id in self._owner_of.items():
            a_pos, b_pos = self._slot_of.get(agent_id), self._slot_of.get(owner_id)
            if a_pos is not None and b_pos is not None:
                painter.drawLine(pos(*a_pos), pos(*b_pos))

        # traveling dots for in-flight messages, drawn over the persistent lines
        for anim in self._active_anims:
            progress = (now - anim["start"]) / anim["duration"]
            if anim["kind"] == "sent":
                p1, p2 = pos(*anim["from"]), pos(*anim["to"])
                t = max(0.0, min(1.0, progress))
                self._draw_dot(painter, _lerp_point(p1, p2, t))
            else:  # blocked: no real lease line ever formed - a short severed stub toward the gate-check point, then the block mark
                p1 = pos(*anim["from"])
                target = pos(*anim["to"]) if anim["to"] is not None else QPointF(p1.x() + cell_w * 0.4, p1.y())
                mid = _lerp_point(p1, target, 0.5)
                if progress < 0.45:
                    t = progress / 0.45
                    self._draw_connection_line(painter, p1, mid, t)
                    self._draw_dot(painter, _lerp_point(p1, mid, t))
                elif progress < 0.55:
                    self._draw_connection_line(painter, p1, mid, 1.0)
                    self._draw_shield_flash(painter, mid, 10)
                elif progress < 0.85:
                    self._draw_connection_line(painter, p1, mid, 1.0)
                    pop = max(0.0, min(1.0, (progress - 0.55) / 0.12))
                    self._draw_block_mark(painter, mid, cell_r * 1.3 * pop)

        # cells: always blue at rest, red when corrupted, special sequence while quarantining
        for row in range(ROWS):
            for col in range(COLS):
                p = pos(row, col)
                key = (row, col)
                if key in self._quarantine:
                    self._draw_quarantine_cell(painter, p, cell_r, now - self._quarantine[key]["start"])
                else:
                    color = RED if key in self._corrupted else BLUE
                    painter.setPen(QPen(color, 2))
                    painter.setBrush(QBrush(QColor(color.red(), color.green(), color.blue(), 190)))
                    painter.drawEllipse(p, cell_r, cell_r)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(QColor(255, 255, 255, 190)))
                    painter.drawEllipse(p, cell_r * 0.35, cell_r * 0.35)

                self._draw_strike_badge(painter, p, cell_r, self._strikes.get(key, 0))

        painter.end()

    def _draw_connection_line(self, painter, p1, p2, t):
        """A line that only exists for the fraction of the connection already traveled - it's the call itself, not a persistent wire."""
        end = _lerp_point(p1, p2, t) if t < 1.0 else p2
        painter.save()
        painter.setPen(QPen(QColor(120, 170, 255, 160), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawLine(p1, end)
        painter.restore()

    def _draw_dot(self, painter, point):
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(BLUE))
        painter.drawEllipse(point, 4, 4)
        painter.restore()

    def _draw_shield_flash(self, painter, point, r):
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 220)))
        painter.drawEllipse(point, r, r)
        painter.restore()

    def _draw_block_mark(self, painter, point, s):
        if s <= 0:
            return
        painter.save()
        painter.setPen(QPen(RED, max(1.0, s * 0.14)))
        painter.setBrush(QBrush(QColor(40, 10, 10, 235)))
        painter.drawEllipse(point, s, s)
        painter.setPen(QPen(QColor(255, 255, 255), max(1.0, s * 0.22), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(QPointF(point.x() - s * 0.4, point.y() - s * 0.4), QPointF(point.x() + s * 0.4, point.y() + s * 0.4))
        painter.drawLine(QPointF(point.x() + s * 0.4, point.y() - s * 0.4), QPointF(point.x() - s * 0.4, point.y() + s * 0.4))
        painter.restore()

    def _draw_strike_badge(self, painter, center, cell_r, strikes):
        painter.save()
        bx, by = center.x() + cell_r * 0.95, center.y() - cell_r * 0.95
        r = cell_r * 0.42
        color = RED if strikes >= STRIKE_LIMIT - 1 else (QColor(255, 190, 90) if strikes > 0 else QColor(120, 132, 155))
        painter.setPen(QPen(color, 1.3))
        painter.setBrush(QBrush(QColor(10, 12, 18, 220)))
        painter.drawEllipse(QPointF(bx, by), r, r)
        painter.setPen(color)
        painter.setFont(QFont("Arial", max(6, round(r * 0.9))))
        painter.drawText(QRectF(bx - r, by - r, r * 2, r * 2), Qt.AlignmentFlag.AlignCenter, f"{strikes}/{STRIKE_LIMIT}")
        painter.restore()

    def _draw_quarantine_cell(self, painter, center, cell_r, elapsed):
        progress = max(0.0, min(1.0, elapsed / QUARANTINE_DURATION))
        if progress < 0.4:
            fill = RED
        elif progress < 0.7:
            fill = _lerp_color(RED, GRAY, (progress - 0.4) / 0.3)
        else:
            fill = _lerp_color(GRAY, BLUE, (progress - 0.7) / 0.3)

        painter.save()
        painter.setPen(QPen(fill, 2))
        painter.setBrush(QBrush(QColor(fill.red(), fill.green(), fill.blue(), 190)))
        painter.drawEllipse(center, cell_r, cell_r)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(255, 255, 255, 190)))
        painter.drawEllipse(center, cell_r * 0.35, cell_r * 0.35)
        painter.restore()

        ring_alpha = 1.0 if progress < 0.75 else max(0.0, 1.0 - (progress - 0.75) / 0.25)
        if ring_alpha > 0:
            self._draw_containment(painter, center, cell_r * 2.3, ring_alpha)

    def _draw_containment(self, painter, center, radius, alpha=1.0):
        now = time.monotonic() * 1000.0
        pulse = 1.0 + 0.06 * math.sin(now / 300.0)
        r = radius * pulse

        painter.save()
        painter.setOpacity(alpha)
        painter.setPen(QPen(QColor(255, 70, 55, 220), max(1.0, r * 0.07)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, r, r)

        painter.translate(center)
        painter.rotate((now / 1500.0 * 360.0) % 360.0)
        dashed = QPen(QColor(255, 130, 110, 190), max(1.0, r * 0.1))
        dashed.setDashPattern([3.0, 2.2])
        painter.setPen(dashed)
        painter.drawEllipse(QPointF(0, 0), r * 0.72, r * 0.72)
        painter.restore()
