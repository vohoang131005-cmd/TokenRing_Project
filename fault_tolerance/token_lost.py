# fault_tolerance/token_lost.py
import threading
import time
import uuid
from config import TOKEN_LOST_TIMEOUT
from utils.logger import log

<<<<<<< Updated upstream
=======

RECOVERY_STAGGER_SECONDS = 2.0


# ==========================================
# CO CHE CU
# Tam giu de tuong thich main.py hien tai
# ==========================================

>>>>>>> Stashed changes
class TokenLostDetector:
    def __init__(self, node_id, node_instance):
        self.node_id = node_id
        self.node = node_instance
        self.last_seen_time = time.time()
        self.running = True
        self.has_created_token = False

    def update_last_seen(self):
        self.last_seen_time = time.time()
        self.has_created_token = False

    def run(self):
        while self.running:
            time.sleep(1)
            
            # Nếu máy đang bị treo cứng thì im lặng
            if getattr(self.node, 'is_frozen', False):
                continue
<<<<<<< Updated upstream
                
            elapsed = time.time() - self.last_seen_time
            # Gian lech timeout theo node_id de tranh nhieu node cung luc tao Token trung
            effective_timeout = TOKEN_LOST_TIMEOUT + self.node_id * 2
            if elapsed > effective_timeout and not self.node.is_holding_token and not self.has_created_token:
                log(self.node_id, f"TOKEN LOST: Quá {TOKEN_LOST_TIMEOUT}s không thấy Token! Tạo Token mới...", "ERROR")
                self.has_created_token = True
                self.create_new_token()

    def create_new_token(self):
        lock = getattr(self.node, "_send_lock", None)
        if lock:
            lock.acquire()
        try:
            self.last_seen_time = time.time()
            self.node._has_seen_token = True
            next_epoch = self.node.token.get("epoch", 0) + 1
            # Gắn UUID mới và tăng epoch để thắng các bản Token cũ đã chết
            self.node.token = {
                "type": "TOKEN",
                "status": "FREE",
                "holder_id": self.node_id,
                "uuid": str(uuid.uuid4()),
                "epoch": next_epoch,
            }
            self.node.dashboard_token_holder(self.node_id)
            self.node.send_token()
        finally:
            if lock:
                lock.release()
=======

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

    def observe(self, extra_delay=0.0):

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

            # Kiem tra Token Lost Timeout (gian lech them khi khoi xuong)
            return (
                now - self.last_progress
                >= TOKEN_LOST_TIMEOUT + extra_delay
            )


    # ======================================
    # DIEU KIEN KHOI XUONG PHUC HOI TOKEN
    # ======================================

    def can_initiate(self):

        if self.stop_event.is_set():

            return False

        # Gian lech timeout theo node_id de tranh nhieu Node
        # dong loat khoi xuong tao Token moi cung mot thoi diem
        return self.observe(
            extra_delay=(
                self.node_id * RECOVERY_STAGGER_SECONDS
            )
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

                if not self.can_initiate():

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
>>>>>>> Stashed changes
