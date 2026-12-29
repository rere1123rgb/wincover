# -*- coding: utf-8 -*-
import contextlib
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from unittest import mock

import sandbox  # noqa: E402,F401
from wincover import installer as I  # noqa: E402
from wincover import updater as U  # noqa: E402
from wincover import winhttp  # noqa: E402

SHA = "a" * 64


def manifest_text(**over):
    d = {"version": 202612211530, "date": "2026.12.21", "note": "새로운 기능을 추가했어요",
         "app": {"url": "http://x/a.zip", "size": 10, "sha256": SHA}}
    d.update(over)
    return json.dumps(d)


class ParseTests(unittest.TestCase):
    def test_valid(self):
        m = U.parse_manifest(manifest_text(items=[" a ", "", 3, "b"]))
        self.assertEqual(m.version, 202612211530)
        self.assertEqual(m.note, "새로운 기능을 추가했어요")
        self.assertEqual(m.items, ["a", "b"])
        self.assertEqual(m.app.size, 10)

    def test_note_may_be_missing(self):
        for note in (None, 3, "", "  "):
            self.assertEqual(U.parse_manifest(manifest_text(note=note)).note, "")
        self.assertEqual(U.parse_manifest(manifest_text(note=" x" * 500)).note, (" x" * 500).strip()[:U.MAX_TEXT])

    def test_version_as_string(self):
        self.assertEqual(U.parse_manifest(manifest_text(version="202612211530")).version,
                         202612211530)

    def test_bad(self):
        for bad in ["", "[]", "null", "{", manifest_text(version=0), manifest_text(version="x"),
                    manifest_text(version=True), manifest_text(app=None),
                    manifest_text(app={"url": "u", "size": 0, "sha256": SHA}),
                    manifest_text(app={"url": "u", "size": 5, "sha256": "abc"}),
                    manifest_text(app={"url": "u", "size": 5, "sha256": "z" * 64}),
                    manifest_text(app={"url": "", "size": 5, "sha256": SHA}),
                    manifest_text(app={"url": "u", "size": "5", "sha256": SHA})]:
            self.assertIsNone(U.parse_manifest(bad), bad)

    def test_items_capped_and_sha_lowered(self):
        m = U.parse_manifest(manifest_text(items=[str(i) for i in range(30)],
                                           app={"url": "u", "size": 1, "sha256": "A" * 64}))
        self.assertEqual(len(m.items), U.MAX_ITEMS)
        self.assertEqual(m.app.sha256, "a" * 64)

    def test_version_compare(self):
        m = U.parse_manifest(manifest_text())
        self.assertTrue(m.is_newer_than(202612010000))
        self.assertFalse(m.is_newer_than(202612211530))
        self.assertFalse(m.is_newer_than(202701010000))
        self.assertFalse(m.is_newer_than(0))   # 개발용 빌드


class _Handler(http.server.BaseHTTPRequestHandler):
    routes = {}
    cuts = []           # 요청마다 이만큼 보내고 (끊기, 멈추기) 를 한다. 다 쓰면 끝까지 보낸다
    ranges = True       # 이어 보내 주는 서버인가
    asked = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        body = self.routes.get(self.path)
        if body is None:
            self.send_error(404)
            return
        want = self.headers.get("Range")
        self.asked.append(want)
        if want and self.ranges:
            body = body[int(want[6:-1]):]
        self.send_response(206 if want and self.ranges else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        step = 8192
        n, how = self.cuts.pop(0) if self.cuts else (len(body), "")
        try:
            for i in range(0, n, step):
                self.wfile.write(body[i:min(i + step, n)])
                time.sleep(0.001)
            if how == "hang":
                time.sleep(1.5)
        except OSError:
            pass   # client cancelled


class ServerCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data = os.urandom(300000)
        _Handler.routes, _Handler.cuts, _Handler.ranges, _Handler.asked = {"/a.zip": self.data}, [], True, []

    def pkg(self, **kw):
        d = dict(url=self.base + "/a.zip", size=len(self.data),
                 sha256=hashlib.sha256(self.data).hexdigest())
        d.update(kw)
        return U.Package(**d)

    def upd(self, **kw):
        return U.Updater(build=202601010000, url=self.base + "/version.json",
                         work_dir=self.tmp, **kw)


class DownloadTests(ServerCase):
    def test_ok_with_progress(self):
        seen = []
        path = self.upd().download(self.pkg(), on_progress=seen.append)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(seen[-1], len(self.data))
        self.assertFalse(os.path.exists(path + ".part"))

    def test_size_mismatch(self):
        for size in (len(self.data) - 1, len(self.data) + 1):
            with self.assertRaises(U.UpdateError):
                self.upd().download(self.pkg(size=size))
            self.assertEqual([f for f in os.listdir(self.tmp) if f.startswith("WinCover-app")], [])

    def test_sha_mismatch(self):
        with self.assertRaises(U.UpdateError) as cm:
            self.upd().download(self.pkg(sha256="0" * 64))
        self.assertIn("손상", str(cm.exception))
        self.assertEqual(os.listdir(self.tmp), [])

    def test_http_404(self):
        with self.assertRaises(U.UpdateError) as cm:
            self.upd().download(self.pkg(url=self.base + "/none.zip"))
        self.assertIn("404", str(cm.exception))

    def test_reuse_existing(self):
        u = self.upd()
        path = u.download(self.pkg())
        _Handler.routes = {}            # 서버에서 못 받게 한 뒤에도 재사용돼야 한다
        seen = []
        self.assertEqual(u.download(self.pkg(), on_progress=seen.append), path)
        self.assertEqual(seen, [len(self.data)])

    def test_corrupt_existing_is_redownloaded(self):
        u = self.upd()
        path = u.download(self.pkg())
        with open(path, "wb") as f:
            f.write(b"junk")
        self.assertEqual(u.download(self.pkg()), path)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.data)

    def test_cancel(self):
        n = []

        def cancelled():
            n.append(1)
            return len(n) > 3
        with self.assertRaises(U.UpdateCancelled):
            self.upd().download(self.pkg(), cancelled=cancelled)
        self.assertEqual(os.listdir(self.tmp), [])

    def test_unreachable(self):
        with self.assertRaises(U.UpdateError):
            self.upd().download(self.pkg(url="http://127.0.0.1:1/a.zip"))

    def test_goes_on_after_a_break_or_a_pause(self):
        _Handler.cuts = [(100000, "cut"), (50000, "hang")]
        path = self.upd(io_timeout=0.3).download(self.pkg())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(len(_Handler.asked), 3)
        self.assertIsNone(_Handler.asked[0])
        a, b = (int(r[6:-1]) for r in _Handler.asked[1:])
        self.assertTrue(0 < a <= 100000 and a <= b <= a + 50000, (a, b))
        self.assertEqual([f for f in os.listdir(self.tmp) if f.endswith(".part")], [])

    def test_starts_again_when_the_server_cannot_go_on(self):
        _Handler.cuts, _Handler.ranges = [(100000, "cut")], False
        path = self.upd().download(self.pkg())
        with open(path, "rb") as f:
            self.assertEqual(f.read(), self.data)

    def test_bad_certificate(self):
        with mock.patch.object(winhttp, "Response", side_effect=winhttp.NetError(winhttp.SECURE_FAILURE)), \
                self.assertRaises(U.UpdateError) as cm:
            self.upd().download(self.pkg())
        self.assertEqual(str(cm.exception), U.CERT_FAIL_REASON)

    def test_disk_full(self):
        with mock.patch.object(U.os, "replace", side_effect=OSError(28, "No space left on device")), \
                self.assertRaises(U.UpdateError) as cm:
            self.upd().download(self.pkg())
        self.assertIn("디스크", str(cm.exception))

    def test_gives_up_in_the_end(self):
        _Handler.cuts = [(100000, "cut")] + [(0, "cut")] * 50
        t = time.monotonic()
        with self.assertRaises(U.UpdateError) as cm:
            self.upd(stall_timeout=1.5).download(self.pkg())
        self.assertIn("끊겼", str(cm.exception))
        self.assertLess(time.monotonic() - t, 5)
        self.assertEqual([f for f in os.listdir(self.tmp) if f != "update.log"], [])


class CheckTests(ServerCase):
    def frozen(self):
        p = mock.patch.object(sys, "frozen", True, create=True)
        p.start()
        self.addCleanup(p.stop)

    def test_disabled_when_not_frozen(self):
        self.assertFalse(self.upd().enabled)
        self.assertEqual(self.upd().check().kind, "disabled")

    def test_disabled_without_url_or_build(self):
        self.frozen()
        self.assertFalse(U.Updater(build=1, url="", work_dir=self.tmp).enabled)
        self.assertFalse(U.Updater(build=0, url="http://x", work_dir=self.tmp).enabled)
        self.assertTrue(self.upd().enabled)

    def test_available_and_none(self):
        self.frozen()
        _Handler.routes = {"/version.json": manifest_text().encode("utf-8")}
        r = self.upd().check()
        self.assertEqual(r.kind, "available")
        self.assertEqual(r.manifest.version, 202612211530)
        u = U.Updater(build=202612211530, url=self.base + "/version.json",
                      work_dir=self.tmp)
        self.assertEqual(u.check().kind, "none")

    def test_failed(self):
        self.frozen()
        self.assertEqual(self.upd().check().kind, "failed")        # 404
        _Handler.routes = {"/version.json": b"not json"}
        self.assertEqual(self.upd().check().kind, "failed")
        u = U.Updater(build=1, url="http://127.0.0.1:1/v.json", work_dir=self.tmp)
        self.assertEqual(u.check().kind, "failed")

    def test_only_from_safe_addresses(self):
        self.frozen()
        u = U.Updater(build=1, url="http://example.com/v.json", work_dir=self.tmp)
        with mock.patch.object(winhttp, "Response") as r:
            self.assertEqual(u.check().kind, "failed")
        r.assert_not_called()
        moved = mock.Mock(status=200, url="http://example.com/v.json")
        with mock.patch.object(winhttp, "Response", return_value=moved):        # 받는 도중에 다른 곳으로 넘겨졌다
            self.assertEqual(self.upd().check().kind, "failed")
        moved.close.assert_called_once()

    def test_bad_certificate(self):
        self.frozen()
        with mock.patch.object(winhttp, "Response", side_effect=winhttp.NetError(winhttp.SECURE_FAILURE)):
            r = self.upd().check()
        self.assertEqual((r.kind, r.reason), ("failed", U.CERT_FAIL_REASON))


class ResponseTests(ServerCase):
    def get(self, path="/a.zip", start=0):
        r = winhttp.Response(self.base + path, 5, start)
        self.addCleanup(r.close)
        return r

    def test_whole_and_part(self):
        for start in (0, 299000):
            r, got = self.get(start=start), b""
            self.assertEqual((r.status, r.left, r.url), (206 if start else 200, 300000 - start, self.base + "/a.zip"))
            while True:
                chunk = r.read(4096)
                if not chunk:
                    break
                got += chunk
            self.assertEqual((got, r.left), (self.data[start:], 0))

    def test_not_found(self):
        self.assertEqual(self.get("/none").status, 404)

    def test_nobody_there(self):
        with self.assertRaises(winhttp.NetError):
            winhttp.Response("http://127.0.0.1:1/", 5)


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _tree(root):
    """폴더 안 파일을 {상대경로: 내용} 으로."""
    out = {}
    for d, _, fs in os.walk(root):
        for fn in fs:
            p = os.path.join(d, fn)
            out[os.path.relpath(p, root).replace("\\", "/")] = _read(p)
    return out


def _zip(path, entries):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)


def _held_open_alone(path):
    """다른 쪽은 읽지도 못하게 연다."""
    return _held_open(path, 0)


@contextlib.contextmanager
def _held_open(path, share=1):
    """파일을 읽기만 공유하고 연다(다른 쪽의 쓰기·삭제는 막힘)."""
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = ctypes.c_void_p
    k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                              ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.CreateFileW(path, 0x80000000, share, None, 3, 0x80, None)   # GENERIC_READ, SHARE_READ, OPEN_EXISTING
    if h in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_last_error(), "CreateFileW")
    try:
        yield
    finally:
        k.CloseHandle(h)


class _Base(unittest.TestCase):
    """프로그램 대신 글 몇 자가 든 파일로 바꿔 본다."""
    NEW = {"WinCover/WinCover.exe": "new exe", "WinCover/_internal/keep.dll": "new keep",
           "WinCover/_internal/added.dll": "added", "WinCover/guide.txt": "g"}
    OLD = {"WinCover.exe": b"old exe", "_internal/keep.dll": b"old keep", "_internal/stale.dll": b"old stale"}
    AFTER = {"WinCover.exe": b"new exe", "_internal/keep.dll": b"new keep", "_internal/added.dll": b"added", "guide.txt": b"g"}

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wc_inst_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work, self.dest = os.path.join(self.tmp, "work"), os.path.join(self.tmp, "한글 폴더", "app")
        os.makedirs(self.work)
        for n, data in self.OLD.items():
            _write(os.path.join(self.dest, n), data)
        self.exe = os.path.join(self.dest, "WinCover.exe")
        self.zip = os.path.join(self.work, U.ZIP_NAME)
        self.u = U.Updater(build=1, url="", work_dir=self.work)

    def inst(self, entries=None, exe=None, pid=999999):
        if entries:
            _zip(self.zip, entries)
        i = I.Install(exe or self.exe, pid, self.work, self.u.unpack(self.zip))
        i.files.seconds = 0             # 기다리지 않고 바로 포기
        return i

    def tree(self):
        return _tree(self.dest)


class ChangeFilesTests(_Base):
    def test_all_new(self):
        _write(os.path.join(self.dest, "my notes.txt"), "mine")
        _write(os.path.join(self.dest, "mydir", "a.cfg"), "cfg")
        i = self.inst(self.NEW)
        self.assertEqual(i.change(), I.DONE)
        self.assertTrue(i.files.clean())
        self.assertEqual(self.tree(), dict(self.AFTER, **{"my notes.txt": b"mine", "mydir/a.cfg": b"cfg"}))
        self.assertEqual(int(_read(I.ready_path(self.work))), os.getpid())

    def test_old_files_stay_until_the_old_version_ends(self):
        i = self.inst(self.NEW, pid=os.getpid())
        self.assertEqual(i.change(seconds=0), I.NOT_BEGUN)
        self.assertEqual(self.tree(), self.OLD)

    def test_waits_for_the_old_version(self):
        """파일 고르는 창을 열어 둔 채라 늦게 끝나도 이어서 설치한다. 쓰던 쪽이 그만두기로 했으면(ready 를 지웠으면) 그만둔다."""
        ready, left = I.ready_path(self.work), [5]

        def alive(_pid):
            left[0] -= 1
            return left[0] > 0
        with mock.patch.object(I, "alive", alive), mock.patch.object(I.time, "sleep"):
            i = self.inst(self.NEW)
            self.assertEqual(i.change(), I.DONE)
        self.assertEqual(i.undo(), I.DONE)
        I.drop(os.path.join(self.dest, "guide.txt"))
        threading.Timer(0.5, lambda: I.drop(ready)).start()
        self.assertEqual(self.inst(self.NEW, pid=os.getpid()).change(), I.NOT_BEGUN)
        self.assertEqual(self.tree(), self.OLD)

    def test_waiting_for_a_file_in_use(self):
        """붙들려 있는 파일을 기다리는 동안에도 실행 파일은 거의 늘 제자리에 있다."""
        i, seen, held, stop = self.inst(self.NEW), [], threading.Event(), threading.Event()
        i.files.seconds = 20

        def hold():
            with _held_open(os.path.join(self.dest, "_internal", "keep.dll")):
                held.set()
                time.sleep(1.5)

        def look():
            while not stop.is_set():
                seen.append(os.path.exists(self.exe))
                time.sleep(0.001)
        i.files.put(i.pkg)
        threading.Thread(target=hold, daemon=True).start()
        held.wait()
        looking = threading.Thread(target=look, daemon=True)
        looking.start()
        try:
            i.files.turn()
        finally:
            stop.set()
            looking.join()
        self.assertGreater(len(seen), 30)
        self.assertLess(seen.count(False), len(seen) * 0.1, (seen.count(False), len(seen)))
        i.files.clean()
        self.assertEqual(self.tree(), {k: v for k, v in self.AFTER.items() if k != "guide.txt"})

    def test_new_files_are_ready_to_be_renamed(self):
        """새 파일을 붙들고 있는 프로그램이 있으면, 쓰던 버전이 켜져 있는 동안 그만둔다."""
        i, real = self.inst(self.NEW), I._rename

        def rename(a, b, seconds=20):
            if ".try" in b:
                raise PermissionError(5, "held")
            return real(a, b, seconds)
        with mock.patch.object(I, "_rename", rename):
            self.assertEqual(i.change(), I.NOT_BEGUN)
        self.assertEqual(self.tree(), self.OLD)

    def test_stops_with_the_one_that_asked(self):
        """관리자 권한으로 따로 도는 쪽은, 일을 맡긴 쪽이 끝나면 기다리지 않고 그만둔다."""
        i = self.inst(self.NEW, pid=os.getpid())
        i.outer = 999999
        self.assertEqual(i.change(), I.NOT_BEGUN)
        self.assertEqual(self.tree(), self.OLD)
        with mock.patch.dict(I.MODES, {"--install-files": lambda x: (x.exe, x.pid, x.work, x.outer)}):
            self.assertEqual(I.main(["--install-files", "a.exe", "7", "w", "9"]), ("a.exe", 7, "w", 9))
            self.assertEqual(I.main(["--install-files", "a.exe", "7", "w"]), ("a.exe", 7, "w", 0))
        with mock.patch.object(I, "run_and_wait") as run:
            i.as_admin("--install-files")
        self.assertEqual(run.call_args[0], ("runas", "--install-files", i.exe, i.pid, i.work, os.getpid()))

    def test_call_off(self):
        _write(os.path.join(self.dest, "_internal.new", "x.dll"))
        _write(I.ready_path(self.work), "1")
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        I.call_off(p, self.exe, self.work)
        self.assertEqual((p.poll(), os.path.exists(I.ready_path(self.work)), self.tree()), (1, False, self.OLD))

    def test_exe_under_another_name(self):
        own = os.path.join(self.dest, "내 가리개.exe")
        os.rename(self.exe, own)
        i = self.inst(self.NEW, exe=own)
        self.assertEqual(i.change(), I.DONE)
        i.files.clean()
        want = dict(self.AFTER)
        want["내 가리개.exe"] = want.pop("WinCover.exe")
        self.assertEqual(self.tree(), want)

    def test_a_file_in_use_changes_nothing(self):
        for held in ("_internal/keep.dll", "WinCover.exe"):
            i = self.inst(self.NEW)
            with _held_open(os.path.join(self.dest, held)):
                self.assertEqual(i.change(), I.UNDONE, held)
            self.assertEqual(self.tree(), self.OLD, held)

    def test_left_over_of_an_earlier_update(self):
        for n in ("_internal.old/x.dll", "_internal.new/x.dll", "_internal.bad/x.dll", "WinCover.exe.old", "WinCover.exe.new"):
            _write(os.path.join(self.dest, n))
        os.chmod(os.path.join(self.dest, "_internal.bad", "x.dll"), 0o444)     # 읽기 전용이어도 지운다
        i = self.inst(self.NEW)
        with _held_open(os.path.join(self.dest, "_internal.old", "x.dll")):
            self.assertEqual(i.change(), I.DONE)        # 지난번 것이 안 지워져도 설치한다
            self.assertFalse(i.files.clean())
            self.assertEqual(self.tree(), dict(self.AFTER, **{"_internal.old/x.dll": b"x"}))
            again = self.inst(self.NEW)
            self.assertEqual((again.change(), again.undo()), (I.DONE, I.DONE))
            self.assertEqual(self.tree(), dict(self.AFTER, **{"_internal.old/x.dll": b"x"}))
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(sys, "executable", self.exe):
            self.u.clean_up()
            self.assertIn("_internal.old/x.dll", self.tree())       # 새 버전이 뜬 것을 보기 전에는 그대로 둔다
            _write(I.started_path(self.work))
            I.drop(I.ready_path(self.work))
            self.u.clean_up()
        self.assertEqual(self.tree(), self.AFTER)

    def test_only_our_own_left_overs(self):
        keep = ("WinCover.exe.older", "_internal.old2/a", "WinCover.exe.old-x", "my.old", "_internal-old/a")
        for n in keep + ("WinCover.exe.old-12", "_internal.new-12/a"):
            _write(os.path.join(self.dest, n))
        self.assertTrue(I.Files(self.exe).clean())
        self.assertEqual(sorted(set(self.tree()) - set(self.OLD)), sorted(keep))

    def test_says_why(self):
        full, held = OSError(28, "full"), os.path.join(self.dest, "_internal", "keep.dll")
        for e, text in ((full, "디스크 공간"), (OSError(5, "x"), "오류 5"), (PermissionError(13, "x"), "다른 프로그램")):
            i = self.inst(self.NEW)
            with mock.patch.object(I.shutil, "copy2", side_effect=e):
                self.assertEqual(i.run(), 1)
            self.assertIn(text, I.why(self.work))
            self.assertEqual((I.why(self.work), self.tree()), ("", self.OLD))
        p = subprocess.Popen([sys.executable, "-c", "import sys; f = open(sys.argv[1]); print(1, flush=True); sys.stdin.read()", held],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(p.communicate)
        p.stdout.readline()
        i = self.inst(self.NEW)
        self.assertEqual(i.change(), I.UNDONE)
        self.assertRegex(I.why(self.work), r"쓰고 있어요: .*[Pp]ython")
        i.files.writable, i.as_admin = lambda: False, lambda _mode: I.NOT_BEGUN
        i.run()
        self.assertIn("관리자 권한", I.why(self.work))

    def test_a_file_held_for_a_moment(self):
        i = self.inst(self.NEW)
        i.files.seconds, held = 10, threading.Event()

        def hold():
            with _held_open_alone(os.path.join(i.pkg, "_internal", "keep.dll")):
                held.set()
                time.sleep(1)
        threading.Thread(target=hold, daemon=True).start()
        self.assertTrue(held.wait(5))
        self.assertEqual(i.change(), I.DONE)

    def test_back(self):
        i = self.inst(self.NEW)
        i.change()
        self.assertEqual(i.undo(), I.DONE)
        self.assertEqual({k: v for k, v in self.tree().items() if k != "guide.txt"}, self.OLD)

    def test_bad_package(self):
        for gone in ("WinCover/WinCover.exe", "WinCover/_internal/"):
            with self.assertRaises(U.UpdateError):
                self.inst({k: v for k, v in self.NEW.items() if not k.startswith(gone)})

    def test_result_of_the_whole_install(self):
        for starts, code, after in ((True, 0, self.AFTER), (False, 1, self.OLD)):
            i = self.inst(self.NEW)
            i.runs, i.start = mock.Mock(return_value=starts), mock.Mock()
            self.assertEqual(i.run(), code)
            self.assertEqual({k: v for k, v in self.tree().items() if starts or k != "guide.txt"}, after)
            self.assertEqual(i.start.call_args_list, [] if starts else [mock.call("--update-failed")])
            for n, data in self.OLD.items():
                _write(os.path.join(self.dest, n), data)
            I.drop(os.path.join(self.dest, "_internal", "added.dll"))

    def test_old_version_goes_on_when_files_cannot_be_put(self):
        i = self.inst(self.NEW)
        i.start = mock.Mock()
        with mock.patch.object(I.shutil, "copytree", side_effect=OSError(28, "full")):
            self.assertEqual(i.run(), 1)
        i.start.assert_not_called()
        self.assertFalse(os.path.exists(I.ready_path(self.work)))
        self.assertEqual(self.tree(), self.OLD)

    def test_folder_of_the_administrator(self):
        i = self.inst(self.NEW)
        i.files.writable, i.start = lambda: False, mock.Mock()
        for rc, starts, asked, started in ((I.NOT_BEGUN, None, 1, 0), (I.UNDONE, None, 1, 1), (I.DONE, True, 1, 0), (I.DONE, False, 2, 1)):
            i.as_admin, i.runs = mock.Mock(return_value=rc), lambda: starts
            i.start.reset_mock()
            i.run()
            self.assertEqual((i.as_admin.call_count, i.start.call_count), (asked, started), rc)


class StartTests(_Base):
    """새 버전이 떴는지 알아보기: 진짜 프로세스로."""

    def runs(self, code, seconds=20):
        i = I.Install(self.exe, 1, self.work, self.dest)
        mark = I.started_path(self.work)
        i.start = lambda arg: subprocess.Popen([sys.executable, "-c", code, mark])
        with mock.patch.object(I, "START_SECONDS", seconds):
            t = time.monotonic()
            return i.runs(), time.monotonic() - t

    def test_starts(self):
        self.assertTrue(self.runs("import sys, time; open(sys.argv[1], 'w').close(); time.sleep(3)")[0])

    def test_crashes(self):
        ok, took = self.runs("import sys; sys.exit(1)")
        self.assertFalse(ok)
        self.assertLess(took, 10)

    def test_hangs(self):
        self.assertFalse(self.runs("import time; time.sleep(60)", seconds=1)[0])

    def test_user_started_it_meanwhile(self):
        threading.Timer(1.5, lambda: open(I.started_path(self.work), "w").close()).start()
        self.assertTrue(self.runs("pass")[0])

    def test_window_comes_back(self):
        self.assertFalse(I.window_was_open(self.work))
        I.keep_window(True, self.work)
        self.assertEqual([I.window_was_open(self.work) for _ in range(2)], [True, False])     # 한 번만
        I.keep_window(True, self.work)
        I.keep_window(False, self.work)
        self.assertFalse(I.window_was_open(self.work))

    def test_busy(self):
        self.assertFalse(I.busy(self.work))
        ready = I.ready_path(self.work)
        for text, age, want in ((str(os.getpid()), 0, True), (str(os.getpid()), 900, False), ("999999", 0, False), ("x", 0, False)):
            _write(ready, text)
            os.utime(ready, (time.time() - age,) * 2)
            self.assertEqual(I.busy(self.work), want, (text, age))

    def test_programs_started_from_the_old_file_are_ended(self):
        exe = os.path.join(self.dest, "WinCover.exe")
        shutil.copy(os.path.join(os.environ["SystemRoot"], "System32", "PING.EXE"), exe)
        run = lambda: subprocess.Popen([exe, "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL)  # noqa: E731
        a, b = run(), run()
        self.assertEqual(sorted(I.running_from(exe)), sorted([a.pid, b.pid]))
        i = self.inst(self.NEW)
        with mock.patch.object(I, "end_all", side_effect=lambda *x, seconds=0, real=I.end_all: real(*x)):
            self.assertEqual(i.change(), I.DONE)
        self.assertEqual((I.running_from(exe, exe + i.files.old), a.wait(1), b.wait(1)), ([], 1, 1))
        self.assertTrue(i.files.clean())
        self.assertEqual(self.tree(), self.AFTER)

    def test_run_and_wait(self):
        with mock.patch.object(sys, "executable", sys.executable.replace("python.exe", "pythonw.exe")):
            self.assertEqual(I.run_and_wait("open", "-c", "import sys; sys.exit(2)"), 2)


class HandOverTests(_Base):
    def launch(self, code, **kw):
        _zip(self.zip, self.NEW)
        real = subprocess.Popen
        seen = []

        def popen(args, **k):
            seen.append(args)
            return real([sys.executable, "-c", code, I.ready_path(self.work)], cwd=k["cwd"], env=k["env"])
        with mock.patch.object(U.subprocess, "Popen", popen):
            try:
                return self.u.launch_installer(self.zip, exe=self.exe, pid=7, **kw)
            finally:
                self.assertEqual(seen, [[os.path.join(self.work, "stage", "WinCover", "WinCover.exe"), "--install", self.exe, "7", self.work]])

    def test_ready(self):
        p = self.launch("import sys, time; time.sleep(.5); open(sys.argv[1], 'w').close(); time.sleep(20)")
        self.assertIsNone(p.poll())
        p.kill()
        p.wait()
        self.u.clean_up()
        self.assertEqual([n for n in os.listdir(self.work) if n in ("stage", U.ZIP_NAME)], [])

    def test_not_ready(self):
        for code, seconds in (("import sys; sys.exit(1)", 20), ("import time; time.sleep(60)", 1)):
            with self.assertRaises(U.UpdateError) as e:
                self.launch(code, timeout=seconds)
            self.assertIn("실행되지" if seconds > 1 else "오래", str(e.exception))
        with self.assertRaisesRegex(U.UpdateError, "^이유$"):
            self.launch("import os, sys; open(os.path.join(os.path.dirname(sys.argv[1]), 'why.txt'), 'w', encoding='utf-8').write('이유'); sys.exit(1)")
        for number, text in ((225, "막았어요"), (5, "실행되지")):
            with mock.patch.object(U.subprocess, "Popen", side_effect=OSError(22, "x", None, number)), self.assertRaisesRegex(U.UpdateError, text):
                self.u.launch_installer(self.zip, exe=self.exe, pid=7)

    def test_page(self):
        self.assertEqual([U.Updater(url=u).page() for u in ("https://a.b/c/d/releases/latest/download/version.json", "https://a.b/version.json", "")],
                         ["https://a.b/c/d/releases/latest", "", ""])

    def test_download_is_kept_until_it_is_installed(self):
        _zip(self.zip, self.NEW)
        self.u.clean_up()
        self.assertTrue(os.path.exists(self.zip))


def _helper_source():
    """build_release.ps1 의 @' ... '@ 사이 도우미 파이썬."""
    with open(os.path.join(ROOT, "build_release.ps1"), encoding="utf-8-sig") as f:
        text = f.read()
    m = re.search(r"@'\r?\n(.*?)\r?\n'@", text, re.S)
    assert m, "helper not found"
    return m.group(1)


class PackagingTests(_Base):
    """zip 모양(WinCover\\ 한 폴더)과 그 zip 으로 업데이트가 되는지."""

    GUIDE = "압축을 먼저 푼 뒤 WinCover.exe를 실행하세요.txt"

    def make_zip(self):
        app = os.path.join(self.tmp, "dist", "WinCover")
        _write(os.path.join(app, "WinCover.exe"), "new exe")
        _write(os.path.join(app, "_internal", "keep.dll"), "new keep")
        _write(os.path.join(app, "_internal", "sub", "x.pyd"), "pyd")
        _write(os.path.join(app, self.GUIDE), "guide")
        helper = os.path.join(self.tmp, "helper.py")
        with open(helper, "w", encoding="utf-8", newline="\n") as f:
            f.write(_helper_source())
        r = subprocess.run([sys.executable, "-I", helper, "zip", app, self.zip],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        return app

    def test_entry_names_and_utf8_flag(self):
        self.make_zip()
        with zipfile.ZipFile(self.zip) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            self.assertEqual(set(n.split("/")[0] for n in names), {"WinCover"})
            self.assertIn("WinCover/WinCover.exe", names)
            self.assertIn("WinCover/_internal/sub/x.pyd", names)
            guide = [i for i in infos if i.filename == "WinCover/" + self.GUIDE]
            self.assertEqual(len(guide), 1)                    # 한글 이름이 깨지지 않음
            self.assertTrue(guide[0].flag_bits & 0x800)        # UTF-8 표시
            self.assertEqual(z.read(guide[0]), b"guide")

    def test_zip_without_exe_is_refused(self):
        app = os.path.join(self.tmp, "dist2", "WinCover")
        _write(os.path.join(app, "other.txt"), "x")
        helper = os.path.join(self.tmp, "helper.py")
        with open(helper, "w", encoding="utf-8", newline="\n") as f:
            f.write(_helper_source())
        r = subprocess.run([sys.executable, "-I", helper, "zip", app, self.zip],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        self.assertEqual(r.returncode, 3)

    def test_updater_accepts_the_zip(self):
        self.make_zip()
        i = self.inst()
        self.assertEqual(i.change(), I.DONE)
        t = self.tree()
        self.assertEqual(t["WinCover.exe"], b"new exe")
        self.assertEqual(t["_internal/sub/x.pyd"], b"pyd")
        self.assertEqual(t[self.GUIDE], b"guide")
        self.assertNotIn("_internal/stale.dll", t)

    def test_guide_file_shipped(self):
        p = os.path.join(ROOT, "release", self.GUIDE)
        data = _read(p)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(data.count(b"\n"), data.count(b"\r\n"))
        self.assertIn("압축을 먼저 풀어 주세요", data.decode("utf-8-sig"))

    def test_build_script_stays_ascii(self):
        data = _read(os.path.join(ROOT, "build_release.ps1"))
        if data.startswith(b"\xef\xbb\xbf"):
            data = data[3:]
        data.decode("ascii")


if __name__ == "__main__":
    unittest.main()
