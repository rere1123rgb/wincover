# -*- coding: utf-8 -*-
"""소리(Core Audio): 소리를 내고 있는 프로그램 알아내기, 보스 키를 쓰는 동안 소리 끄기."""
import contextlib
import ctypes
import ctypes.wintypes as wt
import json
import os
import threading
import time
import uuid


class _GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


def _guid(s):
    return _GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


_P, _PP = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
_ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_I_ENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_I_MANAGER = _guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
_I_CONTROL2 = _guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")
_I_SIMPLE = _guid("87CE5498-68D6-44E5-9215-6DA47EF883D8")
_I_VOLUME = _guid("5CDF2C82-841E-4546-9722-0CF74078229A")


def _call(p, index, *args, types=()):
    table = ctypes.cast(ctypes.cast(p, _PP)[0], _PP)
    r = ctypes.WINFUNCTYPE(ctypes.c_long, _P, *types)(table[index])(p, *args)
    if r < 0:
        raise OSError("audio 0x%08x" % (r & 0xFFFFFFFF))


def _number(p, index, kind):
    v = kind()
    _call(p, index, ctypes.byref(v), types=(ctypes.POINTER(kind),))
    return v.value


@contextlib.contextmanager
def _speakers():
    """(인터페이스 하나를 돌려받는 호출, 켜져 있는 스피커들). 받은 것은 끝날 때 한꺼번에 놓는다."""
    held = []

    def ask(p, index, *args, types=()):
        q = _P()
        _call(p, index, *args, ctypes.byref(q), types=tuple(types) + (_PP,))
        held.append(q)
        return q

    try:
        en = _P()
        if ctypes.OleDLL("ole32").CoCreateInstance(ctypes.byref(_ENUMERATOR), None, 23,
                                                   ctypes.byref(_I_ENUMERATOR), ctypes.byref(en)) < 0:
            raise OSError("audio")
        held.append(en)
        devices = ask(en, 3, 0, 1, types=(ctypes.c_int, wt.DWORD))
        yield ask, [ask(devices, 4, i, types=(wt.UINT,)) for i in range(_number(devices, 3, wt.UINT))]
    finally:
        for p in reversed(held):
            if p:
                ctypes.WINFUNCTYPE(ctypes.c_ulong, _P)(ctypes.cast(ctypes.cast(p, _PP)[0], _PP)[2])(p)


def _open(ask, dev, what):
    return ask(dev, 3, ctypes.byref(what), 23, None, types=(ctypes.POINTER(_GUID), wt.DWORD, _P))


def sounding_pids():
    """스피커로 소리를 내고 있는 프로세스 번호들. 소리 장치가 없거나 읽지 못하면 빈 집합."""
    out = set()
    try:
        with _speakers() as (ask, devices):
            for dev in devices:
                try:
                    sessions = ask(_open(ask, dev, _I_MANAGER), 5)
                    for j in range(_number(sessions, 3, ctypes.c_int)):
                        s = ask(sessions, 4, j, types=(ctypes.c_int,))
                        if _number(s, 3, ctypes.c_int) == 1:                    # 소리가 나가는 중
                            s2 = ask(s, 0, ctypes.byref(_I_CONTROL2), types=(ctypes.POINTER(_GUID),))
                            out.add(_number(s2, 14, wt.DWORD))
                except OSError:         # 막 뽑힌 장치 등: 나머지는 계속 본다
                    continue
    except OSError:
        pass
    return out


def _text(p, index):
    s = _P()
    _call(p, index, ctypes.byref(s), types=(_PP,))
    try:
        return ctypes.wstring_at(s)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(s)


def programs(path_of):
    """프로그램마다의 소리를 하나씩: (실행 파일의 경로(소문자), 이 소리의 이름, 끝나지 않았는가, 꺼져 있는가, 끄고 켜는 함수). path_of(pid) = 경로."""
    try:
        with _speakers() as (ask, devices):
            for dev in devices:
                try:
                    sessions = ask(_open(ask, dev, _I_MANAGER), 5)
                    for j in range(_number(sessions, 3, ctypes.c_int)):
                        s = ask(sessions, 4, j, types=(ctypes.c_int,))
                        s2, vol = (ask(s, 0, ctypes.byref(i), types=(ctypes.POINTER(_GUID),)) for i in (_I_CONTROL2, _I_SIMPLE))
                        pid = _number(s2, 14, wt.DWORD)
                        exe = path_of(pid).lower() if pid else ""
                        if exe:
                            yield exe, _text(s2, 13), _number(s, 3, ctypes.c_int) != 2, bool(_number(vol, 6, wt.BOOL)), \
                                lambda on, vol=vol: _call(vol, 5, int(on), None, types=(wt.BOOL, _P))
                except OSError:
                    continue
    except OSError:
        pass


def _device_id(dev):
    return _text(dev, 5)


def mute(on, only=None):
    """스피커들의 소리를 끄거나(on) 도로 켠다. only = 이 장치들만. 끈 장치들, 켤 때는 이제 켜져 있는 장치들의 이름을 돌려준다."""
    out = []
    try:
        with _speakers() as (ask, devices):
            for dev in devices:
                try:
                    who = _device_id(dev)
                    if only is not None and who not in only:
                        continue
                    vol = _open(ask, dev, _I_VOLUME)
                    if bool(_number(vol, 15, wt.BOOL)) != on:
                        _call(vol, 14, int(on), None, types=(wt.BOOL, _P))
                    elif on:
                        continue
                    out.append(who)
                except OSError:
                    continue
    except OSError:
        pass
    return out


def present():
    """지금 쓸 수 있는 스피커들의 이름."""
    out = []
    try:
        with _speakers() as (_ask, devices):
            for dev in devices:
                try:
                    out.append(_device_id(dev))
                except OSError:
                    continue
    except OSError:
        pass
    return out


class Muter:
    """소리를 껐다가 껐던 것만 도로 켠다. 소리 장치의 대답이 늦을 수 있어 따로 도는 스레드에서 한다.
    그사이 빠진 장치(이어폰 등)는 다시 연결되면 켠다. 끈 채로 갑자기 꺼졌으면 다음에 켜졌을 때 켠다(path 에 적어 둔다)."""

    def __init__(self, path=None):
        self._lock = threading.Lock()
        self._want = self._on = False       # 끄고 싶은가, 실제로 껐는가
        self._path, self._t = path, 0.0
        self._off = []              # 우리가 소리를 끈 장치들
        self._seen = set()          # 끌 때부터 있던 장치들. 그 뒤에 연결된 것만 마저 끈다(사용자가 도로 켠 것은 그대로 둔다)
        try:
            if time.time() - os.path.getmtime(path or "") < 86400:      # 오래된 것이면 그 뒤에 사용자가 끈 것일 수 있다
                with open(path, encoding="utf-8") as f:
                    self._off = [d for d in json.load(f) if isinstance(d, str)]
            else:
                os.remove(path)
        except (OSError, ValueError, TypeError):
            pass

    def set(self, on):
        self._want = on
        t = threading.Thread(target=self._run, name="wincover-mute", daemon=True)
        t.start()
        return t

    def check(self):
        """아직 도로 켜지 못한 장치가 있으면 다시 해 본다(5초에 한 번까지). 끄고 있는 동안에는 새로 연결된 장치도 끈다."""
        if self._want and self._on:
            self._run()
        elif self._off and not self._want and time.monotonic() - self._t > 5:
            self._t = time.monotonic()
            self._run()

    def _run(self):
        ole = ctypes.WinDLL("ole32")
        com = ole.CoInitializeEx(None, 0) >= 0
        try:
            with self._lock:
                was, want = self._off, self._want
                if want:
                    now = present()
                    new = [d for d in now if d not in self._seen] if self._on else None
                    if new is None or new:
                        self._off = was + [d for d in mute(True, new) if d not in was]
                    self._seen = self._seen | set(now) if self._on else set(now)
                    if self._off == was and was and self._path and time.monotonic() - self._t > 600:    # 며칠을 꺼 두어도 오래된 기록이 되지 않게
                        self._t = time.monotonic()
                        with contextlib.suppress(OSError):
                            os.utime(self._path)
                elif was:
                    back = mute(False, was)
                    self._off = [d for d in was if d not in back]
                self._on = want
                if self._off != was:
                    self._save()
        finally:
            if com:
                ole.CoUninitialize()

    def _save(self):
        if not self._path:
            return
        try:
            if self._off:
                os.makedirs(os.path.dirname(self._path), exist_ok=True)
                with open(self._path, "w", encoding="utf-8") as f:
                    json.dump(self._off, f)
            elif os.path.exists(self._path):
                os.remove(self._path)
        except OSError:
            pass
