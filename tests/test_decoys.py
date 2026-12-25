# -*- coding: utf-8 -*-
"""기본 위장 화면: 어떤 크기·날짜·장면에서도 그려지고, 목록·그림·작업 표시줄이 서로 맞는지."""
import os
import threading
import time
import unittest

import sandbox  # noqa: E402,F401
from PySide6.QtGui import QImage                                       # noqa: E402
from PySide6.QtWidgets import QApplication                             # noqa: E402

app = QApplication.instance() or QApplication([])
from wincover import config, decoys, widgets                           # noqa: E402
from wincover.decoys import base                                       # noqa: E402

NOW = time.strptime("2026-12-23 15:24", "%Y-%m-%d %H:%M")


class DecoysTest(unittest.TestCase):
    def test_lists_agree(self):
        kinds = [k for k, _name in decoys.KINDS]
        self.assertEqual((len(set(kinds)), set(kinds)), (len(kinds), set(decoys.DRAW)))
        for names in (decoys.DEFAULT_NAMES, decoys.EXT, decoys.STEPS, decoys.RINGS, decoys.FULL, decoys.DARK, decoys.BACKS):
            self.assertLessEqual(set(names), set(kinds))
        self.assertFalse(set(decoys.FULL) & set(decoys.DEFAULT_NAMES))         # 창이 아니면 창 이름도 없다
        for k in kinds:
            self.assertTrue(os.path.isfile(widgets.decoy_picture(k)), k)
            self.assertEqual(config.fit("decoy_image", k), k)
        for k in base.ICONS:
            self.assertFalse(base.icon(k, 16).isNull(), k)

    def test_any_size(self):
        for kind in decoys.LABELS:
            for w, h, scale in ((1, 1, 1), (3, 40, 1), (90, 25, 1), (150, 120, 1.25), (260, 700, 1), (1400, 90, 1), (900, 600, 2), (2560, 700, 1)):
                for kw in ({}, {"caption": False}, {"taskbar": True}):
                    im = decoys.draw(kind, w, h, scale, now=NOW, **kw)
                    self.assertEqual((im.width(), im.height()), (w, h), kind)

    def test_whole_screens_have_no_window(self):
        for kind in decoys.LABELS:
            a, b = decoys.draw(kind, 900, 600, now=NOW), decoys.draw(kind, 900, 600, now=NOW, taskbar=True)
            self.assertEqual(a == b, kind in decoys.FULL, kind)

    def test_scenes(self):
        """같은 장면은 늘 같은 그림이고, 다음 장면은 다르다. 너무 자주 바뀌지 않는다."""
        for kind in decoys.LABELS:
            steps = [decoys.step(kind, s) for s in range(0, 600)]
            most = 600 if kind in ("meeting", "lecture", "install") else 200       # 시계나 진행 상황이 초마다 바뀌는 것
            self.assertLessEqual(sum(a != b for a, b in zip(steps, steps[1:])), most, kind)
            one, two = steps[0], next((s for s in steps if s != steps[0]), None)
            im = decoys.draw(kind, 1000, 700, now=NOW, step=one)
            self.assertEqual(im, decoys.draw(kind, 1000, 700, now=NOW, step=one), kind)
            if two is not None:
                self.assertNotEqual(im, decoys.draw(kind, 1000, 700, now=NOW, step=two), kind)
        self.assertGreater(len(decoys.STEPS), 8)

    def test_slow_drawing(self):
        """다음 장면이 될 때까지 다 못 그리는 PC에서도 마지막으로 그린 장면은 있다."""
        done, go = threading.Event(), threading.Event()
        p = decoys.Painter(lambda _who: done.set())

        def make():
            go.wait(5)
            return QImage(4, 4, QImage.Format_RGB32)
        key = lambda n: ("excel", 4, 4, n)                              # noqa: E731
        self.assertIsNone(p.get(7, key(1), make))
        time.sleep(.05)                                                 # 1 을 그리기 시작했다
        self.assertIsNone(p.get(7, key(2), make))
        go.set()
        self.assertTrue(done.wait(5))
        self.assertIsNotNone(p.last(7, ("excel", 4, 4)))
        self.assertIsNone(p.last(7, ("word", 4, 4)))
        self.assertIsNone(p.last(8, ("excel", 4, 4)))
        p.forget(7)
        self.assertIsNone(p.last(7, ("excel", 4, 4)))

    def test_ring(self):
        """점들이 도는 자리 밖은 시각이 달라도 같다."""
        for kind in decoys.RINGS:
            r = decoys.ring_rect(kind, 800, 600, 1.0)
            ims = [decoys.draw(kind, 800, 600, now=NOW, sec=s) for s in (.6, 1.9)]
            self.assertNotEqual(ims[0].copy(r), ims[1].copy(r))
            for im in ims:
                for y in range(r.top(), r.bottom() + 1):
                    for x in range(r.left(), r.right() + 1):
                        im.setPixel(x, y, 0)
            self.assertEqual(ims[0], ims[1], kind)


if __name__ == "__main__":
    unittest.main()
