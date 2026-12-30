# -*- coding: utf-8 -*-
"""보스 키: 설정 화면에서 고른 것이 그대로 저장되고 쓰이는가."""
import contextlib
import copy
import json
import os
import queue
import tempfile
import time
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
        word = {"cover_mode": "decoy", "decoy_image": "word"}
        self.assertEqual(fit("boss_monitors", {"a": "black", "b": "off", "c": "", "d": 3, "e": dict(word, x=1), "f": {"cover_mode": "blur"}}),
                         {"a": "black", "b": "off", "e": word})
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
        self.assertEqual(self.styles(boss_monitors={"id1": {"cover_mode": "decoy", "decoy_image": "word"},
                                                    "id2": {"cover_mode": "solid", "color": "#112233"}}), {"D1": "word", "D2": "#112233"})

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
        for on in (False, True):                    # [업데이트]가 생겨도 이름과 도움말이 남는다
            with mock.patch.object(type(self.core), "update_available", lambda _c: on):
                self.win.show()
                self.win.refresh()
                self.assertEqual((self.win.btn_upd.isVisible(), self.win.btn_boss.text(), self.win.help_boss.isVisible()), (on, "보스 키", True))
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
        """방향키로는 옮겨 다니기만 한다. 고르는 창을 열고 모니터를 고르는 것은 스페이스나 엔터로 한다."""
        g, opened = self.page.boss.gallery, []
        self.page.activateWindow()
        app.processEvents()
        g.tiles["black"].click()
        g.tiles["black"].setFocus()
        was = dict(self.cfg["boss_style"])
        with mock.patch.object(boss.ProgramPickerDialog, "exec", lambda _s: opened.append("program")), \
                mock.patch.object(boss.QFileDialog, "getOpenFileName", lambda *_a: (opened.append("file"), ("", ""))[1]):
            QTest.keyClick(app.focusWidget(), Qt.Key_Right)
            self.assertEqual((app.focusWidget(), self.cfg["boss_style"]), (g.tiles["off"], was))
            g.tabs[-1].click()                                  # 고르다 취소해도 이 묶음에 머문다
            for name in ("program", "file"):
                g.tiles["program"].setFocus()
                if name == "file":
                    QTest.keyClick(app.focusWidget(), Qt.Key_Right)
                self.assertEqual((app.focusWidget(), opened), (g.tiles[name], []))
                for key in (Qt.Key_Space, Qt.Key_Return):
                    QTest.keyClick(g.tiles[name], key)
                self.assertEqual((opened, self.cfg["boss_style"]), ([name] * 2, was))
                opened.clear()
            self.page.boss_map.tiles[1].setFocus()
            QTest.keyClick(app.focusWidget(), Qt.Key_Right)
            self.assertEqual((app.focusWidget(), self.page.boss_map.chosen), (self.page.boss_map.tiles[2], None))
            QTest.keyClick(app.focusWidget(), Qt.Key_Return)
            self.assertEqual(self.page.boss_map.chosen, 2)

    def test_screen_of_one_monitor(self):
        p, g, m = self.page, self.page.boss.gallery, self.page.boss_map
        self.assertEqual((set(m.tiles), m.chosen, p.boss_all.isHidden(), p.boss_shown.title.text()), ({1, 2}, None, True, "보여 줄 화면 · 모든 모니터"))
        m.tiles[2].click()
        self.assertEqual((m.chosen, p.boss_all.isHidden(), g.key, p.boss_shown.title.text()), (2, False, "update", "보여 줄 화면 · 모니터 2"))
        g.tiles["black"].click()
        self.assertEqual((self.cfg["boss_monitors"], self.cfg["boss_style"]["decoy_image"]), ({"id2": "black"}, "update"))
        m.tiles[1].click()
        self.assertEqual(g.key, "update")
        g.tiles["excel"].click()
        p.boss.name.textEdited.emit("주간 보고")
        self.assertEqual(self.cfg["boss_monitors"], {"id2": "black", "id1": {"cover_mode": "decoy", "decoy_image": "excel", "decoy_name": "주간 보고"}})
        self.assertEqual((m.tiles[1].name, m.tiles[2].name), ("엑셀", "검은 화면"))
        g.tiles["update"].click()
        self.assertEqual(self.cfg["boss_monitors"], {"id2": "black"})           # 모두 같은 화면으로 돌아왔으니 따로 적지 않는다
        m.tiles[1].click()                                                      # 고른 것을 다시 누르면 모두
        self.assertEqual((m.chosen, g.key, p.boss.note.isHidden()), (None, "", False))      # 모니터마다 다르다
        self.cfg["boss_monitors"]["집"] = "off"
        g.tiles["word"].click()
        self.assertEqual((self.cfg["boss_style"]["decoy_image"], self.cfg["boss_monitors"], g.key), ("word", {"집": "off"}, "word"))     # 지금 없는 모니터의 것은 남긴다

    def test_one_is_always_covered(self):
        p, g, m = self.page, self.page.boss.gallery, self.page.boss_map
        g.tiles["off"].click()
        self.assertEqual((self.cfg["boss_monitors"], g.key), ({}, "update"))
        self.assertIn("먼저", p.toast.text.text())
        m.tiles[1].click()
        g.tiles["off"].click()
        self.assertEqual((self.cfg["boss_monitors"], g.key, m.tiles[1].what), ({"id1": "off"}, "off", "off"))
        m.tiles[2].click()
        g.tiles["off"].click()
        self.assertEqual((self.cfg["boss_monitors"], g.key), ({"id1": "off"}, "update"))
        self.assertIn("하나는", p.toast.text.text())

    def test_monitor_comes_and_goes(self):
        """설정 창이 열린 채로 모니터를 빼면 그림도 따라간다."""
        p, mons = self.page, self.core.monitors()
        self.assertEqual(len(p.boss_map.tiles), len(mons))
        with mock.patch.object(self.core, "monitors", lambda: mons[:1]):
            p._screens_soon()
            self.assertTrue(p._screens.isActive())
            p._screens.timeout.emit()
            self.assertEqual((len(p.boss_map.tiles), p.boss_box.isHidden(), p.boss.gallery.tiles["off"].isHidden()), (1, True, True))
        p._screens_changed()
        self.assertEqual((len(p.boss_map.tiles), p.boss_box.isHidden()), (len(mons), False))

    def test_words_without_the_button(self):
        """[가림 풀기]를 꺼 두었으면 단축키로만 닫는다고 말한다."""
        said = []
        with mock.patch.object(gui, "ask", lambda _p, _t, _q, text, *a: (said.append(text), (True, False))[1]):
            for on in (True, False):
                gui.confirm_monitor_cover(None, self.core, "?", "설정", "Ctrl+Alt+Q", on)
            gui.confirm_monitor_cover(None, self.core, "?", "설정", "", False)
        self.assertEqual(["[가림 풀기]" in t for t in said], [True, False, True])
        self.assertIn("Ctrl+Alt+Q", said[1])

    def drag(self, key, target, drop=True):
        """갤러리의 화면을 target(위젯)의 가운데로 끈다."""
        g = self.page.boss.gallery
        for i, keys in enumerate(g._groups):
            if key in keys:
                g.show_group(i)
        app.processEvents()
        t = g.tiles[key]
        a, b = t.rect().center(), t.mapFromGlobal(target.mapToGlobal(target.rect().center()))
        QTest.mousePress(t, Qt.LeftButton, Qt.NoModifier, a)
        for i in range(1, 5):
            QTest.mouseMove(t, a + (b - a) * i / 4)
        if drop:
            QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, b)
        return t, b

    def test_drag_to_a_monitor(self):
        m, style = self.page.boss_map, dict(self.cfg["boss_style"])
        self.drag("excel", m.tiles[2])
        excel = {"cover_mode": "decoy", "decoy_image": "excel"}
        self.assertEqual((self.cfg["boss_monitors"], self.cfg["boss_style"], m.chosen), ({"id2": excel}, style, 2))
        self.drag("off", m.tiles[1])
        self.assertEqual(self.cfg["boss_monitors"], {"id2": excel, "id1": "off"})
        self.drag("black", self.page.boss.gallery.tiles["word"])                # 모니터가 아닌 곳에 놓았다
        self.assertEqual((self.cfg["boss_monitors"], self.cfg["boss_style"]), ({"id2": excel, "id1": "off"}, style))
        with mock.patch.object(boss.QFileDialog, "getOpenFileName", return_value=("", "")):
            self.drag("file", m.tiles[2])                                       # 고르다 취소했다
        self.assertEqual(self.cfg["boss_monitors"]["id2"], excel)
        self.assertIsNone(app.overrideCursor())

    def test_drag_is_shown_and_can_be_cancelled(self):
        m = self.page.boss_map
        self.page.activateWindow()                                              # 앞에 있는 창에서는 Esc 가 닫기 단축키다
        t, b = self.drag("excel", m.tiles[2], drop=False)
        self.assertEqual((m.tiles[1].aimed, m.tiles[2].aimed, m.tiles[2].name), (False, True, "엑셀"))
        self.assertTrue(any(isinstance(w, boss._Ghost) and w.isVisible() for w in self.page.children()))
        QTest.keyClick(self.page, Qt.Key_Escape)
        self.assertEqual((m.tiles[2].aimed, m.tiles[2].name, app.overrideCursor()), (False, "Windows 업데이트", None))
        QTest.mouseRelease(t, Qt.LeftButton, Qt.NoModifier, b)
        self.assertEqual((self.cfg["boss_monitors"], self.page.isVisible()), ({}, True))
        self.page.boss.gallery.tiles["word"].click()                            # 그 뒤에도 눌러서 고른다
        self.assertEqual(self.cfg["boss_style"]["decoy_image"], "word")

    def test_pictures(self):
        self.assertIsInstance(boss.screen_picture({"cover_mode": "solid"}), QPixmap)
        self.assertEqual(boss.screen_picture({"cover_mode": "solid"}).toImage().pixelColor(1, 1), Qt.black)

    def test_without_the_button(self):
        """[가림 풀기]는 단축키로 풀 수 있을 때만, 경고하고 나서 없앤다."""
        p = self.page
        self.cfg["panic_hotkey"] = ""
        self.core.changed.emit()
        self.assertEqual((p.r_button.isEnabled(), p.sw_button.isChecked()), (False, True))
        self.cfg["panic_hotkey"] = "Ctrl+Alt+Q"
        self.core.changed.emit()
        self.assertTrue(p.r_button.isEnabled())
        with mock.patch("wincover.settings_window.ask", return_value=(False, False)) as ask:
            p.sw_button.click()
        self.assertIn("Ctrl+Alt+Q", ask.call_args[0][3])
        self.assertEqual((self.cfg["boss_button"], p.sw_button.isChecked()), (True, True))
        with mock.patch("wincover.settings_window.ask", return_value=(True, False)):
            p.sw_button.click()
        self.assertEqual((self.cfg["boss_button"], p.sw_button.isChecked()), (False, False))
        self.eng.panic_hotkey_ok = False                                        # 다른 프로그램이 그 단축키를 쓰고 있다
        self.core.changed.emit()
        self.assertEqual((p.r_button.isEnabled(), p.sw_button.isChecked()), (False, True))
        self.eng.panic_hotkey_ok = True
        self.core.changed.emit()
        with mock.patch("wincover.settings_window.ask") as ask:
            p.sw_button.click()                                                 # 다시 켜는 것은 묻지 않는다
        ask.assert_not_called()
        self.assertTrue(self.cfg["boss_button"])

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


class TaskbarTest(unittest.TestCase):
    def test_looks_like_this_windows(self):
        """모니터 전체를 덮는 위장 화면의 작업 표시줄: Windows 11 은 밝고 높고, 10 은 어둡고 낮다."""
        for new, tall in ((True, 48), (False, 40)):
            with mock.patch.object(decoys, "NEW_WINDOWS", new):
                for w in (120, 500, 900, 1366, 3840):
                    im = decoys.draw("excel", w, 400, taskbar=True)
                    above, bar = (im.pixelColor(2, 400 - tall + dy).lightness() for dy in (-3, 3))
                    self.assertGreater(above, 200, (new, w))
                    self.assertEqual(bar < 60, not new, (new, w, bar))


class MuterTest(unittest.TestCase):
    """소리를 끄고 있는 동안 장치가 바뀔 때."""

    def setUp(self):
        self.dev = {"스피커": False}            # 장치: 꺼져 있는가

        def mute(on, only=None):
            out = [d for d, off in self.dev.items() if (only is None or d in only) and off != on]
            self.dev.update({d: on for d in out})
            return out if on else [d for d in self.dev if only is None or d in only]
        for name, fn in (("mute", mute), ("present", lambda: list(self.dev))):
            p = mock.patch.object(sound, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.m = sound.Muter()

    def test_speaker_connected_meanwhile(self):
        self.dev["모니터"] = True              # 사용자가 꺼 둔 것
        self.m.set(True).join(5)
        self.dev["이어폰"] = False
        self.m.check()
        self.assertEqual(self.dev, {"스피커": True, "모니터": True, "이어폰": True})
        self.dev["이어폰"] = False             # 사용자가 도로 켰다
        self.m.check()
        self.assertFalse(self.dev["이어폰"])
        self.m.set(False).join(5)
        self.assertEqual(self.dev, {"스피커": False, "모니터": True, "이어폰": False})

    def test_on_again_while_it_is_being_switched_off(self):
        self.m.set(True).join(5)
        real, turns = sound.mute, []

        def slow(on, only=None):
            if not on and not turns:
                turns.append(self.m.set(True))          # 켜는 도중에 보스 키를 또 눌렀다
            return real(on, only)
        with mock.patch.object(sound, "mute", slow):
            self.m.set(False).join(5)
            turns[0].join(5)
        self.assertEqual(self.dev, {"스피커": True})

    def test_record_stays_fresh(self):
        """며칠을 꺼 두어도 기록이 오래된 것이 되지 않는다."""
        with tempfile.TemporaryDirectory() as d:
            m = sound.Muter(os.path.join(d, "muted.json"))
            m.set(True).join(5)
            os.utime(m._path, (time.time() - 3 * 86400,) * 2)
            m._t = -1e9
            m.check()
            self.assertLess(time.time() - os.path.getmtime(m._path), 60)
            m.set(False).join(5)
            self.assertFalse(os.path.exists(m._path))

    def test_left_off_by_force(self):
        """끈 채로 갑자기 꺼졌으면 다음에 켜졌을 때 켠다. 하루가 지났으면 그 뒤에 사용자가 끈 것일 수 있으니 그대로 둔다."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "muted.json")
            for age, back in ((60, True), (3 * 86400, False)):
                self.dev["스피커"] = True
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(["스피커"], f)
                os.utime(path, (time.time() - age,) * 2)
                m = sound.Muter(path)
                m.check()
                self.assertEqual((self.dev["스피커"], os.path.exists(path)), (not back, False), age)


if __name__ == "__main__":
    unittest.main()
