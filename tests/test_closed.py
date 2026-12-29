# -*- coding: utf-8 -*-
"""닫힌 창을 목록에 남겨 두고 다시 알아보기: 제목 견주기, 저장, 목록 화면, 프리셋, 되돌리기."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication              # noqa: E402

from wincover import config, disguise, engine as eng, gui, recall, report     # noqa: E402
from wincover.recall import LAST, PROGRAM, TITLE        # noqa: E402
from test_undo import FakeEngine, UIDS, window          # noqa: E402

app = QApplication.instance() or QApplication([])
SALT = "5a" * 16


def trace(path, *titles, salt=SALT):
    t = recall.Trace(salt, path=path)
    for x in titles:
        t.see(x)
    return t


def closed(path, *titles, **kw):
    uid = next(UIDS)
    return dict(dict(id=uid << 40, uid=uid, kind="window", label="", first="", enabled=True, capture_ok=True, locked=True, rect=None, style=None,
                     special=None, closed=True, was=False, named=False, trace=trace(path, *titles).state()), **kw)


class RecallTest(unittest.TestCase):
    def test_what_comes_and_goes_in_a_title(self):
        for title, want in (("(3) 새 글 - 카페", "새 글 - 카페"), ("* 메모.txt - 메모장", "메모.txt - 메모장"), ("● main.py - 폴더", "main.py - 폴더"),
                            ("(3)", "(3)"), ("*", "*"), ("[2] (9+) a", "a"), ("사진.psd @ 100% *", "사진.psd @ 100%"), ("  가  나 ", "가 나"),
                            ("뉴스 외 페이지 3개 - 프로필 1 - Microsoft\u200b Edge", "뉴스 - 프로필 1 - Microsoft Edge"),
                            ("News and 12 more pages - Work - Microsoft Edge", "News - Work - Microsoft Edge"), ("통합 문서1 - Excel", "통합 문서1 - Excel")):
            self.assertEqual(recall.plain(title), want)

    def test_same_program_and_title(self):
        t = trace(r"C:\x\KakaoTalk.exe", "친구 하나")
        self.assertEqual([t.fits({e}, n) for e, n in (("kakaotalk.exe", "친구 하나"), ("kakaotalk.exe", "(2) 친구 하나"), ("kakaotalk.exe", "친구 둘"),
                                                      ("chrome.exe", "친구 하나"), ("kakaotalk.exe", ""))], [LAST, LAST, 0, 0, 0])

    def test_titles_that_change_all_the_time(self):
        """제목이 자주 바뀐 창은 처음과 마지막 제목으로, 아니면 프로그램으로 알아본다."""
        t = trace("play.exe", *("노래 %d - 재생기" % i for i in range(4)))
        self.assertEqual((t.many, t.fits({"play.exe"}, "노래 1 - 재생기"), t.fits({"play.exe"}, "다른 노래 - 재생기")), (False, TITLE, 0))
        for i in range(4, 9):
            t.see("노래 %d - 재생기" % i)
        self.assertEqual([t.fits({"play.exe"}, x + " - 재생기") for x in ("노래 8", "노래 0", "노래 5", "다른 노래")], [LAST, TITLE, PROGRAM, PROGRAM])
        self.assertEqual((t.fits({"play.exe"}, "설정 - 재생기 설정"), t.fits({"play.exe"}, "재생기"), len(t.marks)), (0, PROGRAM, recall.MANY))
        t.see("가수 - 곡")               # 끝부분까지 바뀌는 프로그램
        self.assertEqual(t.fits({"play.exe"}, "아무 제목"), PROGRAM)

    def test_browser(self):
        t = trace("chrome.exe", "유튜브 - Chrome", "새 탭 - Chrome")
        self.assertEqual([t.fits({"chrome.exe"}, x) for x in ("유튜브 - Chrome", "뉴스 - Chrome", "새 탭 - Chrome", "뉴스 - Chrome(시크릿 모드)")],
                         [TITLE, PROGRAM, PROGRAM, 0])

    def test_marks_say_nothing_elsewhere(self):
        a, b = trace("a.exe", "비밀").state(), trace("a.exe", "비밀", salt="77" * 16).state()
        self.assertNotIn("비밀", json.dumps(a, ensure_ascii=False))
        self.assertNotEqual(a["marks"], b["marks"])
        self.assertEqual(recall.Trace("77" * 16, a).fits({"a.exe"}, "비밀"), 0)

    def test_reading_what_was_saved(self):
        good = trace("a.exe", "하나", "둘").state()
        self.assertEqual(recall.fit(copy.deepcopy(good)), good)
        for bad in (None, 3, {}, dict(good, path=5), dict(good, path=""), dict(good, marks="x"), dict(good, marks=["zz", 4])):
            self.assertIsNone(recall.fit(bad))
        self.assertEqual(recall.fit(dict(good, first=None, tail=7, marks=[5] + good["marks"])), dict(good, tail=""))


class FileTest(unittest.TestCase):
    def test_round_trip(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "a.json")
        cfg = copy.deepcopy(config.DEFAULTS)
        shut = dict(at=1, id=0, who=[4, 5, "Notepad"], enabled=False, was=True, style=None, locked=False, own_title={"mode": "clear", "text": ""},
                    named=True, label="내 이름", auto=None, closed=True, trace=trace("a.exe", "하나").state())
        there = dict(shut, at=0, id=7, closed=False)
        cfg.update(salt=SALT, windows=[there, shut, dict(shut, trace=None), dict(shut, trace={"marks": ["x"]}), dict(there, who=None), dict(there, trace=5)])
        with mock.patch.object(config, "CFG_PATH", path):
            config.save(cfg)
            new = config.load()
        self.assertEqual((new["windows"][:2], len(new["windows"]), new["windows"][2]["trace"], new["salt"]), ([there, shut], 3, None, SALT))
        config.export_settings(cfg, path)
        with open(path, encoding="utf-8") as f:
            self.assertEqual({"windows", "salt"} & set(json.load(f)["settings"]), set())
        for bad in ("", "x", "5a", 7, "zz" * 16):
            self.assertEqual(config.fit_all({"salt": bad}).get("salt", ""), "")

    def test_presets_taken_to_another_pc(self):
        """닫힌 채 프리셋에 담긴 창은 담은 PC에서만 알아볼 수 있다: 다른 PC로 가져가면 그것만 빠진다."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = os.path.join(d.name, "a.json")
        shut = {"kind": "window", "exe": "a.exe", "title": "", "trace": trace("a.exe", "하나").state()}
        there = {"kind": "window", "exe": "b.exe", "title": "둘"}
        cfg = dict(copy.deepcopy(config.DEFAULTS), salt=SALT, presets={"가": {"targets": [shut, there]}})
        config.export_settings(cfg, path)
        with open(path, encoding="utf-8") as f:
            self.assertNotIn(SALT, f.read())
        kept = lambda salt: [t["exe"] for t in config.import_settings(path, salt)["presets"]["가"]["targets"]]      # noqa: E731
        self.assertEqual((kept(SALT), kept("77" * 16), kept("")), (["a.exe", "b.exe"], ["b.exe"], ["b.exe"]))
        for bad in (5, [], None, "zz"):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"app": config.APP_ID, "here": bad, "salt": bad, "settings": dict(copy.deepcopy(config.DEFAULTS), presets=cfg["presets"])}, f)
            self.assertEqual(kept(SALT), ["b.exe"])

    def test_report_says_no_more_than_how_many(self):
        cfg = dict(config.DEFAULTS, salt=SALT)
        row = dict(closed(r"C:\Users\nobody\secret.exe", "비밀"), lab=None, full_monitor=False)
        text = report.text(cfg, [(1920, 1080, 1.0)], [row, dict(row, enabled=False)], "켜짐")
        self.assertIn("닫힌 창 2개(켜짐 1)", text)
        self.assertFalse([x for x in (SALT, "secret", "비밀", "salt") if x in text])


class ListTest(unittest.TestCase):
    def setUp(self):
        for obj, name, new in ((config, "save", lambda c: None), (gui, "ask", self.ask), (eng, "window_open", lambda t: not t.get("closed") and t["id"] != 404)):
            p = mock.patch.object(obj, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg.update(first_run_done=True, salt=SALT)
        self.eng, self.asked, self.said = FakeEngine(), [], []
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())
        self.core.toast.connect(self.said.append)
        self.core.removed.connect(self.said.append)

    def ask(self, *a, **k):
        self.asked.append(a)
        return True, False

    def put(self, *rows):
        self.eng.rows = {r["id"]: r for r in rows}
        return rows[0] if len(rows) == 1 else rows

    def main(self):
        m = gui.MainWindow(self.core)
        self.addCleanup(m.deleteLater)
        m.refresh()
        return m

    def test_not_counted(self):
        a, b = self.put(window(7, "메모장"), closed(r"C:\x\kakaotalk.exe", "친구"))
        m = self.main()
        self.assertEqual((self.core.active_count(), m.hero.title.text(), m.hero.switch.isChecked()), (1, "1개 가리는 중", True))
        a["enabled"] = False
        m.refresh()
        self.assertEqual((self.core.active_count(), m.hero.title.text(), m.hero.switch.isChecked()), (0, "꺼짐", False))      # 열린 것이 다 꺼져 있다
        self.put(b)
        m.refresh()
        self.assertEqual((self.core.active_count(), m.hero.title.text(), m.hero.switch.isChecked(), m.hero.switch.isEnabled()), (0, "켜짐", True, True))
        b["enabled"] = False
        m.refresh()
        self.assertEqual((m.hero.title.text(), m.hero.switch.isChecked()), ("꺼짐", False))
        self.assertEqual([disguise.tooltip(*x) for x in ((2, 0, True), (1, 2, True), (0, 3, True), (0, 0, True), (0, 0, False))],
                         ["창가리기 - 2개 가리는 중", "창가리기 - 1개 가리는 중, 2개 숨기는 중", "창가리기 - 3개 숨기는 중", "창가리기 - 켜짐", "창가리기 - 꺼짐"])
        self.eng.away = ""
        self.assertFalse(self.core._covering())

    def test_row(self):
        t = self.put(closed(r"C:\x\kakaotalk.exe", "친구"))
        m = self.main()
        r = m._rows[t["id"]]
        self.assertEqual((r.name.fullText() if hasattr(r.name, "fullText") else r.name.toolTip(), r.hint.toolTip() or r.hint.text()),
                         ("카카오톡", "닫힌 창 · 다시 열면 가려요"))
        self.assertEqual((r.btn_lock, r.btn_use, r.name.property("off"), r.cb.isChecked()), (None, None, True, True))
        r.cb.click()
        self.assertEqual((t["enabled"], self.eng.posts[-1]), (False, ("enable", t["id"], False)))
        m.refresh()
        self.assertIn("닫힌 창", r.hint.toolTip() or r.hint.text())
        self.assertNotIn("다시", r.hint.toolTip() + r.hint.text())
        t["label"] = "친구  [kakaotalk]"             # 켜 둔 동안에 닫힌 창은 이름을 안다
        m.refresh()
        self.assertEqual(m._rows[t["id"]].name.toolTip(), "친구  [kakaotalk]")

    def test_take_out(self):
        t = self.put(closed(r"C:\x\kakaotalk.exe", "친구"))
        self.assertTrue(self.core.request_remove(t["id"]))
        self.assertEqual((self.asked[0][2], self.asked[0][3], self.eng.rows), ("‘카카오톡’을 목록에서 뺄까요?", gui.CLOSED_OUT, {}))
        self.assertTrue(self.core.undo())
        self.assertEqual([(r["uid"], r["closed"]) for r in self.eng.rows.values()], [(t["uid"], True)])

    def test_closed_while_asking(self):
        """[빼기]를 묻는 사이에 창이 닫혀도 그 줄이 빠지고, 되돌릴 수 있다."""
        t = self.put(dict(window(7, "메모장"), trace=trace("notepad.exe", "메모").state(), closed=False))

        def ask(*_a, **_k):
            self.put(dict(t, id=t["uid"] << 40, closed=True))
            return True, False
        with mock.patch.object(gui, "ask", ask):
            self.assertTrue(self.core.request_remove(7))
        self.assertEqual((self.eng.rows, self.core.can_undo()), ({}, True))

    def test_undo_after_it_was_closed(self):
        """뺀 창이 그사이 닫혔으면 닫힌 창으로 되돌아온다."""
        self.put(dict(window(404, "메모장", style={"cover_mode": "solid"}), trace=trace("notepad.exe", "메모").state()))
        self.core.request_remove(404)
        self.assertTrue(self.core.undo())
        r, = self.eng.rows.values()
        self.assertEqual((r["closed"], r["style"], r["label"], self.said[-1]), (True, {"cover_mode": "solid"}, "메모장", "되돌렸어요: ‘메모장’ 빼기"))

    def test_settings_dialog_goes_on_when_it_is_closed(self):
        t = self.put(dict(window(7, "메모장", in_use=None, named=False), trace=trace("notepad.exe", "메모").state()))
        m = self.main()
        m.open_style(7)
        d, = m._style_dlgs.values()
        self.assertEqual(d.tid, 7)
        self.put(dict(t, id=t["uid"] << 40, closed=True))
        self.core.changed.emit()
        self.assertEqual((d.tid, d.isVisible()), (t["uid"] << 40, True))
        d.rows["locked"].switch.click()
        self.assertEqual(self.eng.posts[-1][:2], ("lock", t["uid"] << 40))
        m.open_style(t["uid"] << 40)
        self.assertEqual(list(m._style_dlgs.values()), [d])
        d.reject()

    def picker(self, m):
        titles = {21: "새 이름 - 메모장", 22: "다른 창 - 메모장"}
        self.eng.title_of = lambda h: titles.get(h, "")
        for p in (mock.patch.multiple(eng, list_windows=lambda: list(titles.items()), window_exe=lambda h: ("", "notepad.exe"), window_text=lambda h: titles.get(h, ""),
                                      window_thumbnail=lambda *a: None),):
            p.start()
            self.addCleanup(p.stop)

    def test_another_window_for_a_closed_one(self):
        """닫힌 창의 [다시 지정]: 고른 창이 이름과 설정을 그대로 이어받고, 되돌릴 수 있다."""
        look = {"cover_mode": "solid"}
        t, _other = self.put(closed("notepad.exe", "옛 이름", style=look, enabled=False), dict(window(22, "다른 창"), trace=trace("notepad.exe", "다른 창").state()))
        m = self.main()
        self.picker(m)
        m._rows[t["id"]].btn_aim.click()
        d = m._picker
        self.assertTrue(d.cb_auto.isHidden() and d.btn_all.isHidden() and not d.about.isHidden())
        d.cards[22].clicked.emit(False)
        self.assertIn("이미 목록에", d.about.text())
        d.cards[21].clicked.emit(True)                      # 하나만 고른다
        self.assertEqual([h for h, c in d.cards.items() if c.selected], [21])
        d.confirm()
        r = self.eng.rows[21]
        self.assertEqual((r["uid"], r["style"], r["enabled"], r["closed"], t["id"] in self.eng.rows), (t["uid"], look, False, False, False))
        self.assertTrue(self.core.undo())
        self.assertNotIn(21, self.eng.rows)
        r = self.eng.rows[t["id"]]
        self.assertEqual((r["uid"], r["style"], r["closed"], r["trace"]["marks"]), (t["uid"], look, True, t["trace"]["marks"]))
        m._rows.clear()
        m.open_picker()                                     # 그 뒤의 [창 추가]는 여러 개를 고른다
        self.assertIsNone(m._picker.one)
        m._picker.close()

    def test_another_window_in_the_settings(self):
        """설정 창에서 고른 창은 [확인]을 눌러야 바뀐다. 붙인 이름은 그대로다."""
        self.put(dict(window(7, "내 이름", in_use=None, named=True, first="메모장"), trace=trace("notepad.exe", "메모").state()))
        m = self.main()
        self.picker(m)
        for ok in (False, True):
            m.open_style(7)
            d, = m._style_dlgs.values()
            d.r_window.controls[0].click()
            self.assertNotIn(7, m._picker.cards)
            m._picker._double(m._picker.cards[21])
            m._picker.confirm()
            self.assertIn("새 이름", d.r_window.note.text())
            self.assertIn(7, self.eng.rows)
            d.accept() if ok else d.reject()
            m._style_dlgs.clear()
        self.assertEqual([(i, r["label"]) for i, r in self.eng.rows.items()], [(21, "내 이름")])

    def test_preset(self):
        """프리셋에는 닫힌 창도 담기고, 적용할 때 열려 있지 않은 창은 닫힌 창으로 들어온다."""
        titles, exes = {7: "메모.txt - 메모장", 8: "친구 하나", 9: "카카오톡"}, {7: "notepad.exe", 8: "kakaotalk.exe", 9: "kakaotalk.exe"}
        self.eng.title_of = lambda h: titles.get(h, "")
        with mock.patch.multiple(eng, window_exe=lambda h: ("", exes.get(h, "")), window_text=lambda h: titles.get(h, ""),
                                 list_windows=lambda: [(h, t) for h, t in titles.items()]):
            self.put(window(7, "메모장"), closed(r"C:\x\KakaoTalk.exe", "친구 하나", style={"cover_mode": "mosaic"}, enabled=False))
            titles.pop(8)
            self.core.save_preset("내 것")
            saved = self.cfg["presets"]["내 것"]["targets"]
            self.assertEqual([(t["exe"], t["title"]) for t in saved], [("notepad.exe", "메모.txt - 메모장"), ("kakaotalk.exe", "")])
            self.assertNotIn("C:", json.dumps(saved))
            self.assertEqual(self.core.preset_diff("내 것"), [])
            self.eng.rows.clear()
            self.core.apply_preset_confirm("내 것")                         # 프로그램의 다른 창(9)으로 대신하지 않는다
            a, b = self.eng.rows.values()
            self.assertEqual((a["id"], b["closed"], b["enabled"], b["style"]["cover_mode"], self.said[-1]), (7, True, False, "mosaic", "‘내 것’을 적용했어요"))
            self.assertEqual(recall.Trace(SALT, b["trace"]).fits({"kakaotalk.exe"}, "친구 하나"), LAST)
            self.assertEqual(self.core.preset_diff("내 것"), [])
            titles[8] = "친구 하나"                                         # 그 창이 열려 있으면 그것을
            self.eng.rows.clear()
            self.core.apply_preset("내 것")
            self.assertEqual(sorted(self.eng.rows), [7, 8])
            self.assertEqual(self.core.preset_diff("내 것"), [])
            exes.clear()                                                    # 열려 있을 때 담은 창인데 지금은 프로그램이 꺼져 있다
            self.eng.rows.clear()
            self.core.apply_preset_confirm("내 것")
        rows = list(self.eng.rows.values())
        self.assertEqual(([r["closed"] for r in rows], self.said[-1]), ([True, True], "‘내 것’을 적용했어요 (닫힌 창 1개는 열면 가려져요)"))
        self.assertEqual(recall.Trace(SALT, rows[0]["trace"]).fits({"notepad.exe"}, "*메모.txt - 메모장"), LAST)


if __name__ == "__main__":
    unittest.main()
