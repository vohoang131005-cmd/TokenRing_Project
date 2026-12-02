
# core/data_replication.py

import json

from concurrent.futures import ThreadPoolExecutor

from config import TOTAL_NODES
from core.socket_handler import request_packet
from utils.logger import log


DATA_SYNC_INTERVAL = 3.0

MAX_SYNC_SIZE = 3 * 1024 * 1024


class DataReplication:

    # ==========================================
    # KHOI TAO
    # ==========================================

    def __init__(
        self,
        node_id,
        session_id,
        data_store,
        heartbeat
    ):

        self.node_id = node_id
        self.session_id = session_id

        self.data_store = data_store
        self.heartbeat = heartbeat


    # ==========================================
    # KIEM TRA KICH THUOC GOI TIN
    # ==========================================

    @staticmethod
    def _check_size(packet):

        size = len(
            json.dumps(
                packet,
                ensure_ascii=False
            ).encode("utf-8")
        )

        if size > MAX_SYNC_SIZE:

            raise ValueError(
                "Du lieu dong bo vuot qua 3 MB"
            )


    # ==========================================
    # NHAN DU LIEU TU NODE KHAC
    # ==========================================

    def handle(self, packet):

        if packet.get("type") != "DATA_SYNC":

            return None

        sender_id = packet.get("sender_id")

        if (
            type(sender_id) is not int

            or not 0 <= sender_id < TOTAL_NODES

            or sender_id == self.node_id

            or packet.get("target_session")
            != self.session_id
        ):

            return {
                "type": "DATA_SYNC_ERROR",
                "message": "INVALID_SESSION"
            }

        try:

            self._check_size(packet)

            incoming = packet.get("events")

            # Hop nhat du lieu
            added = self.data_store.merge_events(
                incoming
            )

            if added > 0:

                log(
                    self.node_id,
                    f"Nhan {added} su kien "
                    f"tu Node {sender_id}",
                    "SUCCESS"
                )

            # Tra lai du lieu cua Node hien tai
            response = {
                "type": "DATA_SYNC_ACK",

                "node_id": self.node_id,

                "session_id": self.session_id,

                "added": added,

                "events": self.data_store.snapshot()
            }

            self._check_size(response)

            return response

        except Exception as exc:

            return {
                "type": "DATA_SYNC_ERROR",

                "message": str(exc)
            }


    # ==========================================
    # DONG BO VOI MOT NODE
    # ==========================================

    def sync_peer(self, target, target_session):

        packet = {
            "type": "DATA_SYNC",

            "sender_id": self.node_id,

            "sender_session": self.session_id,

            "target_session": target_session,

            "events": self.data_store.snapshot()
        }

        self._check_size(packet)

        response = request_packet(
            self.node_id,
            target,
            packet
        )

        if not isinstance(response, dict):

            return None

        if response.get("type") == "DATA_SYNC_ERROR":

            raise RuntimeError(
                response.get(
                    "message",
                    "Data Sync Error"
                )
            )

        # Kiem tra ACK tu dung Node
        if (
            response.get("type")
            != "DATA_SYNC_ACK"

            or response.get("node_id")
            != target

            or response.get("session_id")
            != target_session
        ):

            return None

        # Hop nhat du lieu con thieu
        received = self.data_store.merge_events(
            response.get("events")
        )

        if received > 0:

            log(
                self.node_id,
                f"Dong bo {received} su kien "
                f"tu Node {target}",
                "SUCCESS"
            )

        return {
            "sent_new": response.get("added", 0),

            "received_new": received
        }


    # ==========================================
    # DONG BO AN TOAN
    # ==========================================

    def _sync_safe(self, target, session):

        try:

            return self.sync_peer(
                target,
                session
            )

        except Exception as exc:

            log(
                self.node_id,
                f"Loi dong bo voi Node "
                f"{target}: {exc}",
                "ERROR"
            )

            return None


    # ==========================================
    # DONG BO VOI CAC NODE ONLINE
    # ==========================================

    def sync_once(self):

        peers = self.heartbeat.active_nodes()

        targets = [
            (i, peer["session_id"])

            for i, peer in peers.items()

            if i != self.node_id
        ]

        if not targets:

            return

        # Dong bo song song
        with ThreadPoolExecutor(
            max_workers=len(targets)
        ) as executor:

            futures = [

                executor.submit(
                    self._sync_safe,
                    target,
                    session
                )

                for target, session in targets
            ]

            for future in futures:

                future.result()


    # ==========================================
    # LUONG DONG BO DINH KY
    # ==========================================

    def run(self, stop_event):

        while not stop_event.is_set():

            try:

                self.sync_once()

            except Exception as exc:

                log(
                    self.node_id,
                    f"Loi Data Replication: {exc}",
                    "ERROR"
                )

            stop_event.wait(
                DATA_SYNC_INTERVAL
            )
