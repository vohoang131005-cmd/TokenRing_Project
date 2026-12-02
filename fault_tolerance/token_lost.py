
# fault_tolerance/token_lost.py

import time
import sqlite3
import threading

from config import (
    TOKEN_LOST_TIMEOUT,
    HEARTBEAT_TIMEOUT,
    HEARTBEAT_INTERVAL
)

from utils.logger import log


# ==========================================
# CO CHE CU
# Tam giu de tuong thich main.py hien tai
# ==========================================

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

                continue

            except Exception as exc:

                log(
                    self.node_id,
                    f"Loi phuc hoi Token: {exc}",
                    "ERROR"
                )


# ==========================================
# CO CHE MOI - PEER TO PEER
# ==========================================

class PeerTokenLostDetector:

    def __init__(
        self,
        node_id,
        heartbeat,
        token_state,
        stop_event,
        recover_callback
    ):

        self.node_id = node_id
        self.heartbeat = heartbeat
        self.token_state = token_state

        self.stop_event = stop_event
        self.recover_callback = recover_callback

        self._lock = threading.RLock()

        now = time.monotonic()

        self.last_progress = now

        self.last_membership_change = now

        self.last_members = None

        self.highest_progress = (-1, -1)

        self.stable_timeout = (
            HEARTBEAT_TIMEOUT
            + HEARTBEAT_INTERVAL
        )


    # ======================================
    # KIEM TRA TIEN TRIEN TOKEN
    # ======================================

    @staticmethod
    def _progress_key(packet):

        if not isinstance(packet, dict):
            return None

        epoch = packet.get("epoch")
        seq = packet.get("seq")

        if (
            type(epoch) is not int
            or type(seq) is not int
            or epoch <= 0
            or seq < 0
        ):

            return None

        return epoch, seq


    # ======================================
    # QUAN SAT TRANG THAI HE THONG
    # ======================================

    def observe(self):

        peers = self.heartbeat.active_nodes()

        if self.node_id not in peers:
            return False

        members = tuple(
            sorted(
                (i, data["session_id"])
                for i, data in peers.items()
            )
        )

        local = self.token_state.snapshot()

        live_holder = (
            local["phase"] in ("HELD", "BUSY")
        )

        progress = []

        # Kiem tra Token tren Node hien tai
        for name in ("token", "pending"):

            key = self._progress_key(
                local.get(name)
            )

            if key is not None:
                progress.append(key)

        # Kiem tra cac Node khac
        for data in peers.values():

            snapshot = data.get("snapshot", {})

            phase = snapshot.get("phase")

            if phase not in (
                "WAITING",
                "HELD",
                "BUSY",
                "SENDING"
            ):

                # Trang thai chua du thong tin
                return False

            if phase in ("HELD", "BUSY"):

                live_holder = True

            for name in ("token", "pending"):

                key = self._progress_key(
                    snapshot.get(name)
                )

                if key is not None:
                    progress.append(key)

        now = time.monotonic()

        with self._lock:

            # Phat hien Node JOIN hoac roi vong
            if members != self.last_members:

                self.last_members = members

                self.last_membership_change = now

            # Token van co Node dang giu
            if live_holder:

                self.last_progress = now

            # Token van tiep tuc luu chuyen
            if progress:

                newest = max(progress)

                if newest > self.highest_progress:

                    self.highest_progress = newest

                    self.last_progress = now

            # Khong phuc hoi khi con Node giu Token
            if live_holder:

                return False

            # Doi danh sach Node on dinh
            if (
                now - self.last_membership_change
                < self.stable_timeout
            ):

                return False

            # Kiem tra Token Lost Timeout
            return (
                now - self.last_progress
                >= TOKEN_LOST_TIMEOUT
            )


    # ======================================
    # DIEU KIEN CHAP NHAN EPOCH MOI
    # ======================================

    def can_prepare(self):

        if self.stop_event.is_set():

            return False

        return self.observe()


    # ======================================
    # GIAM SAT TOKEN DINH KY
    # ======================================

    def run(self):

        while not self.stop_event.wait(0.5):

            try:

                if not self.can_prepare():

                    continue

                candidate = (
                    self.heartbeat.candidate()
                )

                # Chi Node ID nho nhat
                # duoc khoi dong phuc hoi
                if candidate != self.node_id:

                    continue

                self.recover_callback()

            except Exception as exc:

                log(
                    self.node_id,
                    f"Loi giam sat Token: {exc}",
                    "ERROR"
                )
