# -*- coding: utf-8 -*-
"""비밀번호, 플로팅 버튼, 숨긴 프로그램 설정."""
import hashlib
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QPoint, Qt                               # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from wincover import config, floating, gui, lock, report            # noqa: E402
import test_windows                                                 # noqa: E402

app = QApplication.instance() or QApplication([])


class Base(unittest.TestCase):
    setUp, settings, drop_all = test_windows.WindowsTest.setUp, test_windows.WindowsTest.settings, staticmethod(test_windows.WindowsTest.drop_all)

    def answers(self, *texts):
        """비밀번호 창에 차례로 넣을 글. 다 쓰면 취소한다. 물어본 횟수를 센다."""
        left, self.asked = list(texts), 0

        def run(d):
            self.asked += 1
            while left:
                t = left.pop(0)
                for e in (d.first, d.again):
                    if e is not None:
                        e.setText(t)
                d.ok.click()
                if d.result():
                    return True
            return False
        p = mock.patch.object(lock, "run", run)
        p.start()
        self.addCleanup(p.stop)

    def lock(self, text="가나 1!"):
        with mock.patch.object(lock, "ROUNDS", 1000):
            self.cfg["password"] = lock.make(text)
        self.win.hide()


class PasswordTest(Base):
    def test_only_the_right_one(self):
        with mock.patch.object(lock, "ROUNDS", 1000):
            a, b = lock.make("비밀 1"), lock.make("비밀 1")
        self.assertNotEqual(a, b)
        n, salt, key = a.split("$")
        self.assertEqual(key, hashlib.pbkdf2_hmac("sha256", "비밀 1".encode("utf-8"), bytes.fromhex(salt), int(n)).hex())
        self.assertNotIn("비밀", a)
        self.assertTrue(lock.fits("비밀 1", a) and lock.fits("비밀 1", b))
        for text, stored in (("비밀 2", a), ("", a), ("x", ""), ("x", "망가진 글"), ("x", "1$zz$00")):
            self.assertFalse(lock.fits(text, stored))

    def test_opening(self):
        self.answers()
        self.win.show_and_raise()
        self.assertTrue(self.win.isVisible())       # 비밀번호가 없으면 묻지 않는다
        self.assertEqual(self.asked, 0)
        self.lock()
        self.answers("틀림")
        self.win.show_and_raise()
        self.assertFalse(self.win.isVisible())
        self.answers("틀림", "가나 1!")
        self.win.show_and_raise()
        self.assertTrue(self.win.isVisible())
        self.win.show_and_raise()
        self.assertEqual(self.asked, 1)             # 열려 있는 동안에는 다시 묻지 않는다
        self.win.close()
        self.assertFalse(self.core.let_in())

    def test_minimised_is_closed(self):
        self.win.show()
        self.lock()
        self.win.show()
        self.win.showMinimized()
        app.processEvents()
        app.processEvents()
        self.assertFalse(self.win.isVisible())
        self.assertFalse(self.win.isMinimized())

    def test_quitting(self):
        self.lock()
        with mock.patch.object(self.core, "quit") as quit_:
            self.answers("틀림")
            self.core.ask_quit()
            quit_.assert_not_called()
            self.win.show()                         # 창이 열려 있어도 끝낼 때는 묻는다
            self.answers()
            self.core.ask_quit()
            self.assertEqual((self.asked, quit_.called), (1, False))
            self.answers("가나 1!")
            self.core.ask_quit()
            quit_.assert_called_once()

    def test_tray(self):
        tray = gui.Tray(self.core, self.win)
        texts = lambda: [a.text().split("\t")[0] for a in tray.menu.actions() if a.text()]
        self.lock()
        self.eng.rows = {1: test_windows_row()}
        self.answers()
        tray.rebuild()
        self.assertEqual(texts(), ["창가리기 열기", "가리기 끄기", "종료"])
        self.eng.posts.clear()
        tray.menu.actions()[1].trigger()
        self.assertEqual((self.asked, self.eng.posts), (1, []))
        self.answers("가나 1!")
        tray.menu.actions()[1].trigger()
        self.assertEqual(self.eng.posts, [("all", False)])
        tray.tray.hide()

    def test_settings_row(self):
        s = self.settings("password")
        with mock.patch.object(lock, "ROUNDS", 1000):
            self.answers()
            s.sw_pass.click()
            self.assertFalse(s.sw_pass.isChecked() or self.cfg["password"])      # 정하지 않고 닫았다
            self.answers("하나")
            s.sw_pass.click()
            self.assertTrue(s.sw_pass.isChecked() and lock.fits("하나", self.cfg["password"]))
            self.answers("틀림")
            s.sw_pass.click()
            self.assertTrue(s.sw_pass.isChecked() and self.cfg["password"])
            self.answers("하나", "둘")
            s.btn_pass.click()
            self.assertTrue(lock.fits("둘", self.cfg["password"]))
            self.answers("둘")
            s.sw_pass.click()
            self.assertEqual((s.sw_pass.isChecked(), self.cfg["password"]), (False, ""))

    def test_does_not_leave(self):
        """내보낸 파일과 진단 정보에 들어가지 않고, 설정을 초기화해도 남는다."""
        self.lock()
        self.assertIn("password", config.LOCAL_KEYS)
        self.assertNotIn(self.cfg["password"], " ".join(report.settings(self.cfg)))
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, [True] * 3)):
            self.core.reset_settings()
        self.assertTrue(self.cfg["password"])

    def test_after_the_boss_key(self):
        """숨긴 창을 되돌려도 창가리기 창은 따라 나오지 않는다."""
        for private in (False, True):
            self.cfg["password"] = "x" if private else ""
            self.win.show()
            self.core.vanished.emit(True, False)
            self.assertFalse(self.win.isVisible())
            self.core.vanished.emit(False, False)
            self.assertEqual(self.win.isVisible(), not private)


def test_windows_row():
    from test_undo import window
    return window(1, "창")


class FloatTest(Base):
    def button(self):
        f = floating.Floating(self.core)
        self.addCleanup(f.close)
        self.core.set_option("float_button", True)
        return f

    def test_on_and_off(self):
        f = floating.Floating(self.core)
        self.addCleanup(f.close)
        self.assertIsNone(f.button)
        self.core.set_option("float_button", True)
        self.assertTrue(f.button.isVisible())
        self.eng.panic = True                       # 화면을 덮은 동안에는 비켜 준다
        self.core.changed.emit()
        self.assertFalse(f.button.isVisible())
        self.eng.panic = False
        self.core.changed.emit()
        self.assertTrue(f.button.isVisible())
        self.core.set_option("float_button", False)
        self.assertFalse(f.button.isVisible())

    def test_click_and_drag(self):
        f = self.button()
        b, mid = f.button, QPoint(f.button.width() // 2, f.button.height() // 2)
        self.eng.posts.clear()
        QTest.mouseClick(b, Qt.LeftButton, Qt.NoModifier, mid)
        self.assertEqual(self.eng.posts, [("press",)])
        at = b.pos()
        QTest.mousePress(b, Qt.LeftButton, Qt.NoModifier, mid)
        QTest.mouseMove(b, mid - QPoint(200, 90))
        QTest.mouseRelease(b, Qt.LeftButton, Qt.NoModifier, mid)
        self.assertEqual(self.eng.posts, [("press",)])          # 옮긴 것은 누른 것이 아니다
        self.assertEqual(b.pos(), at - QPoint(200, 90))
        now = b.pos()
        f.place()
        self.assertLessEqual((b.pos() - now).manhattanLength(), 2)
        self.assertEqual(config.fit("float_at", self.cfg["float_at"]), self.cfg["float_at"])

    def test_looks(self):
        f, b = self.button(), None
        sizes = set()
        for look in config.CHOICES["float_look"]:
            self.core.set_value("float_look", look)
            b = f.button
            sizes.add(b.size().toTuple())
            im = b.grab().toImage()
            self.assertGreater(im.pixelColor(b.width() // 2, 3 if look != "icon" else b.height() // 2).alpha(), 0)
            self.assertTrue(app.primaryScreen().availableGeometry().contains(b.geometry()))
        self.assertGreater(len(sizes), 3)
        self.core.set_value("float_clear", 20)
        self.assertAlmostEqual(b.windowOpacity(), 0.8, 1)

    def test_back_to_the_first_place(self):
        f = self.button()
        first = f.button.pos()
        f.button.move(first - QPoint(150, 100))
        f._moved()
        self.assertNotEqual(f.button.pos(), first)
        self.core.set_value("float_at", [])
        self.assertEqual(f.button.pos(), first)

    def test_stays_on_a_screen(self):
        f, av = self.button(), app.primaryScreen().availableGeometry()
        for at in ([], ["없는 모니터", 0.0, 0.0], ["없는 모니터", 1.0, 1.0]):
            self.cfg["float_at"] = at
            f.place()
            self.assertTrue(av.contains(f.button.geometry()), at)
        f.button.move(av.right() + 500, av.bottom() + 500)
        f._moved()
        self.assertTrue(av.contains(f.button.geometry()))

    def test_bringing_back_asks(self):
        f = self.button()
        self.lock()
        self.eng.posts.clear()
        self.answers()
        f._press()
        self.assertEqual((self.asked, self.eng.posts), (0, [("press",)]))       # 숨기는 것은 바로
        self.eng.vanished = True
        f._press()
        self.assertEqual((self.asked, len(self.eng.posts)), (1, 1))
        self.answers("가나 1!")
        f._press()
        self.assertEqual(len(self.eng.posts), 2)


    def test_menu(self):
        opened = []
        f = floating.Floating(self.core, lambda: opened.append(1))
        self.addCleanup(f.close)
        self.core.set_option("float_button", True)
        names, pick = [], ""

        def choose(m, at):
            names[:] = [a.text() for a in m.actions() if a.text()]
            return next((a for a in m.actions() if a.text() == pick), None)
        f._ask = choose
        b, mid = f.button, QPoint(f.button.width() // 2, f.button.height() // 2)
        self.eng.posts.clear()
        QTest.mouseClick(b, Qt.RightButton, Qt.NoModifier, mid)
        self.assertEqual((names, self.eng.posts), (["창 숨기기", "버튼 없애기", "설정"], []))
        pick = "창 숨기기"
        f._menu(QPoint(0, 0))
        self.assertEqual(self.eng.posts, [("press",)])
        pick = "설정"
        f._menu(QPoint(0, 0))
        self.assertEqual(opened, [1])
        self.core.set_value("float_at", ["x", 0.5, 0.5])
        pick = "처음 위치로"
        f._menu(QPoint(0, 0))
        self.assertEqual(self.cfg["float_at"], [])
        pick = "버튼 없애기"
        f._menu(QPoint(0, 0))
        self.assertFalse(self.cfg["float_button"] or b.isVisible())

    def test_covering_does_not_ask(self):
        f = self.button()
        self.lock()
        self.core.set_value("float_do", "panic")
        self.eng.vanished = True
        self.core.changed.emit()
        self.assertFalse(f.button.hollow)
        self.eng.posts.clear()
        self.answers()
        f._press()
        self.assertEqual((self.asked, self.eng.posts), (0, [("press",)]))


class ValuesTest(Base):
    def test_one_value_became_two(self):
        self.assertEqual(config.fit_all({"press_do": "panic"}), {"float_do": "panic", "mouse_do": "panic"})
        self.assertEqual(config.fit_all({"press_do": "panic", "float_do": "vanish", "mouse_do": "vanish"}), {"float_do": "vanish", "mouse_do": "vanish"})
        self.assertEqual(config.fit_all({"press_do": "?"}), {})

    def test_fit(self):
        self.assertEqual([config.fit("float_at", v) for v in ([], ["a", 2, 0], ["a", 0.5], [1, 0, 0], ["a", 0, 1])], [[], [], [], [], ["a", 0, 1]])
        self.assertEqual([config.DEFAULTS[k] for k in ("hide_mute", "hide_tray", "hide_notify", "float_button")], [True, True, True, False])
        self.assertEqual((config.DEFAULTS["password"], config.DEFAULTS["mouse_button"]), ("", ""))

    def test_own_click(self):
        """예전에는 '가려도 클릭 가능'이 설정과 같아도 적혀 있었다."""
        def new(raw):
            cfg = dict(config.DEFAULTS, **config.fit_all(raw))
            config._renew(cfg, raw)
            return [[r.get("locked") for r in x] for x in (cfg["panels"], cfg["lists"][0]["panels"], cfg["presets"]["가"]["targets"])]
        rows = [{"rect": [0, 0, 50, 50], "locked": v} for v in (True, False)]
        raw = {"click_through": False, "panels": rows, "lists": [{"id": 1, "panels": rows}], "presets": {"가": {"click_through": True, "targets": [dict(r, kind="panel") for r in rows]}}}
        self.assertEqual(new(raw), [[True, None], [True, None], [None, False]])
        self.assertEqual(new(dict(raw, close_quits=False)), [[True, False]] * 3)

    def test_only_in_meetings(self):
        """예전에는 자동 가리기를 켰을 때만 듣던 설정이다: 하던 대로 가린다."""
        def new(**raw):
            cfg = dict(config.DEFAULTS, presets={}, **raw)
            config._renew(cfg, raw)
            return cfg["notify_only_sharing"]
        key = "notify_only_sharing"
        self.assertEqual([new(share_auto=a, **{key: k}) for a, k in ((False, True), (True, True), (True, False))], [False, True, False])
        self.assertTrue(new(share_auto=False, mouse_do="panic", **{key: True}))
        p = {"가": {"share_auto": False, key: True}, "나": {"share_auto": True, key: True}}
        config._renew(dict(config.DEFAULTS, presets=p), {})
        self.assertEqual((p["가"][key], p["나"][key]), (False, True))

    def test_boss_page(self):
        s = self.settings("boss")
        self.eng.posts.clear()
        s.mouse.setCurrentIndex(1)
        s.mouse.activated.emit(1)
        self.assertEqual(self.cfg["mouse_button"], "back")
        self.assertIn(("hotkey",), self.eng.posts)
        self.core.set_option("float_button", True)
        self.assertTrue(all(r.isEnabled() for r in s.float_rows))
        with mock.patch.object(s, "_ask_icon", lambda: ""):         # 파일을 고르지 않았다
            s.float_look.activated.emit(5)
        self.assertEqual((self.cfg["float_look"], s.float_look.currentIndex()), ("circle", 0))
        with mock.patch.object(s, "_ask_icon", lambda: "0123456789ab.ico"):
            s.float_look.activated.emit(5)
        self.assertEqual((self.cfg["float_look"], self.cfg["float_file"]), ("file", "0123456789ab.ico"))
        s.float_look.activated.emit(4)
        self.assertFalse(s.float_icons.isHidden() or not s.btn_float.isHidden())
        s.float_icons.tiles["folder"].click()
        self.assertEqual(self.cfg["float_icon"], "folder")
        box = s.press_do["float_do"]
        for yes, now in ((False, ("vanish", 0)), (True, ("panic", 1))):
            with mock.patch("wincover.settings_window.confirm_monitor_cover", lambda *a, **k: yes):
                box.setCurrentIndex(1)
                box.activated.emit(1)
            self.assertEqual((self.cfg["float_do"], box.currentIndex()), now)
        self.assertEqual((self.cfg["mouse_do"], s.press_do["mouse_do"].currentIndex()), ("vanish", 0))      # 따로따로
        self.assertTrue(s.r_press["mouse_do"].isEnabled())
        self.core.set_option("float_button", False)
        self.assertFalse(s.r_press["float_do"].isEnabled())


if __name__ == "__main__":
    unittest.main()
