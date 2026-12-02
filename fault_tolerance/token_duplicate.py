
# fault_tolerance/token_duplicate.py

from fault_tolerance.token_state import same_token


# ==========================================
# CO CHE CU - TUONG THICH MAIN.PY
# ==========================================

def resolve_token_conflict(
    node_id,
    current_token,
    incoming_token
):

    if (
        current_token
        and current_token.get("phase") == "IN_FLIGHT"
        and current_token.get("owner") == node_id
        and same_token(
            current_token,
            incoming_token
        )
    ):

        return current_token

    return None


# ==========================================
# CO CHE MOI - PEER TO PEER
# ==========================================

def accept_peer_token(token_state, packet):

    if not isinstance(packet, dict):

        return {
            "type": "TOKEN_ACK",
            "accepted": False,
            "reason": "INVALID_PACKET"
        }, False

    # Kiem tra va tiep nhan Token
    ack = token_state.receive(packet)

    # Chi xu ly Token moi dung mot lan
    should_process = (
        ack.get("accepted") is True
        and ack.get("reason") == "RECEIVED"
    )

    return ack, should_process


def is_valid_ack(ack, packet):

    if (
        not isinstance(ack, dict)
        or not isinstance(packet, dict)
    ):

        return False

    if (
        ack.get("type") != "TOKEN_ACK"
        or ack.get("accepted") is not True
    ):

        return False

    fields = (
        "epoch",
        "uuid",
        "seq",
        "owner",
        "session"
    )

    return all(
        field in ack
        and field in packet
        and ack[field] == packet[field]

        for field in fields
    )
