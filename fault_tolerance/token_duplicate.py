
# fault_tolerance/token_duplicate.py

from fault_tolerance.token_state import same_token


def resolve_token_conflict(
    node_id,
    current_token,
    incoming_token
):
    """
    Chi nhan Token khop voi lan ban giao
    da duoc dang ky trong he thong.
    """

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
