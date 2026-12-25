# -*- coding: utf-8 -*-
"""켤 때 기다리는 시간을 줄이려고 미리 만들어 두거나 함께 하는 것들이 어긋나지 않는지 본다."""
import copy
import os
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PIL import Image, ImageChops                                   # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from wincover import config, engine, iconart, ownicons, shell       # noqa: E402

app = QApplication.instance() or QApplication([])


class IconFileTest(unittest.TestCase):
    def test_same_as_drawn(self):
        """iconart 를 고치면 dev/make_icons.py 로 파일도 다시 만들어야 한다."""
        for name, on in (("wincover.ico", True), ("wincover_off.ico", False)):
            with Image.open(config.asset_path("assets/" + name)) as ico:
                self.assertEqual(ico.info["sizes"], {(n, n) for n in (16, 20, 24, 32, 48, 64, 128, 256)})
                for n, _ in sorted(ico.info["sizes"]):
                    for back in ("black", "white"):         # 투명한 자리의 색은 Pillow 버전마다 달라서 보이는 색으로 견준다
                        a, b = (Image.alpha_composite(Image.new("RGBA", (n, n), back), im) for im in
                                (ico.ico.getimage((n, n)).convert("RGBA"), iconart.draw(n, on)))
                        self.assertLess(max(hi for _, hi in ImageChops.difference(a, b).getextrema()), 4, (name, n, back))

    def test_without_the_files(self):
        ownicons.make_icon.cache_clear()
        self.addCleanup(ownicons.make_icon.cache_clear)
        with mock.patch.object(ownicons, "asset_path", lambda n: os.path.join(config.DATA_DIR, "없음", n)):
            self.assertFalse(ownicons.make_icon(True).pixmap(16, 16).isNull())


class AutostartTest(unittest.TestCase):
    def test_follows_the_folder(self):
        """프로그램 폴더를 옮기면 자동 실행 값을 고친다. 자동 실행을 안 쓰면 만들지 않는다."""
        for now, n in (('"C:\\old\\WinCover.exe" --tray', 1), ('"C:\\new\\WinCover.exe" --tray', 0), (None, 0)):
            with mock.patch.multiple(shell, _run_value=lambda: now, _run_command=lambda: '"C:\\new\\WinCover.exe" --tray', _mine=lambda: []), \
                    mock.patch.object(shell.sys, "frozen", True, create=True), mock.patch.object(shell.winreg, "OpenKey", mock.MagicMock()), \
                    mock.patch.object(shell.winreg, "SetValueEx") as put:
                shell.heal()
            self.assertEqual([c.args[1:] for c in put.call_args_list], [(shell.APP_ID, 0, shell.winreg.REG_SZ, '"C:\\new\\WinCover.exe" --tray')] * n)


class LaunchTest(unittest.TestCase):
    def setUp(self):
        self.go, self.eng = threading.Event(), engine.Engine(copy.deepcopy(config.DEFAULTS))
        self.addCleanup(self.go.set)

        def run():
            self.go.wait(5)
            self.eng.ready.set()
        self.eng.run = run

    def test_does_not_wait(self):
        t = time.perf_counter()
        self.eng.launch()
        self.assertLess(time.perf_counter() - t, 1)
        self.assertFalse(self.eng.ready.is_set())
        self.go.set()
        self.assertTrue(self.eng.ready.wait(5))

    def test_start_waits_until_ready(self):
        threading.Timer(.2, self.go.set).start()
        self.eng.start()
        self.assertTrue(self.eng.ready.is_set())


if __name__ == "__main__":
    unittest.main()
