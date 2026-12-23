# -*- coding: utf-8 -*-
import itertools
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402
from wincover import config, gui  # noqa: E402


class FakeEngine:
    state = None                    # covers_state() 가 돌려줄 것

    def __init__(self):
        self.rows = {}
        self.posts = []
        self.on_change = lambda: None
        self.on_event = None
        self.on_hotkey = lambda *_: None

    def post(self, *a):
        self.posts.append(a)
        if a[0] == "remove":
            self.rows.pop(a[1], None)
        elif a[0] == "set_up":
            self.rows[a[1]].update({k: a[2][k] for k in ("label", "enabled", "style", "locked", "fixed") if k in a[2]})
        elif a[0] == "restore":
            r, win = a[1], a[1]["kind"] == "window"
            i = r["id"] if win else next(i for i in itertools.count(-1, -1) if i not in self.rows)     # 진짜처럼 빈 번호를 다시 쓴다
            self.rows[i] = dict(id=i, kind="window" if win else "panel", label=r.get("label") or "이름 없음",
                                enabled=r.get("enabled", True), capture_ok=True, locked=bool(r.get("locked")), fixed=bool(r.get("fixed")),
                                rect=tuple(r["rect"]) if r.get("rect") else None, style=r.get("style"), special=None, capture_only=False,
                                full_monitor=gui.is_monitor(r), monitor_id=r.get("monitor_id", ""), monitor_dev=r.get("monitor_dev"))

    def snapshot_ex(self):
        return [dict(r) for r in self.rows.values()]

    def snapshot(self):
        return [(r["id"], r["label"], r["enabled"]) for r in self.rows.values()]

    def covers_state(self):
        return self.state

    def any_on(self):
        return True


def panel(i, label, rect, style=None, enabled=True):
    return dict(id=i, kind="panel", label=label, enabled=enabled, capture_ok=True, locked=False,
                rect=rect, style=style, special=None, capture_only=False)


def window(i, label, **kw):
    return dict(dict(id=i, kind="window", label=label, enabled=True, capture_ok=True, locked=True, rect=None,
                     style=None, special=None, capture_only=False), **kw)


class UndoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.eng = FakeEngine()
        self.eng.rows[1] = panel(1, "영역 1", (10, 20, 300, 200), {"mode": "solid"}, False)
        cfg = dict(config.DEFAULTS)
        cfg["presets"] = {}
        with mock.patch.object(config, "save"):
            self.core = gui.Core(cfg, self.eng, updater=mock.Mock())
        self.asked = []
        self.core._ask_remove = lambda t, p: (self.asked.append(t["label"]) or True)

    def test_delete_and_undo(self):
        self.core.request_remove(1)
        self.assertEqual(self.asked, ["영역 1"])
        self.assertIn(("remove", 1), self.eng.posts)
        self.assertEqual(self.core.undo_text(), "‘영역 1’ 삭제")
        self.assertTrue(self.core.undo())
        r, = self.eng.rows.values()
        self.assertEqual((r["rect"], r["locked"], r["label"], r["style"], r["enabled"]),
                         ((10, 20, 300, 200), False, "영역 1", {"mode": "solid"}, False))
        self.assertFalse(self.core.can_undo())

    def test_cancel(self):
        self.core._ask_remove = lambda t, p: False
        self.assertFalse(self.core.request_remove(1))
        self.assertNotIn(("remove", 1), self.eng.posts)
        self.assertFalse(self.core.can_undo())

    def test_no_confirm_flag(self):
        self.core.cfg["confirm_remove"] = False
        self.core.request_remove(1)
        self.assertEqual(self.asked, [])
        self.assertIn(("remove", 1), self.eng.posts)

    def test_remove_request_event(self):
        self.core._on_event("remove_request", 1)
        self.assertEqual(self.asked, ["영역 1"])
        self.assertIn(("remove", 1), self.eng.posts)

    def test_closed_window(self):
        row = dict(id=555, kind="window", label="메모장.exe", enabled=True, capture_ok=True, locked=False,
                   rect=None, style=None, special=None, capture_only=False)
        self.eng.rows[555] = row
        self.core.request_remove(555)
        msgs = []
        self.core.toast.connect(msgs.append)
        with mock.patch.object(gui.Core, "_window_alive", staticmethod(lambda h: False)):
            self.assertFalse(self.core.undo())
        self.assertEqual(msgs, ["그 창이 닫혀서 되돌릴 수 없어요"])
        for who, back in ((None, True), ([4, 5, "Notepad"], True), ([4, 6, "Notepad"], False)):    # 닫힌 창의 번호를 다른 창이 다시 썼으면
            self.eng.rows = {555: dict(row, who=who)}
            self.core.request_remove(555)
            with mock.patch.object(gui.Core, "_window_alive", staticmethod(lambda h: True)), \
                    mock.patch.object(gui.eng, "window_who", lambda h: [4, 5, "Notepad"]):
                self.assertEqual(self.core.undo(), back)
            self.assertEqual(555 in self.eng.rows, back)

    def test_stack_max(self):
        for i in range(30):
            self.eng.rows[1000 + i] = panel(1000 + i, "p%d" % i, (0, 0, 9, 9))
            self.core.remove(1000 + i)
        self.assertEqual(len(self.core.undo_stack), gui.UNDO_MAX)

    def test_preset_undo(self):
        self.core.cfg["presets"]["A"] = {"strength": 77,
                                         "targets": [{"kind": "panel", "rect": [1, 2, 3, 4], "locked": False,
                                                      "label": "새 판", "style": None, "enabled": True}]}
        self.core.cfg["strength"] = 40
        with mock.patch.object(gui.QMessageBox, "exec", lambda self_: None), \
                mock.patch.object(gui.QMessageBox, "clickedButton", lambda self_: self_.buttons()[0]), \
                mock.patch.object(gui.QMessageBox, "information"), \
                mock.patch.object(config, "save"):
            self.assertTrue(self.core.apply_preset_confirm("A", None))
            self.assertEqual(self.core.cfg["strength"], 77)
            self.assertEqual([r["label"] for r in self.eng.rows.values()], ["새 판"])
            self.assertEqual(self.core.undo_text(), "프리셋 ‘A’ 적용")
            self.assertTrue(self.core.undo())
        self.assertEqual(self.core.cfg["strength"], 40)
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 1"])

    def test_preset_undo_puts_regions_back_in_place(self):
        """프리셋의 영역이 지운 영역의 번호를 다시 써도 원래 자리로 돌아온다."""
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200))}
        self.core.cfg["presets"]["A"] = {"targets": [{"kind": "panel", "rect": [1, 2, 3, 4], "label": "영역 1", "enabled": True}]}
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)), mock.patch.object(config, "save"):
            self.assertTrue(self.core.apply_preset_confirm("A", None))
            self.assertEqual([(i, r["rect"]) for i, r in self.eng.rows.items()], [(-1, (1, 2, 3, 4))])
            self.assertTrue(self.core.undo())
        self.assertEqual([r["rect"] for r in self.eng.rows.values()], [(10, 20, 300, 200)])

    def test_undo_changes_what_stays(self):
        """남아 있는 대상은 뺐다 넣지 않고 설정만 되돌린다."""
        before = dict(window(7, "메모장"), style={"color": "#ff0000"}, enabled=False)
        self.eng.rows = {7: dict(before), -1: panel(-1, "영역 1", (10, 20, 300, 200))}
        rows = self.core._own_targets()
        self.eng.rows[7].update(style=None, enabled=True)
        self.eng.posts.clear()
        self.assertEqual(self.core._restore_targets(rows), 0)
        self.assertEqual([p[:2] for p in self.eng.posts], [("set_up", 7)])
        self.assertEqual(self.eng.rows[7], before)

    def test_preset_remembers_whole_monitors(self):
        mon = dict(panel(-2, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True, monitor_id="M2", monitor_dev="D2")
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200)), -2: dict(mon)}
        with mock.patch.object(config, "save"):
            self.core.save_preset("발표")
            self.assertIn("영역 1개 · 모니터 전체 1개", gui.preset_summary(self.core.cfg["presets"]["발표"]))
            self.assertEqual(self.core.preset_diff("발표"), [])
            self.eng.rows[-2].update(monitor_dev="D1", rect=(0, 0, 1280, 720), label="모니터 1")   # 번호나 해상도가 바뀌어도 같은 모니터
            self.assertEqual(self.core.preset_diff("발표"), [])
            self.core.remove(-2)
            self.assertEqual(self.core.preset_diff("발표"), ["가릴 대상: 1개 → 2개"])
            self.core.apply_preset("발표")
        self.assertEqual([r["monitor_id"] for r in self.eng.rows.values() if r["full_monitor"]], ["M2"])

    def test_old_preset_leaves_monitors_alone(self):
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200)),
                         -2: dict(panel(-2, "모니터 2", (0, 0, 1920, 1080)), full_monitor=True, monitor_id="M2")}
        self.core.cfg["presets"]["옛것"] = {"panels": [{"rect": [1, 2, 3, 4], "locked": True, "label": "영역 3"}]}
        with mock.patch.object(config, "save"):
            self.assertEqual(self.core.preset_diff("옛것"), ["영역: 1개 → 1개"])
            self.core.apply_preset("옛것")
        self.assertEqual(sorted(r["label"] for r in self.eng.rows.values()), ["모니터 2", "영역 3"])

    def test_preset_delete_undo(self):
        said = []
        self.core.removed.connect(said.append)
        for n in ("가", "나", "다"):
            self.core.cfg["presets"][n] = {"strength": len(self.core.cfg["presets"])}
        before = list(self.core.cfg["presets"].items())
        self.core.delete_preset("나")
        self.assertEqual((list(self.core.cfg["presets"]), said), (["가", "다"], ["프리셋 ‘나’를 삭제했어요"]))
        self.assertTrue(self.core.undo())
        self.assertEqual(list(self.core.cfg["presets"].items()), before)        # 내용도 자리도 그대로
        self.core.delete_preset("나")
        self.core.cfg["presets"]["나"] = {"strength": 99}                         # 그 사이 같은 이름으로 다른 것을 저장했으면
        self.assertTrue(self.core.undo())
        self.assertEqual(self.core.cfg["presets"]["나"], {"strength": 99})
        self.assertEqual(self.core.cfg["presets"]["나 (2)"], {"strength": 1})      # 둘 다 남긴다

    def test_whole_monitor_undo(self):
        self.eng.rows = {5: dict(panel(5, "왼쪽 화면", (0, 0, 1920, 1080), {"cover_mode": "solid"}), full_monitor=True,
                                 named=True, monitor_id="M", monitor_dev="D")}
        self.core.remove(5)
        self.assertTrue(self.core.undo())
        r, = self.eng.rows.values()
        self.assertEqual((r["label"], r["style"], r["full_monitor"], r["monitor_id"]),
                         ("왼쪽 화면", {"cover_mode": "solid"}, True, "M"))

    def test_preset_says_undo(self):
        """프리셋을 적용하면 알림에 [되돌리기]가 함께 나온다."""
        said = []
        self.core.removed.connect(said.append)
        self.core.cfg["presets"]["회의"] = {"strength": 12}
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)):
            self.assertTrue(self.core.apply_preset_confirm("회의", None))
        self.assertEqual(said, ["‘회의’를 적용했어요"])

    def test_main_window(self):
        win = gui.MainWindow(self.core)
        self.assertFalse(win.btn_undo.isEnabled())
        win.show()
        self.core.request_remove(1)
        self.assertTrue(win.btn_undo.isEnabled())
        self.assertIn("되돌리기: ‘영역 1’ 삭제", win.btn_undo.toolTip())
        self.assertFalse(win.toast.isHidden())
        self.assertIn("삭제했어요", win.toast.text.text())
        win.btn_undo.click()
        self.assertFalse(self.core.can_undo())
        win.close()


if __name__ == "__main__":
    unittest.main()
