
# fault_tolerance/token_lost.py

import sqlite3

from utils.logger import log


class TokenLostDetector:

    def __init__(self, node_id, node_instance):

        self.node_id = node_id
        self.node = node_instance

    def run(self):

        while not self.node._monitor_stop.wait(0.5):

            if (
                self.node.is_frozen
                or not self.node._server_ready.is_set()
            ):

                continue

            try:

                self.node.recover_token()

            except sqlite3.OperationalError:

                # Node khac dang giu khoa SQLite.
                # Thu lai o lan kiem tra tiep theo.
                continue

            except Exception as exc:

                log(
                    self.node_id,
                    f"Loi phuc hoi Token: {exc}",
                    "ERROR"
                )
