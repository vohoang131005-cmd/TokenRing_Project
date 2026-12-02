
# fault_tolerance/leader_election.py

import uuid
import threading

from concurrent.futures import ThreadPoolExecutor

from core.socket_handler import request_packet


class LeaderElection:

    def __init__(
        self,
        node_id,
        session_id,
        heartbeat,
        token_state,
        can_prepare
    ):

        self.node_id = node_id

        self.session_id = session_id

        self.heartbeat = heartbeat

        self.token_state = token_state

        # Kiem tra dieu kien phuc hoi Token
        self.can_prepare = can_prepare

        self._election_lock = threading.Lock()


    # ======================================
    # LAY DANH SACH NODE DANG HOAT DONG
    # ======================================

    def members(self):

        peers = self.heartbeat.active_nodes()

        return {
            str(i): data["session_id"]
            for i, data in peers.items()
        }


    # ======================================
    # BAU NODE CO ID NHO NHAT
    # ======================================

    def candidate(self):

        peers = self.heartbeat.active_nodes()

        if not peers:
            return None

        return min(peers)


    def is_candidate(self):

        return self.candidate() == self.node_id


    # ======================================
    # TIM EPOCH LON NHAT
    # ======================================

    def highest_epoch(self):

        epoch = self.token_state.snapshot()["epoch"]

        peers = self.heartbeat.snapshots()

        for data in peers.values():

            snapshot = data.get(
                "snapshot", {}
            )

            remote_epoch = snapshot.get(
                "epoch", 0
            )

            if type(remote_epoch) is int:

                epoch = max(
                    epoch,
                    remote_epoch
                )

        return epoch


    # ======================================
    # XU LY DE XUAT EPOCH MOI
    # ======================================

    def handle(self, packet):

        if packet.get("type") != "EPOCH_PREPARE":

            return None

        epoch = packet.get("epoch")

        token_uuid = packet.get("uuid")

        leader = packet.get("leader")

        members = packet.get("members")

        response = {
            "type": "EPOCH_ACK",
            "node_id": self.node_id,
            "session_id": self.session_id,
            "epoch": epoch,
            "uuid": token_uuid,
            "accepted": False
        }

        # Kiem tra du lieu
        if (
            type(epoch) is not int
            or epoch <= 0
            or not isinstance(token_uuid, str)
            or not token_uuid
            or type(leader) is not int
            or not isinstance(members, dict)
        ):

            response["reason"] = "INVALID"

            return response

        current_members = self.members()

        # Cac Node phai thong nhat
        # danh sach thanh vien
        if members != current_members:

            response["reason"] = (
                "MEMBERSHIP_CHANGED"
            )

            return response

        # Kiem tra dung Node duoc bau
        if leader != self.candidate():

            response["reason"] = (
                "INVALID_LEADER"
            )

            return response

        # Kiem tra phien cua Leader
        if (
            members.get(str(leader))
            != packet.get("leader_session")
        ):

            response["reason"] = (
                "INVALID_LEADER_SESSION"
            )

            return response

        # Kiem tra phien cua Node hien tai
        if (
            members.get(str(self.node_id))
            != self.session_id
        ):

            response["reason"] = (
                "INVALID_SESSION"
            )

            return response

        # Kiem tra dieu kien phuc hoi
        if not self.can_prepare():

            response["reason"] = (
                "TOKEN_STILL_ACTIVE"
            )

            return response

        # Chap nhan the he Token moi
        accepted = self.token_state.prepare_epoch(
            epoch,
            token_uuid
        )

        response["accepted"] = accepted

        response["reason"] = (
            "PREPARED"
            if accepted
            else "EPOCH_REJECTED"
        )

        return response


    # ======================================
    # GUI DE XUAT TOI MOT NODE
    # ======================================

    def _prepare_peer(
        self,
        target,
        packet
    ):

        if target == self.node_id:

            response = self.handle(packet)

        else:

            response = request_packet(
                self.node_id,
                target,
                packet
            )

        if not isinstance(response, dict):

            return False

        return (
            response.get("type") == "EPOCH_ACK"

            and response.get("accepted") is True

            and response.get("node_id") == target

            and response.get("session_id")
            == packet["members"][str(target)]

            and response.get("epoch")
            == packet["epoch"]

            and response.get("uuid")
            == packet["uuid"]
        )


    # ======================================
    # PHOI HOP TAO TOKEN MOI
    # ======================================

    def propose(
        self,
        lamport_time,
        vector_clock
    ):

        # Khong cho nhieu luong cung phuc hoi
        if not self._election_lock.acquire(
            blocking=False
        ):

            return None

        try:

            members = self.members()

            if not members:

                return None

            ids = sorted(
                int(i) for i in members
            )

            # Chi Node ID nho nhat duoc de xuat
            if self.node_id != min(ids):

                return None

            if not self.can_prepare():

                return None

            # Tao Epoch moi
            epoch = self.highest_epoch() + 1

            token_uuid = uuid.uuid4().hex

            packet = {
                "type": "EPOCH_PREPARE",
                "epoch": epoch,
                "uuid": token_uuid,
                "leader": self.node_id,
                "leader_session": self.session_id,
                "members": members
            }

            # Gui de xuat song song
            # toi cac Node dang hoat dong
            with ThreadPoolExecutor(
                max_workers=len(ids)
            ) as executor:

                results = list(
                    executor.map(
                        lambda target:
                        self._prepare_peer(
                            target,
                            packet
                        ),
                        ids
                    )
                )

            # Tat ca thanh vien phai xac nhan
            if not all(results):

                return None

            # Kiem tra thanh vien khong thay doi
            if self.members() != members:

                return None

            # Kiem tra lai quyen Leader
            if not self.is_candidate():

                return None

            state = self.token_state.snapshot()

            if (
                state["epoch"] != epoch
                or state["uuid"] != token_uuid
                or state["phase"] != "WAITING"
            ):

                return None

            # Tao goi Token moi
            token = {
                "type": "TOKEN",
                "epoch": epoch,
                "uuid": token_uuid,
                "seq": 0,
                "owner": self.node_id,
                "holder_id": self.node_id,
                "session": self.session_id,
                "lamport_time": lamport_time,
                "vector_clock": list(vector_clock),
                "status": "FREE"
            }

            # main.py se tiep nhan va xu ly Token
            return token

        finally:

            self._election_lock.release()
