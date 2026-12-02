
# core/socket_handler.py

import socket
import json
import threading
import time

from config import (
    HOSTS,
    PORTS,
    SOCKET_TIMEOUT,
    TOTAL_NODES,
    BIND_HOST
)

from utils.logger import log


MAX_PACKET_SIZE = 4 * 1024 * 1024


# ==========================================
# DOC GOI TIN JSON
# ==========================================

def read_packet(conn):

    chunks = bytearray()

    while True:

        data = conn.recv(4096)

        if not data:
            break

        chunks.extend(data)

        if len(chunks) > MAX_PACKET_SIZE:
            raise ValueError("Goi tin qua lon")

    if not chunks:
        return None

    packet = json.loads(
        chunks.decode("utf-8")
    )

    if not isinstance(packet, dict):
        raise ValueError("Goi tin khong hop le")

    return packet


# ==========================================
# GUI GOI TIN JSON
# ==========================================

def write_packet(conn, packet):

    data = json.dumps(
        packet,
        ensure_ascii=False
    ).encode("utf-8")

    if len(data) > MAX_PACKET_SIZE:
        raise ValueError("Goi tin qua lon")

    conn.sendall(data)

    conn.shutdown(socket.SHUT_WR)


# ==========================================
# GUI GOI TIN THONG THUONG
# ==========================================

def send_packet(node_id, to_node_id, packet):

    try:

        with socket.create_connection(
            (
                HOSTS[to_node_id],
                PORTS[to_node_id]
            ),
            timeout=SOCKET_TIMEOUT
        ) as client:

            write_packet(client, packet)

        return True

    except (OSError, ValueError, TypeError):

        return False


# ==========================================
# GUI YEU CAU VA NHAN PHAN HOI
# ==========================================

def request_packet(node_id, to_node_id, packet):

    try:

        with socket.create_connection(
            (
                HOSTS[to_node_id],
                PORTS[to_node_id]
            ),
            timeout=SOCKET_TIMEOUT
        ) as client:

            request = dict(packet)

            request["_rpc"] = True

            write_packet(client, request)

            response = read_packet(client)

            return response

    except (OSError, ValueError, TypeError):

        return None


# ==========================================
# BROADCAST TRANG THAI
# ==========================================

def broadcast_status(
    sender_id,
    current_token_holder,
    lamport_time=0
):

    packet = {
        "type": "STATUS_UPDATE",
        "token_holder": current_token_holder,
        "sender_id": sender_id,
        "lamport_time": lamport_time,
        "timestamp": time.time()
    }

    for i in range(TOTAL_NODES):

        if i == sender_id:
            continue

        threading.Thread(
            target=send_packet,
            args=(sender_id, i, packet),
            daemon=True
        ).start()


# ==========================================
# XU LY KET NOI
# ==========================================

def handle_connection(
    conn,
    addr,
    callback,
    node_id
):

    with conn:

        try:

            conn.settimeout(SOCKET_TIMEOUT)

            packet = read_packet(conn)

            if packet is None:
                return

            # Kiem tra goi tin co can phan hoi
            need_response = packet.pop(
                "_rpc", False
            )

            # Xu ly goi tin
            response = callback(packet)

            # Tra ket qua cho Node gui
            if need_response:

                if not isinstance(response, dict):

                    response = {
                        "type": "ERROR",
                        "message": "No response"
                    }

                write_packet(
                    conn,
                    response
                )

        except Exception as e:

            log(
                node_id,
                f"Loi nhan goi tin tu {addr}: {e}",
                "ERROR"
            )


# ==========================================
# KHOI DONG TCP SERVER
# ==========================================

def start_server(
    node_id,
    callback,
    is_frozen_fn=None,
    ready_event=None
):

    with socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    ) as server:

        server.setsockopt(
            socket.SOL_SOCKET,
            socket.SO_REUSEADDR,
            1
        )

        try:

            server.bind(
                (BIND_HOST, PORTS[node_id])
            )

            server.listen(50)

            server.settimeout(0.5)

            if ready_event is not None:

                ready_event.set()

            log(
                node_id,
                f"Dang lang nghe tai "
                f"{BIND_HOST}:{PORTS[node_id]}",
                "SUCCESS"
            )

            while True:

                if is_frozen_fn and is_frozen_fn():
                    break

                try:

                    conn, addr = server.accept()

                except socket.timeout:

                    continue

                if is_frozen_fn and is_frozen_fn():

                    conn.close()
                    break

                threading.Thread(
                    target=handle_connection,
                    args=(
                        conn,
                        addr,
                        callback,
                        node_id
                    ),
                    daemon=True
                ).start()

        finally:

            if ready_event is not None:

                ready_event.clear()
