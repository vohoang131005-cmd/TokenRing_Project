
# benchmark/mutex_proof.py

import json
import sys
import argparse

from pathlib import Path
from collections import Counter


ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:

    sys.path.insert(0, str(ROOT_DIR))

from config import TOTAL_NODES, MODE


# ==========================================
# DOC METRICS CUA CAC NODE
# ==========================================

def load_records(test_id):

    records = []

    errors = []

    for node_id in range(TOTAL_NODES):

        directory = (
            ROOT_DIR
            / "runtime"
            / MODE
            / f"node_{node_id}"
            / "metrics"
        )

        for path in directory.glob("*.jsonl"):

            with path.open(
                encoding="utf-8"
            ) as f:

                for line in f:

                    try:

                        item = json.loads(line)

                    except json.JSONDecodeError:

                        continue

                    if item.get("test_id") != test_id:

                        continue

                    if item.get("type") not in (
                        "CS_ENTER",
                        "CS_EXIT"
                    ):

                        continue

                    if item.get("node_id") != node_id:

                        errors.append(
                            f"Node ID sai: {path}"
                        )

                        continue

                    records.append(item)

    return records, errors


# ==========================================
# GHEP CAP ENTER VA EXIT
# ==========================================

def build_intervals(records):

    operations = {}

    intervals = []

    errors = []

    for item in records:

        operation_id = item["operation_id"]

        key = (
            item["node_id"],
            item["session_id"],
            operation_id
        )

        operation = operations.setdefault(
            key, {}
        )

        kind = item["type"]

        if kind in operation:

            errors.append(
                f"Ban ghi trung: {key} {kind}"
            )

            continue

        operation[kind] = item

    for key, operation in operations.items():

        enter = operation.get("CS_ENTER")

        exit_record = operation.get("CS_EXIT")

        if enter is None or exit_record is None:

            errors.append(
                f"Thieu ENTER/EXIT: {key}"
            )

            continue

        if any(
            enter[field] != exit_record[field]
            for field in (
                "epoch",
                "token_uuid",
                "seq"
            )
        ):

            errors.append(
                f"Token khong khop: {key}"
            )

            continue

        start = enter["monotonic_ns"]

        end = exit_record["monotonic_ns"]

        if end <= start:

            errors.append(
                f"Thoi gian khong hop le: {key}"
            )

            continue

        intervals.append({

            "node_id": enter["node_id"],

            "session_id": enter["session_id"],

            "operation_id": enter["operation_id"],

            "epoch": enter["epoch"],

            "start": start,

            "end": end,

            "success": exit_record.get(
                "success", False
            )

        })

    return intervals, errors


# ==========================================
# KIEM TRA CHONG LAN VUNG GANG
# ==========================================

def find_overlaps(intervals):

    ordered = sorted(
        intervals,
        key=lambda item: item["start"]
    )

    active = []

    violations = []

    for current in ordered:

        active = [

            previous

            for previous in active

            if previous["end"] > current["start"]

        ]

        for previous in active:

            overlap = min(

                previous["end"],
                current["end"]

            ) - max(

                previous["start"],
                current["start"]

            )

            if overlap > 0:

                violations.append({

                    "node_a": previous["node_id"],

                    "node_b": current["node_id"],

                    "milliseconds": overlap / 1_000_000

                })

        active.append(current)

    return violations


# ==========================================
# CHAY KIEM THU
# ==========================================

def run_test(test_id, expected):

    if MODE != "local":

        print(
            "Kiem thu nay chi ho tro LOCAL MODE."
        )

        return 1

    records, read_errors = load_records(
        test_id
    )

    intervals, interval_errors = build_intervals(
        records
    )

    errors = read_errors + interval_errors

    violations = find_overlaps(
        intervals
    )

    counts = Counter(
        item["node_id"]
        for item in intervals
    )

    failed = sum(
        not item["success"]
        for item in intervals
    )

    print("=" * 65)

    print("MUTUAL EXCLUSION TEST")

    print("=" * 65)

    print(f"MODE: {MODE.upper()}")

    print(f"TEST ID: {test_id}")

    print(f"Tong ban ghi: {len(records)}")

    print(
        f"So thao tac do duoc: {len(intervals)}"
    )

    print(f"So loi ban ghi: {len(errors)}")

    print(f"So thao tac co exception: {failed}")

    print("-" * 65)

    print("SO THAO TAC CUA TUNG NODE")

    for node_id in range(TOTAL_NODES):

        print(
            f"Node {node_id}: "
            f"{counts[node_id]}"
        )

    print("-" * 65)

    print(
        f"So lan chong lan: {len(violations)}"
    )

    for violation in violations:

        print(
            f"VI PHAM: "
            f"Node {violation['node_a']} "
            f"va Node {violation['node_b']} | "
            f"{violation['milliseconds']:.4f} ms"
        )

    for error in errors:

        print(f"ERROR: {error}")

    print("=" * 65)

    # Khong duoc PASS neu chua du mau
    enough_samples = all(

        counts[node_id] >= expected

        for node_id in range(TOTAL_NODES)

    )

    if violations:

        print(
            "FAIL: PHAT HIEN CHONG LAN VUNG GANG"
        )

        return 1

    if (
        not enough_samples
        or errors
        or failed
    ):

        print(
            "INCONCLUSIVE: "
            "CHUA DU MAU HOAC CO LOI"
        )

        return 2

    print(
        "PASS: KHONG PHAT HIEN CHONG LAN VUNG GANG"
    )

    return 0


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--test-id",
        required=True
    )

    parser.add_argument(
        "--expected",
        type=int,
        default=2
    )

    args = parser.parse_args()

    if args.expected < 1:

        parser.error(
            "--expected phai lon hon 0"
        )

    sys.exit(

        run_test(
            args.test_id,
            args.expected
        )

    )
