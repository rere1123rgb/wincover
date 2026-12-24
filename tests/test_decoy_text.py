# -*- coding: utf-8 -*-
"""전체 화면 위장의 글꼴: 프로그램의 글꼴을 바꾸지 않고, 작업 스레드에서도, 부팅 글꼴 파일이 없어도 그려진다."""
import threading
import time
import unittest
from unittest import mock

import sandbox  # noqa: E402,F401
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QRawFont   # noqa: E402
from PySide6.QtWidgets import QApplication                             # noqa: E402

app = QApplication.instance() or QApplication([])
from wincover import decoys                                            # noqa: E402
from wincover.decoys import realfonts                                  # noqa: E402
from wincover.decoys.base import Pen                                   # noqa: E402

NOW = time.strptime("2026-12-23 15:24", "%Y-%m-%d %H:%M")
KINDS = ("update", "bluescreen", "chkdsk", "lock", "nosignal", "colorbar", "dos")


def draw(kind):
    return decoys.draw(kind, 1280, 720, now=NOW)


def segoe(px):
    f = QFont("Segoe UI")
    f.setPixelSize(px)
    r = QRawFont.fromFont(f)
    return r.familyName(), r.styleName(), QFontMetricsF(f).horizontalAdvance("Windows 0123")


class DecoyTextTest(unittest.TestCase):
    def test_application_fonts_untouched(self):
        before = QFontDatabase.families(), segoe(31)[:2], segoe(47)
        for kind in KINDS:
            draw(kind)
        segoe(53)
        self.assertEqual((QFontDatabase.families(), segoe(31)[:2], segoe(47)), before)

    def test_same_picture_twice(self):
        for kind in KINDS:
            self.assertEqual(draw(kind), draw(kind), kind)

    def test_in_a_thread(self):
        got = {}
        t = threading.Thread(target=lambda: got.update((k, draw(k)) for k in KINDS))
        t.start()
        t.join(60)
        for kind in KINDS:
            self.assertEqual(got.get(kind), draw(kind), kind)

    def test_without_boot_fonts(self):
        with mock.patch.object(realfonts, "BOOT_DIR", sandbox.os.path.join(sandbox._dir, "none")):
            for kind in ("bluescreen", "chkdsk"):
                im = draw(kind)
                self.assertGreater(len({im.pixel(x, y) for x in range(0, 1280, 3) for y in range(0, 720, 3)}), 2, kind)
            boot = realfonts.width("boot", "다시 시작해야 합니다", 100)
        f = QFont("Malgun Gothic")
        f.setPixelSize(100)
        full = QFontMetricsF(f).horizontalAdvance("다시 시작해야 합니다")
        self.assertAlmostEqual(boot / full, 1, delta=.05)

    def test_fallback_letters_stay_in_their_width(self):
        """부팅 글꼴에 없는 글자를 대신 그려도 잰 너비를 넘지 않아 옆 글자와 겹치지 않는다."""
        t = "달" * 10
        im = QImage(1200, 160, QImage.Format_RGB32)
        im.fill(0xff000000)
        q = QPainter(im)
        realfonts.text(Pen(q, 1.0), 10, 80, t, 100, "#ffffff", "boot")
        q.end()
        right = max(x for x in range(1200) for y in range(0, 160, 2) if im.pixel(x, y) != 0xff000000)
        self.assertLessEqual(right, 10 + realfonts.width("boot", t, 100) + 2)


if __name__ == "__main__":
    unittest.main()
