# -*- coding: utf-8 -*-
"""가린 창의 아이콘 바꾸기(작업 표시줄, Alt+Tab). 엔진 스레드에서 쓴다.

작업 표시줄은 고정해 둔 프로그램이면 창의 아이콘을 보지 않으므로, 묶는 단위도 따로 준다. 원래 값은 파일에 적어 두고 다음에 켤 때 되돌린다."""
import ctypes
import ctypes.wintypes as wt
import hashlib
import json
import os

from . import win

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
user32.LoadImageW.restype = wt.HANDLE
user32.DestroyIcon.argtypes = [wt.HANDLE]
user32.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
GET, SET = 0x7F, 0x80           # WM_GETICON, WM_SETICON
SIZES = {0: 32, 1: 64}          # 작은 것, 큰 것(화면 배율이 높아도 또렷하게 넉넉히)


def _send(h, msg, which, icon=0):
    """바쁘거나 관리자 권한이라 대답을 못 들으면 None."""
    r = ctypes.c_size_t()
    ok = user32.SendMessageTimeoutW(h, msg, which, icon or None, 0x3, 100, ctypes.byref(r))      # BLOCK, ABORTIFHUNG
    return r.value if ok else None


class Faces:
    def __init__(self, path, path_of, who, log=lambda text: None):
        """path_of(값) = 그 아이콘이 든 .ico, who(창) = 창 번호가 아직 그 창의 것인지 알아보는 값."""
        self._path, self._path_of, self._who, self._log = path, path_of, who, log
        self._icons = {}        # 값 -> (작은 아이콘, 큰 아이콘). 없으면 None
        self._was = {}          # 창 -> [who, 원래 작은 아이콘, 원래 큰 아이콘, 원래 묶는 단위]
        self._now = {}          # 창 -> 지금 입힌 값

    def _load(self, value):
        if value not in self._icons:
            try:
                path = self._path_of(value)
                got = tuple(user32.LoadImageW(None, path, 1, n, n, 0x10) for n in SIZES.values()) if path else ()
            except OSError:
                got = ()
            self._icons[value] = got if got and all(got) else None
        return self._icons[value]

    def dress(self, h, value):
        """창 h 에 value 의 아이콘을 입힌다("" = 본래대로). Windows 가 막으면 False. 바쁜 창은 다음에 다시 한다."""
        icons = self._load(value) if value else None
        if not icons:
            return self.undress(h)
        now = [_send(h, GET, k) for k in SIZES]
        if None in now:
            return ctypes.get_last_error() != 5
        fresh = h not in self._was
        if fresh:
            self._was[h] = [self._who(h), 0, 0, win.taskbar_unit(h)]
        old = self._was[h]
        for k in SIZES:
            if now[k] not in self._ours():          # 처음이거나, 가린 사이에 프로그램이 스스로 바꿨다
                old[1 + k] = now[k]
        if fresh or tuple(now) != icons:
            self._save()
            for k in SIZES:
                _send(h, SET, k, icons[k])
            if tuple(_send(h, GET, k) for k in SIZES) != icons:
                self.undress(h)
                return False
        if self._now.get(h) != value:
            self._now[h] = value
            win.set_taskbar(h, "WinCover.Other." + hashlib.sha1(value.encode("utf-8")).hexdigest()[:8])
        return True

    def _ours(self):
        return {i for pair in self._icons.values() if pair for i in pair}

    def undress(self, h):
        old = self._was.pop(h, None)
        self._now.pop(h, None)
        if old is not None:
            if user32.IsWindow(h) and self._who(h) == old[0]:
                self._back(h, old)
            self._save()
        return True

    @staticmethod
    def _back(h, old):
        for k in SIZES:
            _send(h, SET, k, old[1 + k])
        win.set_taskbar(h, old[3])

    def keep_only(self, windows):
        """이제 가리지 않는 창의 것은 되돌린다."""
        for h in [h for h in self._was if h not in windows]:
            self.undress(h)

    def close(self):
        self.keep_only(())
        for i in self._ours():
            user32.DestroyIcon(i)
        self._icons = {}

    def restore_leftover(self):
        """지난번에 비정상 종료해서 바뀐 채 남은 창을 되돌린다."""
        try:
            with open(self._path, encoding="utf-8") as f:
                rows = json.load(f)
            for h, old in rows.items():
                h, old = int(h), [old[0], int(old[1]), int(old[2]), str(old[3])]
                if user32.IsWindow(h) and self._who(h) == old[0]:
                    self._back(h, old)
        except (OSError, ValueError, TypeError, IndexError, AttributeError):
            pass
        self._save()

    def _save(self):
        try:
            if self._was:
                os.makedirs(os.path.dirname(self._path), exist_ok=True)
                with open(self._path, "w", encoding="utf-8") as f:
                    json.dump(self._was, f)
            elif os.path.exists(self._path):
                os.remove(self._path)
        except OSError:
            pass
