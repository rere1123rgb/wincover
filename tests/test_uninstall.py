# -*- coding: utf-8 -*-
"""제거, 닫으면 종료하기, 항상 관리자 권한으로 실행."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_lock import Base, app      # noqa: E402
from wincover import app as main, config, gui, uninstall      # noqa: E402


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)

    def program(self, *more):
        folder = os.path.join(self.base, "창 가리기 & (1) ^! 100%")
        os.makedirs(os.path.join(folder, "_internal", "안"))
        exe = os.path.join(folder, "WinCover.exe")
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
        for n in (os.path.join("_internal", "안", "글.txt"), *uninstall.GUIDES, *more):
            open(os.path.join(folder, n), "w").close()
        return folder, exe

    def run_it(self, folder, exe):
        p = subprocess.Popen([exe, "-n", "3", "127.0.0.1"], stdout=subprocess.DEVNULL)
        with mock.patch.dict(os.environ, {"PATH": ""}):
            self.assertTrue(uninstall.begin(exe))
        time.sleep(0.7)
        self.assertTrue(os.path.exists(exe) and os.path.isdir(os.path.join(folder, "_internal")))       # 켜져 있는 동안에는 그대로
        p.wait()
        end = time.monotonic() + 15
        while os.path.exists(os.path.join(folder, "_internal")) and time.monotonic() < end:
            time.sleep(0.1)
        time.sleep(0.5)

    def test_all_gone(self):
        folder, exe = self.program()
        self.run_it(folder, exe)
        self.assertFalse(os.path.exists(folder))

    def test_other_files_stay(self):
        folder, exe = self.program("내 파일.txt")
        self.run_it(folder, exe)
        self.assertEqual(os.listdir(folder), ["내 파일.txt"])

    def test_not_from_source(self):
        self.assertFalse(uninstall.possible())


class AskTest(Base):
    def setUp(self):
        super().setUp()
        self.begun, self.quits = [], []
        for name, what in (("begin", lambda: self.begun.append(1) or True),):
            p = mock.patch.object(gui.uninstall, name, what)
            p.start()
            self.addCleanup(p.stop)
        self.core.quit = lambda: self.quits.append(1)

    def test_asks_first(self):
        for said, want in (((False, False), None), ((True, False), False), ((True, True), True)):
            with mock.patch.object(gui, "ask", lambda *a, **k: said):
                self.core.ask_uninstall()
            self.assertEqual((self.core.removing, len(self.begun), len(self.quits)), (want, *[0 if want is None else 1 if want is False else 2] * 2))

    def test_password_and_refusal(self):
        self.lock()
        self.answers()
        self.core.ask_uninstall()
        self.assertEqual((self.asked, self.begun), (1, []))
        self.cfg["password"] = ""
        with mock.patch.object(gui, "ask", lambda *a, **k: (True, True)), mock.patch.object(gui.uninstall, "begin", lambda: False), \
                mock.patch.object(gui, "tell", lambda *a, **k: None):
            self.core.ask_uninstall()
        self.assertEqual((self.core.removing, self.quits), (None, []))       # 권한을 못 얻으면 그대로 쓴다

    def test_closing_the_window(self):
        win = gui.MainWindow(self.core)
        self.addCleanup(win.deleteLater)
        asked = []
        self.core.ask_quit = lambda parent=None: asked.append(1)
        for on, want in ((False, 0), (True, 1)):
            self.core.set_option("close_quits", on)
            win.show()
            win.close()
            app.processEvents()
            self.assertEqual((len(asked), win.isVisible()), (want, on))
        win.hide()


class AdminTest(unittest.TestCase):
    def elevate(self, argv, rc=42, admin=False):
        self.run = mock.Mock(return_value=rc)
        with mock.patch("wincover.win.is_admin", lambda: admin), mock.patch.object(main.ctypes.windll.shell32, "ShellExecuteW", self.run):
            return main._elevate(argv)

    def test_elevate(self):
        self.assertTrue(self.elevate(["--tray", "--wait-pid", "12"]))
        verb, args = self.run.call_args[0][1], self.run.call_args[0][3]
        self.assertEqual(verb, "runas")
        self.assertTrue(args.endswith("--tray --elevated --wait-pid %d" % os.getpid()), args)
        self.assertFalse(self.elevate([], rc=5))            # 거절했다
        self.assertFalse(self.elevate([], admin=True))
        self.assertFalse(self.run.called)

    def test_only_here(self):
        self.assertIn("as_admin", config.LOCAL_KEYS)


if __name__ == "__main__":
    unittest.main()
