# -*- coding: utf-8 -*-
"""메인 창·설정 창: 화면에 보이는 값과 설정이 서로 맞는가."""
import copy
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication, QPushButton, QScrollArea   # noqa: E402

from wincover import config, gui, settings_window, updater          # noqa: E402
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
        self.addCleanup(self.win.close)

    def settings(self, page="general"):
        self.win.show_settings(page)
        s = self.win._settings
        self.addCleanup(s.close)
        return s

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
        self.assertIsNone(rows[1].btn_fix)                  # 창에는 [고정]이 없고, 가림판에는 있다
        self.assertIsNotNone(rows[2].btn_fix)
        self.assertIsNone(rows[3].btn_lock)
        rows[2].cb.click()
        self.assertIn(("enable", 2, False), self.eng.posts)
        rows[1].btn_lock.click()
        self.assertIn(("lock", 1, False), self.eng.posts)

    def test_row_says_why_a_window_cannot_be_read(self):
        cases = (({}, "", False), (dict(capture_ok=False), gui.CAPTURE_WARN, False),
                 (dict(capture_ok=False, admin=True), gui.CAPTURE_WARN_ADMIN, True), (dict(spot_ok=False), gui.SPOT_WARN, False),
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

    def test_effect_and_strength(self):
        self.win.effect.tiles["mosaic"].click()
        self.assertEqual(self.cfg["cover_mode"], "mosaic")
        self.win.effect.tiles["decoy"].click()
        self.assertTrue(os.path.isfile(self.cfg["decoy_image"]))
        self.core.set_value("cover_mode", "solid")
        self.assertTrue(self.win.effect.tiles["solid"].isChecked())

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
        for key in ("share_auto", "notify_cover"):          # 이 둘을 켜야 '방송·회의 중에만'을 누를 수 있다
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
        with mock.patch.object(gui.inject, "available", lambda: True):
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
        for scope, compat, found, want in (("both", False, False, "나에게만"), ("mine", False, False, ""), ("share", False, False, "이미 그대로"),
                                           ("both", True, False, "호환 모드"), ("mine", True, True, "호환 모드"), ("both", False, True, "원격 접속 중에는")):
            self.cfg.update(remote_view=compat)
            self.eng.remote_on = found
            with mock.patch.object(self.core, "capture_only_available", lambda: True):
                self.core.set_scope(scope)
                self.core.changed.emit()
            self.assertEqual(s.peek_note.isHidden(), not want, (scope, compat, found))
            self.assertIn(want, s.peek_note.text())


if __name__ == "__main__":
    unittest.main()
