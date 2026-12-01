
# applications/app_vote.py
import json
import os
import time
from datetime import datetime
from utils.logger import log

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHARED_DIR = os.path.join(ROOT_DIR, "shared_data")


def _write_json_safe(path, data):
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=4)
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.02)


def vote(node_id, candidate):
    candidate = candidate.strip().upper()

    # Chi chap nhan A hoac B
    if candidate not in ["A", "B"]:
        log(node_id, f"Ung vien {candidate} khong hop le!", "ERROR")
        return False

    vote_history_dir = os.path.join(SHARED_DIR, "vote_history")
    os.makedirs(SHARED_DIR, exist_ok=True)
    os.makedirs(vote_history_dir, exist_ok=True)

    # File tong hop so phieu
    file_tong = os.path.join(SHARED_DIR, "votes.json")

    # File lich su vote rieng cua Node
    file_rieng = os.path.join(
        vote_history_dir,
        f"node_{node_id}.json"
    )

    log(node_id, f"DANG BO PHIEU CHO: {candidate}", "WARNING")
    time.sleep(2)

    # Doc tong so phieu
    du_lieu_tong = {"A": 0, "B": 0}

    if os.path.exists(file_tong):
        try:
            with open(file_tong, "r", encoding="utf-8") as f:
                du_lieu_tong = json.load(f)

            du_lieu_tong.setdefault("A", 0)
            du_lieu_tong.setdefault("B", 0)

        except (json.JSONDecodeError, OSError):
            du_lieu_tong = {"A": 0, "B": 0}

    # Cong them phieu
    du_lieu_tong[candidate] += 1
    _write_json_safe(file_tong, du_lieu_tong)

    # Doc lich su vote cua Node
    lich_su = []

    if os.path.exists(file_rieng):
        try:
            with open(file_rieng, "r", encoding="utf-8") as f:
                lich_su = json.load(f)

            if not isinstance(lich_su, list):
                lich_su = []

        except (json.JSONDecodeError, OSError):
            lich_su = []

    # Them lan vote moi
    lan_vote = {
        "node_id": node_id,
        "candidate": candidate,
        "time": datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    }

    lich_su.append(lan_vote)
    _write_json_safe(file_rieng, lich_su)

    log(
        node_id,
        f"Vote {candidate} thanh cong. Tong phieu {candidate}: {du_lieu_tong[candidate]}",
        "SUCCESS"
    )

    return True
