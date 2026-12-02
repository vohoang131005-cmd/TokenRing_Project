# utils/logger.py

from datetime import datetime
import os
import re
import threading
import unicodedata

LOGS = {}
LOG_HISTORY = {}
LOG_SEQ = {}
_LOG_CALLBACK = None

KHOA_LOG = threading.Lock()


def set_log_callback(callback):
    """Dang ky ham goi lai moi khi co dong log moi."""
    global _LOG_CALLBACK
    with KHOA_LOG:
        _LOG_CALLBACK = callback


def get_recent_logs(node_id):
    """Lay danh sach (seq, dong_log) gan nhat cua mot Node."""
    with KHOA_LOG:
        return list(LOG_HISTORY.get(node_id, []))

THU_MUC_GOC = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

THU_MUC_LOG = os.path.join(THU_MUC_GOC, "logs")


def strip_ansi(text):
    """Xoa ma mau ANSI."""
    return re.sub(r'\x1b\[[0-9;]*m', '', str(text))


def chuan_hoa_chuoi(text):
    """Chuyen chuoi ve chu thuong khong dau."""
    text = unicodedata.normalize("NFD", str(text))

    text = "".join(
        ky_tu for ky_tu in text
        if unicodedata.category(ky_tu) != "Mn"
    )

    return text.lower()


def log(node_id, message, level="INFO"):
    """
    Ghi log vao RAM va file.
    Khong hien thi thong bao gui Token thanh cong.
    """

    noi_dung = strip_ansi(message)

    # Loc thong bao gui Token thanh cong
    noi_dung_chuan = chuan_hoa_chuoi(noi_dung)

    thoi_gian = datetime.now().strftime("%H:%M:%S")

    dong_log = f"[{thoi_gian}] [Node {node_id}] {noi_dung}"

    with KHOA_LOG:

        # Luu log trong RAM cho giao dien Node
        if node_id not in LOGS:
            LOGS[node_id] = []

        LOGS[node_id].append(dong_log)

        if len(LOGS[node_id]) > 15:
            LOGS[node_id].pop(0)

        seq = LOG_SEQ.get(node_id, 0)
        LOG_SEQ[node_id] = seq + 1
        history = LOG_HISTORY.setdefault(node_id, [])
        history.append((seq, dong_log))
        if len(history) > 200:
            history.pop(0)

        callback = _LOG_CALLBACK

        # Ghi log vao file cho Dashboard
        try:
            os.makedirs(THU_MUC_LOG, exist_ok=True)

            duong_dan = os.path.join(
                THU_MUC_LOG,
                f"node_{node_id}.log"
            )

            with open(
                duong_dan,
                "a",
                encoding="utf-8"
            ) as tep:

                tep.write(dong_log + "\n")
                tep.flush()
        except OSError:
            pass

    if callback:
        try:
            callback(node_id, seq, dong_log)
        except Exception:
            pass