# -*- coding: utf-8 -*-
"""망가진 설정 파일·프리셋, 조사, 프리셋의 단축키 안내, 실패한 업데이트를 되풀이하지 않기."""
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import sandbox  # noqa: E402,F401
from PySide6.QtWidgets import QApplication        # noqa: E402

from wincover import app as start, config, engine, gui, installer, updater     # noqa: E402

app = QApplication.instance() or QApplication([])


class JosaTest(unittest.TestCase):
    def test_josa(self):
        for word, pair, want in (("카카오톡 (kakaotalk.exe)", "을를", "을"), ("메모", "을를", "를"),
                                 ("영역 1", "을를", "을"), ("영역 2", "을를", "를"), ("회의용", "은는", "은"),
                                 ("obs64.exe", "을를", "을(를)"), ("", "이가", "이(가)")):
            self.assertEqual(gui.josa(word, pair), want, word)


class StrengthTest(unittest.TestCase):
    def test_only_up_close(self):
        """'가까이서만 보이기': 세기를 올릴수록 옅어지고, 끝에서는 바로 앞에서도 겨우 보인다."""
        g = [engine.near_gain(s) for s in range(101)]
        self.assertTrue(all(a > b for a, b in zip(g, g[1:])))
        self.assertTrue(g[0] > .85 and .44 < g[60] < .46 and g[100] < .035)


class SettingsFileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "settings.json")
        for name, v in (("DATA_DIR", self.dir.name), ("CFG_PATH", self.path),
                        ("LOG_PATH", os.path.join(self.dir.name, "t.log")), ("damaged", False)):
            p = mock.patch.object(config, name, v)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.dir.cleanup)

    def write(self, text):
        with io.open(self.path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_damaged_file_is_kept(self):
        self.write('{"strength": 70, "presets": {"회의": ')
        cfg = config.load()
        self.assertEqual(cfg["strength"], config.DEFAULTS["strength"])
        self.assertTrue(config.damaged)
        with io.open(self.path + ".bad", encoding="utf-8") as f:
            self.assertIn("회의", f.read())

    def test_good_and_missing_file(self):
        self.assertFalse(config.load() is None or config.damaged)
        self.write('{"strength": 70}')
        self.assertEqual(config.load()["strength"], 70)
        self.assertFalse(config.damaged or os.path.exists(self.path + ".bad"))

    def test_damaged_preset_does_not_break_the_list(self):
        bad = {"a": {"auto_apps": 5}, "b": {"panels": 3}, "c": {"title_keywords": 7}, "d": {"cover_mode": ["x"]},
               "e": {"cover_mode": "solid", "strength": 33, "targets": "x", "hotkey": 1}, "f": 9}
        self.write(json.dumps({"presets": bad, "preset_set": 1}))
        presets = config.load()["presets"]
        self.assertEqual(sorted(presets), ["a", "b", "c", "d", "e"])
        for p in presets.values():
            gui.preset_summary(p)
        self.assertEqual(presets["e"]["strength"], 33)
        self.assertNotIn("hotkey", presets["e"])

    def test_presets_saved_before(self):
        """고치지 않은 기본 프리셋은 새것과 같아지고(없어진 것으로 치지 않는다), 고친 것은 그대로다."""
        name, old = "자리를 자주 비울 때", copy.deepcopy(config.START_PRESETS)
        for p in old.values():
            del p["lock_cover"]
        old[name]["idle_after_lock"] = True
        self.write(json.dumps({"presets": old, "preset_set": 1, "idle_after_lock": True}))
        cfg = config.load()
        self.assertEqual((cfg["presets"], cfg["lock_cover"]), (config.START_PRESETS, False))
        old[name]["strength"] = 12
        self.write(json.dumps({"presets": old, "preset_set": 1}))
        p = config.load()["presets"][name]
        self.assertEqual((p["strength"], "lock_cover" in p, "idle_after_lock" in p), (12, False, False))

    def test_panel_off_state_survives(self):
        self.write(json.dumps({"panels": [{"rect": [0, 0, 9, 9], "enabled": False}, {"rect": [1, 1, 9, 9]}]}))
        self.assertEqual([p.get("enabled", True) for p in config.load()["panels"]], [False, True])


class Eng:
    sharing = panic = vanished = False
    mouse_ok = None
    away = ""

    def __init__(self):
        self.posts = []

    def post(self, *a):
        self.posts.append(a)

    def snapshot(self):
        return []

    def snapshot_ex(self):
        return []

    def covers_state(self):
        return None

    def any_on(self):
        return False


class CoreTest(unittest.TestCase):
    def setUp(self):
        for name in ("save", "log"):            # 진짜 설정·기록 파일을 건드리지 않는다
            p = mock.patch.object(config, name, lambda *_: None)
            p.start()
            self.addCleanup(p.stop)
        self.cfg = copy.deepcopy(config.DEFAULTS)
        self.core = gui.Core(self.cfg, Eng(), updater=mock.Mock())

    def test_preset_says_that_shortcuts_change(self):
        self.cfg["panic_hotkey"] = ""
        self.cfg["presets"] = {"회의": dict(config.make_preset(self.cfg), hotkey=self.cfg["hotkey"], panic_hotkey="",
                                          reveal_key="", targets=[])}
        self.assertEqual(self.core.preset_diff("회의"), [])
        self.cfg["panic_hotkey"] = "F9"
        self.assertEqual(self.core.preset_diff("회의"), ["보스 키: 화면 가리기 단축키: F9 → 없음"])

    def test_shortcut_problems(self):
        self.cfg["hotkey"] = "Ctrl+Alt+B"
        ok = self.core.hotkey_problem
        self.assertEqual([ok(t, "panic_hotkey") for t in ("Ctrl+Alt+M", "F9", "", "Ctrl+Shift+C")], [""] * 4)
        self.assertIn("가리기 켜기/끄기", ok("Ctrl+Alt+B", "panic_hotkey"))
        self.assertEqual(ok("Ctrl+Alt+B", "hotkey"), "")
        for t in (None, "Ctrl+C", "Alt+F4"):
            self.assertTrue(ok(t, "hotkey"), t)

    def test_scope(self):
        c = self.core
        for scope, blur, only in (("share", True, True), ("mine", False, False), ("both", True, False)):
            c.set_scope(scope)
            self.assertEqual((c.cfg["capture_blur"], c.cfg["capture_only_all"]), (blur, only), scope)

    def test_preset_keeps_where_to_cover(self):
        c = self.core
        c.set_scope("share")
        c.save_preset("공유만")
        self.assertEqual(c.preset_diff("공유만"), [])
        c.set_scope("mine")
        c.save_preset("나만")
        self.assertEqual(c.preset_diff("공유만"), ["가릴 화면: 내 화면만 → 공유 화면만"])
        with mock.patch.object(gui, "QMessageBox") as box, \
                mock.patch.object(gui, "confirm_capture_only", return_value=False) as ask:
            box.return_value.clickedButton.return_value = box.return_value.addButton.return_value
            self.assertFalse(c.apply_preset_confirm("공유만"))      # 경고에서 취소하면 그대로
            self.assertEqual(c.scope(), "mine")
            ask.return_value = True
            self.assertTrue(c.apply_preset_confirm("공유만"))
            self.assertEqual((c.scope(), ask.call_count), ("share", 2))
            self.assertTrue(c.undo())
            self.assertEqual(c.scope(), "mine")
            c.set_scope("share")
            self.assertTrue(c.apply_preset_confirm("나만"))
            self.assertEqual((c.scope(), ask.call_count), ("mine", 2))

    def test_old_preset_does_not_end_share_only(self):
        c = self.core
        c.cfg["presets"]["옛것"] = {"capture_blur": False, "strength": 33}
        c.set_scope("share")
        self.assertEqual(c._preset_scope("옛것"), "share")
        c.set_scope("both")
        self.assertEqual(c._preset_scope("옛것"), "mine")

    def test_failed_version_is_not_installed_again_by_itself(self):
        self.cfg["update_auto"] = True
        self.core.start_download = mock.Mock()
        self.core.manifest = mock.Mock(version=202601010000)
        self.core.try_auto_install()
        self.assertEqual(self.core.start_download.call_count, 1)
        self.cfg["update_skip"] = 202601010000
        self.core.try_auto_install()
        self.assertEqual(self.core.start_download.call_count, 1)

    def test_version_is_remembered_before_installing(self):
        c, p, said = self.core, mock.Mock(), []
        c.manifest, c.quit, c._auto_run = mock.Mock(version=7), mock.Mock(), False
        c.update_error.connect(said.append)
        c._on_inst_ready(updater.UpdateError("왜"))
        c._on_inst_ready(OSError(5, "x"))
        self.assertEqual((said, c.quit.call_count, self.cfg["update_skip"]), (["왜", "업데이트하지 못했어요"], 0, config.DEFAULTS["update_skip"]))
        c.confirm_parent = mock.Mock(isVisible=lambda: True, isMinimized=lambda: False)
        os.makedirs(config.UPDATE_DIR, exist_ok=True)
        c._on_inst_ready(p)
        self.assertEqual((c.quit.call_count, p.kill.call_count, self.cfg["update_skip"]), (1, 0, 7))
        self.assertTrue(installer.window_was_open())

    def test_failed_update_says_why(self):
        c = self.core
        c.updater = updater.Updater(url="https://a.b/c/d/releases/latest/download/version.json")
        d = gui.UpdateDialog(c, None, updater.CheckResult("none"))
        self.addCleanup(d.close)
        for result, title, body, page in ((updater.UpdateError("왜"), "업데이트하지 못했어요", "왜", True), (updater.UpdateCancelled(), "최신 버전이에요", None, False)):
            d._mode = "downloading"
            c._on_inst_ready(result)
            self.assertEqual((d.title.text(), d.body.text() if body else None, not d.btn_page.isHidden()), (title, body, page))
        d.show_failure("되돌렸어요", "이유")
        self.assertEqual((d.title.text(), d.body.text(), d.btn_page.isHidden()), ("되돌렸어요", "이유", False))
        with mock.patch.object(gui.QDesktopServices, "openUrl") as go:
            d.btn_page.click()
        self.assertEqual(go.call_args[0][0].toString(), "https://a.b/c/d/releases/latest")

    def test_update_by_itself_waits_for_the_boss_key(self):
        c = self.core
        c.manifest, self.cfg["update_auto"], c.engine.panic = mock.Mock(version=7), True, True
        with mock.patch.object(c, "start_download") as go:
            c.try_auto_install()
            c._on_engine()
            self.assertEqual((go.call_count, c.auto_pending), (0, True))
            c.engine.panic, c.engine.away = False, "screen"
            c._on_engine()
            self.assertEqual((go.call_count, c.auto_pending), (0, True))
            c.engine.away = ""
            c._on_engine()
            self.assertEqual((go.call_count, c.auto_pending), (1, False))

    def test_update_by_itself_waits_while_covering(self):
        c, p = self.core, mock.Mock()
        c.manifest, c.quit, c._auto_run = mock.Mock(version=7), mock.Mock(), True
        c.engine.snapshot_ex = lambda: [dict(id=7, uid=7, kind="window", label="메모장", enabled=True, special=None)]
        c._on_inst_ready(p)
        self.assertEqual((c.quit.call_count, p.kill.call_count, c.auto_pending, c.update_busy), (0, 1, True, False))
        self.assertEqual(self.cfg["update_skip"], config.DEFAULTS["update_skip"])
        c._on_inst_ready(updater.UpdateError("왜"))       # 켤 때마다 관리자 권한을 묻거나 하지 않게
        self.assertEqual((c.quit.call_count, self.cfg["update_skip"]), (0, 7))


class OneAtATimeTest(unittest.TestCase):
    """여러 번 켜도 하나만 뜬다. 실제 프로세스로 본다."""
    RUN = """if 1:
        import sys, time
        sys.path.insert(0, sys.argv[1])
        from PySide6.QtCore import QCoreApplication, QTimer
        from PySide6.QtNetwork import QLocalServer
        from wincover import app
        a = QCoreApplication([])
        if not app._claim(sys.argv[2], b"show"):
            print("told")
        elif sys.argv[3] == "ending":
            print("ending", flush=True); time.sleep(2)
        else:
            s, got = QLocalServer(), []
            s.newConnection.connect(lambda: got.append(s.nextPendingConnection()))
            time.sleep(0.5); s.listen(sys.argv[2]); QTimer.singleShot(5000, a.quit); a.exec(); print("first", len(got))
        """

    def run_one(self, name, how="run"):
        root = os.path.dirname(os.path.dirname(os.path.abspath(config.__file__)))
        return subprocess.Popen([sys.executable, "-c", self.RUN, root, name, how], stdout=subprocess.PIPE, encoding="utf-8")

    def test_started_at_the_same_moment(self):
        name = "WinCover-test-%d-a" % os.getpid()
        out = [p.communicate(timeout=40)[0].strip() for p in [self.run_one(name) for _ in range(6)]]
        self.assertEqual(sorted(out), ["first 5"] + ["told"] * 5)

    def test_started_while_the_last_one_ends(self):
        name = "WinCover-test-%d-b" % os.getpid()
        with self.run_one(name, "ending") as old:
            self.assertEqual(old.stdout.readline().strip(), "ending")
            t = time.monotonic()
            self.assertTrue(start._claim(name, b"show"))
            self.assertGreater(time.monotonic() - t, 1)


class HttpsTest(unittest.TestCase):
    def test_only_https(self):
        updater._need_https("https://github.com/x/y")
        for bad in ("http://github.com/x", "file:///C:/x.zip", "ftp://x/y", "HTTP://127.0.0.2/"):
            with self.assertRaises(ValueError):
                updater._need_https(bad)


class SpotTest(unittest.TestCase):
    def test_the_place_of_typing_can_be_left_out(self):
        def info(_tid, p):
            p._obj.hwndCaret, p._obj.rcCaret = 1, engine.wt.RECT(50, 10, 52, 30)
            return 1
        o = engine.Overlay(1, "t")
        with mock.patch.object(engine.user32, "GetGUIThreadInfo", info), mock.patch.object(engine.user32, "GetWindowThreadProcessId", lambda *_: 5), \
                mock.patch.object(engine.user32, "ClientToScreen", lambda *_: 1), mock.patch.object(engine.user32, "GetCursorPos", lambda _p: 1):
            for caret, want in ((True, [(0, 0), (50, 20)]), (False, [(0, 0)])):
                e = engine.Engine(dict(config.DEFAULTS, spot_mouse=True, spot_caret=caret))
                self.assertEqual(e._spots(o, (0, 0, 300, 200)), want)


if __name__ == "__main__":
    unittest.main()
