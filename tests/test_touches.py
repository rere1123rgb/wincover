# -*- coding: utf-8 -*-
"""창 안의 알림, 물음표, 목록의 표시, 효과 견본, 지금 쓰는 이미지, 원격 접속 표시, 소리 끄기 스위치."""
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PIL import Image                                               # noqa: E402
from PySide6.QtCore import QEvent, QKeyCombination, QPoint, QRect, Qt       # noqa: E402
from PySide6.QtGui import QKeySequence                              # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QAbstractButton, QApplication, QLabel, QWidget        # noqa: E402

from wincover import config, controls, gui, settings_window, widgets        # noqa: E402
import test_notice                                                  # noqa: E402
import test_windows                                                 # noqa: E402
from test_undo import panel, window                                 # noqa: E402

app = QApplication.instance() or QApplication([])


def area(w, inside):
    """창 inside 안에서의 자리."""
    return QRect(w.mapTo(inside, QPoint(0, 0)), w.size())


class Base(unittest.TestCase):
    setUp, settings, drop_all = test_windows.WindowsTest.setUp, test_windows.WindowsTest.settings, staticmethod(test_windows.WindowsTest.drop_all)

    def rows(self, n):
        self.eng.rows = {i: window(i, "창 %d" % i) for i in range(1, n + 1)}
        self.core.changed.emit()
        app.processEvents()


class ToastTest(Base):
    def test_out_of_the_way(self):
        """목록 아래쪽에만 떠서 효과, 아래 단추, 위 단추를 가리지 않는다. [되돌리기]만 클릭을 받는다."""
        self.win.show()
        for n in (0, 1, 4):
            self.rows(n)
            for w, h in ((560, 507), (430, 470), (900, 800)):
                self.win.resize(w, h)
                app.processEvents()
                for text in ("‘영역 1’을 삭제했어요", "‘%s’을 목록에서 뺐어요" % ("아주 긴 이름 " * 12)):
                    self.win.toast.show_text(text, True)
                    t = self.win.toast.geometry().united(self.win.toast.undo.geometry())
                    self.assertTrue(self.win.rect().contains(t), (n, w, h))
                    for other in (self.win.foot, self.win.bar, self.win.hero, self.win.effect):
                        self.assertFalse(t.intersects(area(other, self.win)), (n, w, h, other))
                    self.assertTrue(self.win.toast.geometry().contains(self.win.toast.undo.geometry()))
        self.assertTrue(self.win.toast.testAttribute(Qt.WA_TransparentForMouseEvents))
        at = self.win.toast.geometry()
        self.assertNotIn(self.win.childAt(at.topLeft() + QPoint(12, at.height() // 2)), (self.win.toast, self.win.toast.text))
        self.assertIs(self.win.childAt(self.win.toast.undo.geometry().center()), self.win.toast.undo)

    def test_goes_soon_but_not_from_under_the_mouse(self):
        t = self.win.toast
        self.win.show()
        self.assertLessEqual(t.MS, 3000)
        t.show_text("가", True)
        with mock.patch.object(t.undo, "underMouse", lambda: True):
            t._over()
            self.assertTrue(t.isVisible() and t.undo.isVisible())
        t._over()
        self.assertFalse(t.isVisible() or t.undo.isVisible())
        t.show_text("나")
        self.assertFalse(t.undo.isVisible())

    def test_beside_the_heading_of_the_settings(self):
        s = self.settings()
        s.show()
        for page in ("general", "boss", "advanced"):
            s.show_page(page)
            app.processEvents()
            s.toast.show_text("설정을 초기화했어요", True)
            t = s.toast.geometry()
            self.assertFalse(t.intersects(area(s.stack, s)) or t.intersects(area(s.head_help, s)) and s.head_help.isVisible(), page)
            self.assertEqual(s.toast.text.text().count("\n"), 0)


class HelpTest(Base):
    def test_click_keeps_it_open(self):
        s = self.settings()
        s.show()
        dot = next(d for d in s.findChildren(controls.HelpDot) if d.isVisible())
        dot.click()
        pop = dot.findChild(controls.HelpPop)
        self.assertTrue(pop.isVisible())
        self.assertEqual(pop.text.text(), dot.toolTip())
        self.assertTrue(dot.event(test_event()))            # 마우스를 올렸을 때의 것이 겹쳐 뜨지 않는다
        QTest.keyClick(pop, Qt.Key_Escape)
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertIsNone(dot.findChild(controls.HelpPop))
        dot.click()
        QTest.mouseClick(dot.findChild(controls.HelpPop), Qt.LeftButton)
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        self.assertIsNone(dot.findChild(controls.HelpPop))


def test_event():
    from PySide6.QtGui import QHelpEvent
    return QHelpEvent(QEvent.ToolTip, QPoint(1, 1), QPoint(1, 1))


test_event.__test__ = False


class RowTest(Base):
    def test_tag_opens_the_settings_of_that_entry(self):
        style = {k: self.cfg[k] for k in config.STYLE_KEYS}
        self.eng.rows = {1: window(1, "가"), 2: window(2, "나", style=style), 3: panel(3, "영역 1", (0, 0, 9, 9), style=style)}
        self.core.changed.emit()
        opened = []
        self.win.open_style = opened.append
        self.assertTrue(self.win._rows[1].tag_own.isHidden())
        for i in (2, 3):
            tag = self.win._rows[i].tag_own
            self.assertFalse(tag.isHidden())
            QTest.mouseClick(tag, Qt.LeftButton)
        self.assertEqual(opened, [2, 3])

    def test_title_of_one_window(self):
        """'작업 표시줄 제목'은 창의 설정에 있고 영역에는 없다. 설정의 안내가 그렇게 말한다."""
        self.eng.rows = {1: window(1, "가"), 2: panel(2, "영역 1", (0, 0, 9, 9))}
        for i, there in ((1, True), (2, False)):
            d = widgets.StyleDialog(self.core, i, self.win)
            self.addCleanup(d.close)
            self.assertEqual(d.title_cb is not None, there)
        s = self.settings()
        self.assertTrue(any("영역은 창이 아니라서" in r.note.text() for r in s.findChildren(controls.Row)))

    def test_title_that_looks_like_markup(self):
        """창 제목은 웹 페이지가 정한다. <img> 같은 것이 있어도 글자 그대로 보인다."""
        title, seen = "<img src=p.png> & <b>표</b> - MDN", []
        self.eng.rows = {1: window(1, title)}
        self.core.changed.emit()

        def look(box):
            seen.extend((q.textFormat(), q.text()) for q in box.findChildren(QLabel) if title in q.text().replace("\n", " "))
        with mock.patch.object(gui.QMessageBox, "exec", look):
            gui.ask(self.win, "제목", "‘%s’ 뺄까요?" % title, "· %s\n· 둘째 줄" % title, "빼기")
            gui.tell(self.win, title)
        self.assertEqual([f for f, _t in seen], [Qt.PlainText] * 3)
        self.assertIn("\n· 둘째 줄", seen[1][1])
        self.win.toast.show_text(title)
        self.assertEqual(self.win.toast.text.textFormat(), Qt.PlainText)
        self.core.remove(1)
        for tip in (self.win._rows[1].name.toolTip(), self.win.btn_undo.toolTip(), controls.ElidedLabel(title).toolTip()):
            self.assertIn("&lt;img src=p.png&gt; &amp; &lt;b&gt;", tip)


class PickTest(Base):
    picker = test_windows.WindowsTest.picker

    def test_taken_off_the_list_while_picking(self):
        """창 고르기를 띄워 둔 사이에 목록에서 뺀 창도 고르면 가린다."""
        d, _selected = self.picker(3, w1=True, w2=False)
        self.eng.rows.pop(1)
        for i in (1, 2):
            d.cards[i].set_selected(True)
        with mock.patch.object(self.core, "add_window") as add:
            d.confirm()
        self.assertEqual(([c.args[0] for c in add.call_args_list], self.eng.rows[2]["enabled"]), ([1], True))


class HotkeyTest(Base):
    def test_shift_with_digits_and_symbols(self):
        """Shift 와 함께 누르면 Qt 는 ! 로 알려 주지만, 칸과 설정에는 1 로 적힌다."""
        for up, low in zip("!@#$%^&*()_+{}|:\"<>?~", "1234567890-=[]\\;',./`"):
            got = gui.qt_to_hotkey(QKeySequence(QKeyCombination(Qt.ControlModifier | Qt.ShiftModifier, Qt.Key(ord(up)))))
            self.assertEqual(got, "Ctrl+Shift+" + low)
            self.assertIsNotNone(gui.eng.parse_hotkey(got), got)
        r = settings_window.HotkeyRow(self.core, "hotkey")
        self.addCleanup(r.release)
        r.edit.setKeySequence(QKeySequence("Ctrl+Shift+!"))
        r._finished()
        self.assertEqual((self.cfg["hotkey"], r.edit.keySequence().toString(), r.warn.text()), ("Ctrl+Shift+1", "Ctrl+Shift+1", ""))


class UpdateTest(Base):
    def test_cover_switched_on_while_downloading(self):
        """받는 사이에 켰으면: 눌러서 하는 것은 그대로 설치하고, 저절로 하던 것은 꺼질 때까지 미룬다."""
        for auto in (True, False):
            c, p = self.core, mock.Mock()
            self.eng.away, self.eng.rows = "", {}
            c.quit, c.manifest = mock.Mock(), mock.Mock(version=7, date="", note="", items=[])
            with mock.patch.object(gui.threading, "Thread"):
                c.start_download(auto=auto)
                self.eng.rows = {1: window(1, "가")}
                c._on_inst_ready(p)
            self.assertEqual((c.quit.called, c.update_busy, c.auto_pending), (not auto, False, auto))
            c.auto_pending = False

    def test_boss_key_while_updating(self):
        """보스 키를 누르면 끝내지 않고 기다렸다가, 풀리면 이어서 설치한다."""
        c = self.core
        now = lambda target, args=(), **_k: mock.Mock(start=lambda: target(*args))
        for name in ("panic", "vanished", "away"):
            d, p = self.ready()
            c.updater, c._zip = mock.Mock(), "a.zip"
            c.updater.launch_installer.return_value = p
            with mock.patch.object(gui.installer, "call_off") as off, mock.patch.object(gui.threading, "Thread", now), \
                    mock.patch.object(gui.installer, "keep_window"):
                setattr(self.eng, name, "solid" if name == "away" else True)
                c._on_inst_ready(p)
                self.assertEqual((off.call_count, c.quit.called, c.update_busy, c._boss_t.isActive()), (1, False, True, True), name)
                self.assertEqual((d.title.text(), d.btn1.text(), d.btn1.isHidden()), ("잠시 멈췄어요", "취소", False))
                c._go_on()
                self.assertTrue(c._boss_t.isActive())
                setattr(self.eng, name, "" if name == "away" else False)
                c._go_on()
            self.assertEqual((c.updater.launch_installer.call_args[0], c.quit.called, c._boss_t.isActive()), (("a.zip",), True, False))
            d.close()

    def test_cancelled_while_waiting_for_the_boss_key(self):
        c = self.core
        d, _p = self.ready()
        c.updater = mock.Mock()
        self.eng.panic = True
        c._on_dl_done("a.zip")
        d.btn1.click()
        c._go_on()
        self.assertEqual((c.updater.launch_installer.called, c.update_busy, c._boss_t.isActive(), d.title.text()), (False, False, False, "새 버전이 있어요"))

    def test_boss_key_was_on_already(self):
        """보스 키가 켜져 있을 때 누르면 물어보고 그대로 한다."""
        c, p = self.core, mock.Mock()
        self.eng.away, self.eng.vanished = "", True
        c.quit, c.manifest = mock.Mock(), mock.Mock(version=7, date="", note="", items=[])
        d = gui.UpdateDialog(c, self.win, mock.Mock(kind="available", manifest=c.manifest))
        self.addCleanup(d.close)
        for yes in (False, True):
            with mock.patch.object(gui, "ask", return_value=(yes, False)) as ask, mock.patch.object(gui.threading, "Thread"):
                d.start_update()
            self.assertEqual((ask.call_count, c.update_busy), (1, yes))
        c._on_inst_ready(p)
        self.assertTrue(c.quit.called)

    def ready(self):
        """설치하는 쪽이 준비를 마쳤을 때까지 간 업데이트 창과 그 프로세스."""
        c, p = self.core, mock.Mock()
        self.eng.away, self.eng.rows = "", {}
        c.quit, c.manifest = mock.Mock(), mock.Mock(version=7, date="", note="<img src=x>", items=[])
        with mock.patch.object(gui.threading, "Thread"):
            d = gui.UpdateDialog(c, self.win, mock.Mock(kind="available", manifest=c.manifest))
            self.addCleanup(d.close)
            self.assertEqual(d.body.textFormat(), Qt.PlainText)
            d.start_update()
        d._on_progress(9, 9)
        return d, p

    def test_window_closed_while_installing(self):
        d, p = self.ready()
        d.close()
        with mock.patch.object(gui.installer, "call_off") as off, mock.patch.object(gui.threading, "Thread", lambda target, args, **_k: mock.Mock(start=lambda: target(*args))):
            self.core._on_inst_ready(p)
        self.assertEqual((off.call_args[0][0], self.core.quit.called, self.core.update_busy), (p, False, False))

    def test_not_while_something_is_asked(self):
        """확인 창이나 파일 고르는 창이 떠 있으면 저절로 하는 업데이트는 조금 뒤로 미룬다."""
        c = self.core
        self.eng.away, self.eng.rows = "", {}
        self.cfg["update_auto"], c.manifest = True, mock.Mock(version=7)
        with mock.patch.object(c, "start_download") as go, mock.patch.object(gui.QApplication, "activeModalWidget", lambda: self.win):
            c.try_auto_install()
            self.assertEqual((go.called, c.auto_pending, c._again_t.isActive()), (False, True, True))
        with mock.patch.object(c, "start_download") as go:
            c._auto_again()
            self.assertEqual((go.called, c.auto_pending), (True, False))


class SaveTest(Base):
    def test_said_once(self):
        said = []
        self.core.notify_once.connect(said.append)
        for ok, n in ((True, 0), (False, 1), (False, 1), (True, 1), (False, 2)):
            with mock.patch.object(config, "save", return_value=ok):
                self.core._flush()
            self.assertEqual(len(said), n)


class AwayTest(Base):
    def test_region_of_a_monitor_that_is_away(self):
        self.eng.rows = {-1: test_windows.panel(-1, "영역 1", (1, 2, 30, 40)), -2: test_windows.panel(-2, "영역 2", (1, 2, 30, 40), away=True)}
        self.core.changed.emit()
        a, b = (self.win._rows[i].hint for i in (-1, -2))
        self.assertEqual((a.isHidden(), b.isHidden(), b.text()), (True, False, "이 영역이 있던 모니터가 지금은 연결되어 있지 않아요"))


class SampleTest(Base):
    def test_every_value_shows(self):
        base = {k: config.DEFAULTS[k] for k in config.STYLE_KEYS}
        for mode, changes in (("blur", ({"gray": True}, {"two_tone": True}, {"strength": 90})), ("near", ({"two_tone": True}, {"dim": 50})),
                              ("mosaic", ({"gray": True}, {"two_tone": True}))):
            tile = widgets.EffectTile(mode, "가", "")
            for c in changes:
                self.assertTrue(set(c) <= set(tile.USES[mode]), (mode, c))
                self.assertNotEqual(widgets.effect_sample(mode, base).tobytes(), widgets.effect_sample(mode, dict(base, **c)).tobytes(), (mode, c))

    def test_present_image_can_go(self):
        with tempfile.TemporaryDirectory() as d:
            pics = [os.path.join(d, "%d.png" % i) for i in range(3)]
            for i, p in enumerate(pics):
                Image.new("RGB", (40, 30), (80 * i, 0, 0)).save(p)
            self.cfg.update(cover_mode="image", image=pics[0], recent_images=list(pics))
            self.core.changed.emit()
            bar = self.win.effect
            self.assertEqual((bar.now_image.path, [t.path for t in bar.recent.thumbs]), (pics[0], pics[1:]))
            QTest.keyClick(bar.now_image, Qt.Key_Delete)
            self.assertEqual((self.cfg["image"], self.cfg["recent_images"], bar.now_image), ("", pics[1:], None))
            self.assertEqual([t.path for t in bar.recent.thumbs], pics[1:])
            bar.recent.thumbs[0].click()
            self.assertEqual((self.cfg["image"], bar.now_image.path), (pics[1], pics[1]))
            self.core.set_value("image", os.path.join(d, "없음.png"))       # 옮기거나 지운 파일도 지울 수 있다
            self.assertEqual(bar.now_image.path, os.path.join(d, "없음.png"))
            QTest.mouseClick(bar.now_image, Qt.LeftButton, pos=bar.now_image._cross().center().toPoint())
            self.assertEqual(self.cfg["image"], "")


class SettingsRowTest(Base):
    def test_remote_mode_says_when_it_is_on_by_itself(self):
        s = self.settings("advanced")
        sw, r = s.sw["remote_view"], s.r_remote
        for found, asked, want in ((False, False, (False, True, "")), (True, False, (True, False, "자동으로 켜짐")), (True, True, (True, True, "")),
                                   (False, True, (True, True, "")), (False, False, (False, True, ""))):
            self.eng.remote_on = found
            self.cfg["remote_view"] = asked
            self.core.changed.emit()
            self.assertEqual((sw.isChecked(), sw.isEnabled(), r.tag.text()), want, (found, asked))
            self.assertEqual("저절로 꺼져요" in r.note.text(), found and not asked)
            self.assertEqual(self.cfg["remote_view"], asked)

    def test_sound(self):
        self.assertFalse(config.DEFAULTS["cover_mute"])
        self.assertIn("cover_mute", config.PRESET_KEYS)
        self.assertIn("cover_mute", gui.PRESET_LABELS)
        s = self.settings()
        s.sw["cover_mute"].click()
        self.assertTrue(self.cfg["cover_mute"])
        self.core.set_scope("share")
        self.assertFalse(s.r_mute.isEnabled())
        self.core.set_scope("both")
        self.assertTrue(s.r_mute.isEnabled())


class QuietTest(test_notice.Case):
    def test_bell(self):
        b = self.win.btn_bell
        off = b.property("wcIcon")[0]
        self.assertIn("꺼짐", b.toolTip())
        b.click()
        self.assertTrue(self.cfg["notices"])
        self.assertIn("켜짐", b.toolTip())
        self.assertNotEqual(b.property("wcIcon")[0], off)
        self.core.set_option("notices", False)
        self.assertEqual(b.property("wcIcon")[0], off)

    def test_bell_beside_the_switch(self):
        s = self.win.show_settings("general") or self.win._settings
        mark = s.findChild(controls.BellMark)
        for on in (True, False):
            self.core.set_option("notices", on)         # 메인 창의 종을 눌렀을 때처럼 밖에서 바뀐다
            QApplication.processEvents()
            mark.grab()
            self.assertEqual(mark.shown, "bell" if on else "bell_off")
        QTest.mouseClick(mark, Qt.LeftButton)
        self.assertTrue(self.cfg["notices"])

    def test_only_the_tray_hint_by_itself(self):
        self.assertFalse(config.DEFAULTS["notices"])
        self.core.notify.emit("가")
        self.core.notify_undo.emit("나")
        self.assertIsNone(self.shown())
        self.win.show()
        self.win.close()
        self.assertIn("트레이", self.shown().text.text())
        self.shown().close()
        self.win.show()
        self.win.close()
        self.assertIsNone(self.shown())


if __name__ == "__main__":
    unittest.main()
