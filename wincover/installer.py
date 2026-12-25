# -*- coding: utf-8 -*-
"""새 버전으로 바꾸기(Qt 없음). 받아서 풀어 놓은 새 버전이 스스로 설치한다.
그래서 여기를 고치면 옛 버전에서 올라오는 사람도 고친 방법으로 설치된다.

  쓰던 버전  새 버전을 work\\stage 에 풀고 그 WinCover.exe --install <쓰던 exe> <내 번호> <work> 를 켠다.
             work\\ready 가 생기면 끝난다. 생기지 않고 설치하는 쪽이 끝나면 그대로 계속 쓴다.
  새 버전    쓰던 폴더에 새 파일을 다른 이름(.new)으로 다 갖다 놓고 ready 를 적는다
             -> 쓰던 버전이 끝나면 이름만 바꾼다(모두 바뀌거나 하나도 안 바뀐다) -> 새 것을 켠다
             -> 잘 떴다는 표시(started.ok)가 안 생기면 이름을 되돌리고 쓰던 것을 다시 켠다.

쓰던 폴더에 쓸 권한이 없으면 파일을 바꾸는 일만 관리자 권한으로 한다(--install-files). 켜는 것은 원래 권한으로.
--install 의 인자와 ready·started.ok 는 이미 나간 버전이 쓰므로 뜻을 바꾸지 말 것.
"""
import ctypes
import ctypes.wintypes as wt
import os
import shutil
import subprocess
import sys
import time

from . import config

EXE_NAME = "WinCover.exe"
LIB = "_internal"
START_SECONDS = 120         # 새 버전이 이 안에 안 뜨면 되돌린다
WAIT_SECONDS = 12 * 3600    # 쓰던 버전이 끝나기를 이만큼까지 기다린다. 파일 고르는 창이 열려 있으면 그것을 닫아야 끝난다
DONE, NOT_BEGUN, UNDONE = 0, 1, 2       # 바꿨다 / 쓰던 버전이 아직 켜져 있을 때 그만뒀다 / 끝난 뒤에 못 바꿨다(파일은 그대로)

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
kernel32.GetExitCodeProcess.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]


def ready_path(work):
    return os.path.join(work, "ready")


def started_path(work):
    return os.path.join(work, "started.ok")


def window_path(work):
    return os.path.join(work, "window.open")


def keep_window(shown, work=None):
    """끝내기 직전에: 창을 보고 있었는지 적어 둔다. 다시 켜진 쪽이 window_was_open() 으로 보고 창도 다시 연다."""
    path = window_path(work or config.UPDATE_DIR)
    drop(path)
    if shown:
        try:
            with open(path, "w", encoding="ascii") as f:
                f.write("1")
        except OSError:
            pass


def window_was_open(work=None):
    path = window_path(work or config.UPDATE_DIR)
    return os.path.exists(path) and drop(path)


def alive(pid):
    h = kernel32.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
    if not h:
        return ctypes.get_last_error() == 5                 # 권한이 더 높은 프로그램
    try:
        return kernel32.WaitForSingleObject(h, 0) == 0x102  # WAIT_TIMEOUT
    finally:
        kernel32.CloseHandle(h)


def running_from(*exes):
    """이 실행 파일로 켜져 있는 프로세스 번호들."""
    ids, size, want, out = (wt.DWORD * 16384)(), wt.DWORD(), {os.path.normcase(p) for p in exes}, []
    kernel32.K32EnumProcesses(ids, ctypes.sizeof(ids), ctypes.byref(size))
    for pid in ids[:size.value // 4]:
        h = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            name, n = ctypes.create_unicode_buffer(32768), wt.DWORD(32768)
            if kernel32.QueryFullProcessImageNameW(h, 0, name, ctypes.byref(n)) and os.path.normcase(name.value) in want:
                out.append(pid)
            kernel32.CloseHandle(h)
    return out


def end_all(*exes, seconds=0):
    """이 실행 파일로 켜져 있는 것이 모두 끝나게 한다. seconds 동안은 스스로 끝나기를 기다린다."""
    end = time.monotonic() + seconds
    while running_from(*exes) and time.monotonic() < end:
        time.sleep(0.1)
    for pid in running_from(*exes):
        h = kernel32.OpenProcess(0x00100001, False, pid)    # SYNCHRONIZE | PROCESS_TERMINATE
        if h:
            kernel32.TerminateProcess(h, 1)
            kernel32.WaitForSingleObject(h, 5000)
            kernel32.CloseHandle(h)


def busy(work=None):
    """파일을 바꾸는 중인가. 그때 켜면 옛 파일과 새 파일이 섞이므로 켜지 않는다(다 바꾸면 저절로 켜진다)."""
    path = ready_path(work or config.UPDATE_DIR)
    try:
        if time.time() - os.path.getmtime(path) > 300:      # PC 가 갑자기 꺼져 남은 것
            return False
        with open(path, encoding="ascii") as f:
            return alive(int(f.read()))
    except (OSError, ValueError):
        return False


def mark_started():
    """잘 떴다는 표시. 방금 설치한 것이면 이것이 없을 때 쓰던 버전으로 되돌린다."""
    if os.path.isdir(config.UPDATE_DIR):
        try:
            with open(started_path(config.UPDATE_DIR), "w", encoding="ascii") as f:
                f.write("ok")
        except OSError:
            pass


def child_env():
    """다른 WinCover.exe 를 켤 때 쓸 환경. 지금 것의 파일 위치를 물려주지 않는다."""
    return dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")


def drop(path):
    """파일이나 폴더를 지운다. 다 지웠으면 True."""
    try:
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    return not os.path.exists(path)


def call_off(process, exe, work=None):
    """설치를 맡긴 것을 그만둔다. 쓰던 것을 그대로 쓴다."""
    process.kill()
    process.wait(10)
    drop(ready_path(work or config.UPDATE_DIR))         # 관리자 권한으로 따로 도는 쪽은 이것을 보고 그만둔다
    Files(exe).clean()


def _copy(a, b):
    """디스크에 다 쓰일 때까지 기다린다. 바로 뒤에 PC 가 꺼져도 빈 파일이 남지 않게."""
    shutil.copy2(a, b)
    _flush(b)


def _flush(path):
    try:
        with open(path, "rb+") as f:
            os.fsync(f.fileno())
    except OSError:
        pass


def _rename(a, b, seconds=20):
    """바이러스 검사 프로그램이 잠깐 열고 있을 수 있어 얼마 동안은 다시 해 본다."""
    end = time.monotonic() + seconds
    while True:
        try:
            os.rename(a, b)
            return
        except PermissionError:
            if time.monotonic() >= end:
                raise
            time.sleep(0.25)


class Files:
    """쓰던 폴더의 실행 파일과 _internal. 실행 파일은 사용자가 이름을 바꿔 쓰고 있을 수도 있다."""

    def __init__(self, exe, seconds=20):
        self.exe, self.lib = exe, os.path.join(os.path.dirname(exe), LIB)
        self.seconds = seconds

    def clean(self):
        """.new·.old·.bad·.try 를 지운다. 다 지웠으면 True."""
        return all([drop(p + e) for p in (self.exe, self.lib) for e in (".new", ".old", ".bad", ".try")])

    def writable(self):
        probe = self.lib + ".test"
        try:
            os.mkdir(probe)
            os.rmdir(probe)
            return True
        except OSError:
            return False

    def put(self, pkg):
        """새 파일을 옆에 갖다 놓는다. 쓰던 파일은 건드리지 않으므로 켜져 있어도 된다."""
        if not self.clean():
            raise OSError("cannot remove files of an earlier update")
        shutil.copytree(os.path.join(pkg, LIB), self.lib + ".new", copy_function=_copy)
        _copy(os.path.join(pkg, EXE_NAME), self.exe + ".new")
        for a, b in ((".new", ".try"), (".try", ".new")):       # 동기화·검사 프로그램이 새 파일을 다 볼 때까지: 쓰던 것이 켜져 있는 동안 기다린다
            _rename(self.lib + a, self.lib + b, self.seconds * 3)

    def turn(self):
        """쓰던 것과 새 것의 이름을 바꾼다. 하나라도 안 되면 모두 제자리로.
        실행 파일을 맨 먼저 치우고 맨 나중에 놓는다: 그사이에는 켤 수 없고, 바로 전에 켜진 것은 바꾼 뒤에 끝낸다. 그래서 옛 파일과
        새 파일을 섞어 쓰는 것이 남지 않는다. 붙들고 있는 프로그램이 있으면 제자리로 돌려놓고 기다린다: 그동안 PC 가 꺼져도 실행 파일이
        없는 채로 남지 않는다."""
        end = time.monotonic() + self.seconds
        while True:
            end_all(self.exe)           # 오래 걸리는 일이라, 실행 파일을 치우기 전에 한다
            try:
                self._turn()
                break
            except PermissionError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.25)
        end_all(self.exe + ".old")
        _flush(self.exe)

    def _turn(self):
        done = []
        try:
            for a, b in ((self.exe, self.exe + ".old"), (self.lib, self.lib + ".old"),
                         (self.lib + ".new", self.lib), (self.exe + ".new", self.exe)):
                _rename(a, b, 0)
                done.append((a, b))
        except OSError:
            for a, b in reversed(done):
                _rename(b, a, self.seconds)
            raise

    def back(self):
        """쓰던 것으로 되돌린다."""
        end_all(self.exe)
        for p in (self.lib, self.exe):
            if os.path.exists(p + ".old"):
                if os.path.exists(p):
                    _rename(p, p + ".bad", self.seconds)
                _rename(p + ".old", p, self.seconds)
        self.clean()

    def copy_guides(self, pkg):
        """실행 파일 옆의 안내 글. 못 바꿔도 그만이다."""
        for n in os.listdir(pkg):
            if n not in (EXE_NAME, LIB) and os.path.isfile(os.path.join(pkg, n)):
                try:
                    shutil.copy2(os.path.join(pkg, n), os.path.dirname(self.exe))
                except OSError:
                    pass


class Install:
    def __init__(self, exe, pid, work, pkg=None, outer=0):
        """outer = 이 일을 관리자 권한으로 맡긴 쪽의 프로세스 번호. 그쪽이 끝나면 그만둔다."""
        self.exe, self.pid, self.work, self.outer = exe, pid, work, outer
        self.pkg = pkg or os.path.dirname(os.path.abspath(sys.executable))
        self.files = Files(exe)

    def log(self, text):
        try:
            with open(os.path.join(self.work, "install.log"), "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except OSError:
            pass

    def change(self, seconds=WAIT_SECONDS):
        """파일을 갖다 놓고, 쓰던 버전이 끝나면 바꾼다. 쓰던 버전이 그만두기로 하면 ready 를 지운다."""
        ready = ready_path(self.work)
        try:
            self.files.put(self.pkg)
            with open(ready, "w", encoding="ascii") as f:
                f.write(str(os.getpid()))
        except OSError as e:
            self.log("could not put the new files: %r" % (e,))
            self.files.clean()
            return NOT_BEGUN
        end = time.monotonic() + seconds
        while alive(self.pid):
            if time.monotonic() > end or not os.path.exists(ready) or self.outer and not alive(self.outer):
                self.log("the old version did not end")
                self.files.clean()
                return NOT_BEGUN
            time.sleep(0.1)
        try:
            os.utime(ready)                 # busy 가 오래된 것으로 보지 않게
        except OSError:
            pass
        end_all(self.exe, seconds=5)        # 그새 사용자가 또 켠 것(busy 를 보고 스스로 끝난다)
        try:
            self.files.turn()
        except OSError as e:
            self.log("could not change the files: %r" % (e,))
            if not os.path.exists(self.exe):        # 제자리로 돌려놓지도 못했다: 하나뿐인 쓰던 파일이 .old 에 있다
                self.files.seconds = 300
                self.files.back()
            self.files.clean()
            return UNDONE
        self.files.copy_guides(self.pkg)
        return DONE

    def undo(self):
        try:
            self.files.back()
            return DONE
        except OSError as e:
            self.log("could not put the old files back: %r" % (e,))
            return UNDONE

    def start(self, arg):
        return subprocess.Popen([self.exe, arg], cwd=os.path.dirname(self.exe), env=child_env(), close_fds=True)

    def runs(self):
        """새 버전을 켜고, 잘 떴는지 본다. 안 떴으면(오류 창을 띄운 채 멈춘 것도) 끝내고 False."""
        mark = started_path(self.work)
        drop(mark)
        drop(ready_path(self.work))
        try:
            p = self.start("--updated")
        except OSError as e:
            self.log("could not start the new version: %r" % (e,))
            return False
        end = time.monotonic() + START_SECONDS
        while time.monotonic() < end:
            if os.path.exists(mark):
                return True
            if p.poll():            # 0 이면 사용자가 그새 켠 것에게 맡긴 것이다. 그것이 뜨는지 본다
                break
            time.sleep(0.1)
        if p.poll() is None:
            p.kill()
            p.wait(10)
        return os.path.exists(mark)

    def as_admin(self, mode):
        return run_and_wait("runas", mode, self.exe, self.pid, self.work, os.getpid())

    def run(self):
        self.log("install to %s" % os.path.dirname(self.exe))
        own = self.files.writable()
        rc = self.change() if own else self.as_admin("--install-files")
        if rc == NOT_BEGUN:
            drop(ready_path(self.work))
            return 1
        if rc == DONE:
            if self.runs():
                self.log("done")
                self.files.clean()
                return 0
            self.log("the new version did not start")
            self.undo() if own else self.as_admin("--install-undo")
        drop(ready_path(self.work))
        self.start("--update-failed")
        return 1


def run_and_wait(verb, *args):
    """이 프로그램을 또 켜서 끝날 때까지 기다린다(verb "runas" = 관리자 권한으로). 사용자가 거절하면 NOT_BEGUN."""
    class INFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("fMask", wt.ULONG), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                    ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                    ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                    ("hIcon", wt.HANDLE), ("hProcess", wt.HANDLE)]
    info = INFO(fMask=0x40, lpVerb=verb, lpFile=sys.executable, nShow=1,         # SEE_MASK_NOCLOSEPROCESS
                lpParameters=subprocess.list2cmdline([str(a) for a in args]))
    info.cbSize = ctypes.sizeof(INFO)
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)) or not info.hProcess:
        return NOT_BEGUN
    kernel32.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    rc = wt.DWORD(NOT_BEGUN)
    kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(rc))
    kernel32.CloseHandle(info.hProcess)
    return rc.value


MODES = {"--install": Install.run, "--install-files": Install.change, "--install-undo": Install.undo}


def main(argv):
    """argv = [--install…, 쓰던 exe, 쓰던 버전의 프로세스 번호, 작업 폴더, (관리자 권한일 때) 맡긴 쪽의 프로세스 번호]"""
    return MODES[argv[0]](Install(argv[1], int(argv[2]), argv[3], outer=int(argv[4]) if len(argv) > 4 else 0))
