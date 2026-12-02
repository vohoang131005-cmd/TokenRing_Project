
# main.py

import os
import sys
import time
import uuid
import queue
import sqlite3
import threading

from config import (
    TOTAL_NODES,
    TOKEN_SPEED,
    TOKEN_LOST_TIMEOUT
)

from core.socket_handler import (
    send_packet,
    start_server
)

from fault_tolerance.token_state import (
    TokenState,
    SHARED,
    active_nodes,
    same_token,
    write_json
)

from fault_tolerance.token_duplicate import resolve_token_conflict
from fault_tolerance.token_lost import TokenLostDetector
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


class Node:

    def __init__(self, node_id):

        if not 0 <= node_id < TOTAL_NODES:
            raise ValueError("Node ID khong hop le")

        self.node_id = node_id

        self.next_node = (
            node_id + 1
        ) % TOTAL_NODES

        self.data_queue = queue.Queue()
        self._packets = queue.Queue()

        self._session_id = uuid.uuid4().hex

        self._monitor_stop = threading.Event()
        self._server_ready = threading.Event()
        self._server_finished = threading.Event()

        self._heartbeat_lock = threading.Lock()
        self._clock_lock = threading.RLock()

        self.is_frozen = False

        self._known_down = set()
        self._last_peers = None

        # Dong ho logic
        self.lamport = LamportClock()

        self.vector_clock = VectorClock(
            node_id,
            TOTAL_NODES
        )

        # Quan ly trang thai Token
        self.control = TokenState()

        self.watchdog = Watchdog(
            node_id,
            self
        )

        self.token_lost_detector = TokenLostDetector(
            node_id,
            self
        )

        self.ui = TerminalUI(
            node_id,
            self.handle_user_input
        )

        self.heartbeat_file = os.path.join(
            SHARED,
            f"heartbeat_node_{node_id}.json"
        )

        self.clock_file = os.path.join(
            SHARED,
            f"clock_node_{node_id}.json"
        )

    # ==============================================
    # LOGGER
    # ==============================================

    def log(self, message, level="INFO"):

        logger.log(
            self.node_id,
            message,
            level
        )

    # ==============================================
    # KIEM TRA NODE DANG HOAT DONG
    # ==============================================

    def _online(self):

        return (
            self._server_ready.is_set()
            and not self.is_frozen
            and not self._monitor_stop.is_set()
        )

    # ==============================================
    # KIEM TRA QUYEN SO HUU TOKEN
    # ==============================================

    def _mine(self, state):

        return bool(
            state
            and state.get("owner") == self.node_id
            and state.get("session") == self._session_id
        )

    # ==============================================
    # THU TU CAC NODE TRONG VONG
    # ==============================================

    def _ordered(self):

        return [
            (self.node_id + offset) % TOTAL_NODES
            for offset in range(
                1,
                TOTAL_NODES + 1
            )
        ]

    # ==============================================
    # DOC DONG HO LOGIC
    # ==============================================

    def _clocks(self):

        with self._clock_lock:

            return (
                self.lamport.time,
                list(self.vector_clock.vector)
            )

    # ==============================================
    # CAP NHAT DONG HO LOGIC
    # ==============================================

    def _tick(self, packet=None):

        with self._clock_lock:

            if packet:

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

            value, vector = self._clocks()

            try:

                write_json(
                    self.clock_file,
                    {
                        "node_id": self.node_id,
                        "lamport_clock": value,
                        "vector_clock": vector,
                        "updated_at": time.time()
                    },
                    self._session_id
                )

            except OSError as exc:

                self.log(
                    f"Loi luu Clock: {exc}",
                    "WARNING"
                )

            return value, vector

    # ==============================================
    # HEARTBEAT VA DONG BO GIAO DIEN
    # ==============================================

    def _heartbeat(self, stopped=False):

        with self._heartbeat_lock:

            if stopped or self._monitor_stop.is_set():

                state = "OFFLINE"

            elif self.is_frozen:

                state = "FROZEN"

            elif self._online():

                state = "ONLINE"

            else:

                state = "OFFLINE"

            peers = active_nodes()

            if state == "ONLINE":

                peers[self.node_id] = {
                    "session_id": self._session_id
                }

            # Tim Node ke tiep con hoat dong
            self.next_node = next(
                (
                    i for i in self._ordered()
                    if i in peers
                ),
                self.node_id
            )

            try:

                token = self.control.read()

            except sqlite3.Error:

                token = None

            owner = (
                token.get("owner")
                if token
                else None
            )

            known = bool(
                token
                and owner in peers
                and peers[owner].get("session_id")
                == token.get("session")
            )

            # Khong hien thi Token cu da qua han
            if known and token.get("phase") != "BUSY":

                known = (
                    time.time() - token["updated_at"]
                    <= TOKEN_LOST_TIMEOUT
                )

            phase = "UNKNOWN"

            if known:

                if self._mine(token):

                    phase = {
                        "HELD": "HOLDING",
                        "BUSY": "BUSY",
                        "IN_FLIGHT": "SENDING"
                    }.get(
                        token["phase"],
                        "UNKNOWN"
                    )

                else:

                    phase = "WAITING"

            value, vector = self._clocks()

            data = {
                "schema_version": 2,
                "protocol": 3,
                "node_id": self.node_id,
                "session_id": self._session_id,
                "pid": os.getpid(),
                "updated_at": time.time(),
                "state": state,
                "phase": phase,
                "lamport_clock": value,
                "vector_clock": vector,
                "token_uuid": (
                    token["uuid"]
                    if known
                    else None
                ),
                "epoch": (
                    token["epoch"]
                    if known
                    else None
                ),
                "next_node": self.next_node,
                "queue_size": self.data_queue.qsize()
            }

            try:

                write_json(
                    self.heartbeat_file,
                    data,
                    self._session_id
                )

            except OSError:

                pass

            # Node bi treo hoac da dung
            if state != "ONLINE":

                if state == "FROZEN":

                    self.ui.update_status(
                        "MAY DANG BI TREO CUNG...",
                        False
                    )

                return

            # Cap nhat TECH INFO
            self.ui.update_tech_info(
                value,
                data["token_uuid"] or "?",
                vector
            )

            # Cap nhat trang thai Token
            if not known:

                self.ui.update_status(
                    "CHUA XAC DINH TOKEN / DANG PHUC HOI",
                    False
                )

            elif token["phase"] == "IN_FLIGHT":

                self.ui.update_status(
                    f"TOKEN DANG CHUYEN TOI NODE {owner} "
                    "(CHUA XAC NHAN)",
                    False
                )

            elif self._mine(token):

                text = (
                    "DANG XU LY VUNG GANG"
                    if phase == "BUSY"
                    else "SAN SANG GHI"
                )

                self.ui.update_status(
                    text,
                    True
                )

            else:

                self.ui.update_status(
                    f"DANG DOI TOKEN (Token o Node {owner})",
                    False
                )

            # Phat hien Node tham gia lai
            peer_sessions = {
                i: p["session_id"]
                for i, p in peers.items()
                if i != self.node_id
            }

            if self._last_peers is not None:

                for i, session in peer_sessions.items():

                    if self._last_peers.get(i) != session:

                        self.log(
                            f"Node {i} JOIN lai vong tron!",
                            "SUCCESS"
                        )

            self._last_peers = peer_sessions

    # ==============================================
    # HEARTBEAT DINH KY
    # ==============================================

    def _heartbeat_loop(self):

        while not self._monitor_stop.is_set():

            self._heartbeat()

            self._monitor_stop.wait(0.5)

    # ==============================================
    # KHOI DONG SERVER TCP
    # ==============================================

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
                f"Loi Server: {exc}",
                "ERROR"
            )

        finally:

            self._server_finished.set()

    # ==============================================
    # NHAN YEU CAU TU NGUOI DUNG
    # ==============================================

    def handle_user_input(self, msg):

        if self._online():

            self.data_queue.put(msg)

            self._tick()

            self.log(
                f"Da them '{msg}' vao hang doi.",
                "SUCCESS"
            )

    # ==============================================
    # KHOI DONG NODE
    # ==============================================

    def start(self):

        threading.Thread(
            target=self._run_server,
            daemon=True
        ).start()

        # Doi Server mo cong thanh cong
        while not self._server_ready.wait(0.05):

            if self._server_finished.is_set():

                raise RuntimeError(
                    "Khong mo duoc cong TCP cua Node"
                )

        self._tick()

        self.log(
            "Node da khoi dong.",
            "SUCCESS"
        )

        self._heartbeat()

        # Khoi dong cac luong xu ly
        for target in (
            self._heartbeat_loop,
            self._worker,
            self.token_lost_detector.run
        ):

            threading.Thread(
                target=target,
                daemon=True
            ).start()

        try:

            self.ui.run()

        finally:

            self._monitor_stop.set()

            self._heartbeat(stopped=True)

    # ==============================================
    # PHUC HOI TOKEN
    # ==============================================

    @staticmethod
    def _token_alive(state, peers):

        if not state:
            return False

        owner = state.get("owner")
        peer = peers.get(owner)

        if not peer or peer.get("session_id") != state.get("session"):
            return False

        return (
            time.time() - state["updated_at"]
            <= TOKEN_LOST_TIMEOUT
        )

    def _requeue_front(self, data):

        with self.data_queue.mutex:
            self.data_queue.queue.appendleft(data)

    def recover_token(self):

        if not self._online():
            return

        peers = active_nodes()
        peers[self.node_id] = {
            "session_id": self._session_id
        }

        old = self.control.read()

        # Token van con hoat dong
        if self._token_alive(old, peers):
            return

        # Khoa SQLite de tranh nhieu Node
        # cung tao Token moi
        with self.control.transaction(
            timeout=0.2
        ) as db:

            old = self.control.load(db)
            peers = active_nodes()

            if not self._online():
                return

            peers[self.node_id] = {
                "session_id": self._session_id
            }

            # Kiem tra lai sau khi lay duoc khoa
            if self._token_alive(old, peers):
                return

            # Chon Node song ke tiep sau owner cu (neu khoi tao moi thi chon min(peers))
            prev_owner = old.get("owner") if old else None
            if isinstance(prev_owner, int):
                elected = next(
                    (
                        (prev_owner + offset) % TOTAL_NODES
                        for offset in range(1, TOTAL_NODES + 1)
                        if (prev_owner + offset) % TOTAL_NODES in peers
                    ),
                    min(peers)
                )
            else:
                elected = min(peers)

            if self.node_id != elected:
                return

            value, vector = self._clocks()

            if old:

                value = max(
                    value,
                    old.get("lamport_time", 0)
                )

                vector = [
                    max(a, b)
                    for a, b in zip(
                        vector,
                        old.get("vector_clock", vector)
                    )
                ]

            # Tao the he Token moi
            token = self.control.save(
                db,
                {
                    "type": "TOKEN",
                    "epoch": (
                        old["epoch"] + 1
                        if old
                        else 1
                    ),
                    "uuid": uuid.uuid4().hex,
                    "seq": 0,
                    "owner": self.node_id,
                    "session": self._session_id,
                    "phase": "IN_FLIGHT",
                    "status": "FREE",
                    "holder_id": self.node_id,
                    "lamport_time": value,
                    "vector_clock": vector
                }
            )

        if old:

            self.log(
                f"TOKEN LOST: Tao Token moi "
                f"epoch={token['epoch']} "
                f"UUID={token['uuid'][:8]}",
                "WARNING"
            )

        else:

            self.log(
                f"Khoi tao Token epoch=1 "
                f"UUID={token['uuid'][:8]}",
                "SUCCESS"
            )

        self._packets.put(token)

    # ==============================================
    # NHAN GOI TIN TCP
    # ==============================================

    def process_packet(self, packet):

        if (
            self._online()
            and isinstance(packet, dict)
            and packet.get("type") == "TOKEN"
        ):

            self._packets.put(packet)

        # Trang thai Token duoc doc tu TokenState.
        # Khong su dung STATUS_UPDATE cu.

    # ==============================================
    # LUONG XU LY TOKEN
    # ==============================================

    def _worker(self):

        while not self._monitor_stop.is_set():

            try:

                packet = self._packets.get(
                    timeout=0.2
                )

            except queue.Empty:

                continue

            if not self._online():

                continue

            try:

                self._receive_token(packet)

            except Exception as exc:

                self.log(
                    f"Loi xu ly Token: {exc}",
                    "ERROR"
                )

    # ==============================================
    # KIEM TRA VA NHAN TOKEN
    # ==============================================

    def _receive_token(self, packet):

        with self.control.transaction() as db:

            current = self.control.load(db)

            token = resolve_token_conflict(
                self.node_id,
                current,
                packet
            )

            if (
                token
                and self._mine(token)
                and self._online()
            ):

                token = self.control.save(
                    db,
                    dict(token, phase="HELD")
                )

            else:

                token = None

        # Token cu hoac Token trung
        if token is None:

            self.log(
                f"Bo Token cu/trung "
                f"epoch={packet.get('epoch')} "
                f"seq={packet.get('seq')}",
                "WARNING"
            )

            return

        # Cap nhat dong ho
        self._tick(token)

        # Chi ghi Benchmark sau khi Token hop le quay ve Node 0 (bo qua luc moi khoi tao seq=0)
        if self.node_id == 0 and token.get("seq", 0) > 0:

            self.log(
                f"BENCHMARK_END:{time.time()}"
            )

        self.watchdog.start_timer()

        try:

            while (
                self._online()
                and not self.watchdog.expired()
            ):

                try:

                    data = self.data_queue.get_nowait()

                except queue.Empty:

                    break

                # Kiem tra quyen so huu truoc
                # khi vao vung gang
                with self.control.transaction() as db:

                    state = self.control.load(db)

                    if (
                        not same_token(state, token)
                        or state["phase"] != "HELD"
                    ):

                        self._requeue_front(data)

                        return

                    self.control.save(
                        db,
                        dict(
                            state,
                            phase="BUSY",
                            status="BUSY"
                        )
                    )

                # ==================================
                # GIA LAP NODE BI TREO
                # ==================================

                if data.strip().upper() == "TREO":

                    self.is_frozen = True

                    self.log(
                        "GIA LAP MAY BI TREO CUNG!",
                        "ERROR"
                    )

                    self._heartbeat()

                    return

                # ==================================
                # THUC HIEN VUNG GANG
                # ==================================

                with self.control.transaction(
                    timeout=10
                ) as db:

                    state = self.control.load(db)

                    if (
                        not same_token(state, token)
                        or state["phase"] != "BUSY"
                    ):

                        self._requeue_front(data)

                        return

                    if not self._online():

                        self._requeue_front(data)

                        return

                    # Khoa chung trong luc thuc hien
                    # tac vu, tranh phuc hoi Token
                    # khi Node van dang ghi du lieu.
                    try:

                        self._execute(data)

                    except Exception as exc:

                        self.log(
                            f"Loi ung dung: {exc}",
                            "ERROR"
                        )

                    self.control.save(
                        db,
                        dict(
                            state,
                            phase="HELD",
                            status="FREE"
                        )
                    )

            # Watchdog khong cat ngang tac vu
            if self.watchdog.expired():

                self.log(
                    "WATCHDOG: Het luot giu Token, "
                    "chuyen tiep sau tac vu hien tai.",
                    "WARNING"
                )

        finally:

            self.watchdog.stop_timer()

        if self._online():

            self.send_token(token)

    # ==============================================
    # CAC UNG DUNG
    # ==============================================

    def _execute(self, data):

        parts = data.strip().split(
            maxsplit=1
        )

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

        # VOTE
        if command == "VOTE":

            if argument.upper() in ("A", "B"):

                vote(
                    self.node_id,
                    argument.upper()
                )

            else:

                self.log(
                    "Cu phap: VOTE A hoac VOTE B",
                    "WARNING"
                )

        # PRINT
        elif command == "PRINT":

            print_document(
                self.node_id,
                "VOTE"
                if argument.upper() == "VOTE"
                else "DATA"
            )

        # GAME
        elif command == "GAME":

            play_game(
                self.node_id,
                data
            )

        # BLOCKCHAIN
        elif command == "BLOCK":

            if argument:

                add_block(
                    self.node_id,
                    argument
                )

            else:

                self.log(
                    "Cu phap: BLOCK <noi dung>",
                    "WARNING"
                )

        # FILE
        else:

            write_shared_file(
                self.node_id,
                data
            )

    # ==============================================
    # TRUYEN TOKEN VA BYPASS
    # ==============================================

    def send_token(self, token):

        if (
            self._monitor_stop.wait(TOKEN_SPEED)
            or not self._online()
        ):

            return

        peers = active_nodes()

        peers[self.node_id] = {
            "session_id": self._session_id
        }

        self._known_down.intersection_update(
            set(range(TOTAL_NODES)) - set(peers)
        )

        benchmark_started = False
        bypassed = False

        # Duyet theo thu tu cua vong logic
        for target in self._ordered():

            if not self._online():
                return

            # Bo qua Node OFFLINE va FROZEN
            if target not in peers:

                if target not in self._known_down:

                    self.log(
                        f"Node {target} khong hoat dong! "
                        "Kich hoat Bypass...",
                        "WARNING"
                    )

                    self._known_down.add(target)

                    bypassed = True

                continue

            value, vector = self._tick()

            # Dang ky lan ban giao Token
            with self.control.transaction() as db:

                current = self.control.load(db)

                if (
                    not same_token(current, token)
                    or current["phase"] != "HELD"
                    or not self._online()
                ):

                    return

                pending = self.control.save(
                    db,
                    dict(
                        current,
                        seq=current["seq"] + 1,
                        owner=target,
                        holder_id=target,
                        session=peers[target]["session_id"],
                        phase="IN_FLIGHT",
                        status="FREE",
                        lamport_time=value,
                        vector_clock=vector
                    )
                )

            # Ghi Benchmark
            if (
                self.node_id == 0
                and not benchmark_started
            ):

                self.log(
                    f"BENCHMARK_START:{time.time()}"
                )

                benchmark_started = True

            # Neu chi con mot Node hoat dong,
            # cho Token quay lai chinh Node do.
            if target == self.node_id:

                self._packets.put(pending)

                return

            # Gui Token qua TCP Socket
            if send_packet(
                self.node_id,
                target,
                pending
            ):

                if bypassed:

                    self.log(
                        f"Bypass: da chuyen Token sang "
                        f"Node {target} (cho xac nhan).",
                        "SUCCESS"
                    )

                return

            # Gui that bai, thu Node tiep theo
            self.log(
                f"Gui Token toi Node {target} that bai! "
                "Thu Bypass...",
                "WARNING"
            )

            bypassed = True

            # Chi lay lai Token neu Node nhan
            # chua xac nhan ban giao.
            with self.control.transaction() as db:

                current = self.control.load(db)

                if (
                    not same_token(current, pending)
                    or current["phase"] != "IN_FLIGHT"
                ):

                    return

                token = self.control.save(
                    db,
                    dict(
                        current,
                        owner=self.node_id,
                        holder_id=self.node_id,
                        session=self._session_id,
                        phase="HELD"
                    )
                )


# ==================================================
# CHAY CHUONG TRINH
# ==================================================

if __name__ == "__main__":

    if len(sys.argv) != 2:

        sys.exit(
            "Cach dung: python main.py <node_id>"
        )

    try:

        Node(
            int(sys.argv[1])
        ).start()

    except (
        ValueError,
        RuntimeError,
        KeyboardInterrupt
    ) as exc:

        if str(exc):

            print(exc)
