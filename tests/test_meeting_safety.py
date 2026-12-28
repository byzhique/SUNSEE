import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QSignalSpy

import meeting_recorder as recorder


class MeetingSafety(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = recorder.MeetingRecorder(self.root, Mock(), Mock(vad_path=None), Mock(), dict)
        self.app.session_id = "A"
        self.app.entries = [("10:00", "我", "开始")]

    def test_async_minutes(self):
        qt = QApplication.instance() or QApplication([])
        self.app.get_cfg = lambda: {"llm": {"active_provider": "local",
            "local": {"base_url": "http://localhost", "model": "test"}}}
        self.app.entries.append(("10:01", "我", "说" * 25000 + "按期交付"))
        ready = QSignalSpy(self.app.minutes_ready)
        with patch.object(recorder.httpx, "Client") as client:
            post = client.return_value.__enter__.return_value.post
            post.return_value.json.return_value = {"choices": [{"message": {"content": "按期交付"}}]}
            self.app.generate_minutes_async()
            self.assertEqual(self.app.get_state(), "summarizing")
            self.assertIsNone(self.app.load_archive("B"))
            if not ready.count():
                self.assertTrue(ready.wait(3000))
            self.assertEqual(post.call_count, 3)
        self.assertEqual(self.app.get_state(), "idle")
        self.assertEqual(self.app.load_archive("A")["minutes"], "按期交付")

    def test_stale_summary(self):
        self.app._summary_id = 2
        self.app._finish_summary(1, "A", True, "过期")
        self.app._finish_summary(2, "B", True, "其他会议")
        self.assertEqual(self.app.minutes_text, "")
        self.app._finish_summary(2, "A", True, "完成")
        saved = json.loads((self.root / "meetings/A.json").read_text(encoding="utf8"))
        self.assertEqual(saved["minutes"], "完成")

    def test_switch_blocked(self):
        self.app._summary_pending = True
        self.app.start(clear_previous=True)
        self.assertEqual(self.app.session_id, "A")
        self.assertEqual(self.app.get_state(), "summarizing")

    def test_replace_failure(self):
        path = self.root / "old.json"
        path.write_text("{}")
        with patch.object(recorder.os, "replace", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                recorder._atomic_save(path, {"minutes": "new"})
        self.assertEqual(path.read_text(), "{}")
        self.assertEqual(list(self.root.glob("tmp*")), [])

    def test_long_input(self):
        source = "开场\n" * 10000 + "甲" * 26000 + "最后决定"
        calls = []

        def request(prompt, text):
            calls.append(text)
            return text[-4:]

        self.assertEqual(recorder._summarize(source, request), "最后决定")
        self.assertEqual("".join(calls[:-1]), source)
        self.assertTrue(all(len(part) <= 24000 for part in calls))

    def test_mac_channel(self):
        sink = Mock()
        stream = recorder._SystemLoopbackStream(sink)
        device = {"name": "BlackHole 2ch", "max_input_channels": 2, "default_samplerate": 48000}
        with patch.object(recorder.sys, "platform", "darwin"), \
                patch.object(recorder.sd, "query_devices", return_value=[device]), \
                patch.object(recorder.sd, "InputStream") as audio:
            self.assertTrue(stream.start())
            audio.call_args.kwargs["callback"](np.ones((960, 2)), 960, None, None)
            self.assertEqual(sink.call_args.args[0].shape, (320,))
            stream.stop()
            audio.return_value.close.assert_called_once()
