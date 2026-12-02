
# core/heartbeat.py

import sys
import time
import uuid
import threading

from concurrent.futures import ThreadPoolExecutor

from config import (
    TOTAL_NODES,
    MODE,
    HEARTBEAT_INTERVAL,
    HEARTBEAT_TIMEOUT
)

from core.socket_handler import (
    request_packet,
    start_server
)


class Heartbeat:

    def __init__(
        self,
        node_id,
        session_id,
        snapshot_fn
    ):

        self.node_id = node_id

        self.session_id = session_id

        self.snapshot_fn = snapshot_fn

        self._peers = {}

        self._lock = threading.Lock()


    # ======================================
    # NHAN PING VA TRA VE PONG
    # ======================================

    def handle(self, packet):

        if packet.get("type") != "PING":

            return None

        return {
            "type": "PONG",
            "node_id": self.node_id,
            "session_id": self.session_id,
            "nonce": packet.get("nonce"),
            "snapshot": self.snapshot_fn()
        }


    # ======================================
    # KIEM TRA MOT NODE
    # ======================================

    def _probe(self, target):

        nonce = uuid.uuid4().hex

        response = request_packet(
            self.node_id,
            target,
            {
                "type": "PING",
                "node_id": self.node_id,
                "nonce": nonce
            }
        )

        if (
            response
            and response.get("type") == "PONG"
            and response.get("node_id") == target
            and response.get("nonce") == nonce
            and isinstance(
                response.get("session_id"), str
            )
            and isinstance(
                response.get("snapshot"), dict
            )
        ):

            with self._lock:

                self._peers[target] = (
                    time.monotonic(),
                    response
                )


    # ======================================
    # GUI HEARTBEAT DINH KY
    # ======================================

    def run(self, stop_event):

        targets = [
            i for i in range(TOTAL_NODES)
            if i != self.node_id
        ]

        with ThreadPoolExecutor(
            max_workers=max(1, len(targets))
        ) as executor:

            while not stop_event.is_set():

                list(
                    executor.map(
                        self._probe,
                        targets
                    )
                )

                stop_event.wait(
                    HEARTBEAT_INTERVAL
                )


    # ======================================
    # LAY TRANG THAI CAC NODE
    # ======================================

    def snapshots(self):

        now = time.monotonic()

        with self._lock:

            result = {
                i: dict(data)
                for i, (seen, data)
                in self._peers.items()
                if now - seen <= HEARTBEAT_TIMEOUT
            }

        result[self.node_id] = {
            "node_id": self.node_id,
            "session_id": self.session_id,
            "snapshot": self.snapshot_fn()
        }

        return result


    # ======================================
    # DANH SACH NODE DANG ONLINE
    # ======================================

    def active_nodes(self):

        return {
            i: data
            for i, data in self.snapshots().items()
            if data["snapshot"].get("state")
            == "ONLINE"
        }


    # ======================================
    # UNG VIEN PHUC HOI TOKEN
    # ======================================

    def candidate(self):

        nodes = self.active_nodes()

        if not nodes:

            return None

        return min(nodes)


# ==========================================
# KIEM THU HEARTBEAT DOC LAP
# ==========================================

def main():

    if len(sys.argv) != 2:

        print(
            "Cach dung: "
            "python -m core.heartbeat <node_id>"
        )

        return

    node_id = int(sys.argv[1])

    if not 0 <= node_id < TOTAL_NODES:

        raise ValueError(
            "Node ID phai tu 0 den 5"
        )

    stop_event = threading.Event()

    ready_event = threading.Event()

    heartbeat = Heartbeat(
        node_id,
        uuid.uuid4().hex,
        lambda: {
            "state": "ONLINE"
        }
    )

    def run_server():

        try:

            start_server(
                node_id,
                heartbeat.handle,
                stop_event.is_set,
                ready_event
            )

        finally:

            stop_event.set()

    threading.Thread(
        target=run_server,
        daemon=True
    ).start()

    if not ready_event.wait(3):

        stop_event.set()

        raise RuntimeError(
            "Khong khoi dong duoc TCP Server"
        )

    worker = threading.Thread(
        target=heartbeat.run,
        args=(stop_event,),
        daemon=True
    )

    worker.start()

    print("=" * 55)

    print(
        f"HEARTBEAT TEST - NODE {node_id}"
    )

    print(f"MODE: {MODE.upper()}")

    print("=" * 55)

    try:

        while not stop_event.is_set():

            active = sorted(
                heartbeat.active_nodes()
            )

            inactive = [
                i for i in range(TOTAL_NODES)
                if i not in active
            ]

            candidate = (
                min(active)
                if active
                else None
            )

            print(
                f"Node {node_id} | "
                f"Online: {active} | "
                f"Offline: {inactive} | "
                f"Candidate: {candidate}",
                flush=True
            )

            stop_event.wait(1)

    except KeyboardInterrupt:

        print("\nDang dung Heartbeat...")

    finally:

        stop_event.set()

        worker.join(timeout=4)


if __name__ == "__main__":

    main()
