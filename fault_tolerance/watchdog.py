
# fault_tolerance/watchdog.py

import time

from config import TOKEN_HOLD_TIMEOUT


class Watchdog:

    def __init__(self, node_id, node_instance):

        self.start_time = None

    def start_timer(self):

        self.start_time = time.monotonic()

    def stop_timer(self):

        self.start_time = None

    def expired(self):

        return (
            self.start_time is not None
            and time.monotonic() - self.start_time
            >= TOKEN_HOLD_TIMEOUT
        )
