"""Clean shutdown (X6 relay hygiene): SIGTERM must reach the relay's finally block —
backend stopped, web runner cleaned up, SQLite handle closed — and exit 0, because the
deploy script stops the systemd unit with SIGTERM and rolls back if /health fails.

  .venv/bin/python -m pytest -q tests/test_shutdown.py
"""

import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

RELAY = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_sigterm_shuts_down_cleanly():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "symrelay", "--demo", "--port", str(port)],
        cwd=RELAY, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        up = False
        deadline = time.time() + 20
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                    if r.status == 200:
                        up = True
                        break
            except Exception:
                time.sleep(0.1)
        assert up, "relay did not come up: " + (proc.stdout.read() if proc.stdout else "")
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=15)
        assert proc.returncode == 0, out
        assert "shutting down" in out, out
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
