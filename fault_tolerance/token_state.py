
# fault_tolerance/token_state.py

import json
import os
import sqlite3
import time

from contextlib import contextmanager
from config import TOTAL_NODES, TOKEN_LOST_TIMEOUT


ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

SHARED = os.path.join(ROOT, "shared_data")

DB = os.path.join(
    SHARED,
    "token_control.sqlite3"
)

HB_TIMEOUT = 5.0


def read_json(path):

    try:
        with open(path, encoding="utf-8") as f:

            data = json.load(f)

            return data if isinstance(data, dict) else {}

    except (OSError, ValueError):
        return {}


def write_json(path, data, session):

    tmp = f"{path}.{session}.tmp"

    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

    for attempt in range(5):

        try:
            os.replace(tmp, path)
            return

        except PermissionError:

            if attempt == 4:
                raise

            time.sleep(0.02)


def active_nodes():
    """Lay danh sach Node dang hoat dong."""

    result = {}

    for i in range(TOTAL_NODES):

        data = read_json(
            os.path.join(
                SHARED,
                f"heartbeat_node_{i}.json"
            )
        )

        try:

            age = time.time() - float(
                data["updated_at"]
            )

            if (
                data.get("protocol") == 3
                and data.get("node_id") == i
                and data.get("state") == "ONLINE"
                and data.get("session_id")
                and -1 <= age <= HB_TIMEOUT
            ):

                result[i] = data

        except (KeyError, TypeError, ValueError):
            pass

    return result


class TokenState:

    def __init__(self):

        os.makedirs(SHARED, exist_ok=True)

        db = sqlite3.connect(DB, timeout=10)

        try:

            db.execute("PRAGMA journal_mode=WAL")

            db.execute(
                "CREATE TABLE IF NOT EXISTS token "
                "(id INTEGER PRIMARY KEY, data TEXT NOT NULL)"
            )

            db.commit()

        finally:
            db.close()

    @staticmethod
    def load(db):

        row = db.execute(
            "SELECT data FROM token WHERE id=1"
        ).fetchone()

        return json.loads(row[0]) if row else None

    @staticmethod
    def save(db, state):

        state = dict(
            state,
            updated_at=time.time()
        )

        db.execute(
            "INSERT INTO token(id,data) VALUES(1,?) "
            "ON CONFLICT(id) DO UPDATE SET data=excluded.data",
            (json.dumps(state),)
        )

        return state

    @contextmanager
    def transaction(self, timeout=2):

        db = sqlite3.connect(
            DB,
            timeout=timeout
        )

        try:

            db.execute("BEGIN IMMEDIATE")

            yield db

            db.commit()

        except BaseException:

            db.rollback()
            raise

        finally:

            db.close()

    def read(self):

        db = sqlite3.connect(
            DB,
            timeout=0.2
        )

        try:
            return self.load(db)

        finally:
            db.close()


def same_token(a, b):

    return bool(
        a and b and all(
            a.get(k) == b.get(k)
            for k in (
                "epoch",
                "uuid",
                "seq",
                "owner",
                "session"
            )
        )
    )


def sync_dashboard(snapshots):
    """Dong bo trang thai Token cho Dashboard."""

    token = None

    if os.path.exists(DB):

        try:

            db = sqlite3.connect(
                DB,
                timeout=0.2
            )

            try:
                token = TokenState.load(db)

            finally:
                db.close()

        except (sqlite3.Error, ValueError):
            pass

    owner = token.get("owner") if token else None

    peer = snapshots.get(owner, {})

    known = bool(
        token
        and peer.get("state") == "ONLINE"
        and peer.get("session_id") == token.get("session")
    )

    if known and token["phase"] != "BUSY":

        known = (
            time.time() - token["updated_at"]
            <= TOKEN_LOST_TIMEOUT
        )

    for i, data in snapshots.items():

        if data.get("state") != "ONLINE":
            continue

        if not known:

            data["phase"] = "UNKNOWN"

        elif i == owner:

            data["phase"] = {
                "HELD": "HOLDING",
                "BUSY": "BUSY",
                "IN_FLIGHT": "SENDING"
            }.get(
                token["phase"],
                "UNKNOWN"
            )

        else:

            data["phase"] = "WAITING"

    return snapshots
