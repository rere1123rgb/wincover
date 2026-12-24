# -*- coding: utf-8 -*-
"""온라인 교육 위장 화면: 영상의 시각·구간·자막이 맞물려 흐르고, 사진이 없어도 그려지는지."""
import re
import time
import unittest
from unittest import mock

import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication                             # noqa: E402

app = QApplication.instance() or QApplication([])
from wincover import decoys                                            # noqa: E402
from wincover.decoys import base, lecture, study                       # noqa: E402

NOW = time.strptime("2026-12-23 15:24", "%Y-%m-%d %H:%M")


class LectureTest(unittest.TestCase):
    def test_step_is_every_second(self):
        for sec in (0, 1.9, 2, 7200, 36000.5):
            self.assertEqual(decoys.step("lecture", sec), int(sec))

    def test_time_goes_round(self):
        shown = []
        with mock.patch.object(study, "video", lambda p, x, y, w, t: shown.append(t % lecture.TOTAL)):
            for step in range(lecture.TOTAL - study.START - 2, lecture.TOTAL - study.START + 2):
                decoys.draw("lecture", 900, 650, now=NOW, step=step)
        self.assertEqual(shown, [lecture.TOTAL - 2, lecture.TOTAL - 1, 0, 1])

    def test_sections(self):
        self.assertTrue(6 <= len(lecture.SECTIONS) <= 8)
        self.assertEqual({lecture.at(t)[0] for t in range(lecture.TOTAL)}, set(range(len(lecture.SECTIONS))))
        for _start, length, cues in lecture.TIMELINE:
            self.assertTrue(35 <= length <= 70, length)
            starts = [c[0] for c in cues] + [length]
            self.assertTrue(all(3 <= b - a <= 6 for a, b in zip(starts, starts[1:])))
        self.assertEqual(lecture.at(lecture.TOTAL + 5), lecture.at(5))

    def test_subtitles_belong_to_section(self):
        for t in range(lecture.TOTAL):
            i, _e, text, *_rest = lecture.at(t)
            self.assertIn(text, [re.sub(r"^[+!]", "", s) for s in lecture.SECTIONS[i][2]])

    def test_quiz_counts_down_then_answers(self):
        start, length, _cues = lecture.TIMELINE[-1]
        rows = [lecture.at(start + e) for e in range(length)]
        reveal = next(e for e, r in enumerate(rows) if r[4])
        self.assertEqual([r[5] for r in rows[reveal - 5:reveal + 1]], [5, 4, 3, 2, 1, None])
        self.assertEqual(rows[reveal - 1][3], 4)

    def test_same_step_same_picture(self):
        a = decoys.draw("lecture", 1000, 700, now=NOW, step=3)
        self.assertEqual(a, decoys.draw("lecture", 1000, 700, now=NOW, step=3))
        self.assertNotEqual(a, decoys.draw("lecture", 1000, 700, now=NOW, step=4))

    def test_every_section_in_any_size(self):
        for missing in (False, True):
            with mock.patch.object(base, "photo", (lambda name: None) if missing else base.photo):
                for start, length, _cues in lecture.TIMELINE:
                    step = (start + length - 1 - study.START) % lecture.TOTAL
                    for w, h, scale in ((1, 1, 1), (3, 40, 1), (90, 25, 1), (150, 120, 1.25), (260, 700, 1), (1400, 90, 1), (900, 600, 2), (2560, 700, 1)):
                        for kw in ({}, {"caption": False}, {"taskbar": True}):
                            im = decoys.draw("lecture", w, h, scale, now=NOW, step=step, **kw)
                            self.assertEqual((im.width(), im.height()), (w, h))


if __name__ == "__main__":
    unittest.main()
