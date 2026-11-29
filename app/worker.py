import argparse
import os
import time
from uuid import UUID

import httpx
from pydantic import ValidationError

from . import db, jobs
from .tools import Tools


def run_once(tools, lease_seconds=30, crash_session=None, backoff=None, session_id=None):
    action = jobs.claim(lease_seconds, session_id)
    if action is None:
        return False
    try:
        result = tools.call(action["tool"], action["args"], action["id"])
        if action["tool"] == "create_request" and action["session_id"] == crash_session:
            # Deliberately simulate a process death after the remote commit and before local acknowledgement.
            os._exit(86)
        jobs.complete(action, result)
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        jobs.fail(action, f"CRM HTTP {code}", code >= 500 or code == 429, backoff)
    except httpx.RequestError as error:
        jobs.fail(action, type(error).__name__, True, backoff)
    except (ValidationError, ValueError) as error:
        jobs.fail(action, type(error).__name__, False, backoff)
    return True


def main():
    parser = argparse.ArgumentParser(description="Resume durable CRM actions")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--session", type=UUID, help="Only process this session (isolated demos)")
    parser.add_argument("--lease-seconds", type=int, default=30)
    parser.add_argument(
        "--crash-session", type=UUID, help="Demo only: exit 86 after create_request for this session"
    )
    args = parser.parse_args()
    if args.lease_seconds < 1:
        parser.error("Lease must be positive")
    db.initialize()
    tools = Tools()
    try:
        while True:
            worked = run_once(tools, args.lease_seconds, args.crash_session, session_id=args.session)
            if args.once:
                return
            if not worked:
                time.sleep(1)
    finally:
        tools.close()


if __name__ == "__main__":
    main()
