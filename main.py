
# main.py

import os
import argparse
import sys
import time
import uuid
import queue
import threading

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from config import TOTAL_NODES, TOKEN_SPEED, MODE

from core.socket_handler import (
    start_server,
    request_packet,
    send_packet
)

from core.heartbeat import Heartbeat
from core.data_sync import DataSync
from core.data_replication import DataReplication
from core.data_views import DataViews
from core.metrics import Metrics

from fault_tolerance.peer_token import PeerTokenState
from fault_tolerance.leader_election import LeaderElection
from fault_tolerance.token_lost import PeerTokenLostDetector
from fault_tolerance.token_duplicate import (
    accept_peer_token,
    is_valid_ack
)
from fault_tolerance.watchdog import Watchdog

from distributed_properties.lamport_clock import LamportClock
from distributed_properties.vector_clock import VectorClock

from applications.app_file import write_shared_file
from applications.app_vote import vote
from applications.app_print import print_document
from applications.app_game import play_game
from applications.app_blockchain import add_block

import utils.logger as logger

from utils.ui import TerminalUI


# ==============================================
# CAU HINH
# ==============================================

ROOT_DIR = Path(__file__).resolve().parent

DISPLAY_INTERVAL = 0.15

POSITION_TIMEOUT = 3.0


class Node:

    # ==========================================
    # KHOI TAO NODE
    # ==========================================

    def __init__(self, node_id, headless=False):

        if not 0 <= node_id < TOTAL_NODES:
            raise ValueError("Node ID khong hop le")

        self.node_id = node_id
        self.headless = headless

        self.next_node = (node_id + 1) % TOTAL_NODES

        # Session rieng cho moi lan khoi dong
        self.session_id = uuid.uuid4().hex

        # Benchmark va Mutual Exclusion
        self.metrics = Metrics(
            self.node_id,
            self.session_id
        )

        # Hang doi yeu cau
        self.data_queue = queue.Queue()

        self.is_frozen = False
        self.stalled_token_key = None

        # Quan ly luong
        self._monitor_stop = threading.Event()
        self._server_ready = threading.Event()
        self._clock_lock = threading.RLock()

        self._known_down = set()
        self._last_peers = None
        self._last_handled = None

        # Quan ly vi tri Token cho giao dien
        self._position_lock = threading.RLock()
        self._token_position = None

        # ======================================
        # LAMPORT CLOCK VA VECTOR CLOCK
        # ======================================

        self.lamport = LamportClock()

        self.vector_clock = VectorClock(
            node_id,
            TOTAL_NODES
        )

        # ======================================
        # QUAN LY TOKEN PHAN TAN
        # ======================================

        epoch_path = (
            ROOT_DIR
            / "runtime"
            / MODE
            / f"node_{node_id}"
            / "epoch.json"
        )

        self.control = PeerTokenState(
            node_id,
            self.session_id,
            epoch_path
        )

        # ======================================
        # WATCHDOG
        # ======================================

        self.watchdog = Watchdog(
            node_id,
            self
        )

        # ======================================
        # HEARTBEAT
        # ======================================

        self.heartbeat = Heartbeat(
            node_id,
            self.session_id,
            self.snapshot
        )

        # ======================================
        # DATA SYNC
        # ======================================

        self.data_sync = DataSync(
            node_id
        )

        # ======================================
        # DATA VIEWS - XUAT FILE RIENG
        # ======================================

        self.data_views = DataViews(
            self.data_sync
        )

        # ======================================
        # DATA REPLICATION
        # ======================================

        self.data_replication = DataReplication(
            node_id,
            self.session_id,
            self.data_sync,
            self.heartbeat
        )

        # ======================================
        # TOKEN LOST
        # ======================================

        self.token_lost_detector = PeerTokenLostDetector(
            node_id,
            self.heartbeat,
            self.control,
            self._monitor_stop,
            self.recover_token
        )

        # ======================================
        # LEADER ELECTION
        # ======================================

        self.election = LeaderElection(
            node_id,
            self.session_id,
            self.heartbeat,
            self.control,
            self.token_lost_detector.can_prepare
        )

        # ======================================
        # TERMINAL UI
        # ======================================

        self.ui = (
            None
            if headless
            else TerminalUI(
                node_id,
                self.handle_user_input
            )
        )

    # ==========================================
    # LOGGER
    # ==========================================

    def log(self, message, level="INFO"):

        logger.log(
            self.node_id,
            message,
            level
        )

    # ==========================================
    # KIEM TRA TRANG THAI NODE
    # ==========================================

    def _online(self):

        return (
            self._server_ready.is_set()
            and not self.is_frozen
            and not self._monitor_stop.is_set()
        )

    # ==========================================
    # THU TU CAC NODE TRONG VONG TOKEN
    # ==========================================

    def _ordered(self):

        return [
            (self.node_id + offset) % TOTAL_NODES
            for offset in range(1, TOTAL_NODES)
        ]

    # ==========================================
    # LAMPORT CLOCK VA VECTOR CLOCK
    # ==========================================

    def _clocks(self):

        with self._clock_lock:

            return (
                self.lamport.time,
                list(self.vector_clock.vector)
            )

    def _tick(self, packet=None):

        with self._clock_lock:

            if packet is not None:

                self.lamport.update(
                    packet.get("lamport_time", 0)
                )

                self.vector_clock.update(
                    packet.get(
                        "vector_clock",
                        [0] * TOTAL_NODES
                    )
                )

            else:

                self.lamport.tick()
                self.vector_clock.tick()

            return self._clocks()

    # ==========================================
    # SNAPSHOT TRANG THAI NODE
    # ==========================================

    def snapshot(self):

        data = self.control.snapshot()

        lamport, vector = self._clocks()

        if self.is_frozen or (
            self.stalled_token_key is not None and data["phase"] not in ("HELD", "BUSY")
        ):
            state = "FROZEN"

        elif self._online():
            state = "ONLINE"

        else:
            state = "OFFLINE"

        data.update(
            node_id=self.node_id,
            session_id=self.session_id,
            state=state,
            stalled=self.stalled_token_key is not None,
            lamport_clock=lamport,
            vector_clock=vector,
            token_uuid=data["uuid"],
            next_node=self.next_node,
            queue_size=self.data_queue.qsize()
        )

        return data

    # ==========================================
    # CAP NHAT VI TRI TOKEN CHO GIAO DIEN
    # ==========================================

    def _observe_token(self, packet):

        if not isinstance(packet, dict):
            return False

        state = self.control.snapshot()

        epoch = packet.get("epoch")
        token_uuid = packet.get("uuid")
        seq = packet.get("seq")
        owner = packet.get("owner")
        session = packet.get("session")

        # Kiem tra Epoch, UUID, Sequence
        if (
            type(epoch) is not int
            or epoch <= 0
            or epoch != state["epoch"]
            or token_uuid != state["uuid"]
            or not isinstance(token_uuid, str)
            or not token_uuid
            or type(seq) is not int
            or seq < 0
            or type(owner) is not int
            or not 0 <= owner < TOTAL_NODES
            or not isinstance(session, str)
            or not session
        ):
            return False

        # Kiem tra Session cua Node
        if owner == self.node_id:

            if session != self.session_id:
                return False

        else:

            peer = self.heartbeat.active_nodes().get(
                owner
            )

            if (
                peer is None
                or peer["session_id"] != session
            ):
                return False

        # Chi chap nhan vi tri Token moi hon
        with self._position_lock:

            previous = self._token_position

            if (
                previous is not None
                and previous["epoch"] == epoch
                and previous["uuid"] == token_uuid
                and previous["seq"] >= seq
            ):
                return False

            self._token_position = {
                "epoch": epoch,
                "uuid": token_uuid,
                "seq": seq,
                "owner": owner,
                "session": session,
                "updated_at": time.monotonic()
            }

        return True

    # ==========================================
    # THONG BAO VI TRI TOKEN CHO CAC NODE
    # ==========================================

    def _announce_token(self, token):

        self._observe_token(token)

        # Goi tin chi phuc vu hien thi
        # Khong cap quyen truy cap vung gang
        packet = {
            "type": "TOKEN_POSITION",
            "epoch": token["epoch"],
            "uuid": token["uuid"],
            "seq": token["seq"],
            "owner": token["owner"],
            "session": token["session"]
        }

        def broadcast():

            if not self._online():
                return

            peers = self.heartbeat.active_nodes()

            targets = [
                i for i in peers
                if i != self.node_id
            ]

            if not targets:
                return

            def notify(target):

                try:

                    send_packet(
                        self.node_id,
                        target,
                        packet
                    )

                except Exception:

                    # Loi thong bao giao dien
                    # khong lam dung Token that
                    pass

            with ThreadPoolExecutor(
                max_workers=len(targets)
            ) as executor:

                list(
                    executor.map(
                        notify,
                        targets
                    )
                )

        # Khong chan luong truyen Token
        threading.Thread(
            target=broadcast,
            daemon=True
        ).start()

    # ==========================================
    # DONG BO EPOCH KHI NODE JOIN LAI
    # ==========================================

    def _sync_epoch(self):

        peers = self.heartbeat.active_nodes()

        epochs = []

        for peer in peers.values():

            snapshot = peer.get("snapshot", {})

            epoch = snapshot.get("epoch", 0)

            token_uuid = snapshot.get("uuid")

            if (
                type(epoch) is int
                and epoch > 0
                and isinstance(token_uuid, str)
                and token_uuid
            ):

                epochs.append(
                    (epoch, token_uuid)
                )

        if not epochs:
            return

        highest = max(
            epoch for epoch, _ in epochs
        )

        uuids = {
            token_uuid
            for epoch, token_uuid in epochs
            if epoch == highest
        }

        # Khong tu chon UUID khi co xung dot
        if len(uuids) != 1:
            return

        token_uuid = next(iter(uuids))

        if self.control.adopt_epoch(
            highest,
            token_uuid
        ):

            # Xoa vi tri Token thuoc Epoch cu
            with self._position_lock:

                previous = self._token_position

                if (
                    previous is not None
                    and (
                        previous["epoch"] != highest
                        or previous["uuid"] != token_uuid
                    )
                ):

                    self._token_position = None

            self.log(
                f"Dong bo Epoch {highest}, "
                f"UUID={token_uuid[:8]}",
                "SUCCESS"
            )

    # ==========================================
    # NHAN VA XU LY GOI TIN TCP
    # ==========================================

    def process_packet(self, packet):

        if not self._online():

            return {
                "type": "ERROR",
                "message": "NODE_NOT_READY"
            }

        packet_type = packet.get("type")

        # ======================================
        # HEARTBEAT
        # ======================================

        if packet_type == "PING":

            return self.heartbeat.handle(
                packet
            )

        # ======================================
        # DASHBOARD TCP
        # ======================================

        if packet_type == "DASHBOARD_QUERY":

            return {
                "type": "DASHBOARD_RESPONSE",

                "node_id": self.node_id,

                "session_id": self.session_id,

                "nonce": packet.get("nonce"),

                "snapshot": self.snapshot(),

                "statistics": self.data_sync.statistics(),

                "votes": self.data_sync.get_vote_results(),

                "logs": logger.get_logs(
                    self.node_id
                )
            }

        if self.stalled_token_key is not None:
            # A lost ACK for the original transfer may still be retried.
            if packet_type == "TOKEN" and self.control.key(packet) == self.stalled_token_key:
                return self.control.receive(packet)
            return {"type": "ERROR", "message": "NODE_FROZEN"}

        # ======================================
        # DATA REPLICATION
        # ======================================

        if packet_type == "DATA_SYNC":

            return self.data_replication.handle(
                packet
            )

        # ======================================
        # LEADER ELECTION
        # ======================================

        if packet_type == "EPOCH_PREPARE":

            return self.election.handle(
                packet
            )

        # ======================================
        # THONG BAO VI TRI TOKEN
        # ======================================

        if packet_type == "TOKEN_POSITION":

            accepted = self._observe_token(
                packet
            )

            return {
                "type": "POSITION_ACK",
                "accepted": accepted
            }

        # ======================================
        # NHAN TOKEN THAT
        # ======================================

        if packet_type == "TOKEN":

            ack, should_process = accept_peer_token(
                self.control,
                packet
            )

            if should_process:

                # Benchmark Round-trip Latency
                self.metrics.finish_round(
                    packet
                )

                # Thong bao vi tri Token moi
                self._announce_token(
                    packet
                )

                # Khong in log nhan Token lien tuc

            return ack

        return {
            "type": "ERROR",
            "message": "UNKNOWN_PACKET"
        }

    # ==========================================
    # PHUC HOI TOKEN BI MAT
    # ==========================================

    def recover_token(self):

        if not self._online() or self.stalled_token_key is not None:
            return

        lamport, vector = self._clocks()

        token = self.election.propose(
            lamport,
            vector
        )

        if token is None:
            return

        ack, should_process = accept_peer_token(
            self.control,
            token
        )

        if should_process:

            self._announce_token(token)

            self.log(
                f"KHOI TAO / PHUC HOI TOKEN: "
                f"epoch={token['epoch']} "
                f"UUID={token['uuid'][:8]}",
                "WARNING"
            )

    # ==========================================
    # GUI TOKEN VA KIEM TRA ACK
    # ==========================================

    def _retry_pending(self, packet):

        if not packet:
            return False

        state = self.control.snapshot()

        if (
            state["phase"] != "SENDING"
            or not state["pending"]
            or self.control.key(state["pending"])
            != self.control.key(packet)
        ):
            return False

        target = packet["owner"]

        peer = self.heartbeat.active_nodes().get(
            target
        )

        if (
            not peer
            or peer["session_id"] != packet["session"]
        ):
            return False

        # Do Handoff RTT thuc te
        start_time = time.monotonic()

        ack = request_packet(
            self.node_id,
            target,
            packet
        )

        elapsed = time.monotonic() - start_time

        if not is_valid_ack(ack, packet):
            return False

        # Luu Metrics
        self.metrics.record_handoff(
            packet,
            elapsed,
            ack.get("reason", "UNKNOWN")
        )

        # Xac nhan ban giao Token
        if self.control.confirm_send(ack):

            self._observe_token(packet)

            # Khong in log gui Token thong thuong
            return True

        return False

    # ==========================================
    # CHUYEN TOKEN VA BYPASS
    # ==========================================

    def send_token(self):

        if not self._online():
            return

        state = self.control.snapshot()

        if state["phase"] != "HELD":
            return

        peers = {
            i: peer for i, peer in self.heartbeat.active_nodes().items()
            if not peer["snapshot"].get("stalled")
        }

        self._known_down.intersection_update(
            set(range(TOTAL_NODES)) - set(peers)
        )

        for target in self._ordered():

            # ==================================
            # BYPASS NODE KHONG HOAT DONG
            # ==================================

            if target not in peers:

                if target not in self._known_down:

                    self.log(
                        f"Node {target} khong "
                        "hoat dong! BYPASS",
                        "WARNING"
                    )

                    self._known_down.add(target)

                continue

            peer = peers[target]

            snapshot = peer["snapshot"]

            # ==================================
            # KIEM TRA EPOCH VA UUID
            # ==================================

            if (
                snapshot.get("epoch")
                != state["epoch"]
                or snapshot.get("uuid")
                != state["uuid"]
            ):
                continue

            self.next_node = target

            lamport, vector = self._tick()

            packet = self.control.begin_send(
                target,
                peer["session_id"],
                lamport,
                vector
            )

            if packet is None:
                return

            # Benchmark: bat dau do vong Token
            self.metrics.start_round(packet)

            # Gui Token va doi ACK
            self._retry_pending(packet)

            return

        # Neu chi con mot Node hoat dong
        self.next_node = self.node_id

    # ==========================================
    # NHAN LENH TU NGUOI DUNG
    # ==========================================

    def handle_user_input(self, msg):

        if self.stalled_token_key is not None:
            self.log("NODE BI TREO: Tu choi lenh, can khoi dong lai.", "WARNING")
            return

        if not self._online():
            return

        msg = msg.strip()

        if not msg:
            return

        if len(msg.encode("utf-8")) > 4096:

            self.log(
                "Noi dung vuot qua 4096 bytes",
                "WARNING"
            )

            return

        self.data_queue.put(msg)

        self._tick()

        self.log(
            f"Da them '{msg}' vao hang doi.",
            "SUCCESS"
        )

    # ==========================================
    # THUC HIEN 5 UNG DUNG
    # ==========================================

    def _execute(self, data):

        state = self.control.snapshot()

        token = state["token"]

        # Kiem tra quyen truy cap vung gang
        if (
            not self._online()
            or state["phase"] != "BUSY"
            or token is None
            or token.get("owner") != self.node_id
            or token.get("session") != self.session_id
        ):

            raise RuntimeError(
                "Node khong co quyen truy cap vung gang"
            )

        parts = data.strip().split(maxsplit=1)

        command = (
            parts[0].upper()
            if parts
            else ""
        )

        argument = (
            parts[1]
            if len(parts) == 2
            else ""
        )

        changed = False

        # ======================================
        # UNG DUNG 1: VOTE
        # ======================================

        if command == "VOTE":

            if argument.upper() in ("A", "B"):

                changed = vote(
                    self.node_id,
                    argument.upper(),
                    self.data_sync,
                    token
                )

            else:

                self.log(
                    "Cu phap: VOTE A hoac VOTE B",
                    "WARNING"
                )

        # ======================================
        # UNG DUNG 2: PRINT
        # ======================================

        elif command == "PRINT":

            if argument.upper() not in ("", "VOTE"):

                self.log(
                    "Cu phap: PRINT hoac PRINT VOTE",
                    "WARNING"
                )

                return

            print_document(
                self.node_id,
                "VOTE"
                if argument.upper() == "VOTE"
                else "DATA",
                self.data_sync
            )

        # ======================================
        # UNG DUNG 3: GAME
        # ======================================

        elif command == "GAME":

            play_game(
                self.node_id,
                data
            )

        # ======================================
        # UNG DUNG 4: BLOCKCHAIN
        # ======================================

        elif command == "BLOCK":

            if argument:

                add_block(
                    self.node_id,
                    argument,
                    self.data_sync,
                    token
                )

                changed = True

            else:

                self.log(
                    "Cu phap: BLOCK <noi dung>",
                    "WARNING"
                )

        # ======================================
        # UNG DUNG 5: FILE
        # ======================================

        else:

            write_shared_file(
                self.node_id,
                data,
                self.data_sync,
                token
            )

            changed = True

        # ======================================
        # DONG BO DU LIEU SAU KHI GHI
        # ======================================

        if changed:

            self.data_replication.sync_once()

        # Data Views se tu dong cap nhat cac
        # file rieng trong luong doc lap.
        #
        # Khong can goi data_views.refresh()
        # truc tiep trong vung gang.

    # ==========================================
    # LUONG XU LY TOKEN
    # ==========================================

    def _worker(self):

        while not self._monitor_stop.wait(0.05):

            try:

                self._work_once()

            except Exception as exc:

                self.log(
                    f"Loi xu ly Token: {exc}",
                    "ERROR"
                )

                self._monitor_stop.wait(0.5)

    def _work_once(self):

        if not self._online():
            return

        self._sync_epoch()

        state = self.control.snapshot()

        # ======================================
        # DANG BAN GIAO TOKEN
        # ======================================

        if state["phase"] == "SENDING":

            self._retry_pending(
                state["pending"]
            )

            self._monitor_stop.wait(0.5)

            return

        # ======================================
        # CHUA CO TOKEN
        # ======================================

        if state["phase"] != "HELD":

            self.watchdog.stop_timer()

            self._last_handled = None

            return

        if self.stalled_token_key is not None:
            # The watchdog has released the critical section. Only handoff is allowed.
            self.send_token()
            self._monitor_stop.wait(TOKEN_SPEED)
            return

        token = state["token"]

        token_key = self.control.key(token)

        # ======================================
        # BAT DAU LUOT GIU TOKEN
        # ======================================

        if token_key != self._last_handled:

            self._last_handled = token_key

            self._tick(token)

            self.watchdog.start_timer()

        # ======================================
        # XU LY HANG DOI
        # ======================================

        if not self.watchdog.expired():

            try:

                data = self.data_queue.get_nowait()

            except queue.Empty:

                data = None

            if data is not None:

                # Vao vung gang
                if not self.control.enter_critical():

                    self.data_queue.put(data)

                    return

                token = self.control.snapshot()["token"]

                # ==============================
                # GIA LAP NODE BI TREO CUNG
                # ==============================

                if data.upper() == "TREO_CUNG":

                    self.is_frozen = True

                    self.log(
                        "GIA LAP MAY BI TREO CUNG!",
                        "ERROR"
                    )

                    if self.ui is not None:

                        self.ui.update_status(
                            "MAY DANG BI TREO...",
                            False
                        )

                    self._monitor_stop.set()

                    return

                if data.upper() == "TREO":
                    self.stalled_token_key = token_key
                    self.log("NODE BI TREO: Doi watchdog nhuong Token.", "WARNING")
                    try:
                        while not self.watchdog.expired():
                            if self._monitor_stop.wait(0.1):
                                return
                        self.log("WATCHDOG: Nhuong Token; Node van bi treo.", "WARNING")
                    finally:
                        self.control.leave_critical()
                    return

                # ==============================
                # MUTUAL EXCLUSION METRICS
                # ==============================

                operation_id = uuid.uuid4().hex

                test_id = os.getenv(
                    "TOKEN_RING_TEST_ID",
                    ""
                )

                success = False

                try:

                    # Ghi thoi diem vao vung gang
                    self.metrics.record(
                        "CS_ENTER",

                        test_id=test_id,

                        operation_id=operation_id,

                        epoch=token["epoch"],

                        token_uuid=token["uuid"],

                        seq=token["seq"],

                        monotonic_ns=time.monotonic_ns()
                    )

                    # Thuc hien ung dung
                    self._execute(data)

                    success = True

                except Exception as exc:

                    self.log(
                        f"Loi ung dung: {exc}",
                        "ERROR"
                    )

                finally:

                    try:

                        # Ghi thoi diem roi vung gang
                        self.metrics.record(
                            "CS_EXIT",

                            test_id=test_id,

                            operation_id=operation_id,

                            epoch=token["epoch"],

                            token_uuid=token["uuid"],

                            seq=token["seq"],

                            success=success,

                            monotonic_ns=time.monotonic_ns()
                        )

                    finally:

                        self.control.leave_critical()

                return

        else:

            # Watchdog het thoi gian giu Token
            self.log(
                "WATCHDOG: Het luot giu Token",
                "WARNING"
            )

        # ======================================
        # CHO TRUOC KHI CHUYEN TOKEN
        # ======================================

        if self._monitor_stop.wait(TOKEN_SPEED):
            return

        self._sync_epoch()

        self.send_token()

        self.watchdog.stop_timer()

        self._last_handled = None

    # ==========================================
    # CAP NHAT GIAO DIEN NODE
    # ==========================================

    def _update_display(self):

        # Node bi treo
        if self.is_frozen or self.stalled_token_key is not None:

            if self.ui is not None:

                self.ui.update_status(
                    "MAY DANG BI TREO...",
                    False
                )

            return

        peers = self.heartbeat.active_nodes()

        # ======================================
        # CAP NHAT VI TRI TOKEN TU HEARTBEAT
        # ======================================

        for i, peer in peers.items():

            snapshot = peer["snapshot"]

            token = snapshot.get("token")

            if (
                snapshot.get("phase") in ("HELD", "BUSY")
                and isinstance(token, dict)
                and token.get("owner") == i
                and token.get("session")
                == peer["session_id"]
            ):

                self._observe_token(token)

        state = self.control.snapshot()

        # ======================================
        # LAY VI TRI TOKEN MOI NHAT
        # ======================================

        with self._position_lock:

            position = (
                dict(self._token_position)
                if self._token_position is not None
                else None
            )

        # Bo thong tin Token thuoc Epoch cu
        if position is not None:

            if (
                position["epoch"] != state["epoch"]
                or position["uuid"] != state["uuid"]
            ):

                position = None

        # ======================================
        # NODE DANG XU LY VUNG GANG
        # ======================================

        if state["phase"] == "BUSY":

            text = (
                "DANG XU LY VUNG GANG "
                "(DANG GIU TOKEN)"
            )

            holding = True

        # ======================================
        # NODE DANG GIU TOKEN
        # ======================================

        elif state["phase"] == "HELD":

            text = (
                "SAN SANG GHI "
                "(DANG GIU TOKEN)"
            )

            holding = True

        # ======================================
        # NODE DANG CHUYEN TOKEN
        # ======================================

        elif state["phase"] == "SENDING":

            pending = state.get("pending") or {}

            target = pending.get("owner", "?")

            text = (
                f"DANG CHUYEN TOKEN "
                f"TOI NODE {target}"
            )

            holding = False

        # ======================================
        # NODE DANG DOI TOKEN
        # ======================================

        elif position is not None:

            owner = position["owner"]

            peer = peers.get(owner)

            age = (
                time.monotonic()
                - position["updated_at"]
            )

            # Vi tri Token moi nhat
            if (
                owner != self.node_id
                and peer is not None
                and peer["session_id"] == position["session"]
                and age <= POSITION_TIMEOUT
            ):

                text = (
                    f"DANG DOI TOKEN "
                    f"(Token o Node {owner})"
                )

            # Node giu Token khong phan hoi
            elif (
                owner != self.node_id
                and peer is None
            ):

                text = (
                    f"DANG DOI TOKEN "
                    f"(Node {owner} khong phan hoi)"
                )

            else:

                text = (
                    f"DANG DOI TOKEN "
                    f"(Gan nhat: Node {owner})"
                )

            holding = False

        # ======================================
        # CHUA XAC DINH DUOC VI TRI TOKEN
        # ======================================

        else:

            text = (
                "DANG DOI TOKEN "
                "(CHUA XAC DINH VI TRI)"
            )

            holding = False

        # ======================================
        # CAP NHAT TERMINAL UI
        # ======================================

        if self.ui is not None:

            lamport, vector = self._clocks()

            self.ui.update_status(
                text,
                holding
            )

            self.ui.update_tech_info(
                lamport,
                state["uuid"] or "?",
                vector
            )

        # ======================================
        # PHAT HIEN NODE JOIN LAI
        # ======================================

        sessions = {
            i: peer["session_id"]
            for i, peer in peers.items()
            if i != self.node_id
        }

        if self._last_peers is not None:

            for i, session in sessions.items():

                if self._last_peers.get(i) != session:

                    self.log(
                        f"Node {i} JOIN lai!",
                        "SUCCESS"
                    )

        self._last_peers = sessions

    # ==========================================
    # LUONG CAP NHAT GIAO DIEN
    # ==========================================

    def _display_loop(self):

        while not self._monitor_stop.wait(
            DISPLAY_INTERVAL
        ):

            try:

                self._update_display()

            except Exception as exc:

                self.log(
                    f"Loi cap nhat giao dien: {exc}",
                    "ERROR"
                )

                self._monitor_stop.wait(0.5)

    # ==========================================
    # KHOI DONG TCP SERVER
    # ==========================================

    def _run_server(self):

        try:

            start_server(
                self.node_id,

                self.process_packet,

                lambda: (
                    self.is_frozen
                    or self._monitor_stop.is_set()
                ),

                self._server_ready
            )

        except OSError as exc:

            self.log(
                f"Loi TCP Server: {exc}",
                "ERROR"
            )

        finally:

            self._monitor_stop.set()

    # ==========================================
    # CHE DO HEADLESS
    # DUNG CHO STRESS TEST
    # ==========================================

    def _run_headless(self):

        def read_input():

            for line in sys.stdin:

                self.handle_user_input(
                    line.strip()
                )

        threading.Thread(
            target=read_input,
            daemon=True
        ).start()

        while (
            not self._monitor_stop.is_set()
            or self.is_frozen
        ):

            state = self.control.snapshot()

            peers = sorted(
                self.heartbeat.active_nodes()
            )

            phase = (
                "FROZEN"
                if self.is_frozen
                else state["phase"]
            )

            print(
                f"{MODE.upper()} | "
                f"Node {self.node_id} | "
                f"Epoch: {state['epoch']} | "
                f"Phase: {phase} | "
                f"Online: {peers} | "
                f"Next: {self.next_node}",
                flush=True
            )

            time.sleep(1)

    # ==========================================
    # KHOI DONG NODE
    # ==========================================

    def start(self):

        # ======================================
        # TCP SERVER
        # ======================================

        threading.Thread(
            target=self._run_server,
            daemon=True
        ).start()

        if not self._server_ready.wait(3):

            self._monitor_stop.set()

            raise RuntimeError(
                "Khong khoi dong duoc TCP Server"
            )

        self._tick()

        self.log(
            f"Node {self.node_id} da khoi dong "
            f"o che do {MODE.upper()}",
            "SUCCESS"
        )

        # ======================================
        # HEARTBEAT
        # ======================================

        threading.Thread(
            target=self.heartbeat.run,
            args=(self._monitor_stop,),
            daemon=True
        ).start()

        # ======================================
        # DATA REPLICATION
        # ======================================

        threading.Thread(
            target=self.data_replication.run,
            args=(self._monitor_stop,),
            daemon=True
        ).start()

        # ======================================
        # DATA VIEWS - TU DONG XUAT FILE RIENG
        # ======================================

        threading.Thread(
            target=self.data_views.run,
            args=(self._monitor_stop,),
            daemon=True
        ).start()

        # ======================================
        # TOKEN WORKER
        # TOKEN LOST
        # DISPLAY
        # ======================================

        for target in (
            self._worker,
            self.token_lost_detector.run,
            self._display_loop
        ):

            threading.Thread(
                target=target,
                daemon=True
            ).start()

        # ======================================
        # KHOI DONG GIAO DIEN
        # ======================================

        try:

            if self.headless:

                self._run_headless()

            else:

                self.ui.run()

        finally:

            self._monitor_stop.set()


# ==============================================
# MAIN
# ==============================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "node_id",
        type=int
    )

    parser.add_argument(
        "--headless",
        action="store_true"
    )

    args = parser.parse_args()

    try:

        Node(
            args.node_id,
            args.headless
        ).start()

    except KeyboardInterrupt:

        pass

    except (ValueError, RuntimeError) as exc:

        print(exc)
