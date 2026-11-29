"""Run against an isolated DB and a running CRM. Kills and restarts real worker processes."""

import json
import os
import subprocess
import sys
import time
from uuid import uuid4

from app import db, state
from app.extraction import DemoExtractor
from app.models import Message


def main():
    db.initialize()
    identity = state.new_session()["id"]
    state.submit(
        identity, Message(id=uuid4(), text="Не работает печать накладной, anna@example.com"), DemoExtractor()
    )
    command = [
        sys.executable,
        "-m",
        "app.worker",
        "--once",
        "--lease-seconds",
        "2",
        "--session",
        str(identity),
    ]
    subprocess.run(command, check=True)  # find_customer
    crashed = subprocess.run([*command, "--crash-session", str(identity)], check=False)
    if crashed.returncode != 86:
        raise RuntimeError(f"Expected injected process exit 86, got {crashed.returncode}")

    with db.connect() as connection:
        action = connection.execute(
            "SELECT id FROM actions WHERE session_id=%s AND tool='create_request'", (identity,)
        ).fetchone()
        count_before = connection.execute(
            "SELECT count(*) AS n FROM requests WHERE idempotency_key=%s", (action["id"],)
        ).fetchone()["n"]
    if count_before != 1 or state.session(identity)["request_id"] is not None:
        raise AssertionError("Crash boundary was not reached")

    time.sleep(2.2)  # Let the dead worker's lease expire.
    subprocess.run(command, check=True)  # replay create_request with the SAME key
    subprocess.run(command, check=True)  # get_status and persist final reply
    recovered = state.session(identity)
    with db.connect() as connection:
        count_after = connection.execute(
            "SELECT count(*) AS n FROM requests WHERE idempotency_key=%s", (action["id"],)
        ).fetchone()["n"]
    if count_after != 1 or recovered["state"] != "completed":
        raise AssertionError("Recovery failed")
    create = next(item for item in recovered["actions"] if item["tool"] == "create_request")
    report = {
        "scenario": "process_death_after_crm_commit",
        "session_id": str(identity),
        "worker_exit_code": crashed.returncode,
        "requests_before_restart": count_before,
        "requests_after_restart": count_after,
        "create_attempts": create["attempts"],
        "final_state": recovered["state"],
        "request_id": str(recovered["request_id"]),
        "calls": create["calls"],
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if output := os.getenv("CRASH_REPORT"):
        from pathlib import Path

        Path(output).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
