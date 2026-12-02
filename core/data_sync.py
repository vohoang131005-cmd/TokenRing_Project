
# core/data_sync.py

import os
import json
import uuid
import threading

from pathlib import Path
from copy import deepcopy
from datetime import datetime, timezone

from config import MODE, TOTAL_NODES


ROOT_DIR = Path(__file__).resolve().parent.parent


class DataSync:

    ALLOWED_TYPES = {
        "FILE",
        "VOTE",
        "BLOCK"
    }

    # ==========================================
    # KHOI TAO KHO DU LIEU RIENG CUA NODE
    # ==========================================

    def __init__(self, node_id, data_dir=None):

        if (
            type(node_id) is not int
            or not 0 <= node_id < TOTAL_NODES
        ):
            raise ValueError("Node ID khong hop le")

        self.node_id = node_id

        self.lock = threading.RLock()

        self.data_dir = (
            Path(data_dir)
            if data_dir is not None
            else ROOT_DIR
            / "runtime"
            / MODE
            / f"node_{node_id}"
            / "data"
        )

        self.data_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        self.event_file = (
            self.data_dir / "events.json"
        )

        self.events = {}

        self._load()


    # ==========================================
    # KIEM TRA SU KIEN
    # ==========================================

    def _valid_event(self, event):

        if not isinstance(event, dict):

            return False

        required = (
            "event_id",
            "type",
            "node_id",
            "data",
            "epoch",
            "token_uuid",
            "token_seq",
            "operation_index",
            "timestamp"
        )

        if not all(k in event for k in required):

            return False

        if (
            not isinstance(event["event_id"], str)

            or not event["event_id"]

            or not isinstance(event["type"], str)

            or event["type"] not in self.ALLOWED_TYPES

            or type(event["node_id"]) is not int

            or not 0 <= event["node_id"] < TOTAL_NODES

            or type(event["epoch"]) is not int

            or event["epoch"] <= 0

            or not isinstance(event["token_uuid"], str)

            or not event["token_uuid"]

            or type(event["token_seq"]) is not int

            or event["token_seq"] < 0

            or type(event["operation_index"]) is not int

            or event["operation_index"] < 0

            or not isinstance(event["timestamp"], str)

            or not isinstance(event["data"], str)
        ):

            return False

        if event["type"] == "VOTE":

            if event["data"] not in ("A", "B"):

                return False

        return True


    # ==========================================
    # THU TU SU KIEN
    # ==========================================

    @staticmethod
    def _sort_key(event):

        return (
            event["epoch"],
            event["token_uuid"],
            event["token_seq"],
            event["operation_index"],
            event["node_id"],
            event["event_id"]
        )


    # ==========================================
    # DOC DU LIEU DA LUU
    # ==========================================

    def _load(self):

        with self.lock:

            if not self.event_file.exists():

                return

            with self.event_file.open(
                "r",
                encoding="utf-8"
            ) as f:

                events = json.load(f)

            if not isinstance(events, list):

                raise ValueError(
                    "File events.json khong hop le"
                )

            result = {}

            for event in events:

                if not self._valid_event(event):

                    raise ValueError(
                        "Su kien da luu khong hop le"
                    )

                event_id = event["event_id"]

                if (
                    event_id in result
                    and result[event_id] != event
                ):

                    raise ValueError(
                        "Xung dot Event ID"
                    )

                result[event_id] = event

            self.events = result


    # ==========================================
    # LUU DU LIEU AN TOAN
    # ==========================================

    def _save(self, events):

        tmp_file = self.event_file.with_suffix(
            ".tmp"
        )

        ordered = sorted(
            events.values(),
            key=self._sort_key
        )

        with tmp_file.open(
            "w",
            encoding="utf-8"
        ) as f:

            json.dump(
                ordered,
                f,
                ensure_ascii=False,
                indent=4
            )

            f.flush()

            os.fsync(f.fileno())

        os.replace(
            tmp_file,
            self.event_file
        )


    # ==========================================
    # TAO SU KIEN MOI
    # ==========================================

    def add_event(self, event_type, data, token):

        with self.lock:

            if not isinstance(token, dict):

                raise ValueError(
                    "Token khong hop le"
                )

            if token.get("owner") != self.node_id:

                raise ValueError(
                    "Token khong thuoc Node nay"
                )

            epoch = token["epoch"]
            token_uuid = token["uuid"]
            token_seq = token["seq"]

            # Thu tu thao tac trong mot luot Token
            operation_index = max(

                (
                    e["operation_index"]

                    for e in self.events.values()

                    if e["epoch"] == epoch

                    and e["token_uuid"] == token_uuid

                    and e["token_seq"] == token_seq

                    and e["node_id"] == self.node_id
                ),

                default=-1

            ) + 1

            event = {
                "event_id": uuid.uuid4().hex,

                "type": event_type,

                "node_id": self.node_id,

                "data": data,

                "epoch": epoch,

                "token_uuid": token_uuid,

                "token_seq": token_seq,

                "operation_index": operation_index,

                "timestamp": datetime.now(
                    timezone.utc
                ).isoformat()
            }

            if not self._valid_event(event):

                raise ValueError(
                    "Su kien khong hop le"
                )

            updated = dict(self.events)

            updated[event["event_id"]] = event

            self._save(updated)

            self.events = updated

            return deepcopy(event)


    # ==========================================
    # DONG BO SU KIEN TU NODE KHAC
    # ==========================================

    def merge_events(self, incoming_events):

        if not isinstance(incoming_events, list):

            raise ValueError(
                "Danh sach su kien khong hop le"
            )

        with self.lock:

            updated = dict(self.events)

            added = 0

            for event in incoming_events:

                if not self._valid_event(event):

                    raise ValueError(
                        "Su kien nhan duoc khong hop le"
                    )

                event_id = event["event_id"]

                # Kiem tra su kien trung
                if event_id in updated:

                    if updated[event_id] != event:

                        raise ValueError(
                            "Xung dot Event ID"
                        )

                    continue

                updated[event_id] = deepcopy(event)

                added += 1

            # Chi ghi file neu co du lieu moi
            if added > 0:

                self._save(updated)

                self.events = updated

            return added


    # ==========================================
    # LAY TOAN BO SU KIEN
    # ==========================================

    def snapshot(self):

        with self.lock:

            return deepcopy(

                sorted(
                    self.events.values(),
                    key=self._sort_key
                )

            )


    # ==========================================
    # LAY SU KIEN THEO LOAI UNG DUNG
    # ==========================================

    def get_events(self, event_type=None):

        events = self.snapshot()

        if event_type is None:

            return events

        return [
            event

            for event in events

            if event["type"] == event_type
        ]


    # ==========================================
    # LAY DANH SACH EVENT ID
    # ==========================================

    def event_ids(self):

        with self.lock:

            return sorted(
                self.events.keys()
            )


    # ==========================================
    # LAY CAC SU KIEN NODE KHAC CON THIEU
    # ==========================================

    def missing_events(self, remote_ids):

        remote_ids = set(remote_ids)

        return [

            event

            for event in self.snapshot()

            if event["event_id"] not in remote_ids
        ]


    # ==========================================
    # THONG KE PHIEU BAU
    # ==========================================

    def get_vote_results(self):

        results = {
            "A": 0,
            "B": 0
        }

        for event in self.get_events("VOTE"):

            candidate = event["data"]

            results[candidate] += 1

        return results


    # ==========================================
    # THONG KE DU LIEU
    # ==========================================

    def statistics(self):

        events = self.snapshot()

        return {
            "total": len(events),

            "file": sum(
                e["type"] == "FILE"
                for e in events
            ),

            "vote": sum(
                e["type"] == "VOTE"
                for e in events
            ),

            "block": sum(
                e["type"] == "BLOCK"
                for e in events
            )
        }
