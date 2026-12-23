# -*- coding: utf-8 -*-
"""보스 키: 설정 화면에서 고른 것이 그대로 저장되고 쓰이는가."""
import contextlib
import copy
import json
import os
import queue
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import Qt                                       # noqa: E402
from PySide6.QtGui import QImage, QPixmap                           # noqa: E402
from PySide6.QtTest import QTest                                    # noqa: E402
from PySide6.QtWidgets import QApplication                          # noqa: E402

from wincover import boss, config, decoys, engine as eng, gui, sound     # noqa: E402
from test_undo import FakeEngine                                    # noqa: E402

app = QApplication.instance() or QApplication([])
MONITORS = [(1, (0, 0, 1920, 1080), True), (2, (1920, 0, 1080, 1920), False)]


class SettingsTest(unittest.TestCase):
    def test_values_are_checked(self):
        fit = config.fit
        self.assertEqual(fit("boss_style", {"cover_mode": "decoy", "decoy_image": "word", "opacity": 5, "x": 1}),
                         {"cover_mode": "decoy", "decoy_image": "word"})
        for bad in ({}, {"cover_mode": "blur"}, {"decoy_image": "word"}, "x"):
            self.assertIs(fit("boss_style", bad), config._BAD, bad)
        self.assertEqual(fit("boss_monitors", {"a": "black", "b": "off", "c": "", "d": 3}), {"a": "black", "b": "off"})
        self.assertEqual(json.loads(json.dumps(config.DEFAULTS["boss_style"])), config.DEFAULTS["boss_style"])

    def test_names(self):
        for style, key, name in (({"cover_mode": "decoy", "decoy_image": "update"}, "update", "Windows 업데이트 화면"),
                                 ({"cover_mode": "decoy", "decoy_image": "excel"}, "excel", "엑셀 화면"),
                                 ({"cover_mode": "solid", "color": "#000000"}, "black", "검은 화면"),
                                 ({"cover_mode": "image", "image": r"C:\a\회의.png"}, "file", "이미지 화면"),
                                 ({"cover_mode": "decoy", "decoy_exe": "chrome.exe"}, "program", "Chrome 화면")):
            self.assertEqual((boss.boss_screen(style)[0], boss.screen_name(style)), (key, name))


class EngineTest(unittest.TestCase):
    def styles(self, **cfg):
        e = eng.Engine(dict(config.DEFAULTS, **cfg))
        with mock.patch.object(eng, "monitor_devices", lambda: {"D1": 0, "D2": 0}), \
                mock.patch.object(eng, "monitor_ids", lambda: {"D1": ["id1"], "D2": ["id2"]}):
            return {d: s["decoy_image"] if s["cover_mode"] == "decoy" else s["color"] for d, s in e._boss_styles().items()}

    def test_each_monitor(self):
        self.assertEqual(self.styles(), {"D1": "update", "D2": "update"})
        self.assertEqual(self.styles(boss_monitors={"id2": "black"}), {"D1": "update", "D2": "#000000"})
        self.assertEqual(self.styles(boss_monitors={"id1": "off"}), {"D2": "update"})
        self.assertEqual(self.styles(boss_monitors={"D1": "off"}), {"D2": "update"})                # 고유 이름을 모르는 모니터
        self.assertEqual(self.styles(boss_monitors={"id1": "off", "id2": "off"}), {"D1": "update", "D2": "update"})
        self.assertEqual(self.styles(boss_monitors={"gone": "off"}), {"D1": "update", "D2": "update"})

    def test_usual_effect_is_not_mixed_in(self):
        e = eng.Engine(dict(config.DEFAULTS, opacity=30, gray=True, dim=50, cover_text="비공개"))
        o = eng.Overlay(1, "t")
        with mock.patch.object(eng, "monitor_devices", lambda: {"D1": 0}):
            o.special, o.style = "panic", e._boss_styles()["D1"]
        st = e._st(o)
        self.assertEqual((st["opacity"], st["gray"], st["dim"], st["cover_text"]), (100, False, 0, ""))


class SoundTest(unittest.TestCase):
    def test_only_what_was_switched_off_comes_back(self):
        calls = []

        def mute(on, only=None):
            calls.append((on, only))
            return ["스피커"]
        m = sound.Muter()
        with mock.patch.object(sound, "mute", mute):
            m.set(False).join(5)                    # 끈 적이 없으면 켜지도 않는다
            self.assertEqual(calls, [])
            m.set(True).join(5)
            m.set(True).join(5)
            m.set(False).join(5)
            m.set(False).join(5)
        self.assertEqual(calls, [(True, None), (False, ["스피커"])])

    def test_unplugged_or_crashed(self):
        """소리를 끈 사이 빠진 이어폰은 다시 꽂았을 때, 끈 채로 갑자기 꺼졌으면 다음에 켰을 때 돌아온다."""
        there, muted = ["스피커", "이어폰", "원래 꺼 둔 것"], {"원래 꺼 둔 것"}

        @contextlib.contextmanager
        def speakers():
            yield None, list(there)

        def call(d, _i, on, _c, types=()):
            (muted.add if on else muted.discard)(d)
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.multiple(sound, _speakers=speakers, _device_id=lambda d: d, _open=lambda ask, d, what: d,
                                    _number=lambda d, i, kind: d in muted, _call=call):
            path = os.path.join(d, "새 폴더", "muted.json")
            m = sound.Muter(path)
            m.set(True).join(5)
            self.assertEqual(len(muted), 3)
            there.remove("이어폰")
            m.set(False).join(5)
            self.assertEqual(muted, {"이어폰", "원래 꺼 둔 것"})
            m.check()
            m.set(True).join(5)                         # 그사이 또 눌러도 잊지 않는다
            m.set(False).join(5)
            there.append("이어폰")
            m._t = -9.0
            m.check()
            self.assertEqual((muted, os.path.exists(path)), ({"원래 꺼 둔 것"}, False))
            m.set(True).join(5)
            sound.Muter(path).check()                   # 갑자기 꺼진 뒤 다시 켰다
            self.assertEqual((muted, os.path.exists(path)), ({"원래 꺼 둔 것"}, False))


class DecoyStoreTest(unittest.TestCase):
    def test_pictures_in_use_are_kept(self):
        """큰 화면 여러 개를 덮어 다 더하면 정해 둔 크기를 넘어도, 쓰는 그림을 버렸다가 다시 그리기를 되풀이하지 않는다."""
        drawn, done = [], queue.Queue()
        p = decoys.Painter(done.put)
        p.KEEP = 100 * 100 * 4 * 2

        def ask(who, key):
            return p.get(who, key, lambda: drawn.append(key) or QImage(100, 100, QImage.Format_RGB32))
        for _ in range(3):
            for i in range(5):
                if ask(i, "그림 %d" % i) is None:
                    self.assertEqual(done.get(timeout=5), i)
        self.assertEqual(len(drawn), 5)
        for i in range(4):                              # 다른 크기가 되었거나 그만 쓰면 넘치는 것부터 버린다
            p.forget(i)
        self.assertEqual(list(p._got), ["그림 3", "그림 4"])


class PageTest(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(config, "save"), mock.patch.object(eng, "list_monitors", lambda: MONITORS),
                  mock.patch.object(eng, "monitor_device_at", lambda r: "D%d" % next(n for n, q, _p in MONITORS if q == r)),
                  mock.patch.object(eng, "monitor_ids", lambda: {"D1": ["id1"], "D2": ["id2"]})):
            p.start()
            self.addCleanup(p.stop)
        self.cfg, self.eng = copy.deepcopy(config.DEFAULTS), FakeEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.win = gui.MainWindow(self.core)
        self.addCleanup(self.win.close)
        self.win.btn_boss.click()
        self.page = self.win._settings
        self.addCleanup(self.page.close)

    def test_screen(self):
        g = self.page.boss.gallery
        self.assertEqual((self.page.stack.currentIndex(), g.key), ([p[0] for p in self.page.PAGES].index("boss"), "update"))
        self.assertTrue(self.page.boss.name_line.isHidden())
        g.tiles["excel"].click()
        self.assertEqual(self.cfg["boss_style"], {"cover_mode": "decoy", "decoy_image": "excel"})
        self.assertFalse(self.page.boss.name_line.isHidden())
        self.page.boss.name.setText("주간 보고")
        self.page.boss.name.textEdited.emit("주간 보고")
        self.assertEqual(self.cfg["boss_style"]["decoy_name"], "주간 보고")
        g.tiles["black"].click()
        self.assertEqual(self.cfg["boss_style"], {"cover_mode": "solid", "color": "#000000"})
        with mock.patch.object(boss.QFileDialog, "getOpenFileName", return_value=("", "")):
            g.tiles["file"].click()
        self.assertEqual((self.cfg["boss_style"]["cover_mode"], g.key), ("solid", "black"))         # 취소하면 그대로
        with mock.patch.object(boss.QFileDialog, "getOpenFileName", return_value=("C:/a/b.png", "")):
            g.tiles["file"].click()
        self.assertEqual(self.cfg["boss_style"], {"cover_mode": "image", "image": r"C:\a\b.png"})
        self.assertEqual((g.key, g.tiles["file"].text()), ("file", "b"))
        self.assertEqual(config.fit("boss_style", self.cfg["boss_style"]), self.cfg["boss_style"])

    def test_keyboard(self):
        """방향키로는 옮겨 다니기만 한다. 고르는 창과 모니터의 메뉴는 스페이스나 엔터로 연다."""
        g, opened = self.page.boss.gallery, []
        self.page.activateWindow()
        app.processEvents()
        g.tiles["black"].click()
        g.tiles["black"].setFocus()
        was = dict(self.cfg["boss_style"])
        with mock.patch.object(boss.ProgramPickerDialog, "exec", lambda _s: opened.append("program")), \
                mock.patch.object(boss.QFileDialog, "getOpenFileName", lambda *_a: (opened.append("file"), ("", ""))[1]), \
                mock.patch.object(self.page.boss_map, "_menu", opened.append):
            for name in ("program", "file"):
                QTest.keyClick(app.focusWidget(), Qt.Key_Right)
                self.assertEqual((app.focusWidget(), opened), (g.tiles[name], []))
                for key in (Qt.Key_Space, Qt.Key_Return):
                    QTest.keyClick(g.tiles[name], key)
                self.assertEqual((opened, self.cfg["boss_style"]), ([name] * 2, was))
                opened.clear()
            self.page.boss_map.tiles[1].setFocus()
            QTest.keyClick(app.focusWidget(), Qt.Key_Right)
            self.assertEqual((app.focusWidget(), opened), (self.page.boss_map.tiles[2], []))
            QTest.keyClick(app.focusWidget(), Qt.Key_Return)
            self.assertEqual(opened, [2])

    def menu(self, no):
        """모니터 그림을 눌렀을 때 뜨는 메뉴: {글: 항목}."""
        self.opened = self.page.boss_map.menu_for(no)
        return {a.text(): a for a in self.opened.actions()}

    def test_monitors(self):
        self.assertEqual(set(self.page.boss_map.tiles), {1, 2})
        m = self.menu(2)
        self.assertEqual([(t, a.isChecked(), a.isEnabled()) for t, a in m.items()],
                         [("Windows 업데이트 화면", True, True), ("검은 화면", False, True), ("가리지 않기", False, True)])
        m["가리지 않기"].trigger()
        self.assertEqual(self.cfg["boss_monitors"], {"id2": "off"})
        self.assertTrue(self.page.boss_map.tiles[2].off)
        self.assertFalse(self.menu(1)["가리지 않기"].isEnabled())       # 하나는 가려야 한다
        self.menu(1)["검은 화면"].trigger()
        self.menu(2)["Windows 업데이트 화면"].trigger()
        self.assertEqual(self.cfg["boss_monitors"], {"id1": "black"})
        self.assertIsInstance(boss.screen_picture({"cover_mode": "solid"}), QPixmap)
        self.assertEqual(boss.screen_picture({"cover_mode": "solid"}).toImage().pixelColor(1, 1), Qt.black)

    def test_one_monitor(self):
        with mock.patch.object(eng, "list_monitors", lambda: MONITORS[:1]):
            self.core.changed.emit()
            self.assertTrue(self.page.boss_box.isHidden() and self.page.boss_box.title.isHidden())
        self.core.changed.emit()
        self.assertFalse(self.page.boss_box.isHidden())

    def test_try_and_switches(self):
        with mock.patch("wincover.settings_window.confirm_monitor_cover", return_value=False):
            self.page._try_boss()
        self.assertNotIn(("panic",), self.eng.posts)
        with mock.patch("wincover.settings_window.confirm_monitor_cover", return_value=True):
            self.page._try_boss()
        self.assertIn(("panic",), self.eng.posts)
        self.page.sw["boss_mute"].click()
        self.page.sw["boss_click"].click()
        self.assertEqual((self.cfg["boss_mute"], self.cfg["boss_click"]), (False, True))


if __name__ == "__main__":
    unittest.main()
