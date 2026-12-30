# -*- coding: utf-8 -*-
"""우리 알림: 캡처에 찍히지 않고, 원격 접속 중에는 보이고, 되돌리기를 달 수 있다. 우리 창 숨기기도 여기서 본다."""
import copy
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QEvent, QPoint, QRect, Qt                # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QWidget    # noqa: E402

from wincover import config, gui, notice, theme                     # noqa: E402
from wincover.wizard import Wizard                                  # noqa: E402
from test_undo import FakeEngine, panel                             # noqa: E402

app = QApplication.instance() or QApplication([])


class Case(unittest.TestCase):
    def setUp(self):
        self.asked = {}
        user32 = mock.Mock()
        user32.SetWindowDisplayAffinity = lambda h, a: self.asked.__setitem__(int(h), a) or 1
        for p in (mock.patch.object(config, "save"), mock.patch.object(gui, "quiet", lambda: self.quiet),
                  mock.patch.object(notice, "_user32", user32)):
            p.start()
            self.addCleanup(p.stop)
        self.quiet = False
        self.cfg, self.eng = copy.deepcopy(config.DEFAULTS), FakeEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.win = gui.MainWindow(self.core)
        self.tray = gui.Tray(self.core, self.win)
        self.addCleanup(lambda: self.tray._notice and self.tray._notice.close())
        self.addCleanup(self.win.close)

    def shown(self):
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        return self.tray._notice


class NoticeTest(Case):
    def setUp(self):
        super().setUp()
        self.cfg["notices"] = True

    def test_out_of_captures_except_over_remote_access(self):
        self.core.notify.emit("영역을 가렸어요")
        n = self.shown()
        self.assertEqual((n.text.text(), n.undo, self.asked[int(n.winId())]), ("영역을 가렸어요", None, 0x11))
        self.eng.remote_on = True
        self.core.notify.emit("모니터 가림을 풀었어요")
        self.assertIsNot(self.shown(), n)               # 하나만 떠 있다
        self.assertEqual(self.asked[int(self.shown().winId())], 0)

    def test_silent_behind_the_boss_screen(self):
        self.eng.panic = True
        self.core.notify.emit("방송·회의가 시작돼서 모두 가렸어요")
        self.assertIsNone(self.shown())

    def test_never_takes_the_focus(self):
        self.core.notify.emit("가")
        n = self.shown()
        self.assertTrue(n.windowFlags() & Qt.WindowDoesNotAcceptFocus and n.testAttribute(Qt.WA_ShowWithoutActivating))
        self.assertFalse(n.testAttribute(Qt.WA_QuitOnClose))

    def test_place(self):
        av = app.primaryScreen().availableGeometry()
        self.core.notify.emit("가")
        n = self.shown()
        low = n.geometry().bottom()
        self.assertTrue(av.contains(n.geometry()))
        self.eng.rows = {-3: dict(panel(-3, "모니터 1", (0, 0, 800, 600)), full_monitor=True)}
        self.core.notify.emit("가")
        self.assertLess(self.shown().geometry().bottom(), low - 40)       # [가림 풀기]를 덮지 않는다

    def test_long_text_breaks_between_words(self):
        self.core.notify.emit("이 창을 가렸어요. 다른 창으로 옮겨 갈 때까지 나에게만 보여요. " * 2)
        t = self.shown().text
        self.assertGreater(len(t.text().split("\n")), 1)
        self.assertTrue(all(t.fontMetrics().horizontalAdvance(x) <= notice.px(300) for x in t.text().split("\n")))

    def test_close_button_at_every_scale(self):
        self.addCleanup(theme.set_scale, 100)
        for percent in (50, 100, 300):
            theme.set_scale(percent)
            self.core.notify.emit("가")
            shut = self.shown().findChildren(QPushButton)[-1]
            self.assertEqual((shut.iconSize().width(), shut.width()), (theme.px(10), theme.px(28)), percent)

    def test_undo_click_and_leaving(self):
        self.eng.rows = {-1: panel(-1, "영역 1", (1, 2, 30, 40))}
        self.core.remove(-1)
        n = self.shown()
        self.assertIn("영역 1", n.text.text())
        n.undo.click()
        self.assertEqual(len(self.eng.rows), 1)
        self.core.notify.emit("가")
        n = self.shown()
        with mock.patch.object(n, "_click") as go:
            QTest.mouseClick(n, Qt.LeftButton, pos=QPoint(40, 10))
            go.assert_called_once()
        self.assertIsNone(self.shown())

    def test_switch_and_do_not_disturb(self):
        self.quiet = True
        self.core.notify.emit("가")
        self.assertIsNone(self.shown())
        self.quiet = False
        self.core.set_option("notices", False)
        self.core.notify.emit("가")
        self.assertIsNone(self.shown())
        self.assertIn(notice.quiet(), (True, False))        # 진짜 Windows 에 물어도 탈이 없다


class HideOwnTest(Case):
    def test_shown_over_remote_access(self):
        """원격 화면에서는 캡처에서 뺀 창이 안 보여 다룰 수가 없으므로, 원격 접속 중에는 숨기지 않는다."""
        got, self.cfg["hide_own_windows"] = [], False
        w = QWidget()
        w.setGeometry(QRect(0, 0, 50, 50))
        self.addCleanup(w.close)
        with mock.patch.object(gui, "_set_affinity", lambda x, on: got.append(bool(on)) if x is w else None):
            w.show()
            self.assertEqual(got, [])
            self.core.set_option("hide_own_windows", True)
            self.assertEqual(got, [True])
            self.eng.remote_on = True
            self.core._on_engine()
            self.core._on_engine()
            self.assertEqual(got, [True, False])
            w.hide()
            w.show()
            self.assertEqual(got, [True, False])
            self.eng.remote_on = False
            self.core._on_engine()
            self.assertEqual(got, [True, False, True])

    def test_switched_off_while_in_the_tray(self):
        """트레이에 있는 사이에 끄거나 원격 접속이 시작돼도, 다시 열면 캡처에 보인다."""
        got, on, w = [], [True], QWidget()
        f, show = gui.HideOwnFilter(lambda: on[0]), QEvent(QEvent.Show)
        with mock.patch.object(gui, "_set_affinity", lambda x, v: (x.setProperty("unseen", v), got.append(v))):
            f.eventFilter(w, show)
            on[0] = False
            f.eventFilter(w, show)
            f.eventFilter(w, show)
        self.assertEqual(got, [True, False])

    def test_wizard(self):
        """화면을 공유한다고 고르면 처음에는 켜 둔다. 다시 열면 지금 설정대로."""
        for usage, first, now, want in (("share", True, False, True), ("near", True, False, None), ("both", False, False, False)):
            self.cfg["first_run_done"], self.cfg["hide_own_windows"] = not first, now
            w = Wizard(self.core, first_run=first)
            w.cards[usage].setChecked(True)
            w._go(1)
            self.assertEqual(w.changes().get("hide_own_windows"), want, usage)
            w.close()


if __name__ == "__main__":
    unittest.main()
