import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx


def test_real_process_dies_after_remote_commit_and_recovers(database, tmp_path):
    # A real HTTP CRM process makes the commit/acknowledgement boundary observable.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = {**os.environ, "CRM_URL": f"http://127.0.0.1:{port}", "CRASH_REPORT": str(tmp_path / "crash.json")}
    with (tmp_path / "crm.log").open("w") as log:
        crm = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.crm:app", "--host", "127.0.0.1", "--port", str(port)],
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(100):
                try:
                    response = httpx.get(
                        f"{env['CRM_URL']}/health", headers={"Authorization": "Bearer test-crm"}, timeout=0.5
                    )
                    if response.status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError((tmp_path / "crm.log").read_text())
            root = Path(__file__).resolve().parents[1]
            demo = subprocess.run(
                [sys.executable, str(root / "scripts/crash_demo.py")],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
                cwd=root,
            )
            assert demo.returncode == 0, demo.stdout + demo.stderr
            assert '"requests_after_restart": 1' in demo.stdout
            assert '"create_attempts": 2' in demo.stdout
            assert '"final_state": "completed"' in demo.stdout
        finally:
            crm.terminate()
            crm.wait(timeout=5)
