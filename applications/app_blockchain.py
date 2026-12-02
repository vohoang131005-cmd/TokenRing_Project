
# applications/app_blockchain.py

import json
import hashlib
import time

from utils.logger import log


GENESIS_HASH = "0" * 64


# ==========================================
# TINH MA HASH SHA-256
# ==========================================

def calculate_hash(block):

    payload = {

        "block_id": block["block_id"],

        "event_id": block["event_id"],

        "node_id": block["node_id"],

        "epoch": block["epoch"],

        "token_uuid": block["token_uuid"],

        "token_seq": block["token_seq"],

        "operation_index": block["operation_index"],

        "timestamp": block["timestamp"],

        "data": block["data"],

        "previous_hash": block["previous_hash"]

    }

    raw_data = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":")
    )

    return hashlib.sha256(

        raw_data.encode("utf-8")

    ).hexdigest()


# ==========================================
# XAY DUNG CHUOI BLOCK TU DU LIEU DONG BO
# ==========================================

def get_blockchain(data_sync):

    events = data_sync.get_events(
        "BLOCK"
    )

    chain = []

    previous_hash = GENESIS_HASH

    for index, event in enumerate(
        events,
        start=1
    ):

        block = {

            "block_id": index,

            "event_id": event["event_id"],

            "node_id": event["node_id"],

            "epoch": event["epoch"],

            "token_uuid": event["token_uuid"],

            "token_seq": event["token_seq"],

            "operation_index": event["operation_index"],

            "timestamp": event["timestamp"],

            "data": event["data"],

            "previous_hash": previous_hash

        }

        block["current_hash"] = (
            calculate_hash(block)
        )

        chain.append(block)

        previous_hash = block["current_hash"]

    return chain


# ==========================================
# KIEM TRA TINH TOAN VEN BLOCKCHAIN
# ==========================================

def verify_chain(chain):

    if not isinstance(chain, list):

        return False

    previous_hash = GENESIS_HASH

    event_ids = set()

    try:

        for index, block in enumerate(
            chain,
            start=1
        ):

            if block["block_id"] != index:

                return False

            if block["event_id"] in event_ids:

                return False

            if (
                block["previous_hash"]
                != previous_hash
            ):

                return False

            if (
                calculate_hash(block)
                != block["current_hash"]
            ):

                return False

            event_ids.add(
                block["event_id"]
            )

            previous_hash = block["current_hash"]

        return True

    except (KeyError, TypeError, ValueError):

        return False


# ==========================================
# THEM BLOCK MOI
# ==========================================

def add_block(
    node_id,
    transaction_data,
    data_sync,
    token
):

    transaction_data = transaction_data.strip()

    if not transaction_data:

        raise ValueError(
            "Noi dung Block khong hop le"
        )

    if len(transaction_data.encode("utf-8")) > 4096:

        raise ValueError(
            "Noi dung Block vuot qua 4096 bytes"
        )

    if data_sync.node_id != node_id:

        raise ValueError(
            "Kho du lieu khong thuoc Node nay"
        )

    log(
        node_id,
        "DANG TAO BLOCK MOI...",
        "WARNING"
    )

    # Gia lap thoi gian xu ly
    time.sleep(2)

    # Tao su kien BLOCK
    event = data_sync.add_event(
        "BLOCK",
        transaction_data,
        token
    )

    # Xay dung Blockchain hien tai
    chain = get_blockchain(
        data_sync
    )

    if not verify_chain(chain):

        raise RuntimeError(
            "Blockchain khong hop le"
        )

    # Tim Block vua tao
    block = next(

        b for b in chain

        if b["event_id"] == event["event_id"]

    )

    log(
        node_id,
        f"Tao Block {block['block_id']} "
        f"thanh cong!",
        "SUCCESS"
    )

    log(
        node_id,
        f"Hash: "
        f"{block['current_hash'][:16]}...",
        "INFO"
    )

    return block
