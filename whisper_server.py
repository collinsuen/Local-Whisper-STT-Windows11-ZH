"""Loopback-only Whisper worker for the Windows dictation client."""
import json
from pathlib import Path
import re
from threading import Lock
import time

from websocket_server import WebsocketServer

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8765
MODEL_NAME = "medium"


def local_recording(value):
    candidate = ROOT / value
    name = candidate.relative_to(ROOT).as_posix()
    if not re.fullmatch(r"(?:rec|pending-[0-9a-f]{32}|dictation/run-[0-9-]+/[0-9]+)\.wav", name):
        raise ValueError("Unexpected audio path")
    path = candidate.resolve(strict=True)
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError("Missing recording")
    return str(path)


def handler(model, device):
    lock = Lock()

    def on_message(client, server, message):
        try:
            path = local_recording(json.loads(message)["wav_path"])
            start = time.monotonic()
            with lock:
                result = model.transcribe(path, language="Chinese", fp16=(device == "cuda"))
            elapsed = round(time.monotonic() - start, 2)
            reply = {"ok": True, "text": (result.get("text") or "").strip(), "sec": elapsed}
            print(f"Completed in {elapsed}s", flush=True)
        except Exception as exc:
            print("Transcription failed:", type(exc).__name__, flush=True)
            reply = {"ok": False, "error": type(exc).__name__}
        try:
            server.send_message(client, json.dumps(reply))
        except OSError:
            print("Client disconnected", flush=True)

    return on_message


def main():
    import torch
    import whisper

    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Loading Whisper {MODEL_NAME} on {device}...", flush=True)
    model = whisper.load_model(MODEL_NAME, device=device)
    server = WebsocketServer(host=HOST, port=PORT)
    server.set_fn_message_received(handler(model, device))
    print(f"READY ws://{HOST}:{PORT} (Ctrl+C to stop)", flush=True)
    server.run_forever()


if __name__ == "__main__":
    main()
