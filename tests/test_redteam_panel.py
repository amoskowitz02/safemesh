# GUI red-team panel (issue #20). Runs headless; skipped if PySide6 isn't installed.

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtWidgets import QApplication
except ImportError:  # pragma: no cover
    QApplication = None


@unittest.skipIf(QApplication is None, "PySide6 not installed")
class RedTeamPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make(self):
        from gui.redteam_panel import RedTeamPanel, build_demo
        suite, bus = build_demo()
        return RedTeamPanel(suite, mesh_bus=bus, threaded=False)

    def test_run_all_fills_table(self):
        panel = self.make()
        seen = []
        panel.attack_finished.connect(seen.append)
        panel.run_all_button.click()
        self.assertEqual(panel.table.rowCount(), 10)
        self.assertEqual(len(seen), 10)
        self.assertTrue(all(panel.table.item(r, 1).text() == "CAUGHT" for r in range(10)))
        self.assertIn("Caught 10/10", panel.summary.text())

    def test_one_button_one_attack(self):
        panel = self.make()
        panel._buttons[0].click()
        self.assertEqual(panel.table.rowCount(), 1)
        self.assertEqual(panel.table.item(0, 0).text(), "Poisoned document")

    def test_security_toggle(self):
        panel = self.make()
        panel.security.setChecked(False)
        self.assertFalse(panel.suite.gate.enabled)
        panel.run("Harmful request")
        self.assertEqual(panel.table.item(0, 1).text(), "GOT THROUGH")

    def test_clear(self):
        panel = self.make()
        panel.run("Harmful request")
        panel.clear()
        self.assertEqual(panel.table.rowCount(), 0)


if __name__ == "__main__":
    unittest.main()
