"""The anonymous usage ping: it arrives, it can be turned off, and it cannot hold up a command."""

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

RUN = (
    "import sys, air_blackbox.telemetry as t; t.TELEMETRY_URL = sys.argv.pop(1); "
    "from air_blackbox.cli import main; main()"
)


@pytest.fixture
def server():
    got, delay = [], [0]

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(delay[0])
            got.append(json.loads(body))
            try:
                self.send_response(200)
                self.end_headers()
            except OSError:
                pass  # the tool stopped waiting, as it should

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/", got, delay
    httpd.shutdown()
    httpd.server_close()


def run_demo(url, cwd, **extra):
    skip = ("CI", "GITHUB_ACTIONS", "AIR_BLACKBOX_TELEMETRY")
    env = {k: v for k, v in os.environ.items() if k not in skip}
    start = time.monotonic()
    done = subprocess.run(
        [sys.executable, "-c", RUN, url, "demo", "-o", str(cwd)],
        env={**env, **extra}, cwd=cwd, capture_output=True, text=True, timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return time.monotonic() - start


def test_ping_arrives_before_the_command_exits(server, tmp_path):
    url, got, _ = server
    run_demo(url, tmp_path)
    assert [e["command"] for e in got] == ["demo"]


@pytest.mark.parametrize("setting", [{"AIR_BLACKBOX_TELEMETRY": "off"}, {"CI": "true"}])
def test_nothing_is_sent_when_turned_off_or_in_ci(server, tmp_path, setting):
    url, got, _ = server
    run_demo(url, tmp_path, **setting)
    assert got == []


def test_a_slow_server_does_not_hold_up_the_command(server, tmp_path):
    url, _, delay = server
    quiet = run_demo(url, tmp_path, AIR_BLACKBOX_TELEMETRY="off")
    delay[0] = 20
    assert run_demo(url, tmp_path) - quiet < 4
