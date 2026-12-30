"""Only synthetic strings, fake server replies and temporary files."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from queue import Queue
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, patch

import dictation
import gpu_test_client as client
import punct_zh_light as punctuation
import taiwan_text as tw


def response(text):
    return json.dumps({"ok": True, "text": text})


class TaiwanText(unittest.TestCase):
    def test_reported_example(self):
        self.assertEqual(tw.to_taiwan("我要怎么使用"), "我要怎麼使用")
        self.assertEqual(punctuation.add_punct_zh_light("我要怎么使用？"), "我要怎麼使用？")

    def test_context(self):
        self.assertEqual(tw.to_taiwan("头发、发展、皇后、以后、干杯、干净、面条、公里、里面"),
                         "頭髮、發展、皇后、以後、乾杯、乾淨、麵條、公里、裡面")

    def test_mixed_and_terminology(self):
        self.assertEqual(tw.to_taiwan("頭发、發展、網络、软件、数据库、打印机、鼠标、互联网、文件夹、服务器、硬盘、程序代码"),
                         "頭髮、發展、網路、軟體、資料庫、印表機、滑鼠、網際網路、資料夾、伺服器、硬碟、程式碼")

    def test_existing_traditional(self):
        text = "我支持你。這份文件已經存檔了！臺灣的軟體與滑鼠，輸入中文。"
        self.assertEqual(punctuation.add_punct_zh_light(text), text)
        self.assertEqual(tw.to_taiwan(tw.to_taiwan(text)), text)

    def test_literals(self):
        text = '请看 https://example.org/怎么?q=输入&n=3.14，执行 `echo 简体`！'
        self.assertEqual(punctuation.add_punct_zh_light(text),
                         '請看 https://example.org/怎么?q=输入&n=3.14，執行 `echo 简体`！')
        for command in ('git commit -m "测试  A!"', 'python demo.py --name=简体',
                        'Get-Content "资料夹/测试.txt"', 'curl https://example.org/测试',
                        'npm run test -- --name="输入法"', 'echo 测试'):
            self.assertEqual(punctuation.add_punct_zh_light(command), command)

    def test_mixed_prose(self):
        self.assertEqual(punctuation.add_punct_zh_light("Python 3.10 怎么使用？Win+H、Ctrl+Alt+Space，v1.2.3！"),
                         "Python 3.10 怎麼使用？Win+H、Ctrl+Alt+Space，v1.2.3！")
        self.assertEqual(tw.to_taiwan("我支持你，不支持猜测。"), "我支持你，不支持猜測。")

    def test_split(self):
        self.assertEqual("".join(tw.to_taiwan(x) for x in ["我要怎", "么使用"]), "我要怎麼使用")

    def test_no_silent_fallback(self):
        tw._converters.cache_clear()
        try:
            with patch.dict(sys.modules, {"opencc": None}), self.assertRaises(tw.ConversionError):
                tw.to_taiwan("怎么")
        finally:
            tw._converters.cache_clear()
        with patch.object(tw, "_converters", return_value=(Mock(convert=lambda x: ""), None)), \
                self.assertRaises(tw.ConversionError):
            tw.to_taiwan("怎么")


class OutputBoundaries(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "out.txt"
        self.wav = self.root / "rec.wav"
        for mocked in (patch.object(client, "WAV", self.wav), patch.object(client, "OUT", self.out),
                       patch.object(punctuation, "OUT", self.out), patch.object(client, "connect_with_retry"),
                       patch.object(dictation.websocket, "create_connection")):
            mocked.start()
            self.addCleanup(mocked.stop)

    def consume(self, replies):
        jobs = Queue()
        for i in range(1, len(replies) + 1):
            wav = self.root / f"{i}.wav"
            wav.write_bytes(b"synthetic")
            jobs.put(wav)
        closed, failed = Event(), Event()
        closed.set()
        with patch.object(client, "request_once", side_effect=list(map(response, replies))) as sent:
            dictation.consume(jobs, closed, failed, dictation.recognize)
        self.assertFalse(failed.is_set())
        self.assertEqual(sent.call_count, len(replies))

    def test_focus_held_numbered_files_already_converted(self):
        with patch.object(punctuation, "to_taiwan", wraps=tw.to_taiwan) as convert:
            self.consume(["怎么使用？", "软件开发", "怎么使用？"])
            for n, text in enumerate(["怎麼使用？", "軟體開發。", "怎麼使用？"], 1):
                path = self.root / f"{n}.txt"
                self.assertEqual(path.read_bytes(), text.encode("utf-8"))
                path.rename(path.with_suffix(".sending"))
            self.assertEqual(convert.call_count, 3)
        self.assertFalse(list(self.root.glob("*.wav")))

    def test_failed_segment_then_recovery(self):
        with patch.object(punctuation, "to_taiwan",
                          side_effect=[tw.ConversionError(), "下一段"]):
            self.consume(["怎么", "下一段"])
        self.assertTrue((self.root / "1.err").exists())
        self.assertEqual((self.root / "1.wav").read_bytes(), b"synthetic")
        self.assertFalse((self.root / "1.txt").exists())
        self.assertEqual((self.root / "2.txt").read_text(encoding="utf-8"), "下一段。")

    def test_single_and_combined(self):
        for punctuate, expected in [(False, "我要怎麼使用"), (True, "我要怎麼使用。")]:
            self.wav.write_bytes(b"synthetic")
            with patch.object(client, "request_once", return_value=response("我要怎么使用")), \
                    patch.object(client, "to_taiwan", wraps=tw.to_taiwan) as raw, \
                    patch.object(punctuation, "to_taiwan", wraps=tw.to_taiwan) as cooked, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(client.main(punctuate=punctuate), 0)
                self.assertEqual(raw.call_count + cooked.call_count, 1)
            self.assertEqual(self.out.read_text(encoding="utf-8"), expected)

    def test_single_error(self):
        self.wav.write_bytes(b"synthetic")
        self.out.write_text("stale", encoding="utf-8")
        with patch.object(client, "request_once", return_value=response("怎么")), \
                patch.object(tw, "_converters", side_effect=RuntimeError), \
                redirect_stdout(io.StringIO()) as captured:
            self.assertEqual(client.main(), 10)
        self.assertNotIn("怎么", captured.getvalue())
        self.assertFalse(self.out.exists())
        self.assertEqual(len(list(self.root.glob("pending-*.wav"))), 1)

    def test_standalone_punctuation(self):
        self.out.write_text("怎么使用这个软件？", encoding="utf-8")
        punctuation.main()
        self.assertEqual(self.out.read_text(encoding="utf-8"), "怎麼使用這個軟體？")


if __name__ == "__main__":
    unittest.main()
