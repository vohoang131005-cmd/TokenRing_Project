
# benchmark/stress_test.py

import os
import sys
import json
import time
import uuid
import argparse
import subprocess
import statistics

from pathlib import Path
from collections import Counter


ROOT_DIR = Path(__file__).resolve().parent.parent

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


from config import MODE, TOTAL_NODES, HOSTS, PORTS
from core.socket_handler import request_packet

from mutex_proof import (
    build_intervals,
    find_overlaps
)


# ==========================================
# KIEM TRA NODE CU CON CHAY KHONG
# ==========================================

def check_ports():

    import socket

    for node_id in range(TOTAL_NODES):

        try:

            with socket.create_connection(
                (HOSTS[node_id], PORTS[node_id]),
                timeout=0.5
            ):

                raise RuntimeError(
                    f"Node {node_id} dang chay "
                    f"tren cong {PORTS[node_id]}. "
                    "Hay tat cac Node cu."
                )

        except OSError:

            continue


# ==========================================
# KHOI DONG CAC NODE
# ==========================================

def start_nodes(test_id, processes):

    env = os.environ.copy()

    env["TOKEN_RING_MODE"] = "local"

    env["TOKEN_RING_TEST_ID"] = test_id

    env["PYTHONIOENCODING"] = "utf-8"

    output_dir = (
        ROOT_DIR
        / "runtime"
        / "local"
        / "stress_tests"
        / test_id
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    for node_id in range(TOTAL_NODES):

        log_path = (
            output_dir
            / f"node_{node_id}.log"
        )

        with log_path.open(
            "w",
            encoding="utf-8"
        ) as log_file:

            process = subprocess.Popen(

                [
                    sys.executable,

                    "-u",

                    str(ROOT_DIR / "main.py"),

                    str(node_id),

                    "--headless"
                ],

                cwd=str(ROOT_DIR),

                env=env,

                stdin=subprocess.PIPE,

                stdout=log_file,

                stderr=subprocess.STDOUT,

                text=True,

                encoding="utf-8"
            )

        processes[node_id] = process

        print(
            f"Da khoi dong Node {node_id}",
            flush=True
        )

    return output_dir


# ==========================================
# LAY TRANG THAI NODE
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
        ):

            return None

        snapshot = response.get(
            "snapshot", {}
        )

        if snapshot.get("state") != "ONLINE":

            return None

        return response

    except Exception:

        return None


# ==========================================
# KIEM TRA TIEN TRINH
# ==========================================

def check_processes(processes):

    for node_id, process in processes.items():

        if process.poll() is not None:

            raise RuntimeError(
                f"Node {node_id} da dung. "
                f"Exit code: {process.returncode}"
            )


# ==========================================
# DOI HE THONG SAN SANG
# ==========================================

def wait_ready(processes, timeout=90):

    deadline = (
        time.monotonic() + timeout
    )

    while time.monotonic() < deadline:

        check_processes(processes)

        responses = {}

        for node_id in range(TOTAL_NODES):

            response = query_node(
                node_id
            )

            if response is not None:

                responses[node_id] = response

        print(
            f"\rONLINE: "
            f"{len(responses)}/{TOTAL_NODES}",
            end="",
            flush=True
        )

        if len(responses) == TOTAL_NODES:

            snapshots = [

                response["snapshot"]

                for response in responses.values()

            ]

            epochs = {

                (
                    snapshot.get("epoch"),

                    snapshot.get("uuid")
                )

                for snapshot in snapshots
            }

            has_token = any(

                snapshot.get("phase")
                in ("HELD", "BUSY", "SENDING")

                for snapshot in snapshots
            )

            valid_epoch = all(

                type(snapshot.get("epoch")) is int

                and snapshot["epoch"] > 0

                and snapshot.get("uuid")

                for snapshot in snapshots
            )

            if (
                len(epochs) == 1

                and has_token

                and valid_epoch
            ):

                print(
                    "\nHE THONG DA SAN SANG"
                )

                return {

                    node_id: response["session_id"]

                    for node_id, response
                    in responses.items()
                }

        time.sleep(1)

    raise RuntimeError(
        "Het thoi gian khoi dong he thong"
    )


# ==========================================
# GUI YEU CAU THUC TE
# ==========================================

def send_requests(processes, requests_per_node):

    total = 0

    for _ in range(requests_per_node):

        for node_id in range(TOTAL_NODES):

            process = processes[node_id]

            if process.poll() is not None:

                raise RuntimeError(
                    f"Node {node_id} da dung"
                )

            process.stdin.write(
                "GAME\n"
            )

            process.stdin.flush()

            total += 1

    return total


# ==========================================
# DOC METRICS CUA PHIEN HIEN TAI
# ==========================================

def load_metrics(test_id, sessions):

    records = []

    for node_id, session_id in sessions.items():

        path = (
            ROOT_DIR
            / "runtime"
            / "local"
            / f"node_{node_id}"
            / "metrics"
            / f"{session_id}.jsonl"
        )

        if not path.exists():

            continue

        with path.open(
            encoding="utf-8"
        ) as f:

            for line in f:

                try:

                    record = json.loads(line)

                except json.JSONDecodeError:

                    continue

                if record.get("test_id") != test_id:

                    continue

                if record.get("node_id") != node_id:

                    continue

                if record.get("session_id") != session_id:

                    continue

                if record.get("type") not in (
                    "CS_ENTER",
                    "CS_EXIT"
                ):

                    continue

                records.append(record)

    return records


# ==========================================
# DOI CAC YEU CAU XU LY XONG
# ==========================================

def wait_completion(
    processes,
    sessions,
    test_id,
    expected,
    timeout
):

    deadline = (
        time.monotonic() + timeout
    )

    records = []

    while time.monotonic() < deadline:

        check_processes(processes)

        records = load_metrics(
            test_id,
            sessions
        )

        completed = {

            (
                item["node_id"],
                item["operation_id"]
            )

            for item in records

            if item["type"] == "CS_EXIT"
        }

        print(
            f"\rDa xu ly: "
            f"{len(completed)}/{expected}",
            end="",
            flush=True
        )

        if len(completed) >= expected:

            print()

            return records

        time.sleep(0.5)

    print("\nTIMEOUT: Chua xu ly het yeu cau")

    return load_metrics(
        test_id,
        sessions
    )


# ==========================================
# PHAN TICH KET QUA
# ==========================================

def analyze_results(
    records,
    total_requests,
    requests_per_node,
    start_ns
):

    intervals, errors = build_intervals(
        records
    )

    violations = find_overlaps(
        intervals
    )

    completed = len(intervals)

    successful = sum(

        item["success"]

        for item in intervals
    )

    failed = completed - successful

    missing = max(
        0,
        total_requests - completed
    )

    counts = Counter(

        item["node_id"]

        for item in intervals
    )

    if intervals:

        end_ns = max(

            item["end"]

            for item in intervals
        )

        elapsed = (
            end_ns - start_ns
        ) / 1_000_000_000

    else:

        elapsed = 0

    throughput = (

        successful / elapsed

        if elapsed > 0

        else 0
    )

    success_rate = (

        successful / total_requests

    ) * 100

    durations = [

        (
            item["end"] - item["start"]
        ) / 1_000_000_000

        for item in intervals
    ]

    passed = (

        completed == total_requests

        and successful == total_requests

        and not errors

        and not violations

        and all(

            counts[node_id] == requests_per_node

            for node_id in range(TOTAL_NODES)
        )
    )

    print("=" * 65)

    print("KET QUA STRESS TEST THUC TE")

    print("=" * 65)

    print(f"So Node: {TOTAL_NODES}")

    print(
        f"Yeu cau moi Node: "
        f"{requests_per_node}"
    )

    print(
        f"Tong yeu cau da gui: "
        f"{total_requests}"
    )

    print(
        f"Da xu ly: {completed}"
    )

    print(
        f"Thanh cong: {successful}"
    )

    print(
        f"That bai: {failed}"
    )

    print(
        f"Chua hoan thanh: {missing}"
    )

    print(
        f"Ty le thanh cong: "
        f"{success_rate:.2f}%"
    )

    print(
        f"Thoi gian den lan hoan thanh cuoi: "
        f"{elapsed:.4f} s"
    )

    print(
        f"Throughput: "
        f"{throughput:.4f} req/s"
    )

    if durations:

        print(
            f"Thoi gian xu ly trung binh: "
            f"{statistics.mean(durations):.4f} s"
        )

        print(
            f"Thoi gian xu ly thap nhat: "
            f"{min(durations):.4f} s"
        )

        print(
            f"Thoi gian xu ly cao nhat: "
            f"{max(durations):.4f} s"
        )

    print(
        f"So loi ban ghi: {len(errors)}"
    )

    print(
        f"So lan chong lan vung gang: "
        f"{len(violations)}"
    )

    print("-" * 65)

    for node_id in range(TOTAL_NODES):

        print(
            f"Node {node_id}: "
            f"{counts[node_id]}/"
            f"{requests_per_node}"
        )

    for error in errors:

        print(f"ERROR: {error}")

    print("=" * 65)

    if passed:

        print(
            "PASS: STRESS TEST THANH CONG"
        )

    else:

        print(
            "FAIL: STRESS TEST CHUA DAT"
        )

    return {

        "total_nodes": TOTAL_NODES,

        "requests_per_node": requests_per_node,

        "total_requests": total_requests,

        "completed": completed,

        "successful": successful,

        "failed": failed,

        "missing": missing,

        "success_rate": success_rate,

        "elapsed_seconds": elapsed,

        "throughput": throughput,

        "average_execution_seconds": (

            statistics.mean(durations)

            if durations

            else None
        ),

        "record_errors": len(errors),

        "mutex_violations": len(violations),

        "node_counts": dict(counts),

        "passed": passed
    }


# ==========================================
# DUNG CAC NODE DO STRESS TEST TAO
# ==========================================

def stop_nodes(processes):

    for process in processes.values():

        if process.poll() is None:

            process.terminate()

    for process in processes.values():

        try:

            process.wait(timeout=5)

        except subprocess.TimeoutExpired:

            process.kill()

            process.wait()

        if process.stdin is not None:

            process.stdin.close()

    print(
        "Da dung cac Node kiem thu."
    )


# ==========================================
# CHAY STRESS TEST
# ==========================================

def run_stress_test(
    requests_per_node=10,
    timeout=300
):

    if MODE != "local":

        print(
            "Stress Test nay chi ho tro LOCAL MODE"
        )

        return 1

    processes = {}

    test_id = uuid.uuid4().hex

    try:

        check_ports()

        print("=" * 65)

        print("BAT DAU STRESS TEST THUC TE")

        print("=" * 65)

        print(f"TEST ID: {test_id}")

        output_dir = start_nodes(
            test_id,
            processes
        )

        sessions = wait_ready(
            processes
        )

        start_ns = time.monotonic_ns()

        total_requests = send_requests(
            processes,
            requests_per_node
        )

        print(
            f"Da gui {total_requests} "
            "yeu cau GAME"
        )

        records = wait_completion(

            processes,

            sessions,

            test_id,

            total_requests,

            timeout
        )

        results = analyze_results(

            records,

            total_requests,

            requests_per_node,

            start_ns
        )

        results["test_id"] = test_id

        result_path = (
            output_dir
            / "stress_result.json"
        )

        result_path.write_text(

            json.dumps(

                results,

                ensure_ascii=False,

                indent=4
            ),

            encoding="utf-8"
        )

        print(
            f"Da luu ket qua: {result_path}"
        )

        return (
            0 if results["passed"] else 1
        )

    except KeyboardInterrupt:

        print("\nDa huy Stress Test")

        return 1

    except Exception as exc:

        print(f"\nERROR: {exc}")

        return 1

    finally:

        if processes:

            stop_nodes(processes)


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(

        "--requests",

        type=int,

        default=10,

        help="So yeu cau tren moi Node"
    )

    parser.add_argument(

        "--timeout",

        type=int,

        default=300,

        help="Thoi gian cho xu ly yeu cau"
    )

    args = parser.parse_args()

    if args.requests < 1:

        parser.error(
            "--requests phai lon hon 0"
        )

    if args.timeout < 1:

        parser.error(
            "--timeout phai lon hon 0"
        )

    sys.exit(

        run_stress_test(

            args.requests,

            args.timeout
        )
    )
