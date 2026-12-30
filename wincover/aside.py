# -*- coding: utf-8 -*-
"""숨긴 창의 프로그램이 남기는 것: 소리와 트레이 아이콘.

바꾼 것은 파일에 적어 둔다. Windows 는 프로그램별 소리 끔을 기억하므로, 갑자기 꺼지거나 그 프로그램이 먼저 꺼져도 다음에 되돌린다."""
import contextlib
import ctypes
import ctypes.wintypes as wt
import json
import os
import threading
import time
import uuid
import winreg

from . import sound

user32 = ctypes.WinDLL("user32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
user32.FindWindowExW.argtypes, user32.FindWindowExW.restype = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR], wt.HWND
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
_ENUM = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [_ENUM, wt.LPARAM]
_KEY = r"Control Panel\NotifyIconSettings"      # Windows 11: 프로그램마다의 트레이 아이콘 번호
SCAN = 2.0                                      # 새로 생긴 아이콘을 찾는 주기(초)


class _Guid(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


class _Data(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("hwnd", wt.HWND), ("uid", wt.UINT), ("flags", wt.UINT), ("message", wt.UINT), ("icon", wt.HICON),
                ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("mask", wt.DWORD), ("info", wt.WCHAR * 256), ("version", wt.UINT),
                ("title", wt.WCHAR * 64), ("info_flags", wt.DWORD), ("guid", _Guid), ("balloon", wt.HICON)]


class _Ident(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("hwnd", wt.HWND), ("uid", wt.UINT), ("guid", _Guid)]


def _guid(text):
    return _Guid.from_buffer_copy(uuid.UUID(text).bytes_le)


# ---- 트레이 아이콘 하나 = (창, 번호, ""), 또는 고유 이름을 쓰는 것은 (0, 0, "{...}")
def seen(icon):
    """트레이에 보이는가. 없거나 숨어 있으면 False."""
    hwnd, uid, guid = icon
    d, r = _Ident(ctypes.sizeof(_Ident), hwnd or None, uid), wt.RECT()
    if guid:
        d.guid = _guid(guid)
    return shell32.Shell_NotifyIconGetRect(ctypes.byref(d), ctypes.byref(r)) == 0


def show(icon, on):
    hwnd, uid, guid = icon
    d = _Data(ctypes.sizeof(_Data), hwnd or None, uid, 0x8)         # NIF_STATE
    d.state, d.mask = 0 if on else 1, 1                             # NIS_HIDDEN
    if guid:
        d.flags |= 0x20                                             # NIF_GUID
        d.guid = _guid(guid)
    return bool(shell32.Shell_NotifyIconW(1, ctypes.byref(d)))      # NIM_MODIFY


def known():
    """Windows 가 적어 둔 아이콘들 {실행 파일 이름: {번호나 고유 이름}}."""
    out = {}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as top:
            for i in range(winreg.QueryInfoKey(top)[0]):
                with contextlib.suppress(OSError, ValueError, TypeError), winreg.OpenKey(top, winreg.EnumKey(top, i)) as k:
                    exe = os.path.basename(winreg.QueryValueEx(k, "ExecutablePath")[0]).lower()
                    try:
                        what = "{%s}" % uuid.UUID(winreg.QueryValueEx(k, "IconGuid")[0])
                    except (OSError, ValueError):
                        what = int(winreg.QueryValueEx(k, "UID")[0])
                    out.setdefault(exe, set()).add(what)
    except OSError:
        pass
    return out


def windows_of(exes, path_of):
    """{실행 파일: [창들]}. 트레이 아이콘을 맡은 창은 대개 보이지 않는다."""
    out, paths = {}, {}

    def note(h):
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value not in paths:
            paths[pid.value] = path_of(pid.value).lower()
        if paths[pid.value] in exes:
            out.setdefault(paths[pid.value], []).append(int(h))
        return True

    user32.EnumWindows(_ENUM(lambda h, _: note(h)), 0)
    h = None
    while True:
        h = user32.FindWindowExW(wt.HWND(-3), h, None, None)        # HWND_MESSAGE
        if not h:
            return out
        note(h)


def icons_of(exes, path_of):
    """[(실행 파일, 아이콘)]: 그 프로그램들이 지금 트레이에 보이고 있는 것."""
    names, out = known(), []
    for exe, hwnds in windows_of(exes, path_of).items():
        for what in names.get(os.path.basename(exe), ()):
            for icon in [(0, 0, what)] if isinstance(what, str) else [(h, what, "") for h in hwnds]:
                if seen(icon):
                    out.append((exe, icon))
    return out


class Aside:
    """want() 로 알려 준 프로그램들의 소리를 끄고 트레이 아이콘을 숨긴다. 빠진 것은 되돌린다.
    소리 장치와 탐색기의 대답이 늦을 수 있어 따로 도는 스레드에서 한다."""

    def __init__(self, path, path_of, log=lambda text: None):
        self._path, self._path_of, self._log = path, path_of, log
        self._mute, self._tray, self._quit = frozenset(), frozenset(), False
        self._wake, self._t, self._failed = threading.Event(), None, False
        self._off = set()           # 우리가 소리를 끈 프로그램들
        self._done = set()          # 이미 다룬 소리(그 뒤에 사용자가 도로 켠 것은 그대로 둔다)
        self._icons = {}            # 우리가 숨긴 아이콘 -> 실행 파일
        self._scan = 0.0
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            self._off = {str(x) for x in d["sound"]}
            self._icons = {(int(h), int(n), str(uuid.UUID(g) and g) if g else ""): "" for h, n, g in d["tray"]}
        except (OSError, ValueError, TypeError, KeyError):
            pass
        if self._off or self._icons:
            self._start()

    def want(self, mute=(), tray=()):
        mute, tray = frozenset(mute), frozenset(tray)
        if (mute, tray) != (self._mute, self._tray):
            self._mute, self._tray, self._scan = mute, tray, 0.0
            self._start()

    def _start(self):
        self._wake.set()
        if self._t is None:
            self._t = threading.Thread(target=self._run, name="wincover-aside", daemon=True)
            self._t.start()

    def close(self, timeout=3):
        """끝낼 때: 모두 되돌린다."""
        if self._t is not None:
            self._mute = self._tray = frozenset()
            self._quit = True
            self._wake.set()
            self._t.join(timeout)

    def _run(self):
        ole = ctypes.WinDLL("ole32")
        com = ole.CoInitializeEx(None, 0) >= 0
        try:
            while True:
                self._wake.clear()
                last = self._quit
                try:
                    self._step()
                    self._failed = False
                except Exception as e:
                    if not self._failed:        # 되풀이되어도 한 번만 남긴다
                        self._failed = True
                        self._log("aside error: %r" % (e,))
                if last:
                    return
                self._wake.wait(0.5 if self._mute or self._tray else 5 if self._off or self._icons else None)
        finally:
            if com:
                ole.CoUninitialize()

    def _step(self):
        was = set(self._off), dict(self._icons)
        mute, tray = self._mute, self._tray
        try:
            self._icon_step(tray)
            if mute or self._off:
                self._sound_step(mute)
        finally:
            if was != (self._off, self._icons):
                self._save()

    def _sound_step(self, mute):
        back = set()
        for exe, who, live, muted, put in sound.programs(self._path_of):
            if exe in mute:
                if who not in self._done:
                    self._done.add(who)
                    if not muted:
                        self._off.add(exe)
                        self._save()            # 먼저 적는다: 바로 꺼져도 되돌릴 수 있게
                        put(True)
            elif exe in self._off:
                self._done.discard(who)
                if muted:
                    put(False)
                if live:
                    back.add(exe)
        self._off -= back
        if not mute:
            self._done.clear()

    def _icon_step(self, tray):
        for icon in [i for i, exe in self._icons.items() if exe not in tray]:
            show(icon, True)
            del self._icons[icon]
        for icon in self._icons:                # 프로그램이나 탐색기가 다시 내놓았다
            if seen(icon):
                show(icon, False)
        if tray and time.monotonic() - self._scan > SCAN:
            self._scan = time.monotonic()
            for exe, icon in icons_of(tray, self._path_of):
                self._icons[icon] = exe
                self._save()
                show(icon, False)

    def _save(self):
        try:
            if self._off or self._icons:
                os.makedirs(os.path.dirname(self._path), exist_ok=True)
                with open(self._path, "w", encoding="utf-8") as f:
                    json.dump({"sound": sorted(self._off), "tray": [list(i) for i in self._icons]}, f)
            elif os.path.exists(self._path):
                os.remove(self._path)
        except OSError:
            pass
