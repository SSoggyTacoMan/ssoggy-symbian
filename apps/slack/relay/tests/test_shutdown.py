"""Clean shutdown (X6 relay hygiene): SIGTERM must reach the finally block — backend
stopped, per-user stores closed (run_users path), runner cleaned up — and exit 0.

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


def _up(port: int, proc) -> bool:
    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.1)
    return False


def test_sigterm_shuts_down_cleanly_demo():
    port = _free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "slackrelay", "--demo", "--port", str(port)],
        cwd=RELAY, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        assert _up(port, proc), "relay did not come up"
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=15)
        assert proc.returncode == 0, out
        assert "shutting down" in out, out
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def test_sigterm_shuts_down_cleanly_keyless_users():
    # The no-RELAY_KEY path (run_users) has its own wait; SIGTERM must close Users too.
    port = _free_port()
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp", "RELAY_KEY": "", "RELAY_PORT": str(port)}
    proc = subprocess.Popen(
        [sys.executable, "-m", "slackrelay", "--port", str(port)],
        cwd=RELAY, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        assert _up(port, proc), "relay did not come up"
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=15)
        assert proc.returncode == 0, out
        assert "shutting down" in out, out
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
