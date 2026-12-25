# -*- coding: utf-8 -*-
"""껐다 켜도 가리던 창·영역·모니터를 이어서 가리는가(저장, 읽기, 되살리는 차례)."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication          # noqa: E402

from wincover import config, engine as eng, gui     # noqa: E402
from test_undo import FakeEngine                    # noqa: E402

app = QApplication.instance() or QApplication([])
WHO = [4, 5, "Notepad"]


def win(i, at, **kw):
    return dict(dict(id=i, at=at, who=WHO, enabled=True, was=False, style=None, locked=True, named=False, label=None), **kw)


class FileTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "a.json")
        p = mock.patch.object(config, "CFG_PATH", self.path)
        p.start()
        self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.cfg.update(
            panels=[dict(at=1, rect=[1, 2, 30, 40], label="영역 1", locked=True, enabled=True, was=False, style=None)],
            windows=[win(7, 0, style={"cover_mode": "solid"}, named=True, label="내 창"), dict(id=8, who=WHO, out=True)],
            monitors=[dict(at=2, rect=[0, 0, 1920, 1080], label="모니터 2", named=False, enabled=False, was=True, style=None,
                           monitor_id="M2", monitor_dev="D2")])

    def test_round_trip(self):
        self.cfg["windows"][0]["style"] = dict({k: self.cfg[k] for k in config.STYLE_KEYS}, cover_mode="solid")
        config.save(self.cfg)
        new = config.load()
        self.assertEqual((new["panels"], new["monitors"], new["windows"][0]),
                         (self.cfg["panels"], self.cfg["monitors"], self.cfg["windows"][0]))
        self.assertEqual((new["windows"][1]["id"], new["windows"][1]["out"]), (8, True))

    def test_a_title_cut_in_the_middle_of_a_character(self):
        """제목이 그림 글자의 중간에서 잘려 있어도 저장하고 내보낼 수 있다."""
        self.cfg["presets"] = {"가": {"targets": [{"kind": "window", "exe": "a.exe", "title": "대화 \ud83d"}]}}
        self.cfg["strength"] = 77
        config.save(self.cfg)
        new = config.load()
        self.assertEqual((new["strength"], new["presets"]["가"]["targets"][0]["title"]), (77, "대화 \ud83d"))
        config.export_settings(self.cfg, self.path + ".out")
        self.assertEqual(config.import_settings(self.path + ".out")["strength"], 77)

    def test_file_held_by_another_program(self):
        """설정 파일을 잠깐 읽을 수 없으면 기다리고, 끝내 못 읽으면 따로 남기기 전에는 덮어쓰지 않는다."""
        self.cfg["strength"] = 77
        config.save(self.cfg)
        for name in ("damaged", "_held", "_unsaved"):
            p = mock.patch.object(config, name, getattr(config, name))
            p.start()
            self.addCleanup(p.stop)
        real, left = open, [3]

        def held(path, mode="r", *a, **k):
            if path == self.path and "r" in mode and left[0]:
                left[0] -= 1
                raise PermissionError(13, "held")
            return real(path, mode, *a, **k)
        with mock.patch.object(config, "open", held, create=True), mock.patch.object(config.time, "sleep"):
            self.assertEqual((config.load()["strength"], config.damaged), (77, False))
            left[0] = 10 ** 6
            new = config.load()
            self.assertEqual((new["strength"], config.damaged), (config.DEFAULTS["strength"], True))
            with mock.patch.object(config.shutil, "copyfile", side_effect=PermissionError(13, "held")):
                config.save(new)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["strength"], 77)
        config.save(new)
        with open(self.path + ".bad", encoding="utf-8") as a, open(self.path, encoding="utf-8") as b:
            self.assertEqual((json.load(a)["strength"], json.load(b)["strength"]), (77, new["strength"]))
        with mock.patch.object(config, "_held", True):              # 그사이 파일이 없어졌다
            os.remove(self.path)
            self.assertTrue(config.save(new))

    def test_own_style_is_made_whole(self):
        """개별 설정에 빠진 값이 있으면 그때의 공통 효과로 채운다. 그 뒤로는 공통 효과를 바꿔도 그대로다."""
        self.cfg.update(strength=66, gray=True)
        config.save(self.cfg)
        st = config.load()["windows"][0]["style"]
        self.assertEqual((set(st), st["cover_mode"], st["strength"], st["gray"]), (set(config.STYLE_KEYS), "solid", 66, True))

    def test_broken_rows_are_dropped(self):
        bad = dict(self.cfg, windows=[7, {}, win("x", 0), win(7, 0, who="x"), win(9, "?", style=5, label=3)],
                   monitors=[{"rect": [0, 0, 0, 0]}, {"rect": [0, 0, 9, 9], "monitor_id": None}])
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        new = config.load()
        self.assertEqual([(w["id"], w["at"], w["style"], w["label"]) for w in new["windows"]], [(9, 0, None, None)])
        self.assertEqual([(m["rect"], m["monitor_id"], m["monitor_dev"]) for m in new["monitors"]], [([0, 0, 9, 9], "", "")])

    def test_only_on_this_pc(self):
        """창과 모니터는 이 PC에서만 뜻이 있으니 내보내지 않고, 파일에 있어도 가져오지 않는다."""
        out = self.path + ".out"
        config.export_settings(self.cfg, out)
        with open(out, encoding="utf-8") as f:
            self.assertEqual({"panels", "windows", "monitors"} & set(json.load(f)["settings"]), {"panels"})
        config.save(self.cfg)
        self.assertEqual({"panels", "windows", "monitors"} & set(config.import_settings(self.path)), {"panels"})


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.saved = []
        for obj, name, fn in ((config, "save", self.saved.append), (eng.user32, "IsWindow", lambda h: h not in (0, 404)),
                              (eng, "window_who", lambda h: WHO)):
            p = mock.patch.object(obj, name, fn)
            p.start()
            self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.eng = FakeEngine()
        self.core = gui.Core(self.cfg, self.eng, updater=mock.Mock())

    def test_same_order_and_only_the_same_windows(self):
        self.cfg.update(panels=[dict(at=1, rect=[1, 2, 30, 40], label="영역 1")],
                        windows=[win(7, 3), win(404, 0), win(9, 4, who=[4, 6, "Notepad"]), win(8, 0), dict(id=10, at=0, who=WHO, out=True)],
                        monitors=[dict(at=2, rect=[0, 0, 9, 9], label="모니터 2", monitor_id="M2")])
        self.core.bring_back()
        self.assertEqual([(p[1]["kind"], p[1].get("id") or p[1]["label"]) for p in self.eng.posts if p[0] == "restore"],
                         [("window", 404), ("window", 8), ("window", 10), ("panel", "영역 1"), ("monitor", "모니터 2"), ("window", 7), ("window", 9)])
        self.assertEqual((self.eng.posts[-1], [r["id"] for r in self.eng.rows.values() if r["kind"] == "window"]), (("ready",), [8, 10, 7]))

    def test_old_settings_file(self):
        self.cfg["panels"] = [{"rect": [1, 2, 30, 40], "label": "영역 1", "locked": True}, {"rect": [5, 6, 30, 40], "label": "영역 2"}]
        self.core.bring_back()
        self.assertEqual([r["label"] for r in self.eng.rows.values()], ["영역 1", "영역 2"])

    def test_saved_only_when_the_list_changed(self):
        self.cfg["windows"] = [win(7, 0)]
        with mock.patch.object(self.core, "_save_soon") as soon:
            self.core._on_engine()                      # 아직 되살리는 중: 지난번 목록을 그대로 둔다
            self.assertEqual((soon.call_count, self.core._cfg_to_save()["windows"]), (0, [win(7, 0)]))
            self.eng.state = {"panels": [], "windows": [win(8, 0)], "monitors": []}
            for _ in range(3):
                self.core._on_engine()
            self.assertEqual(soon.call_count, 1)
            self.eng.state = {"panels": [], "windows": [], "monitors": []}
            self.core._on_engine()
            self.assertEqual(soon.call_count, 2)
        self.assertEqual(self.core._cfg_to_save()["windows"], [])

    def test_quit_says_it_continues(self):
        self.eng.rows[7] = dict(id=7, kind="window", label="메모장", enabled=True, special=None)
        said = []
        with mock.patch.object(gui, "ask", lambda *a, **k: (said.append(a[3]), (False, False))[1]):
            self.core.ask_quit()
        self.assertEqual(said, ["가리고 있는 1곳이 모두 풀려요. 다시 켜면 이어서 가려요."])


class NameTest(unittest.TestCase):
    def test_titles_are_not_taken_for_given_names(self):
        o = eng.Overlay(7, "비밀 문서 - 메모장  [notepad]")
        self.assertFalse(o.named)
        for name, label, named in (("내 창", "내 창", True), ("비밀 문서 - 메모장", "비밀 문서 - 메모장  [notepad]", False), ("가" * 80, "가" * 60, True),
                                   (None, "비밀 문서 - 메모장  [notepad]", False)):
            o.rename(name)
            self.assertEqual((o.label, o.named), (label, named))


class MonitorTest(unittest.TestCase):
    def test_which_monitor_it_is(self):
        rects = {"D1": (0, 0, 100, 100), "D2": (100, 0, 100, 100)}
        ids = {"D1": ["A"], "D2": ["B"]}
        for mid, dev, now, want in (
                ("B", "D2", ids, "D2"), ("B", "D1", ids, "D2"),                 # 장치 이름이 바뀌어도 그 모니터를 찾는다
                ("C", "D2", ids, None),                                         # 그 자리에 다른 모니터가 있다
                ("B", "D2", {"D1": ["A"], "D2": []}, "D2"), ("", "D2", ids, "D2"),   # 고유 이름을 모르면 장치 이름으로
                ("A", "D1", {"D1": ["B", "A"]}, "D1"), ("B", "D2", {"D1": ["A", "B"]}, "D1"),      # 복제 모드
                ("", "D3", ids, None), ("", None, ids, None)):
            self.assertEqual(eng.find_monitor(mid, dev, rects, now), want, (mid, dev))


if __name__ == "__main__":
    unittest.main()
