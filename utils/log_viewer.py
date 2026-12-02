
# utils/log_viewer.py
# Dashboard giam sat he thong Token Ring
# Tu dong thay doi kich thuoc khi thu nho/phong to Terminal.

import os
import sys
import json
import time
import ctypes
import shutil
import socket
import threading

from datetime import datetime


THU_MUC_GOC = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)
if THU_MUC_GOC not in sys.path:
    sys.path.insert(0, THU_MUC_GOC)

try:
    from config import TOTAL_NODES, DASHBOARD_PORT
except Exception:
    TOTAL_NODES = 6
    DASHBOARD_PORT = 5050


# ==================================================
# CAU HINH
# ==================================================

SO_NODE = TOTAL_NODES
THOI_GIAN_CAP_NHAT = 0.5
SO_DONG_SU_KIEN = 10

CHIEU_RONG = 100
CHIEU_CAO = 30

KICH_THUOC_CU = None


# ==================================================
# DUONG DAN
# ==================================================

THU_MUC_LOG = os.path.join(
    THU_MUC_GOC, "logs"
)

THU_MUC_SHARED = os.path.join(
    THU_MUC_GOC, "shared_data"
)

FILE_TOKEN = os.path.join(
    THU_MUC_SHARED, "token_status.json"
)


# ==================================================
# DU LIEU TOAN CUC
# ==================================================

SU_KIEN = []

SU_KIEN_MANG = []

SO_DONG_LOG_DA_DOC = {}

NOI_DUNG_CU = []

ANSI_HO_TRO = False

KHOA_MANG = threading.Lock()
DU_LIEU_MANG_HEARTBEAT = {}
DU_LIEU_MANG_CLOCK = {}
DU_LIEU_MANG_TOKEN = {"holder_id": None, "received_at": 0.0}
NODE_DANG_GUI_MANG = set()
DA_NHAN_LOG_MANG = set()


# ==================================================
# LAY KICH THUOC TERMINAL
# ==================================================

def lay_kich_thuoc_terminal():

    kich_thuoc = shutil.get_terminal_size(
        fallback=(100, 30)
    )

    rong = max(20, kich_thuoc.columns - 1)
    cao = max(10, kich_thuoc.lines)

    return rong, cao


# ==================================================
# BAT CHE DO ANSI TREN WINDOWS
# ==================================================

def bat_che_do_ansi():

    global ANSI_HO_TRO

    if os.name != "nt":
        ANSI_HO_TRO = True
        return

    try:

        kernel32 = ctypes.windll.kernel32

        stdout_handle = kernel32.GetStdHandle(-11)

        mode = ctypes.c_uint()

        if kernel32.GetConsoleMode(
            stdout_handle,
            ctypes.byref(mode)
        ):

            ANSI_HO_TRO = bool(
                kernel32.SetConsoleMode(
                    stdout_handle,
                    mode.value | 0x0004
                )
            )

    except Exception:

        ANSI_HO_TRO = False


# ==================================================
# TAO THU MUC
# ==================================================

def tao_thu_muc():

    os.makedirs(THU_MUC_LOG, exist_ok=True)

    os.makedirs(THU_MUC_SHARED, exist_ok=True)


# ==================================================
# DOC FILE JSON AN TOAN
# ==================================================

def doc_json(duong_dan):

    try:

        with open(
            duong_dan,
            "r",
            encoding="utf-8",
            errors="replace"
        ) as tep:

            return json.load(tep)

    except (
        OSError,
        json.JSONDecodeError,
        UnicodeDecodeError,
        TypeError
    ):

        return {}


# ==================================================
# DOC NODE DANG GIU TOKEN
# ==================================================

def doc_token_holder():

    with KHOA_MANG:
        if DU_LIEU_MANG_TOKEN["holder_id"] is not None:
            return DU_LIEU_MANG_TOKEN["holder_id"]

    data = doc_json(FILE_TOKEN)

    if not isinstance(data, dict):
        return None

    for ten in (
        "holder_id",
        "token_holder",
        "node_id",
        "current_holder"
    ):

        if ten in data:

            try:

                return int(data[ten])

            except (ValueError, TypeError):

                pass

    token = data.get("token")

    if isinstance(token, dict):

        for ten in (
            "holder_id",
            "node_id"
        ):

            if ten in token:

                try:

                    return int(token[ten])

                except (ValueError, TypeError):

                    pass

    return None


# ==================================================
# DOC LAMPORT VA VECTOR CLOCK
# ==================================================

def doc_clock(node_id):

    with KHOA_MANG:
        if node_id in DU_LIEU_MANG_CLOCK:
            return DU_LIEU_MANG_CLOCK[node_id]

    duong_dan = os.path.join(
        THU_MUC_SHARED,
        f"clock_node_{node_id}.json"
    )

    data = doc_json(duong_dan)

    if not isinstance(data, dict) or not data:

        return None, None

    lamport = None
    vector = None

    for ten in (
        "lamport_clock",
        "lamport_time",
        "lamport",
        "time"
    ):

        if ten in data:

            lamport = data[ten]
            break

    for ten in (
        "vector_clock",
        "vector"
    ):

        if ten in data:

            vector = data[ten]
            break

    if isinstance(vector, list):

        vector = "[" + ", ".join(
            str(x) for x in vector
        ) + "]"

    elif vector is not None:

        vector = str(vector)

    return lamport, vector


# ==================================================
# DOC HEARTBEAT CUA NODE
# ==================================================

def doc_heartbeat(node_id):

    with KHOA_MANG:
        if node_id in DU_LIEU_MANG_HEARTBEAT:
            return max(0.0, time.time() - DU_LIEU_MANG_HEARTBEAT[node_id])

    duong_dan = os.path.join(
        THU_MUC_SHARED, f"heartbeat_node_{node_id}.json"
    )

    data = doc_json(duong_dan)

    if not isinstance(data, dict) or "timestamp" not in data:
        return None

    return time.time() - data["timestamp"]  # so giay tu lan cuoi


# ==================================================
# NHAN DU LIEU GIAM SAT QUA MANG (TCP)
# ==================================================

def xu_ly_goi_mang(packet):

    if not isinstance(packet, dict):
        return

    loai = packet.get("type")

    if loai == "MONITOR_STATE":
        try:
            nid = int(packet["node_id"])
        except (KeyError, ValueError, TypeError):
            return

        lamport = packet.get("lamport_clock")
        vector = packet.get("vector_clock")
        if isinstance(vector, list):
            vector = "[" + ", ".join(str(x) for x in vector) + "]"
        elif vector is not None:
            vector = str(vector)

        now = time.time()
        with KHOA_MANG:
            NODE_DANG_GUI_MANG.add(nid)
            DU_LIEU_MANG_HEARTBEAT[nid] = now
            DU_LIEU_MANG_CLOCK[nid] = (lamport, vector)
            if packet.get("is_holding_token"):
                DU_LIEU_MANG_TOKEN["holder_id"] = nid
                DU_LIEU_MANG_TOKEN["received_at"] = now

    elif loai == "MONITOR_TOKEN":
        try:
            holder = int(packet["holder_id"])
        except (KeyError, ValueError, TypeError):
            return

        with KHOA_MANG:
            DU_LIEU_MANG_TOKEN["holder_id"] = holder
            DU_LIEU_MANG_TOKEN["received_at"] = time.time()

    elif loai == "MONITOR_LOG":
        try:
            nid = int(packet["node_id"])
        except (KeyError, ValueError, TypeError):
            return

        dong = str(packet.get("line", "")).strip()
        if not dong:
            return

        key = (nid, packet.get("session_id", ""), packet.get("seq"))
        with KHOA_MANG:
            NODE_DANG_GUI_MANG.add(nid)
            if key not in DA_NHAN_LOG_MANG:
                DA_NHAN_LOG_MANG.add(key)
                SU_KIEN_MANG.append(dong)
                if len(SU_KIEN_MANG) > 200:
                    del SU_KIEN_MANG[:-200]
                if len(DA_NHAN_LOG_MANG) > 2000:
                    DA_NHAN_LOG_MANG.clear()


def _lang_nghe_client(conn):

    try:
        with conn, conn.makefile("r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    xu_ly_goi_mang(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except OSError:
        pass


def bat_server_dashboard(port=DASHBOARD_PORT):

    try:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", port))
        server.listen(16)
    except OSError:
        return

    while True:
        try:
            conn, _ = server.accept()
            threading.Thread(
                target=_lang_nghe_client,
                args=(conn,),
                daemon=True
            ).start()
        except OSError:
            break


# ==================================================
# DOC LOG MOI
# ==================================================

def doc_log_moi():

    with KHOA_MANG:
        active_remote = set(NODE_DANG_GUI_MANG)

    for node_id in range(SO_NODE):

        if node_id in active_remote:
            continue

        duong_dan = os.path.join(
            THU_MUC_LOG,
            f"node_{node_id}.log"
        )

        try:

            with open(
                duong_dan,
                "r",
                encoding="utf-8",
                errors="replace"
            ) as tep:

                cac_dong = tep.readlines()

        except OSError:

            continue

        da_doc = SO_DONG_LOG_DA_DOC.get(
            node_id,
            0
        )

        # Xu ly truong hop file log bi ghi lai
        if len(cac_dong) < da_doc:

            da_doc = 0

        dong_moi = cac_dong[da_doc:]

        SO_DONG_LOG_DA_DOC[node_id] = len(cac_dong)

        for dong in dong_moi:

            dong = dong.strip()

            if dong:

                SU_KIEN.append(dong)

        # Chi giu lai 200 su kien gan nhat
        if len(SU_KIEN) > 200:

            del SU_KIEN[:-200]


# ==================================================
# CAT CHUOI THEO CHIEU RONG
# ==================================================

def cat_chuoi(chuoi, do_dai):

    chuoi = str(chuoi)

    if do_dai <= 0:
        return ""

    if len(chuoi) > do_dai:

        if do_dai <= 3:
            return chuoi[:do_dai]

        return chuoi[:do_dai - 3] + "..."

    return chuoi


# ==================================================
# TAO DUONG KE
# ==================================================

def tao_duong_ke():

    return "+" + "-" * (CHIEU_RONG - 2) + "+"


# ==================================================
# TAO DONG BANG
# ==================================================

def dong_bang(noi_dung):

    rong = max(1, CHIEU_RONG - 4)

    noi_dung = cat_chuoi(
        noi_dung,
        rong
    )

    return "| " + noi_dung.ljust(rong) + " |"


# ==================================================
# TAO BANG CLOCK CO GIAN
# ==================================================

def tao_bang_clock():

    cac_dong = []

    # Tinh kich thuoc cot theo Terminal
    rong_node = 4

    rong_lamport = min(
        14,
        max(8, CHIEU_RONG // 5)
    )

    rong_vector = max(
        1,
        CHIEU_RONG - rong_node - rong_lamport - 10
    )

    # Tao duong ke
    duong_ke = (
        "+"
        + "-" * (rong_node + 2)
        + "+"
        + "-" * (rong_lamport + 2)
        + "+"
        + "-" * (rong_vector + 2)
        + "+"
    )

    cac_dong.append(duong_ke)

    # Tieu de cot
    dong_tieu_de = (
        "| "
        + "Node".ljust(rong_node)
        + " | "
        + cat_chuoi(
            "Lamport Clock",
            rong_lamport
        ).ljust(rong_lamport)
        + " | "
        + cat_chuoi(
            "Vector Clock",
            rong_vector
        ).ljust(rong_vector)
        + " |"
    )

    cac_dong.append(dong_tieu_de)

    cac_dong.append(duong_ke)

    # Du lieu tung Node
    for node_id in range(SO_NODE):

        lamport, vector = doc_clock(node_id)

        if lamport is None and vector is None:

            lamport_text = "CHUA CO DU LIEU"

            vector_text = "CHUA CO DU LIEU"

        else:

            lamport_text = (
                str(lamport)
                if lamport is not None
                else "-"
            )

            vector_text = (
                str(vector)
                if vector is not None
                else "-"
            )

        dong = (
            "| "
            + str(node_id).ljust(rong_node)
            + " | "
            + cat_chuoi(
                lamport_text,
                rong_lamport
            ).ljust(rong_lamport)
            + " | "
            + cat_chuoi(
                vector_text,
                rong_vector
            ).ljust(rong_vector)
            + " |"
        )

        cac_dong.append(dong)

    cac_dong.append(duong_ke)

    return cac_dong


# ==================================================
# TAO NOI DUNG DASHBOARD
# ==================================================

def tao_dashboard():

    doc_log_moi()

    token_holder = doc_token_holder()

    cac_dong = []

    # Tieu de
    cac_dong.append("=" * CHIEU_RONG)

    cac_dong.append(
        cat_chuoi(
            "DASHBOARD GIAM SAT HE THONG TOKEN RING",
            CHIEU_RONG
        ).center(CHIEU_RONG)
    )

    cac_dong.append(
        (
            "Thoi gian: "
            + datetime.now().strftime("%H:%M:%S")
        ).center(CHIEU_RONG)
    )

    cac_dong.append("=" * CHIEU_RONG)

    cac_dong.append("")

    # Trang thai Node
    cac_dong.append(
        "TRANG THAI CAC NODE".center(CHIEU_RONG)
    )

    cac_dong.append(tao_duong_ke())

    for node_id in range(SO_NODE):

        hb = doc_heartbeat(node_id)

        if hb is None:
            song = "CHUA CO HEARTBEAT"
        elif hb > 15:
            song = f"MAT KET NOI ({int(hb)}s)"
        else:
            song = f"SONG ({int(hb)}s)"

        if token_holder == node_id:

            trang_thai = (
                f">>> Node {node_id}: DANG GIU TOKEN <<< [{song}]"
            )

        elif token_holder is None:

            trang_thai = (
                f"Node {node_id}: CHUA CO DU LIEU TOKEN [{song}]"
            )

        else:

            trang_thai = (
                f"Node {node_id}: DANG DOI TOKEN [{song}]"
            )

        cac_dong.append(
            dong_bang(trang_thai)
        )

    cac_dong.append(tao_duong_ke())

    cac_dong.append("")

    # Thong tin Clock
    cac_dong.append(
        "THONG TIN CLOCK CUA CAC NODE".center(
            CHIEU_RONG
        )
    )

    cac_dong.extend(tao_bang_clock())

    cac_dong.append("")

    # Su kien Node
    cac_dong.append(
        "TAT CA SU KIEN NODE".center(CHIEU_RONG)
    )

    cac_dong.append(tao_duong_ke())

    # Tinh so dong LOG theo chieu cao Terminal
    so_dong_co_dinh = len(cac_dong) + 2

    so_dong_log = max(
        1,
        min(
            SO_DONG_SU_KIEN,
            CHIEU_CAO - so_dong_co_dinh
        )
    )

    with KHOA_MANG:
        danh_sach_su_kien = list(SU_KIEN_MANG) if SU_KIEN_MANG else list(SU_KIEN)

    if danh_sach_su_kien:

        for su_kien in danh_sach_su_kien[-so_dong_log:]:

            cac_dong.append(
                dong_bang(su_kien)
            )

    else:

        cac_dong.append(
            dong_bang("Chua co su kien moi")
        )

    cac_dong.append(tao_duong_ke())

    cac_dong.append(
        "Nhan Ctrl+C de thoat".center(
            CHIEU_RONG
        )
    )

    # Gioi han so dong theo chieu cao Terminal
    if len(cac_dong) > CHIEU_CAO - 1:

        cac_dong = cac_dong[:CHIEU_CAO - 1]

    return cac_dong


# ==================================================
# XOA MAN HINH VA VE TOAN BO
# ==================================================

def ve_toan_bo(cac_dong):

    sys.stdout.write("\033[2J")
    sys.stdout.write("\033[H")

    for vi_tri, dong in enumerate(
        cac_dong,
        start=1
    ):

        sys.stdout.write(
            f"\033[{vi_tri};1H"
        )

        sys.stdout.write("\033[2K")

        sys.stdout.write(dong)

    sys.stdout.flush()


# ==================================================
# CAP NHAT DONG THAY DOI
# ==================================================

def cap_nhat_dong(cac_dong_moi):

    global NOI_DUNG_CU

    so_dong_cu = len(NOI_DUNG_CU)

    so_dong_moi = len(cac_dong_moi)

    so_dong = max(
        so_dong_cu,
        so_dong_moi
    )

    for i in range(so_dong):

        if i < so_dong_cu:

            dong_cu = NOI_DUNG_CU[i]

        else:

            dong_cu = ""

        if i < so_dong_moi:

            dong_moi = cac_dong_moi[i]

        else:

            dong_moi = ""

        if dong_cu != dong_moi:

            sys.stdout.write(
                f"\033[{i + 1};1H"
            )

            sys.stdout.write("\033[2K")

            sys.stdout.write(dong_moi)

    sys.stdout.flush()

    NOI_DUNG_CU = cac_dong_moi[:]


# ==================================================
# HAM MAIN
# ==================================================

def main():

    global NOI_DUNG_CU
    global KICH_THUOC_CU
    global CHIEU_RONG
    global CHIEU_CAO

    tao_thu_muc()

    threading.Thread(
        target=bat_server_dashboard,
        args=(DASHBOARD_PORT,),
        daemon=True
    ).start()

    bat_che_do_ansi()

    if not ANSI_HO_TRO:

        print(
            "Khong bat duoc ANSI tren terminal nay."
        )

        print(
            "Hay chay bang Windows Terminal hoac PowerShell."
        )

        return

    try:

        # Lay kich thuoc ban dau
        KICH_THUOC_CU = lay_kich_thuoc_terminal()

        CHIEU_RONG = KICH_THUOC_CU[0]

        CHIEU_CAO = KICH_THUOC_CU[1]

        # Ve giao dien lan dau
        cac_dong = tao_dashboard()

        ve_toan_bo(cac_dong)

        NOI_DUNG_CU = cac_dong[:]

        # Vong lap cap nhat
        while True:

            time.sleep(THOI_GIAN_CAP_NHAT)

            # Kiem tra kich thuoc Terminal
            kich_thuoc_moi = lay_kich_thuoc_terminal()

            if kich_thuoc_moi != KICH_THUOC_CU:

                KICH_THUOC_CU = kich_thuoc_moi

                CHIEU_RONG = kich_thuoc_moi[0]

                CHIEU_CAO = kich_thuoc_moi[1]

                # Ve lai toan bo khi thay doi kich thuoc
                cac_dong_moi = tao_dashboard()

                ve_toan_bo(cac_dong_moi)

                NOI_DUNG_CU = cac_dong_moi[:]

            else:

                cac_dong_moi = tao_dashboard()

                if cac_dong_moi != NOI_DUNG_CU:

                    cap_nhat_dong(cac_dong_moi)

    except KeyboardInterrupt:

        # Hien lai con tro
        sys.stdout.write("\033[?25h")

        sys.stdout.write("\033[0m\n")

        sys.stdout.flush()

        print("Da dung Dashboard.")


# ==================================================
# CHAY CHUONG TRINH
# ==================================================

if __name__ == "__main__":

    main()
