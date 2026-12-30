"""Synthetic speech envelope, fake microphone and fake server. No real devices."""
from pathlib import Path
import os
import struct
import sys
import tempfile
from threading import Event, Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import wave

import dictation as d

SILENT = bytes(d.FRAME * 2)
VOICE = struct.pack("<hh", 1700, -1700) * (d.FRAME // 2)


class FakeMic:
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.closed = self.active = False
        self.stopped = Event()

    def __call__(self, **config):
        self.callback = config["callback"]
        return self

    def start(self):
        self.active = True

        def feed():
            for chunk in self.chunks:
                if not self.active:
                    return
                self.callback(chunk, d.FRAME, None, None)
                time.sleep(0.001)
            self.stopped.set()

        self.thread = Thread(target=feed, daemon=True)
        self.thread.start()

    def abort(self):
        self.active = False

    def close(self):
        self.closed = True
        self.thread.join(1)


class Continuous(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "run-test"
        self.folder.mkdir()

    def test_long_silence(self):
        segmenter = d.Segmenter()
        for _ in range(60 * 60 * 50):
            self.assertIsNone(segmenter.push(SILENT))
        self.assertEqual(len(segmenter.pre), 15)
        self.assertFalse(segmenter.frames)
        for _ in range(20):
            segmenter.push(VOICE)
        self.assertTrue(segmenter.flush().endswith(VOICE * 20))

    def test_continuous_no_overlap(self):
        segmenter = d.Segmenter()
        clips = []
        for _ in range(2 * d.MAX_FRAMES + 37):
            clip = segmenter.push(VOICE)
            if clip:
                clips.append(clip)
        clips.append(segmenter.flush())
        self.assertEqual(len(clips), 3)
        self.assertEqual(b"".join(clips), VOICE * (2 * d.MAX_FRAMES + 37))
        self.assertIsNone(segmenter.flush())

    def test_pauses_order_final_tail_and_failure(self):
        mic = FakeMic((([VOICE] * 10 + [SILENT] * d.PAUSE) * 2) + [VOICE] * 13)
        requests = []

        def transcribe(path):
            with wave.open(str(path)) as stream:
                self.assertEqual(stream.getframerate(), d.RATE)
            requests.append(path.name)
            if path.name == "2.wav":
                raise RuntimeError("simulated outage")
            return "same"

        d.listen(self.folder, mic.stopped.is_set, mic, transcribe)
        self.assertTrue(mic.closed)
        self.assertEqual(requests, ["1.wav", "2.wav", "3.wav"])
        self.assertEqual({p.name for p in self.folder.iterdir()},
                         {"done", "1.txt", "2.wav", "2.err", "3.txt"})

    def test_stop_before_speech(self):
        mic = FakeMic([SILENT] * 20)
        d.listen(self.folder, mic.stopped.is_set, mic, lambda path: "unexpected")
        self.assertTrue(mic.closed)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["done"])

    def test_stop_releases_before_response(self):
        mic = FakeMic([VOICE] * 15 + [SILENT] * d.PAUSE + [VOICE] * 10)
        started, release = Event(), Event()

        def slow(path):
            started.set()
            release.wait(3)
            return "ok"

        worker = Thread(target=d.listen, args=(self.folder, mic.stopped.is_set, mic, slow))
        worker.start()
        try:
            self.assertTrue(started.wait(2))
            self.assertTrue(mic.stopped.wait(1))
            time.sleep(0.15)
            self.assertTrue(mic.closed)
            self.assertTrue(worker.is_alive())
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertTrue((self.folder / "2.txt").exists())

    def test_storage_guard(self):
        old = self.folder.parent / "run-previous"
        old.mkdir()
        for i in range(d.MAX_FILES):
            (old / f"{i}.wav").touch()
        with self.assertRaises(RuntimeError):
            d.listen(self.folder, lambda: False, self.fail)
        self.assertEqual(len(list(old.iterdir())), d.MAX_FILES)

    def test_service_errors_no_resend(self):
        for reply in ['{"ok":false}', '{"ok":true,"text":" "}', 'bad']:
            with patch.object(d.websocket, "create_connection"), \
                    patch.object(d.client, "request_once", return_value=reply) as submit:
                with self.assertRaises(ValueError):
                    d.recognize(self.folder / "demo.wav")
                submit.assert_called_once()

    def test_explicit_start_required(self):
        with patch.object(sys, "argv", ["dictation.py"]):
            self.assertEqual(d.main(), 2)

    def test_controller_safety(self):
        src = Path(__file__).with_name("whisper_main.ahk").read_text(encoding="utf-8")
        self.assertEqual(src.count("SendInput,"), 1)
        self.assertNotIn("Clipboard", src)
        self.assertNotIn("WinActivate", src)
        self.assertNotIn("#h::", src.lower())
        self.assertLess(src.index("^!Space::"), src.index("Run,"))
        self.assertLess(src.index("FileMove,"), src.index("SendInput,"))
        self.assertIn("SameField(target, app, field)", src)
        self.assertIn('DllCall("SetEvent"', src)

    @unittest.skipUnless(sys.platform == "win32", "Windows event")
    def test_named_stop_event(self):
        import ctypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.CreateEventW.restype = ctypes.c_void_p
        name = "run-test-" + str(os.getpid())
        session = self.folder / "dictation" / name
        session.mkdir(parents=True)
        handle = ctypes.c_void_p(kernel.CreateEventW(None, True, False, "Local\\Whisper-" + name))
        self.assertTrue(handle.value)
        self.addCleanup(kernel.CloseHandle, handle)
        called = []
        def simulate(folder, stopped, stream):
            called.append(stopped())
            kernel.SetEvent(handle)
            called.append(stopped())
        with patch.object(d, "__file__", str(self.folder / "dictation.py")), \
                patch.object(sys, "argv", ["test", str(os.getpid()), str(session)]), \
                patch.dict(sys.modules, {"sounddevice": SimpleNamespace(RawInputStream=None)}), \
                patch.object(d, "listen", simulate):
            self.assertEqual(d.main(), 0)
        self.assertEqual(called, [False, True])


if __name__ == "__main__":
    unittest.main()
