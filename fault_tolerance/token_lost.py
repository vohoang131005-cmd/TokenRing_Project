# fault_tolerance/token_lost.py
import threading
import time
import uuid
from config import TOKEN_LOST_TIMEOUT
from utils.logger import log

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