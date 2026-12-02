
# core/metrics.py

import json
import time
import threading

from pathlib import Path
from datetime import datetime, timezone

from config import MODE

from utils.logger import log


ROOT_DIR = Path(__file__).resolve().parent.parent


class Metrics:

    def __init__(self, node_id, session_id):

        self.node_id = node_id

        self.session_id = session_id

        self.lock = threading.RLock()

        self.round_start = None

        self.metrics_dir = (
            ROOT_DIR
            / "runtime"
            / MODE
            / f"node_{node_id}"
            / "metrics"
        )

        self.metrics_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        self.metrics_file = (
            self.metrics_dir
            / f"{session_id}.jsonl"
        )


    # ==========================================
    # GHI SO LIEU THUC TE
    # ==========================================

    def record(self, metric_type, **values):

        record = {
            "type": metric_type,

            "node_id": self.node_id,

            "session_id": self.session_id,

            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),

            **values
        }

        with self.lock:

            try:

                with self.metrics_file.open(
                    "a",
                    encoding="utf-8"
                ) as f:

                    f.write(
                        json.dumps(
                            record,
                            ensure_ascii=False
                        ) + "\n"
                    )

            except OSError as exc:

                log(
                    self.node_id,
                    f"Loi ghi Metrics: {exc}",
                    "ERROR"
                )


    # ==========================================
    # BAT DAU DO VONG TOKEN
    # ==========================================

    def start_round(self, packet):

        with self.lock:

            self.round_start = {
                "epoch": packet["epoch"],

                "uuid": packet["uuid"],

                "seq": packet["seq"],

                "start": time.monotonic()
            }


    # ==========================================
    # KET THUC DO VONG TOKEN
    # ==========================================

    def finish_round(self, packet):

        now = time.monotonic()

        with self.lock:

            start = self.round_start

            if start is None:

                return None

            # Chi tinh khi Token quay ve
            # trong cung Epoch va UUID
            if (
                packet["epoch"] != start["epoch"]

                or packet["uuid"] != start["uuid"]

                or packet["seq"] <= start["seq"]
            ):

                self.round_start = None

                return None

            if packet["owner"] != self.node_id:

                return None

            elapsed = now - start["start"]

            self.round_start = None

            self.record(
                "TOKEN_ROUND_TRIP",

                epoch=packet["epoch"],

                token_uuid=packet["uuid"],

                start_seq=start["seq"],

                end_seq=packet["seq"],

                seconds=elapsed
            )

            return elapsed


    # ==========================================
    # DO THOI GIAN BAN GIAO TOKEN
    # ==========================================

    def record_handoff(
        self,
        packet,
        elapsed,
        reason
    ):

        self.record(
            "TOKEN_HANDOFF",

            target=packet["owner"],

            epoch=packet["epoch"],

            token_uuid=packet["uuid"],

            seq=packet["seq"],

            milliseconds=elapsed * 1000,

            ack_reason=reason
        )
