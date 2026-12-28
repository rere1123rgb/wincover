# -*- coding: utf-8 -*-
"""화면 비율(− 100% +): 고르기·저장, 모든 창이 따라오는가, 보던 것이 남는가, 되풀이해도 쌓이는 것이 없는가."""
import copy
import io
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import SIGNAL, QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt      # noqa: E402
from PySide6.QtGui import QScreen, QWheelEvent                      # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QDialog, QGridLayout, QKeySequenceEdit, QLabel,       # noqa: E402
                               QLineEdit, QMessageBox, QPushButton, QScrollBar, QSlider, QStackedLayout, QVBoxLayout, QWidget)

from wincover import config, engine, gui, scale, theme, widgets     # noqa: E402
from wincover import settings_window as sw                          # noqa: E402
from wincover.lab import CalibDialog, LabWindow                     # noqa: E402
from wincover.updater import CheckResult, Manifest                  # noqa: E402
from wincover.wizard import Wizard                                  # noqa: E402
from test_undo import FakeEngine, panel, window                     # noqa: E402

app = QApplication.instance() or QApplication([])
WINS = {100 + i: "창 %d" % i for i in range(1, 8)}        # 지금 PC 에 떠 있는 창 대신


def setUpModule():
    theme.setup(app, False)


def tearDownModule():
    theme.set_scale(100)


def pump(n=3):
    for _ in range(n):
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)


class StepTest(unittest.TestCase):
    def test_steps(self):
        up, v = [scale.LO], scale.LO
        while scale.step(v, True) != v:
            v = scale.step(v, True)
            up.append(v)
        down = [v]
        while scale.step(v, False) != v:
            v = scale.step(v, False)
            down.append(v)
        self.assertEqual((up, down[::-1]), (list(scale.STEPS),) * 2)
        self.assertEqual((up[0], up[-1]), config.LIMITS["ui_scale"])
        self.assertIn(config.DEFAULTS["ui_scale"], up)

    def test_steps_from_a_typed_value(self):
        for now, up, down in ((93, 100, 90), (101, 110, 100), (51, 60, 50), (299, 300, 250)):
            self.assertEqual((scale.step(now, True), scale.step(now, False)), (up, down), now)

    def test_typed_text(self):
        for text, v in (("130", 130), ("130%", 130), (" 130 % ", 130), ("130％", 130), ("１３０", 130), ("112.6", 113),
                        ("7", 50), ("0", 50), ("301", 300), ("99999", 300),
                        ("", None), ("%", None), ("-80", None), ("1e2", None), ("크게", None), ("1 3", None), ("10%%", None)):
            self.assertEqual(scale.parse(text), v, text)


class Case(unittest.TestCase):
    """메인 창 하나를 띄워 둔다. area = 작업 영역."""

    def setUp(self):
        self.area = QRect(0, 0, 3000, 2000)
        theme.set_scale(100)
        self.addCleanup(self.drop_all)
        for obj, name, new in ((config, "save", mock.DEFAULT), (QScreen, "availableGeometry", lambda _s: QRect(self.area)),
                               (engine, "list_windows", lambda: list(WINS.items())), (engine, "window_pid", lambda _h: 0),
                               (engine, "window_text", lambda h: WINS.get(h, "")), (engine, "window_thumbnail", lambda *_a: None),
                               (engine, "window_exe", lambda h: ("", "app%d.exe" % h if h in WINS else ""))):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg.update(first_run_done=True, presets={"회의용": {"strength": 5}})
        self.eng = FakeEngine()
        self.eng.rows = {7: window(7, "메모"), 3: panel(3, "영역 1", (10, 20, 300, 200))}
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.win = gui.MainWindow(self.core)
        self.win.move(300, 200)
        self.win.show()
        self.win.activateWindow()
        pump()

    def drop_all(self):
        app.removeEventFilter(self.core._hide_filter)
        for w in app.topLevelWidgets():
            if w.parent() is None:
                w.close()
                w.deleteLater()
        pump()

    def wait(self):
        """메인 창에 적용할 것이 남지 않을 때까지(바쁜 PC 에서는 오래 걸린다)."""
        QTest.qWait(60)
        for _ in range(200):
            away = self.win.isMinimized() or self.win.isMaximized()
            if not self.win.scaler._t.isActive() and (away or not scale._Place.of(self.win).due):
                break
            QTest.qWait(20)

    def zoom(self, percent):
        self.core.set_value("ui_scale", percent)
        self.win.scaler.apply()
        pump()

    def screen(self, w, h):
        """작업 영역이 바뀐다(해상도·배율을 바꾸거나 원격으로 접속했을 때)."""
        self.area = QRect(0, 0, w, h)
        app.primaryScreen().availableGeometryChanged.emit(self.area)
        while self.win.scaler._screen_t.isActive():
            QTest.qWait(20)
        pump()

    def settings(self, page="general"):
        s = self.win.show_settings(page)
        pump()
        return s

    @staticmethod
    def turn(w, notches=0, delta=0, mod=Qt.ControlModifier):
        """w 위에서 휠을 돌린다. 위쪽이 +."""
        for d in [120 if notches > 0 else -120] * abs(notches) + [delta] * bool(delta):
            c = QPointF(w.rect().center())
            app.sendEvent(w, QWheelEvent(c, QPointF(w.mapToGlobal(c.toPoint())), QPoint(), QPoint(0, d), Qt.NoButton, mod,
                                         Qt.NoScrollPhase, False))


class ControlTest(Case):
    """− 100% + 와 휠, 단축키."""

    def setUp(self):
        super().setUp()
        self.box = self.win.scale

    def now(self):
        self.wait()
        return self.cfg["ui_scale"], round(theme.scale() * 100), self.box.num.text()

    def type(self, text):
        self.box.num.setFocus()
        self.wait()                                         # 누르면 통째로 골라진다
        QTest.keyClicks(self.box.num, text)

    def test_buttons(self):
        self.assertEqual(self.now(), (100, 100, "100%"))
        QTest.mouseClick(self.box.more, Qt.LeftButton)
        self.assertEqual(self.now(), (110, 110, "110%"))
        QTest.mouseClick(self.box.less, Qt.LeftButton)
        QTest.mouseClick(self.box.less, Qt.LeftButton)
        self.assertEqual(self.now(), (90, 90, "90%"))
        for v, less, more in ((50, False, True), (300, True, False), (100, True, True)):
            self.zoom(v)
            self.assertEqual((self.box.less.isEnabled(), self.box.more.isEnabled()), (less, more), v)

    def test_typing(self):
        for text, v in (("130", 130), ("85%", 85), ("9", 50), ("500", 300)):
            self.type(text)
            self.assertNotEqual(self.cfg["ui_scale"], v)    # 치는 동안은 아직
            QTest.keyClick(self.box.num, Qt.Key_Return)
            self.assertEqual(self.now(), (v, v, "%d%%" % v))
            self.assertTrue(self.box.num.hasFocus())        # 이어서 또 칠 수 있게
            self.assertEqual(self.box.num.selectedText(), "%d%%" % v)

    def test_nonsense_is_ignored(self):
        for text in ("abc", "%", "-50", "1 2"):
            self.type(text)
            QTest.keyClick(self.box.num, Qt.Key_Return)
            self.assertEqual(self.now(), (100, 100, "100%"), text)

    def test_leaving_the_field(self):
        self.type("120")
        self.win.btn_add.setFocus()
        self.assertEqual(self.now(), (120, 120, "120%"))
        self.type("200")
        QTest.keyClick(self.box.num, Qt.Key_Escape)
        self.assertEqual(self.now(), (120, 120, "120%"))
        self.assertFalse(self.box.num.hasFocus())

    def test_other_changes_keep_what_is_being_typed(self):
        self.type("13")
        self.core.set_value("strength", 12)
        self.eng.rows[8] = window(8, "새 창")
        self.core.changed.emit()
        self.assertEqual(self.box.num.text(), "13")
        QTest.keyClicks(self.box.num, "0")
        QTest.keyClick(self.box.num, Qt.Key_Return)
        self.assertEqual(self.now(), (130, 130, "130%"))

    def test_wheel(self):
        slider = self.win.findChild(QSlider)
        for w in (self.win, slider, self.box.num, self.win.btn_add):
            strength = self.cfg["strength"]
            self.turn(w, 2)
            self.assertEqual(self.now()[:2], (125, 125), w)
            self.turn(w, -3)
            self.assertEqual(self.now()[:2], (90, 90), w)
            self.turn(w, 1)
            self.assertEqual((self.now()[:2], self.cfg["strength"]), ((100, 100), strength), w)
        for mod in (Qt.NoModifier, Qt.ShiftModifier, Qt.ControlModifier | Qt.AltModifier):
            self.turn(self.win, 1, mod=mod)
            self.assertEqual(self.now()[:2], (100, 100))

    def test_touchpad_adds_up_to_a_step(self):
        self.turn(self.win, delta=50)
        self.turn(self.win, delta=50)
        self.assertEqual(self.cfg["ui_scale"], 100)
        self.turn(self.win, delta=50)
        self.assertEqual(self.cfg["ui_scale"], 110)
        self.turn(self.win, delta=-100)                     # 방향을 바꾸면 남은 것은 버린다
        self.assertEqual(self.cfg["ui_scale"], 110)
        self.turn(self.win, delta=-20)
        self.assertEqual(self.cfg["ui_scale"], 100)

    def test_keys(self):
        for key, mod, v in ((Qt.Key_Plus, Qt.ShiftModifier, 110), (Qt.Key_Equal, Qt.NoModifier, 125),
                            (Qt.Key_Plus, Qt.KeypadModifier, 150), (Qt.Key_Minus, Qt.NoModifier, 125),
                            (Qt.Key_Minus, Qt.KeypadModifier, 110), (Qt.Key_0, Qt.NoModifier, 100), (Qt.Key_0, Qt.NoModifier, 100)):
            QTest.keyClick(self.win, key, Qt.ControlModifier | mod)
            self.assertEqual(self.now()[:2], (v, v), key)
        for mod in (Qt.NoModifier, Qt.AltModifier, Qt.ControlModifier | Qt.AltModifier):
            QTest.keyClick(self.win, Qt.Key_Plus, mod)
            self.assertEqual(self.cfg["ui_scale"], 100)

    def test_other_windows_say_the_new_value(self):
        s = self.settings("auto")
        s.activateWindow()
        QTest.keyClick(s.kw, Qt.Key_Plus, Qt.ControlModifier)
        self.assertEqual(self.now()[:2], (110, 110))
        self.assertTrue(s.toast.isVisible())
        self.assertIn("110%", s.toast.text.text())
        self.turn(s, 1)
        self.assertEqual(self.now()[:2], (125, 125))
        self.assertIn("125%", s.toast.text.text())
        self.assertFalse(self.win.toast.isVisible())

    def test_choosing_a_hotkey_is_not_a_scale_key(self):
        self.cfg["monitor_cover_warned"] = True             # 고른 뒤에 묻지 않게
        e = self.settings("keys").findChild(QKeySequenceEdit)
        e.setFocus()
        QTest.keyClick(e, Qt.Key_Minus, Qt.ControlModifier)
        self.assertEqual((e.keySequence().toString(), self.now()[:2]), ("Ctrl+-", (100, 100)))
        QTest.keyClick(e.findChild(QLineEdit), Qt.Key_Plus, Qt.ControlModifier)
        self.assertEqual(self.now()[:2], (100, 100))

    def test_fast_steps_are_applied_once(self):
        with mock.patch.object(theme, "set_scale", wraps=theme.set_scale) as put:
            self.turn(self.win, 6)
            self.assertEqual((self.box.num.text(), put.call_count), ("250%", 0))    # 숫자는 바로, 창은 한꺼번에
            self.assertEqual(self.now(), (250, 250, "250%"))
            self.assertEqual(put.call_count, 1)

    def test_click_after_typing(self):
        """치고 나서 엔터 대신 다른 곳을 누른다: 누른 단추가 눌리고, 빈 곳을 눌러도 숫자가 적용된다."""
        top = self.win.windowHandle()                       # 창에 보내야 초점과 눌린 단추를 Qt 가 진짜처럼 안다

        def press(b):
            at = b.mapTo(self.win, b.rect().center())
            QTest.mousePress(top, Qt.LeftButton, Qt.NoModifier, at)
            QTest.qWait(80)
            self.assertEqual(b.mapTo(self.win, b.rect().center()), at)      # 떼기 전에는 움직이지 않는다
            QTest.mouseRelease(top, Qt.LeftButton, Qt.NoModifier, at)
        self.type("150")
        press(self.box.more)
        self.assertEqual(self.now(), (175, 175, "175%"))
        self.type("80")
        press(self.win.btn_settings)
        self.assertEqual(self.now(), (80, 80, "80%"))
        self.assertTrue(self.win._settings.isVisible())
        self.win.activateWindow()
        self.type("120")
        QTest.mouseClick(top, Qt.LeftButton, Qt.NoModifier, QPoint(self.win.width() // 2, 4))
        self.assertEqual(self.now(), (120, 120, "120%"))

    def test_keyboard_stays_in_the_box(self):
        """스페이스로 [+]나 [−]를 끝까지 눌러도 초점이 [종료]로 넘어가지 않는다(좁아서 단추가 사라질 때도)."""
        with mock.patch.object(self.core, "ask_quit") as leave:
            for area, first in ((QRect(0, 0, 3000, 2000), 200), (QRect(0, 0, 640, 480), 150)):
                self.area = area
                for b, start, end in ((self.box.more, first, scale.HI), (self.box.less, 70, scale.LO)):
                    self.zoom(start)
                    b.setFocus(Qt.TabFocusReason)
                    for _ in range(4):
                        QTest.keyClick(app.focusWidget(), Qt.Key_Space)
                        self.win.scaler.apply()
                        pump()
                        self.assertIn(app.focusWidget(), (self.box.less, self.box.num, self.box.more))
                    self.assertTrue(self.cfg["ui_scale"] == end or b.isHidden(), (self.cfg["ui_scale"], area))
                    self.assertEqual(self.box.num.text(), "%d%%" % self.cfg["ui_scale"])
        leave.assert_not_called()

    def test_only_the_number_when_very_narrow(self):
        self.core.update_available = lambda: True
        self.core.changed.emit()
        for w, whole in ((900, True), (self.win.minimumWidth(), False), (900, True)):
            self.win.resize(w, 700)
            pump()
            self.assertEqual((self.box.less.isVisible(), self.box.more.isVisible()), (whole, whole), w)
            self.assertTrue(self.box.num.isVisible())

    def test_the_point_under_the_mouse_stays(self):
        self.win.move(1200, 1200)                           # 위로 커질 자리가 있게
        pump()
        b = self.box.more
        at = QPointF(b.mapToGlobal(b.rect().center()))
        with mock.patch.object(scale.QCursor, "pos", lambda: at.toPoint()):
            for _ in range(4):                              # 단추를 거듭 눌러도 마우스 아래에 있다
                b.click()
                self.wait()
                self.assertTrue(QRect(b.mapToGlobal(QPoint(0, 0)), b.size()).contains(at.toPoint()), self.cfg["ui_scale"])
        self.assertEqual(self.cfg["ui_scale"], 175)


class SavedTest(Case):
    def test_saved_and_loaded(self):
        self.zoom(130)
        self.core._flush()
        self.assertEqual(config.save.call_args[0][0]["ui_scale"], 130)
        mock.patch.stopall()
        os.makedirs(config.DATA_DIR, exist_ok=True)
        self.addCleanup(lambda: os.path.exists(config.CFG_PATH) and os.remove(config.CFG_PATH))
        config.save(self.cfg)
        self.assertEqual(config.load()["ui_scale"], 130)
        for bad, v in ((1000, 300), (3, 50), ("크게", 100), (None, 100), ([], 100), (float("nan"), 100)):
            with io.open(config.CFG_PATH, "w", encoding="utf-8") as f:
                json.dump({"ui_scale": bad}, f)
            self.assertEqual(config.load()["ui_scale"], v, bad)

    def answer(self):
        p = mock.patch.object(gui, "ask", lambda *a, **k: (True, [] if len(a) > 5 and not isinstance(a[5], str) else False))
        p.start()
        self.addCleanup(p.stop)

    def follow(self):
        self.wait()
        return self.cfg["ui_scale"], round(theme.scale() * 100), self.win.scale.num.text()

    def test_reset_and_undo(self):
        self.answer()
        self.zoom(150)
        self.assertTrue(self.core.reset_settings())
        self.assertEqual(self.follow(), (100, 100, "100%"))
        self.core.undo()
        self.assertEqual(self.follow(), (150, 150, "150%"))

    def test_import_preset_and_wizard_leave_it_alone(self):
        self.answer()
        self.zoom(150)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.json")
            config.export_settings(dict(config.DEFAULTS, ui_scale=80, strength=11), path)
            self.assertNotIn("ui_scale", config.import_settings(path))
            self.assertTrue(self.core.import_settings(path))
        self.assertEqual((self.cfg["strength"], self.follow()[0]), (11, 150))
        self.core.apply_preset("회의용")
        self.core.apply_wizard({"strength": 33}, "share")
        self.assertEqual((self.cfg["strength"], self.follow()[0]), (33, 150))
        self.zoom(80)
        while self.core.can_undo():                         # 되돌려도 그 뒤에 고른 비율은 그대로
            self.core.undo()
        self.assertEqual(self.follow(), (80, 80, "80%"))
        self.assertNotIn("ui_scale", self.core.cfg["presets"]["회의용"])

    def test_covers_are_left_alone(self):
        self.eng.posts.clear()
        for v in (50, 300, 100):
            self.zoom(v)
        self.assertEqual(self.eng.posts, [])


NEW = CheckResult("available", Manifest(202601021530, "2026-01-02", "이번 버전에서 달라진 것", None, ["하나", "둘"]))


class EveryWindowTest(Case):
    def make(self):
        """우리 창 전부 {이름: 만드는 함수}."""
        c, w = self.core, self.win
        return {
            "메인": lambda: gui.MainWindow(c), "설정": lambda: sw.SettingsWindow(c, w), "공통 효과": lambda: widgets.StyleDialog(c),
            "창 효과": lambda: widgets.StyleDialog(c, 7), "영역 효과": lambda: widgets.StyleDialog(c, 3),
            "창 고르기": lambda: gui.PickerDialog(c, w), "영역": lambda: widgets.RegionDialog(c), "프리셋": lambda: sw.PresetDialog(c, w),
            "실험실": lambda: LabWindow(c), "맞추기": lambda: CalibDialog(c), "간단 설정": lambda: Wizard(c),
            "업데이트": lambda: gui.UpdateDialog(c, None, NEW), "위장 화면": lambda: widgets.DecoyPickerDialog(self.cfg),
            "프로그램": lambda: sw.ProgramPickerDialog(None, title="프로그램", typed=True),
            "방송 프로그램": lambda: sw.ShareAppsDialog(c, None), "따로 정한 대상": lambda: gui.TargetApplyDialog(c, c.targets())}

    def open(self, name):
        w = self.make()[name]()
        w.show()
        pump(1)
        return w

    def test_fields_are_as_high_as_buttons(self):
        w = self.open("프로그램")
        for v in (50, 75, 100, 300):
            self.zoom(v)
            high = {type(x).__name__: x.height() for x in w.findChildren(QWidget)
                    if x.isVisible() and isinstance(x, (QLineEdit, QPushButton))}
            self.assertEqual((len(high) > 1, len(set(high.values()))), (True, 1), (v, high))

    @staticmethod
    def sizes(w):
        """창의 부품마다 만들 때 정해지는 크기들."""
        def of(lay, out):
            m = lay.contentsMargins()
            if not isinstance(lay, QStackedLayout):
                out += [m.left(), m.top(), m.right(), m.bottom()]
            if sum(lay.itemAt(i).spacerItem() is None for i in range(lay.count())) > 1:     # 하나뿐이면 간격은 쓰이지 않는다
                out += [lay.horizontalSpacing(), lay.verticalSpacing()] if isinstance(lay, QGridLayout) else [lay.spacing()]
            for i in range(lay.count()):
                if lay.itemAt(i).layout() is not None:
                    of(lay.itemAt(i).layout(), out)
        got = []
        for c in [w] + w.findChildren(QWidget):
            if c.window() is w and not isinstance(c, (QScrollBar, scale.Scroller, scale._Body)) \
                    and not c.objectName().startswith("qt_"):
                out = [c.minimumWidth(), c.minimumHeight(), c.maximumWidth(), c.maximumHeight(), c.fontMetrics().height()]
                if c.layout() is not None:
                    of(c.layout(), out)
                got.append((type(c).__name__ + " " + (c.objectName() or c.toolTip()[:20]), out))
        return got

    def test_every_window_becomes_like_a_new_one(self):
        """떠 있는 창을 바꾼 것 = 그 비율에서 새로 연 것. 다르면 rescaled() 가 빠졌거나 px() 를 안 거친 크기가 있다."""
        live = {n: self.open(n) for n in self.make()}
        self.zoom(150)
        for n, w in live.items():
            a, b = self.sizes(w), self.sizes(self.open(n))
            self.assertEqual([x[0] for x in a], [x[0] for x in b], n)
            off = ["%s: %s, 새 창은 %s" % (p[0], p[1], q[1]) for p, q in zip(a, b)
                   if len(p[1]) != len(q[1]) or max(abs(i - j) for i, j in zip(p[1], q[1])) > 1]
            self.assertEqual(off, [], n)

    def test_every_window_comes_back(self):
        """비율을 바꿨다가 되돌리면 창의 크기와 자리가 처음 그대로다."""
        for size in ((3000, 2000), (1366, 728)):
            self.screen(*size)
            live = dict({n: self.open(n) for n in self.make()}, 쓰던창=self.win)
            pump()
            before = {n: w.geometry() for n, w in live.items()}
            for percent in (200, 60, 100):
                self.zoom(percent)
            now = {n: w.geometry() for n, w in live.items()}
            self.assertEqual({n: g for n, g in now.items() if g != before[n]}, {})

    def test_every_window_stays_on_a_small_screen(self):
        self.area = QRect(0, 0, 1366, 728)
        live = {n: self.open(n) for n in self.make()}
        for percent in (150, 300, 50):
            self.zoom(percent)
            for n, w in live.items():
                self.assertTrue(self.area.contains(w.frameGeometry()), "%s %d%%: %s" % (n, percent, w.frameGeometry()))
                sc = scale._scroller(w)
                if sc is None and w.layout() is not None:                   # 스크롤이 없으면 다 들어가야 한다
                    need = scale._least(w.layout(), w.width())
                    self.assertTrue(need.width() <= w.width() + 1 and need.height() <= w.height() + 1,
                                    "%s %d%%: %s < %s" % (n, percent, w.geometry().size(), need))
        self.zoom(300)
        for n in live:                                                      # 그 비율에서 새로 여는 창도
            w = self.open(n)
            if w.testAttribute(Qt.WA_Moved):
                self.assertTrue(self.area.contains(w.frameGeometry()), "%s: %s" % (n, w.frameGeometry()))
            else:                                                           # Qt 가 (진짜) 화면 가운데에 놓는다
                self.assertEqual(w.frameGeometry().size().boundedTo(self.area.size()), w.frameGeometry().size(), n)
            w.close()

    def test_every_window_follows_the_screen(self):
        """크게 볼 때의 최소 크기가 바뀐 작업 영역보다 커도 창은 그 안에 있고, 자리가 돌아오면 제 크기로 돌아온다."""
        self.zoom(200)
        live = dict({n: self.open(n) for n in self.make()}, 쓰던창=self.win)
        box = QMessageBox(QMessageBox.Warning, "제목", "파일을 읽지 못했어요.", QMessageBox.Ok, self.win)
        box.show()
        pump()
        self.screen(3000, 1999)                             # 여기서 새로 놓은 자리가 기준
        before = {n: w.geometry() for n, w in live.items()}
        for size in ((1366, 728), (1024, 560)):
            self.screen(*size)
            for n, w in dict(live, 확인=box).items():
                self.assertTrue(self.area.contains(w.frameGeometry()), "%s %s: %s" % (n, size, w.frameGeometry()))
                w.resize(10, 10)                            # 사용자가 끝까지 줄여도
                self.assertTrue(w.width() <= size[0] and w.height() <= size[1], "%s %s: %s" % (n, size, w.geometry()))
                w.setGeometry(scale._Place.of(w).rect)
            foot = self.win.foot
            self.assertTrue(self.area.contains(QRect(foot.mapToGlobal(QPoint(0, 0)), foot.size())), size)
        self.screen(3000, 1999)
        self.assertEqual({n: w.geometry() for n, w in live.items()}, before)

    def test_generous_minimum_height(self):
        """Qt 가 꺾이는 글을 좁을 때로 셈해 최소 높이를 작업 영역보다 크게 잡아도, 창은 그 안에 있다."""
        class Text(QWidget):
            def __init__(self):
                super().__init__()
                p = self.sizePolicy()
                p.setHeightForWidth(True)
                self.setSizePolicy(p)

            def minimumSizeHint(self):
                return QSize(100, 900)
            sizeHint = minimumSizeHint

            def heightForWidth(self, w):
                return 90000 // max(1, w)
        self.area = QRect(0, 0, 1366, 728)
        d = QDialog()
        QVBoxLayout(d).addWidget(Text())
        d.resize(600, 300)
        d.show()
        pump()
        for v in (100, 200, 100):
            self.zoom(v)
            self.assertLessEqual(d.frameGeometry().height(), 728, v)

    def test_message_boxes(self):
        boxes = []

        def shown(box):
            box.show()
            pump(1)
            boxes.append(box)
            return QMessageBox.Cancel
        self.area = QRect(0, 0, 1366, 728)
        with mock.patch.object(QMessageBox, "exec", shown):
            gui.tell(self.win, "파일을 읽지 못했어요.", "다른 프로그램이 쓰고 있는지 확인하세요.")
            before = boxes[0].size()
            self.zoom(200)
            gui.tell(self.win, "파일을 읽지 못했어요.", "다른 프로그램이 쓰고 있는지 확인하세요.")
        self.assertGreater(boxes[0].width(), before.width() * 1.5)          # 떠 있던 것도, 새로 뜨는 것도
        self.assertLess(abs(boxes[0].width() - boxes[1].width()), 6)
        for b in boxes:
            self.assertTrue(self.area.contains(b.frameGeometry()))

    def test_menus_and_lists(self):
        combo = self.open("창 효과").editor.align_cb
        sizes = {}
        for v in (100, 200, 100):
            self.zoom(v)
            self.win.more_menu.aboutToShow.emit()
            combo.showPopup()
            pump()
            sizes.setdefault(v, []).append((self.win.more_menu.sizeHint().height(), combo.view().sizeHintForRow(0),
                                            combo.view().window().height()))
            combo.hidePopup()
            pump()
        for small, big in zip(sizes[100][0], sizes[200][0]):
            self.assertGreater(big, small * 1.6)
            self.assertLess(big, small * 2.4)
        self.assertEqual(*sizes[100])


class StateTest(Case):
    """바꾸는 동안에도 보던 것과 하던 것이 남는가."""

    @staticmethod
    def picture(w):
        """창과 보이는 부품들의 자리."""
        return [w.geometry().getRect()] + [(type(c).__name__, c.geometry().getRect()) for c in w.findChildren(QWidget)
                                           if c.window() is w and c.isVisible() and not isinstance(c, (scale.Scroller, scale._Body))
                                           and not c.objectName().startswith("qt_scrollarea")]

    def test_the_windows_themselves_stay(self):
        s, rows = self.settings("auto"), dict(self.win._rows)
        for v in (150, 70):
            self.zoom(v)
            self.assertIs(self.win._settings, s)
            self.assertTrue(s.isVisible() and self.win.isVisible())
            self.assertEqual(self.win._rows, rows)

    def test_page_and_scroll_position(self):
        self.area = QRect(0, 0, 3000, 700)
        s = self.settings("auto")
        s.resize(s.minimumWidth() + 60, 420)
        pump()
        page = s.stack.currentWidget()
        bar, body = page.verticalScrollBar(), page.widget()
        self.assertGreater(bar.maximum(), 200)
        target = next(w for w in body.findChildren(QLabel) if w.isVisible() and w.mapTo(body, QPoint(0, 0)).y() > 200)

        def top():
            return target.mapTo(page.viewport(), QPoint(0, 0)).y()
        bar.setValue(target.mapTo(body, QPoint(0, 0)).y())
        self.assertLess(abs(top()), 40)
        for v in (150, 200, 80, 100):
            self.zoom(v)
            self.assertIs(s.stack.currentWidget(), page)
            self.assertLess(abs(top()), 60, v)

    def test_text_cursor_and_focus(self):
        s = self.settings("auto")
        s.activateWindow()
        e = next(x for x in s.findChildren(QLineEdit)
                 if x.isVisible() and not x.isReadOnly() and not isinstance(x.parent(), (QAbstractSpinBox, QKeySequenceEdit)))
        e.setFocus()
        e.setText("인터넷뱅킹")
        e.setCursorPosition(2)
        for v in (150, 300, 100):                           # 300% 에서는 창 전체가 스크롤 안으로 옮겨진다
            self.zoom(v)
            self.assertEqual((e.text(), e.cursorPosition(), e.hasFocus()), ("인터넷뱅킹", 2, True), v)

    def test_back_to_100_is_exactly_as_before(self):
        self.area = QRect(0, 0, 1366, 728)
        s = self.settings("auto")
        s.move(100, 40)
        self.win.move(40, 30)
        pump()
        before = self.picture(self.win), self.picture(s)
        for v in (110, 125, 300, 63, 50, 175, 87, 133, 250):        # 반올림 오차가 쌓이지 않는다
            self.zoom(v)
        self.zoom(100)
        self.assertEqual(self.picture(self.win), before[0])
        self.assertEqual(self.picture(s), before[1])

    def test_nothing_moves_after_the_change(self):
        """바꾼 뒤 처음 그려질 때 이미 제자리다(배치가 뒤늦게 또 움직이면 깜빡여 보인다)."""
        self.area = QRect(0, 0, 1366, 728)
        self.eng.rows.update({i: window(i, "창 %d" % i) for i in range(20, 24)})        # 목록에 스크롤 막대가 생기게
        self.core.changed.emit()
        s = self.settings("auto")
        for v in (110, 300, 100, 50, 200, 100):
            self.core.set_value("ui_scale", v)
            self.win.scaler.apply()
            now = self.picture(self.win), self.picture(s)
            pump(6)
            self.assertEqual((self.picture(self.win), self.picture(s)), now, v)

    def test_size_and_place(self):
        g = self.win.geometry()
        self.zoom(150)
        h = self.win.geometry()
        self.assertEqual((h.width(), h.height()), (round(g.width() * 1.5), round(g.height() * 1.5)))
        self.assertLessEqual((h.center() - g.center()).manhattanLength(), 2)
        self.win.setGeometry(500, 300, 900, 1200)           # 이 비율에서 사용자가 바꾼 크기를 따른다
        pump()
        self.zoom(100)
        self.assertEqual(self.win.size().toTuple(), (600, 800))
        self.zoom(150)
        self.assertEqual(self.win.geometry().getRect(), (500, 300, 900, 1200))

    def test_maximised(self):
        g = self.win.geometry()
        self.win.showMaximized()
        pump()
        self.zoom(150)
        self.assertTrue(self.win.isMaximized())
        self.assertEqual(self.win.scale.more.width(), 36)
        self.win.showNormal()
        self.wait()
        self.assertEqual(self.win.size().toTuple(), (round(g.width() * 1.5), round(g.height() * 1.5)))
        self.win.showMaximized()
        pump()
        self.zoom(100)
        self.win.showNormal()
        self.wait()
        self.assertEqual(self.win.geometry(), g)

    def test_minimised(self):
        g = self.win.geometry()
        self.win.showMinimized()
        pump()
        self.zoom(200)
        self.assertTrue(self.win.isMinimized())
        self.win.showNormal()
        self.wait()
        self.assertEqual(self.win.size().toTuple(), (g.width() * 2, g.height() * 2))

    def test_screen_changes_while_away(self):
        """최소화하거나 최대화해 둔 동안 화면이 작아졌다: 돌아온 창이 그 안에 있다."""
        self.zoom(200)
        g = self.win.geometry()
        for away in (self.win.showMinimized, self.win.showMaximized):
            away()
            pump()
            self.screen(1366, 728)
            self.assertTrue(self.win.isMinimized() or self.win.minimumHeight() <= 728)
            self.win.showNormal()
            self.wait()
            self.assertTrue(self.area.contains(self.win.frameGeometry()), self.win.frameGeometry())
            self.screen(3000, 2000)
            self.assertEqual(self.win.geometry(), g)

    def test_moved_to_a_smaller_monitor(self):
        """끌고 있는 창의 크기는 건드리지 않되, 그 모니터에 맞게 줄일 수는 있다."""
        self.zoom(200)
        for w in (self.win, self.settings()):
            self.area, g = QRect(0, 0, 1366, 720), w.geometry()
            app.sendEvent(w, QEvent(QEvent.ScreenChangeInternal))
            pump()
            self.assertEqual(w.geometry(), g)
            w.resize(100, 100)
            self.assertTrue(w.width() <= 1366 and w.height() <= 720, w.geometry())
            self.area = QRect(0, 0, 3000, 2000)

    def test_scrolls_when_it_does_not_fit(self):
        """작은 화면에서 300%: 창 전체가 스크롤되고, 되돌릴 단추가 있는 맨 아랫줄은 늘 보인다."""
        self.area = QRect(0, 0, 1366, 728)
        self.win.move(40, 30)
        pump()
        before = self.picture(self.win)
        self.zoom(300)
        sc = scale._scroller(self.win)
        self.assertGreater(sc.verticalScrollBar().maximum(), 0)
        for v in (0, sc.verticalScrollBar().maximum()):
            sc.verticalScrollBar().setValue(v)
            for b in (self.win.scale.less, self.win.scale.num, self.win.btn_settings):
                r = QRect(b.mapTo(self.win, QPoint(0, 0)), b.size())
                self.assertTrue(b.isVisible() and self.win.rect().contains(r), (b, r))
        self.assertFalse(self.win.effect_box.verticalScrollBar().isVisible())       # 스크롤 안의 스크롤은 없다
        self.zoom(100)
        self.assertFalse(sc.verticalScrollBar().isVisible())
        self.assertEqual(self.picture(self.win), before)
        self.win.resize(self.win.minimumWidth(), 600)       # 한 번 스크롤되었던 창도 좁히면 접힌다
        pump()
        self.assertEqual((self.win.btn_settings.text(), sc.horizontalScrollBar().maximum()), ("", 0))


class LeftoverTest(Case):
    def test_thirty_changes_leave_nothing_behind(self):
        self.settings("auto")

        def count():
            return (len(app.allWidgets()), len(app.topLevelWidgets()), self.core.receivers(SIGNAL("changed()")),
                    len(self.win.findChildren(QObject)), len(self.win._settings.findChildren(QObject)))
        for v in (300, 50, 100):                            # 처음 한 번 생기는 것(스크롤 등)은 뺀다
            self.zoom(v)
        before = count()
        for i in range(30):
            self.zoom((110, 125, 300, 80, 50, 100)[i % 6])
        self.assertEqual(count(), before)

    def test_closed_dialogs_are_deleted(self):
        s = self.settings("auto")
        for what in (self.win.add_sized, lambda: gui.ask_text(self.win, "제목", "이름"), s._add_auto_app, s._edit_share_apps):
            with mock.patch.object(QDialog, "exec", lambda _d: 0):
                what()
                pump()
                n = len(app.allWidgets())
                for _ in range(3):
                    what()
                    pump()
            self.assertEqual(len(app.allWidgets()), n)

    def test_nothing_flashes_up(self):
        """바꾸는 동안 창이 새로 뜨거나 사라졌다 나타나지 않는다."""
        self.area = QRect(0, 0, 1366, 728)
        self.settings("auto")
        seen = []

        class Watch(QObject):
            def eventFilter(self, w, ev):
                if ev.type() in (QEvent.Show, QEvent.Hide) and isinstance(w, QWidget) and w.isWindow():
                    seen.append((type(w).__name__, ev.type()))
                return False
        watch = Watch()
        app.installEventFilter(watch)
        self.addCleanup(app.removeEventFilter, watch)
        for v in (150, 300, 50, 100):
            self.zoom(v)
        self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
