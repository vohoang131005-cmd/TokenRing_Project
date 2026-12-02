
# fault_tolerance/peer_token.py

import os
import json

from pathlib import Path
from copy import deepcopy
from threading import RLock


class PeerTokenState:

    # ==========================================
    # KHOI TAO TRANG THAI TOKEN
    # ==========================================

    def __init__(self, node_id, session_id, epoch_path=None):

        self.node_id = node_id
        self.session_id = session_id

        self.epoch = 0
        self.uuid = None

        self.phase = "WAITING"

        self.token = None
        self.pending = None
        self.last_received = None

        self.lock = RLock()

        self.epoch_path = (
            Path(epoch_path)
            if epoch_path is not None
            else None
        )

        # Doc Epoch da luu tu lan chay truoc
        if self.epoch_path and self.epoch_path.exists():

            with self.epoch_path.open(
                encoding="utf-8"
            ) as f:

                data = json.load(f)

            epoch = data["epoch"]
            token_uuid = data["uuid"]

            if (
                type(epoch) is not int
                or epoch <= 0
                or not isinstance(token_uuid, str)
                or not token_uuid
            ):

                raise ValueError(
                    "File Epoch khong hop le"
                )

            self.epoch = epoch
            self.uuid = token_uuid


    # ==========================================
    # DINH DANH TOKEN
    # ==========================================

    @staticmethod
    def key(packet):

        return tuple(
            packet.get(k)
            for k in (
                "epoch",
                "uuid",
                "seq",
                "owner",
                "session"
            )
        )


    # ==========================================
    # LUU EPOCH CUC BO
    # ==========================================

    def _set_epoch(self, epoch, token_uuid):

        # Luu Epoch truoc khi xac nhan
        if self.epoch_path is not None:

            self.epoch_path.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            tmp = self.epoch_path.with_suffix(
                ".tmp"
            )

            with tmp.open(
                "w",
                encoding="utf-8"
            ) as f:

                json.dump(
                    {
                        "epoch": epoch,
                        "uuid": token_uuid
                    },
                    f
                )

            os.replace(
                tmp,
                self.epoch_path
            )

        self.epoch = epoch
        self.uuid = token_uuid

        self.phase = "WAITING"

        self.token = None
        self.pending = None
        self.last_received = None


    # ==========================================
    # CHUAN BI THE HE TOKEN MOI
    # ==========================================

    def prepare_epoch(self, epoch, token_uuid):

        with self.lock:

            if (
                type(epoch) is not int
                or epoch <= 0
                or not isinstance(token_uuid, str)
                or not token_uuid
            ):

                return False

            # Khong huy Token khi Node dang giu
            # hoac dang xu ly vung gang
            if self.phase in ("HELD", "BUSY"):

                return False

            # Epoch hien tai
            if epoch == self.epoch:

                return token_uuid == self.uuid

            # Tu choi Epoch cu
            if epoch < self.epoch:

                return False

            # Chap nhan Epoch moi
            self._set_epoch(
                epoch,
                token_uuid
            )

            return True


    # ==========================================
    # DONG BO EPOCH KHI NODE JOIN LAI
    # ==========================================

    def adopt_epoch(self, epoch, token_uuid):

        with self.lock:

            if (
                type(epoch) is not int
                or epoch <= self.epoch
                or not isinstance(token_uuid, str)
                or not token_uuid
            ):

                return False

            # Khong cat ngang tac vu vung gang
            if self.phase == "BUSY":

                return False

            # Loai bo Token thuoc Epoch cu
            self._set_epoch(
                epoch,
                token_uuid
            )

            return True


    # ==========================================
    # NHAN TOKEN
    # ==========================================

    def receive(self, packet):

        with self.lock:

            ack = {
                k: packet.get(k)
                for k in (
                    "epoch",
                    "uuid",
                    "seq",
                    "owner",
                    "session"
                )
            }

            ack.update(
                type="TOKEN_ACK",
                accepted=False,
                reason="INVALID"
            )

            # Kiem tra Token hop le
            if (
                packet.get("type") != "TOKEN"

                or self.uuid is None

                or packet.get("epoch") != self.epoch

                or packet.get("uuid") != self.uuid

                or packet.get("owner") != self.node_id

                or packet.get("session") != self.session_id

                or type(packet.get("seq")) is not int

                or packet["seq"] < 0
            ):

                return ack

            # ==================================
            # KIEM TRA TOKEN TRUNG HOAC TOKEN CU
            # ==================================

            if self.last_received is not None:

                # Token da nhan truoc do
                if (
                    self.key(packet)
                    == self.key(self.last_received)
                ):

                    ack.update(
                        accepted=True,
                        reason="DUPLICATE_ACK"
                    )

                    return ack

                # Token co Sequence cu
                if (
                    packet["seq"]
                    <= self.last_received["seq"]
                ):

                    ack["reason"] = "OLD_SEQUENCE"

                    return ack

            # Khong nhan them Token khi dang giu
            if self.phase in ("HELD", "BUSY"):

                ack["reason"] = "ALREADY_HOLDING"

                return ack

            # Kiem tra Token dang ban giao
            if (
                self.pending is not None

                and packet["seq"]
                <= self.pending["seq"]
            ):

                ack["reason"] = "OLD_SEQUENCE"

                return ack

            # ==================================
            # CHAP NHAN TOKEN MOI
            # ==================================

            self.token = deepcopy(packet)

            self.last_received = deepcopy(packet)

            self.pending = None

            self.phase = "HELD"

            ack.update(
                accepted=True,
                reason="RECEIVED"
            )

            return ack


    # ==========================================
    # VAO VUNG GANG
    # ==========================================

    def enter_critical(self):

        with self.lock:

            # Chi Node dang giu Token moi
            # duoc phep vao vung gang
            if (
                self.phase != "HELD"
                or self.token is None
            ):

                return False

            self.phase = "BUSY"

            return True


    # ==========================================
    # ROI VUNG GANG
    # ==========================================

    def leave_critical(self):

        with self.lock:

            if self.phase != "BUSY":

                return False

            self.phase = "HELD"

            return True


    # ==========================================
    # CHUAN BI CHUYEN TOKEN
    # ==========================================

    def begin_send(
        self,
        target,
        target_session,
        lamport_time,
        vector_clock
    ):

        with self.lock:

            # Chi chuyen Token khi dang giu
            # va khong xu ly vung gang
            if (
                self.phase != "HELD"
                or self.token is None
                or target == self.node_id
            ):

                return None

            packet = deepcopy(self.token)

            # Cap nhat thong tin Token
            packet.update(
                seq=packet["seq"] + 1,
                owner=target,
                holder_id=target,
                session=target_session,
                lamport_time=lamport_time,
                vector_clock=list(vector_clock),
                status="FREE"
            )

            # Tu bo quyen su dung Token
            # truoc khi gui sang Node khac
            self.pending = packet

            self.token = None

            self.phase = "SENDING"

            return deepcopy(packet)


    # ==========================================
    # XAC NHAN DA BAN GIAO TOKEN
    # ==========================================

    def confirm_send(self, ack):

        with self.lock:

            if (
                self.phase != "SENDING"

                or self.pending is None

                or not isinstance(ack, dict)

                or ack.get("type") != "TOKEN_ACK"

                or ack.get("accepted") is not True

                or self.key(ack)
                != self.key(self.pending)
            ):

                return False

            # Ban giao Token thanh cong
            self.pending = None

            self.phase = "WAITING"

            return True


    # ==========================================
    # LAY TRANG THAI HIEN TAI
    # ==========================================

    def snapshot(self):

        with self.lock:

            return {
                "epoch": self.epoch,

                "uuid": self.uuid,

                "phase": self.phase,

                "token": deepcopy(self.token),

                "pending": deepcopy(self.pending)
            }
