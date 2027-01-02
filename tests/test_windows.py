# -*- coding: utf-8 -*-
"""메인 창·설정 창: 화면에 보이는 값과 설정이 서로 맞는가."""
import copy
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QEvent, QObject, Qt                      # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMenu, QPushButton, QScrollArea, QWidget   # noqa: E402

from wincover import config, decoys, gui, settings_window, theme, updater, widgets      # noqa: E402
from wincover.lab import LabWindow                                  # noqa: E402
from wincover.widgets import RegionDialog, StyleDialog              # noqa: E402
from wincover.wizard import Wizard                                  # noqa: E402
from test_undo import FakeEngine, panel, window                     # noqa: E402

app = QApplication.instance() or QApplication([])


class WindowsTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(config, "save")
        p.start()
        self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.eng = FakeEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.win = gui.MainWindow(self.core)
        self.addCleanup(self.drop_all)

    @staticmethod
    def drop_all():
        """창을 남겨 두면 앱 전체를 다시 칠하는 시험이 한참 걸린다."""
        for w in app.topLevelWidgets():
            if w.parent() is None:
                w.close()
                w.deleteLater()
        app.sendPostedEvents(None, QEvent.DeferredDelete)

    def settings(self, page="general"):
        self.win.show_settings(page)
        s = self.win._settings
        self.addCleanup(s.close)
        return s

    def picker(self, n=6, **listed):
        """창 n 개가 떠 있는 창 고르기. listed = {w번호: 켜져 있는가} 는 이미 목록에 있는 것."""
        for name, on in listed.items():
            self.eng.rows[int(name[1:])] = window(int(name[1:]), name, enabled=on)
        wins = [(i, "창 %d - %s (a.exe)" % (i, "메모" if i % 2 else "표")) for i in range(1, n + 1)]
        with mock.patch.object(gui.eng, "list_windows", lambda: wins), \
                mock.patch.object(gui.eng, "window_exe", lambda h: ("C:/a.exe", "a.exe")), \
                mock.patch.object(gui.eng, "window_thumbnail", lambda *a: None), \
                mock.patch.object(self.eng, "title_of", lambda h: wins[h - 1][1], create=True):
            d = gui.PickerDialog(self.core, self.win)
        self.addCleanup(d.close)
        d.show()
        return d, lambda: [h for h, c in d.cards.items() if c.selected]

    @staticmethod
    def click(card, *mods):
        QTest.mouseClick(card, Qt.LeftButton, mods[0] if mods else Qt.NoModifier)

    def test_pick_a_range_with_shift(self):
        d, sel = self.picker(8)
        self.click(d.cards[2])
        self.click(d.cards[5], Qt.ShiftModifier)
        self.assertEqual((sel(), d.ok.text()), ([2, 3, 4, 5], "4개 가리기"))
        self.click(d.cards[1], Qt.ShiftModifier)            # 거꾸로도. 처음 누른 창에서부터
        self.assertEqual(sel(), [1, 2, 3, 4, 5])
        self.click(d.cards[4])                              # 푼 것에서부터면 그 사이도 푼다
        self.click(d.cards[2], Qt.ShiftModifier)
        self.assertEqual(sel(), [1, 5])
        d.cards[8].setFocus()
        QTest.keyClick(d.cards[8], Qt.Key_Space)
        QTest.keyClick(d.cards[6], Qt.Key_Space, Qt.ShiftModifier)
        self.assertEqual(sel(), [1, 5, 6, 7, 8])

    def test_a_range_is_what_is_seen(self):
        d, sel = self.picker(8, w4=True, w5=False)
        self.click(d.cards[1])
        d.search.setText("메모")                             # 홀수만 보인다
        self.click(d.cards[7], Qt.ShiftModifier)
        self.assertEqual(sel(), [1, 3, 5, 7])
        d.search.clear()
        self.click(d.cards[1])                              # 1 은 풀렸다
        self.click(d.cards[2])
        self.click(d.cards[6], Qt.ShiftModifier)
        self.assertEqual(sel(), [2, 3, 5, 6, 7])            # 이미 가리는 중인 4 는 건너뛴다
        self.assertEqual([d.cards[i].badge.text() for i in (4, 5)], ["가리는 중", "목록에 있음"])

    def test_pick_all(self):
        d, sel = self.picker(6, w2=True)
        self.assertEqual((d.btn_all.isEnabled(), d.btn_none.isEnabled(), d.ok.isEnabled()), (True, False, False))
        d.btn_all.click()
        self.assertEqual((sel(), d.btn_all.isEnabled(), d.btn_none.isEnabled()), ([1, 3, 4, 5, 6], False, True))
        d.search.setText("메모")
        d.btn_none.click()                                  # 안 보이는 것까지
        self.assertEqual((sel(), d.btn_none.isEnabled()), ([], False))
        d.btn_all.click()                                   # 보이는 것만
        self.assertEqual(sel(), [1, 3, 5])
        d.search.clear()
        d.cards[1].setFocus()
        QTest.keyClick(d.cards[1], Qt.Key_A, Qt.ControlModifier)
        self.assertEqual(sel(), [1, 3, 4, 5, 6])
        d.confirm()
        self.assertEqual(sorted(p[1] for p in self.eng.posts if p[0] == "add"), [1, 3, 4, 5, 6])

    def test_a_pc_that_cannot_draw_with_the_gpu(self):
        s = self.settings("advanced")
        self.assertTrue(s.r_gpu.isEnabled())
        self.eng.gpu_available, self.eng.ready = False, mock.Mock(is_set=lambda: False)     # 아직 확인하는 중
        s.refresh()
        self.assertTrue(s.r_gpu.isEnabled())
        self.eng.ready = mock.Mock(is_set=lambda: True)
        s.refresh()
        self.assertFalse(s.r_gpu.isEnabled())
        self.assertIn("쓸 수 없어요", s.r_gpu.note.text())
        w = Wizard(self.core)
        self.assertFalse(w.r_gpu.isEnabled())
        s._copy_report()
        self.assertIn("하드웨어 가속 쓸 수 없음", app.clipboard().text())

    def test_no_part_of_a_window_shows_up_alone(self):
        """창의 부품이 어디에도 안 들어간 채로 보이면 작은 창이 번쩍인다."""
        alone = []

        class Watch(QObject):
            def eventFilter(self, w, ev):
                if ev.type() == QEvent.Show and isinstance(w, QWidget) and w.isWindow() \
                        and not isinstance(w, (QDialog, QMenu, gui.MainWindow, settings_window.SettingsWindow, LabWindow)):
                    alone.append(type(w).__name__)
                return False
        watch = Watch()
        app.installEventFilter(watch)
        self.addCleanup(app.removeEventFilter, watch)
        self.win.show()
        self.eng.rows = {1: window(1, "메모장 - notepad.exe"), 2: panel(2, "영역 1", (0, 0, 300, 200)),
                         3: dict(panel(3, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True)}
        self.core.changed.emit()
        s = self.settings()
        for key, _name, _icon in s.PAGES:
            s.show_page(key)
            app.processEvents()
        windows = [Wizard(self.core), RegionDialog(self.core), LabWindow(self.core)]
        for u in ("share", "near", "both"):
            windows[0].cards[u].click()
            windows[0]._next()
            windows[0]._go(0)
        for t in (None, 1, 2, 3):
            windows.append(StyleDialog(self.core, t))
        for w in windows:
            w.show()
            app.processEvents()
            w.close()
        self.assertEqual(alone, [])

    # ---- 메인 창
    def test_rows_follow_targets(self):
        self.win.show()
        self.assertFalse(self.win.empty.isHidden())
        self.eng.rows = {1: window(1, "메모장 - notepad.exe"), 2: panel(2, "영역 1", (0, 0, 300, 200)),
                         3: dict(panel(3, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True)}
        self.core.changed.emit()
        self.assertTrue(self.win.empty.isHidden())
        rows = self.win._rows
        self.assertEqual(sorted(rows), [1, 2, 3])
        self.assertIsNone(rows[1].btn_adjust)               # 창에는 [위치·크기 조절]이 없고, 영역에는 있다
        self.assertIsNotNone(rows[2].btn_adjust)
        self.assertIsNone(rows[3].btn_lock)
        rows[2].cb.click()
        self.assertIn(("enable", 2, False), self.eng.posts)
        rows[1].btn_lock.click()
        self.assertIn(("lock", 1, False), self.eng.posts)

    def test_row_says_why_a_window_cannot_be_read(self):
        cases = (({}, "", False), (dict(capture_ok=False), gui.CAPTURE_WARN, False),
                 (dict(capture_ok=False, admin=True), gui.CAPTURE_WARN_ADMIN, True), (dict(spot_ok=False), gui.SPOT_WARN, False),
                 (dict(bar_ok=False, admin=True), gui.BAR_WARN_ADMIN, True), (dict(bar_ok=False), "", False),
                 (dict(spot_ok=False, admin=True), gui.SPOT_WARN_ADMIN, True), (dict(admin=True), "", False))
        for kw, text, button in cases:                      # 관리자 권한 프로그램이어도 잘 되고 있으면 아무 말도 하지 않는다
            self.eng.rows = {1: window(1, "메모장 - notepad.exe", **kw)}
            self.core.changed.emit()
            r = self.win._rows[1]
            self.assertEqual((r.warn.text(), r.warn.isHidden(), r.btn_admin.isHidden()), (text, not text, not button), kw)

    def test_row_hint_is_hidden_when_empty(self):
        self.eng.rows = {3: dict(panel(3, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True)}
        self.core.changed.emit()
        self.assertFalse(self.win._rows[3].hint.isHidden())
        self.eng.rows[3]["away"] = True
        self.core.changed.emit()
        self.assertIn("연결되어 있지 않아요", self.win._rows[3].hint.toolTip() + self.win._rows[3].hint.text())
        self.eng.rows[3]["enabled"] = False
        self.core.changed.emit()
        self.assertTrue(self.win._rows[3].hint.isHidden())

    def test_row_icons_follow_the_theme(self):
        """영역·모니터의 아이콘은 칸의 색으로 그려 둔 그림이다. 어둡게로 바뀌면 목록을 다시 읽기 전에도 따라간다."""
        self.addCleanup(theme.apply, False)
        theme.apply(False)
        self.eng.rows = {2: panel(2, "영역 1", (0, 0, 300, 200)),
                         3: dict(panel(3, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True)}
        self.core.changed.emit()

        def tiles():
            return [r.ic.pixmap().toImage().pixelColor(r.ic.width() // 2, 2).name() for r in self.win._rows.values()]
        for dark in (True, False):
            theme.apply(dark)
            self.assertEqual(tiles(), [theme.c("soft").name()] * 2)

    def test_ctrl_z(self):
        """메인 창과 설정 창에서 Ctrl+Z 로 되돌린다."""
        self.eng.rows = {3: panel(3, "영역 1", (0, 0, 300, 200))}
        self.win.show()
        for w in (self.win, self.settings()):
            w.activateWindow()
            app.processEvents()
            self.core.remove(3)
            self.assertEqual(self.eng.rows, {})
            QTest.keyClick(w, Qt.Key_Z, Qt.ControlModifier)
            self.assertEqual(list(self.eng.rows), [3])

    # ---- 영역의 크기와 위치
    def test_region_fields_follow_the_region(self):
        """창을 열어 둔 채 영역을 끌어서 옮길 수 있다. 칸 하나를 고치면 그것만 바뀐다."""
        def put(*rect):
            self.eng.rows[-1]["rect"] = rect
            self.core.changed.emit()

        def shown():
            return [b.value() for b in d.pos + d.size]

        def sent():
            return next(list(p[2]) for p in reversed(self.eng.posts) if p[0] == "rect")
        self.eng.rows = {-1: panel(-1, "영역 1", (300, 200, 400, 250))}
        d = StyleDialog(self.core, -1)
        d.show()
        d.activateWindow()
        app.processEvents()
        left, wide = d.pos[0], d.size[0]
        left.setFocus()
        left.selectAll()
        put(900, 500, 400, 250)
        self.assertEqual((shown(), left.lineEdit().selectedText()), ([900, 500, 400, 250], "900"))
        wide.setFocus()
        wide.selectAll()
        QTest.keyClicks(wide, "45")                         # 치는 중인 칸은 두고 나머지만 따라간다
        put(910, 510, 420, 260)
        self.assertEqual((shown()[:2], shown()[3], wide.lineEdit().text()), ([910, 510], 260, "45"))
        self.eng.busy = True                                # 보낸 값이 아직 영역에 닿지 않는다
        QTest.keyClicks(wide, "0")
        QTest.keyClick(wide, Qt.Key_Return)
        self.assertEqual(sent(), [910, 510, 450, 260])
        d.size[1].setValue(300)                             # 앞의 것이 영역에 닿기 전에 또 고친다
        self.assertEqual(sent(), [910, 510, 450, 300])
        put(910, 510, 450, 300)
        d._late.stop()
        put(50, 60, 450, 300)
        d.size[1].setValue(320)
        self.assertEqual(sent(), [50, 60, 450, 320])
        d._late.timeout.emit()                              # 영역이 받아들이지 않은 값은 원래대로
        self.assertEqual(shown(), [50, 60, 450, 300])
        d.reject()

    def test_effect_and_strength(self):
        self.win.effect.tiles["mosaic"].click()
        self.assertEqual(self.cfg["cover_mode"], "mosaic")
        self.win.effect.tiles["decoy"].click()
        self.assertEqual(self.cfg["decoy_image"], "excel")
        self.core.set_value("cover_mode", "solid")
        self.assertTrue(self.win.effect.tiles["solid"].isChecked())

    def test_own_settings_are_marked(self):
        """개별 설정이 걸린 항목은 효과 이름까지 표시하고, 공통 효과 아래에 몇 개가 안 바뀌는지 알린다. 좁으면 짧은 말로."""
        self.eng.rows.update({7: window(7, "아주 긴 제목을 가진 창 하나"), 8: window(8, "메모")})
        self.core.changed.emit()
        self.assertTrue(self.win.own_note.isHidden())
        self.eng.rows[7]["style"] = {"cover_mode": "solid"}
        self.core.changed.emit()
        row = self.win._rows[7]
        self.win.show()
        self.win.resize(900, 700)
        app.processEvents()
        self.assertEqual((row.tag_own.text(), self.win._rows[8].tag_own.isHidden()), ("개별 설정 적용 중 · 단색", True))
        self.assertFalse(self.win.own_note.isHidden())
        self.assertIn("1개", self.win.own_note.text())
        self.win.resize(self.win.minimumWidth(), 700)
        app.processEvents()
        self.assertEqual(row.tag_own.text(), "개별 설정")
        self.assertGreaterEqual(row.tag_own.width(), row.tag_own.sizeHint().width())

    def test_own_settings_do_not_follow_the_common_effect(self):
        self.eng.rows[7] = window(7, "메모")
        self.cfg.update(strength=33, gray=True)
        d = StyleDialog(self.core, 7, self.win)
        self.addCleanup(d.close)
        d.sw_own.click()
        d.editor.edited.emit("cover_mode", "mosaic")
        self.core.set_value("strength", 90)
        st = self.eng.rows[7]["style"]
        self.assertEqual((st["cover_mode"], st["strength"], st["gray"], set(st)), ("mosaic", 33, True, set(config.STYLE_KEYS)))
        d.sw_own.click()
        self.assertIsNone(self.eng.rows[7]["style"])

    def test_title_of_one_window(self):
        """작업 표시줄 제목을 창 하나만 따로. 취소하면 되돌아가고, 확인하면 되돌리기로 돌아온다."""
        self.eng.rows[7] = window(7, "메모", own_title=None)
        self.cfg["title_mask"] = "clear"
        d = StyleDialog(self.core, 7, self.win)
        self.assertEqual((d.title_cb.currentData(), d.title_cb.currentText(), d.title_ed.isEnabled()), ("", "공통 설정 (지우기)", False))
        d.title_cb.setCurrentIndex(d.title_cb.findData("custom"))
        d.title_cb.activated.emit(d.title_cb.currentIndex())
        self.assertTrue(d.title_ed.isEnabled())
        d.title_ed.setText("보고서")
        d.title_ed.textEdited.emit("보고서")
        self.assertEqual(self.eng.rows[7]["own_title"], {"mode": "custom", "text": "보고서"})
        self.assertEqual(config._title_ok(self.eng.rows[7]["own_title"]), self.eng.rows[7]["own_title"])
        d.reject()
        self.assertIsNone(self.eng.rows[7]["own_title"])

    def test_icon_of_one_window(self):
        """작업 표시줄 아이콘도 창 하나만 따로. 제목과 아이콘은 서로 상관없이 설정을 따른다."""
        self.eng.rows[7] = window(7, "메모", own_title=None)
        self.cfg["icon_mask"] = "folder"
        d = StyleDialog(self.core, 7, self.win)
        ch, pick = d.icon_ch, lambda key: (d.icon_ch.box.setCurrentIndex(d.icon_ch.box.findData(key)), d.icon_ch.box.activated.emit(d.icon_ch.box.findData(key)))
        self.assertEqual((ch.box.currentData(), ch.box.currentText(), ch.pic.isHidden()), ("follow", "공통 설정 (바꾸기)", True))
        for key, want in (("", ""), ("none", "none"), ("pick", "memo")):
            pick(key)
            self.assertEqual(self.eng.rows[7]["own_title"], {"mode": "", "text": "", "icon": want})
            self.assertEqual(config._title_ok(self.eng.rows[7]["own_title"]), self.eng.rows[7]["own_title"])
        self.assertFalse(ch.pic.isHidden())
        pick("follow")
        self.assertIsNone(self.eng.rows[7]["own_title"])
        d.reject()
        self.assertEqual([config.fit("icon_mask", v) for v in ("memo", "none", "0123456789ab.ico", "..\\x.ico", "없는 것")], ["memo", "none", "0123456789ab.ico", "", ""])
        s = self.settings("general")
        self.assertEqual(s.icon_ch.box.currentData(), "pick")
        s.icon_ch.box.activated.emit(s.icon_ch.box.findData("none"))
        self.assertEqual(self.cfg["icon_mask"], "none")

    def test_strength_is_kept_for_each_effect(self):
        c = self.core
        c.set_value("strength", 20)
        c.set_value("cover_mode", "mosaic")
        self.assertEqual(self.cfg["strength"], 20)          # 처음 쓰는 효과는 지금 강도에서 시작한다
        c.set_value("strength", 75)
        c.set_value("cover_mode", "solid")
        c.set_value("cover_mode", "blur")
        self.assertEqual(self.cfg["strength"], 20)
        c.set_value("cover_mode", "mosaic")
        self.assertEqual(self.cfg["strength"], 75)
        d = StyleDialog(self.core, None, self.win)          # 창에서 바꿨다가 취소하면 기억한 것까지 그대로
        d.editor.bar.tiles["blur"].click()
        d.editor.edited.emit("strength", 99)
        d.reject()
        self.assertEqual((self.cfg["cover_mode"], self.cfg["strength"], self.cfg["mode_strength"]["blur"]), ("mosaic", 75, 20))
        self.assertEqual(config.fit("mode_strength", {"blur": 20.0, "near": 300, "solid": 5, "x": 1, "mosaic": "a"}), {"blur": 20, "near": 100})

    def test_eye_and_counts(self):
        """목록의 눈 버튼으로 창 하나를 바로 숨긴다. 맨 위에는 가리는 것과 숨기는 것을 따로 센다."""
        self.eng.rows = {7: window(7, "메모"), 8: window(8, "그림", enabled=False), -1: panel(-1, "영역 1", (0, 0, 300, 200))}
        self.core.changed.emit()
        title = lambda: self.win.hero.title.text()          # noqa: E731
        self.assertEqual(title(), "2개 가리는 중")
        row = lambda i: self.win._rows[i]                   # noqa: E731
        self.assertIsNone(row(-1).btn_eye)
        for i, want in ((7, "1개 가리는 중, 1개 숨기는 중"), (8, "1개 가리는 중, 2개 숨기는 중")):
            row(i).btn_eye.click()
            self.assertEqual(self.eng.posts[-1], ("hide", i, True))
            self.eng.rows[i]["hid"] = True
            self.core.changed.emit()
            self.assertEqual((title(), row(i).btn_eye.toolTip()), (want, "창 다시 보기"))
        row(7).btn_eye.click()
        self.assertEqual(self.eng.posts[-1], ("hide", 7, False))
        self.eng.rows[7]["hid"] = self.eng.rows[8]["hid"] = False
        self.eng.vanished = True                            # 보스 키: 꺼 둔 것도, 뺀 것만 빼고
        self.eng.rows[7]["boss"] = False
        self.core.changed.emit()
        self.assertEqual((title(), self.win.vanish_box.isHidden()), ("2개 가리는 중, 1개 숨기는 중", False))
        self.eng.vanished = False
        self.core.set_value("cover_mode", "hide")
        self.assertEqual(self.core.counts(), (1, 1))        # 영역은 숨길 수 없다
        # 효과가 '창 숨기기'면 눈 버튼과 스위치는 같은 것이다. 개별 설정으로 벗어난 창은 가리는 중이다
        self.assertEqual((row(7).btn_eye.toolTip(), row(8).btn_eye.toolTip()), ("창 다시 보기", "창 숨기기"))
        for want in (False, True):
            row(7).btn_eye.click()
            self.assertEqual(self.eng.posts[-1], ("enable", 7, want))
            self.core.changed.emit()
            self.assertEqual((row(7).cb.isChecked(), row(7).btn_eye.toolTip()), (want, "창 다시 보기" if want else "창 숨기기"))
        row(7).cb.click()
        self.core.changed.emit()
        self.assertEqual((self.eng.rows[7]["enabled"], row(7).btn_eye.toolTip()), (False, "창 숨기기"))
        row(7).cb.click()
        self.eng.rows[7]["hid"] = True
        self.core.changed.emit()
        row(7).cb.click()                                   # 끄면 눈 버튼으로 숨긴 것도 함께 풀린다
        self.assertIn(("hide", 7, False), self.eng.posts[-2:])
        self.eng.rows[7]["hid"] = False
        row(7).cb.click()
        self.core.set_target_style(7, {"cover_mode": "blur"})
        self.core.changed.emit()
        self.assertEqual((self.core.counts(), row(7).btn_eye.toolTip()), ((2, 0), "창 숨기기"))
        self.core.set_target_style(7, None)
        d = StyleDialog(self.core, 7, self.win)
        d.rows["boss"].switch.click()
        self.assertEqual(self.eng.posts[-1], ("boss", 7, True))
        d.reject()

    def test_same_state_everywhere(self):
        """여러 곳에서 바꿀 수 있는 설정은, 열려 있는 모든 곳에 늘 같은 값으로 보인다. 어디서 바꾸든 마찬가지다."""
        self.eng.rows = {7: window(7, "메모", locked=True)}
        self.core.changed.emit()
        self.cfg.update(notify_cover=True, spot_mouse=True, reveal_typing=True, share_auto=True)      # 딸린 스위치도 누를 수 있게
        s, one = self.settings(), StyleDialog(self.core, 7, self.win)
        both = StyleDialog(self.core, None, self.win)
        places = {k: [s.sw[k]] for k in s.sw}
        for k, b in self.win.peek_pills.items():
            places[k].append(b)
        for k, r in both.general.items():
            places[k].append(r.switch)
        places["keep_images"].append(both.editor.keep)
        places["hide_bar"] = [self.win.effect.hide_bar, both.editor.bar.hide_bar]
        skip = {"remote_view", "use_gpu", "pick_own_windows"}                       # 이 PC 의 사정에 따라 다르게 보이는 것
        self.assertGreaterEqual(sum(len(v) > 1 for v in places.values()), 7)
        for k, ws in places.items():
            for w in [] if k in skip else ws * 2:
                if not w.isEnabled():
                    continue
                before = self.cfg[k]
                w.click()
                self.assertEqual(self.cfg[k], not before, k)
                self.assertEqual({x.isChecked() for x in ws}, {not before}, k)
        for mode in ("hide", "decoy", "mosaic"):            # 효과와 강도: 메인 화면과 효과 창
            for bar, other in ((self.win.effect, both.editor.bar), (both.editor.bar, self.win.effect)):
                bar.tiles[mode].click()
                self.assertTrue(other.tiles[mode].isChecked() and one.editor.bar.tiles[mode].isChecked(), mode)
                self.core.set_value("cover_mode", "blur")
        self.win.effect.strength.slider.setValue(33)
        self.assertEqual((both.editor.bar.strength.value(), one.editor.bar.strength.value()), (33, 33))
        row = self.win._rows[7]                             # 창 하나: 목록과 그 창의 설정
        for _ in range(2):
            row.btn_lock.click()
            self.core.changed.emit()
            self.assertEqual(self.eng.rows[7]["locked"], row.btn_lock.isChecked())
            self.assertEqual(one.choices["locked"][0].currentIndex(), 1 if row.btn_lock.isChecked() else 2)
        cb = one.choices["locked"][0]
        cb.activated.emit(0)                                # 다시 설정을 따른다
        for on in (False, True):
            self.core.set_option("click_through", on)
            self.assertEqual((self.eng.rows[7]["locked"], row.btn_lock.isChecked(), cb.currentIndex()), (None, on, 0))
        row.btn_use.click()
        self.core.changed.emit()
        self.assertEqual(one.choices["in_use"][0].currentIndex(), 1 if row.btn_use.isChecked() else 2)
        cb = one.choices["in_use"][0]
        for i, want in ((1, True), (2, False), (0, self.cfg["reveal_when_active"])):
            cb.setCurrentIndex(i)
            cb.activated.emit(i)
            self.core.changed.emit()
            self.assertEqual(row.btn_use.isChecked(), want)
        one.reject()
        both.reject()

    def test_hidden_windows(self):
        """창 숨기기: 창에만 쓴다. 클릭은 늘 뒤로 가니 그 버튼이 없고, 영역은 흐림으로 가린다고 알린다."""
        from wincover import engine as eng
        self.eng.rows = {7: window(7, "메모"), -1: panel(-1, "영역 1", (0, 0, 300, 200))}
        self.core.set_value("cover_mode", "hide")
        self.assertTrue(self.cfg["hide_bar"])
        w, r = self.core.target(7), self.core.target(-1)
        self.assertEqual((self.core.hidden(w), self.core.hidden(r), self.core.hidden(dict(w, hide_ok=False))), (True, False, False))
        self.assertFalse(self.core.hidden(dict(w, style={"cover_mode": "blur"})))
        d = StyleDialog(self.core, None, self.win)
        shown = lambda x: not x.isHidden()                  # noqa: E731
        ed = d.editor
        self.assertEqual([shown(x) for x in (ed.bar.hide_bar, ed.opacity, ed.g_box, ed.bar.strength)], [True, False, False, False])
        ed.bar.hide_bar.click()
        self.assertFalse(self.cfg["hide_bar"])
        d.reject()
        self.assertTrue(self.cfg["hide_bar"])
        d = StyleDialog(self.core, 7, self.win)
        self.assertEqual([shown(d.rows[k]) for k in ("in_use", "locked", "spot")], [False, False, False])
        self.assertFalse(shown(self.win.peek))              # 숨긴 창에는 ‘잠깐 보기’를 쓸 일이 없다
        self.core.set_value("cover_mode", "blur")
        self.assertTrue(shown(self.win.peek))
        self.core.set_value("cover_mode", "hide")
        d.reject()
        d = StyleDialog(self.core, -1, self.win)
        self.assertFalse(d.editor.bar.tiles["hide"].isEnabled())
        d.sw_own.click()
        self.assertEqual(d.editor.values()["cover_mode"], "blur")
        d.reject()
        e = mock.Mock(cfg=self.cfg, away="")
        o = mock.Mock(style=None, special=None, veil_bad=False, kind="window")
        self.assertEqual(eng.Engine._st(e, o)["cover_mode"], "hide")
        for more in ({"kind": "panel"}, {"veil_bad": True}):
            self.assertEqual(eng.Engine._st(e, mock.Mock(**dict(dict(style=None, special=None, veil_bad=False, kind="window"), **more)))["cover_mode"], "blur")
        self.assertEqual(config.fit("cover_mode", "hide"), "hide")

    def test_effect_window_switches(self):
        """가림 효과 창의 스위치 둘은 [설정]의 것과 같은 값이고, 취소하면 되돌아간다."""
        both = lambda: (self.cfg["cover_titlebar"], self.cfg["cover_mute"])         # noqa: E731
        s = self.settings()
        for end, want in (("reject", (True, False)), ("accept", (False, True))):
            d = StyleDialog(self.core, None, self.win)
            for r in d.general.values():
                r.switch.click()
            self.assertEqual(both(), (False, True))
            self.assertEqual((s.sw["cover_titlebar"].isChecked(), s.sw["cover_mute"].isChecked()), (False, True))
            getattr(d, end)()
            self.assertEqual(both(), want)
        d = StyleDialog(self.core, None, self.win)
        self.core.set_scope("share")
        self.assertFalse(d.general["cover_mute"].isEnabled())
        self.core.set_scope("both")
        self.assertTrue(d.general["cover_mute"].isEnabled())
        d.reject()
        self.assertEqual(StyleDialog(self.core, 7, self.win).general, {})

    def test_recent_images(self):
        """이미지 효과에서 고른 그림을 셋까지 다시 고를 수 있고, 하나씩 지우거나 아예 기억하지 않게 할 수 있다."""
        pics = [widgets.decoy_picture(k) for k in ("lock", "broken", "colorbar", "boot", "update")]
        self.core.set_value("cover_mode", "image")
        for p in pics:
            self.core.set_value("image", p)
        shown = lambda: [t.path for t in self.win.effect.recent.thumbs]             # noqa: E731
        self.assertEqual(shown(), [pics[3], pics[2], pics[1]])
        self.win.effect.recent.thumbs[1].click()
        self.assertEqual((self.cfg["image"], shown()), (pics[2], [pics[4], pics[3], pics[1]]))
        QTest.keyClick(self.win.effect.recent.thumbs[0], Qt.Key_Delete)
        self.assertEqual((shown(), self.cfg["image"]), ([pics[3], pics[1]], pics[2]))
        self.cfg["recent_images"].append("C:/없는/그림.png")
        self.core.changed.emit()
        self.assertEqual(shown(), [pics[3], pics[1]])       # 없어진 파일은 보이지 않는다
        self.settings().sw["keep_images"].click()
        self.assertEqual((shown(), self.cfg["recent_images"], self.cfg["keep_images"], self.cfg["image"]), ([], [], False, pics[2]))
        self.core.set_value("image", pics[0])
        self.assertEqual(self.cfg["recent_images"], [])
        self.assertIn("recent_images", config.LOCAL_KEYS)   # 이 PC의 파일 경로라 내보내지 않는다

    def test_windows_keep_their_size(self):
        """효과를 바꾸거나 쪽을 넘겨도 창이 커졌다 작아졌다 하지 않는다."""
        self.eng.rows[7] = window(7, "메모")
        for tid in (None, 7):
            d = StyleDialog(self.core, tid, self.win)
            d.show()
            for _ in range(4):
                app.processEvents()
            size = QWidget.size(d)
            for key in list(d.editor.bar.tiles) + ["solid"]:
                d.editor.bar.tiles[key].click()
                app.processEvents()
                self.assertEqual(QWidget.size(d), size, key)
            d.editor.text.setText("자리 비움")
            d.editor.text.textEdited.emit("자리 비움")
            app.processEvents()
            self.assertEqual(QWidget.size(d), size)
            d.reject()
        w = Wizard(self.core, self.win, first_run=True)
        self.addCleanup(w.close)
        w.show()
        size = w.size()
        for key in ("share", "near", "both"):
            w.cards[key].click()
            w._next()
            app.processEvents()
            self.assertEqual(w.size(), size, key)
            w._go(0)

    def test_decoy_gallery(self):
        cur = {"decoy_image": r"D:\old\assets\decoys\chrome.png", "decoy_name": "내 문서"}
        d = widgets.DecoyPickerDialog(cur, self.win)
        self.assertEqual((d.gallery.key, d.name.text(), d.name_line.isHidden()), ("browser", "내 문서", False))
        d.gallery.tiles["update"].click()
        self.assertTrue(d.name_line.isHidden())             # 업데이트 화면에는 제목 줄이 없다
        self.assertIn("모니터 전체", d.note.text())
        d.gallery.tiles["word"].click()
        d.name.setText("  주간   보고 ")
        d._ok()
        self.assertEqual(d.chosen, {"decoy_image": "word", "decoy_exe": "", "decoy_title": "", "decoy_name": "주간 보고"})

    def _pick_decoys(self, bar, value, last):
        """효과 줄에서 위장 화면을 열고 누를 때마다 그때의 설정(value())을 적는다. last = 마지막에 누르는 버튼의 이름."""
        seen = []

        def use(d):
            for key in ("word", "update", "mail"):
                d.gallery.tiles[key].click()
                seen.append(value("decoy_image"))
            d.name.setText("새 이름")
            d.name.textEdited.emit("새 이름")
            seen.append(value("decoy_name"))
            with mock.patch.object(widgets.ProgramPickerDialog, "exec",
                                   lambda p: setattr(p, "chosen", {"exe": "calc.exe", "title": "계산기"}) or True):
                d.gallery.tiles["program"].click()
            seen.append((value("decoy_image"), value("decoy_exe")))
            d.gallery.tiles["pdf"].click()
            seen.append((value("decoy_image"), value("decoy_exe")))
            next(b for b in d.findChildren(type(d.btn_ok)) if b.text() == last).click()
            return d.result()
        with mock.patch.object(widgets.DecoyPickerDialog, "exec", use):
            bar._pick_decoy()
        self.assertEqual(seen, ["word", "update", "mail", "새 이름", ("", "calc.exe"), ("pdf", "")])

    def test_decoys_show_at_once(self):
        """고르는 대로 바로 바뀌고, [취소]면 열 때의 것으로 돌아간다. [확인]이면 그대로 남는다."""
        cfg = self.core.cfg
        self.core.set_values({"cover_mode": "decoy", "decoy_image": "excel", "decoy_name": "", "decoy_exe": "", "decoy_title": ""})
        self.win.effect.set_values(cfg)
        keys = widgets.DecoyPickerDialog.KEYS
        before = [cfg[k] for k in keys]
        self._pick_decoys(self.win.effect, cfg.get, "취소")
        self.assertEqual([cfg[k] for k in keys], before)
        self._pick_decoys(self.win.effect, cfg.get, "확인")
        self.assertEqual([cfg[k] for k in keys], ["", "", "새 이름", "pdf"])

    def test_no_other_screen_between(self):
        """프로그램과 기본 화면을 오갈 때, 둘 다 비어서 다른 화면이 보이는 순간이 없다."""
        for cur, key in (({"decoy_exe": "calc.exe", "decoy_title": "계산기"}, "word"), ({"decoy_image": "word"}, "program")):
            now, states = dict.fromkeys(widgets.DecoyPickerDialog.KEYS, ""), []
            now.update(cur)
            d = widgets.DecoyPickerDialog(cur, self.win)
            d.changed.connect(lambda k, v: (now.update({k: v}), states.append(bool(now["decoy_image"] or now["decoy_exe"]))))
            with mock.patch.object(widgets.ProgramPickerDialog, "exec",
                                   lambda p: setattr(p, "chosen", {"exe": "notepad.exe", "title": "메모장"}) or True):
                d.gallery.tiles[key].click()
            d.reject()
            self.assertTrue(states and all(states), key)
            self.assertEqual({k: v for k, v in now.items() if v}, cur)

    def test_decoy_gallery_program_and_file(self):
        d = widgets.DecoyPickerDialog({"decoy_image": "excel"}, self.win)
        with mock.patch.object(widgets.ProgramPickerDialog, "exec", lambda s: False):
            d.gallery.tiles["program"].click()
        self.assertEqual(d.gallery.key, "excel")            # 고르다 그만두면 원래 것으로
        self.assertTrue(d.gallery.tiles["excel"].isChecked())

        def choose(dlg):
            dlg.chosen = {"exe": "calc.exe", "title": ""}
            return True
        with mock.patch.object(widgets.ProgramPickerDialog, "exec", choose):
            d.gallery.tiles["program"].click()
        self.assertEqual((d.gallery.key, d.gallery.tiles["program"].text()), ("program", "Calc"))
        with mock.patch.object(widgets.QFileDialog, "getOpenFileName", lambda *a: (r"C:\x\화면.png", "")):
            d.gallery.tiles["file"].click()
        self.assertEqual((d.gallery.key, d.gallery.tiles["file"].text(), d._v["decoy_exe"]), ("file", "화면", ""))
        self.assertEqual(d.gallery.tiles["program"].text(), d.PROGRAM)

    def test_arrow_keys_only_move(self):
        """방향키로 지나가기만 해서는 아무것도 바뀌거나 열리지 않는다. 스페이스와 엔터로 누른다."""
        d = widgets.DecoyPickerDialog({"decoy_image": "excel"}, self.win)
        d.show()
        d.activateWindow()
        app.processEvents()
        g, opened = d.gallery, []
        self.assertEqual([k for k, t in g.tiles.items() if t.isVisible()], [k for k, _name in decoys.GROUPS[0][1]])
        g.tiles["excel"].setFocus()
        with mock.patch.object(widgets.ProgramPickerDialog, "exec", lambda _s: opened.append("program")), \
                mock.patch.object(widgets.QFileDialog, "getOpenFileName", lambda *_a: (opened.append("file"), ("", ""))[1]):
            for key, name in ((Qt.Key_Down, "notepad"), (Qt.Key_Up, "excel"), (Qt.Key_Right, "word"), (Qt.Key_Right, "powerpoint")):
                QTest.keyClick(app.focusWidget(), key)
                self.assertEqual((app.focusWidget(), g.key, opened), (g.tiles[name], "excel", []), name)
            g.tabs[-1].click()
            g.tiles["program"].setFocus()
            for key, name in ((Qt.Key_Right, "file"), (Qt.Key_Right, "file"), (Qt.Key_Left, "program")):
                QTest.keyClick(app.focusWidget(), key)
                self.assertEqual((app.focusWidget(), g.key, opened), (g.tiles[name], "excel", []), name)
            for name in ("program", "file"):
                g.tiles[name].setFocus()
                for key in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
                    QTest.keyClick(g.tiles[name], key)
                self.assertEqual((opened, g.key, d.isVisible()), ([name] * 3, "excel", True))
                opened.clear()
        g.tabs[0].click()
        g.tiles["word"].setFocus()
        QTest.keyClick(g.tiles["word"], Qt.Key_Return)      # 엔터로 고르고, 한 번 더 치면 [확인]
        self.assertEqual((g.key, d.chosen), ("word", None))
        QTest.keyClick(g.tiles["word"], Qt.Key_Return)
        self.assertEqual(d.chosen["decoy_image"], "word")

    def test_arrow_keys_do_not_ask(self):
        """'공유 화면만'은 눌러야 묻는다."""
        s = self.settings()
        s.activateWindow()
        app.processEvents()
        s.scopes["both"].setFocus()
        cards = sorted(s.scopes.values(), key=lambda c: c.x())
        with mock.patch.object(settings_window, "confirm_capture_only", return_value=False) as ask:
            for key in [Qt.Key_Left] * 2 + [Qt.Key_Right] * 2:
                QTest.keyClick(app.focusWidget(), key)
                self.assertIn(app.focusWidget(), cards)
            self.assertEqual((app.focusWidget(), self.core.scope(), ask.call_count), (cards[-1], "both", 0))
            s.scopes["share"].setFocus()
            QTest.keyClick(s.scopes["share"], Qt.Key_Return)
            self.assertEqual(ask.call_count, 1)

    # ---- 새 버전 알림
    def test_new_version_waits_for_the_first_run_setup(self):
        later, res = [], updater.CheckResult("available", mock.Mock(version=9, date="", note="", items=[]))
        self.core.manifest = res.manifest
        with mock.patch.object(gui.QTimer, "singleShot", lambda ms, fn: later.append(fn)), \
                mock.patch.object(self.win, "open_update") as shown:
            for busy in ("_wizard", "_picker"):
                setattr(self.win, busy, mock.Mock())
                self.core.popup_update.emit(res)
                self.assertEqual((len(later), shown.call_count), (1, 0), busy)
                later.pop()()
                self.assertEqual((len(later), shown.call_count), (1, 0), busy)
                setattr(self.win, busy, None)
                later.pop()()
                self.assertEqual((len(later), shown.call_args[0]), (0, (res,)), busy)
                shown.reset_mock()
            self.core.update_busy = True                    # 그사이 직접 업데이트를 눌렀다
            self.core.popup_update.emit(res)
            self.assertEqual((len(later), shown.call_count), (0, 0))

    # ---- 다시 시작
    def test_relaunch(self):
        self.eng.state = {"panels": [], "windows": [{"id": 7, "enabled": False}], "monitors": []}
        calls, locks = [], []
        self.core.instance_release = lambda: locks.append("off")
        self.core.instance_restore = lambda: locks.append("on")
        answer = [5]                                        # 32 이하 = 실패(UAC 를 거절)
        run = mock.patch.object(gui.ctypes.windll.shell32, "ShellExecuteW",
                                lambda *a: (calls.append(a), answer[0])[1])
        with run, mock.patch.object(config, "save") as save, mock.patch.object(self.core, "quit") as quit_:
            self.assertFalse(self.core.relaunch(admin=True))
            self.assertEqual((locks, quit_.called), (["off", "on"], False))
            answer[0] = 42
            self.assertTrue(self.core.relaunch(hidden=True))
            self.assertTrue(quit_.called)
        self.assertEqual([c[1] for c in calls], ["runas", "open"])
        self.assertIn("--wait-pid %d --tray" % os.getpid(), calls[1][3])
        self.assertEqual(save.call_args[0][0]["windows"], [{"id": 7, "enabled": False}])      # 가리던 것을 이어서 가리게

    # ---- 설정 창
    def test_every_page_opens(self):
        for key, *_ in settings_window.SettingsWindow.PAGES:
            s = self.settings(key)
            self.assertTrue(s.nav[key].isChecked())
            self.assertIsInstance(s.stack.currentWidget(), (QScrollArea, settings_window.QWidget))

    def test_switches_change_only_their_setting(self):
        s = self.settings()
        self.assertFalse(s.sw["notify_only_sharing"].isEnabled())
        for key in ("notify_cover", "spot_mouse"):        # 켜야 그 아래 것을 누를 수 있다
            self.core.set_option(key, True)
        for key, sw in s.sw.items():
            before = copy.deepcopy(self.cfg)
            sw.click()
            self.assertEqual({k for k in before if before[k] != self.cfg[k]}, {key}, key)
            sw.click()
            self.assertEqual(self.cfg, before, key)

    def test_switches_follow_settings(self):
        s = self.settings()
        for key, sw in s.sw.items():
            self.core.set_option(key, not self.cfg[key])
            self.assertEqual(sw.isChecked(), self.cfg[key], key)

    def test_share_only_asks_first(self):
        s = self.settings()
        for yes in (False, True):
            with mock.patch.object(settings_window, "confirm_capture_only", return_value=yes) as ask:
                s.scopes["share"].click()
            ask.assert_called_once()
            now = "share" if yes else "both"
            self.assertEqual(self.core.scope(), now)
            self.assertEqual([k for k, c in s.scopes.items() if c.isChecked()], [now])
        with mock.patch.object(settings_window, "confirm_capture_only") as ask:
            s.scopes["mine"].click()
        ask.assert_not_called()
        self.assertEqual(self.core.scope(), "mine")

    def test_idle_time(self):
        s = self.settings("auto")
        s.sw_idle.click()
        self.assertGreater(self.cfg["idle_cover_sec"], 0)
        s.idle_unit.setCurrentIndex(s.idle_unit.findData(60))
        s.idle_n.setValue(7)
        self.assertEqual(self.cfg["idle_cover_sec"], 420)
        s.sw_idle.click()
        self.assertEqual(self.cfg["idle_cover_sec"], 0)
        s.sw_idle.click()
        self.assertEqual(self.cfg["idle_cover_sec"], 420)   # 껐다 켜도 정한 시간은 남는다

    def test_auto_lists(self):
        s = self.settings("auto")
        s.kw.setText("  인터넷뱅킹 ")
        s._add_keyword()
        self.assertEqual(self.cfg["title_keywords"], ["인터넷뱅킹"])
        self.assertFalse(s.kw_chips.isHidden())
        s.kw_chips.findChildren(QPushButton)[0].click()
        self.assertEqual(self.cfg["title_keywords"], [])
        self.assertIn("‘인터넷뱅킹’을 목록에서 뺐어요", (s.toast.text.text(), self.win.toast.text.text()))
        self.assertTrue(self.core.undo())                   # 목록에서 뺀 것도 되돌릴 수 있다
        self.assertEqual(self.cfg["title_keywords"], ["인터넷뱅킹"])

    def test_long_keyword_fits_the_page(self):
        s = self.settings("auto")
        s.resize(s.minimumSize())
        page, long = s.stack.currentWidget(), "아주 긴 창 제목 <b>&" * 9
        for words in ([], [long, "인터넷뱅킹"]):
            self.core.set_value("title_keywords", words)
            app.processEvents()
            self.assertEqual(page.horizontalScrollBar().maximum(), 0)
        a, b = s.kw_chips.findChildren(QPushButton)
        self.assertTrue(a.text().endswith("…  ×") and b.text() == "인터넷뱅킹  ×")
        self.assertEqual((a.toolTip(), b.toolTip()), (settings_window.rich_tip(long), "빼기"))
        a.click()
        self.assertEqual(self.cfg["title_keywords"], ["인터넷뱅킹"])

    def test_chip_for_programs_with_the_same_name(self):
        """보이는 이름이 같은 프로그램들은 이름표 하나이고, 한 번에 빠지고 한 번에 돌아온다."""
        self.cfg["share_apps"] = ["obs32.exe", "obs64.exe", "zoom.exe"]
        self.core.take_out("share_apps", ("obs32.exe", "obs64.exe"), "OBS")
        self.assertEqual(self.cfg["share_apps"], ["zoom.exe"])
        self.assertTrue(self.core.undo())
        self.assertEqual(self.cfg["share_apps"], ["obs32.exe", "obs64.exe", "zoom.exe"])
        self.assertFalse(self.core.can_undo())

    def test_automatic_rows_are_marked(self):
        """항상 가릴 프로그램이든 창 제목이든, 저절로 가려지는 창에는 '자동'이 붙는다."""
        self.cfg["title_keywords"] = ["카카오톡"]
        self.eng.rows = {1: window(1, "가"), 2: window(2, "나"), 3: window(3, "다")}
        exes = {1: "kakaotalk.exe", 2: "notepad.exe", 3: "notepad.exe"}
        titles = {1: "x", 2: "카카오톡 대화 - 메모장", 3: "일기 - 메모장"}
        self.cfg["auto_apps"] = ["kakaotalk.exe"]
        with mock.patch.object(self.core, "exe_of", lambda h, fresh=False: ("", exes[h])), \
                mock.patch.object(gui.eng, "window_text", lambda h: titles[h]):
            self.core.changed.emit()
            rows = self.win._rows
            self.assertEqual([rows[i].tag_auto.isHidden() for i in (1, 2, 3)], [False, False, True])
            self.assertIn("프로그램", rows[1].tag_auto.toolTip())
            self.assertIn("제목", rows[2].tag_auto.toolTip())

    def test_renamed_monitor_is_still_a_monitor(self):
        self.eng.rows = {3: dict(panel(3, "왼쪽 화면", (0, 0, 1920, 1080)), full_monitor=True)}
        self.core.changed.emit()
        r = self.win._rows[3]
        self.assertTrue(r.monitor and r.btn_lock is None)
        self.assertEqual(r.name.toolTip(), "왼쪽 화면")

    # ---- 잠깐 보기: 연 내용이 누구에게 보이는지
    def test_peek_note(self):
        s = self.settings("peek")
        for scope, compat, found, want in (("both", False, False, "나에게만"), ("mine", False, False, ""), ("share", False, False, "늘 그대로"),
                                           ("both", True, False, "호환 모드"), ("mine", True, True, "호환 모드"), ("both", False, True, "원격 접속 중에는")):
            self.cfg.update(remote_view=compat)
            self.eng.remote_on = found
            self.core.set_scope(scope)
            self.core.changed.emit()
            self.assertEqual(s.peek_note.isHidden(), not want, (scope, compat, found))
            self.assertIn(want, s.peek_note.text())


if __name__ == "__main__":
    unittest.main()
