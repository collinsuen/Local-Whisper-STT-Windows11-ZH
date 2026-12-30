"""Push once to listen, again to stop. Requires a live hotkey controller."""
from collections import deque
import ctypes
import json
from pathlib import Path
from queue import Empty, Full, Queue
import sys
from threading import Event, Thread
import time
import wave

import websocket
import gpu_test_client as client
from punct_zh_light import add_punct_zh_light

RATE = 16000
FRAME = 320                      # 20 ms, signed 16-bit mono
PAUSE = 40                       # 800 ms
MAX_FRAMES = 1200                # 24 seconds
MAX_FILES = 64                   # Includes unresolved files from earlier sessions
BACKLOG = 6


class Segmenter:
    def __init__(self):
        self.pre = deque(maxlen=15)
        self.frames = []
        self.quiet = self.voiced = 0
        self.floor = 65.0
        self.continuing = False

    def push(self, block):
        samples = memoryview(block).cast("h")
        energy = sum(v * v for v in samples) / len(samples)
        loud = energy >= max(220, 3 * self.floor) ** 2
        if not self.frames and not self.continuing:
            self.pre.append(block)
            if not loud:
                self.floor = min(350, self.floor * 0.98 + energy ** 0.5 * 0.02)
            self.voiced = self.voiced + 1 if loud else 0
            if self.voiced < 3:
                return
            self.frames = list(self.pre)
            self.pre.clear()
        else:
            self.frames.append(block)
        self.continuing = False
        self.quiet = 0 if loud else self.quiet + 1
        if loud:
            self.voiced += 1
        if self.quiet >= PAUSE:
            return self.flush()
        if len(self.frames) >= MAX_FRAMES:
            clip = self.flush()
            self.continuing = True
            return clip

    def flush(self):
        clip = b"".join(self.frames) if self.voiced else None
        self.frames.clear()
        self.pre.clear()
        self.quiet = self.voiced = 0
        self.continuing = False
        return clip


def recognize(path):
    # One request per clip. A failed connection does not hold the microphone.
    ws = websocket.create_connection(client.URL, timeout=4)
    reply = json.loads(client.request_once(ws, path))
    text = reply.get("text")
    if reply.get("ok") is not True or not isinstance(text, str) or not text.strip():
        raise ValueError("No usable result")
    return add_punct_zh_light(text)


def consume(jobs, closed, failed, transcribe):
    while not closed.is_set() or not jobs.empty():
        try:
            path = jobs.get(timeout=0.1)
        except Empty:
            continue
        try:
            try:
                text = transcribe(path)
            except Exception:
                # Preserve this WAV. Never retry an ambiguous transmission.
                path.with_suffix(".err").touch()
                continue
            tmp = path.with_suffix(".part")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path.with_suffix(".txt"))
            path.unlink()
        except OSError:
            failed.set()
            return
        finally:
            jobs.task_done()


def capture(open_stream, stop, emit, active):
    packets = Queue(maxsize=100)
    overflow = Event()

    def callback(data, frames, timing, status):
        if status:
            overflow.set()
        try:
            packets.put_nowait(bytes(data))
        except Full:
            overflow.set()

    segmenter = Segmenter()
    stream = open_stream(samplerate=RATE, channels=1, dtype="int16",
                         blocksize=FRAME, callback=callback)
    try:
        if stop():
            return
        stream.start()
        active.touch()
        while not stop() and not overflow.is_set():
            if not stream.active:
                raise RuntimeError("Input stopped")
            try:
                clip = segmenter.push(packets.get(timeout=0.02))
            except Empty:
                continue
            if clip:
                emit(clip)
    finally:
        try:
            stream.abort()
        finally:
            stream.close()
            active.unlink(missing_ok=True)
        # Close the device before draining the small callback buffer.
        while not packets.empty():
            clip = segmenter.push(packets.get_nowait())
            if clip:
                emit(clip)
        tail = segmenter.flush()
        if tail:
            emit(tail)
    if overflow.is_set():
        raise RuntimeError("Audio input overflow")


def slots(folder):
    return sum(p.suffix in {".wav", ".txt", ".part", ".sending"}
               for p in folder.iterdir())


def listen(folder, stopped, open_stream, transcribe=recognize):
    jobs = Queue(maxsize=BACKLOG + 4)
    closed, failed = Event(), Event()
    active, paused = folder / "listening", folder / "paused"
    remaining = MAX_FILES
    for old in folder.parent.glob("run-*"):
        if old != folder and old.is_dir():
            remaining -= slots(old)
    if remaining < 4:
        raise RuntimeError("Resolve saved clips first")

    serial = 0
    pressure = Event()

    def emit(clip):
        nonlocal serial
        serial += 1
        path = folder / f"{serial}.wav"
        with wave.open(str(path), "wb") as output:
            output.setparams((1, 2, RATE, 0, "NONE", ""))
            output.writeframes(clip)
        jobs.put_nowait(path)
        if congested():
            pressure.set()

    def congested():
        return jobs.qsize() >= BACKLOG or slots(folder) >= remaining - 3

    worker = Thread(target=consume, args=(jobs, closed, failed, transcribe))
    worker.start()
    try:
        while not stopped() and not failed.is_set():
            if congested():
                paused.touch()
                if not jobs.unfinished_tasks and len(list(folder.glob("*.wav"))) >= remaining - 3:
                    raise RuntimeError("Resolve saved clips first")
                time.sleep(0.1)
                continue
            paused.unlink(missing_ok=True)
            # Avoid scanning the disk on every audio frame.
            pressure.clear()
            capture(open_stream, lambda: stopped() or failed.is_set() or pressure.is_set(),
                    emit, active)
    finally:
        paused.unlink(missing_ok=True)
        closed.set()
        worker.join()
    if failed.is_set():
        raise RuntimeError("Cannot publish result")
    (folder / "done").touch()


def main():
    if len(sys.argv) != 3 or sys.platform != "win32":
        return 2
    parent = int(sys.argv[1])
    folder = Path(sys.argv[2]).resolve()
    root = Path(__file__).resolve().parent / "dictation"
    if folder.parent != root or not folder.name.startswith("run-") or not folder.is_dir():
        return 2
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = kernel.OpenEventW.restype = ctypes.c_void_p
    proc = kernel.OpenProcess(0x100000, False, parent)
    signal = kernel.OpenEventW(0x100000, False, "Local\\Whisper-" + folder.name)
    if not proc or not signal:
        return 2
    handles = (ctypes.c_void_p * 2)(proc, signal)

    def stopped():
        return kernel.WaitForMultipleObjects(2, handles, False, 0) != 258

    try:
        if stopped():
            return 0
        import sounddevice
        listen(folder, stopped, sounddevice.RawInputStream)
    except Exception:
        (folder / "fault").touch()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
