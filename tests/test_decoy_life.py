# -*- coding: utf-8 -*-
"""살아 움직이는 위장 화면: 프로그램 설치는 끝나지 않고 계속 바뀌고, 화상 회의는 말이 되게 흐른다."""
import re
import time
import unittest
from unittest import mock

import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication                             # noqa: E402

app = QApplication.instance() or QApplication([])
from wincover import decoys                                            # noqa: E402
from wincover.decoys import base, talk, tools                          # noqa: E402

NOW = time.strptime("2026-12-23 15:24", "%Y-%m-%d %H:%M")
HOURS = 6 * 3600


def seen(sec):
    """설치 화면에서 sec 초에 보이는 것: (묶음, %, 복사한 수, 복사할 수, 줄 번호, 남은 시간)."""
    batch, part, t = tools._state(decoys.step("install", sec))
    frames, total = tools._part(batch, part)[3:5]
    pct, copied, line, remain = frames[t]
    prep = (t + 1) // 2 % 5 if line < 0 else 0
    return (batch, part), pct, copied, total, (line, prep), remain


class InstallTest(unittest.TestCase):
    def test_never_finishes_and_keeps_changing(self):
        states = [seen(s) for s in range(HOURS)]
        self.assertLess(max(s[1] for s in states), 100)
        for a, b in zip(states, states[1:]):
            if a[0] == b[0]:                                            # 같은 묶음 안에서는 줄지 않는다
                self.assertLessEqual(a[1], b[1])
                self.assertLessEqual(a[2], b[2])
            self.assertLessEqual(b[2], b[3])
        still = 0
        for a, b in zip(states, states[1:]):
            still = still + 1 if a == b else 0
            self.assertLess(still, 7)
        minutes = [int(m.group()) for m in (re.search(r"\d+(?=분$)", s[5]) for s in states) if m]
        self.assertTrue(any(b > a for a, b in zip(minutes, minutes[1:])))
        self.assertTrue(any(b < a for a, b in zip(minutes, minutes[1:])))
        self.assertGreater(len({s[0][0] for s in states}), 3)           # 업데이트를 계속 찾는다

    def test_parts_take_minutes(self):
        for lines, _starts in tools._plans():
            for frames, total, _big in lines:
                self.assertTrue(180 <= len(frames) <= 480, len(frames))
                self.assertEqual((frames[-1][0], frames[-1][1]), (99, total))

    def test_draws_late(self):
        for sec in (0, 3, 299, 1800, HOURS, 30 * 24 * 3600):
            decoys.draw("install", 900, 650, now=NOW, step=decoys.step("install", sec))


class MeetingTest(unittest.TestCase):
    def test_speaker_has_microphone(self):
        for n in (1, 2, 5, 9, 12):
            for sec in range(0, HOURS, 1 if n == 9 else 7):
                i = talk._speaker(sec, n)
                self.assertTrue(i < n and talk.GUESTS[i][1], (sec, n, i))
        turns = [talk._speaker(s) for s in range(1800)]
        self.assertGreater(sum(a != b for a, b in zip(turns, turns[1:])), 60)

    def test_clock_and_chat(self):
        self.assertEqual([decoys.step("meeting", s + .5) for s in range(100)], list(range(100)))
        for sec in (0, 100, 3600, HOURS):
            ago = [a for (a, _n, _t), _k in zip(talk._meet_messages(sec), range(12))]
            self.assertEqual(ago, sorted(ago))                          # 새것부터이고 앞날의 글은 없다
            self.assertGreaterEqual(ago[0], 0)
            self.assertLess(ago[0], 600)

    def test_cameras(self):
        """영상은 거의 늘 보통이고, 사람마다 가끔 흐려지고 깨지고 멈춘다. 한꺼번에 여럿이 나빠지는 것은 내 연결이 나쁠 때뿐이다."""
        seen = {i: [talk._signal(i, s)[0] for s in range(3600)] for i in talk.CAMERAS}
        for i, states in seen.items():
            self.assertTrue(talk.GUESTS[i][2])
            self.assertGreater(states.count(talk.NORMAL), 3200, i)
            self.assertEqual(set(states), {talk.NORMAL, talk.SOFT, talk.BROKEN, talk.FROZEN}, i)
        for s in range(3600):
            if not talk._mine(s):
                self.assertLessEqual(sum(v[s] != talk.NORMAL for v in seen.values()), 3)
        self.assertEqual({i for i, g in enumerate(talk.GUESTS) if g[2]}, set(talk.CAMERAS))

    def test_every_picture_is_there(self):
        for name, calm, speak, _wide in talk.CAMERAS.values():
            for k in range(calm + speak):
                im = base.photo("%s_%d" % (name, k))
                self.assertEqual((im.width(), im.height()), (640, 360))

    def test_frozen_stands_still_and_the_rest_moves(self):
        i = 0
        frozen = next(s for s in range(3600) if talk._signal(i, s)[0] == talk.FROZEN)
        self.assertIs(talk._shot(i, frozen, False), talk._shot(i, frozen + 3, False))
        calm = next(s for s in range(3600) if all(talk._signal(i, s + k)[0] == talk.NORMAL for k in range(12)))
        self.assertGreater(len({talk._shot(i, calm + k, True).cacheKey() for k in range(12)}), 3)
        torn = next(s for s in range(3600) if talk._signal(i, s)[0] == talk.BROKEN)
        self.assertNotEqual(talk._shot(i, torn, False), talk._shot(i, torn + 1, False))
        for s in (frozen + 4, torn, calm):
            a = decoys.draw("meeting", 1200, 800, now=NOW, step=s)
            talk._shots.clear()
            self.assertEqual(a, decoys.draw("meeting", 1200, 800, now=NOW, step=s))     # 같은 초는 늘 같은 그림

    def test_without_photos(self):
        with_photos = decoys.draw("meeting", 1600, 1000, now=NOW)
        talk._shots.clear()
        with mock.patch.object(base, "photo", return_value=None):
            without = decoys.draw("meeting", 1600, 1000, now=NOW)
            for w, h in ((1, 1), (260, 180), (900, 650)):
                decoys.draw("meeting", w, h, now=NOW, step=25)
        self.assertNotEqual(with_photos, without)


if __name__ == "__main__":
    unittest.main()
