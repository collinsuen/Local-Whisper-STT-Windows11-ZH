"""Exercise the real message handler with a fake model and synthetic WAV."""
import io
from pathlib import Path
from contextlib import redirect_stdout
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
import wave

import dictation
import gpu_test_client
import whisper_server as server


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "dictation/run-123-20260101010101-456/1.wav"
        self.path.parent.mkdir(parents=True)
        with wave.open(str(self.path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(bytes(3200))
        self.model = Mock()
        self.model.transcribe.return_value = {"text": "測試"}
        self.endpoint = server.WebsocketServer(host="127.0.0.1", port=0)
        self.addCleanup(self.endpoint.server_close)
        self.assertNotEqual(self.endpoint.port, 8765)
        self.endpoint.set_fn_message_received(server.handler(self.model, "cpu"))
        thread = threading.Thread(target=self.endpoint.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.endpoint.shutdown)
        for mocked in (patch.object(server, "ROOT", self.root),
                       patch.object(gpu_test_client, "URL", f"ws://127.0.0.1:{self.endpoint.port}")):
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_round_trip(self):
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(dictation.recognize(self.path), "測試。")
        self.assertNotIn("測試", output.getvalue())
        self.model.transcribe.assert_called_once_with(str(self.path), language="Chinese", fp16=False)

    def test_model_failure(self):
        self.model.transcribe.side_effect = RuntimeError("private detail")
        with redirect_stdout(io.StringIO()) as output, self.assertRaises(ValueError):
            dictation.recognize(self.path)
        self.assertNotIn("private detail", output.getvalue())
        self.model.transcribe.assert_called_once()

    def test_other_file_is_rejected(self):
        other = self.root / "other.wav"
        other.write_bytes(b"synthetic")
        with redirect_stdout(io.StringIO()), self.assertRaises(ValueError):
            dictation.recognize(other)
        self.model.transcribe.assert_not_called()

    def test_single_clip_names(self):
        for name in ["rec.wav", "pending-" + "a" * 32 + ".wav"]:
            path = self.root / name
            path.write_bytes(b"synthetic")
            self.assertEqual(server.local_recording(name), str(path))


if __name__ == "__main__":
    unittest.main()
