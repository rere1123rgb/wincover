# -*- coding: utf-8 -*-
"""프리셋: 처음부터 들어 있는 것도 고치고 지울 수 있고, 관리 창에 담긴 것이 보인다."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication                          # noqa: E402

from wincover import config, gui, settings_window                  # noqa: E402
from test_undo import FakeEngine, panel, window                     # noqa: E402

app = QApplication.instance() or QApplication([])
NAMES = list(config.START_PRESETS)


class FileTest(unittest.TestCase):
    def load(self, raw):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "settings.json")
        if raw is not None:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False)
        with mock.patch.object(config, "CFG_PATH", path):
            return config.load()

    def test_added_once(self):
        self.assertEqual(self.load(None)["presets"], config.START_PRESETS)
        self.assertEqual(list(self.load({"strength": 3, "presets": {}})["presets"]), NAMES)         # 예전 판의 설정
        cfg = self.load({"presets": {"내 것": {"strength": 3}, NAMES[1]: {"strength": 9}}})
        self.assertEqual(list(cfg["presets"]), [NAMES[0]] + NAMES[2:] + ["내 것", NAMES[1]])
        self.assertEqual(cfg["presets"][NAMES[1]], {"strength": 9})                                  # 같은 이름이면 쓰던 것이 남는다
        self.assertEqual(self.load(dict(cfg, presets={}))["presets"], {})                           # 지운 것은 다시 생기지 않는다

    def test_contents_are_valid(self):
        keys = {k for p in config.START_PRESETS.values() for k in p}
        self.assertLessEqual(keys, set(config.PRESET_KEYS) | {"capture_only_all"})
        for n, p in config.START_PRESETS.items():
            self.assertEqual(config._preset_ok(p), p, n)
            for k in config._situation():
                self.assertIn(k, p, n)


class CoreCase(unittest.TestCase):
    def setUp(self):
        self.asked, self.yes = [], (True, False)
        for p in (mock.patch.object(config, "save"),
                  mock.patch.object(gui, "ask", self.ask), mock.patch.object(settings_window, "ask", self.ask),
                  mock.patch.object(gui, "tell", lambda *a, **k: self.asked.append(a[1:])),
                  mock.patch.object(gui, "confirm_capture_only", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.cfg, self.eng = copy.deepcopy(config.DEFAULTS), FakeEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.said = []
        self.core.removed.connect(self.said.append)

    def ask(self, *a, **k):
        self.asked.append((a[1:], k))
        return self.yes


class CoreTest(CoreCase):
    def test_situations_do_not_mix(self):
        """어떤 차례로 적용해도 그 프리셋만 적용한 것과 같다."""
        alone = {}
        for n in NAMES:
            self.cfg.update(copy.deepcopy(config.DEFAULTS))
            self.core.apply_preset(n)
            self.assertEqual(self.core.preset_diff(n), [], n)
            alone[n] = {k: self.cfg[k] for k in config._situation()}
        for a in NAMES:
            for b in NAMES:
                self.core.apply_preset(a)
                self.core.apply_preset(b)
                self.assertEqual({k: self.cfg[k] for k in alone[b]}, alone[b], (a, b))

    def test_targets_are_left_alone(self):
        self.eng.rows = {-1: panel(-1, "영역 1", (1, 2, 30, 40)), -2: panel(-2, "영역 2", (1, 2, 30, 40), {"cover_mode": "solid"})}
        with mock.patch.object(gui, "TargetApplyDialog") as dlg:
            self.assertTrue(self.core.apply_preset_confirm(NAMES[1]))
        self.assertEqual([r["id"] for r in dlg.call_args[0][1]], [-2])          # 따로 정한 효과를 쓰는 것만 묻는다
        self.assertEqual(sorted(self.eng.rows), [-2, -1])
        self.assertTrue(self.core.undo())
        self.assertEqual(self.cfg["cover_mode"], config.DEFAULTS["cover_mode"])

    def test_delete_rename_and_bring_back(self):
        c = self.core
        self.assertEqual(c.lost_presets(), {})
        self.assertTrue(c.rename_preset(NAMES[0], "방송"))
        self.assertEqual((c.preset_names()[0], c.lost_presets()), ("방송", {}))    # 이름만 바꾼 것은 없어진 것이 아니다
        c.delete_preset("방송")
        self.cfg["strength"] = 7
        c.save_preset(NAMES[3])
        self.assertEqual(list(c.lost_presets()), [NAMES[0], NAMES[3]])
        c.restore_presets()
        self.assertEqual(c.preset_names(), NAMES[1:] + [NAMES[0], NAMES[3] + " (2)"])
        self.assertEqual((self.cfg["presets"][NAMES[3]]["strength"], c.lost_presets()), (7, {}))
        self.assertTrue(c.undo())
        self.assertEqual(c.preset_names(), NAMES[1:])
        self.assertTrue(c.undo())                                               # 덮어쓰기도 되돌린다
        self.assertEqual(self.cfg["presets"][NAMES[3]], config.START_PRESETS[NAMES[3]])

    def test_with_and_without_targets(self):
        c = self.core
        self.eng.rows = {-1: panel(-1, "영역 1", (1, 2, 30, 40))}
        c.save_preset("같이")
        c.save_preset("설정만", False)
        self.assertEqual(("targets" in self.cfg["presets"]["같이"], "targets" in self.cfg["presets"]["설정만"]), (True, False))
        self.eng.rows = {}
        self.assertEqual((c.preset_diff("같이"), c.preset_diff("설정만")), (["가릴 대상: 0개 → 1개"], []))
        self.assertEqual(c.preset_diff("같이", back=True), ["가릴 대상: 1개 → 0개"])

    def test_covered_windows_stay_covered(self):
        """제목을 지워 두어 창 목록에 안 나오거나 제목이 달라졌어도, 지금 가리고 있는 창을 다른 창보다 먼저 찾는다."""
        titles = {7: "급여 명세서", 8: "날씨", 9: "급여 명세서 - 복사본"}
        self.eng.rows = {7: window(7, "급여")}
        self.eng.title_of = titles.get
        with mock.patch.object(gui.eng, "window_exe", lambda h: ("", "a.exe")), \
                mock.patch.object(gui.eng, "window_text", lambda h: " " if h == 7 else titles[h]), \
                mock.patch.object(gui.eng, "list_windows", lambda: [(8, ""), (9, "")]), \
                mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed")):
            self.core.save_preset("내 것")
            t, = self.cfg["presets"]["내 것"]["targets"]
            self.assertEqual(t["title"], "급여 명세서")
            for title, was in (("급여 명세서", {}), ("", {}), ("없는 제목", {}), ("급여", {7: ""})):
                t["title"] = title
                titles.update(was)
                self.eng.steps.clear()
                self.core.apply_preset("내 것")
                kept = [("in", i) for i, r in self.eng.rows.items() if r.get("closed")]             # 담긴 창은 닫힌 창으로 남는다
                self.assertEqual(self.eng.steps, [("in", 9), ("out", 7)] if was else [("change", 7)] + kept, title)
                self.assertEqual(len(kept), title == "없는 제목")
                self.eng.rows = {i: r for i, r in self.eng.rows.items() if not r.get("closed")}
            self.eng.rows, titles[7] = {7: window(7, "급여")}, "급여 명세서"
            found, lost = self.core._match_windows([dict(t, title="날씨"), dict(t, title="급여 명세서 - 복사본"), dict(t), dict(t)])
        self.assertEqual((sorted(found), len(lost), found[8]["title"], found[9]["title"]), ([7, 8, 9], 1, "날씨", "급여 명세서 - 복사본"))

    def matched(self, exe, wanted, opened, mine=(), many=False, saw=()):
        """opened = 떠 있는 창들의 제목, mine = 그 가운데 가리는 중인 것의 번호, saw = 그 창들이 전에 보이던 제목. (가린 제목들, 닫힌 채 남긴 제목들)"""
        salt = self.cfg["salt"] = "00" * 16
        self.eng.rows = {}
        for i in mine:
            tr = gui.recall.Trace(salt, path=exe)
            for x in (*saw, opened[i - 1]):
                tr.see(x)
            self.eng.rows[i] = dict(window(i, opened[i - 1]), trace=tr.state())
        self.eng.title_of = lambda h: opened[h - 1]
        with mock.patch.multiple(gui.eng, window_exe=lambda h: ("", exe), list_windows=lambda: [(i + 1, "") for i in range(len(opened))]):
            found, kept = self.core._match_windows([dict({"kind": "window", "exe": exe, "title": t}, **({"many": True} if many else {})) for t in wanted])
        self.assertTrue(all(t["stand"] in found for t in kept if "stand" in t))
        return sorted(opened[h - 1] for h in found), sorted(t["title"] for t in kept)

    def test_title_not_found(self):
        """제목이 달라진 창과 다른 창을 가린다."""
        for exe, opened, kw, want in (
                ("excel.exe", ["날씨.xlsx - Excel"], {}, ([], ["급여"])),                             # 문서마다 창이 따로다
                ("chrome.exe", ["뉴스 - Chrome"], {}, (["뉴스 - Chrome"], [])),                       # 하나뿐인 브라우저 창은 그 창으로 본다
                ("chrome.exe", ["뉴스 - Chrome", "지도 - Chrome"], {}, ([], ["급여"])),               # 어느 것인지 모른다
                ("chrome.exe", ["뉴스 - Chrome", "지도 - Chrome"], {"mine": (2,)}, (["지도 - Chrome"], [])),
                ("a.exe", ["날씨"], {}, (["날씨"], ["급여"])),                                       # 모르는 프로그램: 가리고, 담긴 창도 남긴다
                ("a.exe", ["날씨"], {"many": True}, (["날씨"], [])),
                ("a.exe", ["날씨"], {"mine": (1,), "saw": ("가", "나", "다", "라")}, (["날씨"], [])),
                ("excel.exe", ["날씨.xlsx - Excel"], {"mine": (1,), "saw": ("급여",)}, (["날씨.xlsx - Excel"], [])),     # 가리는 동안 제목이 바뀌었다
                ("a.exe", ["급여 (2)", "급여"], {}, (["급여"], []))):
            self.assertEqual(self.matched(exe, ["급여"], opened, **kw), want, (exe, opened, kw))
        self.assertEqual(self.matched("chrome.exe", ["급여", "메일"], ["뉴스 - Chrome", "지도 - Chrome"]), (["뉴스 - Chrome", "지도 - Chrome"], []))
        self.assertEqual(self.matched("chrome.exe", ["급여", "메일"], ["뉴스 - Chrome"]), (["뉴스 - Chrome"], ["메일"]))
        self.assertEqual(self.matched("kakaotalk.exe", ["민수"], ["김민수", "(2) 민수"]), (["(2) 민수"], []))      # 이름이 들어 있을 뿐인 다른 대화
        self.assertEqual(self.matched("kakaotalk.exe", ["민수"], ["김민수"]), ([], ["민수"]))

    def test_applied_with_another_window_in_its_place(self):
        """담긴 창 대신 다른 창을 가렸어도 그 프리셋을 적용한 상태다. 그 창을 따로 고치면 아니다."""
        self.cfg["salt"], opened = "00" * 16, ["가.txt - 메모장"]
        self.eng.title_of = lambda h: opened[0]
        self.eng.rows = {7: window(7, "메모장")}
        with mock.patch.multiple(gui.eng, window_exe=lambda h: ("", "notepad.exe"), list_windows=lambda: [(7, "")], window_open=lambda t: not t.get("closed")):
            self.core.save_preset("내 것")
            opened[0] = "나.txt - 메모장"
            for _ in range(2):
                self.core.apply_preset("내 것")
                self.assertEqual(sorted(bool(r.get("closed")) for r in self.eng.rows.values()), [False, True])
                self.assertEqual(self.core.preset_diff("내 것"), [])
            self.eng.rows[7]["style"] = {"cover_mode": "solid"}
            self.assertEqual(self.core.preset_diff("내 것"), ["가릴 대상: 2개 → 1개"])

    def test_windows_that_change_their_title(self):
        """제목이 자주 바뀌던 창은 그렇다고 적어 둔다. 그것 때문에 프리셋이 달라진 것으로 보이지는 않는다."""
        self.cfg["salt"] = "00" * 16
        tr = gui.recall.Trace(self.cfg["salt"], path="a.exe")
        self.eng.title_of = lambda _h: "마"
        for x in "가나다라마":
            self.eng.rows = {7: dict(window(7, "창"), trace=tr.state())}
            tr.see(x)
        with mock.patch.multiple(gui.eng, window_exe=lambda h: ("", "a.exe"), list_windows=lambda: []):
            self.core.save_preset("전")
            self.eng.rows[7]["trace"] = tr.state()
            self.core.save_preset("뒤")
            self.assertEqual([self.cfg["presets"][n]["targets"][0].get("many") for n in ("전", "뒤")], [None, True])
            self.assertEqual((self.core.preset_diff("전"), self.core.preset_diff("뒤")), ([], []))

    def test_same_regions_are_not_made_again(self):
        self.eng.rows = {-1: panel(-1, "영역 1", (1, 2, 30, 40)), -2: panel(-2, "표", (1, 2, 30, 40)), -3: panel(-3, "영역 3", (9, 9, 90, 90))}
        self.core.save_preset("내 것")
        self.eng.rows[-3]["rect"] = (8, 8, 90, 90)
        self.eng.steps.clear()
        self.core.apply_preset("내 것")
        self.assertEqual(self.eng.steps, [("change", -1), ("change", -2), ("in", -4), ("out", -3)])
        self.assertEqual(sorted((r["label"], tuple(r["rect"])) for r in self.eng.rows.values()),
                         [("영역 1", (1, 2, 30, 40)), ("영역 3", (9, 9, 90, 90)), ("표", (1, 2, 30, 40))])

    def test_rule_in_a_preset_without_targets(self):
        """프리셋의 '항상 가릴' 프로그램이면 꺼 두었던 창도 켠다. 되돌리면 다시 꺼진다."""
        self.cfg["presets"]["은행"] = {"auto_apps": ["bank.exe"]}
        self.eng.rows = {7: window(7, "통장", enabled=False), 8: window(8, "메모장", enabled=False)}
        on = lambda: [r["enabled"] for r in self.eng.rows.values()]                                 # noqa: E731
        with mock.patch.object(gui.eng, "window_exe", lambda h: ("", "bank.exe" if h == 7 else "notepad.exe")), \
                mock.patch.object(gui.eng, "window_text", lambda h: ""), mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed")):
            self.assertTrue(self.core.apply_preset_confirm("은행"))
            self.assertEqual(on(), [True, False])
            self.assertTrue(self.core.undo())
        self.assertEqual((on(), self.cfg["auto_apps"]), ([False, False], []))

    def test_on_only_because_of_a_meeting(self):
        self.eng.rows = {-1: dict(panel(-1, "영역 1", (1, 2, 30, 40)), by_share=True), -2: panel(-2, "영역 2", (1, 2, 30, 40))}
        self.core.save_preset("내 것")
        self.assertEqual([t["enabled"] for t in self.cfg["presets"]["내 것"]["targets"]], [False, True])

    def test_defaults_are_not_changed_by_use(self):
        before = copy.deepcopy(config.START_PRESETS)
        self.core.apply_preset(NAMES[2])
        self.cfg["presets"][NAMES[2]]["strength"] = 1
        self.core.delete_preset(NAMES[0])
        self.assertEqual(config.START_PRESETS, before)
        self.assertEqual(config.DEFAULTS["presets"], before)


class WindowTest(CoreCase):
    def setUp(self):
        super().setUp()
        self.win = gui.MainWindow(self.core)
        self.addCleanup(self.win.close)
        self.win.open_presets()
        self.dlg = self.win._preset_dlg
        self.addCleanup(self.dlg.close)

    def texts(self):
        g = self.dlg.view.widget().layout()
        return {g.itemAtPosition(i, 0).widget().text(): g.itemAtPosition(i, 1).widget().text()
                for i in range(g.rowCount()) if g.itemAtPosition(i, 0)}

    def test_contents(self):
        self.assertEqual([self.dlg.lst.item(i).text() for i in range(self.dlg.lst.count())], NAMES)
        t = self.texts()
        self.assertEqual((t["가림 효과"], t["가릴 화면"], t["방송·회의 중 자동 가리기"], t["작업 표시줄 제목"], t["가릴 대상"]),
                         ("단색", "공유 화면만", "켬", "지우기", "바꾸지 않아요"))
        self.assertNotIn("강도", t)
        self.dlg.lst.setCurrentRow(1)
        t = self.texts()
        self.assertEqual((t["강도"], t["밝기"], t["자리 비움 시 가리기"]), ("60", "70", "3분"))
        self.dlg.lst.setCurrentRow(2)
        t = self.texts()
        self.assertEqual((t["위장 화면"], t["사용 중에는 보기"], t["바꿀 제목"]), ("엑셀", "켬", "매출 현황.xlsx - Excel"))

    def test_overwrite(self):
        self.cfg["strength"] = 81
        self.dlg.lst.setCurrentRow(3)
        self.dlg.btn_over.click()
        (title, text, info, yes, check), k = self.asked[-1]
        self.assertEqual((yes, check, k["checked"]), ("덮어쓰기", "", False))
        self.assertIn("강도: 55 → 81", info)
        self.assertEqual((self.cfg["presets"][NAMES[3]]["strength"], self.dlg.current()), (81, NAMES[3]))
        self.assertIn("덮어썼어요", self.said[-1])
        self.assertFalse(self.dlg.btn_back.isHidden())
        self.core.undo()
        self.assertTrue(self.dlg.btn_back.isHidden())
        said = []
        self.core.toast.connect(said.append)
        self.cfg["strength"] = self.cfg["presets"][NAMES[3]]["strength"]
        self.core.save_preset(NAMES[3], False)
        self.core.undo_stack.clear()
        self.said.clear()
        self.dlg.btn_over.click()                       # 달라진 것이 없으면 [되돌리기]도 없다
        self.assertEqual((self.said, len(said), self.core.can_undo()), ([], 1, False))

    def test_empty(self):
        for n in NAMES:
            self.dlg.lst.setCurrentRow(0)
            self.dlg.btn_del.click()
        self.assertEqual(self.cfg["presets"], {})
        self.assertIn("없어요", self.dlg.title.text())
        self.assertTrue(self.dlg.btn_apply.isHidden() and not self.dlg.btn_back.isHidden())
        self.dlg.btn_back.click()
        self.assertEqual(self.cfg["presets"], config.START_PRESETS)

    def test_menus(self):
        self.core.apply_preset(NAMES[1])
        self.win._fill_preset_menu()
        acts = {a.text(): a.isChecked() for a in self.win.preset_menu.actions() if a.text()}
        self.assertEqual({n: acts[n] for n in NAMES}, {n: n == NAMES[1] for n in NAMES})
        self.assertIn("프리셋 관리…", acts)
        self.cfg["presets"] = {}
        self.win._fill_preset_menu()
        self.assertEqual([a.text() for a in self.win.preset_menu.actions() if a.text()],
                         ["지금 설정을 프리셋으로 저장…", "프리셋 관리…"])

    def test_save_asks_about_targets(self):
        got = []

        def ask_text(parent, title, name, text="", yes="", check=None):
            got.append(check)
            if check is not None:
                check.setChecked(len(got) == 2)
            return "새것 %d" % len(got)
        with mock.patch.object(gui, "ask_text", ask_text):
            self.win.save_preset()
            self.assertIsNone(got[0])                       # 가리고 있는 것이 없으면 묻지 않는다
            self.eng.rows = {-1: panel(-1, "영역 1", (1, 2, 30, 40))}
            self.win.save_preset()
            self.win.save_preset()
        self.assertEqual(["targets" in self.cfg["presets"]["새것 %d" % i] for i in (1, 2, 3)], [False, True, False])


if __name__ == "__main__":
    unittest.main()
