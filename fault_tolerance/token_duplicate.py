# fault_tolerance/token_duplicate.py
from utils.logger import log

def resolve_token_conflict(node_id, current_token, incoming_token):
    """
    So sanh 2 Token theo (epoch, uuid).
    Epoch lon hon luon thang (Token phuc hoi moi thang Token cu da mat).
    Cung epoch thi giu lai Token co UUID nho hon.
    Tra ve (token_hop_le, incoming_bi_huy).
    """
    current_epoch = current_token.get("epoch", 0)
    incoming_epoch = incoming_token.get("epoch", 0)
    current_uuid = current_token.get("uuid", "init")
    incoming_uuid = incoming_token.get("uuid", "init")

    if incoming_epoch > current_epoch:
        if current_uuid != "init":
            log(node_id, f"Nhan Token epoch moi ({incoming_epoch} > {current_epoch}), thay the Token cu {current_uuid[:8]}...", "WARNING")
        return incoming_token, False

    if incoming_epoch < current_epoch:
        log(node_id, f"Huy Token cu epoch thap ({incoming_epoch} < {current_epoch}): {incoming_uuid[:8]}...", "WARNING")
        return current_token, True

    if current_uuid == incoming_uuid:
        return current_token, False

    if current_uuid < incoming_uuid:
        log(node_id, f"Phat hien Token trung! Huy Token {incoming_uuid[:8]}... Giu lai {current_uuid[:8]}...", "WARNING")
        return current_token, True   # incoming bi huy
    else:
        log(node_id, f"Phat hien Token trung! Huy Token {current_uuid[:8]}... Giu lai {incoming_uuid[:8]}...", "WARNING")
        return incoming_token, False  # current bi huy