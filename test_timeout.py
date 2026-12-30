"""Local regression tests. No microphone, real models, production paths or port."""
import json
import os
import runpy
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from contextlib import suppress
from pathlib import Path
from unittest.mock import patch

import websocket_server
from websocket_server.websocket_server import OPCODE_PING

ROOT = Path(__file__).resolve().parent
CLIENT = ROOT / "gpu_test_client.py"
RUN = """
import os, runpy, sys
sys.path.insert(0, os.path.dirname(sys.argv[1]))
client = runpy.run_path(sys.argv[1])['main']
config = client.__globals__
config['URL'] = 'ws://127.0.0.1:' + sys.argv[2]
if sys.argv[3]:
    config['REPLY_TIMEOUT'] = float(sys.argv[3])
config['CONNECT_BUDGET'] = float(sys.argv[4])
sys.exit(client())
"""


class Regression(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(sandbox.cleanup)
        self.dir = Path(sandbox.name)
        self.wav = self.dir / "rec.wav"
        self.out = self.dir / "out.txt"
        self.out.write_text("STALE", encoding="utf-8")
        with wave.open(str(self.wav), "wb") as f:
            f.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            f.writeframes(bytes(3200))
        self.raw = self.wav.read_bytes()
        self.requests = []
        self.behavior = "normal"
        self.delay = 0
        self.audio_seen = []
        self.done = threading.Event()
        self.pings = 0

        self.server = websocket_server.WebsocketServer(host="127.0.0.1", port=0)
        self.assertNotEqual(self.server.port, 8765)
        self.addCleanup(self.server.server_close)

        self.server.set_fn_message_received(self.receive)
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def transcribe(self, path, **kwargs):
        time.sleep(self.delay)
        if self.behavior == "error":
            raise RuntimeError("mock failure")
        if self.behavior == "output_busy":
            self.out.mkdir()
        if Path(path).name != path:
            raise ValueError("Only synthetic files in the test directory are allowed")
        self.audio_seen.append((self.dir / path).read_bytes())
        return {"text": "  " if self.behavior == "empty" else "  test 測試  "}

    def receive(self, client, server, message):
        self.requests.append(json.loads(message))
        try:
            if self.behavior == "silent":
                return
            if self.behavior == "disconnect":
                client["handler"].request.shutdown(socket.SHUT_RDWR)
                return
            if self.behavior == "ping":
                with suppress(OSError):
                    for _ in range(60):
                        client["handler"].send_text("test", opcode=OPCODE_PING)
                        self.pings += 1
                        time.sleep(0.05)
                return
            if self.behavior == "malformed":
                server.send_message(client, "{")
                return
            try:
                response = dict(ok=True, **self.transcribe(self.requests[-1]["wav_path"]))
            except RuntimeError:
                response = dict(ok=False, error="mock")
            with suppress(OSError):
                server.send_message(client, json.dumps(response))
                if self.behavior == "duplicate":
                    server.send_message(client, '{"ok": true, "text": "duplicate"}')
        finally:
            self.done.set()

    def run_client(self, client=CLIENT, timeout="", budget=2, port=None):
        t0 = time.monotonic()
        result = subprocess.run(
            [sys.executable, "-B", "-c", RUN, str(client), str(port or self.server.port),
             str(timeout), str(budget)], cwd=self.dir, timeout=13, capture_output=True,
            text=True, encoding="utf-8", env=dict(os.environ, PYTHONUTF8="1", NO_PROXY="127.0.0.1"))
        self.elapsed = time.monotonic() - t0
        self.diagnostic = result.stdout + result.stderr
        self.rc = result.returncode
        print(f"{self.id().split('.')[-1]} rc={self.rc} elapsed={self.elapsed:.2f}s "
              f"requests={len(self.requests)}", file=sys.stderr)

    def check_failure(self, code, sent=1):
        self.assertEqual(self.rc, code, self.diagnostic)
        self.assertNotIn("Traceback", self.diagnostic)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.wav.exists())
        saved = list(self.dir.glob("pending-*.wav"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_bytes(), self.raw)
        self.assertIn(saved[0].name, self.diagnostic)
        self.assertEqual(len(self.requests), sent)
        if sent:
            self.assertEqual(self.requests, [{"wav_path": saved[0].name}])

    def check_success(self):
        self.assertEqual(self.rc, 0, self.diagnostic)
        self.assertEqual(self.out.read_bytes(), "test 測試".encode("utf-8"))
        self.assertNotIn("測試", self.diagnostic)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.audio_seen, [self.raw])
        self.assertEqual(self.wav.read_bytes(), self.raw)
        self.assertFalse(list(self.dir.glob("pending-*.wav")))

    def test_same_delay_fixed(self):
        self.delay = 6.6
        self.run_client()
        self.check_success()

    def test_normal(self):
        self.run_client()
        self.check_success()

    def test_duplicate_reply(self):
        self.behavior = "duplicate"
        self.run_client()
        self.check_success()

    def test_silent(self):
        self.behavior = "silent"
        self.run_client(timeout=0.5)
        self.check_failure(7)
        self.assertLess(self.elapsed, 2.5)

    def test_late_result_after_new_recording(self):
        self.delay = 1
        self.run_client(timeout=0.3)
        self.check_failure(7)
        self.wav.write_bytes(b"next synthetic clip")
        self.assertTrue(self.done.wait(2))
        self.assertEqual(self.audio_seen, [self.raw])
        self.assertFalse(self.out.exists())

    def test_ping_deadline(self):
        self.behavior = "ping"
        self.run_client(timeout=0.5)
        self.check_failure(7)
        self.assertGreaterEqual(self.pings, 3)
        self.assertLess(self.elapsed, 2.5)

    def test_model_exception(self):
        self.behavior = "error"
        self.run_client()
        self.check_failure(6)

    def test_empty(self):
        self.behavior = "empty"
        self.run_client()
        self.check_failure(8)

    def test_invalid_json(self):
        self.behavior = "malformed"
        self.run_client()
        self.check_failure(8)

    def test_disconnect(self):
        self.behavior = "disconnect"
        self.run_client()
        self.check_failure(8)

    def test_connect_failure(self):
        with socket.socket() as blocked:
            blocked.bind(("127.0.0.1", 0))
            self.run_client(port=blocked.getsockname()[1], budget=0.4)
        self.check_failure(5, sent=0)
        self.assertLess(self.elapsed, 2.5)

    def test_busy_before_submission(self):
        self.out.unlink()
        self.out.mkdir()
        self.run_client()
        self.assertEqual(self.rc, 9)
        self.assertEqual(self.wav.read_bytes(), self.raw)
        self.assertEqual(self.requests, [])

    def test_output_error(self):
        self.behavior = "output_busy"
        self.run_client()
        self.out.rmdir()
        self.check_failure(9)
        self.assertFalse(list(self.dir.glob("*.tmp")))

    def test_connect_retry_before_send(self):
        client = runpy.run_path(str(CLIENT))
        sentinel = object()
        with patch.object(client["websocket"], "create_connection",
                          side_effect=[ConnectionRefusedError(), sentinel]) as connect:
            self.assertIs(client["connect_with_retry"](), sentinel)
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(self.requests, [])

if __name__ == "__main__":
    unittest.main()
