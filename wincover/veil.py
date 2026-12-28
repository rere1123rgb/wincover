# -*- coding: utf-8 -*-
"""'창 숨기기': 다른 프로그램의 창을 통째로 투명하게 하고, 작업 표시줄과 Alt+Tab 에서 뺀다.

바꾸기 전의 값은 그 창에 붙인 표시(속성)에 적는다: 갑자기 꺼져도 다음에 켤 때 되돌릴 수 있고, 창이 닫히면 함께 사라진다."""
import ctypes
import ctypes.wintypes as wt
import os

user32 = ctypes.WinDLL("user32", use_last_error=True)
ole32 = ctypes.WinDLL("ole32")
_P, _H = ctypes.c_void_p, wt.HWND
for _name, _args, _res in (("GetWindowLongPtrW", [_H, ctypes.c_int], ctypes.c_ssize_t),
                           ("SetWindowLongPtrW", [_H, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t),
                           ("GetLayeredWindowAttributes", [_H, _P, _P, _P], wt.BOOL),
                           ("SetLayeredWindowAttributes", [_H, wt.DWORD, ctypes.c_ubyte, wt.DWORD], wt.BOOL),
                           ("SetPropW", [_H, wt.LPCWSTR, wt.HANDLE], wt.BOOL), ("GetPropW", [_H, wt.LPCWSTR], wt.HANDLE),
                           ("RemovePropW", [_H, wt.LPCWSTR], wt.HANDLE), ("GetWindow", [_H, wt.UINT], _H),
                           ("RedrawWindow", [_H, _P, _P, wt.UINT], wt.BOOL), ("FindWindowW", [wt.LPCWSTR, wt.LPCWSTR], _H)):
    _f = getattr(user32, _name)
    _f.argtypes, _f.restype = _args, _res

GWL_EXSTYLE, LAYERED, LWA_ALPHA = -20, 0x80000, 2
MARK, WAS, KEY = "WinCoverHidden", "WinCoverHiddenWas", "WinCoverHiddenKey"     # 바꾼 프로세스, 원래 값, 원래 투명색
OFF_BAR = "WinCoverOffBar"              # 우리가 작업 표시줄에서 뺐다(바꾼 프로세스)
DELETED = "ITaskList_Deleted"           # Windows 가 작업 표시줄에서 뺀 창에 남기는 표시
_bar = None
_told = {}                              # {창: 빼 달라고 한 작업 표시줄}


def layer(h):
    """창 전체에 준 (투명색, 불투명도, flags). 그런 창이 아니면 None."""
    if not user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & LAYERED:
        return None
    key, alpha, flags = wt.DWORD(), ctypes.c_ubyte(), wt.DWORD()
    if not user32.GetLayeredWindowAttributes(h, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags)):
        return None
    return key.value, alpha.value, flags.value


def _was(h):
    """우리가 바꾸기 전의 (LAYERED 였는가, 투명색, 불투명도, flags). 바꾸지 않은 창이면 None."""
    v = user32.GetPropW(h, WAS)
    return (bool(v & 2), (user32.GetPropW(h, KEY) or 1) - 1, v >> 8 & 255, v >> 16 & 255) if v else None


def own_alpha(h):
    """창이 본래 가진 불투명도(0~255)."""
    was = _was(h)
    if was:
        return was[2]
    now = layer(h)
    return now[1] if now and now[2] & LWA_ALPHA else 255


def fits(h):
    """투명하게 할 수 있는 창인가. 픽셀마다 투명도를 정하는 창은 전체 투명도를 받지 않는다."""
    return bool(_was(h)) or not user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & LAYERED or layer(h) is not None


def right(h, alpha):
    """이미 그 불투명도인가."""
    now = layer(h)
    return bool(_was(h) and now and now[2] & LWA_ALPHA and now[1] == alpha)


def veil(h, alpha):
    """창의 불투명도를 바꾼다. 처음이면 원래 값을 적어 둔다. 되면 True(관리자 권한 프로그램의 창은 Windows 가 막는다)."""
    if not _was(h):
        ex, now = user32.GetWindowLongPtrW(h, GWL_EXSTYLE), layer(h)
        key, a, flags = now or (0, 255, 0)
        a = a if flags & LWA_ALPHA else 255
        if not (user32.SetPropW(h, KEY, key + 1) and user32.SetPropW(h, WAS, 1 | (2 if ex & LAYERED else 0) | a << 8 | flags << 16)
                and user32.SetPropW(h, MARK, os.getpid())):
            _forget(h)
            return False
    ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    if not ex & LAYERED:
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex | LAYERED)
    key, flags = _was(h)[1], _was(h)[3]
    user32.SetLayeredWindowAttributes(h, key, alpha, flags | LWA_ALPHA)
    if right(h, alpha):
        return True
    unveil(h)
    return False


def _forget(h):
    for k in (MARK, WAS, KEY):
        user32.RemovePropW(h, k)


def unveil(h, answers=True):
    """본래 모습으로. 답하지 않는 프로그램의 창은 보이게만 하고, 나머지는 표시를 남겨 다음에 되돌린다."""
    was = _was(h)
    if not was:
        return
    layered, key, alpha, flags = was
    user32.SetLayeredWindowAttributes(h, key, alpha, flags or LWA_ALPHA)
    if not answers:
        return
    if not layered:
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & ~LAYERED)
        user32.RedrawWindow(h, None, None, 0x1 | 0x4 | 0x80 | 0x400)        # INVALIDATE ERASE ALLCHILDREN FRAME
    _forget(h)


# ---- 작업 표시줄과 Alt+Tab
def _taskbar(method, h):
    """ITaskbarList 의 AddTab(4)·DeleteTab(5). 되면 True."""
    global _bar
    if _bar is None:
        ole32.CoInitializeEx(None, 2)
        p, ids = _P(), [(ctypes.c_byte * 16).from_buffer_copy(bytes.fromhex(s)) for s in (
            "44f3fd566dfdd011958a006097c9a090", "42f3fd566dfdd011958a006097c9a090")]
        if ole32.CoCreateInstance(ids[0], None, 1, ids[1], ctypes.byref(p)) or not p or _call(p, 3):
            return False
        _bar = p
    return _call(_bar, method, h) == 0


def _call(p, i, *a):
    table = ctypes.cast(ctypes.cast(p, ctypes.POINTER(_P))[0], ctypes.POINTER(_P))
    return ctypes.WINFUNCTYPE(ctypes.c_long, _P, *[_H] * len(a))(table[i])(p, *a)


def off_bar(h):
    """작업 표시줄과 Alt+Tab 에서 뺀다. 본래 거기 없는 창은 그대로 둔다."""
    global _bar
    ours, gone, tray = user32.GetPropW(h, OFF_BAR), user32.GetPropW(h, DELETED), user32.FindWindowW("Shell_TrayWnd", None)
    if ours and gone and _told.get(h, tray) == tray:
        return
    if tray not in _told.values():      # 탐색기가 다시 시작되면 작업 표시줄이 새로 생긴다: 거기에도 다시 말해야 한다
        _bar = None
        _told.clear()
    ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
    if ours or not gone and (ex & 0x40000 or not ex & 0x80 and not user32.GetWindow(h, 4)):     # APPWINDOW, TOOLWINDOW, GW_OWNER
        if user32.SetPropW(h, OFF_BAR, os.getpid()) and not _taskbar(5, h):
            user32.RemovePropW(h, OFF_BAR)
        elif tray:
            _told[h] = tray


def on_bar(h):
    """작업 표시줄에 다시 넣는다."""
    _told.pop(h, None)
    if user32.RemovePropW(h, OFF_BAR):
        _taskbar(4, h)


def owner(h):
    """이 창을 숨겼거나 작업 표시줄에서 뺀 프로세스의 번호. 없으면 0."""
    return user32.GetPropW(h, MARK) or user32.GetPropW(h, OFF_BAR) or 0
