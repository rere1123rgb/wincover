# -*- coding: utf-8 -*-
"""위장 화면의 시각과 날짜: 다시 그려도 그대로인 줄의 시각, 시각에 따라 바뀌는 화면, 공휴일."""
import datetime
import time
import unittest
from unittest import mock

import sandbox  # noqa: F401
from PySide6.QtGui import QGuiApplication

app = QGuiApplication.instance() or QGuiApplication([])

from wincover import decoys                                    # noqa: E402
from wincover.decoys import base, talk                         # noqa: E402


def at(*t):
    return time.localtime(time.mktime(t + (0,) * (6 - len(t)) + (0, 0, -1)))


BORN = time.mktime(at(2026, 11, 18, 16, 0, 0)) + .7
CLOCK = r"\d\d:\d\d:\d\d|\d{4}-\d\d-\d\d|오[전후] \d+:\d\d"


def printed(kind, step, now, born=BORN, size=(3000, 1200)):
    """그 장면에 적히는 시각·날짜(그린 순서)."""
    import re
    out, real = [], base.Pen.text

    def text(p, x, cy, t, *a, **k):
        out.extend(re.findall(CLOCK, t))
        return real(p, x, cy, t, *a, **k)

    with mock.patch.object(base.Pen, "text", text):
        decoys.draw(kind, *size, now=time.localtime(now), step=step, born=born)
    return out


class TimeTest(unittest.TestCase):
    def test_same_scene_same_times(self):
        length = {"terminal": 3, "dashboard": 5, "meeting": 1, "install": 1}
        for kind, n in length.items():
            for step in (0, 1, 2, 7, 400):
                now = int(BORN) + step * n
                first = printed(kind, step, now)
                self.assertTrue(first, kind)
                for later in (now + n - 1, now + 2, now + 90):
                    again = printed(kind, step, later)
                    self.assertEqual(first, again, (kind, step))

    def test_no_time_after_the_clock(self):
        for kind, n in (("terminal", 3), ("dashboard", 5)):
            for step in (0, 1, 2, 3, 4, 5, 100):
                for born in (BORN, None, BORN + 10 ** 5):           # 잠자기 등으로 어긋나도
                    now = int(BORN) + step * n
                    limit = time.strftime("%H:%M:%S", time.localtime(now))
                    late = [t for t in printed(kind, step, now, born) if len(t) == 8 and t > limit]
                    self.assertEqual(late, [], (kind, step, born))

    def test_lines_keep_their_time(self):
        """장면이 넘어가도 앞 장면에 있던 줄의 시각은 그대로다."""
        for kind, n in (("terminal", 3), ("dashboard", 5)):
            seen = set(printed(kind, 4, int(BORN) + 4 * n, size=(1000, 900)))
            after = set(printed(kind, 5, int(BORN) + 5 * n, size=(1000, 900)))
            self.assertGreaterEqual(len(seen & after), len(seen) - 3, kind)


class PhaseTest(unittest.TestCase):
    def test_switches_at_the_minute(self):
        day = (2026, 11, 18)                                    # 수요일
        for kind, (h, m) in base.SWITCH.items():
            before, on = at(*day, h, m - 1, 59), at(*day, h, m)
            self.assertNotEqual(decoys.phase(kind, before), decoys.phase(kind, on), kind)
            self.assertEqual(decoys.phase(kind, on), decoys.phase(kind, at(*day, 23, 59)))
            self.assertEqual(decoys.phase(kind, before), decoys.phase(kind, at(*day, 0, 0)))
            size = (1800, 1000)
            pics = [decoys.draw(kind, *size, now=t) for t in (at(*day, 0, 1), before, on, at(*day, 23, 0))]
            self.assertEqual(pics[0], pics[1], kind)
            self.assertNotEqual(pics[1], pics[2], kind)
            self.assertEqual(pics[2], pics[3], kind)

    def test_other_kinds_do_not_change(self):
        for kind in decoys.LABELS:
            if kind not in base.SWITCH:
                self.assertEqual({decoys.phase(kind, at(2026, 11, 18, h, 30)) for h in range(24)}, {0}, kind)


HOLIDAYS = {
    2025: "1/1 1/28 1/29 1/30 3/1 3/3 5/5 5/6 6/6 8/15 10/3 10/5 10/6 10/7 10/8 10/9 12/25",
    2026: "1/1 2/16 2/17 2/18 3/1 3/2 5/1 5/5 5/24 5/25 6/6 7/17 8/15 8/17 9/24 9/25 9/26 10/3 10/5 10/9 12/25",
    2027: "1/1 2/6 2/7 2/8 2/9 3/1 5/1 5/3 5/5 5/13 6/6 7/17 7/19 8/15 8/16 9/14 9/15 9/16 10/3 10/4 10/9 10/11 "
          "12/25 12/27"}


class HolidayTest(unittest.TestCase):
    def test_years(self):
        for year, text in HOLIDAYS.items():
            days = (datetime.date(year, 1, 1) + datetime.timedelta(days=i) for i in range(365))
            self.assertEqual(" ".join(f"{d.month}/{d.day}" for d in days if base.holiday(d)), text, year)

    def test_names_and_workday(self):
        self.assertEqual(base.holiday(datetime.date(2025, 10, 8)), "대체공휴일")
        self.assertEqual(base.holiday(datetime.date(2026, 2, 17)), "설날")
        self.assertEqual(base.holiday(datetime.date(2028, 10, 5)), "대체공휴일")       # 개천절과 추석이 겹친 해
        self.assertEqual(base.holiday(datetime.date(2045, 3, 1)), "삼일절")           # 음력 표 밖
        self.assertEqual(base.workday(datetime.date(2025, 10, 9)), datetime.date(2025, 10, 2))
        self.assertEqual(next(talk._workdays(at(2026, 2, 19, 9))), datetime.date(2026, 2, 13))


if __name__ == "__main__":
    unittest.main()
