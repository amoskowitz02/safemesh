# Lane: GUI + Data/Logging
# SQLite log of every Gate decision. This also satisfies the course's
# "meaningful data I/O" requirement.

import sqlite3


class DecisionLog:
    def __init__(self, db_path: str = "safemesh.db"):
        self.connection = sqlite3.connect(db_path)
        self._create_table()

    def _create_table(self):
        # TODO: CREATE TABLE IF NOT EXISTS decisions (id, timestamp, sender, recipient, allowed, reason)
        pass

    def record(self, message, allowed: bool, reason: str = ""):
        # TODO: INSERT a row for this decision
        pass

    def recent(self, limit: int = 50):
        # TODO: SELECT the most recent `limit` rows, for the GUI to display
        pass
