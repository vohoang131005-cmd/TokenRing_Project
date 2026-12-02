
# benchmark/benchmark.py

import sys
import json
import math
import argparse
import statistics

from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt


ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:

    sys.path.insert(
        0,
        str(ROOT_DIR)
    )

from config import MODE, TOTAL_NODES


# ==========================================
# DOC SO LIEU
# ==========================================

def load_metrics(node_id, session=None):

    directory = (
        ROOT_DIR
        / "runtime"
        / MODE
        / f"node_{node_id}"
        / "metrics"
    )

    files = list(
        directory.glob("*.jsonl")
    )

    if session is not None:

        files = [
            f for f in files
            if f.stem == session
        ]

    if not files:

        return [], None

    # Lay phien ghi du lieu gan nhat
    path = max(
        files,
        key=lambda f: f.stat().st_mtime
    )

    records = []

    with path.open(
        encoding="utf-8"
    ) as f:

        for line in f:

            try:

                records.append(
                    json.loads(line)
                )

            except json.JSONDecodeError:

                continue

    return records, path


# ==========================================
# TINH PERCENTILE 95
# ==========================================

def percentile95(values):

    ordered = sorted(values)

    index = max(
        0,
        math.ceil(0.95 * len(ordered)) - 1
    )

    return ordered[index]


# ==========================================
# IN KET QUA THONG KE
# ==========================================

def print_statistics(
    title,
    values,
    unit
):

    print("=" * 60)

    print(title)

    print("=" * 60)

    if not values:

        print("Chua co du lieu")

        return

    print(f"So mau: {len(values)}")

    print(
        f"Trung binh: "
        f"{statistics.mean(values):.4f} {unit}"
    )

    print(
        f"Trung vi: "
        f"{statistics.median(values):.4f} {unit}"
    )

    print(
        f"Thap nhat: "
        f"{min(values):.4f} {unit}"
    )

    print(
        f"Cao nhat: "
        f"{max(values):.4f} {unit}"
    )

    print(
        f"P95: "
        f"{percentile95(values):.4f} {unit}"
    )


# ==========================================
# VE BIEU DO
# ==========================================

def draw_chart(
    values,
    title,
    ylabel,
    filename,
    output_dir
):

    if not values:

        return

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    plt.figure(
        figsize=(11, 6)
    )

    plt.plot(
        range(1, len(values) + 1),
        values,
        marker="o",
        markersize=4,
        linewidth=1.5,
        label="Actual measurement"
    )

    plt.axhline(
        statistics.mean(values),
        color="red",
        linestyle="--",
        label="Average"
    )

    plt.title(title)

    plt.xlabel("Sample")

    plt.ylabel(ylabel)

    plt.grid(
        True,
        alpha=0.3
    )

    plt.legend()

    plt.tight_layout()

    path = output_dir / filename

    plt.savefig(
        path,
        dpi=150
    )

    plt.close()

    print(
        f"Da luu bieu do: {path}"
    )


# ==========================================
# CHAY BENCHMARK
# ==========================================

def run_benchmark(
    node_id=0,
    session=None
):

    records, path = load_metrics(
        node_id,
        session
    )

    if not records:

        print(
            f"Node {node_id} "
            "chua co du lieu Benchmark."
        )

        print(
            "Hay chay cac Node "
            "va doi Token luu chuyen."
        )

        return

    print(f"MODE: {MODE.upper()}")

    print(f"NODE: {node_id}")

    print(f"METRICS FILE: {path}")

    # Thoi gian Token quay vong
    round_trips = [

        item["seconds"]

        for item in records

        if item.get("type")
        == "TOKEN_ROUND_TRIP"

        and item["seconds"] > 0
    ]

    # RTT cua cac lan nhan Token moi
    handoffs = [

        item["milliseconds"]

        for item in records

        if item.get("type")
        == "TOKEN_HANDOFF"

        and item.get("ack_reason")
        == "RECEIVED"

        and item["milliseconds"] > 0
    ]

    duplicate_acks = sum(

        item.get("type")
        == "TOKEN_HANDOFF"

        and item.get("ack_reason")
        == "DUPLICATE_ACK"

        for item in records
    )

    print_statistics(
        "TOKEN ROUND-TRIP LATENCY",
        round_trips,
        "s"
    )

    print_statistics(
        "TOKEN HANDOFF RTT",
        handoffs,
        "ms"
    )

    print(
        f"So ACK trung do gui lai: "
        f"{duplicate_acks}"
    )

    output_dir = (
        ROOT_DIR
        / "benchmark"
        / "charts"
        / MODE
        / f"node_{node_id}"
        / path.stem
    )

    draw_chart(
        round_trips,
        "Token Round-trip Latency",
        "Latency (seconds)",
        "round_trip_latency.png",
        output_dir
    )

    draw_chart(
        handoffs,
        "Token Handoff RTT",
        "RTT (milliseconds)",
        "token_handoff_rtt.png",
        output_dir
    )


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--node",
        type=int,
        default=0,
        choices=range(TOTAL_NODES)
    )

    parser.add_argument(
        "--session",
        default=None
    )

    args = parser.parse_args()

    run_benchmark(
        args.node,
        args.session
    )
