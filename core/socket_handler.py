# core/socket_handler.py
import socket
import json
import time
import queue
import threading
import config
from config import HOSTS, PORTS, SOCKET_TIMEOUT, TOTAL_NODES
from utils.logger import log

DASHBOARD_HOST = getattr(config, "DASHBOARD_HOST", HOSTS[0])
DASHBOARD_PORT = getattr(config, "DASHBOARD_PORT", 5050)

def send_packet(node_id, to_node_id, packet):
    try:
        client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        client.settimeout(SOCKET_TIMEOUT)
        client.connect((HOSTS[to_node_id], PORTS[to_node_id]))
        client.sendall(json.dumps(packet).encode('utf-8'))
        client.close()
        return True
    except Exception:
        return False

def _broadcast_status_worker(sender_id, current_token_holder):
    packet = {"type": "STATUS_UPDATE", "token_holder": current_token_holder}
    for i in range(TOTAL_NODES):
        if i != sender_id:  # Khong gui cho chinh minh
            try:
                client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                client.settimeout(0.1)
                client.connect((HOSTS[i], PORTS[i]))
                client.sendall(json.dumps(packet).encode('utf-8'))
                client.close()
            except Exception:
                pass


def broadcast_status(sender_id, current_token_holder):
    """Gui thong bao trang thai cho tat ca cac may (bat dong bo, khong chan luong xu ly)."""
    threading.Thread(
        target=_broadcast_status_worker,
        args=(sender_id, current_token_holder),
        daemon=True,
    ).start()


def start_server(node_id, callback, on_server_ready=None):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(('0.0.0.0', PORTS[node_id]))
    server.listen(32)
    if on_server_ready:
        on_server_ready(server)
    log(node_id, f"Đang lắng nghe tại port {PORTS[node_id]}...", "SUCCESS")

    pkt_queue = queue.Queue()

    def _worker():
        while True:
            pkt = pkt_queue.get()
            if pkt is None:
                break
            try:
                callback(pkt)
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True).start()

    while True:
        try:
            conn, addr = server.accept()
        except OSError:
            pkt_queue.put(None)
            break
        try:
            data = conn.recv(4096).decode('utf-8')
            conn.close()
            if data:
                pkt_queue.put(json.loads(data))
        except Exception:
            pass


class DashboardReporter:
    """Gui trang thai heartbeat, clock, token va log ve Dashboard qua TCP (khong chan luong chinh)."""

    def __init__(self, host=DASHBOARD_HOST, port=DASHBOARD_PORT, on_connect=None):
        self.host = host
        self.port = port
        self.on_connect = on_connect
        self._queue = queue.Queue(maxsize=500)
        self._running = False

    def start(self):
        if self._running:
            return
        self._running = True
        threading.Thread(target=self._run, daemon=True).start()

    def send(self, packet):
        if not self._running:
            return
        try:
            self._queue.put_nowait(packet)
        except queue.Full:
            try:
                self._queue.get_nowait()
                self._queue.put_nowait(packet)
            except queue.Empty:
                pass

    def _send_line(self, sock, packet):
        payload = (json.dumps(packet, ensure_ascii=False) + "\n").encode("utf-8")
        sock.sendall(payload)

    def _run(self):
        sock = None
        while self._running:
            if sock is None:
                try:
                    candidate = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    candidate.settimeout(1.5)
                    candidate.connect((self.host, self.port))
                    candidate.settimeout(2.0)
                    sock = candidate
                    if self.on_connect:
                        for pkt in self.on_connect():
                            self._send_line(sock, pkt)
                except OSError:
                    if sock is not None:
                        try:
                            sock.close()
                        except OSError:
                            pass
                        sock = None
                    time.sleep(2.0)
                    continue

            try:
                pkt = self._queue.get(timeout=1.0)
            except queue.Empty:
                continue

            try:
                self._send_line(sock, pkt)
            except OSError:
                try:
                    sock.close()
                except OSError:
                    pass
                sock = None
                time.sleep(2.0)