import json
import sys
import time
from contextlib import suppress
from pathlib import Path
from threading import Timer
from uuid import uuid4

import websocket
from taiwan_text import ConversionError, to_taiwan

URL = "ws://127.0.0.1:8765"
WAV = Path("rec.wav")
OUT = Path("out.txt")
CONNECT_BUDGET = 60.0
REPLY_TIMEOUT = 180.0


def connect_with_retry():
    # The server loads its model before listening. Retry only before sending.
    deadline = time.monotonic() + CONNECT_BUDGET
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        try:
            return websocket.create_connection(URL, timeout=min(6, remaining))
        except (OSError, websocket.WebSocketException):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise
            time.sleep(min(0.5, remaining))


def request_once(ws, recording):
    # A socket timeout alone restarts on partial frames and control traffic.
    def interrupt():
        with suppress(OSError):
            ws.abort()

    timer = Timer(REPLY_TIMEOUT, interrupt)
    deadline = time.monotonic() + REPLY_TIMEOUT
    timer.start()
    try:
        ws.settimeout(REPLY_TIMEOUT)
        ws.send(json.dumps({"wav_path": str(recording)}))
        reply = ws.recv()
        if time.monotonic() >= deadline:
            raise TimeoutError
        return reply
    except (OSError, websocket.WebSocketException) as exc:
        if time.monotonic() >= deadline or isinstance(exc, websocket.WebSocketTimeoutException):
            raise TimeoutError from exc
        raise
    finally:
        timer.cancel()
        timer.join()
        if ws.connected:
            with suppress(OSError, websocket.WebSocketException):
                ws.settimeout(0.25)
                ws.send_close()
        with suppress(OSError):
            ws.shutdown()


def main(*, punctuate=False):
    started = time.monotonic()
    # The recorder deletes rec.wav on the next hotkey. Keep failed jobs under
    # unique names, even if the server only opens the file after our timeout.
    recording = WAV.with_name(f"pending-{uuid4().hex}.wav")
    try:
        OUT.unlink(missing_ok=True)
        WAV.rename(recording)
    except OSError as exc:
        print("INPUT/OUTPUT NOT READY:", type(exc).__name__, "Check rec.wav before recording again.")
        return 9

    stage = "CONNECT"
    try:
        ws = connect_with_retry()
        print(f"Connected in {time.monotonic() - started:.2f}s", flush=True)
        stage = "REQUEST"
        reply = request_once(ws, recording)
        stage = "REPLY"
        data = json.loads(reply)
        if not isinstance(data, dict) or data.get("ok") is not True:
            if isinstance(data, dict) and data.get("ok") is False:
                print("SERVER ERROR")
                return 6
            raise ValueError
        text = data.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError

        stage = "CONVERSION"
        if punctuate:
            from punct_zh_light import add_punct_zh_light
            text = add_punct_zh_light(text)
        else:
            text = to_taiwan(text.strip())
        stage = "OUTPUT"
        tmp = recording.with_suffix(".tmp")
        try:
            tmp.write_text(text.strip(), encoding="utf-8")
            tmp.replace(OUT)
        finally:
            tmp.unlink(missing_ok=True)
        # Restore the normal Windows recording lifecycle on success only.
        recording.rename(WAV)
        sec = data.get("sec")
        timing = f" inference={sec:.2f}s" if isinstance(sec, (int, float)) else ""
        print(f"OK elapsed={time.monotonic() - started:.2f}s{timing}")
        return 0
    except ConversionError:
        print("CONVERSION FAIL: check OpenCC Taiwan dictionaries")
        return 10
    except (TimeoutError, websocket.WebSocketTimeoutException):
        print(f"{stage} TIMEOUT after {time.monotonic() - started:.2f}s")
        return 5 if stage == "CONNECT" else 7
    except (OSError, websocket.WebSocketException, ValueError) as exc:
        print(f"{stage} FAIL:", type(exc).__name__)
        return {"CONNECT": 5, "OUTPUT": 9}.get(stage, 8)
    finally:
        if recording.exists():
            print("Recording retained:", recording.name, "(no automatic retry)")


if __name__ == "__main__":
    sys.exit(main(punctuate="--punctuate" in sys.argv[1:]))
