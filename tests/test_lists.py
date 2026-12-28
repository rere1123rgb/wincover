# -*- coding: utf-8 -*-
"""목록 탭: 바꾸기, 추가, 복제, 이름, 차례, 삭제와 되돌리기, 단축키, 트레이 메뉴, 저장 파일, 예전 프리셋에서 옮기기."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication        # noqa: E402

from wincover import config, gui, lists            # noqa: E402
from test_undo import FakeEngine, panel, window    # noqa: E402

app = QApplication.instance() or QApplication([])


class Engine(FakeEngine):
    """목록을 바꾸는 것까지 하는 가짜 엔진."""
    list_id, ready = 1, True

    def covers_state(self):
        if not self.ready:
            return None
        out = {"list": self.list_id, "panels": [], "windows": [], "monitors": []}
        for i, r in enumerate(self.rows.values()):
            key = "windows" if r["kind"] == "window" else "monitors" if r.get("full_monitor") else "panels"
            out[key].append({k: copy.deepcopy(r.get(k)) for k in ("id", "label", "enabled", "style", "rect", "named", "hid")} | {"at": i})
        return out

    def do(self, *a):
        if a[0] == "list":
            old = self.covers_state()
            if old is not None:
                self._swap(a[1])
                self.list_id = a[2]
            self.on_event("list", (old, a[2]))
        elif a[0] == "list_is":
            self.list_id = a[1]
        super().do(*a)


class Case(unittest.TestCase):
    def setUp(self):
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg.update(first_run_done=True, presets={})
        self.eng = Engine()
        self.eng.rows = {7: window(7, "메모"), -1: panel(-1, "영역 1", (1, 2, 30, 40))}
        for p in (mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed")), mock.patch.object(gui.eng, "window_text", lambda h: "창 %s" % h),
                  mock.patch.object(config, "save", lambda c: self.saved.append(copy.deepcopy(c)) or True)):
            p.start()
            self.addCleanup(p.stop)
        self.saved = []
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.win = gui.MainWindow(self.core)
        self.addCleanup(self.win.deleteLater)
        self.pump()

    def pump(self):
        for _ in range(5):
            app.processEvents()

    def names(self):
        return [p["name"] for p in self.cfg["lists"]]

    def tabs(self):
        b = self.win.tabs.bar
        return [b.tabText(i) for i in range(b.count())], b.currentIndex()

    def here(self):
        return sorted(r["label"] for r in self.eng.rows.values())


class SwitchTest(Case):
    def test_add_switch_and_come_back(self):
        c = self.core
        self.assertEqual(self.tabs(), (["기본"], 0))
        self.assertTrue(c.add_list("  회의  "))
        self.pump()
        self.assertEqual((self.names(), self.cfg["list_now"], self.here(), self.tabs()), (["기본", "회의"], 2, [], (["기본", "회의"], 1)))
        self.eng.rows[8] = window(8, "그림", enabled=False)
        self.win.tabs.bar.setCurrentIndex(0)                # 탭을 누른다
        self.pump()
        self.assertEqual((self.cfg["list_now"], self.here()), (1, ["메모", "영역 1"]))
        self.assertEqual([w["label"] for w in self.cfg["lists"][1]["windows"]], ["그림"])
        self.assertNotIn("windows", self.cfg["lists"][0])   # 지금 것의 내용은 한 군데에만 있다
        c.switch_list(2)
        self.pump()
        self.assertEqual([(r["label"], r["enabled"]) for r in self.eng.rows.values()], [("그림", False)])
        self.assertFalse(c.switch_list(2) or c.switch_list(99))

    def test_copy_starts_the_same(self):
        self.core.add_list("둘", "Ctrl+Alt+2", True)
        self.pump()
        self.assertEqual((self.here(), self.core.list_size(1), self.core.list_size(2)), (["메모", "영역 1"], 2, 2))
        self.assertIn(("change", 7), self.eng.steps)        # 뺐다 넣지 않는다
        self.assertNotIn(("out", 7), self.eng.steps)
        self.eng.rows.pop(7)
        self.core.copy_list(1)                              # 지금 것이 아닌 목록을 복제: 그 뒤에
        self.pump()
        self.assertEqual((self.names(), self.here()), (["기본", "기본 (2)", "둘"], ["메모", "영역 1"]))

    def test_switching_again_before_it_is_done(self):
        c = self.core
        for n in "나다":
            c.add_list(n)
            self.pump()
        self.eng.rows[9] = window(9, "셋째")
        self.eng.busy = True
        self.assertTrue(c.switch_list(1) and c.switch_list(2))
        self.assertEqual(c.list_shown(), 2)
        self.assertEqual(c._cfg_to_save()["list_now"], 3)
        self.eng.catch_up()
        self.pump()
        self.assertEqual((self.cfg["list_now"], self.here(), c.list_size(3), c.list_size(1)), (2, [], 1, 2))

    def test_not_ready(self):
        self.core.add_list("둘")
        self.pump()
        self.eng.ready = False
        self.core.switch_list(1)
        self.pump()
        self.assertEqual((self.cfg["list_now"], self.core.list_shown(), self.tabs()[1]), (2, 2, 1))

    def test_half_changed_list_is_not_saved(self):
        """엔진이 바꾸는 사이에 저장하면 마지막으로 본 것을 적는다."""
        self.core._on_engine()
        self.eng.ready = False
        self.assertEqual([w["label"] for w in self.core._cfg_to_save()["windows"]], ["메모"])
        self.eng.ready, self.eng.list_id, self.eng.rows = True, 5, {}
        self.assertEqual([w["label"] for w in self.core._cfg_to_save()["windows"]], ["메모"])


class EditTest(Case):
    def test_name_order_and_shortcut(self):
        c = self.core
        c.add_list("회의", "Ctrl+Alt+2")
        self.pump()
        self.assertFalse(c.edit_list(2, "  ", ""))
        self.assertTrue(c.edit_list(2, "수업 & 발표", "Ctrl+Alt+3"))
        self.assertEqual((self.names()[1], self.tabs()[0][1], c.hotkey_value("list:2")), ("수업 & 발표", "수업 && 발표", "Ctrl+Alt+3"))
        self.assertIn("목록 ‘수업 & 발표’", c.hotkey_problem("Ctrl+Alt+3", "panic_hotkey"))
        self.assertEqual(c.hotkey_problem("Ctrl+Alt+3", "list:2"), "")
        self.assertTrue(c.hotkey_problem(self.cfg["hotkey"], "list:2"))
        self.win.tabs.bar.moveTab(1, 0)
        self.pump()
        self.assertEqual((self.names(), self.tabs()), (["수업 & 발표", "기본"], (["수업 && 발표", "기본"], 0)))

    def test_shortcut_events(self):
        said = []
        self.core.notify.connect(said.append)
        for n in "나다":
            self.core.add_list(n)
            self.pump()
        for data, want in ((None, 1), (3, 3), (3, 3), (2, 2), (None, 3)):       # None = 다음 목록
            self.eng.on_event("list_hotkey", data)
            self.pump()
            self.assertEqual(self.cfg["list_now"], want)
        self.assertEqual(said, ["‘%s’ 목록으로 바꿨어요" % n for n in ("기본", "다", "나", "다")])

    def test_shortcut_while_typing_it(self):
        """입력하는 동안에는 등록을 풀고, 그 사이에 저장해도 단축키를 잃지 않는다."""
        c = self.core
        c.add_list("회의", "Ctrl+Alt+2")
        self.pump()
        c.hotkey_suspend(True, "list:2")
        self.assertEqual((self.cfg["lists"][1]["hotkey"], c.hotkey_value("list:2"), c._cfg_to_save()["lists"][1]["hotkey"]), ("", "Ctrl+Alt+2", "Ctrl+Alt+2"))
        self.assertNotIn("list:2", c._cfg_to_save())
        c.hotkey_suspend(False, "list:2")
        self.assertEqual(self.cfg["lists"][1]["hotkey"], "Ctrl+Alt+2")

    def test_settings_page_follows(self):
        s = self.win.show_settings("keys") or self.win._settings
        self.core.add_list("회의", "Ctrl+Alt+2")
        self.pump()
        self.assertEqual([r.title.text() for r in s.list_keys], ["목록 ‘기본’", "목록 ‘회의’"])
        self.assertEqual(s.list_keys[1].value(), "Ctrl+Alt+2")
        self.core.edit_list(2, "수업", "Ctrl+Alt+5")
        self.pump()
        self.assertEqual((s.list_keys[1].title.text(), s.list_keys[1].value()), ("목록 ‘수업’", "Ctrl+Alt+5"))
        s.list_keys[1]._clear()
        self.assertEqual((self.cfg["lists"][1]["hotkey"], self.win.tabs.bar.tabToolTip(1)), ("", "수업"))
        s.close()

    def test_delete_and_undo(self):
        c = self.core
        self.assertFalse(c.delete_list(1))                  # 하나는 남긴다
        c.add_list("회의", "Ctrl+Alt+2", True)
        self.pump()
        c.remove(7)
        self.assertTrue(c.delete_list(2))                   # 쓰던 것: 옆의 목록으로 바뀐 뒤에 지운다
        self.pump()
        self.assertEqual((self.names(), self.cfg["list_now"], self.here()), (["기본"], 1, ["메모", "영역 1"]))
        self.assertEqual(c.undo_text(), "목록 ‘회의’ 삭제")
        self.assertTrue(c.undo())
        self.pump()
        self.assertEqual((self.names(), self.cfg["list_now"], c.hotkey_value("list:2")), (["기본", "회의"], 1, "Ctrl+Alt+2"))
        c.switch_list(2)
        self.pump()
        self.assertEqual(self.here(), ["영역 1"])

    def test_undo_does_not_reach_into_another_list(self):
        c = self.core
        c.remove(7)
        self.assertTrue(c.can_undo())
        c.add_list("회의")
        self.pump()
        self.assertFalse(c.can_undo())

    def test_dialogs(self):
        asked = []
        for yes in (False, True):
            with mock.patch.object(gui, "ask", lambda *a, **k: asked.append(a[2:4]) or (yes, False)):
                if yes:
                    self.core.add_list("회의", "", True)
                    self.pump()
                self.win.delete_list(1)
                self.pump()
        self.assertEqual((self.names(), asked[-1]), (["회의"], ("‘기본’ 목록을 삭제할까요?", "이 목록에 있는 2개도 함께 지워져요.")))

        def fill(d):
            self.assertTrue(d.copy.isChecked())             # 처음 값대로 누르면 아무것도 드러나지 않는다
            d.name.setText("")
            self.assertFalse(d.ok.isEnabled())
            d.name.setText("새것")
            d.done(1)
            return True
        with mock.patch.object(lists, "run", fill):
            lists.ListDialog.add(self.core, self.win)
        self.pump()
        self.assertEqual((self.names(), self.here()), (["회의", "새것"], ["메모", "영역 1"]))

    def test_menus(self):
        tray = gui.Tray(self.core, self.win)
        tray.rebuild()
        acts = lambda: {a.text().split("\t")[0]: a for a in tray.menu.actions()}         # noqa: E731
        self.assertNotIn("기본", acts())                    # 하나뿐이면 고를 것이 없다
        self.core.add_list("회의", "Ctrl+Alt+2")
        self.pump()
        tray.rebuild()
        self.assertEqual((acts()["기본"].isChecked(), acts()["회의"].isChecked()), (False, True))
        tray.refresh()
        self.assertEqual(tray.tray.toolTip(), "창가리기 - [회의] 꺼짐")
        acts()["기본"].trigger()
        self.pump()
        self.assertEqual(self.cfg["list_now"], 1)
        self.assertEqual([a.isEnabled() for a in self.win.tabs.menu_for(1).actions()], [True] * 3)


class FileTest(Case):
    def test_reset(self):
        c = self.core
        c.add_list("회의", "", True)
        self.pump()
        for wipe in (False, True):
            with mock.patch.object(gui, "ask", lambda p, t, q, i, y, also, *a, **k: (True, [wipe and "목록" in x[0] for x in also])), \
                    mock.patch.object(gui, "SHELL_SWITCHES", ()):
                self.assertTrue(c.reset_settings())
            self.pump()
            self.assertEqual((self.names(), self.cfg["list_now"], self.eng.list_id, self.here()), (["기본"], 1, 1, []) if wipe else (["기본", "회의"], 2, 2, []))
            self.assertTrue(c.undo())
            self.pump()
            self.assertEqual((self.names(), self.cfg["list_now"], self.eng.list_id, self.here()), (["기본", "회의"], 2, 2, ["메모", "영역 1"]))

    def test_old_presets_become_lists(self):
        """예전 프리셋에 담긴 가릴 대상은 같은 이름의 목록이 되고, 프리셋에는 설정만 남는다."""
        with tempfile.TemporaryDirectory() as d:
            old = {"strength": 3, "preset_set": 1, "presets": {
                "회의": {"strength": 5, "targets": [{"kind": "panel", "rect": [5, 6, 70, 80], "label": "표", "enabled": True}, {"kind": "window", "exe": "a.exe", "title": "가"}]},
                "기본": {"panels": [{"rect": [1, 2, 30, 40]}]}, "설정만": {"strength": 9}}}
            path = os.path.join(d, "settings.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(old, f)
            with mock.patch.object(config, "CFG_PATH", path):
                new = config.load()
        self.assertEqual([p["name"] for p in new["lists"]], ["기본", "회의", "기본 (2)"])
        self.assertEqual((new["presets"], new["list_now"]), ({"회의": {"strength": 5}, "설정만": {"strength": 9}}, 1))
        self.cfg["lists"] = new["lists"]
        with mock.patch.multiple(gui.eng, list_windows=lambda: [(8, "")], window_exe=lambda h: ("", "a.exe")), mock.patch.object(self.eng, "title_of", lambda h: "가", create=True):
            self.eng.rows.pop(7)
            self.core.switch_list(2)
            self.pump()
        self.assertEqual(sorted(self.eng.rows)[-1:], [8])
        self.assertIn("표", self.here())
        self.assertNotIn("targets", self.cfg["lists"][1])

    def test_bad_values(self):
        for bad in ([], [5, {}], [{"id": 0}], "x"):
            self.assertEqual(config.fit_all({"lists": bad}), {})
        got = config.fit("lists", [{"id": 2, "name": " ", "hotkey": 3, "windows": [1, {}], "panels": "x"}, {"id": 2}, {"id": 5, "name": "가" * 99}])
        self.assertEqual([(p["id"], len(p["name"]), p["hotkey"]) for p in got], [(2, 4, ""), (5, config.LIST_NAME_MAX, "")])
        self.assertEqual(got[0]["windows"], [])


if __name__ == "__main__":
    unittest.main()
