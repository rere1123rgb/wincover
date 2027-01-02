# -*- coding: utf-8 -*-
import itertools
import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication  # noqa: E402
from wincover import config, engine as eng, gui  # noqa: E402

UIDS = itertools.count(1000)        # 가림막을 알아보는 번호


class FakeEngine:
    """창을 만들지 않는 엔진. 목록을 통째로 바꾸고 되돌리는 셈은 진짜 엔진의 것이다."""
    state = None                    # covers_state() 가 돌려줄 것
    panic = vanished = busy = False # busy = 명령을 쌓아 두기만 한다(catch_up 까지)
    mouse_ok = None
    _swap, _note, _revert, _let_go = (getattr(eng.Engine, k) for k in ("_swap", "_note", "_revert", "_let_go"))
    _scan_share_apps = _scan_auto_apps = sync_all = lambda self: None
    list_hotkeys = {}
    closed = {}                     # 닫힌 창도 rows 에 함께 둔다

    def __init__(self):
        self.rows = {}
        self.posts, self.steps, self.waiting = [], [], []
        self.on_change = lambda: None
        self.on_event = None
        self.on_hotkey = lambda *_: None

    def catch_up(self):
        self.busy = False
        while self.waiting:
            self.do(*self.waiting.pop(0))

    def post(self, *a):
        self.posts.append(a)
        self.waiting.append(a) if self.busy else self.do(*a)

    def do(self, *a):
        if a[0] == "remove":
            self.rows.pop(a[1], None)
        elif a[0] in ("swap", "note", "restore"):
            getattr(self, "_" + a[0])(*a[1:])
        elif a[0] == "undo":
            self._revert(a[1]["before"], a[1]["after"], a[1].get("aim"))
        elif a[0] == "aim":             # 진짜 것은 dev/engine/main/aim.py 가 본다
            old = self.rows.pop(a[1])
            first = eng.window_text(a[2]) or "새 창"
            self.rows[a[2]] = dict(old, id=a[2], first=first, label=old["label"] if old.get("named") else first, closed=False, trace=None, who=None)
        elif a[0] == "set_up":
            self._set_up(self.rows[a[1]], a[2])
        elif a[0] == "in_use":
            self.rows[a[1]]["in_use"] = a[2]
        elif a[0] in ("lock", "own_title", "spot"):
            self.rows[a[1]][{"lock": "locked"}.get(a[0], a[0])] = a[2]
        elif a[0] == "rename":
            self.rows[a[1]].update(label=a[2], named=True)
        elif a[0] == "rect":
            self.rows[a[1]]["rect"] = tuple(a[2])
        elif a[0] == "style":
            self.rows[a[1]]["style"] = a[2]
        elif a[0] == "enable" and a[1] in self.rows:
            self.rows[a[1]]["enabled"] = a[2]

    # ---- 진짜 엔진의 셈이 부르는 것들
    overlays = property(lambda self: self.rows)

    def _own_rows(self):
        return [r for r in self.snapshot_ex() if not r.get("special")]

    def _ruled(self, i):
        return False

    def _forget(self, i):
        pass

    def _find(self, i):
        return self.rows.get(i)

    def keeps(self, t):
        return bool((t.get("trace") or {}).get("marks"))

    def _remove(self, i, notify=True):
        self.steps.append(("out", i))
        self.rows.pop(i, None)

    def _set_up(self, row, how):
        self.steps.append(("change", row["id"]))
        row.update(how)
        if row["label"] is None:        # 사용자가 붙인 이름을 지웠다
            row.update(label=row["first"], named=False)

    def _restore(self, r, at=None):
        win, mon = r["kind"] == "window", gui.is_monitor(r)
        if win and not eng.window_open(r):
            if not self.keeps(r):
                return None
            uid = r.get("uid") or next(UIDS)
            self.steps.append(("in", uid << 40))
            self.rows[uid << 40] = dict(dict(capture_ok=True, enabled=True, locked=True, style=None, special=None, rect=None, was=False), **dict(
                r, id=uid << 40, uid=uid, closed=True, first="", label=r.get("label") or ""))
            return uid << 40
        i = at or next((k for k, t in self.rows.items() if (k == r["id"] if win else mon and gui.is_monitor(t) and eng.same_monitor(
            r["monitor_id"], r["monitor_dev"], t["monitor_id"], t["monitor_dev"]))), None)
        how = dict(label=r.get("label") or (None if win else "이름 없음"), enabled=r.get("enabled", True), locked=bool(r.get("locked")),
                   style=r.get("style"))
        if i is not None:
            self._set_up(self.rows[i], how)
            return i
        i = r.get("id")                 # 쓰던 번호를, 다른 것이 쓰고 있으면 빈 번호를 쓴다
        if not win and (i is None or i in self.rows):
            i = next(i for i in itertools.count(-1, -1) if i not in self.rows)
        self.steps.append(("in", i))
        first = eng.window_text(i) if win else None
        self.rows[i] = dict(how, id=i, uid=r.get("uid") or next(UIDS), kind="window" if win else "panel", capture_ok=True, adjust=False,
                            label=how["label"] or first or "이름 없음", first=first,
                            rect=tuple(r["rect"]) if r.get("rect") else None, special=None, full_monitor=mon, named=r.get("named"),
                            in_use=r.get("in_use"), spot=r.get("spot"), monitor_id=r.get("monitor_id", ""), monitor_dev=r.get("monitor_dev"))
        return i

    def snapshot_ex(self):
        return [dict({"uid": r["id"]}, **r) for r in self.rows.values()]

    def snapshot(self):
        return [(r["id"], r["label"], r["enabled"]) for r in self.rows.values()]

    def covers_state(self):
        return self.state

    def any_on(self):
        own = self._own_rows()
        return any(r["enabled"] for r in [r for r in own if not r.get("closed")] or own)

    def title_of(self, hwnd):
        return gui.eng.window_text(hwnd)


def panel(i, label, rect, style=None, enabled=True, **kw):
    return dict(dict(id=i, uid=next(UIDS), kind="panel", label=label, enabled=enabled, capture_ok=True, locked=False,
                     rect=rect, style=style, special=None), **kw)


def monitor(i, label, mid, dev, **kw):
    return panel(i, label, (0, 0, 1920, 1080), full_monitor=True, monitor_id=mid, monitor_dev=dev, **kw)


def window(i, label, **kw):
    return dict(dict(id=i, uid=next(UIDS), kind="window", label=label, first=label, enabled=True, capture_ok=True, locked=True,
                     rect=None, style=None, special=None), **kw)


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
        self.core.monitors = lambda: [(1, (0, 0, 1920, 1080), True), (2, (-1280, 200, 1280, 1024), False)]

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
                   rect=None, style=None, special=None)
        self.eng.rows[555] = row
        self.core.request_remove(555)
        msgs = []
        self.core.toast.connect(msgs.append)
        self.assertFalse(self.core.undo())
        self.assertEqual(msgs, ["그 창이 닫혀서 되돌릴 수 없어요"])
        for who, back in ((None, True), ([4, 5, "Notepad"], True), ([4, 6, "Notepad"], False)):    # 닫힌 창의 번호를 다른 창이 다시 썼으면
            self.eng.rows = {555: dict(row, who=who)}
            self.core.request_remove(555)
            with mock.patch.object(gui.eng.user32, "IsWindow", lambda h: True), \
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
            self.assertTrue(self.core.choose_preset("A", None))
            self.assertEqual(self.core.cfg["strength"], 77)
            self.assertEqual([r["label"] for r in self.eng.rows.values()], ["새 판"])
            self.assertEqual(self.core.undo_text(), "효과 프리셋 ‘A’ 적용")
            self.assertTrue(self.core.undo())
        self.assertEqual(self.core.cfg["strength"], 40)
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 1"])

    def test_preset_undo_puts_regions_back_in_place(self):
        """프리셋의 영역이 지운 영역의 번호를 다시 써도 원래 자리로 돌아온다."""
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200))}
        self.core.cfg["presets"]["A"] = {"targets": [{"kind": "panel", "rect": [1, 2, 3, 4], "label": "영역 1", "enabled": True}]}
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)), mock.patch.object(config, "save"):
            self.assertTrue(self.core.choose_preset("A", None))
            self.assertEqual([r["rect"] for r in self.eng.rows.values()], [(1, 2, 3, 4)])
            self.assertTrue(self.core.undo())
        self.assertEqual([(i, r["rect"]) for i, r in self.eng.rows.items()], [(-1, (10, 20, 300, 200))])

    def test_shown_while_in_use_for_one_window(self):
        """창마다 따로 정한 '사용 중에는 보기'. 설정을 먼저 바꾸든 나중에 바꾸든 따로 정한 것이 먼저다."""
        c, on = self.core, lambda: self.core.in_use(self.core.target(7))
        self.eng.rows = {7: window(7, "메모장", in_use=None)}
        self.assertFalse(on())
        c.set_in_use(7, True)
        self.assertTrue(on())
        c.cfg["reveal_when_active"] = True
        self.assertTrue(on())
        c.set_in_use(7, False)
        self.assertFalse(on())
        for own in (True, False):
            for first in (True, False):                     # 고를 때 설정과 같았든 달랐든
                c.cfg["reveal_when_active"] = first
                c.set_in_use(7, own)
                for now in (not first, first):
                    c.cfg["reveal_when_active"] = now
                    self.assertEqual(on(), own)
        c.set_in_use(7, None)                               # 다시 설정을 따른다
        for now in (True, False):
            c.cfg["reveal_when_active"] = now
            self.assertEqual(on(), now)

    def test_own_choice_beats_both_settings(self):
        """엔진: 따로 끈 창은 '사용 중'·'입력 중' 설정이 켜져 있어도 열리지 않고, 따로 켠 창은 꺼져 있어도 열린다."""
        import types
        mode = ["blur"]
        e = types.SimpleNamespace(idle=False, revealing=False, cfg={}, _typed_t=eng.time.monotonic(), _st=lambda _o: {"cover_mode": mode[0]})
        o = types.SimpleNamespace(special=None, kind="window", parent=None, target=7, in_use=None)
        with mock.patch.object(eng.user32, "GetForegroundWindow", lambda: 7), mock.patch.object(eng.user32, "GetAncestor", lambda *_: 7):
            for use in (False, True):
                for typing in (False, True):
                    e.cfg = {"reveal_when_active": use, "reveal_typing": typing, "reveal_typing_sec": 60}
                    for own, want in ((None, use or typing), (True, True), (False, False)):
                        o.in_use = own
                        self.assertEqual(eng.Engine._revealed(e, o), want, (use, typing, own))
                        mode[0] = "hide"                    # 숨긴 창은 열리지 않는다
                        self.assertFalse(eng.Engine._revealed(e, o))
                        mode[0] = "blur"

    def test_own_mouse_spot(self):
        """마우스 주변만 보기: 따로 정한 것이 설정보다 먼저고, 저장 파일과 프리셋에도 남는다."""
        import types
        e = types.SimpleNamespace(idle=False, cfg={}, _only_shared=lambda _o: False, _st=lambda _o: {"cover_mode": "blur"})
        for own, use, want in ((None, True, True), (None, False, False), (True, False, True), (True, True, True), (False, True, False), (False, False, False)):
            e.cfg["spot_mouse"] = use
            self.assertEqual(eng.Engine._spot_on(e, types.SimpleNamespace(special=None, spot=own)), want, (own, use))
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200))}
        for own in (True, False, None):
            self.core.set_spot(-1, own)
            self.assertIs(self.core.snapshot_preset()["targets"][0].get("spot"), own)
            self.assertIs(config._row_ok({"spot": own}).get("spot"), own)
        self.assertNotIn("spot", config._row_ok({"spot": 1}))

    def test_window_dialog(self):
        """대상의 설정 창: 바로 보이고, 취소하면 그대로, 확인하면 한 번에 되돌릴 수 있다."""
        from wincover.widgets import StyleDialog
        before = window(7, "메모장", in_use=None, named=False, locked=None)
        p = mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed"))
        p.start()
        self.addCleanup(p.stop)
        for ok in (False, True):
            self.eng.rows = {7: dict(before)}
            d = StyleDialog(self.core, 7)
            self.assertEqual(sorted(d.rows), ["boss", "in_use", "locked", "spot"])
            for cb, setting in d.choices.values():
                self.assertEqual((cb.currentIndex(), cb.itemText(0)), (0, "공통 설정 (켜짐)" if setting == "click_through" else "공통 설정 (꺼짐)"))
                cb.setCurrentIndex(1)
                cb.activated.emit(1)
            self.assertIs(self.eng.rows[7]["spot"], True)
            d.choices["locked"][0].activated.emit(2)
            d.name.setText("비밀")
            d.sw_own.click()
            now = self.eng.rows[7]
            self.assertEqual((now["in_use"], now["locked"], now["label"], bool(now["style"])), (True, False, "메모장", True))
            self.eng.rows[7]["enabled"] = False         # 창을 연 사이에 끈 것은 그대로 둔다
            (d.accept if ok else d.reject)()
            if ok:
                self.assertEqual(self.eng.rows[7]["label"], "비밀")
                self.assertTrue(self.core.undo())
            self.assertEqual(self.eng.rows[7], dict(before, enabled=False, spot=None))
            self.assertFalse(self.core.can_undo())

    def test_region_dialog(self):
        """영역의 설정 창: 크기와 위치를 숫자로 바꾼다. 취소하면 그대로, 확인하면 되돌릴 수 있다."""
        from wincover.widgets import StyleDialog
        for ok in (False, True):
            self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200))}
            d = StyleDialog(self.core, -1)
            self.assertEqual([b.value() for b in d.pos + d.size], [10, 20, 300, 200])
            self.assertEqual(sorted(d.rows), ["locked", "spot"])
            d.size[0].setValue(1200)
            d.pos[1].setValue(-50)
            self.assertEqual(list(self.eng.posts[-1]), ["rect", -1, [10, -50, 1200, 200]])
            (d.accept if ok else d.reject)()
            if ok:
                self.assertEqual(self.eng.rows[-1]["rect"], (10, -50, 1200, 200))
                self.assertTrue(self.core.undo())
            self.assertEqual(tuple(self.eng.rows[-1]["rect"]), (10, 20, 300, 200))
            self.assertFalse(self.core.can_undo())
        d = StyleDialog(self.core, -1)                      # 숫자를 치고 바로 [확인]: 영역은 조금 뒤에 바뀐다
        d.size[0].lineEdit().setText("700")
        d.accept()
        self.assertEqual(self.eng.rows[-1]["rect"], (10, 20, 700, 200))
        self.assertTrue(self.core.undo())
        self.assertEqual(tuple(self.eng.rows[-1]["rect"]), (10, 20, 300, 200))
        self.eng.rows[-1]["rect"] = (10, 20, 9000, 200)
        d = StyleDialog(self.core, -1)
        self.assertEqual([b.maximum() for b in d.size], [9000, 1224])       # 화면을 모두 합친 크기까지. 이미 더 큰 것은 그대로
        d.accept()
        self.assertFalse(self.core.can_undo())              # 아무것도 안 바꿨다

    def test_undo_moving_a_region(self):
        self.eng.rows = {-1: panel(-1, "영역 1", (500, 500, 90, 90), {"color": "#ff0000"})}
        self.core._on_event("adjusted", (-1, (10, 20, 300, 200)))
        self.assertEqual(self.core.undo_text(), "‘영역 1’ 위치·크기 조절")
        self.eng.rows[-1]["style"] = None                  # 그 뒤에 바꾼 다른 것은 그대로 둔다
        self.assertTrue(self.core.undo())
        self.assertEqual((self.eng.rows[-1]["rect"], self.eng.rows[-1]["style"]), ((10, 20, 300, 200), None))
        self.core._on_event("adjusted", (-1, (1, 2, 30, 40)))
        self.eng.rows = {-1: panel(-1, "영역 2", (0, 0, 50, 50))}      # 지운 번호를 다른 영역이 쓴다
        self.core.undo()
        self.assertEqual(self.eng.rows[-1]["rect"], (0, 0, 50, 50))

    def test_undo_changes_what_stays(self):
        """남아 있는 대상은 뺐다 넣지 않고 설정만 되돌린다."""
        before = dict(window(7, "메모장"), style={"color": "#ff0000"}, enabled=False)
        self.eng.rows = {7: dict(before), -1: panel(-1, "영역 1", (10, 20, 300, 200))}
        with self.core._undoable("바꾸기"):
            self.eng.rows[7].update(style=None, enabled=True)
        self.core.undo()
        self.assertEqual(self.eng.steps, [("change", 7)])
        self.assertEqual(self.eng.rows[7], before)
        with self.core._undoable("바꾸기"):
            self.eng.rows[7].update(style=None, enabled=True)
        self.eng.rows[7]["style"] = {"color": "#0000ff"}            # 그 뒤에 또 바꾼 것은 그대로 두고 나머지만
        self.core.undo()
        self.assertEqual(self.eng.rows[7], dict(before, style={"color": "#0000ff"}))

    def test_new_covers_come_before_old_ones_go(self):
        """바뀌는 동안 잠깐이라도 드러나지 않게."""
        self.eng.rows = {-1: panel(-1, "영역 1", (10, 20, 300, 200))}
        with self.core._undoable("바꾸기"):
            self.eng.post("swap", [dict(kind="panel", label="영역 1", rect=(11, 20, 300, 200))])
        self.assertEqual([s for s, _i in self.eng.steps], ["in", "out"])
        self.core.undo()
        self.assertEqual([s for s, _i in self.eng.steps], ["in", "out"] * 2)
        self.eng.steps.clear()
        self.core._replace_settings({"panels": [{"rect": [10, 20, 300, 200], "label": "영역 1"}, {"rect": [0, 0, 50, 50], "label": "영역 2"}]}, "가져오기")
        self.assertEqual([s for s, _i in self.eng.steps], ["change", "in"])

    def test_windows_of_a_rule_stay(self):
        """프리셋이나 되돌리기로 목록에서 빠질 창이라도 '항상 가릴' 창이면 남겨서 가린다. 꺼 두었던 것도."""
        self.eng._ruled = lambda i: i == 7
        self.eng.rows = {7: window(7, "메모장", enabled=False), 8: window(8, "계산기")}
        self.eng.post("swap", [])
        self.assertEqual({i: r["enabled"] for i, r in self.eng.rows.items()}, {7: True})
        self.eng.rows = {}
        with self.core._undoable("바꾸기"):
            self.eng.rows = {7: window(7, "메모장", enabled=False), 8: window(8, "계산기")}
        self.core.undo()
        self.assertEqual({i: r["enabled"] for i, r in self.eng.rows.items()}, {7: True})

    def test_numbers_of_regions_come_back(self):
        """지운 영역들을 되살리면 번호도 그대로라서 그 전에 바꾼 것까지 되돌릴 수 있다."""
        self.eng.rows = {-1: panel(-1, "영역 1", (0, 0, 50, 50)), -2: panel(-2, "영역 2", (9, 9, 50, 50))}
        self.core.push_edit_undo(self.core.target(-2), {"rect": (5, 5, 50, 50)}, "영역 2")
        for i in (-1, -2):
            self.core.remove(i)
        self.assertTrue(self.core.undo() and self.core.undo() and self.core.undo())
        self.assertEqual({i: r["rect"] for i, r in self.eng.rows.items()}, {-1: (0, 0, 50, 50), -2: (5, 5, 50, 50)})

    def test_undoing_an_edit_does_not_switch_on(self):
        self.eng.rows = {7: window(7, "메모장", enabled=False)}
        self.core.put_back(7, {"style": None})
        self.assertEqual(self.eng.posts[-1], ("set_up", 7, {"style": None}))

    def test_undo_leaves_what_came_later(self):
        """그 뒤에 가리거나 빼거나 켜거나 모양을 바꾼 것은 되돌려도 그대로다."""
        c, rows, look = self.core, self.eng.rows, {"cover_mode": "solid"}
        both = [{"kind": "panel", "rect": [1, 2, 3, 4], "label": "표", "enabled": False}, {"kind": "panel", "rect": [5, 6, 7, 8], "label": "그림"}]
        c.cfg["presets"] = {"설정만": {"strength": 77}, "둘": {"targets": both}}
        c.cfg.update(first_run_done=True, strength=40)
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)), mock.patch.object(config, "save"), \
                mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed")):
            for act in (lambda: c.choose_preset("설정만"), lambda: c.apply_wizard({"strength": 77}, "both")):
                rows.clear()
                rows.update({-1: panel(-1, "영역 1", (0, 0, 9, 9), enabled=False), 8: window(8, "메신저")})
                act()
                rows[-1].update(enabled=True, style=look)
                rows.pop(8)
                rows[7] = window(7, "통장")
                self.assertTrue(c.undo())
                self.assertEqual((c.cfg["strength"], list(rows), rows[-1]["enabled"], rows[-1]["style"]), (40, [-1, 7], True, look))
            c.choose_preset("둘")                      # 목록을 통째로 바꾸는 프리셋
            new = {r["label"]: r for r in rows.values()}
            self.assertEqual(sorted(new), ["그림", "표"])
            new["표"]["enabled"] = True                       # 프리셋이 넣은 것도 그 뒤에 켰으면 남는다
            rows[8] = window(8, "메신저")
            self.assertTrue(c.undo())
        self.assertEqual({r["label"]: r["enabled"] for r in rows.values()}, {"표": True, "메신저": True, "영역 1": True, "통장": True})

    def test_undo_takes_out_what_is_off_now(self):
        """프리셋이 넣은 것을 그 뒤에 '모두 끄기'로 껐어도, 되돌리면 목록에서 함께 빠진다."""
        self.eng.rows = {-1: panel(-1, "영역 1", (0, 0, 9, 9))}
        with self.core._undoable("프리셋"):
            self.eng.post("swap", [{"kind": "panel", "rect": [1, 2, 3, 4], "label": "표"}])
        for r in self.eng.rows.values():
            r["enabled"] = False
        self.core.undo()
        self.assertEqual({r["label"]: r["enabled"] for r in self.eng.rows.values()}, {"영역 1": True})

    def test_undo_when_it_is_covered_again(self):
        """뺀 창을 다시 가린 뒤에 되돌리면 지금 가린 모습 그대로 둔다."""
        self.eng.rows = {7: window(7, "메모장", enabled=False, style={"cover_mode": "near"})}
        self.core.remove(7)
        self.eng.rows[7] = window(7, "메모장")
        with mock.patch.object(gui.eng, "window_open", lambda t: not t.get("closed")):
            self.core.undo()
        self.assertEqual([(r["enabled"], r["style"]) for r in self.eng.rows.values()], [(True, None)])

    def test_monitor_without_its_name(self):
        """원격 접속에서는 모니터의 고유 이름을 모른다: 그때는 화면 장치로 같은 모니터인지 본다."""
        for saved, now in (("", "M"), ("M", ""), ("M", "M")):
            self.eng.rows = {-1: panel(-1, "영역 1", (0, 0, 9, 9)), -2: monitor(-2, "모니터 1", now, "D")}
            self.eng.post("swap", [dict(kind="monitor", rect=[0, 0, 1920, 1080], label="모니터 1", monitor_id=saved, monitor_dev="D")])
            self.assertEqual(list(self.eng.rows), [-2])
            self.eng.rows = {-1: monitor(-1, "모니터 1", saved, "D"), -2: panel(-2, "영역 1", (0, 0, 9, 9))}
            with self.core._undoable("프리셋"):
                self.eng.post("swap", [])
            self.eng.rows[-2] = monitor(-2, "모니터 1", now, "D")     # 뺀 뒤에 다시 가렸다. 지운 영역의 번호를 쓴다
            self.core.undo()
            self.assertEqual(sorted(r["label"] for r in self.eng.rows.values()), ["모니터 1", "영역 1"])
        self.eng.rows = {-1: monitor(-1, "모니터 1", "M", "D")}
        self.eng.post("swap", [dict(kind="monitor", rect=[0, 0, 1920, 1080], label="모니터 2", monitor_id="N", monitor_dev="D")])
        self.assertEqual([r["monitor_id"] for r in self.eng.rows.values()], ["N"])                      # 이름이 다르면 다른 모니터다

    def test_two_undos_in_a_row(self):
        """앞의 되돌리기를 엔진이 아직 못 했을 때 또 되돌려도 차례대로 돌아온다."""
        self.core.cfg["presets"]["A"] = {"targets": [{"kind": "panel", "rect": [1, 2, 3, 4], "label": "표"}]}
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)), mock.patch.object(config, "save"):
            self.core.choose_preset("A")
            self.core.remove(next(iter(self.eng.rows)))
            self.assertEqual(self.eng.rows, {})
            self.eng.busy = True
            self.assertTrue(self.core.undo() and self.core.undo())
            self.eng.catch_up()
        self.assertEqual([(r["label"], r["enabled"]) for r in self.eng.rows.values()], [("영역 1", False)])

    def test_undo_finds_the_region_itself(self):
        """지운 번호를 다른 영역이 써서 새 번호로 되살아나도, 그 전에 바꾼 것까지 그 영역에 되돌린다."""
        self.eng.rows = {-1: panel(-1, "영역 1", (0, 0, 50, 50), {"cover_mode": "solid"})}
        self.core.push_edit_undo(self.core.target(-1), {"style": None}, "영역 1")
        self.core.remove(-1)
        self.eng.rows[-1] = panel(-1, "영역 2", (9, 9, 50, 50), {"cover_mode": "near"})
        self.assertTrue(self.core.undo() and self.core.undo())
        self.assertEqual({r["label"]: r["style"] for r in self.eng.rows.values()}, {"영역 1": None, "영역 2": {"cover_mode": "near"}})

    def test_undo_merges_settings(self):
        """설정을 바꾼 일을 되돌려도 그 뒤에 더한 프리셋·프로그램·단어와 바꾼 다른 설정은 남는다."""
        c, cfg, default = self.core, self.core.cfg, sorted(gui.eng.SHARE_APPS_DEFAULT)
        cfg.update(presets={"가": {"strength": 1}, "나": {"strength": 2}}, auto_apps=["a.exe", "b.exe"], title_keywords=["통장", "급여"],
                   strength=33, gray=False, share_apps=[])
        with mock.patch.object(config, "save"):
            c._replace_settings({"presets": {"나": {"strength": 9}}, "auto_apps": ["c.exe"], "title_keywords": [], "strength": 80,
                                 "share_apps": ["my.exe"]}, "가져오기")
            cfg["presets"]["회의"] = {"strength": 5}
            cfg["title_keywords"] = cfg["title_keywords"] + ["여권"]
            cfg["auto_apps"] = ["c.exe", "d.exe"]
            cfg["gray"] = True
            c.set_share_apps(["my.exe", "new.exe"])
            self.assertTrue(c.undo())
            self.assertEqual(cfg["presets"], {"가": {"strength": 1}, "나": {"strength": 2}, "회의": {"strength": 5}})
            self.assertEqual((cfg["auto_apps"], cfg["title_keywords"], cfg["strength"], cfg["gray"]),
                             (["a.exe", "b.exe", "d.exe"], ["통장", "급여", "여권"], 33, True))
            self.assertEqual(c.share_apps(), sorted(default + ["new.exe"]))
            c.take_out("auto_apps", ["b.exe"], "b")
            cfg["auto_apps"] = cfg["auto_apps"] + ["e.exe"]
            self.assertTrue(c.undo())
            self.assertEqual(cfg["auto_apps"], ["a.exe", "b.exe", "d.exe", "e.exe"])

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
        self.assertEqual([r["monitor_id"] for r in self.eng.rows.values() if r.get("full_monitor")], ["M2"])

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
        self.assertEqual((list(self.core.cfg["presets"]), said), (["가", "다"], ["효과 프리셋 ‘나’를 삭제했어요"]))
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
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, False)), mock.patch.object(gui, "TargetApplyDialog"):
            self.assertTrue(self.core.choose_preset("회의", None))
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
