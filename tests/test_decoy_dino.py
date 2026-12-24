# -*- coding: utf-8 -*-
"""인터넷 끊김 2 의 공룡 게임: 부딪히지 않고, 시각이 같으면 같은 그림이며, 움직이는 부분만 다시 그려도 통째로 그린 것과 같은가."""
import time
import unittest

import sandbox  # noqa: E402,F401
from PySide6.QtGui import QColor, QImage, QPainter                     # noqa: E402
from PySide6.QtWidgets import QApplication                             # noqa: E402

app = QApplication.instance() or QApplication([])
from wincover import decoys                                            # noqa: E402
from wincover.decoys import dino                                       # noqa: E402

NOW = time.strptime("2026-12-23 15:24", "%Y-%m-%d %H:%M")


def cells(name):
    """그림의 점들의 (x, y) (px)."""
    return [(2 * x, 2 * y) for y, row in enumerate(dino.ART[name]) for x, c in enumerate(row) if c == "#"]


class DinoTest(unittest.TestCase):
    def test_never_collides(self):
        art = {name: cells(name) for name in dino.ART}
        met = set()
        for i in range(3700 * 30):
            seen = dino.scene(i / 30)
            (me, mx, my), = [s for s in seen if s[0] in ("stand", "run1", "run2")]
            for name, x, y in seen:
                if name.rstrip("0123456789") not in ("small", "large", "bird") or not -100 < x - mx < 60:
                    continue
                if x + 2 * len(dino.ART[name][0]) <= mx or x >= mx + 44:
                    continue
                met.add(("bird" if name.startswith("bird") else name, me == "stand"))
                for ax, ay in art[me]:
                    for bx, by in art[name]:
                        if abs(mx + ax - x - bx) < 2 and abs(my + ay - y - by) < 2:
                            self.fail("%s 에 부딪힘: %.2f 초" % (name, i / 30))
        for name in ("small1", "small3", "large3"):
            self.assertIn((name, True), met)
        self.assertLessEqual({("bird", True), ("bird", False)}, met)        # 뛰어넘기도, 밑으로 지나가기도

    def test_distance(self):
        for sec in (0, 1, 179.9, 180.1, 5000):
            self.assertAlmostEqual(dino.time_of(dino.distance(sec)), sec, 6)

    def test_same_second_same_picture(self):
        for sec in (0, 7.3, 250, 36000):
            self.assertEqual(dino.scene(sec), dino.scene(sec))
            self.assertEqual(decoys.draw("dino", 900, 600, now=NOW, sec=sec), decoys.draw("dino", 900, 600, now=NOW, sec=sec))
        self.assertEqual(decoys.step("dino", 1000), 0)

    def test_moving_part_as_drawn(self):
        self.assertIn("dino", decoys.MOVING)
        for scale in (1.0, 1.25, 1.5, 2.0):
            for w, h in ((1, 1), (90, 25), (220, 140), (420, 800), (900, 600), (1400, 300), (1920, 1080)):
                w, h = round(w * scale), round(h * scale)
                for caption, bar in ((True, False), (False, False), (True, True)):
                    kw = dict(now=NOW, caption=caption, taskbar=bar)
                    r = decoys.moving_rect("dino", w, h, scale, caption, bar)
                    where = (w, h, scale, caption, bar, r)
                    self.assertTrue(r.isEmpty() or QImage(w, h, QImage.Format_RGB32).rect().contains(r), where)
                    if w >= 90 and h >= 140:
                        self.assertFalse(r.isEmpty(), where)
                    im, later = [decoys.draw("dino", w, h, scale, sec=s, **kw) for s in (5.0, 12.4)]
                    q = QPainter(im)
                    decoys.paint_moving("dino", q, w, h, scale, 12.4, caption, bar)
                    q.end()
                    self.assertEqual(im, later, where)

    def test_fast_enough(self):
        im = QImage(1200, 300, QImage.Format_RGB32)
        im.fill(QColor("#ffffff"))
        q = QPainter(im)
        decoys.paint_moving("dino", q, 1200, 900, 2.0, 0, False)
        t = time.perf_counter()
        for i in range(100):
            decoys.paint_moving("dino", q, 1200, 900, 2.0, 7200 + i / 32, False)
        self.assertLess((time.perf_counter() - t) / 100, .005)
        q.end()


if __name__ == "__main__":
    unittest.main()
