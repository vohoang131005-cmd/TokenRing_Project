
# applications/app_vote.py

import time

from utils.logger import log


# ==========================================
# THUC HIEN BO PHIEU
# ==========================================

def vote(
    node_id,
    candidate,
    data_sync,
    token
):

    candidate = candidate.strip().upper()

    if candidate not in ("A", "B"):

        log(
            node_id,
            f"Ung vien {candidate} khong hop le!",
            "ERROR"
        )

        return False

    if data_sync.node_id != node_id:

        raise ValueError(
            "Kho du lieu khong thuoc Node nay"
        )

    log(
        node_id,
        f"DANG BO PHIEU CHO: {candidate}",
        "WARNING"
    )

    # Gia lap thoi gian xu ly
    time.sleep(2)

    # Tao su kien VOTE
    data_sync.add_event(
        "VOTE",
        candidate,
        token
    )

    # Tong hop ket qua hien tai
    results = data_sync.get_vote_results()

    log(
        node_id,
        f"Vote {candidate} thanh cong!",
        "SUCCESS"
    )

    log(
        node_id,
        f"Ket qua cuc bo: "
        f"A={results['A']} | "
        f"B={results['B']}",
        "INFO"
    )

    return True


# ==========================================
# LAY TONG SO PHIEU
# ==========================================

def get_vote_results(data_sync):

    return data_sync.get_vote_results()


# ==========================================
# LAY LICH SU BO PHIEU
# ==========================================

def get_vote_history(
    data_sync,
    node_id=None
):

    events = data_sync.get_events(
        "VOTE"
    )

    history = []

    for event in events:

        if (
            node_id is not None
            and event["node_id"] != node_id
        ):

            continue

        history.append({

            "event_id": event["event_id"],

            "node_id": event["node_id"],

            "candidate": event["data"],

            "time": event["timestamp"]

        })

    return history
