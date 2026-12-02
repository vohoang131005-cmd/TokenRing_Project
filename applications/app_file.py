
# applications/app_file.py

import time
from utils.logger import log


# ==========================================
# GHI DU LIEU FILE
# ==========================================

def write_shared_file(
    node_id,
    data,
    data_sync,
    token
):

    data = data.strip()

    if not data:

        raise ValueError(
            "Noi dung khong duoc de trong"
        )

    if len(data.encode("utf-8")) > 4096:

        raise ValueError(
            "Noi dung vuot qua 4096 bytes"
        )

    if data_sync.node_id != node_id:

        raise ValueError(
            "Kho du lieu khong thuoc Node nay"
        )

    log(
        node_id,
        f"DANG GHI FILE: {data}",
        "WARNING"
    )

    # Gia lap thoi gian ghi
    time.sleep(2)

    # Tao su kien FILE
    event = data_sync.add_event(
        "FILE",
        data,
        token
    )

    log(
        node_id,
        "Ghi file cuc bo thanh cong!",
        "SUCCESS"
    )

    return event


# ==========================================
# DOC DU LIEU FILE CUA TAT CA NODE
# ==========================================

def read_shared_file(data_sync):

    events = data_sync.get_events(
        "FILE"
    )

    return "".join(

        f"[Node {event['node_id']}] "
        f"{event['data']}\n"

        for event in events
    )


# ==========================================
# DOC DU LIEU RIENG CUA MOT NODE
# ==========================================

def read_node_file(data_sync, node_id):

    events = data_sync.get_events(
        "FILE"
    )

    return "".join(

        f"[Node {event['node_id']}] "
        f"{event['data']}\n"

        for event in events

        if event["node_id"] == node_id
    )
