
# utils/log_viewer.py

import sys
import time
import uuid
import shutil
import asyncio
import argparse

from pathlib import Path
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor

from prompt_toolkit.application import Application
from prompt_toolkit.layout import Layout, HSplit, Window
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.widgets import TextArea
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.document import Document


# ==========================================
# CAU HINH
# ==========================================

ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import TOTAL_NODES, MODE
from core.socket_handler import request_packet


REFRESH_INTERVAL = 0.15

ONLINE_POLL_INTERVAL = 0.15

OFFLINE_POLL_INTERVAL = 1.0

SNAPSHOT_TIMEOUT = 3.0

LOG_COUNT = 3


# ==========================================
# TRUY VAN NODE QUA TCP
# ==========================================

def query_node(node_id):

    nonce = uuid.uuid4().hex

    try:

        response = request_packet(
            -1,
            node_id,
            {
                "type": "DASHBOARD_QUERY",
                "nonce": nonce
            }
        )

        if not isinstance(response, dict):
            return None

        if (
            response.get("type")
            != "DASHBOARD_RESPONSE"

            or response.get("node_id")
            != node_id

            or response.get("nonce")
            != nonce

            or not isinstance(
                response.get("snapshot"),
                dict
            )
        ):
            return None

        return response

    except Exception:

        return None


# ==========================================
# TRUY VAN MOT LAN
# ==========================================

def collect_nodes():

    with ThreadPoolExecutor(
        max_workers=TOTAL_NODES
    ) as executor:

        results = list(
            executor.map(
                query_node,
                range(TOTAL_NODES)
            )
        )

    return dict(enumerate(results))


# ==========================================
# DANH SACH NODE ONLINE
# ==========================================

def get_online_nodes(nodes):

    return [

        i for i, response in nodes.items()

        if response is not None

        and response["snapshot"].get("state")
        == "ONLINE"
    ]


# ==========================================
# KIEM TRA VI TRI TOKEN
# ==========================================

class TokenView:

    def __init__(self):

        self.current_holder = None
        self.epoch = 0

        self.token_uuid = None

        self.last_seq = -1

        self.last_owner = None

        self.last_kind = None


    def update(self, nodes):

        self.current_holder = None

        online = get_online_nodes(nodes)

        if not online:

            return "KHONG CO NODE SAN SANG"

        # ==================================
        # XAC DINH EPOCH MOI NHAT
        # ==================================

        epochs = []

        for i in online:

            snapshot = nodes[i]["snapshot"]

            epoch = snapshot.get("epoch")

            token_uuid = snapshot.get("uuid")

            if (
                type(epoch) is int

                and epoch > 0

                and isinstance(token_uuid, str)

                and token_uuid
            ):

                epochs.append(
                    (epoch, token_uuid)
                )

        if not epochs:

            return "DANG DOI THONG TIN TOKEN"

        highest_epoch = max(
            epoch for epoch, _ in epochs
        )

        if highest_epoch < self.epoch:

            return self.last_position()

        uuids = {

            token_uuid

            for epoch, token_uuid in epochs

            if epoch == highest_epoch
        }

        if len(uuids) != 1:

            return "DANG DONG BO EPOCH / UUID"

        token_uuid = next(iter(uuids))

        # ==================================
        # RESET KHI CO TOKEN THUOC EPOCH MOI
        # ==================================

        if highest_epoch > self.epoch:

            self.epoch = highest_epoch

            self.token_uuid = token_uuid

            self.last_seq = -1

            self.last_owner = None

            self.last_kind = None

        elif token_uuid != self.token_uuid:

            return "UUID CHUA DONG NHAT"

        # ==================================
        # THU THAP TOKEN VA PENDING
        # ==================================

        candidates = []

        for i in online:

            response = nodes[i]

            snapshot = response["snapshot"]

            if (
                snapshot.get("epoch") != self.epoch

                or snapshot.get("uuid")
                != self.token_uuid
            ):

                continue

            phase = snapshot.get("phase")

            # Node dang giu Token
            if phase in ("HELD", "BUSY"):

                packet = snapshot.get("token")

                kind = "HELD"

                if not isinstance(packet, dict):
                    continue

                if (
                    packet.get("owner") != i

                    or packet.get("session")
                    != response.get("session_id")
                ):

                    continue

            # Node dang chuyen Token
            elif phase == "SENDING":

                packet = snapshot.get("pending")

                kind = "SENDING"

                if not isinstance(packet, dict):
                    continue

            else:

                continue

            seq = packet.get("seq")

            owner = packet.get("owner")

            if (
                packet.get("epoch") != self.epoch

                or packet.get("uuid")
                != self.token_uuid

                or type(seq) is not int

                or seq < 0

                or type(owner) is not int

                or not 0 <= owner < TOTAL_NODES
            ):

                continue

            candidates.append({

                "seq": seq,

                "owner": owner,

                "source": i,

                "kind": kind
            })

        if not candidates:

            return self.last_position()

        # ==================================
        # CHI CHON SEQUENCE MOI NHAT
        # ==================================

        newest_seq = max(

            item["seq"]

            for item in candidates
        )

        # Khong cho thong tin cu
        # ghi de vi tri moi
        if newest_seq < self.last_seq:

            return self.last_position()

        newest = [

            item

            for item in candidates

            if item["seq"] == newest_seq
        ]

        owners = {

            item["owner"]

            for item in newest
        }

        if len(owners) != 1:

            return "VI TRI TOKEN CHUA DONG NHAT"

        owner = next(iter(owners))

        if (
            newest_seq == self.last_seq

            and self.last_owner is not None

            and owner != self.last_owner
        ):

            return "VI TRI TOKEN CHUA DONG NHAT"

        # Uu tien Node da nhan Token
        # hon Node dang gui Token
        selected = max(

            newest,

            key=lambda item: (
                item["kind"] == "HELD"
            )
        )

        kind = selected["kind"]

        # Khong quay lai SENDING neu
        # cung Sequence da duoc xac nhan
        if (
            newest_seq == self.last_seq

            and self.last_kind == "HELD"

            and kind == "SENDING"
        ):

            return self.last_position()

        self.last_seq = newest_seq

        self.last_owner = owner

        self.last_kind = kind

        if kind == "HELD":

            self.current_holder = owner

            return (

                f"TOKEN QUAN SAT: NODE {owner}"

                f" | Epoch: {self.epoch}"

                f" | Seq: {newest_seq}"
            )

        return (

            f"TOKEN DANG CHUYEN: "

            f"{selected['source']} -> {owner}"

            f" | Seq: {newest_seq}"
        )


    # ======================================
    # VI TRI GAN NHAT NEU CHUA CO DU LIEU MOI
    # ======================================

    def last_position(self):

        if self.last_owner is None:

            return "DANG DOI THONG TIN TOKEN"

        if self.last_kind == "SENDING":

            return (

                f"GAN NHAT: CHUYEN TOI NODE "

                f"{self.last_owner}"

                f" | Seq: {self.last_seq}"

                " | CHUA XAC NHAN"
            )

        return (

            f"TOKEN GAN NHAT: NODE "

            f"{self.last_owner}"

            f" | Seq: {self.last_seq}"

            " | DANG CAP NHAT"
        )


# ==========================================
# TRANG THAI NODE
# ==========================================

def node_status(response):

    if response is None:

        return "KHONG PHAN HOI"

    snapshot = response["snapshot"]

    state = snapshot.get("state")

    phase = snapshot.get("phase")

    if snapshot.get("stalled"):
        return "BI TREO"

    if state != "ONLINE":

        return str(state)

    if phase == "BUSY":

        return "DANG XU LY VUNG GANG"

    if phase == "HELD":

        return "DANG GIU TOKEN"

    if phase == "SENDING":

        pending = snapshot.get("pending") or {}

        target = pending.get("owner", "?")

        return f"DANG CHUYEN TOKEN TOI {target}"

    return "DANG DOI TOKEN"


# ==========================================
# DINH DANG GIAO DIEN
# ==========================================

def get_width():

    size = shutil.get_terminal_size(
        fallback=(120, 40)
    )

    return max(
        20,
        size.columns - 3
    )


def truncate(text, width):

    text = str(text)

    if width <= 0:
        return ""

    if len(text) > width:

        if width <= 3:
            return text[:width]

        return text[:width - 3] + "..."

    return text


def border(width):

    return "+" + "-" * (width - 2) + "+"


def table_row(text, width):

    text = truncate(
        text,
        width - 4
    )

    return (

        "| "

        + text.ljust(width - 4)

        + " |"
    )


def center(text, width):

    return truncate(
        text,
        width
    ).center(width)


def add_section(lines, title, width):

    lines.append("")

    lines.append(
        center(title, width)
    )

    lines.append(
        border(width)
    )


# ==========================================
# LOC LOG KHONG CAN THIET
# ==========================================

def useful_log(message):

    message = str(message).lower()

    hidden = (

        "nhan token epoch=",

        "da gui token toi node",

        "benchmark_start:",

        "benchmark_end:"
    )

    return not any(

        keyword in message

        for keyword in hidden
    )


# ==========================================
# TAO NOI DUNG DASHBOARD
# ==========================================

def build_dashboard(
    nodes,
    token_view,
    log_count=LOG_COUNT
):

    width = get_width()

    lines = []

    online = get_online_nodes(nodes)

    unavailable = [

        i

        for i in range(TOTAL_NODES)

        if i not in online
    ]

    # ======================================
    # TIEU DE
    # ======================================

    lines.append("=" * width)

    lines.append(

        center(

            "DASHBOARD GIAM SAT HE THONG TOKEN RING",

            width
        )
    )

    lines.append(

        center(

            f"Mode: {MODE.upper()} | "

            f"Thoi gian: "

            f"{datetime.now().strftime('%H:%M:%S')}",

            width
        )
    )

    lines.append(

        center(

            f"Online: {len(online)}/{TOTAL_NODES}"

            f" | Khong san sang: "

            f"{len(unavailable)}",

            width
        )
    )

    # ======================================
    # HIEN THI TOKEN THEO SEQUENCE
    # ======================================

    token_info = token_view.update(nodes)

    lines.append(
        center(token_info, width)
    )

    # ======================================
    # VONG TOKEN
    # ======================================

    if online:

        ring = " -> ".join(

            str(i)

            for i in online + [online[0]]
        )

        ring_text = f"ONLINE RING: {ring}"

        candidate_text = (

            f"RECOVERY CANDIDATE: "

            f"NODE {min(online)}"
        )

    else:

        ring_text = "ONLINE RING: EMPTY"

        candidate_text = "RECOVERY CANDIDATE: -"

    lines.append(
        center(ring_text, width)
    )

    lines.append(
        center(candidate_text, width)
    )

    lines.append("=" * width)

    # ======================================
    # TRANG THAI CAC NODE
    # ======================================

    add_section(

        lines,

        "TRANG THAI CAC NODE",

        width
    )

    for i in range(TOTAL_NODES):

        response = nodes[i]

        status = node_status(response)

        if response is None:

            text = f"Node {i}: {status}"

        else:

            snapshot = response["snapshot"]

            packet = (

                snapshot.get("token")

                or snapshot.get("pending")

                or {}
            )

            seq = packet.get("seq", "-")

            # Danh dau Snapshot cu
            if (

                not snapshot.get("stalled")
                and snapshot.get("phase") in ("HELD", "BUSY", "SENDING")

                and (

                    snapshot.get("epoch")
                    != token_view.epoch

                    or snapshot.get("uuid")
                    != token_view.token_uuid

                    or (

                        type(seq) is int

                        and seq < token_view.last_seq
                    )
                )
            ):

                status = "SNAPSHOT CU / DANG CAP NHAT"

            text = (

                f"Node {i}: {status}"

                f" | Epoch: "

                f"{snapshot.get('epoch', '-')}"

                f" | Seq: {seq}"

                f" | Next: "

                f"{snapshot.get('next_node', '-')}"

                f" | Queue: "

                f"{snapshot.get('queue_size', 0)}"
            )

        if i == token_view.current_holder:
            marker = "← TOKEN"
            available = width - 5 - len(marker)
            text = truncate(text, available).ljust(available) + " " + marker

        lines.append(
            table_row(text, width)
        )

    lines.append(
        border(width)
    )

    # ======================================
    # LAMPORT VA VECTOR CLOCK
    # ======================================

    add_section(

        lines,

        "THONG TIN CLOCK CUA CAC NODE",

        width
    )

    lines.append(

        table_row(

            f"{'Node':<8}"

            f"{'Lamport Clock':<20}"

            "Vector Clock",

            width
        )
    )

    lines.append(
        border(width)
    )

    for i in range(TOTAL_NODES):

        response = nodes[i]

        if i not in online:

            text = (

                f"{i:<8}"

                f"{'-':<20}"

                "NODE KHONG SAN SANG"
            )

        else:

            snapshot = response["snapshot"]

            lamport = snapshot.get(
                "lamport_clock",
                "-"
            )

            vector = snapshot.get(
                "vector_clock",
                []
            )

            text = (

                f"{i:<8}"

                f"{str(lamport):<20}"

                f"{vector}"
            )

        lines.append(
            table_row(text, width)
        )

    lines.append(
        border(width)
    )

    # ======================================
    # THONG KE DU LIEU DONG BO
    # ======================================

    add_section(

        lines,

        "THONG KE DU LIEU DONG BO",

        width
    )

    for i in range(TOTAL_NODES):

        response = nodes[i]

        if i not in online:

            text = (

                f"Node {i}: KHONG CO DU LIEU MOI"
            )

        else:

            stats = response.get(
                "statistics", {}
            )

            votes = response.get(
                "votes", {}
            )

            text = (

                f"Node {i}"

                f" | Events: {stats.get('total', 0)}"

                f" | FILE: {stats.get('file', 0)}"

                f" | VOTE: {stats.get('vote', 0)}"

                f" | BLOCK: {stats.get('block', 0)}"

                f" | A: {votes.get('A', 0)}"

                f" | B: {votes.get('B', 0)}"
            )

        lines.append(
            table_row(text, width)
        )

    lines.append(
        border(width)
    )

    # ======================================
    # SU KIEN GAN DAY
    # ======================================

    add_section(

        lines,

        "SU KIEN GAN DAY",

        width
    )

    has_logs = False

    if log_count > 0:

        for i in range(TOTAL_NODES):

            response = nodes[i]

            logs = []

            if response is not None:

                logs = [

                    message

                    for message in response.get(
                        "logs", []
                    )

                    if useful_log(message)
                ]

            recent = logs[-log_count:]

            for message in recent:

                has_logs = True

                lines.append(

                    table_row(
                        message,
                        width
                    )
                )

            # Giu so dong co dinh de
            # tranh nhay vi tri cuon
            for _ in range(
                log_count - len(recent)
            ):

                lines.append(
                    table_row("", width)
                )

    if not has_logs:

        lines.append(

            table_row(

                "Chua co su kien moi",

                width
            )
        )

    lines.append(
        border(width)
    )

    return "\n".join(lines)


# ==========================================
# DASHBOARD UI
# ==========================================

class DashboardUI:

    def __init__(
        self,
        interval=REFRESH_INTERVAL,
        log_count=LOG_COUNT
    ):

        self.interval = interval

        self.log_count = log_count

        self.paused = False

        self.last_update = "-"

        self.token_view = TokenView()

        # Cache doc lap cua moi Node
        self.responses = {

            i: None

            for i in range(TOTAL_NODES)
        }

        self.received_at = {

            i: 0.0

            for i in range(TOTAL_NODES)
        }

        # ==================================
        # VUNG NOI DUNG
        # ==================================

        self.viewer = TextArea(

            text="DANG KET NOI CAC NODE...",

            read_only=True,

            focusable=True,

            focus_on_click=True,

            scrollbar=True,

            wrap_lines=False
        )

        # ==================================
        # THANH DIEU KHIEN
        # ==================================

        self.toolbar = Window(

            height=1,

            content=FormattedTextControl(
                self.get_toolbar
            ),

            style="reverse"
        )

        self.kb = KeyBindings()

        self.setup_keys()

        root = HSplit([

            self.viewer,

            self.toolbar
        ])

        self.app = Application(

            layout=Layout(

                root,

                focused_element=self.viewer
            ),

            key_bindings=self.kb,

            full_screen=True,

            mouse_support=True
        )


    # ======================================
    # THANH DIEU KHIEN
    # ======================================

    def get_toolbar(self):

        state = (

            "PAUSED"

            if self.paused

            else "LIVE"
        )

        return (

            f" [{state}] "

            f"| Cap nhat: {self.last_update} "

            "| F2: Tam dung/Tiep tuc "

            "| PgUp/PgDn: Cuon "

            "| Ctrl+C: Thoat "
        )


    # ======================================
    # PHIM TAT
    # ======================================

    def setup_keys(self):

        @self.kb.add("f2")
        def toggle_pause(event):

            self.paused = not self.paused

            event.app.invalidate()

        @self.kb.add("c-home")
        def scroll_top(event):

            self.viewer.buffer.cursor_position = 0

            event.app.invalidate()

        @self.kb.add("c-end")
        def scroll_bottom(event):

            self.viewer.buffer.cursor_position = len(
                self.viewer.buffer.text
            )

            event.app.invalidate()

        @self.kb.add("c-c")
        def exit_dashboard(event):

            event.app.exit()

        @self.kb.add("q")
        def quit_dashboard(event):

            event.app.exit()


    # ======================================
    # CAP NHAT NOI DUNG
    # GIU VI TRI CUON
    # ======================================

    def update_content(self, content):

        buffer = self.viewer.buffer

        old_document = buffer.document

        if old_document.text == content:

            return

        old_row = (
            old_document.cursor_position_row
        )

        old_col = (
            old_document.cursor_position_col
        )

        old_scroll = (
            self.viewer.window.vertical_scroll
        )

        new_document = Document(content)

        row = min(

            old_row,

            len(new_document.lines) - 1
        )

        col = min(

            old_col,

            len(new_document.lines[row])
        )

        position = (

            new_document.translate_row_col_to_index(

                row,

                col
            )
        )

        buffer.set_document(

            Document(

                content,

                cursor_position=position
            ),

            bypass_readonly=True
        )

        self.viewer.window.vertical_scroll = min(

            old_scroll,

            max(
                0,
                len(new_document.lines) - 1
            )
        )

        self.app.invalidate()


    # ======================================
    # TRUY VAN DOC LAP TUNG NODE
    # ======================================

    async def poll_node(self, node_id):

        while True:

            try:

                response = await asyncio.to_thread(

                    query_node,

                    node_id
                )

                self.responses[node_id] = response

                self.received_at[node_id] = (
                    time.monotonic()
                )

                if (

                    response is not None

                    and response["snapshot"].get(
                        "state"
                    ) == "ONLINE"
                ):

                    interval = ONLINE_POLL_INTERVAL

                else:

                    interval = OFFLINE_POLL_INTERVAL

            except asyncio.CancelledError:

                raise

            except Exception:

                self.responses[node_id] = None

                interval = OFFLINE_POLL_INTERVAL

            await asyncio.sleep(interval)


    # ======================================
    # LAY SNAPSHOT MOI
    # ======================================

    def get_cached_nodes(self):

        now = time.monotonic()

        nodes = {}

        for i in range(TOTAL_NODES):

            response = self.responses[i]

            age = now - self.received_at[i]

            if (

                response is None

                or age > SNAPSHOT_TIMEOUT
            ):

                nodes[i] = None

            else:

                nodes[i] = response

        return nodes


    # ======================================
    # CAP NHAT GIAO DIEN DOC LAP
    # ======================================

    async def refresh_loop(self):

        while True:

            if not self.paused:

                try:

                    nodes = self.get_cached_nodes()

                    content = build_dashboard(

                        nodes,

                        self.token_view,

                        self.log_count
                    )

                    self.last_update = (

                        datetime.now().strftime(
                            "%H:%M:%S"
                        )
                    )

                    self.update_content(content)

                    self.app.invalidate()

                except asyncio.CancelledError:

                    raise

                except Exception as exc:

                    self.last_update = (
                        f"ERROR: {exc}"
                    )

                    self.app.invalidate()

            await asyncio.sleep(
                self.interval
            )


    # ======================================
    # KHOI DONG CAC LUONG DOC LAP
    # ======================================

    def start_tasks(self):

        for node_id in range(TOTAL_NODES):

            self.app.create_background_task(

                self.poll_node(node_id)
            )

        self.app.create_background_task(

            self.refresh_loop()
        )


    # ======================================
    # CHAY DASHBOARD
    # ======================================

    def run(self):

        self.app.run(

            pre_run=self.start_tasks
        )


# ==========================================
# MAIN
# ==========================================

def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--once",

        action="store_true"
    )

    parser.add_argument(

        "--interval",

        type=float,

        default=REFRESH_INTERVAL
    )

    parser.add_argument(

        "--logs",

        type=int,

        default=LOG_COUNT
    )

    args = parser.parse_args()

    if args.interval <= 0:

        parser.error(

            "--interval phai lon hon 0"
        )

    if args.logs < 0:

        parser.error(

            "--logs khong duoc am"
        )

    # ======================================
    # HIEN THI MOT LAN
    # ======================================

    if args.once:

        nodes = collect_nodes()

        print(

            build_dashboard(

                nodes,

                TokenView(),

                args.logs
            )
        )

        return

    # ======================================
    # DASHBOARD TUONG TAC
    # ======================================

    try:

        DashboardUI(

            interval=args.interval,

            log_count=args.logs
        ).run()

    except KeyboardInterrupt:

        pass

    print("Da dung Dashboard.")


if __name__ == "__main__":

    main()
