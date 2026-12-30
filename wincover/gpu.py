# -*- coding: utf-8 -*-
"""GPU로 그리기: native\\wcgpu64.dll(Windows.Graphics.Capture + D3D11 + DirectComposition) 래퍼.

창 가림막 하나에 GpuCover 하나. 대상 창을 GPU로 받아 GPU에서 흐리게 해 가림막 창
(WS_EX_NOREDIRECTIONBITMAP)에 바로 그린다. 파이썬은 설정이 바뀔 때만 값을 넘긴다.
쓸 수 없으면(DLL 없음·32비트·GPU 없음·Windows 10 의 노란 캡처 테두리 등) available() 이 False.
"""
import ctypes
import ctypes.wintypes as wt
import os
import struct
import sys

from .config import log

MODE_IDS = {"blur": 0, "mosaic": 1, "near": 2}
PICTURE = 3      # 단색·이미지·위장 화면: 그림(picture)을 깔고 마우스 주변에만 대상 창을 섞는다


class WcgParams(ctypes.Structure):
    _fields_ = [("mode", ctypes.c_int), ("cover_w", ctypes.c_int), ("cover_h", ctypes.c_int),
                ("sw", ctypes.c_int), ("sh", ctypes.c_int), ("gauss", ctypes.c_int),
                ("gray", ctypes.c_int), ("two_tone", ctypes.c_int),
                ("gain", ctypes.c_float), ("dim", ctypes.c_float), ("opacity", ctypes.c_float),
                ("crop_x", ctypes.c_int), ("crop_y", ctypes.c_int),
                ("frame_dx", ctypes.c_int), ("frame_dy", ctypes.c_int),
                ("frame_w", ctypes.c_int), ("frame_h", ctypes.c_int),
                ("nspots", ctypes.c_int),
                ("spot_x", ctypes.c_float * 4), ("spot_y", ctypes.c_float * 4),
                ("spot_rx", ctypes.c_float), ("spot_ry", ctypes.c_float),
                ("spot_peak", ctypes.c_float),
                ("view", ctypes.c_int)]     # 1 = 마우스 주변은 가림막 말고 view() 로 준 창에만 그린다

    def key(self):
        return bytes(self)


_dll = None
_ok = None
reason = ""


def _dll_path():
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in (os.path.join(base, "native"), os.path.join(base, "native", "out")):
        p = os.path.join(d, "wcgpu64.dll")
        if os.path.isfile(p):
            return p
    return None


def available():
    """GPU 경로를 쓸 수 있는가(처음 부를 때 한 번 초기화). 엔진 스레드에서 부른다."""
    global _dll, _ok, reason
    if _ok is not None:
        return _ok
    _ok = False
    if struct.calcsize("P") != 8:
        reason = "32비트 실행"
        return False
    path = _dll_path()
    if not path:
        reason = "wcgpu64.dll 없음"
        return False
    try:
        d = ctypes.CDLL(path)
        d.wcg_init.restype = ctypes.c_int
        d.wcg_last_error.restype = ctypes.c_wchar_p
        d.wcg_create.argtypes = [wt.HWND, wt.HWND, ctypes.POINTER(WcgParams), ctypes.c_int]
        d.wcg_create.restype = ctypes.c_void_p
        d.wcg_set.argtypes = [ctypes.c_void_p, ctypes.POINTER(WcgParams), ctypes.c_int]
        d.wcg_set.restype = ctypes.c_int
        d.wcg_view.argtypes = [ctypes.c_void_p, wt.HWND]
        d.wcg_view.restype = ctypes.c_int
        d.wcg_picture.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        d.wcg_picture.restype = ctypes.c_int
        d.wcg_status.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int),
                                 ctypes.POINTER(ctypes.c_int)]
        d.wcg_status.restype = ctypes.c_int
        d.wcg_destroy.argtypes = [ctypes.c_void_p]
        d.wcg_shutdown.argtypes = [ctypes.c_int]
        if not d.wcg_init():
            reason = "GPU 초기화 실패: " + (d.wcg_last_error() or "")
            log("gpu: " + reason)
            return False
    except Exception as e:      # DLL 을 못 올림(런타임 없음 등)
        reason = f"DLL 오류: {e}"
        log("gpu: " + reason)
        return False
    _dll = d
    _ok = True
    log("gpu: ready")
    return True


def mouse_button(hwnd, no):
    """마우스의 뒤로(1)·앞으로(2) 버튼을 누르면 hwnd 가 WM_HOTKEY(7)을 받고, 다른 프로그램에는 눌린 것이 가지 않는다. no = 0 이면 그만둔다. 되면 True.
    마우스가 움직일 때마다 불리는 일이라 파이썬을 거치지 않는다."""
    path = _dll_path()
    if not path or struct.calcsize("P") != 8:
        return False
    try:
        f = ctypes.CDLL(path).wcg_mouse
        f.argtypes = [wt.HWND, ctypes.c_int]
        return bool(f(hwnd, no))
    except (OSError, AttributeError):
        return False


def shutdown(timeout_ms=1500):
    """끝낼 때: 뒤에서 닫히는 중인 화면 받기가 끝나기를 잠깐 기다린다."""
    if _dll:
        try:
            _dll.wcg_shutdown(timeout_ms)
        except Exception:
            pass


def last_error():
    return (_dll.wcg_last_error() or "") if _dll else reason


class GpuCover:
    """가림막 창 하나에 붙는 GPU 그리기. 실패하면 생성자에서 RuntimeError."""

    def __init__(self, target, cover_hwnd, params):
        if not available():
            raise RuntimeError(reason)
        self.params = params
        self._key = params.key()
        self.h = _dll.wcg_create(target, cover_hwnd, ctypes.byref(params), 0)
        if not self.h:
            raise RuntimeError(last_error())
        self.hwnd = cover_hwnd
        self.picture_key = None     # 지금 깔린 그림(PICTURE 일 때만)

    def picture(self, key, dib):
        """PICTURE 에서 깔 그림. 다음 set(force) 때 보인다."""
        if self.h and _dll.wcg_picture(self.h, dib.bits, dib.w, dib.h):
            self.picture_key = key

    def view(self, hwnd):
        """마우스 주변만 따로 그릴 창(params.view 일 때 쓴다). None 이면 뗀다(그 창을 없애기 전에)."""
        return bool(self.h and _dll.wcg_view(self.h, hwnd))

    def set(self, params, force=False):
        """값이 바뀌었을 때만(force 면 늘) 넘긴다. 넘기면 마지막 화면으로 바로 다시 그린다
        (크기가 바뀌었으면 돌아올 때 이미 새 크기). 바뀌었으면 True."""
        k = params.key()
        if not self.h or (k == self._key and not force):
            return False
        self._key = k
        self.params = params
        if params.mode != PICTURE:
            self.picture_key = None
        _dll.wcg_set(self.h, ctypes.byref(params), int(force))
        return True

    def status(self):
        """(그린 횟수 또는 음수 오류, 마지막으로 그린 크기 (w, h))"""
        if not self.h:
            return -5, (0, 0)
        w, h = ctypes.c_int(), ctypes.c_int()
        n = _dll.wcg_status(self.h, ctypes.byref(w), ctypes.byref(h))
        return n, (w.value, h.value)

    def destroy(self):
        if self.h:
            _dll.wcg_destroy(self.h)
            self.h = None
