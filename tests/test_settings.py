# -*- coding: utf-8 -*-
"""설정 내보내기·가져오기·초기화, 종료 확인, 트레이 클릭."""
import copy
import io
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtCore import QPoint, QRect                            # noqa: E402
from PySide6.QtGui import QColor                                    # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QMessageBox, QSystemTrayIcon         # noqa: E402

from wincover import config, gui, widgets                           # noqa: E402
from test_undo import FakeEngine, panel                             # noqa: E402

app = QApplication.instance() or QApplication([])


class FileTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "설정.json")

    def write(self, text):
        with io.open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_round_trip(self):
        cfg = copy.deepcopy(config.DEFAULTS)
        cfg.update(strength=77, window_hotkey="Ctrl+Alt+W", first_run_done=True,
                   panels=[{"rect": [1, 2, 300, 200], "label": "영역 1"}],
                   presets={"회의용": {"strength": 33, "cover_mode": "solid"}})
        config.export_settings(cfg, self.path)
        new = config.import_settings(self.path)
        for k, v in cfg.items():
            if k in config.LOCAL_KEYS:
                self.assertNotIn(k, new)
            elif k not in ("panels", "presets"):
                self.assertEqual(new[k], v, k)
        self.assertEqual(new["panels"][0]["rect"], [1, 2, 300, 200])
        self.assertEqual((new["presets"]["회의용"]["strength"], new["presets"]["회의용"]["cover_mode"]), (33, "solid"))

    def test_plain_settings_file_works_too(self):
        self.write(json.dumps(dict(config.DEFAULTS, strength=12), ensure_ascii=False))
        self.assertEqual(config.import_settings(self.path)["strength"], 12)

    def test_other_files_are_refused(self):
        for text in ("", "안녕", "[1, 2]", '{"a": 1}', '{"app": "WinCover", "settings": 5}',
                     '{"app": "WinCover", "settings": {"strength": 5}}', "[" * 100000):
            self.write(text)
            self.assertRaises(ValueError, config.import_settings, self.path)
        with open(self.path, "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\xff\xfe\x00")
        self.assertRaises(ValueError, config.import_settings, self.path)
        self.assertRaises(OSError, config.import_settings, self.path + ".none")

    def test_bad_values_are_dropped(self):
        self.write(json.dumps({"app": "WinCover", "settings": dict(
            config.DEFAULTS, strength=9999, opacity="many", cover_mode="<script>", hotkey=5, auto_apps="x",
            panels=[{"rect": [0, 0, 0, 5]}, {"rect": [0, 0, 10 ** 9, 5]}, {"rect": "x"}, 7, {"rect": [5, 6, 70, 80]}],
            presets={"좋은 것": {"strength": 5}, "나쁜 것": 3})}, ensure_ascii=False))
        new = config.import_settings(self.path)
        self.assertLessEqual(new.get("strength", 0), 100)
        for k in ("opacity", "cover_mode", "hotkey", "auto_apps"):
            self.assertIn(new.get(k, config.DEFAULTS[k]), (config.DEFAULTS[k],), k)
        self.assertEqual([p["rect"] for p in new["panels"]], [[5, 6, 70, 80]])
        self.assertEqual(list(new["presets"]), ["좋은 것"])

    def test_network_pictures_are_dropped(self):
        style = {"cover_mode": "image", "image": r"\\server\x.png"}
        self.write(json.dumps({"app": "WinCover", "settings": dict(
            config.DEFAULTS, image=r"\\server\x.png", decoy_image="//server/y.png",
            panels=[{"rect": [5, 6, 70, 80], "style": style}], presets={"a": {"image": r"\\server\x.png"}})}))
        self.assertNotIn("server", json.dumps(config.import_settings(self.path)))


class KeptTest(unittest.TestCase):
    """화면에서 바꾼 것은 곧 파일에 적혀서, 껐다 켜도 그대로다."""
    def start(self):
        core = gui.Core(config.load(), FakeEngine(), updater=mock.Mock())
        win = gui.MainWindow(core)
        self.addCleanup(win.close)
        return core, win

    def test_effects_come_back(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(config, "CFG_PATH", os.path.join(d.name, "settings.json"))
        p.start()
        self.addCleanup(p.stop)
        pics = [widgets.decoy_picture(k) for k in ("lock", "broken")]
        core, win = self.start()
        bar = win.effect
        bar.strength.slider.setValue(23)
        bar.tiles["mosaic"].click()
        bar.strength.slider.setValue(81)
        bar.tiles["image"].click()
        for path in pics:
            bar._emit("image", path)
        bar.tiles["decoy"].click()
        bar._emit("decoy_image", "mail")
        bar.tiles["solid"].click()
        with mock.patch.object(widgets.QColorDialog, "getColor", return_value=QColor("#336699")):
            bar.btn_color.click()
        self.assertTrue(core._save_t.isActive() and core._save_t.interval() <= 1000)
        core._save_t.timeout.emit()                     # 0.5초 뒤에 저절로 적는 것
        core, win = self.start()                        # 다시 켰다
        c, bar = core.cfg, win.effect
        self.assertEqual((c["cover_mode"], c["color"], c["image"], c["decoy_image"]), ("solid", "#336699", pics[1], "mail"))
        for mode, strength in (("blur", 23), ("mosaic", 81), ("blur", 23)):
            bar.tiles[mode].click()
            self.assertEqual((core.cfg["strength"], bar.strength.value()), (strength, strength), mode)
        bar.tiles["image"].click()
        self.assertEqual([t.path for t in bar.recent.thumbs], pics[:1])


class CoreCase(unittest.TestCase):
    def setUp(self):
        self.auto, self.menu = [False], [False]
        for obj, name, fn in ((config, "save", lambda *_: None), (gui.shell, "autostart_enabled", lambda: self.auto[0]),
                              (gui.shell, "set_autostart", lambda on: (self.auto.__setitem__(0, on), True)[1]),
                              (gui.shell, "start_menu_registered", lambda: self.menu[0]),
                              (gui.shell, "register_start_menu", lambda: self.menu.__setitem__(0, True)),
                              (gui.shell, "unregister_start_menu", lambda: self.menu.__setitem__(0, False))):
            p = mock.patch.object(obj, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.eng = FakeEngine()
        cfg = copy.deepcopy(config.DEFAULTS)
        cfg.update(first_run_done=True, strength=77, presets={"회의용": {"strength": 5}})
        self.core = gui.Core(cfg, self.eng, updater=mock.Mock())
        self.eng.rows[1] = panel(1, "영역 1", (10, 20, 300, 200))

    def answer(self, yes=True, check=None):
        """확인창에 답한다. 물어본 글이 self.asked 에 남는다. check = 체크 상자를 켤지(None 이면 처음 켜진 그대로)."""
        def ask(*a, **_k):
            self.asked.append(a[1:])
            box = a[5] if len(a) > 5 else ""
            return yes, bool(check) if isinstance(box, str) else [on if check is None else check for _t, on in box]
        self.asked = []
        p = mock.patch.object(gui, "ask", ask)
        p.start()
        self.addCleanup(p.stop)


class ResetTest(CoreCase):
    def test_cancel_changes_nothing(self):
        self.answer(False)
        self.assertFalse(self.core.reset_settings())
        self.assertEqual((self.core.cfg["strength"], len(self.eng.rows), len(self.asked)), (77, 1, 1))
        self.assertFalse(self.core.can_undo())

    def test_reset_and_undo(self):
        self.answer()
        self.auto[0] = self.menu[0] = True
        self.assertTrue(self.core.reset_settings())
        c = self.core.cfg
        self.assertEqual((c["strength"], c["first_run_done"], list(c["presets"])),
                         (config.DEFAULTS["strength"], True, ["회의용"]))
        self.assertEqual((self.eng.rows, self.auto[0], self.menu[0]), ({}, False, False))
        self.assertTrue(self.core.undo())
        self.assertEqual((c["strength"], self.auto[0], self.menu[0]), (77, True, True))
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 1"])

    def test_presets_only_when_asked(self):
        self.answer(check=True)
        self.core.reset_settings()
        self.assertEqual(self.core.cfg["presets"], config.START_PRESETS)
        self.core.undo()
        self.assertEqual(list(self.core.cfg["presets"]), ["회의용"])

    def test_every_setting(self):
        """바꿀 수 있는 값은 하나도 남지 않는다. 프리셋, 이름과 아이콘은 물어본 대로."""
        own = {"own_name": "custom", "own_name_text": "회의록", "own_icon": "memo", "own_icon_file": "0123456789ab.ico"}
        for check in (None, True, False):
            c = self.core.cfg
            for k, v in config.DEFAULTS.items():
                if isinstance(v, bool):
                    c[k] = not v
            c.update(own, first_run_done=True, panic_hotkey="Ctrl+Alt+F9", window_hotkey="Ctrl+Alt+F8", reveal_key="F6", hotkey="Ctrl+Alt+F7",
                     ui_scale=125, boss_style={"cover_mode": "solid", "color": "#111111"}, boss_monitors={"id": "black"},
                     auto_apps=["a.exe"], title_keywords=["가"], presets={"내 것": {"strength": 5}}, lab={"distance": 80})
            self.answer(check=check)
            self.assertTrue(self.core.reset_settings())
            self.assertEqual([on for _t, on in self.asked[0][4]], [True, False])
            left = {k for k in c if c[k] != config.DEFAULTS[k]}
            self.assertEqual(left, {"first_run_done"} | ({"presets"} if check is not True else set()) | (set(own) if check is False else set()))

    def test_shortcut_being_typed(self):
        """단축키 칸에 커서가 있는 채로 초기화해도 칸에서 나올 때 옛 단축키가 되살아나지 않는다."""
        c = self.core.cfg
        for key, first in (("panic_hotkey", config.DEFAULTS["panic_hotkey"]), ("hotkey", config.DEFAULTS["hotkey"])):
            c[key] = "Ctrl+Alt+F9"
            self.core.hotkey_suspend(True, key)
            self.answer()
            self.core.reset_settings()
            self.core.hotkey_suspend(False, key)
            self.assertEqual(c[key], first)

    def test_shortcuts_and_file_first(self):
        """우리 창의 모습을 바꾸다 실패해도 단축키와 저장은 이미 끝나 있다."""
        self.answer()
        self.core.cfg["panic_hotkey"] = "Ctrl+Alt+F9"
        with mock.patch.object(config, "save") as save, mock.patch.object(self.core, "apply_hide_own", side_effect=OSError):
            self.assertRaises(OSError, self.core.reset_settings)
        self.assertEqual(save.call_args[0][0]["panic_hotkey"], config.DEFAULTS["panic_hotkey"])
        self.assertIn(("hotkey",), self.eng.posts)

    def test_asks_only_what_was_changed(self):
        self.answer()
        self.core.cfg["presets"] = copy.deepcopy(config.START_PRESETS)
        self.core.reset_settings()
        self.assertEqual(self.asked[0][4], [])

    def test_two_check_boxes(self):
        """확인 창에 체크 상자 두 개가 겹치지 않고 나오고, 켠 것만 돌아온다."""
        def look(box):
            box.show()
            QApplication.processEvents()
            a, b = (x for x in box.findChildren(QCheckBox) if x.text())
            self.assertIs(a.nextInFocusChain(), b)
            self.assertEqual((a.text(), a.isChecked(), b.text(), b.isChecked()), ("가", True, "나", False))
            ra, rb = (QRect(x.mapTo(box, QPoint(0, 0)), x.size()) for x in (a, b))
            self.assertTrue(a.isVisible() and b.isVisible() and box.rect().contains(ra) and box.rect().contains(rb) and not ra.intersects(rb))
            self.assertEqual(ra.left(), rb.left())
            b.setChecked(True)
            a.setChecked(False)
            box.close()
        with mock.patch.object(QMessageBox, "exec", look):
            self.assertEqual(gui.ask(None, "제목", "묻는 말", "설명", "예", [("가", True), ("나", False)])[1], [False, True])
            self.assertEqual(gui.ask.__defaults__[0], "")

    def test_defaults_stay_clean(self):
        before = copy.deepcopy(config.DEFAULTS)
        self.answer()
        self.core.reset_settings()
        self.core.cfg["auto_apps"].append("x.exe")
        self.core.cfg["presets"]["새것"] = {}
        self.assertEqual(config.DEFAULTS, before)


class ImportTest(CoreCase):
    def setUp(self):
        super().setUp()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "a.json")
        other = copy.deepcopy(config.DEFAULTS)
        other.update(strength=11, presets={"회의용": {"strength": 60}, "게임": {"strength": 70}},
                     panels=[{"rect": [1, 2, 30, 40], "label": "영역 9"}])
        config.export_settings(other, self.path)

    def test_import_and_undo(self):
        self.answer()
        self.assertTrue(self.core.import_settings(self.path))
        c = self.core.cfg
        self.assertEqual(c["strength"], 11)
        self.assertEqual({k: v["strength"] for k, v in c["presets"].items()},
                         {"회의용": 5, "회의용 (2)": 60, "게임": 70})
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 9"])
        self.core.import_settings(self.path)
        self.assertEqual(len(c["presets"]), 3)              # 같은 것을 또 가져와도 늘지 않는다
        self.core.undo()
        self.core.undo()
        self.assertEqual((c["strength"], list(c["presets"])), (77, ["회의용"]))
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 1"])

    def test_capture_only_needs_its_own_yes(self):
        self.answer()
        with io.open(self.path, "w", encoding="utf-8") as f:
            json.dump(dict(config.DEFAULTS, capture_only_all=True, strength=11), f)
        with mock.patch.object(gui, "confirm_capture_only", return_value=False) as sure:
            self.assertFalse(self.core.import_settings(self.path))
            self.assertEqual((sure.call_count, self.core.cfg["strength"]), (1, 77))
            sure.return_value = True
            self.assertTrue(self.core.import_settings(self.path))
            self.assertTrue(self.core.cfg["capture_only_all"])


class QuitTest(CoreCase):
    def test_asks_only_while_covering(self):
        with mock.patch.object(gui.QApplication, "quit") as q:
            self.answer(False)
            self.core.ask_quit()
            self.assertEqual((len(self.asked), q.call_count), (1, 0))
            self.eng.rows[1]["enabled"] = False
            self.core.ask_quit()
            self.assertEqual((len(self.asked), q.call_count), (1, 1))


class TrayTest(CoreCase):
    def test_click_opens_the_window(self):
        win = mock.Mock()
        win.isVisible.return_value = False
        tray = mock.Mock(window=win)
        for reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            gui.Tray._activated(tray, reason)
        self.assertEqual(win.show_and_raise.call_count, 2)
        gui.Tray._activated(tray, QSystemTrayIcon.Context)
        self.assertEqual(win.show_and_raise.call_count, 2)
        self.assertNotIn(("all", False), self.eng.posts)


if __name__ == "__main__":
    unittest.main()
