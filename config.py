
# config.py

import os
import json
import ipaddress
from pathlib import Path

# ==========================================
# CAU HINH CHUNG
# ==========================================

TOTAL_NODES = 6

PORTS = [5001, 5002, 5003, 5004, 5005, 5006]

TOKEN_SPEED = 1.0

TOKEN_HOLD_TIMEOUT = 15
TOKEN_LOST_TIMEOUT = 15
SOCKET_TIMEOUT = 3

HEARTBEAT_INTERVAL = 1.0
HEARTBEAT_TIMEOUT = 5.0

ROOT_DIR = Path(__file__).resolve().parent

# Mac dinh chay Local
MODE = os.getenv(
    "TOKEN_RING_MODE", "local"
).strip().lower()


# ==========================================
# LOCAL MODE
# ==========================================

if MODE == "local":

    HOSTS = ["127.0.0.1"] * TOTAL_NODES

    BIND_HOST = "127.0.0.1"


# ==========================================
# LAN MODE
# ==========================================

elif MODE == "lan":

    config_path = ROOT_DIR / "config_lan.json"

    with open(config_path, encoding="utf-8") as f:
        lan_config = json.load(f)

    HOSTS = lan_config["hosts"]

    if (
        not isinstance(HOSTS, list)
        or len(HOSTS) != TOTAL_NODES
    ):
        raise ValueError(
            "Can dung 6 dia chi IP cho 6 Node"
        )

    for host in HOSTS:

        ip = ipaddress.IPv4Address(host)

        if (
            ip.is_loopback
            or ip.is_unspecified
            or ip.is_multicast
        ):
            raise ValueError(
                f"IP LAN khong hop le: {host}"
            )

    if len(set(HOSTS)) != TOTAL_NODES:
        raise ValueError(
            "6 may phai co 6 dia chi IP khac nhau"
        )

    BIND_HOST = "0.0.0.0"


# ==========================================
# KIEM TRA CHE DO
# ==========================================

else:

    raise ValueError(
        "TOKEN_RING_MODE phai la local hoac lan"
    )
