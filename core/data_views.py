
# core/data_views.py

import os
import json

from pathlib import Path

from applications.app_blockchain import (
    get_blockchain,
    verify_chain
)

from utils.logger import log


VIEW_UPDATE_INTERVAL = 0.5


# ==========================================
# SNAPSHOT DU LIEU DUNG CHO DATA VIEWS
# ==========================================

class SnapshotStore:

    def __init__(self, events):

        self.events = events

    def get_events(self, event_type=None):

        if event_type is None:

            return list(self.events)

        return [

            event

            for event in self.events

            if event["type"] == event_type
        ]


# ==========================================
# TU DONG XUAT DU LIEU RA CAC FILE RIENG
# ==========================================

class DataViews:

    def __init__(self, data_sync):

        self.data_sync = data_sync

        self.node_id = data_sync.node_id

        self.data_dir = Path(
            data_sync.data_dir
        )

        self.data_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        self.last_events = None

        self.last_error = None

        self.files = [

            "shared_data.txt",

            f"node_{self.node_id}.txt",

            "votes.json",

            "vote_history.json",

            "blockchain.json"
        ]


    # ======================================
    # GHI FILE AN TOAN
    # ======================================

    def write_text(self, filename, content):

        path = self.data_dir / filename

        temporary = path.with_name(
            path.name + ".tmp"
        )

        try:

            # Khong ghi lai neu noi dung
            # khong thay doi
            if path.exists():

                old_content = path.read_text(
                    encoding="utf-8"
                )

                if old_content == content:

                    return

            with temporary.open(
                "w",
                encoding="utf-8"
            ) as f:

                f.write(content)

                f.flush()

                os.fsync(
                    f.fileno()
                )

            # Thay the file sau khi ghi xong
            os.replace(
                temporary,
                path
            )

        finally:

            if temporary.exists():

                temporary.unlink(
                    missing_ok=True
                )


    # ======================================
    # GHI FILE JSON
    # ======================================

    def write_json(self, filename, data):

        content = json.dumps(

            data,

            ensure_ascii=False,

            indent=4

        ) + "\n"

        self.write_text(
            filename,
            content
        )


    # ======================================
    # XUAT DU LIEU FILE
    # ======================================

    def export_file_data(self, events):

        shared_lines = []

        personal_lines = []

        for event in events:

            if event["type"] != "FILE":

                continue

            line = (

                f"[Node {event['node_id']}] "

                f"{event['data']}\n"
            )

            shared_lines.append(line)

            if event["node_id"] == self.node_id:

                personal_lines.append(line)

        # Du lieu FILE cua tat ca Node
        self.write_text(

            "shared_data.txt",

            "".join(shared_lines)
        )

        # Du lieu FILE rieng cua Node
        self.write_text(

            f"node_{self.node_id}.txt",

            "".join(personal_lines)
        )


    # ======================================
    # XUAT KET QUA VA LICH SU VOTE
    # ======================================

    def export_vote_data(self, events):

        results = {

            "A": 0,

            "B": 0
        }

        history = []

        for event in events:

            if event["type"] != "VOTE":

                continue

            candidate = event["data"]

            if candidate not in results:

                continue

            # Tong hop phieu cua tat ca Node
            results[candidate] += 1

            # Lich su rieng cua Node hien tai
            if event["node_id"] == self.node_id:

                history.append({

                    "event_id": event["event_id"],

                    "node_id": event["node_id"],

                    "candidate": candidate,

                    "time": event["timestamp"],

                    "epoch": event["epoch"],

                    "token_uuid": event["token_uuid"],

                    "token_seq": event["token_seq"]
                })

        self.write_json(

            "votes.json",

            results
        )

        self.write_json(

            "vote_history.json",

            history
        )


    # ======================================
    # XUAT BLOCKCHAIN
    # ======================================

    def export_blockchain(self, events):

        # Dung cung mot snapshot
        # voi FILE va VOTE
        store = SnapshotStore(events)

        chain = get_blockchain(store)

        if not verify_chain(chain):

            raise RuntimeError(
                "Blockchain khong hop le"
            )

        self.write_json(

            "blockchain.json",

            chain
        )


    # ======================================
    # CAP NHAT TOAN BO DATA VIEWS
    # ======================================

    def refresh(self):

        # Lay snapshot an toan tu DataSync
        events = self.data_sync.snapshot()

        # Neu du lieu khong thay doi
        # va cac file van ton tai thi bo qua
        if (

            events == self.last_events

            and all(

                (self.data_dir / name).exists()

                for name in self.files
            )
        ):

            return False

        # Xuat cac file tu cung mot snapshot
        self.export_file_data(
            events
        )

        self.export_vote_data(
            events
        )

        self.export_blockchain(
            events
        )

        self.last_events = events

        return True


    # ======================================
    # TU DONG CAP NHAT FILE
    # ======================================

    def run(self, stop_event):

        while not stop_event.is_set():

            try:

                self.refresh()

                self.last_error = None

            except Exception as exc:

                error = str(exc)

                # Tranh in lap lai cung mot loi
                if error != self.last_error:

                    log(

                        self.node_id,

                        f"Loi xuat Data Views: {error}",

                        "ERROR"
                    )

                    self.last_error = error

            if stop_event.wait(
                VIEW_UPDATE_INTERVAL
            ):

                break
