# -*- coding: utf-8 -*-
"""진단 정보: 필요한 것은 있고, 누구의 PC에서 무엇을 가리는지는 없는가."""
import copy
import os
import tempfile
import unittest
from unittest import mock

import sandbox  # noqa: E402,F401
from wincover import config, report  # noqa: E402

LOG = """2026-12-01 10:00:00 start build=202612010000
2026-12-01 10:00:01 add: [kakaotalk.exe]
2026-12-01 10:00:02 add dialog: [비밀 메신저.exe]
2026-12-01 10:00:03 unhandled
Traceback (most recent call last):
  File "wincover\\gui.py", line 12, in refresh
  File "C:\\Users\\홍 길동\\AppData\\Local\\Programs\\Python\\Python310\\lib\\json.py", line 3, in load
PermissionError: [Errno 13] Permission denied: 'C:\\\\Users\\\\홍 길동\\\\일기장.png'
2026-12-01 10:00:04 preview: \\\\서버\\인사\\급여.png | https://github.com/x/y (홍 길동)
"""


BASE = dict(special=None, lab=None, full_monitor=False, enabled=True)
COVERS = [dict(BASE, id=1, kind="window", label="사직서 - 한글"), dict(BASE, id=2, kind="window", label="급여", enabled=False),
          dict(BASE, id=3, kind="panel", label="영역 1"), dict(BASE, id=4, kind="panel", label="모니터 1", full_monitor=True),
          dict(BASE, id=5, kind="panel", label="x", special="panic")]


class ReportTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        for name, value in (("LOG_PATH", os.path.join(d, "wincover.log")), ("UPDATE_DIR", d)):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(report, "_user", return_value="홍 길동")
        p.start()
        self.addCleanup(p.stop)
        with open(config.LOG_PATH, "w", encoding="utf-8") as f:
            f.write(LOG)
        self.cfg = copy.deepcopy(config.DEFAULTS)

    def text(self, **cfg):
        self.cfg.update(cfg)
        return report.text(self.cfg, [(3840, 2160, 2.0), (1920, 1080, 1.0)], COVERS, "켜짐")

    def test_nothing_private(self):
        t = self.text(cover_text="내 비밀", title_keywords=["통장"], auto_apps=["diary.exe"], own_name_text="회의록", image="D:\\가족\\사진.jpg",
                      title_text="매출.xlsx", decoy_exe="secret.exe", presets={"나만의 이름": {}})
        for word in ("홍", "길동", "일기장", "kakaotalk", "메신저", "사직서", "급여", "서버", "비밀", "통장", "diary", "회의록", "가족", "매출", "secret",
                     "나만의"):
            self.assertNotIn(word, t)

    def test_what_is_needed(self):
        t = self.text(strength=77, cover_mode="near", hotkey="Ctrl+Alt+X", title_keywords=["a", "b"])
        for word in ("3840x2160 200%, 1920x1080 100%", "창 2개(켜짐 1)", "영역 1개(켜짐 1)", "모니터 1개(켜짐 1)", "strength=77", "cover_mode=near",
                     "hotkey=Ctrl+Alt+X", "title_keywords=2개", "start build=202612010000", 'File "wincover\\gui.py", line 12', "…\\json.py",
                     "PermissionError: [Errno 13]", "https://github.com/x/y", "Windows 1"):
            self.assertIn(word, t)
        self.assertNotIn("gray", t)         # 처음 값 그대로인 것은 적지 않는다

    def test_only_the_end_of_a_long_log(self):
        with open(config.LOG_PATH, "w", encoding="utf-8") as f:
            f.writelines("2026-12-01 10:00:00 line %d\n" % i for i in range(5000))
        t = self.text()
        self.assertIn("line 4999", t)
        self.assertNotIn("line 4000\n", t)
        self.assertLess(len(t), 6000)

    def test_quotes_in_a_path(self):
        for text, want in (("open \"C:\\Users\\O'Neil\\일기.txt\" failed", 'open "…" failed'), ("'C:\\Users\\kim\\a.txt': no", "'…': no"),
                           ("File \"C:\\Users\\O'Neil\\lib\\json.py\", line 3", 'File "…\\json.py", line 3'), ("D:/사진/O'Neil", "…'Neil")):
            self.assertEqual(report.hide(text), want)

    def test_without_a_log(self):
        os.remove(config.LOG_PATH)
        self.assertNotIn("[기록]", self.text())


if __name__ == "__main__":
    unittest.main()
