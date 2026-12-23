# -*- coding: utf-8 -*-
"""가림막 엔진: 고른 창 위에 흐림·흑백 가림막을 띄우고 따라다니게 한다.

가림막 창을 만들고 옮기고 그리는 일은 모두 엔진 스레드(Win32 메시지 루프) 한 곳에서만 한다.
다른 스레드는 post() 로 명령을 넣는다.

그리기 방식(capture_blur 설정)
- 켜짐(기본, "window"): 대상 창 자체를 PrintWindow 로 받아 그린다. 가림막이 화면 캡처·공유에도
  잡히므로 녹화·공유 화면에서도 흐리게 보인다.
- 꺼짐("screen"): 화면에서 대상 영역을 받아 그린다. 가림막은 캡처에서 빠지므로(WDA_EXCLUDEFROMCAPTURE)
  공유 화면에는 원본이 보인다. 대상 창 위에 뜬 팝업까지 함께 흐려진다.

흐림 = 작게 줄였다(GDI HALFTONE, 상자 평균) 살짝 블러 후 부드럽게 늘리기(Qt 양선형).

지킬 것: 다른 프로세스의 창을 가림막의 owner 로 삼지 않는다(입력 큐가 묶여 키보드가 먹통이 될 수 있음).
"""
import ctypes
import ctypes.wintypes as wt
import json
import re
import os
import queue
import sys
import threading
import time
import traceback

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

from . import gpu as gpu_mod
from . import inject
from . import meeting
from .config import DATA_DIR, log

AFF_STATE = os.path.join(DATA_DIR, "capture_hidden.json")   # 캡처에서 뺀 창(비정상 종료 뒤 되돌리기용)
TITLE_STATE = os.path.join(DATA_DIR, "title_orig.json")     # 바꾼 창 제목의 원래 글(비정상 종료 뒤 되돌리기용)

# ---------------------------------------------------------------- Win32
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi")
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG,
                                  wt.LONG, wt.DWORD, wt.DWORD)
WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON), ("hCursor", wt.HANDLE),
                ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]


class TITLEBARINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcTitleBar", wt.RECT), ("rgstate", wt.DWORD * 6)]


class THUMBNAIL(ctypes.Structure):        # DWM_THUMBNAIL_PROPERTIES
    _pack_ = 1
    _fields_ = [("flags", wt.DWORD), ("dest", wt.RECT), ("src", wt.RECT), ("opacity", ctypes.c_ubyte),
                ("visible", wt.BOOL), ("client_only", wt.BOOL)]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]


gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
gdi32.CreateCompatibleDC.restype = wt.HDC
gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                   ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
gdi32.CreateDIBSection.restype = wt.HBITMAP
gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
gdi32.SelectObject.restype = wt.HGDIOBJ
gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wt.HDC]
gdi32.StretchBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wt.DWORD]
gdi32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
gdi32.SetBrushOrgEx.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
gdi32.GdiFlush.argtypes = []
gdi32.BitBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD]
user32.GetDC.argtypes = [wt.HWND]
user32.GetDC.restype = wt.HDC
user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT),
                                       ctypes.POINTER(wt.SIZE), wt.HDC, ctypes.POINTER(wt.POINT),
                                       wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.IsHungAppWindow.argtypes = [wt.HWND]
user32.GetWindowDpiAwarenessContext.argtypes = [wt.HWND]
user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
user32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
user32.MonitorFromWindow.argtypes = [wt.HWND, wt.DWORD]
user32.MonitorFromWindow.restype = wt.HMONITOR
user32.GetTitleBarInfo.argtypes = [wt.HWND, ctypes.c_void_p]
user32.ClientToScreen.argtypes = [wt.HWND, ctypes.POINTER(wt.POINT)]
user32.GetDpiForWindow.argtypes = [wt.HWND]
user32.GetSystemMetricsForDpi.argtypes = [ctypes.c_int, wt.UINT]
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.HWND,
                                   wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, wt.UINT]
user32.BeginDeferWindowPos.argtypes = [ctypes.c_int]
user32.BeginDeferWindowPos.restype = wt.HANDLE
user32.DeferWindowPos.argtypes = [wt.HANDLE, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, wt.UINT]
user32.DeferWindowPos.restype = wt.HANDLE
user32.EndDeferWindowPos.argtypes = [wt.HANDLE]
user32.IsZoomed.argtypes = [wt.HWND]
user32.GetWindow.argtypes = [wt.HWND, wt.UINT]
user32.GetWindow.restype = wt.HWND
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetForegroundWindow.restype = wt.HWND
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.GetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWinEventHook.argtypes = [wt.DWORD, wt.DWORD, wt.HMODULE, WINEVENTPROC, wt.DWORD,
                                   wt.DWORD, wt.DWORD]
user32.SetWinEventHook.restype = wt.HANDLE
user32.UnhookWinEvent.argtypes = [wt.HANDLE]
user32.PostThreadMessageW.argtypes = [wt.DWORD, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, wt.LPVOID]
user32.SetTimer.restype = ctypes.c_size_t
user32.KillTimer.argtypes = [wt.HWND, ctypes.c_size_t]
user32.RegisterHotKey.argtypes = [wt.HWND, ctypes.c_int, wt.UINT, wt.UINT]
user32.UnregisterHotKey.argtypes = [wt.HWND, ctypes.c_int]
user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsIconic.argtypes = [wt.HWND]
user32.DestroyWindow.argtypes = [wt.HWND]
user32.GetWindowTextLengthW.argtypes = [wt.HWND]
user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, wt.LPVOID, wt.DWORD]
dwmapi.DwmRegisterThumbnail.argtypes = [wt.HWND, wt.HWND, ctypes.POINTER(ctypes.c_void_p)]
dwmapi.DwmUpdateThumbnailProperties.argtypes = [ctypes.c_void_p, ctypes.POINTER(THUMBNAIL)]
dwmapi.DwmUnregisterThumbnail.argtypes = [ctypes.c_void_p]
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR,
                                                ctypes.POINTER(wt.DWORD)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
kernel32.GetModuleHandleW.restype = wt.HMODULE
kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
# 다른 프로그램 창 제목 바꾸기: 먹통인 창에서 멈추지 않게 제한 시간을 둔다(lParam 은 글자 주소)
_SendMsgTimeout = user32.SendMessageTimeoutW
_SendMsgTimeout.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPCWSTR, wt.UINT, wt.UINT,
                            ctypes.POINTER(ctypes.c_size_t)]
_SendMsgTimeout.restype = LRESULT

WS_POPUP = 0x80000000
WS_EX_TOPMOST = 0x8
WS_EX_TRANSPARENT = 0x20
WS_EX_TOOLWINDOW = 0x80
WS_EX_LAYERED = 0x80000
WS_EX_NOREDIRECTIONBITMAP = 0x00200000   # GPU 가림막(DirectComposition)
WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x1, 0x2, 0x4, 0x10
SWP_SHOWWINDOW, SWP_HIDEWINDOW, SWP_NOOWNERZORDER, SWP_ASYNCWINDOWPOS = 0x40, 0x80, 0x200, 0x4000
KEEP_POS = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER     # 순서만 바꾼다
HWND_TOP, HWND_TOPMOST, HWND_NOTOPMOST = wt.HWND(0), wt.HWND(-1), wt.HWND(-2)
GW_OWNER, GW_HWNDPREV = 4, 3
GA_ROOT, GA_ROOTOWNER = 2, 3
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14
DWMWA_CAPTION_BUTTON_BOUNDS = 5
WM_TIMER, WM_APP, WM_HOTKEY = 0x113, 0x8000, 0x312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
EVENT_SYSTEM_FOREGROUND = 0x3
EVENT_SYSTEM_MINIMIZEEND = 0x17
EVENT_OBJECT_DESTROY, EVENT_OBJECT_LOCATIONCHANGE = 0x8001, 0x800B
EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE, EVENT_OBJECT_NAMECHANGE = 0x8002, 0x8003, 0x800C
EVENT_OBJECT_UNCLOAKED = 0x8018      # 가상 데스크톱을 옮겨 오거나 스토어 앱 창이 나타남
WM_SETTEXT, SMTO_BLOCK, SMTO_ABORTIFHUNG = 0xC, 0x1, 0x2
WM_AFF_DONE = WM_APP + 1     # 캡처 도우미 스레드가 결과를 알림
PW_CACHE_MAX = 10            # 합성용 PrintWindow 그림 보관 수(최근에 쓴 것부터)
PW_CACHE_IDLE = 5.0          # 이만큼 안 쓴 그림은 놓는다(초)
WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0x0, 0x2
WDA_NONE, WDA_MONITOR, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x1, 0x11
SRCCOPY = 0x00CC0020
HALFTONE = 4
ULW_ALPHA = 2
PW_RENDERFULLCONTENT = 2

MY_PID = os.getpid()
INCLUDE_OWN = False   # '창가리기' 프로그램 창도 가릴 대상으로 고를 수 있게(설정 pick_own_windows)


def _own_helper(hwnd):
    """우리 가림막·강조·클릭 막이 같은 엔진 창인가(이것들은 절대 대상이 아니다)."""
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value == "WinCoverOverlay"
DUMP_DIR = os.environ.get("WINCOVER_DUMP")   # 시험용: 가림막에 그린 그림을 png 로 남김

FAST_MS = 33      # 화면이 바뀌는 동안(약 30fps)
SPOT_MS = 15      # 마우스 주변을 따라 여는 동안(GPU 로 그려 가볍다). 16 이면 타이머가 31ms 로 밀린다
SLOW_MS = 100     # 1초 넘게 그대로면 이만큼 쉬엄쉬엄 확인
FADE_SEC = 0.15   # 서서히 전환에 걸리는 시간
IDLE_AFTER = 1.0


def set_dpi_aware():
    """Qt 없이 엔진만 돌릴 때(시험용). Qt 앱은 Qt가 Per-Monitor v2 로 켠다."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


def strength_factor(strength):
    """흐림 세기 0~100 -> 줄이는 배율. 0 = 흐림 없음(1배), 100 = 24배.
    제곱 곡선이라 낮은 쪽(살짝 흐림)을 잘게 나눠 조절하고, 높은 쪽은 금방 '거의 안 보임'에 닿는다.
    (예: 10→1.2배, 20→1.9배, 30→3.1배, 50→6.8배, 70→12배)"""
    s = max(0, min(100, strength)) / 100.0
    return 1.0 + 23.0 * s * s


# ---------------------------------------------------------------- 창 정보
def window_text(hwnd):
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def window_pid(hwnd):
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def process_path(pid):
    """실행 파일 전체 경로(아이콘 표시용). 못 읽으면 ""."""
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(520)
        size = wt.DWORD(520)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


def process_name(pid):
    return os.path.basename(process_path(pid))


def window_exe(hwnd):
    """(실행 파일 전체 경로, 소문자 파일 이름)"""
    path = process_path(window_pid(hwnd))
    return path, os.path.basename(path).lower()


def is_cloaked(hwnd):
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), 4)
    return v.value != 0


def frame_rect(hwnd):
    """눈에 보이는 테두리(물리 픽셀)."""
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r),
                                    ctypes.sizeof(r)) != 0:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def window_rect(hwnd):
    r = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def caption_height(hwnd, frame=None):
    """창 맨 위 제목 줄의 높이(물리 픽셀). 창마다 실제로 잰다.
    1) 보통 창: 클라이언트 영역 위쪽 - 테두리 위쪽
    2) 제목 줄을 직접 그리는 창(Chrome 등): DWM 캡션 버튼 영역의 아래쪽
    3) 그래도 모르면 시스템 기본 제목 줄 높이(창의 DPI 기준)"""
    fx, fy, fw, fh = frame or frame_rect(hwnd)
    pt = wt.POINT(0, 0)
    if user32.ClientToScreen(hwnd, ctypes.byref(pt)) and pt.y - fy > 2:
        # 표준 제목 줄. 메뉴 줄(파일·편집…)은 클라이언트 밖이지만 제목 줄이 아니므로 뺀다.
        ti = TITLEBARINFO()
        ti.cbSize = ctypes.sizeof(TITLEBARINFO)
        if user32.GetTitleBarInfo(hwnd, ctypes.byref(ti)) and fy < ti.rcTitleBar.bottom <= pt.y:
            return min(ti.rcTitleBar.bottom - fy, fh // 2)
        return min(pt.y - fy, fh // 2)
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CAPTION_BUTTON_BOUNDS, ctypes.byref(r),
                                    ctypes.sizeof(r)) == 0 and r.bottom > r.top:
        wx, wy, _, _ = window_rect(hwnd)
        h = wy + r.bottom - fy
        if 0 < h < fh // 2:
            return h
    try:
        dpi = user32.GetDpiForWindow(hwnd) or 96
        h = (user32.GetSystemMetricsForDpi(4, dpi) + user32.GetSystemMetricsForDpi(33, dpi)
             + user32.GetSystemMetricsForDpi(92, dpi))
    except Exception:
        h = 31
    return min(h, fh // 2)


_PATH_RE = re.compile(r"[A-Za-z]:\\[^*?\"<>|]+?\\([^\\]+?)(?=\s+[-–—]\s|$)")


def _short_title(title):
    """제목 안의 긴 파일 경로는 파일 이름만 남긴다. 목록에서 알아보기 쉽게,
    그리고 사용자 폴더 이름 같은 경로가 목록에 그대로 드러나지 않게."""
    return _PATH_RE.sub(lambda m: m.group(1), title)


def window_label(hwnd, maxlen=45):
    title = _short_title(window_text(hwnd).strip())
    name = process_name(window_pid(hwnd))
    if len(title) > maxlen:
        title = title[:maxlen - 1] + "…"
    if not title:
        title = "(제목 없음)"
    return f"{title}  [{name.rsplit('.', 1)[0]}]" if name else title


def strip_exe_suffix(label):
    """'제목  [chrome]' -> '제목'"""
    i = label.rfind("  [")
    return label[:i] if i > 0 and label.endswith("]") else label


def is_pickable(hwnd):
    """가림막을 걸 수 있는 일반 최상위 창인가."""
    try:
        if not hwnd or not user32.IsWindowVisible(hwnd) or is_cloaked(hwnd):
            return False
        if user32.GetWindow(hwnd, GW_OWNER):  # 소유 창(대화상자 등)
            return False
        if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
            return False
        if window_pid(hwnd) == MY_PID and (not INCLUDE_OWN or _own_helper(hwnd)):
            return False
        if not window_text(hwnd).strip():
            return False
        return True
    except Exception:
        return False


def list_windows():
    """화면에 보이는 일반 창 목록 [(hwnd, 표시이름)] (z-순서, 위에 있는 창부터)."""
    out = []

    def cb(hwnd, _):
        try:
            if is_pickable(hwnd):
                out.append((int(hwnd), window_label(hwnd)))
        except Exception:
            pass
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    return out


def window_at_cursor():
    """마우스 아래의 최상위 창(가림막을 걸 수 있는 것만), 없으면 None."""
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return window_at_point(pt.x, pt.y)


def _just_above(target, cover):
    """z-순서에서 cover 가 target 보다 위에 있는가."""
    w = user32.GetWindow(target, GW_HWNDPREV)
    for _ in range(2000):
        if not w:
            return False
        if w == cover:
            return True
        w = user32.GetWindow(w, GW_HWNDPREV)
    return False


def window_at_point(px, py):
    """화면 한 점 아래의 최상위 창. 우리 창(가림막·클릭 막이 등)은 건너뛰고 z-순서대로 찾는다."""
    pt = wt.POINT(px, py)
    found = []

    def cb(hwnd, _):
        try:
            if not user32.IsWindowVisible(hwnd) or is_cloaked(hwnd):
                return True
            if window_pid(hwnd) == MY_PID and (not INCLUDE_OWN or _own_helper(hwnd)):
                return True
            x, y, w, h = frame_rect(hwnd)
            if x <= pt.x < x + w and y <= pt.y < y + h:
                ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
                if ex & WS_EX_TRANSPARENT:
                    return True          # 클릭이 통과하는 창(다른 프로그램의 가림막 등)
                if not any(r and is_pickable(r) for r in (hwnd, user32.GetAncestor(hwnd, GA_ROOTOWNER))):
                    return True          # 고를 수 없는 창(떠 있는 도구 창 등)은 건너뛰고 아래를 본다
                found.append(int(hwnd))
                return False
        except Exception:
            pass
        return True

    user32.EnumWindows(WNDENUMPROC(cb), 0)
    if not found:
        return None
    h = found[0]
    for root in (h, user32.GetAncestor(h, GA_ROOTOWNER)):
        if root and is_pickable(root):
            return int(root)
    return None


_VK_NAMES = {"SPACE": 0x20, "PAUSE": 0x13, "SCROLLLOCK": 0x91, "INSERT": 0x2D, "HOME": 0x24,
             "END": 0x23, "PAGEUP": 0x21, "PAGEDOWN": 0x22, "`": 0xC0, "-": 0xBD, "=": 0xBB,
             "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF,
             "\\": 0xDC}


def parse_hotkey(text):
    """"Ctrl+Alt+B" -> (mods, vk). 못 읽으면 None. 조합키 없이 글자 하나만은 받지 않는다."""
    if not text:
        return None
    mods, vk = 0, None
    for part in [p.strip() for p in text.replace(" ", "").split("+") if p.strip()]:
        u = part.upper()
        if u in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif u == "ALT":
            mods |= MOD_ALT
        elif u == "SHIFT":
            mods |= MOD_SHIFT
        elif u in ("WIN", "META"):
            mods |= MOD_WIN
        elif len(u) == 1 and (u.isalpha() or u.isdigit()) and u.isascii():
            vk = ord(u)
        elif u.startswith("F") and u[1:].isascii() and u[1:].isdigit():
            try:
                n = int(u[1:])
            except ValueError:
                return None
            if not 1 <= n <= 24:
                return None
            vk = 0x70 + n - 1
        elif u in _VK_NAMES:
            vk = _VK_NAMES[u]
        else:
            return None
    if vk is None:
        return None
    if not mods and not (0x70 <= vk <= 0x87 or vk in (0x13, 0x91)):
        return None
    return mods, vk


def answers(hwnd, ms=40):
    """그 창의 프로그램이 지금 응답하는가. 바쁜 프로그램에 PrintWindow 를 부르면 일이 끝날 때까지 우리도 멈춘다."""
    if user32.IsHungAppWindow(hwnd):
        return False
    r = ctypes.c_size_t()
    if _SendMsgTimeout(hwnd, 0, 0, None, 0x3, ms, ctypes.byref(r)):     # WM_NULL, SMTO_BLOCK | SMTO_ABORTIFHUNG
        return True
    return ctypes.get_last_error() == 5     # 관리자 권한 창에는 물어볼 수 없을 뿐이다


def print_scale(hwnd):
    """DPI 를 모르는 프로그램 창을 Windows 가 화면에서 늘려 보여 주는 배율(보통 1).
    PrintWindow 는 늘리기 전 크기로 그려 주므로 이만큼 늘려야 맞는다."""
    try:
        if user32.GetAwarenessFromDpiAwarenessContext(user32.GetWindowDpiAwarenessContext(hwnd)) >= 2:
            return 1.0
        dx, dy = wt.UINT(), wt.UINT()
        own = user32.GetDpiForWindow(hwnd)
        if own and ctypes.windll.shcore.GetDpiForMonitor(user32.MonitorFromWindow(hwnd, 2), 0,
                                                         ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return dx.value / own
    except Exception:
        pass
    return 1.0


def _unstretch(im, hwnd):
    """PrintWindow 로 받은 그림을 화면에 보이는 크기로."""
    sc = print_scale(hwnd)
    if abs(sc - 1.0) < 0.01:
        return im
    w, h = im.size
    return im.crop((0, 0, max(1, round(w / sc)), max(1, round(h / sc)))).resize((w, h), Image.BILINEAR)


def window_thumbnail(hwnd, max_w=320, max_h=200):
    """창 미리보기(PIL RGB). 가려져 있어도 창 자체를 받는다. 못 받으면 None.
    작은 그림이라 흐림 없이 보여도 된다(고르는 사람 본인 화면)."""
    try:
        wx, wy, ww, wh = window_rect(hwnd)
        if ww <= 0 or wh <= 0 or user32.IsIconic(hwnd) or not answers(hwnd, 200):
            return None
        d = Dib(ww, wh)
        try:
            if not user32.PrintWindow(hwnd, d.dc, PW_RENDERFULLCONTENT):
                return None
            gdi32.GdiFlush()
            fx, fy, fw, fh = frame_rect(hwnd)
            im = _unstretch(Image.frombuffer("RGB", (ww, wh), d.buffer(), "raw", "BGRX", 0, 1), hwnd)
            im = im.crop((fx - wx, fy - wy, fx - wx + fw, fy - wy + fh))
            im.thumbnail((max_w, max_h), Image.BILINEAR)
            return im.copy()
        finally:
            d.free()
    except Exception:
        return None


# ---------------------------------------------------------------- DIB
class Dib:
    """32비트 상하 반전 없는 DIB + 메모리 DC."""

    def __init__(self, w, h):
        self.w, self.h = w, h
        bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        bits = ctypes.c_void_p()
        self.dc = gdi32.CreateCompatibleDC(None)
        self.bmp = gdi32.CreateDIBSection(self.dc, ctypes.byref(bi), 0, ctypes.byref(bits), None, 0)
        if not self.bmp:
            gdi32.DeleteDC(self.dc)
            raise OSError("CreateDIBSection failed")
        self.old = gdi32.SelectObject(self.dc, self.bmp)
        self.bits = bits.value
        self.nbytes = w * h * 4
        gdi32.SetStretchBltMode(self.dc, HALFTONE)
        gdi32.SetBrushOrgEx(self.dc, 0, 0, None)

    def buffer(self):
        return (ctypes.c_char * self.nbytes).from_address(self.bits)

    def free(self):
        if self.dc:
            gdi32.SelectObject(self.dc, self.old)
            gdi32.DeleteObject(self.bmp)
            gdi32.DeleteDC(self.dc)
        self.dc = self.bmp = self.bits = None


# ---------------------------------------------------------------- 추가 Win32
class WINDOWPOS(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("hwndInsertAfter", wt.HWND), ("x", ctypes.c_int),
                ("y", ctypes.c_int), ("cx", ctypes.c_int), ("cy", ctypes.c_int), ("flags", wt.UINT)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("flags", wt.DWORD), ("hwndActive", wt.HWND),
                ("hwndFocus", wt.HWND), ("hwndCapture", wt.HWND), ("hwndMenuOwner", wt.HWND),
                ("hwndMoveSize", wt.HWND), ("hwndCaret", wt.HWND), ("rcCaret", wt.RECT)]


user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.COLORREF, ctypes.c_ubyte, wt.DWORD]
user32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
user32.LoadCursorW.restype = wt.HANDLE
user32.SetCursor.argtypes = [wt.HANDLE]
user32.SetCapture.argtypes = [wt.HWND]
user32.CreatePopupMenu.restype = wt.HMENU
user32.AppendMenuW.argtypes = [wt.HMENU, wt.UINT, ctypes.c_size_t, wt.LPCWSTR]
user32.TrackPopupMenu.argtypes = [wt.HMENU, wt.UINT, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                  wt.HWND, ctypes.c_void_p]
user32.DestroyMenu.argtypes = [wt.HMENU]
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
user32.MonitorFromPoint.restype = wt.HANDLE


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD)]


user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, ctypes.c_void_p, wt.LPARAM]

HWND_MESSAGE = wt.HWND(-3)
WM_NCHITTEST, WM_MOUSEACTIVATE, WM_SETCURSOR = 0x84, 0x21, 0x20
WM_WINDOWPOSCHANGED, WM_NCRBUTTONUP, WM_RBUTTONUP = 0x47, 0xA5, 0x205
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_KEYDOWN = 0x201, 0x202, 0x200, 0x100
WM_CAPTURECHANGED = 0x215
HTTRANSPARENT, HTCLIENT, HTCAPTION = -1, 1, 2
HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT = 10, 11, 12, 13, 14
HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17
MA_NOACTIVATE = 3
IDC_CROSS, IDC_ARROW = 32515, 32512
TPM_RETURNCMD, TPM_RIGHTBUTTON = 0x100, 0x2
MF_STRING, MF_CHECKED, MF_SEPARATOR = 0x0, 0x8, 0x800
LWA_ALPHA = 2
VK_ESCAPE = 0x1B
MODES = ("blur", "mosaic", "solid", "image", "near", "decoy")
ACCENT = (36, 104, 229)         # 화면 위에 그리는 버튼·테두리 색(theme 의 accent 와 같다)
STYLE_KEYS = ("cover_mode", "strength", "gray", "color", "opacity", "image", "image_fit",
              "cover_text", "decoy_exe", "dim", "two_tone", "decoy_title", "decoy_image",
              "text_font", "text_size", "text_color", "text_shadow", "text_underline",
              "text_align")
# 테스트 창(실험 기능) 설정: cfg["lab"][이름] = 값
LAB_DEFAULTS = {"hybrid": False, "autosize": False, "near_scale": 1.0, "blobs": False,
                "darkband": False, "recolor": "off", "tint_color": ""}
TYPING_VKS = [0x08, 0x0D, 0x20] + list(range(0x30, 0x3A)) + list(range(0x41, 0x5B)) \
    + list(range(0x60, 0x70)) + list(range(0xBA, 0xC1)) + list(range(0xDB, 0xDF)) + [0xE5, 0x15]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]
gdi32.GetPixel.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
gdi32.GetPixel.restype = wt.DWORD


def keys_down(spec):
    """parse_hotkey 결과(mods, vk)의 키가 지금 모두 눌려 있는가."""
    if not spec:
        return False
    mods, vk = spec
    need = [vk]
    if mods & MOD_CONTROL:
        need.append(0x11)
    if mods & MOD_ALT:
        need.append(0x12)
    if mods & MOD_SHIFT:
        need.append(0x10)
    if mods & MOD_WIN:
        if not (user32.GetAsyncKeyState(0x5B) & 0x8000 or user32.GetAsyncKeyState(0x5C) & 0x8000):
            return False
    return all(user32.GetAsyncKeyState(k) & 0x8000 for k in need)


_px_dib = None


def screen_pixel(x, y):
    """화면 한 점의 색 "#rrggbb"(스포이트용). 캡처에서 빠진 창(우리 클릭 막이 등)은 안 보인다.
    GetPixel 은 반투명 창이 위에 있으면 실패하므로 1x1 BitBlt 로 읽는다."""
    global _px_dib
    if _px_dib is None:
        _px_dib = Dib(1, 1)
    sdc = user32.GetDC(None)
    try:
        ok = gdi32.BitBlt(_px_dib.dc, 0, 0, 1, 1, sdc, x, y, SRCCOPY)
    finally:
        user32.ReleaseDC(None, sdc)
    if not ok:
        return None
    gdi32.GdiFlush()
    b_, g_, r_ = bytes((ctypes.c_ubyte * 3).from_address(_px_dib.bits))
    return "#%02x%02x%02x" % (r_, g_, b_)


def surround_color(rect, ring=12):
    """창 바로 바깥 테두리 띠의 대표 색(자동 색 맞추기). 화면 밖이면 그 쪽은 건너뛴다."""
    x, y, w, h = rect
    sdc = user32.GetDC(None)
    samples = []
    try:
        step = max(8, (w + h) // 60)
        for i in range(0, w, step):
            for yy in (y - ring, y + h + ring):
                c = gdi32.GetPixel(sdc, x + i, yy)
                if c != 0xFFFFFFFF:
                    samples.append(c)
        for j in range(0, h, step):
            for xx in (x - ring, x + w + ring):
                c = gdi32.GetPixel(sdc, xx, y + j)
                if c != 0xFFFFFFFF:
                    samples.append(c)
    finally:
        user32.ReleaseDC(None, sdc)
    if not samples:
        return None
    rs = sorted(c & 0xFF for c in samples)
    gs = sorted((c >> 8) & 0xFF for c in samples)
    bs = sorted((c >> 16) & 0xFF for c in samples)
    m = len(samples) // 2
    return "#%02x%02x%02x" % (rs[m], gs[m], bs[m])


def near_filter(src, strength, f, gray=True):
    """'가까이서만 보이기' 필터(PIL RGB → PIL RGB). 테스트 창의 거리 보정 미리보기에도 쓴다."""
    w, h = src.size
    sw, sh = max(2, int(round(w / f))), max(2, int(round(h / f)))
    low = src.resize((sw, sh), Image.BOX).resize((w, h), Image.BILINEAR)
    a, b = (src.convert("L"), low.convert("L")) if gray else (src, low)
    gain = 0.9 - 0.75 * max(0, min(100, strength)) / 100.0
    return ImageChops.subtract(a, b, scale=1.0 / gain, offset=128).convert("RGB")


def text_pitch(src):
    """화면 속 글자 줄 간격(픽셀)을 대략 잰다. 못 찾으면 None.
    줄마다 획(가로 방향 밝기 변화)의 양을 더한 값에서 큰 흐름을 빼고, 자기상관이 처음 음수로
    내려갔다가 다시 올라오는 첫 봉우리를 줄 간격으로 본다."""
    g = src.convert("L")
    w, h = g.size
    if h < 60:
        return None
    sc = 1 if h < 900 else 2
    g = g.resize((max(1, w // sc), h // sc), Image.BOX)
    edge = g.filter(ImageFilter.FIND_EDGES)
    prof = list(edge.resize((1, edge.height), Image.BOX).getdata())
    n = len(prof)
    k = 40                                   # 큰 흐름(문단·여백) 빼기
    pre = [0.0]
    for v in prof:
        pre.append(pre[-1] + v)
    d = []
    for i in range(n):
        lo, hi = max(0, i - k), min(n, i + k + 1)
        d.append(prof[i] - (pre[hi] - pre[lo]) / (hi - lo))
    var = sum(v * v for v in d) or 1
    acf = [sum(d[i] * d[i + lag] for i in range(n - lag)) / var for lag in range(min(121, n // 3))]
    lag = 1
    while lag < len(acf) and acf[lag] > 0:
        lag += 1
    best, best_lag = 0.0, None
    for L in range(max(lag, 6), len(acf) - 1):
        if acf[L] > best and acf[L] >= acf[L - 1] and acf[L] >= acf[L + 1]:
            best, best_lag = acf[L], L
            break
    if best < 0.04 or best_lag is None:   # 실험 기능: 섞인 화면에서는 약하게라도 잡히면 쓴다
        return None
    return best_lag * sc


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("dwTime", wt.DWORD)]


def idle_seconds():
    li = LASTINPUTINFO()
    li.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(li)):
        return 0.0
    return ((kernel32.GetTickCount() - li.dwTime) & 0xFFFFFFFF) / 1000.0


_FONT_PATHS = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", n)
               for n in ("malgunbd.ttf", "malgun.ttf", "segoeuib.ttf", "arialbd.ttf")]
_font_cache = {}


def _font(px):
    f = _font_cache.get(px)
    if f is None:
        for path in _FONT_PATHS:
            try:
                f = ImageFont.truetype(path, px)
                break
            except OSError:
                continue
        if f is None:
            f = ImageFont.load_default()
        _font_cache[px] = f
    return f


_family_cache = {}


def font_file_for_family(family, bold=True):
    """글꼴 이름(예: '맑은 고딕', 'Arial') → 글꼴 파일 경로. 레지스트리의 설치 글꼴 목록에서 찾는다."""
    if not family:
        return None
    key = (family.lower(), bold)
    if key in _family_cache:
        return _family_cache[key]
    import winreg
    found, plain = None, None
    fonts_dir = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    for root, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"),
                      (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")):
        try:
            with winreg.OpenKey(root, sub) as k:
                i = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    n = name.lower()
                    if family.lower() not in n:
                        continue
                    path = val if os.path.isabs(val) else os.path.join(fonts_dir, val)
                    if not path.lower().endswith((".ttf", ".otf", ".ttc")):
                        continue
                    if "bold" in n and bold and not found:
                        found = path
                    elif "bold" not in n and "italic" not in n and not plain:
                        plain = path
        except OSError:
            continue
    res = (found or plain) if bold else (plain or found)
    _family_cache[key] = res
    return res


_font_file_cache = {}


def _font_from(path, px):
    if not path:
        return _font(px)
    k = (path, px)
    f = _font_file_cache.get(k)
    if f is None:
        try:
            f = ImageFont.truetype(path, px)
        except OSError:
            f = _font(px)
        if len(_font_file_cache) > 32:
            _font_file_cache.clear()
        _font_file_cache[k] = f
    return f


def _draw_center_text(im, text, px, shadow=True, font_path=None, color=(255, 255, 255),
                      align="center", underline=False):
    """PIL 이미지 세로 가운데에 글. 가로는 align(left/center/right). 넓으면 줄을 나눈다."""
    dr = ImageDraw.Draw(im)
    f = _font_from(font_path, px)
    w, h = im.size
    lines, cur = [], ""
    for word in text.split(" "):
        t = (cur + " " + word).strip() if cur else word
        if cur and dr.textlength(t, font=f) > w * 0.9:
            lines.append(cur)
            cur = word
        else:
            cur = t
    lines.append(cur)
    lh = int(px * 1.3)
    y = (h - lh * len(lines)) // 2
    margin = int(w * 0.05)
    for line in lines:
        tw = dr.textlength(line, font=f)
        x = margin if align == "left" else (w - margin - int(tw) if align == "right" else int((w - tw) / 2))
        off = max(1, px // 16)
        if shadow:
            dr.text((x + off, y + off), line, font=f, fill=(0, 0, 0))
        dr.text((x, y), line, font=f, fill=color)
        if underline:
            uy = y + int(px * 1.12)
            th = max(1, px // 14)
            if shadow:
                dr.rectangle((x + off, uy + off, x + int(tw) + off, uy + th - 1 + off), fill=(0, 0, 0))
            dr.rectangle((x, uy, x + int(tw), uy + th - 1), fill=color)
        y += lh


def _smooth(w, h, paint):
    """paint(ImageDraw, 배율)로 크게 그린 뒤 줄여서 가장자리가 매끈한 RGBA 그림."""
    k = 4
    im = Image.new("RGBA", (w * k, h * k), (0, 0, 0, 0))
    paint(ImageDraw.Draw(im), k)
    return im.resize((w, h), Image.LANCZOS)


def _to_dib(im):
    """RGBA 그림을 창에 바로 올릴 수 있는 Dib(미리 곱한 알파)로."""
    d = Dib(*im.size)
    r, g, b, a = im.split()
    pre = Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(g, a), ImageChops.multiply(r, a), a))
    ctypes.memmove(d.bits, pre.tobytes(), d.nbytes)
    return d


def unlock_image(sc):
    """[가림 풀기] 버튼."""
    w, h = round(132 * sc), round(42 * sc)
    im = _smooth(w, h, lambda d, k: d.rounded_rectangle(
        (0, 0, w * k - 1, h * k - 1), radius=round(10 * sc * k), fill=ACCENT + (255,),
        outline=(255, 255, 255, 150), width=max(1, round(sc * k))))
    _draw_center_text(im, "가림 풀기", round(16 * sc), shadow=False, font_path="malgunbd.ttf")
    return im


def grip_image(sc):
    """가림판을 옮기는 손잡이: 점 여섯 개."""
    n = max(18, round(28 * sc))

    def paint(d, k):
        d.rounded_rectangle((0, 0, n * k - 1, n * k - 1), radius=round(n * k * 0.27), fill=(38, 43, 54, 225),
                            outline=(255, 255, 255, 120), width=max(1, round(sc * k)))
        r = n * k * 0.062
        for i in (-1, 0, 1):
            for j in (-0.5, 0.5):
                x, y = n * k * (0.5 + j * 0.27), n * k * (0.5 + i * 0.22)
                d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 240))
    return _smooth(n, n, paint)


def _hex_rgb(text, default=(0x50, 0x55, 0x5a)):
    try:
        t = text.lstrip("#")
        return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)
    except (ValueError, AttributeError, IndexError):
        return default


_img_cache = {}


def _load_image(path):
    """가림막 이미지(QImage). 파일이 바뀌면 다시 읽는다. 못 읽으면 None."""
    try:
        mt = os.path.getmtime(path)
    except (OSError, TypeError):
        return None
    hit = _img_cache.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    img = QImage(path)
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    _img_cache.clear()
    _img_cache[path] = (mt, img)
    return img


_pil_cache = {}


def _load_pil(path):
    """위장 화면 그림(PIL RGB). 파일이 바뀌면 다시 읽는다. 못 읽으면 None."""
    try:
        mt = os.path.getmtime(path)
    except (OSError, TypeError):
        return None
    hit = _pil_cache.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
    except OSError:
        return None
    _pil_cache.clear()
    _pil_cache[path] = (mt, im)
    return im


def decoy_file(path):
    """위장 화면 그림의 자리. 프로그램 폴더를 옮겨 저장된 경로에 없으면 지금 폴더의 같은 그림을 쓴다."""
    if path and not os.path.isfile(path):
        base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        here = os.path.join(base, "assets", "decoys", os.path.basename(path))
        if os.path.isfile(here):
            return here
    return path


def list_monitors():
    """[(번호, (x, y, w, h) 물리 픽셀, 주 모니터 여부)]"""
    out = []
    MONITORENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT),
                                         wt.LPARAM)

    def cb(hmon, hdc, prc, lp):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        r = mi.rcMonitor
        out.append(((r.left, r.top, r.right - r.left, r.bottom - r.top), bool(mi.dwFlags & 1)))
        return True

    user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(cb), 0)
    out.sort(key=lambda m: (not m[1], m[0][0], m[0][1]))
    return [(i + 1, r, prim) for i, (r, prim) in enumerate(out)]


def monitor_devices():
    """{화면 장치 이름: (x, y, w, h)}. 번호는 모니터를 뽑으면 밀리므로 따라갈 때는 이 이름으로 찾는다."""
    out = {}

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
                    ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32)]

    def cb(hmon, hdc, prc, lp):
        mi = MONITORINFOEXW()
        mi.cbSize = ctypes.sizeof(mi)
        if user32.GetMonitorInfoW(hmon, ctypes.cast(ctypes.byref(mi), ctypes.POINTER(MONITORINFO))):
            r = mi.rcMonitor
            out[mi.szDevice] = (r.left, r.top, r.right - r.left, r.bottom - r.top)
        return True

    proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HANDLE, wt.HDC, ctypes.POINTER(wt.RECT), wt.LPARAM)(cb)
    user32.EnumDisplayMonitors(None, None, proc, 0)
    return out


def monitor_device_at(rect):
    return next((d for d, r in monitor_devices().items() if r == tuple(rect)), None)


class _DISPLAY_DEVICE(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("DeviceName", wt.WCHAR * 32), ("DeviceString", wt.WCHAR * 128), ("StateFlags", wt.DWORD),
                ("DeviceID", wt.WCHAR * 128), ("DeviceKey", wt.WCHAR * 128)]


def monitor_ids():
    """{화면 장치 이름: 거기 나오는 모니터들의 고유 이름(복제 모드면 여럿)}.
    장치 이름(DISPLAY1…)은 PC 를 다시 켜거나 선을 옮겨 꽂으면 다른 모니터의 것이 될 수 있어, 저장할 때는 고유 이름도 적는다."""
    out = {}
    for dev in monitor_devices():
        got, d = [], _DISPLAY_DEVICE()
        d.cb = ctypes.sizeof(d)
        while user32.EnumDisplayDevicesW(dev, len(got), ctypes.byref(d), 1):    # 1 = EDD_GET_DEVICE_INTERFACE_NAME
            got.append((d.StateFlags & 1, d.DeviceID))                          # 1 = DISPLAY_DEVICE_ACTIVE
        # Default_Monitor = 모니터가 꺼져 있을 때 Windows 가 대신 내주는 것
        out[dev] = [i for on, i in got if on and i and "Default_Monitor" not in i]
    return out


def find_monitor(mid, dev, rects, ids):
    """저장해 둔 모니터(고유 이름, 장치 이름)가 지금의 어느 화면 장치인가. 연결되어 있지 않으면 None."""
    hit = next((d for d, i in ids.items() if mid in i), None)
    return hit or (dev if dev in rects and not (mid and ids.get(dev)) else None)


def window_who(hwnd):
    """저장해 둔 창 번호가 아직 그 창의 것인지 알아보는 값: [프로세스 번호, 스레드 번호, 창 종류].
    창이 닫히면 번호를 다른 창이 다시 쓸 수 있다. 제목은 개인 정보일 수 있어 쓰지 않는다."""
    pid, buf = wt.DWORD(), ctypes.create_unicode_buffer(256)
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    user32.GetClassNameW(hwnd, buf, 256)
    return [pid.value, tid, buf.value]


SHARE_APPS_DEFAULT = meeting.DEFAULT     # 방송·회의 프로그램. 설정에서 더하거나 뺄 수 있다
SHARE_HOLD = 10.0       # 방송·회의가 이만큼 끊겨 있어야 끝난 것으로 본다(통화방을 옮기는 사이에 풀리지 않게)


# 원격으로 접속해 있는 동안에만 도는 프로그램: {실행 파일: 명령줄에 있어야 하는 말(없으면 실행 중이면 된다)}.
# RustDesk 의 접속 관리 창(--cm)은 접속하면 뜨고 끊기면 몇 초 뒤 꺼진다. Chrome 원격 데스크톱의
# remoting_desktop 도 접속마다 뜬다. TeamViewer·AnyDesk·Parsec 은 접속이 끝나도 남거나 늘 떠 있어서
# 이렇게는 알 수 없다 → 설정의 '원격 데스크톱 호환 모드'를 직접 켠다.
REMOTE_SESSION = {"rustdesk.exe": "--cm", "remoting_desktop.exe": ""}


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", ctypes.c_ushort), ("MaximumLength", ctypes.c_ushort),
                ("Buffer", ctypes.c_void_p)]


class _SYSTEM_PROCESS(ctypes.Structure):        # SYSTEM_PROCESS_INFORMATION 의 앞부분
    _fields_ = [("Next", wt.ULONG), ("Threads", wt.ULONG), ("_times", ctypes.c_longlong * 6), ("Name", _UNICODE_STRING),
                ("Priority", ctypes.c_long), ("Pid", ctypes.c_size_t), ("Parent", ctypes.c_size_t)]


def process_cmdline(pid):
    """프로세스의 명령줄. 읽을 권한이 없으면 None."""
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        query = ctypes.windll.ntdll.NtQueryInformationProcess
        n = wt.ULONG(0)
        query(wt.HANDLE(h), 60, None, 0, ctypes.byref(n))       # ProcessCommandLineInformation
        if not n.value:
            return None
        buf = ctypes.create_string_buffer(n.value)
        if query(wt.HANDLE(h), 60, buf, n.value, ctypes.byref(n)) != 0:
            return None
        us = _UNICODE_STRING.from_buffer(buf)
        return ctypes.string_at(us.Buffer, us.Length).decode("utf-16-le", "replace") if us.Buffer else ""
    finally:
        kernel32.CloseHandle(h)


def needs_admin(pid):
    """관리자 권한으로 실행한 프로그램인데 우리는 아닌가. 그러면 Windows 가 그 창의 그림(PrintWindow)을 주지 않는다."""
    if inject.is_admin():
        return False
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return True
    tok = wt.HANDLE()
    try:
        if not advapi32.OpenProcessToken(wt.HANDLE(h), 0x8, ctypes.byref(tok)):     # TOKEN_QUERY
            return True
        v, n = wt.DWORD(), wt.DWORD()
        advapi32.GetTokenInformation(tok, 20, ctypes.byref(v), 4, ctypes.byref(n))  # TokenElevation
        return bool(v.value)
    finally:
        if tok:
            kernel32.CloseHandle(tok)
        kernel32.CloseHandle(h)


def remote_session(table):
    """(원격 접속을 받는 중인가, 명령줄을 읽지 못해 확실하지 않은 프로세스 번호들). table: process_table()"""
    on, unknown = False, set()
    for name, pid, _ in table:
        need = REMOTE_SESSION.get(name)
        if need is None:
            continue
        if not need:
            on = True
            continue
        line = process_cmdline(pid)
        if line is None:
            unknown.add(pid)
        elif any(a.startswith(need) for a in line.split()):
            on = True
    return on, unknown


def process_table():
    """지금 실행 중인 프로세스 [(실행 파일 이름(소문자), 번호, 부모 번호)]. PC 에 따라 0.03초 넘게 걸린다."""
    size, need = 1 << 20, wt.ULONG()
    for _ in range(5):
        buf = ctypes.create_string_buffer(size)
        st = ctypes.windll.ntdll.NtQuerySystemInformation(5, buf, size, ctypes.byref(need)) & 0xFFFFFFFF   # SystemProcessInformation
        if st != 0xC0000004:                    # STATUS_INFO_LENGTH_MISMATCH: 자리가 모자라다
            break
        size = need.value + (1 << 16)
    out, at = [], 0
    while st == 0:
        p = _SYSTEM_PROCESS.from_buffer(buf, at)
        out.append((ctypes.wstring_at(p.Name.Buffer, p.Name.Length // 2).lower() if p.Name.Buffer else "", p.Pid, p.Parent))
        if not p.Next:
            break
        at += p.Next
    return out


def notify_corner_rect():
    """알림(토스트)이 뜨는 자리: 주 모니터 작업 영역의 오른쪽 아래."""
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    mon = user32.MonitorFromPoint(wt.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    sc = monitor_dpi_scale(r.left + 1, r.top + 1)
    w = min(round(400 * sc), (r.right - r.left) // 2)
    h = min(round(560 * sc), (r.bottom - r.top) * 2 // 3)
    return r.right - w, r.bottom - h, w, h


def monitor_dpi_scale(x, y):
    try:
        mon = user32.MonitorFromPoint(wt.POINT(x, y), 2)
        dx, dy = wt.UINT(), wt.UINT()
        if ctypes.windll.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return dx.value / 96.0
    except Exception:
        pass
    return _dpi_scale()


def _signed16(v):
    v &= 0xFFFF
    return v - 0x10000 if v & 0x8000 else v


def _paint_layered(hwnd, dib, x, y, blend=None):
    """LAYERED 창에 그림을 올린다(자리와 크기도 그림에 맞춘다). blend 가 없으면 그림의 픽셀마다 투명도를 쓴다."""
    sdc = user32.GetDC(None)
    try:
        user32.UpdateLayeredWindow(hwnd, sdc, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(dib.w, dib.h)),
                                   dib.dc, ctypes.byref(wt.POINT(0, 0)), 0,
                                   ctypes.byref(blend or BLENDFUNCTION(0, 0, 255, 1)), ULW_ALPHA)
    finally:
        user32.ReleaseDC(None, sdc)


def _fills(hwnd, frame, rect):
    """그 창이 rect 를 빈틈없이 덮는가(둥근 모서리로 뒤가 비치면 아니다)."""
    fx, fy, fw, fh = frame
    x, y, w, h = rect
    left, top, right, bottom = x - fx, y - fy, fx + fw - x - w, fy + fh - y - h
    if min(left, top, right, bottom) < 0:
        return False
    if user32.IsZoomed(hwnd):
        return True
    r = round(9 * monitor_dpi_scale(x + 1, y + 1))
    return not any(a < r and b < r for a in (left, right) for b in (top, bottom))


def _intersect(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x1, y1 = max(ax, bx), max(ay, by)
    x2, y2 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2 - x1, y2 - y1


def _dpi_scale(hwnd=None):
    try:
        return (user32.GetDpiForWindow(hwnd) if hwnd else 0) / 96.0 or \
            (user32.GetDpiForSystem() / 96.0)
    except Exception:
        return 1.0


def monitor_rect_at_cursor(work=True):
    pt = wt.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    mon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork if work else mi.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


# ---------------------------------------------------------------- 가림막
class Overlay:
    """kind="window": 고른 창을 따라다니는 가림막(id = 대상 hwnd).
    kind="panel": 화면에 둔 가림판/영역(id = 음수 번호). locked 면 클릭이 통과하고 움직이지 않는다."""

    def __init__(self, oid, label, kind="window", rect=None, locked=False):
        self.id = oid
        self.kind = kind
        self.target = oid if kind == "window" else None
        self.who = None           # 다시 켰을 때 같은 창인지 알아볼 값(window_who)
        self.label = label
        self.first_label = label  # 처음 이름(사용자가 바꾼 이름인지 알아보려고)
        self.rect = rect
        self.locked = locked
        self.enabled = True
        self.hwnd = None
        self.hook = None
        self.last = None
        self.big = None
        self.cap = None
        self.base = None          # 단색·이미지·위장 화면 그림(마우스 주변을 섞기 전)과 그 키
        self.base_key = None
        self.prev_key = None
        self.shown = False
        self.blocked = None       # 대상 바로 위에 넣지 못하게 막은 창(관리자 권한 프로그램의 창). 바뀌면 다시 넣어 본다
        self.marker = None        # 그럴 때 대상과 그 창 사이에 끼워 두는 보이지 않는 창
        self.capture_ok = True
        self.spot_ok = True       # '마우스 주변만 보기'에 쓸 창 내용을 받을 수 있는가
        self.admin = None         # 관리자 권한으로 실행한 프로그램이라 우리가 읽을 수 없는 창인가(None = 아직 안 봄)
        self.sizing = False
        self.style = None         # 이 가림막만의 모양(없으면 전체 설정을 따름)
        self.special = None       # "notify" = 알림 자리(설정으로 켜고 끔, 저장하지 않음)
        self.open = False         # 잠깐 보기로 연 모습을 나에게만 보여 주는 중인가(공유 화면에서는 계속 가려져 있다)
        self.peek = None          # 그것을 보여 주는 창(Peek)
        self.lens = None          # 마우스 주변을 나에게만 보여 주는 창(Lens)
        self.rest = 0.0           # 이 시각(monotonic) 전에는 다시 그리지 않음(나에게 안 보이는 동안 쉬엄쉬엄)
        self.full_monitor = False  # 모니터 전체를 덮는 가림([가림 풀기] 버튼이 붙음)
        self.monitor_dev = None    # full_monitor 가 덮는 화면 장치(해상도·배치가 바뀌면 따라간다)
        self.monitor_id = ""       # 그 모니터의 고유 이름(monitor_ids)
        self.away = False          # 그 모니터가 지금 연결되어 있지 않은가
        self.stray = False         # 그런데 그 자리에 다른 모니터가 들어와 있는가(엉뚱한 화면을 가리지 않게 숨긴다)
        self.parent = None         # 가린 창이 띄운 대화상자를 가리는 것이면 그 창의 id(목록에는 안 보인다)
        self.capture_only = False  # 내 화면엔 그대로, 캡처·공유에서만 가림(창 가림막만)
        self.aff_applied = False  # 대상 창을 캡처에서 뺀 상태인가
        self.alpha = 1.0          # 서서히 전환용 현재 불투명 비율(0~1)
        self.fading_out = False
        self.faded = 0.0          # 마지막으로 옅게 한 때
        self.orig_title = None    # 제목 바꾸기 전 원래 제목
        self.click = None         # 창 가림막의 클릭 통과(None = 설정의 기본값을 따름)
        self.fixed = False        # 가림판 위치·크기 고정(옮기기·크기 조절 막음)
        self.grip = None          # 클릭 통과 가림판을 옮기는 손잡이 (hwnd, dib, scale)
        self.grip_pos = None
        self.masked_title = None  # 우리가 마지막으로 써 넣은 제목(앱이 스스로 바꿨는지 가리기 위함)
        self.hook_pid = None      # 이 가림막이 쓰는 프로세스별 창 이벤트 훅의 pid
        self.aff_busy = False     # 도우미 호출이 진행 중인가(가림막마다 하나만)
        self.aff_retry = 0.0      # 이 시각(monotonic) 전에는 다시 시도하지 않음
        self.aff_heal = 0.0       # 이 시각 전에는 풀렸어도 다시 빼지 않음(그 프로그램이 계속 풀 때 되풀이하지 않게)
        self.aff_notify = False   # 끝나면 on_event("capture_only") 로 알릴 것인가
        self.aff_thread = None
        self.gpu = None           # GPU로 그리는 중이면 gpu.GpuCover(이때 hwnd 는 GPU 창)
        self.gpu_pending = None   # GPU로 바꾸는 중: (GpuCover, 새 창, 시작 시각) — 첫 화면이 나오면 바꿈
        self.gpu_fail = None      # GPU로 못 그린 이유(restyle 전까지 다시 시도하지 않음)
        self.pitch = None         # 실험: 잰 글자 줄 간격
        self.pitch_t = 0.0
        self.tint = None          # 실험: 자동으로 읽은 주변 색
        self.tint_t = 0.0

    @property
    def named(self):
        """사용자가 이름을 바꿨는가."""
        return self.label != self.first_label

    def rename(self, name):
        """처음 이름과 같으면(되돌렸으면) 바꾸지 않은 것으로 본다. 창 제목을 사용자가 붙인 이름으로 알고 저장하지 않게."""
        same = name in (None, "", self.first_label, strip_exe_suffix(self.first_label)[:60])
        self.label = self.first_label if same else name[:60]

    def free(self):
        for d in (self.big, self.cap, self.base):
            if d:
                d.free()
        self.big = self.cap = self.base = self.base_key = None


class Peek:
    """가림막 아래 모습을 통째로 보여 주는 창. 내용은 그 자리에 있는 창들의 실시간 그림(DWM 미리보기)이라
    실물과 똑같고, 받아서 그리는 일이 없다."""
    box = None                    # 가림막과 같은 자리·크기

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.shown = True
        self.rect = None
        self.t0 = time.monotonic()
        self.alpha = 1.0
        self.wins = []            # 비추는 창들(맨 아래부터)
        self.thumbs = []          # [창, 미리보기 핸들, 지금 놓은 (자리, 불투명도)]


class Lens:
    """마우스 주변만 보여 주는 창. gpu 면 wcgpu 가 그리고(가림막과 같은 크기), 아니면 그 주변만큼의 그림을 올린다."""

    def __init__(self, hwnd, gpu):
        self.hwnd = hwnd
        self.gpu = gpu
        self.shown = False
        self.box = None           # 가림막 안에서의 자리 (x, y, w, h), None = 가림막과 같음
        self.dib = None
        self.key = None


class Engine:
    CLASS = "WinCoverOverlay"

    def __init__(self, cfg):
        self.cfg = cfg
        self.overlays = {}          # id -> Overlay
        self._by_hwnd = {}          # 가림막 hwnd -> Overlay
        self._grips = {}            # 가림판 손잡이 hwnd -> Overlay
        self.lock = threading.Lock()
        self.cmds = queue.Queue()
        self.tid = None
        self.msgwnd = None
        self.ready = threading.Event()
        self.on_change = None       # 목록·상태가 바뀌면 부름(엔진 스레드에서)
        self.on_hotkey = None       # 단축키로 전체를 켜고 껐을 때 on_hotkey(on)
        self.on_event = None        # on_event(name, data): "region_done"(bool) 등
        self._wndproc = WNDPROC(self._proc)
        self._evproc = WINEVENTPROC(self._event)
        self._fg_hook = None
        self._interval = None
        self._last_change = 0.0
        self._drawn = 0.0           # 마지막 그리기가 끝난 때와 그때 걸린 시간(초)
        self._draw_cost = 0.0
        self._thread = None
        self.hotkey_ok = None
        self.panic_hotkey_ok = None
        self.window_hotkey_ok = None
        self._dismissed = set()
        self._aff_left = set()      # 지난번에 비정상 종료해서 캡처에서 빠진 채 남은 창
        self._last_scan = 0.0
        self._last_top = 0.0
        self._hl = None
        self._probe = None        # 순서의 기준으로 쓸 수 있는 창인지 알아보는 보이지 않는 창(_usable)
        self._hl_target = None
        self._hl_dib = None
        self._region_no = 0         # 마지막으로 붙인 '영역 N' 번호
        self._sel = None            # 영역 고르기 상태
        self._pw_cache = {}         # 합성용 PrintWindow DIB(hwnd -> Dib)
        self.sharing = False        # 방송·회의 중인가(share_auto 를 켰을 때만 본다)
        self.sharing_app = ""       # 그렇게 본 까닭이 된 프로그램
        self._share_now = None      # 살펴보는 스레드가 남긴 결과: 프로그램 이름, "" = 없음, None = 아직 모름
        self._share_seen = 0.0
        self._share_on = set()      # 방송·회의가 시작돼서 우리가 켠 가림막(끝나면 이것만 끈다)
        self._was_before = set()    # 그때의 _was_on
        self._watch_quit = threading.Event()
        self._ready = False         # 저장해 둔 가림막을 다 되살렸는가
        self._born = time.monotonic()
        self.remote_on = False      # 원격 접속을 받는 중인가(원격 화면이 곧 '내 화면')
        self._was_on = set()        # 모두 끄기 직전에 켜져 있던 가림막
        self._busy = {}             # 응답이 없던 프로그램의 스레드 -> 다시 물어볼 시각
        self._pw_busy = False       # 방금 그림을 못 받은 까닭이 '바빠서'인가
        self._name_hook = None      # 제목으로 자동 가리기를 쓰는 동안의 제목 바뀜 알림
        self._shield_owner = None   # 클릭 막이를 부탁한 우리 창
        self._remote_proc = False   # 살펴보는 스레드가 남긴 결과: 원격 접속을 받을 때만 도는 프로그램이 있는가
        self.panic = False          # 급할 때 모니터 전체 가리기 중
        self.idle = False           # 자리 비움(입력 없음)으로 단색 가림 중
        self._lock_hold = None      # 잠금(Win+L)을 푼 뒤 첫 입력 전까지 가림: 풀린 시각
        self.revealing = False      # '누르는 동안 보기' 키를 누르고 있음
        self._typed_t = 0.0         # 마지막으로 글자를 친 시각
        self._front = (0, False)    # (맨 앞 프로그램의 pid, 우리에게 눌린 키가 안 보이는 관리자 권한 프로그램인가)
        self._hold = None           # 그동안만 단축키로 등록해 둔 '누르는 동안 보기' 키
        self._hold_until = 0.0      # 그 키를 이때까지는 누르고 있는 것으로 본다
        self._border = {}           # 가리는 곳 테두리 창 {가림막 id: (hwnd, Dib, 사각형)}
        self._border_sig = None
        self._notify_id = None      # 알림 자리 가림판 id
        self._in_tick = False
        self._aff_q = queue.Queue()    # 도우미 스레드 -> 엔진 스레드 결과
        self._aff_hwnds = set()        # 우리가 캡처에서 뺀 창(비정상 종료 대비로 저장)
        self._draining = False
        self._drain_pending = False
        self._pid_hooks = {}           # pid -> [훅, 쓰는 가림막 수]
        self._auto_hook = None
        self._cloak_hook = None
        self._popups = {}           # 가린 창이 지금 띄운 메뉴·목록 창 -> 그 가린 창의 id
        self._last_auto = 0.0
        self._in_auto = False
        self._decoy_cache = None       # (exe, 시각, hwnd)
        self._pw_use = {}              # hwnd -> 마지막으로 쓴 시각
        self.gpu_available = False     # GPU로 그리기를 쓸 수 있는 PC인가(엔진 시작 때 확인)
        self._gpu_broken = False       # GPU 장치를 잃음: 이번 실행 동안 CPU로만
        self._peeking = False          # 잠깐 보기로 연 것이 하나라도 있는가
        self._leaving = []             # 목록에서는 빠졌고 서서히 사라지는 중인 가림막

    # ================================================= 다른 스레드에서 부르는 API
    def start(self):
        self._thread = threading.Thread(target=self.run, name="wincover-engine", daemon=True)
        self._thread.start()
        self.ready.wait(5)

    def post(self, *cmd):
        """명령: add(hwnd,label) toggle(id) enable(id,bool) remove(id) all(bool)
        restore(대상) = 저장해 둔 것을 그 모습대로 되살린다  set_up(id, 대상) = 있는 것을 그 모습으로
        restyle() redraw() hotkey() highlight(hwnd|None)
        add_panel(rect|None, locked=설정값, label=None, style=None, enabled=True, fixed=False)
        add_monitor(번호)
        lab_panel(bool, style=None) = 실험실 기능을 시험할 가림판(저장 안 함, 실험 효과는 여기만)
        select_region() lock(id,bool) style(id, dict|None) capture_only(id, bool)
        ready() = 저장해 둔 가림막을 다 되살렸다(그 뒤부터 방송·회의를 살핀다)
        shield(bool, 부탁한 창) = 고르는 동안 화면 전체에 클릭 막이(투명, 캡처엔 안 찍힘) quit()
        capture_only: 창 가림막을 '내 화면엔 그대로, 캡처·공유에서만 가리기'로. 결과는
        on_event("capture_only", (id, ok, 이유, 관리자 권한 필요 여부))
        style dict keys: cover_mode strength gray color("#rrggbb") opacity(0~100) image(path)
        image_fit(cover|contain|stretch|tile) cover_text"""
        self.cmds.put(cmd)
        if self.msgwnd:
            user32.PostMessageW(self.msgwnd, WM_APP, 0, 0)

    def stop(self, timeout=2):
        self.post("quit")
        if self._thread:
            self._thread.join(timeout)

    def snapshot(self):
        """[(id, label, enabled, capture_ok)] (창 가림막과 가림판 모두. 가림판 id 는 음수)"""
        with self.lock:
            return [(t, o.label, o.enabled, o.capture_ok) for t, o in self.overlays.items() if o.parent is None]

    def snapshot_ex(self):
        """목록에 보일 것: [{id, kind, label, enabled, capture_ok, locked, rect, …}]"""
        with self.lock:
            return [dict(id=t, kind=o.kind, label=o.label, enabled=o.enabled,
                         capture_ok=o.capture_ok, locked=self._click_through(o), rect=o.rect,
                         style=o.style, fixed=o.fixed,
                         special=o.special, capture_only=o.capture_only,
                         full_monitor=o.full_monitor, monitor_id=o.monitor_id, monitor_dev=o.monitor_dev, away=o.away,
                         named=o.named, who=o.who, gpu=o.gpu is not None,
                         spot_ok=o.spot_ok, admin=bool(o.admin))
                    for t, o in self.overlays.items() if o.parent is None]

    def covers_state(self):
        """다시 켰을 때 이어서 가릴 것: {panels: 영역, windows: 창, monitors: 모니터 전체}. at = 목록에서의 차례.
        지난번 것을 아직 다 되살리지 못했으면 None(반만 된 목록을 저장하지 않게)."""
        if not self._ready:
            return None
        out = {"panels": [], "windows": [], "monitors": []}
        with self.lock:
            own = [o for o in self.overlays.values() if not o.special and o.parent is None]
        was = self._was_on - self._share_on | self._was_before if self.sharing else self._was_on
        for at, o in enumerate(own):
            # 회의 때문에 켠 것은 꺼 둔 것으로 적는다(다시 켰을 때 아직 회의 중이면 다시 켜진다)
            r = dict(at=at, enabled=o.enabled and o.id not in self._share_on, was=o.id in was, style=o.style)
            if o.kind == "window":      # 제목은 개인 정보일 수 있으니 사용자가 붙인 이름만 적는다
                out["windows"].append(dict(r, id=o.target, who=o.who, locked=self._click_through(o),
                                           named=o.named, label=o.label if o.named else None))
            elif o.full_monitor:
                out["monitors"].append(dict(r, rect=list(o.rect), named=o.named, label=o.label,
                                            monitor_id=o.monitor_id, monitor_dev=o.monitor_dev))
            else:
                out["panels"].append(dict(r, rect=list(o.rect), label=o.label, locked=o.locked, fixed=o.fixed))
        out["windows"] += [dict(id=h, who=window_who(h), out=True) for h in list(self._dismissed) if user32.IsWindow(h)]
        return out

    def any_on(self):
        with self.lock:
            return any(o.enabled for o in self.overlays.values() if not o.special)

    def cover_rect(self, hwnd):
        """창 가림막이 덮을 영역. 제목 줄 포함이 꺼져 있으면 제목 줄 아래만."""
        x, y, w, h = frame_rect(hwnd)
        if not self.cfg.get("cover_titlebar", True):
            c = caption_height(hwnd, (x, y, w, h))
            y, h = y + c, h - c
        return x, y, w, h

    @property
    def window_mode(self):
        """가림막이 캡처에 찍힐 수 있는가. 그러면 화면이 아니라 대상 창을 직접 받아 그린다(흐린 것을 또 흐리지 않게)."""
        return bool(self.cfg.get("capture_blur", True) or self.cfg.get("capture_only_all", False)) or self.remote_now()

    def remote_now(self):
        """원격으로 이 화면을 보는 중인가(알아낸 것 + 설정에서 직접 켠 것).
        원격 화면은 캡처라서, 캡처에서 뺀 것은 거기서 안 보인다."""
        return bool(self.remote_on or self.cfg.get("remote_view", False))

    def _in_capture(self, o):
        """이 가림막이 캡처에도 찍혀야 하는가."""
        if self.cfg.get("capture_blur", True) or self.cfg.get("capture_only_all", False):
            # [공유 화면에서만]도 마찬가지: 대상이 빠진 자리를 채우고, 빠지기 전이거나 뺄 수 없는 창·가림판은 덮는다
            return True
        if o.capture_only and o.aff_applied:
            return True
        return self.remote_now() and not (o.full_monitor and o.special != "panic")

    # ================================================= 엔진 스레드
    def run(self):
        self.tid = kernel32.GetCurrentThreadId()
        kernel32.SetThreadPriority(wt.HANDLE(-2), 1)     # 지금 스레드를 '보통보다 높게': PC 가 바빠도 가림막이 제때 따라온다
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wndproc
        wc.hInstance = hinst
        wc.lpszClassName = self.CLASS
        wc.hCursor = user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW))
        user32.RegisterClassExW(ctypes.byref(wc))
        self.hinst = hinst
        # 메시지 전용 창: 명령·타이머·단축키를 받는다. 스레드 메시지와 달리 가림판을 끄는 동안
        # (시스템 이동·크기 조절 루프)에도 사라지지 않는다.
        self.msgwnd = user32.CreateWindowExW(0, self.CLASS, "WinCover", 0, 0, 0, 0, 0,
                                             HWND_MESSAGE, None, hinst, None)
        self._fg_hook = user32.SetWinEventHook(
            EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_MINIMIZEEND, None, self._evproc, 0, 0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        # 새 최상위 창이 뜨는 순간(자동 가리기를 바로 걸기 위해): 전역, 우리 프로세스 제외
        self._auto_hook = user32.SetWinEventHook(
            EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, None, self._evproc, 0, 0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        self._cloak_hook = user32.SetWinEventHook(
            EVENT_OBJECT_UNCLOAKED, EVENT_OBJECT_UNCLOAKED, None, self._evproc, 0, 0,
            WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        self._set_interval(SLOW_MS)
        self._register_hotkey()
        try:
            self.gpu_available = gpu_mod.available()
            if not self.gpu_available:
                log(f"gpu: off ({gpu_mod.reason})")
        except Exception:
            self.gpu_available = False
            log("gpu init error\n" + traceback.format_exc())
        threading.Thread(target=self._watch, name="wincover-watch", daemon=True).start()
        self.ready.set()
        self._find_leftover_aff()
        self._restore_leftover_titles()
        try:   # 잠금(Win+L)·해제 알림 받기
            ctypes.WinDLL("wtsapi32").WTSRegisterSessionNotification(self.msgwnd, 0)
        except Exception:
            pass
        if not self.cmds.empty():
            user32.PostMessageW(self.msgwnd, WM_APP, 0, 0)
        msg = wt.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            try:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            except Exception:
                log("loop error\n" + traceback.format_exc())
        self._watch_quit.set()
        self._shutdown_restore()
        for t in list(self.overlays):
            self._remove(t, notify=False, final=True)
        self._leave_step(now=True)
        if self.gpu_available:
            gpu_mod.shutdown()
        if self._fg_hook:
            user32.UnhookWinEvent(self._fg_hook)
        if self._auto_hook:
            user32.UnhookWinEvent(self._auto_hook)
        for hk in (self._name_hook, self._cloak_hook):
            if hk:
                user32.UnhookWinEvent(hk)
        for hk, _n in list(self._pid_hooks.values()):
            user32.UnhookWinEvent(hk)
        self._pid_hooks.clear()
        for hid in (1, 2, 3, 4):
            user32.UnregisterHotKey(self.msgwnd, hid)
        self._highlight(None)
        self._end_select(False, notify=False)
        self._set_shield(False, final=True)
        for h, d in getattr(self, "_unlock", []):
            user32.DestroyWindow(h)
            d.free()
        self._unlock = []
        for d in self._pw_cache.values():
            d.free()
        self._pw_cache.clear()

    def _set_interval(self, ms):
        if self._interval == ms or not self.msgwnd:
            return
        user32.SetTimer(self.msgwnd, 1, ms, None)
        self._interval = ms

    def _stage(self, name, fn):
        """한 단계가 실패해도 나머지(특히 그리기)는 계속 돌게 한다."""
        try:
            return fn()
        except Exception:
            log(f"tick {name} error\n" + traceback.format_exc())
            return None

    def _tick(self):
        if self._in_tick:
            return
        self._in_tick = True
        try:
            t0 = time.perf_counter()
            if t0 - self._last_scan > 1.0:
                self._last_scan = t0
                for name, fn in (("auto", self._scan_auto_apps), ("share", self._scan_share_apps),
                                 ("remote", self._scan_remote),
                                 ("notify", self._sync_notify_corner),
                                 ("monitors", self._sync_monitor_covers),
                                 ("titles", self._sync_titles), ("gc", self._gc_cache),
                                 ("dialogs", self._scan_dialogs), ("names", self._sync_name_hook),
                                 ("affinity", self._check_aff)):
                    self._stage(name, fn)
            self._stage("idle", self._check_idle)
            self._stage("reveal", self._poll_reveal)
            panel_open = any(o.open and o.kind == "panel" for o in self.overlays.values())
            if self._stage("fading", self._fading) or panel_open:   # 연 영역 아래의 창이 움직이면 바로 따라간다
                self._kick()
            if self._shield_owner and user32.IsHungAppWindow(self._shield_owner):
                self._stage("shield", lambda: self._set_shield(False, final=True))   # 우리 화면이 멈추면 클릭 막이도 푼다
            if getattr(self, "_shield_closing", False):
                self._stage("shield", lambda: self._set_shield(False))
            if self._hl_target:
                self._stage("highlight", lambda: self._highlight(self._hl_target))
            self._stage("sync", self.sync_all)
            self._stage("unlock", self._sync_unlock)
            self._stage("border", self._sync_border)
            t1 = time.perf_counter()
            base = (t1 - t0) * 1000
            # 한 번 그리는 데 오래 걸리면 그만큼 쉬었다 그려 CPU를 다 쓰지 않게 한다. 자리와 순서는 그와 상관없이
            # 늘 제때 맞춘다(그리기를 기다리느라 가림막이 늦게 따라오면 그 사이 내용이 보인다).
            if t1 >= self._draw_due():
                if self._stage("render", self.render_all):
                    self._last_change = time.monotonic()
                self._drawn = time.perf_counter()
                self._draw_cost = self._drawn - t1
            if self._active():
                spot = any(o.gpu is not None and o.gpu.params.nspots for o in self.overlays.values())
                wait = max(SPOT_MS if spot or panel_open else FAST_MS, int(base * 1.6))
            else:
                wait = max(SLOW_MS, int(base * 4))
            self._set_interval(wait)
        finally:
            self._in_tick = False

    def _active(self):
        return time.monotonic() - self._last_change < IDLE_AFTER

    def _draw_due(self):
        """다음에 그려도 되는 때(perf_counter)."""
        return self._drawn + self._draw_cost * (0.6 if self._active() else 3)

    def _kick(self):
        self._last_change = time.monotonic()
        self._set_interval(FAST_MS)

    # ------------------------------------------------- 단축키
    def _register_hotkey(self):
        """1 = 전체 켜기/끄기, 2 = 급할 때 모니터 전체 가리기, 3 = 현재 창 가리기. 결과는 ..._ok."""
        for hid, key, attr in ((1, "hotkey", "hotkey_ok"), (2, "panic_hotkey", "panic_hotkey_ok"),
                               (3, "window_hotkey", "window_hotkey_ok")):
            user32.UnregisterHotKey(self.msgwnd, hid)
            text = self.cfg.get(key, "")
            spec = parse_hotkey(text)
            if not spec:
                setattr(self, attr, None if not text else False)
                continue
            ok = bool(user32.RegisterHotKey(self.msgwnd, hid, spec[0] | MOD_NOREPEAT, spec[1]))
            setattr(self, attr, ok)
            if not ok:
                log(f"RegisterHotKey({key}) failed {ctypes.get_last_error()}")

    def _set_all(self, on):
        """모두 끄기 / 켜기. 다시 켤 때는 끄기 직전에 켜져 있던 것만 켠다(일부러 꺼 둔 것은 꺼진 채로)."""
        own = [o for o in self.overlays.values() if not o.special]   # 보스 키·알림 자리는 각자 자기 설정으로
        was = self._was_on & {o.id for o in own} if on else set()
        if not on and any(o.enabled for o in own):
            self._was_on = {o.id for o in own if o.enabled}
        for o in own:
            o.enabled = on and (not was or o.id in was)
            o.last = None
        if on:
            self._was_on = set()

    def _on_hotkey(self):
        if self._lock_hold is not None:      # 잠금 뒤 가림 중이면 먼저 그것을 푼다
            self.release_lock_hold()
            self._notify()
            return
        on = not self.any_on()
        self._set_all(on)
        self.sync_all()
        self._notify()
        if self.on_hotkey:
            try:
                self.on_hotkey(on)
            except Exception:
                log("on_hotkey error\n" + traceback.format_exc())
        self._notify()

    def _on_window_hotkey(self):
        """지금 쓰는(맨 앞) 창을 가린다. 이미 가리는 중이면 푼다(목록에는 남는다)."""
        fg = user32.GetForegroundWindow()
        root = user32.GetAncestor(fg, GA_ROOTOWNER) if fg else None     # 대화상자를 쓰는 중이면 그것을 띄운 창
        h = next((int(w) for w in (root, fg) if w and (int(w) in self.overlays or is_pickable(w))), None)
        state = None
        if h is not None:
            self._share_on.discard(h)
            o = self.overlays.get(h)
            if o is not None and o.enabled:
                o.enabled, o.last, state = False, None, "off"
            else:
                self._dismissed.discard(h)
                state = "on" if self._add(h, window_label(h)) else None
            self.sync_all()
            self._stage("titles", self._sync_titles)
            self._kick()
        self._fire("window_hotkey", state)
        self._notify()

    # ------------------------------------------------- 앱 자동 적용
    def _auto_soon(self):
        """새 창이 뜨거나 앞 창이 바뀌면 바로 자동 가리기를 검사한다(1초 주기를 기다리지 않게). 초당 10번까지."""
        if self._in_auto or not (self.cfg.get("auto_apps") or self.cfg.get("title_keywords")):
            return
        now = time.monotonic()
        if now - self._last_auto < 0.1:
            return
        self._last_auto = now
        self._in_auto = True
        try:
            self._scan_auto_apps()
            self.sync_all()
            self._kick()
        finally:
            self._in_auto = False

    def _early(self):
        """지난번에 가리던 것을 아직 되살리는 중인가. 그동안은 저절로 가리는 일을 미룬다(꺼 두었거나 뺀 창이 잠깐 가려지지 않게)."""
        return not self._ready and time.monotonic() - self._born < 10

    def _scan_auto_apps(self):
        apps = {a.lower() for a in self.cfg.get("auto_apps", []) if a}
        words = [k.lower() for k in self.cfg.get("title_keywords", []) if k]
        if not apps and not words or self._early():
            return
        added = False
        for h, label in list_windows():
            if h in self.overlays or h in self._dismissed:
                continue
            hit = apps and process_name(window_pid(h)).lower() in apps
            if not hit and words:
                title = window_text(h).lower()
                hit = any(wd in title for wd in words)
            if hit:
                added |= self._add(h, label)
        self._dismissed = {h for h in self._dismissed if user32.IsWindow(h)}
        if added:
            self._notify()

    def _sync_name_hook(self):
        """제목으로 자동 가리기를 쓸 때만 모든 창의 제목 바뀜을 듣는다(브라우저 탭을 바꾼 순간 바로 가리게)."""
        want = any(self.cfg.get("title_keywords", []))
        if want and not self._name_hook:
            self._name_hook = user32.SetWinEventHook(
                EVENT_OBJECT_NAMECHANGE, EVENT_OBJECT_NAMECHANGE, None, self._evproc, 0, 0,
                WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        elif not want and self._name_hook:
            user32.UnhookWinEvent(self._name_hook)
            self._name_hook = None

    def _title_changed(self, hwnd):
        words = [k.lower() for k in self.cfg.get("title_keywords", []) if k]
        if not words or hwnd in self._dismissed or self._early():
            return
        title = window_text(hwnd).lower()
        if any(w in title for w in words) and is_pickable(hwnd) and self._add(hwnd, window_label(hwnd)):
            self.sync_all()
            self._kick()
            self._notify()

    # ------------------------------------------------- 가린 창이 띄운 대화상자
    # 가린 창을 쓰는 동안 가림막은 '항상 위'라서, 그 창이 띄운 대화상자는 가림막 뒤에 숨어 안 보인다. 다른 창을
    # 쓰는 동안에는 반대로 가림막 앞에 또렷이 보인다. 그래서 대화상자에도 같은 모양의 가림막을 씌운다(목록에는
    # 안 보이고, 켜기·끄기와 모양은 가린 창을 따른다). 메뉴·말풍선은 읽고 누르는 것이라 그대로 두고, '항상 위'가
    # 아닌 메뉴(윈도우 11 탐색기 등)가 떠 있는 동안에는 가림막을 그 메뉴 바로 아래로 내린다.
    def _owned_kind(self, hwnd):
        """가린 창이 띄운 창이면 (그 가린 창의 id, "dialog" | "menu"), 상관없는 창이면 (None, None)."""
        none = (None, None)
        w = user32.GetWindow(hwnd, GW_OWNER)
        for _ in range(8):
            if not w:
                return none
            p = self.overlays.get(int(w))
            if p is not None and p.kind == "window" and p.parent is None:
                break
            w = user32.GetWindow(w, GW_OWNER)
        else:
            return none
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd) or is_cloaked(hwnd):
            return none
        ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        if ex & WS_EX_TRANSPARENT:
            return none
        x, y, w_, h_ = frame_rect(hwnd)
        _px, _py, pw, ph = frame_rect(p.target)
        if (ex & (WS_EX_LAYERED | WS_EX_NOREDIRECTIONBITMAP | WS_EX_NOACTIVATE)
                and w_ * h_ >= 0.9 * pw * ph):
            return none                     # 창 둘레 그림자나 화면을 두르는 투명한 창: 덮으면 엉뚱한 곳까지 가린다
        buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(hwnd, buf, 64)
        sc = _dpi_scale(hwnd)
        if (ex & WS_EX_NOACTIVATE or buf.value in ("#32768", "tooltips_class32")
                or w_ < 80 * sc or h_ < 40 * sc):
            return p.id, "menu"
        return p.id, "dialog"

    def _owned_shown(self, hwnd):
        """창이 새로 떴다: 가린 창의 대화상자면 바로 가리고, 가림막에 덮일 메뉴면 가림막을 그 아래로 내린다."""
        pid, kind = self._owned_kind(hwnd)
        if kind == "dialog":
            self._add(hwnd, "", parent=pid)
        elif kind == "menu" and not user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST:
            fg = user32.GetForegroundWindow()
            if fg and pid in (fg, user32.GetAncestor(fg, GA_ROOTOWNER)):
                self._popups[hwnd] = pid

    def _scan_dialogs(self):
        self._popups = {h: p for h, p in self._popups.items()
                        if p in self.overlays and user32.IsWindowVisible(h) and not is_cloaked(h)}
        if not any(o.kind == "window" and o.parent is None for o in self.overlays.values()):
            return
        found = {}

        def cb(hwnd, _):
            if user32.IsWindowVisible(hwnd) and user32.GetWindow(hwnd, GW_OWNER) and window_pid(hwnd) != MY_PID:
                pid, kind = self._owned_kind(hwnd)
                if kind == "dialog":
                    found[int(hwnd)] = pid
            return True
        user32.EnumWindows(WNDENUMPROC(cb), 0)
        for h in [h for h, o in self.overlays.items() if o.parent is not None and h not in found]:
            self._remove(h, notify=False)
        for h, pid in found.items():
            if h not in self.overlays:
                self._add(h, "", parent=pid)

    def _follow_parent(self, o):
        p = self.overlays.get(o.parent)
        if p is None:
            return False
        only = p.capture_only and time.monotonic() >= o.aff_retry    # 캡처에서 빼지 못한 것은 보통 가림막으로 둔다
        now = (p.enabled, p.style, p.click, only)
        if now != (o.enabled, o.style, o.click, o.capture_only):
            o.enabled, o.style, o.click, o.capture_only = now
            o.last = o.prev_key = None
            self._style(o)
        return True

    # ------------------------------------------------- 캡처에서만 가리기
    def _check_aff(self):
        """캡처에서 뺀 창이 정말 빠져 있는지 본다(뺐다가 바로 다시 넣거나 그 프로그램이 스스로 풀면 어긋난다)."""
        for o in list(self.overlays.values()):
            if (o.aff_applied and o.capture_only and not o.aff_busy and time.monotonic() >= o.aff_heal
                    and inject.window_affinity(o.target) == 0):
                o.aff_heal = time.monotonic() + 10
                o.aff_applied = False
                o.last = o.prev_key = None
                log("capture_only lost, again")
                self._apply_affinity(o)

    def _fire(self, name, data):
        if self.on_event:
            try:
                self.on_event(name, data)
            except Exception:
                log("on_event error\n" + traceback.format_exc())

    def _apply_affinity(self, o, notify=False):
        """o 의 상태에 맞게 대상 창을 캡처에서 빼거나 되돌린다. 도우미 호출은 다른 스레드에서 하고
        (엔진 스레드가 멈추지 않게) 결과는 WM_AFF_DONE 로 돌아와 _aff_done 이 처리한다.
        가림막마다 동시에 하나만 부르고, 실패하면 30초 동안은 다시 시도하지 않는다."""
        if notify:
            o.aff_notify = True
        want = o.capture_only and o.enabled
        if want == o.aff_applied:
            if o.aff_notify and not o.aff_busy:
                o.aff_notify = False
                self._fire("capture_only", (o.id, True, "", False))
            return
        if o.aff_busy or time.monotonic() < o.aff_retry:
            return
        if not inject.available():
            o.aff_retry = time.monotonic() + 30
            if want:
                o.capture_only = False
                o.aff_notify = False
                if o.parent is None:
                    self._fire("capture_only", (o.id, False,
                                                "이 버전에서는 쓸 수 없어요", False))
            return
        o.aff_busy = True
        th = threading.Thread(target=self._aff_worker, args=(o, o.target, want),
                              name="wincover-aff", daemon=True)
        o.aff_thread = th
        th.start()

    def _aff_worker(self, o, hwnd, want):
        try:
            res = inject.set_capture_hidden(hwnd, want)
        except Exception:
            log("aff worker error\n" + traceback.format_exc())
            res = (False, "알 수 없는 오류", False)
        self._aff_q.put((o, hwnd, want, res))
        if self.msgwnd:
            user32.PostMessageW(self.msgwnd, WM_AFF_DONE, 0, 0)

    def _aff_done(self):
        """도우미 결과 처리(엔진 스레드)."""
        while True:
            try:
                o, hwnd, want, (ok, why, need_admin) = self._aff_q.get_nowait()
            except queue.Empty:
                return
            try:
                o.aff_busy = False
                o.aff_thread = None
                alive = self.overlays.get(o.id) is o
                if ok:
                    o.aff_applied = want
                    (self._aff_hwnds.add if want else self._aff_hwnds.discard)(hwnd)
                else:
                    o.aff_retry = time.monotonic() + 30
                    if want and alive:
                        o.capture_only = False    # 못 하면 원래 방식(실제로 가리기)으로 둔다
                if alive:
                    self._style(o)      # 가림막 자신이 캡처에 찍히는지도 함께 바뀐다
                self._save_aff()
                log(f"capture_only {'on' if want else 'off'}: {ok} {why}")
                if not alive:
                    if ok and want:               # 켜는 사이에 가림막이 없어졌다 -> 되돌린다
                        self._restore_bg(hwnd)
                    self._check_aff()             # 그 사이에 같은 창을 다시 넣었으면 방금 되돌린 것을 다시 뺀다
                    continue
                # 그 사이에 원하는 상태가 바뀌었으면 이어서 맞춘다
                if ok and (o.capture_only and o.enabled) != o.aff_applied:
                    self._apply_affinity(o)
                    if o.aff_busy:
                        continue                  # 최종 결과가 나올 때 알린다
                if o.parent is None and (o.aff_notify or (not ok and want)):
                    o.aff_notify = False
                    self._fire("capture_only", (o.id, ok, why, need_admin))
                o.last = None
                o.prev_key = None
                self._kick()
                self._notify()
            except Exception:
                log("aff done error\n" + traceback.format_exc())

    def _restore_bg(self, hwnd):
        """창 하나를 캡처에서 되돌리는 일을 백그라운드로(결과는 _aff_hwnds 에만 반영)."""
        def work():
            try:
                ok = inject.set_capture_hidden(hwnd, False)[0]
            except Exception:
                ok = False
            if ok:
                self._aff_hwnds.discard(hwnd)
                self._save_aff()
        threading.Thread(target=work, name="wincover-aff-restore", daemon=True).start()

    def _save_aff(self):
        hw = sorted(self._aff_hwnds | {o.target for o in list(self.overlays.values()) if o.aff_applied})
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(AFF_STATE, "w", encoding="utf-8") as f:
                json.dump(hw, f)
        except OSError:
            pass

    def _find_leftover_aff(self):
        """지난번에 비정상 종료해서 캡처에서 빠진 채 남은 창을 찾아 둔다(되돌리는 것은 _restore_leftover_aff)."""
        try:
            with open(AFF_STATE, encoding="utf-8") as f:
                hws = json.load(f)
        except (OSError, ValueError):
            return
        if not isinstance(hws, list):
            hws = []
        for h in hws:
            try:
                h = int(h)
                if user32.IsWindow(h) and inject.window_affinity(h) == 0x11:
                    self._aff_hwnds.add(h)
            except Exception:
                pass
        self._aff_left = set(self._aff_hwnds)
        self._save_aff()

    def _restore_leftover_aff(self):
        """그 가운데 이제 캡처에서 빼지 않을 창을 되돌린다(백그라운드). 이어서 뺄 창은 그대로 둔다."""
        for h in self._aff_left:
            o = self.overlays.get(h)
            if not (o and o.capture_only and o.enabled):
                self._restore_bg(h)
        self._aff_left = set()

    def _shutdown_restore(self):
        """끝낼 때: 제목을 모두 되돌린 다음, 캡처에서 뺀 창을 동시에 되돌리고 다 끝나길 기다린다."""
        ovs = list(self.overlays.values())
        for o in ovs:
            try:
                self._restore_title(o)
            except Exception:
                log("restore title error\n" + traceback.format_exc())
        self._save_titles()
        targets = {}
        for o in ovs:
            if o.kind == "window" and (o.aff_applied or o.aff_busy or o.capture_only):
                targets[o.target] = o.aff_thread
        for h in list(self._aff_hwnds):
            targets.setdefault(h, None)
        results = {}

        def work(h, busy):
            try:
                if busy is not None:
                    busy.join(8)             # 켜는 중이던 호출이 먼저 끝나야 되돌릴 게 정해진다
                if user32.IsWindow(h):
                    results[h] = inject.set_capture_hidden(h, False)[0]
            except Exception:
                log("shutdown restore error\n" + traceback.format_exc())
        threads = [threading.Thread(target=work, args=(h, t), daemon=True) for h, t in targets.items()]
        for th in threads:
            th.start()
        end = time.monotonic() + 12
        for th in threads:
            th.join(max(0.1, end - time.monotonic()))
        self._aff_hwnds = {h for h in targets if not results.get(h, not user32.IsWindow(h))}
        for o in ovs:
            o.aff_applied = False
        self._save_aff()

    # ------------------------------------------------- 급할 때 모니터 전체 가리기
    def _add_panic_covers(self):
        have = {o.monitor_dev for o in self.overlays.values() if o.special == "panic"}
        for no, r, _ in list_monitors():
            dev = monitor_device_at(r)
            if dev in have:
                continue
            oid = self._add_panel(r, True, f"전체 가림 {no}")
            if oid:
                o = self.overlays[oid]
                o.special = "panic"
                o.full_monitor = True
                o.monitor_dev = dev
                o.style = {"cover_mode": "solid", "opacity": 100}

    def _set_panic(self, on):
        if on == self.panic:
            return
        self.panic = on
        if on:
            self._add_panic_covers()
        else:
            for oid in [k for k, o in self.overlays.items() if o.special == "panic"]:
                self._remove(oid, notify=False)
        log("panic " + ("on" if on else "off"))
        if self.on_event:
            try:
                self.on_event("panic", on)
            except Exception:
                log("on_event error\n" + traceback.format_exc())
        self.sync_all()
        self._notify()

    # ------------------------------------------------- 누르는 동안 보기 / 글자 치는 동안 보기
    def _watch_hold(self, spec):
        """관리자 권한 프로그램이 맨 앞에 있으면 Windows 가 눌린 키를 알려 주지 않는다. 그동안만 단축키로 등록해 두면
        누르고 있는 동안 알림(WM_HOTKEY)이 되풀이해 온다."""
        pid = window_pid(user32.GetForegroundWindow())
        if pid != self._front[0]:
            self._front = (pid, bool(pid) and needs_admin(pid))
        want = spec if self._front[1] else None
        if want != self._hold:
            if self._hold:
                user32.UnregisterHotKey(self.msgwnd, 4)
            self._hold = want
            if want and not user32.RegisterHotKey(self.msgwnd, 4, *want):
                log(f"RegisterHotKey(reveal_key) failed {ctypes.get_last_error()}")
        held = time.monotonic() < self._hold_until
        if held:
            self._kick()            # 떼면 바로 다시 가린다
        return held

    def _on_hold(self):
        """되풀이가 시작되기까지 걸리는 시간과 그 간격은 사용자의 키보드 설정에 따른다."""
        v, now = wt.DWORD(), time.monotonic()
        if now >= self._hold_until:         # 방금 눌렀다
            user32.SystemParametersInfoW(0x16, 0, ctypes.byref(v), 0)       # SPI_GETKEYBOARDDELAY 0~3 = 0.25~1초
            wait = (min(v.value, 3) + 1) * 0.25 + 0.1
        else:
            user32.SystemParametersInfoW(0x0A, 0, ctypes.byref(v), 0)       # SPI_GETKEYBOARDSPEED 0~31 = 초당 2.5~30번
            wait = 2 / (2.5 + min(v.value, 31) * 0.887) + 0.05
        self._hold_until = now + wait
        self._poll_reveal()

    def _poll_reveal(self):
        spec = parse_hotkey(self.cfg.get("reveal_key", ""))
        rv = self._watch_hold(spec) or (keys_down(spec) if spec else False)
        if self.cfg.get("reveal_typing", False):
            # Ctrl·Alt·Win 을 누른 채면 단축키이지 글자 치기가 아니다
            mod = any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x11, 0x12, 0x5B, 0x5C))
            if not mod:
                for vk in TYPING_VKS:
                    if user32.GetAsyncKeyState(vk) & 0x8001:
                        self._typed_t = time.monotonic()
                        break
        if rv != self.revealing:
            self.revealing = rv
            self.sync_all()
            self._kick()
        if self.cfg.get("reveal_typing", False) and time.monotonic() - self._typed_t < 3.0:
            self._kick()   # 치는 중에는 자주 확인해서 멈추면 바로 다시 가린다

    def _revealed(self, o):
        """[잠깐 보기]로 지금 열어 둘 가림막인가(누르는 동안·현재 창·입력 중). 자리를 비웠거나 잠갔다 푼 뒤에는
        열지 않는다. 현재 창·입력 중은 그 창이 띄운 대화상자도 함께 연다."""
        if self.idle or (o.special and o.special != "dialog"):
            return False
        if self.revealing:
            return True
        typing = (self.cfg.get("reveal_typing", False) and time.monotonic() - self._typed_t
                  <= float(self.cfg.get("reveal_typing_sec", 1.2)))
        if o.kind != "window" or not (typing or self.cfg.get("reveal_when_active", False)):
            return False
        fg = user32.GetForegroundWindow()
        return bool(fg) and (o.parent or o.target) in (fg, user32.GetAncestor(fg, GA_ROOTOWNER))

    # ------------------------------------------------- 나에게만 보여 주기
    # 가림막이 공유·녹화 화면에도 찍힐 때는, 잠깐 보려고 가림막을 걷으면 그 순간 공유 화면에도 내용이 나온다.
    # 그래서 가림막은 그대로 두고, 캡처에서 빠지는 창을 그 바로 위에 띄워 나만 보게 한다(규칙: 공유 화면은 가림을
    # 끌 때까지 계속 가려져 있다). 원격으로 쓰는 중이면 그 화면이 내 화면이므로 가림막 자체를 연다.
    def _private(self, o):
        """잠깐 보기로 연 것을 나에게만 보여 줘야 하는가."""
        if self.remote_now() or not self._in_capture(o):
            return False
        # 프로그램이 스스로 캡처를 막은 창은 가림막을 걷어도 공유 화면에 안 나온다(실시간 그림으로는 까맣다)
        return o.kind == "panel" or not inject.window_affinity(o.target)

    def _private_window(self, gpu=False):
        """캡처에서 빠지고 클릭이 통과하는 창. 캡처에서 뺄 수 없으면 만들지 않는다(안 열리는 편이 새는 것보다 낫다)."""
        h = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT
            | (WS_EX_NOREDIRECTIONBITMAP if gpu else 0), self.CLASS, "창가리기 잠깐 보기", WS_POPUP,
            0, 0, 10, 10, None, None, self.hinst, None)
        if h and not any(user32.SetWindowDisplayAffinity(h, a) for a in (WDA_EXCLUDEFROMCAPTURE, WDA_MONITOR)):
            user32.DestroyWindow(h)
            h = None
        return h

    @staticmethod
    def _views(o):
        """가림막 위에 겹쳐 둔 나에게만 보이는 창들(아래부터)."""
        return [v for v in (o.lens, o.peek) if v is not None]

    def _top_of(self, o):
        vs = self._views(o)
        return vs[-1].hwnd if vs else o.hwnd

    def _over(self, o, t):
        """대상 창 바로 위에 있는 창(우리 가림막과 거기 겹쳐 둔 창은 빼고)."""
        mine = {o.hwnd, *(v.hwnd for v in self._views(o))}
        w = user32.GetWindow(t, GW_HWNDPREV)
        while w in mine:
            w = user32.GetWindow(w, GW_HWNDPREV)
        return w

    def _usable(self, hw):
        """이 창을 순서의 기준으로 쓸 수 있는가. 보이지 않는 우리 창(_probe)을 그 바로 아래에 넣어 본다(되면 거기 남는다)."""
        self._probe = self._probe or self._marker_window()
        return hw == self._probe or bool(user32.SetWindowPos(self._probe, wt.HWND(hw), 0, 0, 0, 0, KEEP_POS))

    def _insert_after(self, o, t):
        """가림막을 대상 바로 위에 넣으려면 어느 창 아래에 넣어야 하는가. None = 지금 순서 그대로.

        관리자 권한으로 실행한 프로그램의 창은 숨은 창이라도 Windows 가 기준으로 쓰지 못하게 하고, 자리·크기
        바꾸기까지 통째로 거부한다(가림막이 안 보이거나 따라오지 않는다). 그럴 때는 다른 자리를 찾는다."""
        o.blocked = None
        prev = w = self._over(o, t)
        if not prev:
            return HWND_NOTOPMOST
        if self._usable(prev):
            return wt.HWND(self._probe)
        mine = {o.hwnd, *(v.hwnd for v in self._views(o))}
        normal = lambda hw: hw and not user32.GetWindowLongPtrW(hw, GWL_EXSTYLE) & WS_EX_TOPMOST
        # 1) 안 보이는 창은 가림막이 그 위로 가도 달라질 것이 없다
        while normal(w) and (not user32.IsWindowVisible(w) or user32.IsIconic(w) or is_cloaked(w)):
            w = user32.GetWindow(w, GW_HWNDPREV)
            if w == o.hwnd and o.shown:
                return None                 # 이미 제자리
            while w in mine:
                w = user32.GetWindow(w, GW_HWNDPREV)
            if normal(w) and self._usable(w):
                return wt.HWND(self._probe)
        # 2) 보이는 창이면 대상 창과 그 창 사이에 우리 창을 하나 끼워 기준으로 삼는다(화면은 그대로다). 대상 프로그램이
        #    답하지 않아도 기다리지 않는다: 이번에는 3)으로 덮어 두고, 끼워지면 다음 확인 때 제자리로 간다
        o.blocked = prev
        o.marker = o.marker or self._marker_window()
        if (user32.SetWindowPos(o.marker, wt.HWND(t), 0, 0, 0, 0, KEEP_POS) and user32.SetWindowPos(
                t, wt.HWND(o.marker), 0, 0, 0, 0, KEEP_POS | SWP_ASYNCWINDOWPOS)):
            self._kick()
        # 3) 그 창까지 덮는다(가릴 것이 드러나는 것보다 낫다)
        while normal(w):
            if self._usable(w):
                return wt.HWND(self._probe)
            w = user32.GetWindow(w, GW_HWNDPREV)
            while w in mine:
                w = user32.GetWindow(w, GW_HWNDPREV)
        return HWND_NOTOPMOST

    def _put_on(self, hw, below):
        """우리 창 hw 를 우리 창 below 바로 위에 놓는다."""
        prev = user32.GetWindow(below, GW_HWNDPREV)
        if prev == hw:
            return
        if not (prev and user32.SetWindowPos(hw, wt.HWND(prev), 0, 0, 0, 0, KEEP_POS)):
            # 맨 위이거나 기준으로 쓸 수 없는 창(관리자 권한 프로그램)이 위에 있으면: 아래에 넣은 뒤 서로 바꾼다
            user32.SetWindowPos(hw, wt.HWND(below), 0, 0, 0, 0, KEEP_POS)
            user32.SetWindowPos(below, wt.HWND(hw), 0, 0, 0, 0, KEEP_POS)

    def _place(self, o, insert, rect=None, flags=SWP_NOACTIVATE | SWP_NOOWNERZORDER):
        """가림막의 순서(insert)와 자리(rect, None = 그대로)를 바꾼다. 겹쳐 둔 창도 한꺼번에 옮긴다
        (따로 옮기면 그 사이에 가림막만 먼저 보인다)."""
        views = self._views(o)
        if rect is None:
            flags |= SWP_NOMOVE | SWP_NOSIZE
        x, y, w, h = rect or (0, 0, 0, 0)
        todo = [(o.hwnd, (x, y, w, h), flags)]
        for v in views:
            dx, dy, vw, vh = v.box or (0, 0, w, h)
            todo.append((v.hwnd, (x + dx, y + dy, vw, vh), flags if v.shown else flags & ~SWP_SHOWWINDOW))
        chain = not (insert is None or insert is HWND_TOPMOST or insert is HWND_NOTOPMOST)
        if chain:
            todo.reverse()          # 맨 위 창부터 차례로 그 아래에 넣는다
        steps, after = [], insert
        for hw, r, f in todo:
            steps.append((hw, after, r, f))
            if chain:
                after = wt.HWND(hw)
        if views:
            if rect and o.peek:
                o.peek.rect = tuple(rect)
            d = user32.BeginDeferWindowPos(len(steps))
            for hw, after, r, f in steps:
                d = user32.DeferWindowPos(d, hw, after, *r, f) if d else None
            if d and user32.EndDeferWindowPos(d):
                return
        for hw, after, r, f in steps:
            user32.SetWindowPos(hw, after, *r, f)

    def _stack(self, o):
        """겹쳐 둔 창들이 가림막 바로 위에 차례로 있게 한다(가림막이 '항상 위'면 그것들도)."""
        top = user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST
        below = o.hwnd
        for v in self._views(o):
            if user32.GetWindow(below, GW_HWNDPREV) != v.hwnd:
                if (user32.GetWindowLongPtrW(v.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST) != top:
                    user32.SetWindowPos(v.hwnd, HWND_TOPMOST if top else HWND_NOTOPMOST, 0, 0, 0, 0, KEEP_POS)
                self._put_on(v.hwnd, below)
            if v.shown and not user32.IsWindowVisible(v.hwnd):
                user32.ShowWindow(v.hwnd, 4)
            below = v.hwnd

    def _sync_views(self, o):
        """겹쳐 둔 창을 지금 상태에 맞춘다. 가림막 자리를 맞춘 바로 뒤에 부른다."""
        if not (o.open or o.peek or o.lens) or o.fading_out:
            return                      # 서서히 사라지는 중이면 다 사라진 뒤에 함께 없앤다
        if not o.shown:
            self._drop_views(o)
            return
        if o.open:
            self._sync_peek(o, self._rect_of(o))
        elif o.peek:
            self._drop_peek(o)
        self._stack(o)

    def _marker_window(self):
        return user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, self.CLASS, "창가리기 자리", WS_POPUP,
                                      0, 0, 1, 1, None, None, self.hinst, None)

    def _drop_views(self, o):
        self._drop_lens(o)
        self._drop_peek(o)

    def _pass_clicks(self, o):
        """통째로 연 동안에는 클릭도 아래 창으로 가게(가림막을 걷은 것과 같게)."""
        if not user32.IsWindow(o.hwnd):
            return
        cur = user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE)
        want = cur | WS_EX_TRANSPARENT if self._click_through(o) or o.peek else cur & ~WS_EX_TRANSPARENT
        if want != cur:
            user32.SetWindowLongPtrW(o.hwnd, GWL_EXSTYLE, want)

    # ---- 통째로 열기
    def _sync_peek(self, o, rect):
        p = o.peek
        if p is None:
            h = self._private_window()
            if not h:
                return
            user32.SetLayeredWindowAttributes(h, 0, 255, 0x1 | LWA_ALPHA)   # 비춘 창이 없는 곳(검은 바탕)은 비친다
            p = o.peek = Peek(h)
            if o.shown and self.cfg.get("fade", True):
                p.alpha = 0.0
            self._pass_clicks(o)
        elif p.alpha < 1.0:
            p.alpha = min(1.0, (time.monotonic() - p.t0) / FADE_SEC)
        x, y, w, h = rect
        if p.rect != tuple(rect):
            p.rect = tuple(rect)
            user32.SetWindowPos(p.hwnd, None, x, y, w, h, SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER)
        at = dict(self._windows_under(o, rect))
        old = []
        if list(at) != p.wins:
            old, p.thumbs, p.wins = p.thumbs, [], list(at)
            for hw in p.wins:
                th = ctypes.c_void_p()
                if dwmapi.DwmRegisterThumbnail(p.hwnd, hw, ctypes.byref(th)) == 0:
                    p.thumbs.append([hw, th, None, hw != o.target])
        for t in p.thumbs:
            fx, fy, fw, fh = at[t[0]]
            if t[3]:                    # 보이는 창이라지만 한 번도 그려지지 않은 창은 엉뚱한 크기의 빈 그림을 준다
                size = wt.SIZE()
                dwmapi.DwmQueryThumbnailSourceSize(t[1], ctypes.byref(size))
                if abs(size.cx - fw) > 64 or abs(size.cy - fh) > 64:
                    continue
                t[3] = False
            now = (fx - x, fy - y, fw, fh, round(255 * p.alpha))
            if now != t[2]:
                t[2] = now
                pr = THUMBNAIL(flags=0x1 | 0x4 | 0x8 | 0x10, opacity=now[4], visible=True, client_only=False)
                pr.dest = wt.RECT(now[0], now[1], now[0] + fw, now[1] + fh)
                dwmapi.DwmUpdateThumbnailProperties(t[1], ctypes.byref(pr))
        for t in old:                   # 새것을 위에 올린 뒤에 없애야 깜빡이지 않는다
            dwmapi.DwmUnregisterThumbnail(t[1])

    def _drop_peek(self, o):
        p, o.peek = o.peek, None
        if p is None:
            return
        user32.DestroyWindow(p.hwnd)
        for t in p.thumbs:
            dwmapi.DwmUnregisterThumbnail(t[1])
        o.rest = 0.0
        self._pass_clicks(o)

    def _windows_under(self, o, rect):
        """이 가림막이 없다면 그 자리에 보일 창들 [(창, 눈에 보이는 자리)], 맨 아래부터. 거기 있는 다른 가림막도
        들어간다(그것까지 열리지 않게)."""
        out = []
        start = o.hwnd if o.shown else o.target     # 여기부터 아래로. 새로 띄울 영역(None)이면 맨 위부터
        seen = start is None

        def cb(hwnd, _):
            nonlocal seen
            try:
                hw = int(hwnd)
                seen = seen or hw == start
                if (not seen or hw == o.hwnd or not user32.IsWindowVisible(hw) or user32.IsIconic(hw)
                        or is_cloaked(hw)):
                    return True
                if window_pid(hw) == MY_PID and _own_helper(hw):
                    c = self._by_hwnd.get(hw)
                    if c is None or (c.peek and c.peek.alpha >= 1.0):
                        return True         # 테두리·손잡이 같은 표시와, 통째로 열어 둔 가림막
                fr = frame_rect(hw)
                if fr[2] <= 0 or fr[3] <= 0 or not _intersect(fr, rect):
                    return True
                out.append((hw, fr))
                if (_fills(hw, fr, rect)
                        and not user32.GetWindowLongPtrW(hw, GWL_EXSTYLE) & (WS_EX_LAYERED | WS_EX_TRANSPARENT)):
                    return False            # 그 아래는 안 보인다
            except Exception:
                pass
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        return out[::-1]

    # ---- 마우스 주변만
    def _split_spots(self, o, rect):
        """덜 가릴 곳을 (가림막에 그릴 것, 나에게만 보이는 창에 그릴 것)으로 나눈다."""
        spots = self._spots(o, rect)
        return ([], spots) if spots and self._private(o) else (spots, [])

    def _need_lens(self, o, gpu):
        """마우스 주변을 그릴 창을 마련한다. 새로 만들었으면 True."""
        if o.lens is not None and o.lens.gpu == gpu:
            return False
        self._drop_lens(o)
        h = self._private_window(gpu)
        if not h:
            return False
        o.lens = Lens(h, gpu)
        if gpu:
            user32.SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA)
            user32.SetWindowPos(h, None, *window_rect(o.hwnd), SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER)
            o.gpu.view(h)
        return True

    def _show_lens(self, o, on):
        v = o.lens
        if v is None or v.shown == on:
            return
        v.shown = on
        if on:
            self._stack(o)
        else:
            user32.ShowWindow(v.hwnd, 0)

    def _drop_lens(self, o):
        v, o.lens = o.lens, None
        if v is None:
            return
        if v.gpu and o.gpu is not None:
            o.gpu.view(None)
        user32.DestroyWindow(v.hwnd)
        if v.dib:
            v.dib.free()

    def _draw_lens(self, o, rect, src_im, spots, st):
        """CPU: 마우스 주변을 나에게만 보이는 창에 그린다. 가림막 위에 겹치면 가림막에 바로 그린 것과 같은 모습이 된다.
        바뀌었으면 True."""
        if not spots or src_im is None:
            changed = o.lens is not None and o.lens.shown
            self._show_lens(o, False)
            if o.lens is not None and not (self._spot_on(o) and self._private(o)):
                self._drop_lens(o)
            return changed
        rx, ry, peak = self._spot_shape(o)
        w, h = src_im.size
        xs, ys = [c[0] for c in spots], [c[1] for c in spots]
        x0, y0 = max(0, min(xs) - rx), max(0, min(ys) - ry)
        x1, y1 = min(w, max(xs) + rx), min(h, max(ys) + ry)
        raw = src_im.crop((x0, y0, x1, y1))
        mode = st["cover_mode"]
        gray, two = bool(st["gray"]), bool(st.get("two_tone")) and mode in gpu_mod.MODE_IDS
        dim = round(255 * min(90, int(st.get("dim") or 0)) / 100) / 255.0 if mode == "near" else 0.0
        op = self._blend(o).SourceConstantAlpha / 255.0
        key = (tuple(spots), rx, ry, peak, (x0, y0, x1, y1), gray, two, dim, op, hash(raw.tobytes()))
        self._need_lens(o, False)
        v = o.lens
        if v is None:
            return False
        if v.key == key:
            self._show_lens(o, True)
            return False
        im = raw.convert("L").convert("RGB") if gray else raw
        if two:
            im = ImageOps.colorize(im.convert("L"), (52, 57, 64), (98, 106, 118))
        if dim > 0:
            im = Image.blend(im, Image.new("RGB", im.size), dim)
        if op < 1.0:
            im = Image.blend(raw, im, op)       # 비치는 가림막이 그대로 비추는 몫은 창 내용 그 자체다
        bw, bh = im.size
        if v.dib is None or (v.dib.w, v.dib.h) != (bw, bh):
            if v.dib:
                v.dib.free()
            v.dib = Dib(bw, bh)
        dst = QImage(v.dib.buffer(), bw, bh, bw * 4, QImage.Format_ARGB32_Premultiplied)
        dst.fill(0)
        self._draw_spots(o, dst, im, [(cx - x0, cy - y0) for cx, cy in spots], False)
        v.key, v.box = key, (x0, y0, bw, bh)
        _paint_layered(v.hwnd, v.dib, rect[0] + x0, rect[1] + y0)
        self._show_lens(o, True)
        return True

    # ------------------------------------------------- 서서히 전환
    def _fading(self):
        return bool(self._leaving) or any(o.fading_out or (o.shown and o.alpha < 1.0) or (o.peek and o.peek.alpha < 1.0)
                                          for o in self.overlays.values())

    def _fade_step(self, o):
        """사라지는 쪽으로만, 지난번부터 흐른 시간만큼 옅게(PC 가 바빠 늦게 불려도 제때 끝나게). 끝까지 갔으면 True.
        (다시 보일 때는 서서히가 아니라 바로 진하게: 흐려진 틈으로 내용이 새면 안 되므로)"""
        if not self.cfg.get("fade", True):
            o.alpha = 0.0 if o.fading_out else 1.0
            return True
        now = time.monotonic()
        step = now - o.faded if o.alpha < 1.0 else FAST_MS / 1000.0
        o.faded = now
        o.alpha = max(0.0, o.alpha - step / FADE_SEC) if o.fading_out else 1.0
        if o.gpu is not None and o.shown:
            self._gpu_push(o)
        elif o.big is not None and o.shown:
            r = self._rect_of(o)
            self._update_layered(o, r[0], r[1], o.big.w, o.big.h)
        return o.alpha <= 0.0 if o.fading_out else True

    # ------------------------------------------------- 가린 창 제목 바꾸기
    def _title_for(self, o):
        mode = self.cfg.get("title_mask", "off")
        if mode == "clear":
            return " "
        if mode == "custom":
            return self.cfg.get("title_text", "") or " "
        return None

    def _set_title(self, hwnd, text):
        """다른 프로그램 창 제목을 바꾼다(먹통이어도 0.5초 안에 돌아옴)."""
        res = ctypes.c_size_t(0)
        return bool(_SendMsgTimeout(hwnd, WM_SETTEXT, 0, text, SMTO_ABORTIFHUNG | SMTO_BLOCK,
                                    500, ctypes.byref(res)))

    def _save_titles(self):
        d = {str(o.target): o.orig_title for o in list(self.overlays.values())
             if o.kind == "window" and o.orig_title is not None}
        try:
            if d:
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(TITLE_STATE, "w", encoding="utf-8") as f:
                    json.dump(d, f, ensure_ascii=False)
            elif os.path.exists(TITLE_STATE):
                os.remove(TITLE_STATE)
        except OSError:
            pass

    def _restore_leftover_titles(self):
        """지난번에 비정상 종료해서 바뀐 채 남은 창 제목을 되돌린다.
        창 번호가 다른 창에 다시 쓰였을 수 있으므로 지금 제목이 우리가 쓴 글일 때만."""
        try:
            with open(TITLE_STATE, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(d, dict):
            masks = {" ", self.cfg.get("title_text", "") or " "}
            for k, title in d.items():
                try:
                    h = int(k)
                    if isinstance(title, str) and user32.IsWindow(h) and window_text(h) in masks:
                        self._set_title(h, title)
                except Exception:
                    pass
        try:
            os.remove(TITLE_STATE)
        except OSError:
            pass

    def _sync_titles(self):
        for o in list(self.overlays.values()):
            self._sync_title(o)

    def _sync_title(self, o):
        if o.kind != "window" or o.parent is not None or not user32.IsWindow(o.target):
            return
        want = self._title_for(o) if o.enabled else None
        cur = window_text(o.target)
        if want is not None:
            if o.orig_title is None:
                o.orig_title = cur
                self._save_titles()      # 가리기 전에 원래 제목을 파일에 남긴다
            elif cur != want and cur != o.masked_title:
                # 가린 사이에 앱이 스스로 제목을 바꿨다: 그게 새 '원래 제목'
                o.orig_title = cur
                self._save_titles()
            if cur != want:
                self._set_title(o.target, want)
            o.masked_title = want
        elif o.orig_title is not None:
            if cur != o.orig_title and (cur == o.masked_title or cur in (" ", "")):
                self._set_title(o.target, o.orig_title)
            o.orig_title = None
            o.masked_title = None
            self._save_titles()

    def _restore_title(self, o):
        if o.orig_title is not None and o.kind == "window" and user32.IsWindow(o.target):
            cur = window_text(o.target)
            if cur == o.masked_title or cur in (" ", ""):
                self._set_title(o.target, o.orig_title)
            # 앱이 그 사이 스스로 바꾼 제목이면 그대로 둔다
        o.orig_title = None
        o.masked_title = None
        self._save_titles()

    # ------------------------------------------------- 모니터 전체 가림의 [가림 풀기] 버튼
    def _sync_unlock(self):
        """모니터 전체를 덮으면 작업 표시줄·트레이까지 가려져 끄는 법을 못 찾을 수 있다.
        덮인 모니터마다 오른쪽 아래에 [가림 풀기] 버튼을 띄운다(캡처에는 안 찍힘)."""
        rects = sorted({tuple(o.rect) for o in self.overlays.values()
                        if o.full_monitor and o.enabled and o.rect and not o.away})
        if self._lock_hold is not None and self._lock_hold >= 0 and any(
                o.enabled for o in self.overlays.values() if not o.special):
            prim = next((r for _, r, p in list_monitors() if p), None)
            if prim and prim not in rects:
                rects = sorted(rects + [prim])
        if rects == getattr(self, "_unlock_sig", []):
            for h, _ in getattr(self, "_unlock", []):     # 다른 '항상 위' 창보다 위에
                user32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
            return
        for h, d in getattr(self, "_unlock", []):
            user32.DestroyWindow(h)
            d.free()
        self._unlock, self._unlock_sig = [], rects
        for (x, y, w, h) in rects:
            sc = monitor_dpi_scale(x + 1, y + 1)
            d = _to_dib(unlock_image(sc))
            bw, bh = d.w, d.h
            hw = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
                                        | WS_EX_TOPMOST, self.CLASS, "창가리기 가림 풀기", WS_POPUP,
                                        0, 0, bw, bh, None, None, self.hinst, None)
            user32.SetWindowDisplayAffinity(hw, WDA_EXCLUDEFROMCAPTURE)
            margin = round(16 * sc)
            self._show_layered(hw, d, x + w - bw - margin, y + h - bh - margin - round(48 * sc))
            self._unlock.append((hw, d))

    def release_lock_hold(self):
        """잠금 뒤 가림을 푼다(엔진 스레드 밖에서는 post("release_lock"))."""
        if self._lock_hold is not None:
            self._lock_hold = None
            self._check_idle()

    def _unlock_all(self):
        self.release_lock_hold()
        if self.panic:
            self._set_panic(False)
        for o in self.overlays.values():
            if o.full_monitor:
                o.enabled, o.last = False, None     # 목록에는 남긴다(다시 켤 수 있게)
        self.sync_all()
        log("unlock monitor covers")
        if self.on_event:
            try:
                self.on_event("unlocked", True)
            except Exception:
                log("on_event error\n" + traceback.format_exc())
        self._sync_unlock()
        self._notify()

    # ------------------------------------------------- 자리 비움 자동 가리기
    def _check_idle(self):
        sec = int(self.cfg.get("idle_cover_sec", 0) or 0)
        idle = bool(sec) and idle_seconds() >= sec
        if self._lock_hold is not None and self._lock_hold >= 0 and not self.any_on():
            self._lock_hold = None      # 가리는 것이 없으면 이어 갈 것도 없다(나중에 추가한 창이 단색이 되지 않게)
        if self._lock_hold is not None:
            idle = True      # 잠갔다 풀어도 계속 가린다. [가림 풀기]·트레이·단축키로 직접 푼다
        if idle != self.idle:
            self.idle = idle
            for o in self.overlays.values():
                o.prev_key = None
            self._kick()
            self._notify()

    # ------------------------------------------------- 공유 중 표시 테두리(캡처엔 안 찍힘)
    def _sync_border(self):
        """가리는 중인 곳마다 둘레에 얇은 파란 테두리(내 화면에만, 캡처엔 안 찍힘).
        무엇을 가리고 있는지 한눈에 보이게. 가림막 바로 위에 놓는다."""
        want = bool(self.cfg.get("share_border", False))
        live = {}
        if want:
            for oid, o in self.overlays.items():
                if (o.shown and o.enabled and o.hwnd and o.special not in ("panic", "dialog")
                        and user32.IsWindowVisible(o.hwnd)):
                    live[oid] = o
        if not isinstance(self._border, dict):
            for h, d in self._border:
                user32.DestroyWindow(h)
                d.free()
            self._border = {}
        for oid in [k for k in self._border if k not in live]:
            h, d, _ = self._border.pop(oid)
            user32.DestroyWindow(h)
            d.free()
        for oid, o in live.items():
            r = window_rect(o.hwnd)
            if r[2] <= 0 or r[3] <= 0:
                continue
            ent = self._border.get(oid)
            if ent is None:
                ent = (self._make_helper_window("창가리기 표시", WS_EX_TRANSPARENT), None, None)
            h, d, last = ent
            if d is None or (d.w, d.h) != (r[2], r[3]):
                if d:
                    d.free()
                d = self._frame_image(r[2], r[3], _dpi_scale(o.hwnd) * 0.6, fill_alpha=0)
                last = None
            if last != r:
                _paint_layered(h, d, r[0], r[1])
            # 가림막(과 거기 겹쳐 둔 창) 바로 위에(가림막이 '항상 위'면 테두리도 '항상 위')
            top = self._top_of(o)
            if user32.GetWindow(top, GW_HWNDPREV) != h:
                if user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST:
                    user32.SetWindowPos(h, HWND_TOPMOST, 0, 0, 0, 0, KEEP_POS)
                else:
                    if user32.GetWindowLongPtrW(h, GWL_EXSTYLE) & WS_EX_TOPMOST:
                        user32.SetWindowPos(h, HWND_NOTOPMOST, 0, 0, 0, 0, KEEP_POS)
                    self._put_on(h, top)
            if not user32.IsWindowVisible(h):
                user32.ShowWindow(h, 4)
            self._border[oid] = (h, d, r)

    # ------------------------------------------------- 실행 중인 프로그램 살피기(원격 접속, 방송·회의)
    def _watch(self):
        """원격 접속을 받는 중인지, 방송·회의 중인지 본다. 프로그램 목록은 PC 에 따라 0.1초까지 걸리고 소리 장치도 늦게 답할 수
        있어서, 그동안 가림막이 멈칫하지 않게 따로 돈다. 바뀐 것만 엔진에 알리고, 그에 맞춰 바꾸는 것은 _scan_remote·_scan_share_apps."""
        table, unsure, again, meet, failed = [], set(), False, None, False
        while True:
            try:
                now = process_table() or table          # 못 받았으면 지난번 것으로
                if now != table or again:
                    table = now
                    on, unknown = remote_session(table)
                    again, unsure = bool(unknown - unsure), unknown     # 막 켜진 것은 아직 못 읽었을 수 있다: 한 번 더 본다
                    if on != self._remote_proc:
                        self._remote_proc = on
                        self.post("watch")
                if self.cfg.get("share_auto", False):
                    meet = meet or meeting.Watcher()
                    app = meet.check(self._share_apps(), table)
                    if app != self._share_now:
                        self._share_now = app
                        self.post("watch")
                elif meet:
                    meet.close()
                    meet = None
            except Exception:
                if not failed:              # 되풀이되어도 한 번만 남긴다
                    failed = True
                    log("watch error\n" + traceback.format_exc())
            if self._watch_pause():
                break
        if meet:
            meet.close()

    def _watch_pause(self):
        """다음에 볼 때까지 쉰다: 1초, 가리는 것도 없고 방송·회의도 안 살피면 10초(가리면 바로 다시 본다). 끝낼 때가 되면 True."""
        for _ in range(10):
            if self._watch_quit.wait(1.0):
                return True
            if self.cfg.get("share_auto", False) or self.any_on():
                break
        return False

    # ------------------------------------------------- 방송·회의 프로그램 연동
    def _share_apps(self):
        return {a.lower() for a in (self.cfg.get("share_apps") or SHARE_APPS_DEFAULT)}

    def _scan_share_apps(self):
        if not self.cfg.get("share_auto", False):
            self._share_now = None
            self._share_on = set()
            if self.sharing:
                self.sharing, self.sharing_app = False, ""
                self._notify()
            return
        if self._early():
            return          # 지금 켜면 빠지는 것이 생긴다
        if self._share_now is not None:
            self._set_sharing(self._share_now)

    def _set_sharing(self, app):
        """방송·회의가 시작되면 가릴 대상을 모두 켜고, 끝나면 그때 켠 것만 끈다(원래 켜 둔 것은 그대로)."""
        now = time.monotonic()
        if app:
            self._share_seen = now
        elif self.sharing and self.sharing_app in self._share_apps() and now - self._share_seen < SHARE_HOLD:
            return
        if bool(app) == self.sharing:
            if app != self.sharing_app:
                self.sharing_app = app
                self._notify()
            return
        self.sharing, self.sharing_app = bool(app), app
        own = {o.id: o for o in self.overlays.values() if not o.special}
        if app:
            turned = [o for o in own.values() if not o.enabled]
            self._share_on, self._was_before = {o.id for o in turned}, set(self._was_on)
        else:
            turned = [o for i, o in own.items() if i in self._share_on and o.enabled]
            # 끝난 뒤의 '전체 켜기'가 회의 때만 켜지던 것까지 켜지 않게
            self._was_on = self._was_on - self._share_on | self._was_before
            self._share_on = set()
        for o in turned:
            o.enabled = bool(app)
            o.last = None
        log("sharing " + ("on" if app else "off"))      # 어떤 프로그램인지는 남기지 않는다
        self._fire("sharing", (bool(app), app, len(turned)))
        self.sync_all()
        self._notify()

    def _scan_remote(self):
        """원격 접속이 시작·종료되면 가림막과 표시가 원격 화면에도 보이게(안 보이게) 바꾼다."""
        on = self._remote_proc or bool(user32.GetSystemMetrics(0x1000))     # SM_REMOTESESSION
        if on == self.remote_on:
            return
        self.remote_on = on
        log("remote " + ("on" if on else "off"))
        self._restyle()
        self._kick()
        self._notify()

    def _restyle(self):
        """클릭 통과·캡처에 찍히는지·그리는 방식을 모든 가림막에 다시 맞춘다."""
        self._apply_helper_affinity()
        for o in self.overlays.values():
            if not self.cfg.get("fade", True) and not o.fading_out and o.alpha != 1.0:
                o.alpha = 1.0       # 서서히 끄면 남은 반투명을 풀고 다시 그린다
            self._style(o)
            if o.gpu_pending:
                self._style(o, o.gpu_pending[1])
            o.gpu_fail = None       # GPU로 그리기를 다시 따져 본다(use_gpu 를 바꿨을 수 있음)
            o.spot_ok = True
            o.last = None
            o.prev_key = None

    def _sync_monitor_covers(self):
        """해상도·배치가 바뀌면 모니터 전체 가림도 새 크기로(늘어난 자리가 드러나지 않게).
        뽑힌(꺼진) 모니터의 것은 그 자리에 그대로 두어, 다시 켜지면 그 모니터를 계속 가린다."""
        if self.panic:
            self._add_panic_covers()        # 보스 키로 가린 사이에 켜진 모니터도
        covers = [o for o in self.overlays.values() if o.full_monitor and (o.monitor_dev or o.monitor_id)]
        if not covers:
            return
        rects, ids, was = monitor_devices(), monitor_ids(), [(o.away, o.stray) for o in covers]
        for o in covers:
            now = find_monitor(o.monitor_id, o.monitor_dev, rects, ids)
            o.monitor_dev, r = now or o.monitor_dev, rects.get(now)
            o.away = r is None
            o.stray = o.away and any(_intersect(o.rect, q) for q in rects.values())
            if r and tuple(o.rect) != tuple(r):
                user32.SetWindowPos(o.hwnd, None, r[0], r[1], r[2], r[3],
                                    SWP_NOACTIVATE | SWP_NOZORDER)
        if was != [(o.away, o.stray) for o in covers]:
            self._notify()

    def _add_monitor(self, no=None, how=None):
        """모니터 전체를 덮는 가림. no = 지금의 모니터 번호, how = 저장해 둔 것(그 모니터가 연결되어 있지 않아도 목록에 둔다).
        이미 가린 모니터면 또 만들지 않는다."""
        rects, ids, mons = monitor_devices(), monitor_ids(), list_monitors()
        if how is None:
            rect = next((r for n, r, _p in mons if n == no), None)
            dev = monitor_device_at(rect) if rect else None
            mid = (ids.get(dev) or [""])[0]
        else:
            mid, dev = how.get("monitor_id") or "", how.get("monitor_dev")
            now = find_monitor(mid, dev, rects, ids)
            dev, rect = now or dev, rects.get(now) or how.get("rect")
            no = next((n for n, r, _p in mons if r == rect), None) if now else None
        if not rect:
            return False
        o = next((v for v in self.overlays.values() if v.full_monitor and not v.special
                  and (mid and v.monitor_id == mid or dev and v.monitor_dev == dev and not (mid and v.monitor_id))), None)
        if o is None:
            name = f"모니터 {no}" if no is not None else "모니터" if how.get("named") else how.get("label") or "모니터"
            o = self.overlays.get(self._add_panel(rect, True, name))
            if o is None:
                return False
            o.full_monitor, o.monitor_dev, o.monitor_id = True, dev, mid
            self._style(o)              # 모니터 전체 가림은 캡처 규칙이 다르다
            self._sync_monitor_covers()
        elif how is None:
            o.enabled, o.last = True, None
        if how is not None:
            self._set_up(o, how)
        return True

    # ------------------------------------------------- 알림 자리 가리기
    def _sync_notify_corner(self):
        want = bool(self.cfg.get("notify_cover", False))
        if want and self.cfg.get("share_auto", False) and self.cfg.get("notify_only_sharing", True):
            want = self.sharing
        o = self.overlays.get(self._notify_id) if self._notify_id is not None else None
        if want and not o:
            nid = self._add_panel(notify_corner_rect(), True, "알림 자리")
            if nid:
                self._notify_id = nid
                self.overlays[nid].special = "notify"
                self._notify()
        elif not want and o:
            self._remove(self._notify_id, notify=True)
            self._notify_id = None
        elif o and not o.sizing:
            r = notify_corner_rect()       # 해상도·작업 표시줄이 바뀌면 따라간다
            if tuple(o.rect) != r and o.locked:
                user32.SetWindowPos(o.hwnd, None, r[0], r[1], r[2], r[3],
                                    SWP_NOACTIVATE | SWP_NOZORDER)
                o.rect = r

    # ------------------------------------------------- 고르기 강조 테두리(캡처에는 안 잡힘)
    def _frame_image(self, w, h, scale, fill_alpha=40):
        d = Dib(w, h)
        bw = max(3, round(4 * scale))
        img = QImage(d.buffer(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        col = QColor(*ACCENT)
        p.fillRect(0, 0, w, bw, col)
        p.fillRect(0, h - bw, w, bw, col)
        p.fillRect(0, 0, bw, h, col)
        p.fillRect(w - bw, 0, bw, h, col)
        if fill_alpha:
            a = fill_alpha / 255.0
            p.fillRect(bw, bw, max(0, w - 2 * bw), max(0, h - 2 * bw),
                       QColor(*(int(v * a) for v in ACCENT), fill_alpha))
        p.end()
        return d

    def _show_layered(self, hwnd, dib, x, y, topmost=True):
        _paint_layered(hwnd, dib, x, y)
        user32.SetWindowPos(hwnd, HWND_TOPMOST if topmost else None, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)

    def helper_affinity(self):
        """강조 테두리·공유 중 표시·영역 고르기 같은 도우미 표시의 캡처 설정.
        보통은 캡처에서 뺀다. 원격 접속으로 쓰는 중이면 원격 화면도 캡처라서 안 보이므로 빼지 않는다."""
        return WDA_NONE if self.remote_now() else WDA_EXCLUDEFROMCAPTURE

    def _apply_helper_affinity(self):
        hs = [self._hl] + [v[0] for v in self._border.values()] + list(self._grips)
        if self._sel:
            hs += [self._sel["dim"], self._sel["box"]]
        for h in hs:
            if h:
                user32.SetWindowDisplayAffinity(h, self.helper_affinity())

    def _make_helper_window(self, title, ex_extra=0):
        h = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TOPMOST | ex_extra,
            self.CLASS, title, WS_POPUP, 0, 0, 10, 10, None, None, self.hinst, None)
        user32.SetWindowDisplayAffinity(h, self.helper_affinity())
        return h

    def _highlight(self, target):
        if not target or not user32.IsWindow(target) or user32.IsIconic(target):
            self._hl_target = None
            if self._hl:
                user32.SetWindowPos(self._hl, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE
                                    | SWP_NOACTIVATE | SWP_HIDEWINDOW | SWP_NOZORDER)
            return
        self._hl_target = target
        if not self._hl:
            self._hl = self._make_helper_window("창가리기 강조", WS_EX_TRANSPARENT)
        x, y, w, h = frame_rect(target)
        if w <= 0 or h <= 0:
            return
        if self._hl_dib is None or (self._hl_dib.w, self._hl_dib.h) != (w, h):
            if self._hl_dib:
                self._hl_dib.free()
            self._hl_dib = self._frame_image(w, h, _dpi_scale(target))
        self._show_layered(self._hl, self._hl_dib, x, y)

    # ------------------------------------------------- 영역 고르기(끌어서 사각형)
    def _begin_select(self):
        if self._sel:
            return
        vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
        vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
        dim = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TOPMOST,
                                     self.CLASS, "창가리기 영역 고르기", WS_POPUP,
                                     vx, vy, vw, vh, None, None, self.hinst, None)
        user32.SetWindowDisplayAffinity(dim, self.helper_affinity())
        user32.SetLayeredWindowAttributes(dim, 0, 90, LWA_ALPHA)
        box = self._make_helper_window("창가리기 영역", WS_EX_TRANSPARENT)
        self._sel = dict(dim=dim, box=box, start=None, rect=None, dib=None,
                         t0=time.monotonic())
        user32.ShowWindow(dim, 5)
        user32.SetForegroundWindow(dim)
        user32.SetCapture(dim)

    def _select_update(self, x, y):
        s = self._sel
        if not s or not s["start"]:
            return
        sx, sy = s["start"]
        r = (min(sx, x), min(sy, y), abs(x - sx), abs(y - sy))
        s["rect"] = r
        if r[2] < 4 or r[3] < 4:
            return
        if s["dib"] is None or (s["dib"].w, s["dib"].h) != (r[2], r[3]):
            if s["dib"]:
                s["dib"].free()
            s["dib"] = self._frame_image(r[2], r[3], _dpi_scale(), fill_alpha=0)
        self._show_layered(s["box"], s["dib"], r[0], r[1])

    def _end_select(self, ok, notify=True):
        s = self._sel
        if not s:
            return
        self._sel = None
        user32.ReleaseCapture()
        for h in (s["box"], s["dim"]):
            if h:
                user32.DestroyWindow(h)
        if s["dib"]:
            s["dib"].free()
        rect = s["rect"]
        min_px = round(24 * _dpi_scale())
        created = False
        if ok and rect and rect[2] >= min_px and rect[3] >= min_px:
            created = bool(self._add_panel(rect, self._click_default()))
        if notify and self.on_event:
            try:
                self.on_event("region_done", created)
            except Exception:
                log("on_event error\n" + traceback.format_exc())
        if created:
            self._notify()

    # ------------------------------------------------- 고르는 동안 클릭 막이
    def _set_shield(self, on, final=False, owner=None):
        """창·색을 화면에서 고를 때 그 클릭이 아래 프로그램에 가지 않게 화면 전체를 덮는다.
        거의 투명(1/255)하고 캡처에서도 빠지므로 보이지 않는다."""
        self._shield_owner = owner if on else None
        if on:
            self._shield_closing = False
        if on and not getattr(self, "_shield", None):
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
            h = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TOPMOST
                                       | WS_EX_NOACTIVATE, self.CLASS, "창가리기 고르기", WS_POPUP,
                                       vx, vy, vw, vh, None, None, self.hinst, None)
            user32.SetWindowDisplayAffinity(h, WDA_EXCLUDEFROMCAPTURE)
            user32.SetLayeredWindowAttributes(h, 0, 1, LWA_ALPHA)
            user32.ShowWindow(h, 4)   # SW_SHOWNOACTIVATE
            self._shield = h
        elif not on and getattr(self, "_shield", None):
            if not final and any(user32.GetAsyncKeyState(k) & 0x8000 for k in (1, 2)):
                # 누른 채 없애면 떼는 신호가 아래 프로그램으로 가 메뉴가 뜬다: 뗄 때 없앤다
                self._shield_closing = True
                self._kick()
                return
            self._shield_closing = False
            user32.DestroyWindow(self._shield)
            self._shield = None

    # ------------------------------------------------- 가림판
    def _add_panel(self, rect, locked=True, label=None, style=None):
        if rect is None:
            mx, my, mw, mh = monitor_rect_at_cursor()
            sc = monitor_dpi_scale(mx + mw // 2, my + mh // 2)
            w, h = round(420 * sc), round(260 * sc)
            rect = (mx + (mw - w) // 2, my + (mh - h) // 2, w, h)
        rect = tuple(int(v) for v in rect)
        if label is None:
            self._region_no += 1
            label = f"영역 {self._region_no}"
        oid = -1
        while oid in self.overlays:
            oid -= 1
        o = Overlay(oid, label, "panel", rect, locked)
        o.style = dict(style) if style else None
        o.hwnd = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TOPMOST, self.CLASS,
            "창가리기 가림판", WS_POPUP, rect[0], rect[1], rect[2], rect[3], None, None,
            self.hinst, None)
        if not o.hwnd:
            return None
        self._by_hwnd[int(o.hwnd)] = o
        self._style(o)
        with self.lock:
            self.overlays[oid] = o
        log("add panel")
        return oid          # 새 가림판의 id(음수). 빈 번호를 다시 쓰므로 min() 으로 찾으면 틀린다

    # ------------------------------------------------- 클릭 통과 가림판의 손잡이
    def _grip_wanted(self, o):
        return (o.kind == "panel" and o.locked and not o.fixed and not o.full_monitor
                and o.special != "notify"
                and o.enabled and o.shown and not o.open and not o.fading_out)

    def _drop_grip(self, o):
        if o.grip:
            h, d, _ = o.grip
            self._grips.pop(int(h), None)
            user32.DestroyWindow(h)
            d.free()
        o.grip = None
        o.grip_pos = None

    def _sync_grip(self, o, retop=False, show=True):
        """클릭이 통과하는 가림판은 직접 잡을 수 없으니, 왼쪽 위에 작은 손잡이를 띄운다
        (끌면 옮기기, 오른쪽 클릭하면 메뉴, 더블클릭하면 클릭 통과 끄기). 캡처에는 안 잡힌다."""
        if not show or not self._grip_wanted(o):
            if o.grip:
                self._drop_grip(o)
            return
        x, y, w, h = o.rect
        sc = monitor_dpi_scale(x + 1, y + 1)
        drag = getattr(self, "_grip_drag", None)
        if o.grip and o.grip[2] != sc and not (drag and drag[0] is o):
            self._drop_grip(o)          # 끄는 중에 없애면 배율이 다른 모니터 경계에서 끌기가 끊긴다
        if not o.grip:
            d = _to_dib(grip_image(sc))
            s_ = d.w
            hw = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED
                                        | WS_EX_TOPMOST, self.CLASS, "창가리기 가림판 손잡이",
                                        WS_POPUP, 0, 0, s_, s_, None, None, self.hinst, None)
            user32.SetWindowDisplayAffinity(hw, self.helper_affinity())
            o.grip = (hw, d, sc)
            self._grips[int(hw)] = o
            o.grip_pos = None
        hw, d, _ = o.grip
        m = round(6 * sc)
        pos = (x + m, y + m)
        if pos != o.grip_pos:
            self._show_layered(hw, d, pos[0], pos[1])
            user32.ShowWindow(hw, 4)          # SW_SHOWNOACTIVATE
            retop = True
            o.grip_pos = pos
        if retop:
            user32.SetWindowPos(hw, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def _grip_proc(self, o, hwnd, msg, wp, lp):
        if msg == WM_SETCURSOR:
            user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(32646)))   # 네 방향 화살표
            return 1
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        if msg == WM_NCHITTEST:
            return HTCLIENT
        if msg == WM_LBUTTONDOWN:
            pt = wt.POINT()
            user32.GetCursorPos(ctypes.byref(pt))
            now = time.monotonic()
            if o is getattr(self, "_grip_click_o", None) and now - self._grip_click_t < 0.4:   # 더블클릭
                self._grip_click_t = 0.0
                self._set_panel_locked(o, False)
                return 0
            self._grip_click_t, self._grip_click_o = now, o
            self._grip_drag = (o, pt.x, pt.y, o.rect[0], o.rect[1])
            user32.SetCapture(hwnd)
            return 0
        if msg == WM_MOUSEMOVE:
            g = getattr(self, "_grip_drag", None)
            if g and g[0] is o:
                pt = wt.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                if abs(pt.x - g[1]) + abs(pt.y - g[2]) > 4:
                    self._grip_click_o = None      # 끌었으면 더블클릭으로 치지 않는다
                nx, ny = g[3] + pt.x - g[1], g[4] + pt.y - g[2]
                user32.SetWindowPos(o.hwnd, None, nx, ny, 0, 0,
                                    SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
            return 0
        if msg in (WM_LBUTTONUP, WM_CAPTURECHANGED):
            if getattr(self, "_grip_drag", None):
                self._grip_drag = None
                if msg == WM_LBUTTONUP:
                    user32.ReleaseCapture()
                self._sync_grip(o)
                self._notify()
            return 0
        if msg in (0x204, 0xA4):
            return 0
        if msg in (WM_RBUTTONUP, 0x7B):
            self._panel_menu(o)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _set_panel_locked(self, o, locked):
        o.locked = bool(locked)
        self._style(o)
        self._sync_grip(o)
        self._notify()

    def _panel_menu(self, o):
        m = user32.CreatePopupMenu()
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if o.locked else 0), 1,
                           "가려도 클릭 가능")
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if o.fixed else 0), 3, "고정")
        user32.AppendMenuW(m, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(m, MF_STRING, 2, "삭제")
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(o.hwnd)
        cmd = user32.TrackPopupMenu(m, TPM_RETURNCMD | TPM_RIGHTBUTTON, pt.x, pt.y, 0, o.hwnd,
                                    None)
        user32.DestroyMenu(m)
        if self.overlays.get(o.id) is not o:
            return          # 메뉴가 떠 있는 사이 이 가림판이 없어졌다
        if cmd == 3:
            o.fixed = not o.fixed
            self._sync_grip(o)
        if cmd == 1:
            self._set_panel_locked(o, not o.locked)
        elif cmd == 2:
            # 화면(GUI)이 "정말 없앨까요?"를 묻고, 되돌리기 기록을 남긴 뒤 remove 를 보낸다
            if self.on_event:
                try:
                    self.on_event("remove_request", o.id)
                except Exception:
                    log("on_event error\n" + traceback.format_exc())
            else:
                self._remove(o.id, notify=False)
        if cmd:
            self._notify()

    def _panel_hittest(self, o, lp):
        if o.locked:
            return HTTRANSPARENT
        if o.fixed:
            return HTCLIENT         # 고정: 클릭은 막되 옮기거나 크기를 바꾸지 않는다
        x, y = _signed16(lp), _signed16(lp >> 16)
        rx, ry, rw, rh = o.rect
        b = max(6, round(10 * _dpi_scale(o.hwnd)))
        left, right = x < rx + b, x >= rx + rw - b
        top, bottom = y < ry + b, y >= ry + rh - b
        if top and left:
            return HTTOPLEFT
        if top and right:
            return HTTOPRIGHT
        if bottom and left:
            return HTBOTTOMLEFT
        if bottom and right:
            return HTBOTTOMRIGHT
        if left:
            return HTLEFT
        if right:
            return HTRIGHT
        if top:
            return HTTOP
        if bottom:
            return HTBOTTOM
        return HTCAPTION

    # ------------------------------------------------- 창 프로시저
    def _proc(self, hwnd, msg, wp, lp):
        try:
            if hwnd == self.msgwnd:
                if msg == WM_APP:
                    self._drain()
                    return 0
                if msg == WM_TIMER:
                    self._tick()
                    return 0
                if msg == WM_AFF_DONE:
                    self._aff_done()
                    return 0
                if msg == 0x2B1:   # WM_WTSSESSION_CHANGE
                    if self.cfg.get("idle_after_lock", True) and wp in (0x7, 0x8):
                        # 잠그면 바로 가리고, 풀린 뒤에는 새로 움직일 때까지 가린 채로 둔다
                        self._lock_hold = time.monotonic() if wp == 0x8 else -1.0
                        self._check_idle()
                    return 0
                if msg == WM_HOTKEY:
                    if wp == 2:
                        self._set_panic(not self.panic)
                    elif wp == 3:
                        self._on_window_hotkey()
                    elif wp == 4:
                        self._on_hold()
                    else:
                        self._on_hotkey()
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            s = self._sel
            if s and hwnd == s["dim"]:
                if msg == WM_SETCURSOR:
                    user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(IDC_CROSS)))
                    return 1
                if msg == WM_LBUTTONDOWN:
                    pt = wt.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    s["start"] = (pt.x, pt.y)
                    return 0
                if msg == WM_MOUSEMOVE:
                    pt = wt.POINT()
                    user32.GetCursorPos(ctypes.byref(pt))
                    self._select_update(pt.x, pt.y)
                    return 0
                if msg == WM_LBUTTONUP:
                    self._end_select(bool(s["start"]))
                    return 0
                if msg == WM_RBUTTONUP or (msg == WM_KEYDOWN and wp == VK_ESCAPE):
                    self._end_select(False)
                    return 0
                if msg == WM_CAPTURECHANGED and time.monotonic() - s["t0"] > 0.3:
                    self._end_select(False)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            if hwnd and any(hwnd == h for h, _ in getattr(self, "_unlock", [])):
                if msg == WM_SETCURSOR:
                    user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(32649)))  # 손 모양
                    return 1
                if msg == WM_MOUSEACTIVATE:
                    return MA_NOACTIVATE
                if msg == WM_NCHITTEST:
                    return HTCLIENT
                if msg == WM_LBUTTONUP:
                    self._unlock_all()
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            if hwnd and hwnd == getattr(self, "_shield", None):
                if msg == WM_SETCURSOR:
                    user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(IDC_CROSS)))
                    return 1
                if msg == WM_MOUSEACTIVATE:
                    return MA_NOACTIVATE
                if msg == WM_NCHITTEST:
                    return HTCLIENT
                # 클릭은 여기서 바로 알린다(키 상태를 훑는 방식은 짧은 클릭을 놓친다)
                if getattr(self, "_shield_closing", False):
                    if msg in (WM_LBUTTONUP, 0x205):
                        self._set_shield(False, final=True)
                        return 0
                    if msg in (WM_LBUTTONDOWN, 0x204):
                        return 0
                if msg == WM_LBUTTONDOWN:
                    if self.on_event:
                        self.on_event("shield_click", "left")
                    return 0
                if msg == 0x204:        # WM_RBUTTONDOWN: 취소
                    if self.on_event:
                        self.on_event("shield_click", "right")
                    return 0
                if msg in (WM_LBUTTONUP, 0x205):
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            go = self._grips.get(int(hwnd)) if hwnd else None
            if go is not None:
                return self._grip_proc(go, hwnd, msg, wp, lp)
            o = self._by_hwnd.get(int(hwnd)) if hwnd else None
            if msg == 0x7E:         # WM_DISPLAYCHANGE: 해상도나 모니터가 바뀌면 1초 주기를 기다리지 않는다
                self._last_scan = 0.0
                self._kick()
            if msg == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            if msg == WM_NCHITTEST:
                if o and o.kind == "panel":
                    return self._panel_hittest(o, lp)
                return HTCLIENT  # 창 가림막: 클릭 통과가 꺼져 있을 땐 클릭을 막는다
            if o and o.kind == "panel":
                if msg in (0xA4, 0x204):   # WM_NCRBUTTONDOWN / WM_RBUTTONDOWN
                    # 기본 처리에 맡기면 제목 줄 오른쪽 클릭 루프가 떼는 신호를 삼켜 메뉴가 안 떴다
                    return 0
                if msg in (WM_NCRBUTTONUP, WM_RBUTTONUP, 0x7B):   # 0x7B = WM_CONTEXTMENU
                    self._panel_menu(o)
                    return 0
                if msg in (0xA3, 0x203) and not o.locked:   # 더블클릭 = 고정(클릭 통과)
                    self._set_panel_locked(o, True)
                    return 0
                if msg == 0x231:   # WM_ENTERSIZEMOVE
                    o.sizing = True
                if msg == 0x232:   # WM_EXITSIZEMOVE
                    o.sizing = False
                    self._notify()
                if msg == WM_WINDOWPOSCHANGED:
                    wp_ = ctypes.cast(lp, ctypes.POINTER(WINDOWPOS)).contents
                    if not (wp_.flags & SWP_NOMOVE and wp_.flags & SWP_NOSIZE):
                        r = window_rect(hwnd)
                        if r[2] > 0 and r[3] > 0 and r != o.rect:
                            resized = (r[2], r[3]) != tuple(o.rect[2:])
                            o.rect = r
                            o.last = None
                            if o.grip:
                                self._sync_grip(o)
                            if resized and o.shown:
                                self._render(o, r, force=True)
                            self._sync_views(o)
                            self._kick()
                    return 0
        except Exception:
            log("proc error\n" + traceback.format_exc())
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _event(self, hook, event, hwnd, id_obj, id_child, thread, t):
        try:
            if event in (EVENT_OBJECT_SHOW, EVENT_OBJECT_UNCLOAKED):
                # 새로 뜬 최상위 창만(자식 컨트롤·메뉴 등은 건너뜀) -> 자동 가리기를 바로 검사
                if id_obj == 0 and hwnd and user32.GetAncestor(hwnd, GA_ROOT) == hwnd:
                    self._auto_soon()
                    if int(hwnd) not in self.overlays:
                        self._owned_shown(int(hwnd))
                    if int(hwnd) in self.overlays or int(hwnd) in self._popups or self._peeking:
                        self.sync_all()
                        self._kick()
                return
            if event >= 0x8000 and id_obj != 0:
                return
            if event >= 0x8000 and hwnd and int(hwnd) not in self.overlays:
                if event == EVENT_OBJECT_NAMECHANGE:
                    self._title_changed(int(hwnd))
                elif (event in (EVENT_OBJECT_HIDE, EVENT_OBJECT_DESTROY)
                      and self._popups.pop(int(hwnd), None) is not None):
                    self.sync_all()
                elif self._peeking and (event == EVENT_OBJECT_DESTROY
                                        or user32.GetAncestor(hwnd, GA_ROOT) == hwnd):
                    self.sync_all()         # 연 곳에 비추는 창이 움직이거나 없어졌다
                return
            if event == EVENT_OBJECT_NAMECHANGE:
                # 가린 창이 스스로 제목을 바꿨다: 진짜 제목이 보이는 시간을 한 틱 안으로
                o = self.overlays.get(int(hwnd)) if hwnd else None
                if o:
                    self._sync_title(o)
                return
            self.sync_all()
            self._kick()
            if event < 0x8000:
                self._auto_soon()
        except Exception:
            log("event error\n" + traceback.format_exc())

    def _hook_pid(self, pid):
        """프로세스별 창 이벤트 훅(없어짐·위치·이름 바뀜)은 pid 하나에 하나만 두고 센다."""
        ent = self._pid_hooks.get(pid)
        if ent:
            ent[1] += 1
            return
        hk = user32.SetWinEventHook(EVENT_OBJECT_DESTROY, EVENT_OBJECT_NAMECHANGE, None,
                                    self._evproc, pid, 0, WINEVENT_OUTOFCONTEXT)
        self._pid_hooks[pid] = [hk, 1]

    def _unhook_pid(self, pid):
        ent = self._pid_hooks.get(pid)
        if not ent:
            return
        ent[1] -= 1
        if ent[1] <= 0:
            if ent[0]:
                user32.UnhookWinEvent(ent[0])
            del self._pid_hooks[pid]

    def _notify(self):
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                log("on_change error\n" + traceback.format_exc())

    def _drain(self):
        """명령 처리. 안에서 창 메시지가 다시 돌아 또 불려도(메뉴·SendMessage 대기 중) 겹쳐 돌지 않고,
        바깥 반복이 남은 명령까지 이어서 처리한다."""
        if self._draining:
            self._drain_pending = True
            return
        self._draining = True
        try:
            while True:
                self._drain_pending = False
                self._drain_once()
                if not self._drain_pending and self.cmds.empty():
                    break
        finally:
            self._draining = False

    def _drain_once(self):
        changed = False
        while True:
            try:
                cmd = self.cmds.get_nowait()
            except queue.Empty:
                break
            op = cmd[0]
            try:
                if op == "add":
                    self._dismissed.discard(int(cmd[1]))
                    changed |= self._add(cmd[1], cmd[2])
                elif op == "restore":
                    changed |= self._restore(cmd[1])
                elif op == "set_up":
                    if cmd[1] in self.overlays:
                        self._set_up(self.overlays[cmd[1]], cmd[2])
                        changed = True
                elif op in ("toggle", "enable"):
                    o = self.overlays.get(cmd[1])
                    if o:
                        self._share_on.discard(cmd[1])  # 직접 켜고 끈 것은 회의가 끝나도 그대로 둔다
                        o.enabled = (not o.enabled) if op == "toggle" else bool(cmd[2])
                        o.last = None
                        changed = True
                elif op == "remove":
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "window":
                        self._dismissed.add(int(cmd[1]))
                    self._remove(cmd[1], notify=False)
                    changed = True
                elif op == "all":
                    self._set_all(bool(cmd[1]))
                    changed = True
                elif op == "restyle":
                    self._restyle()
                    changed = True
                elif op == "redraw":
                    for o in self.overlays.values():
                        o.prev_key = None
                        if o.shown:
                            self._render(o, self._rect_of(o), reuse=True)
                elif op == "hotkey":
                    self._register_hotkey()
                    changed = True
                elif op == "highlight":
                    self._highlight(cmd[1])
                elif op == "add_panel":
                    changed |= self._restore(dict(zip(("rect", "locked", "label", "style", "enabled", "fixed"), cmd[1:]),
                                                  kind="panel"))
                elif op == "select_region":
                    self._begin_select()
                elif op == "style":     # 가림막별 모양(dict) / None = 전체 설정 따르기
                    o = self.overlays.get(cmd[1])
                    if o:
                        o.style = dict(cmd[2]) if cmd[2] else None
                        o.prev_key = None
                        if o.shown:
                            self._render(o, self._rect_of(o), force=True)
                        changed = True
                elif op == "add_monitor":   # 모니터 전체를 덮는 고정 가림판
                    changed |= self._add_monitor(cmd[1])
                elif op == "capture_only":
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "window":
                        o.capture_only = bool(cmd[2])
                        o.aff_retry = 0.0
                        self._apply_affinity(o, notify=True)   # 결과는 on_event("capture_only")
                        o.last = None
                        o.prev_key = None
                        changed = True
                elif op == "lab_panel":     # 시험용 가림판 만들기(True) / 없애기(False)
                    cur = [k for k, ov in self.overlays.items() if ov.special == "lab"]
                    lstyle = dict(cmd[2]) if len(cmd) > 2 and cmd[2] else None
                    if cmd[1] and not cur:
                        lid = self._add_panel(None, True, "시험용 영역", lstyle)
                        if lid:
                            self.overlays[lid].special = "lab"
                    elif cmd[1] and cur and lstyle:     # 이미 있으면 효과만 바꾼다
                        lo = self.overlays[cur[0]]
                        lo.style = lstyle
                        lo.prev_key = None
                        if lo.shown:
                            self._render(lo, self._rect_of(lo), force=True)
                    elif not cmd[1]:
                        for k in cur:
                            self._remove(k, notify=False)
                    changed = True
                elif op == "rename":        # 목록에 보이는 이름 바꾸기
                    o = self.overlays.get(cmd[1])
                    name = (cmd[2] or "").strip()
                    if o and name:
                        o.rename(name)
                        changed = True
                elif op == "ready":
                    self._ready = changed = True
                    self._restore_leftover_aff()
                elif op == "watch":
                    self._stage("remote", self._scan_remote)
                    self._stage("share", self._scan_share_apps)
                elif op == "release_lock":
                    self.release_lock_hold()
                    changed = True
                elif op == "shield":
                    self._set_shield(bool(cmd[1]), owner=cmd[2] if len(cmd) > 2 else None)
                elif op == "fix":           # 가림판 위치·크기 고정
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "panel":
                        o.fixed = bool(cmd[2])
                        self._sync_grip(o)
                        changed = True
                elif op == "lock":          # 클릭 통과 켜기/끄기 (가림막마다)
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "panel":
                        o.locked = bool(cmd[2])
                        self._style(o)
                        self._sync_grip(o)
                        changed = True
                    elif o:
                        o.click = bool(cmd[2])
                        self._style(o)
                        changed = True
                elif op == "quit":
                    user32.PostQuitMessage(0)
            except Exception:
                log(f"command {op} error\n" + traceback.format_exc())
        self.sync_all()
        if changed:
            self._stage("titles", self._sync_titles)    # 켜고 끈 바로 제목에도 반영
        self._kick()
        if changed:
            self._notify()

    def _click_default(self):
        """새로 만드는 가림막이 클릭을 통과시키는가(설정의 '가려도 클릭 가능'). 만든 뒤에는 저마다 바꾼다."""
        return bool(self.cfg.get("click_through", True))

    def _click_through(self, o):
        """이 가림막이 클릭을 아래로 통과시키는가."""
        return bool(o.locked if o.kind == "panel" else o.click)

    def _style(self, o, hwnd=None):
        """hwnd: 바꿀 창(기본 o.hwnd). GPU 가림막 창은 만들 때만 정해지는 WS_EX_NOREDIRECTIONBITMAP 을
        그대로 둔다(LAYERED 도 함께 둔다: LAYERED+TRANSPARENT 여야 클릭이 다른 프로세스 창으로 통과함, 실측)."""
        hwnd = hwnd or o.hwnd
        cur = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        gpu_wnd = bool(cur & WS_EX_NOREDIRECTIONBITMAP)
        ex = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | (WS_EX_NOREDIRECTIONBITMAP if gpu_wnd else 0)
        if o.kind == "panel":
            ex |= WS_EX_TOPMOST
        if self._click_through(o) or o.peek:
            ex |= WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (cur & WS_EX_TOPMOST) | ex)
        # 화면 방식에서는 가림막이 캡처에 안 잡혀야 흐린 화면을 또 흐리게 하지 않는다.
        aff = WDA_NONE if self._in_capture(o) else WDA_EXCLUDEFROMCAPTURE
        if not user32.SetWindowDisplayAffinity(hwnd, aff):
            log(f"SetWindowDisplayAffinity failed {ctypes.get_last_error()}")
        o.capture_ok = True

    def _restore(self, how):
        """저장해 둔 대상 하나를 그 모습대로 되살린다(다시 켰을 때, 되돌리기, 프리셋). how = snapshot_ex 나 covers_state 의 한 줄.
        이미 가리는 창·모니터면 그것을 바꾼다(뺐다 넣으면 그 사이에 잠깐 드러난다)."""
        if how["kind"] == "window":
            if how.get("out"):          # 사용자가 목록에서 뺀 창: 저절로 다시 가리지 않게
                self._dismissed.add(int(how["id"]))
                return False
            self._dismissed.discard(int(how["id"]))
            return self._add(how["id"], how=how)
        if how["kind"] == "monitor" or how.get("full_monitor"):
            return self._add_monitor(how=how)
        label, locked = how.get("label") or "", how.get("locked")
        if label.startswith("영역 "):
            self._region_no = max(self._region_no, _num(label))
        elif re.fullmatch(r"가림판 \d+", label):
            label = ""                  # 예전 이름: '영역 N'으로 바꿔 부른다
        o = self.overlays.get(self._add_panel(how.get("rect"), self._click_default() if locked is None else bool(locked),
                                              label or None))
        if o is not None:
            self._set_up(o, how)
        return o is not None

    def _set_up(self, o, how):
        """이 가림막을 저장해 둔 모습으로."""
        self._share_on.discard(o.id)
        o.style = dict(how["style"]) if how.get("style") else None
        o.enabled, o.last, o.prev_key = bool(how.get("enabled", True)), None, None
        if how.get("was"):
            self._was_on.add(o.id)
        if o.kind == "window" or o.full_monitor:
            o.rename(how.get("label") if how.get("named") else None)
        if o.kind == "window":
            if how.get("locked") is not None:
                o.click = bool(how["locked"])
                self._style(o)
        elif not o.full_monitor:
            o.fixed = bool(how.get("fixed"))
            if how.get("locked") is not None and o.locked != bool(how["locked"]):
                o.locked = bool(how["locked"])
                self._style(o)
            self._sync_grip(o)
        if o.shown and o.enabled:
            self._render(o, self._rect_of(o), force=True)

    def _add(self, target, label=None, parent=None, how=None):
        target = int(target)
        if target in self.overlays:
            o = self.overlays[target]
            if how:
                self._set_up(o, how)
            elif not o.enabled:
                o.enabled = True
                o.last = None
            return True
        if not user32.IsWindow(target):
            return False
        o = Overlay(target, label or window_label(target))
        if parent is not None:
            o.parent, o.special = parent, "dialog"
        o.hwnd = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED, self.CLASS, "창가리기 가림막",
            WS_POPUP, 0, 0, 10, 10, None, None, self.hinst, None)
        if not o.hwnd:
            log(f"CreateWindowEx failed {ctypes.get_last_error()}")
            return False
        self._by_hwnd[int(o.hwnd)] = o
        o.capture_only = parent is None and bool(self.cfg.get("capture_only_all", False))   # 적용은 _sync 가 한다
        o.click = self._click_default()         # (대화상자는 띄운 창을 따른다: _follow_parent)
        self._style(o)
        o.who = window_who(target)
        if how:
            self._set_up(o, how)
        pid = window_pid(target)
        self._hook_pid(pid)
        o.hook_pid = pid
        self._check_admin(o)
        with self.lock:
            self.overlays[target] = o
        self._sync_title(o)        # 제목 가리기가 켜져 있으면 1초 주기를 기다리지 않고 바로
        # 창 제목은 개인 정보일 수 있으므로 기록에 남기지 않는다.
        log(f"add{' dialog' if parent is not None else ''}: [{process_name(pid)}]")
        if parent is None:
            self._scan_dialogs()    # 이미 떠 있는 대화상자도
        return True

    def _remove(self, oid, notify=True, final=False):
        """final=True 는 끝낼 때: 제목·캡처 되돌리기는 _shutdown_restore 가 이미 했다."""
        with self.lock:
            o = self.overlays.pop(oid, None)
        if not o:
            return
        for ids in (self._was_on, self._was_before, self._share_on):    # 영역은 빈 번호를 다시 쓴다
            ids.discard(oid)
        for h in [h for h, c in self.overlays.items() if c.parent == oid]:
            self._remove(h, notify=False, final=final)
        if not final:
            self._restore_title(o)
            if o.kind == "window":
                if not user32.IsWindow(o.target):
                    self._aff_hwnds.discard(o.target)
                    o.aff_applied = False
                elif o.aff_applied:
                    o.capture_only = False
                    o.aff_retry = 0.0
                    self._apply_affinity(o)      # 되돌리기는 다른 스레드에서
        if o.hook_pid is not None:
            self._unhook_pid(o.hook_pid)
            o.hook_pid = None
        if o.grip:
            self._drop_grip(o)
        self._gpu_cancel(o)
        self._by_hwnd.pop(int(o.hwnd or 0), None)
        there = o.kind == "panel" or user32.IsWindowVisible(o.target) and not user32.IsIconic(o.target)
        if not final and there and self._fades(o):
            o.fading_out = True
            self._leaving.append(o)
            self._kick()
        else:
            self._destroy(o)
        log("remove")
        if notify:
            self._notify()

    def _fades(self, o):
        """사라질 때 서서히 사라지게 할 것인가(통째로 열려 있었으면 가림막이 안 보이니 바로 없앤다)."""
        return o.shown and self.cfg.get("fade", True) and o.alpha > 0.0 and not (o.peek and o.peek.alpha >= 1.0)

    def _destroy(self, o):
        if o.gpu:
            o.gpu.destroy()
            o.gpu = None
        if o.hwnd:
            user32.DestroyWindow(o.hwnd)
        self._drop_views(o)         # 가림막보다 나중에: 연 채로 지울 때 가림막이 잠깐 비치지 않게
        if o.marker:
            user32.DestroyWindow(o.marker)
        o.free()

    def _leave_step(self, now=False):
        """목록에서 뺀 가림막을 서서히 없앤다. 그 사이 창이 닫혔으면 바로."""
        for o in list(self._leaving):
            if now or o.kind == "window" and not user32.IsWindow(o.target) or self._fade_step(o):
                self._leaving.remove(o)
                self._destroy(o)

    def _st(self, o):
        """이 가림막에 쓸 모양 설정(전체 설정 위에 가림막별 설정을 덮어씀)."""
        st = {k: self.cfg.get(k) for k in STYLE_KEYS}
        if o.style:
            st.update({k: v for k, v in o.style.items() if k in STYLE_KEYS})
        if st["cover_mode"] not in MODES:
            st["cover_mode"] = "blur"
        if self.idle:   # 자리 비움: 무조건 단색으로 다 가린다
            st.update(cover_mode="solid", opacity=100, cover_text="")
        if o.capture_only and st["cover_mode"] not in ("solid", "image", "decoy"):
            # 캡처에서 뺀 창은 내용을 받아 올 수 없으므로 단색·이미지·위장 화면만 된다
            st["cover_mode"] = "solid"
        return st

    def _rect_of(self, o):
        return o.rect if o.kind == "panel" else self.cover_rect(o.target)

    # ------------------------------------------------- 위치 맞추기
    def sync_all(self):
        gone = [t for t, o in list(self.overlays.items())
                if o.kind == "window" and not user32.IsWindow(t)]
        for t in gone:
            self._remove(t, notify=False)
        now = time.monotonic()
        retop = now - self._last_top > 1.0
        if retop:
            self._last_top = now
        for o in list(self.overlays.values()):
            try:
                if o.kind == "panel":
                    self._sync_panel(o, retop)
                elif o.id in self.overlays and (o.parent is None or self._follow_parent(o)):
                    self._sync(o)
                if self.overlays.get(o.id) is o:
                    self._sync_views(o)
            except Exception:
                log("sync error\n" + traceback.format_exc())
        self._leave_step()
        self._peeking = any(o.open for o in self.overlays.values())
        if gone:
            self._notify()

    def _hide(self, o):
        if o.kind == "panel" and o.grip:
            self._sync_grip(o, show=False)
        self._gpu_cancel(o)     # 숨은 동안은 첫 화면이 안 와서 'GPU 실패'로 잘못 판단한다. 다시 보일 때 새로 시작
        if o.last == "hidden":
            return
        if self._fades(o):
            o.fading_out = True
            if not self._fade_step(o):
                self._kick()
                return
        user32.SetWindowPos(o.hwnd, None, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_HIDEWINDOW
                            | SWP_NOZORDER)
        o.last = "hidden"
        o.shown = False
        o.fading_out = False
        o.alpha = 1.0           # 다음에 보일 때는 처음부터 진하게
        o.prev_key = None
        self._drop_views(o)

    def _fade_in(self, o):
        """다시 보일 때: 숨는 중이었으면 되돌리고 바로 완전히 진하게(알파는 화면에도 바로 반영)."""
        o.fading_out = False
        if o.alpha != 1.0:
            o.alpha = 1.0
            if o.shown and o.gpu is not None:
                self._gpu_push(o)
            elif o.shown and o.big is not None:
                r = self._rect_of(o)
                self._update_layered(o, r[0], r[1], o.big.w, o.big.h)

    def _cover_first(self, o, rect):
        """(다시) 보일 때 내용을 받아 그리는 동안 원본이 비치지 않게 먼저 덮을 그림: 지난 그림, 없으면 회색."""
        x, y, w, h = rect
        if o.big is None or (o.big.w, o.big.h) != (w, h):
            if o.big:
                o.big.free()
            o.big = Dib(w, h)
            QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32).fill(QColor(128, 128, 128))
        self._update_layered(o, x, y, w, h)

    def _sync_panel(self, o, retop):
        o.open = o.enabled and self._revealed(o)
        if not o.enabled or o.stray or (o.open and not self._private(o)):
            o.open = False
            self._hide(o)
            return
        self._fade_in(o)
        if o.sizing:
            return
        if not o.shown:
            self._cover_first(o, o.rect)
            if o.open:
                self._sync_peek(o, o.rect)
            self._place(o, HWND_TOPMOST, o.rect, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER)
            o.shown = True
            o.last = tuple(o.rect)
            self._render(o, o.rect, force=True)
        elif retop:
            # 다른 '항상 위' 창이 올라와도 가림판이 맨 위에 있게
            self._place(o, HWND_TOPMOST)
        self._sync_grip(o, retop)

    def _sync(self, o):
        t = o.target
        o.open = False
        if o.capture_only or o.aff_applied:
            if (o.capture_only and o.enabled) != o.aff_applied:
                self._apply_affinity(o)
            if o.capture_only and o.aff_applied:
                # 캡처에서 빠진 뒤에만 '뒤에 두는' 배치를 쓴다(그 전에는 보통 가림막이 계속 덮는다)
                return self._sync_capture_only(o)
        show = o.enabled and user32.IsWindowVisible(t) and not user32.IsIconic(t) and not is_cloaked(t)
        if show and self._revealed(o):
            show = o.open = self._private(o)     # 나에게만 보여 줄 때는 가림막을 그대로 두고 그 위에 비춘다
        if not show:
            self._hide(o)
            return
        self._fade_in(o)
        x, y, w, h = self.cover_rect(t)
        if w <= 0 or h <= 0:
            return
        fg = user32.GetForegroundWindow()
        fg_root = user32.GetAncestor(fg, GA_ROOTOWNER) if fg else None
        target_top = bool(user32.GetWindowLongPtrW(t, GWL_EXSTYLE) & WS_EX_TOPMOST)
        target_active = target_top or ((o.parent or t) in (fg, fg_root)
                                       and (o.parent or t) not in self._popups.values())
        # '항상 위' 대상이 스스로 앞으로 오면 가림막 위로 올라간다: 위에 있는지 매번 본다
        top_ok = (not target_top) or _just_above(t, o.hwnd)
        if o.parent and target_active:      # 대화상자 가림막은 가린 창의 가림막보다도 위에
            top_ok = _just_above(self._top_of(self.overlays[o.parent]), o.hwnd) and _just_above(t, o.hwnd)
        key_z = "top" if target_active else "above"
        z_ok = top_ok if target_active else user32.GetWindow(t, GW_HWNDPREV) == o.hwnd   # o.last 와 같은 방식으로 계산해야 매 틱 안 흔들린다
        state = (x, y, w, h, key_z, z_ok)
        if state == o.last and (z_ok or (_just_above(t, o.hwnd) and (
                not o.blocked or self._over(o, t) == o.blocked))):
            return
        prev_last = o.last
        size_changed = not (isinstance(prev_last, tuple) and prev_last[2:4] == (w, h))
        first = not o.shown and o.gpu is None
        if first:
            self._cover_first(o, (x, y, w, h))
        elif not o.shown or size_changed:
            self._render(o, (x, y, w, h), force=True)
        if o.open and not o.shown:
            self._sync_peek(o, (x, y, w, h))        # 가림막과 한꺼번에 나타나게 미리 마련한다
        flags = SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER
        # '항상 위' 창 바로 아래여도 그 창을 기준으로 넣는다(보통 창으로 남는다). HWND_NOTOPMOST 로 올리면
        # PC 가 바쁠 때 Windows 가 올리지 않아 가림막이 계속 뒤에 남는 일이 있었다(실측)
        insert = HWND_TOPMOST if target_active else None if z_ok else self._insert_after(o, t)
        if insert is None:
            flags |= SWP_NOZORDER
        elif insert is HWND_NOTOPMOST and not (user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST):
            # 이미 보통 창이면 HWND_NOTOPMOST 는 순서를 바꾸지 않는다(대상이 활성화 없이 앞으로 나온 경우
            # 가림막이 뒤에 남는다): '항상 위'를 거쳐 보통 창들의 맨 위로 올린다
            self._place(o, HWND_TOPMOST)
        self._place(o, insert, (x, y, w, h), flags)
        o.shown = True
        if not target_active and (user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST):
            self._place(o, HWND_NOTOPMOST)
            if user32.GetWindow(t, GW_HWNDPREV) != o.hwnd:
                insert = self._insert_after(o, t)
                if insert not in (None, HWND_NOTOPMOST):
                    self._place(o, insert)
        if first:
            self._render(o, (x, y, w, h), force=True)
        o.last = (x, y, w, h, key_z,
                  (target_active and (not (target_top or o.parent) or _just_above(t, o.hwnd)))
                  or user32.GetWindow(t, GW_HWNDPREV) == o.hwnd)

    def _sync_capture_only(self, o):
        """대상 창 바로 '뒤'에 가림막을 둔다. 내 화면에선 대상 창이 앞에 있어 그대로 보이고,
        캡처에선 대상 창이 빠지므로 그 뒤의 가림막이 찍힌다."""
        t = o.target
        show = o.enabled and user32.IsWindowVisible(t) and not user32.IsIconic(t) and not is_cloaked(t)
        if not show:
            self._hide(o)
            return
        self._fade_in(o)
        x, y, w, h = self.cover_rect(t)
        if w <= 0 or h <= 0:
            return
        below_ok = user32.GetWindow(t, 2) == o.hwnd   # GW_HWNDNEXT: 바로 아래가 가림막인가
        state = (x, y, w, h, "below", below_ok)
        if state == o.last:
            return
        size_changed = not (isinstance(o.last, tuple) and o.last[2:4] == (w, h))
        if not o.shown or size_changed:
            self._render(o, (x, y, w, h), force=True)
        if user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST:
            user32.SetWindowPos(o.hwnd, HWND_NOTOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        user32.SetWindowPos(o.hwnd, wt.HWND(t), x, y, w, h,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER)
        o.shown = True
        o.last = (x, y, w, h, "below", user32.GetWindow(t, 2) == o.hwnd)

    def render_all(self):
        changed = False
        now = time.monotonic()
        for o in list(self.overlays.values()):
            if o.shown and not o.sizing and now >= o.rest:
                try:
                    changed |= self._render(o, self._rect_of(o))
                    if o.peek and o.peek.alpha >= 1.0 and o.gpu is None:
                        o.rest = now + 0.2      # 통째로 연 동안 가림막은 공유 화면에만 보이니 쉬엄쉬엄 그린다
                except Exception:
                    log("render error\n" + traceback.format_exc())
        return changed

    # ------------------------------------------------- 내용 받기
    def _print_window(self, hwnd):
        """창 전체를 PrintWindow 로 받아 (PIL RGB, 창 사각형). 실패하면 None."""
        tid, now = user32.GetWindowThreadProcessId(hwnd, None), time.monotonic()
        if now < self._busy.get(tid, 0.0) or not answers(hwnd):
            # 답을 못 하는 프로그램을 기다리면 다른 가림막까지 모두 멈춘다: 0.5초 뒤에 다시 물어본다
            if now >= self._busy.get(tid, 0.0):
                self._busy = {t: v for t, v in self._busy.items() if v > now}
                self._busy[tid] = time.monotonic() + 0.5
            self._pw_busy = True
            return None
        wx, wy, ww, wh = window_rect(hwnd)
        if ww <= 0 or wh <= 0:
            return None
        d = self._pw_cache.get(hwnd)
        if d is None or (d.w, d.h) != (ww, wh):
            if d:
                d.free()
            d = self._pw_cache[hwnd] = Dib(ww, wh)
            # 너무 많아지면 가장 오래 안 쓴 것부터 놓는다(지금 쓰는 것은 남김)
            while len(self._pw_cache) > PW_CACHE_MAX:
                old = min((h for h in self._pw_cache if h != hwnd),
                          key=lambda h: self._pw_use.get(h, 0.0), default=None)
                if old is None:
                    break
                self._pw_cache.pop(old).free()
                self._pw_use.pop(old, None)
        self._pw_use[hwnd] = time.monotonic()
        if not user32.PrintWindow(hwnd, d.dc, PW_RENDERFULLCONTENT):
            return None
        gdi32.GdiFlush()
        return (_unstretch(Image.frombuffer("RGB", (ww, wh), d.buffer(), "raw", "BGRX", 0, 1), hwnd),
                (wx, wy, ww, wh))

    def _gc_cache(self):
        now = time.monotonic()
        for h in [h for h in self._pw_cache
                  if not user32.IsWindow(h) or now - self._pw_use.get(h, 0.0) > PW_CACHE_IDLE]:
            self._pw_cache.pop(h).free()
            self._pw_use.pop(h, None)

    def _screen_grab(self, o, rect):
        x, y, w, h = rect
        if o.cap is None or (o.cap.w, o.cap.h) != (w, h):
            if o.cap:
                o.cap.free()
            o.cap = Dib(w, h)
        sdc = user32.GetDC(None)
        try:
            ok = gdi32.BitBlt(o.cap.dc, 0, 0, w, h, sdc, x, y, SRCCOPY)
        finally:
            user32.ReleaseDC(None, sdc)
        gdi32.GdiFlush()
        if not ok:
            return None
        return Image.frombuffer("RGB", (w, h), o.cap.buffer(), "raw", "BGRX", 0, 1)

    def _composite_under(self, rect):
        """rect 아래에 보이는 창들을 각각 PrintWindow 로 받아 겹쳐 그린다(우리 창 제외).
        가림막이 캡처에 잡혀도 '가림막 밑 화면'을 얻을 수 있다."""
        x, y, w, h = rect
        wins = []

        def cb(hwnd, _):
            try:
                if (not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd)
                        or is_cloaked(hwnd) or window_pid(hwnd) == MY_PID):
                    return True
                fr = frame_rect(hwnd)
                inter = _intersect(fr, rect)
                if not inter:
                    return True
                wins.append((int(hwnd), fr))
                ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
                if inter == (x, y, w, h) and not (ex & (WS_EX_LAYERED | WS_EX_TRANSPARENT)):
                    return False  # 이 창이 영역을 다 덮으므로 그 아래는 볼 필요 없음
            except Exception:
                pass
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        canvas = Image.new("RGB", (w, h), (128, 128, 128))
        for hwnd, fr in reversed(wins):
            got = self._print_window(hwnd)
            if not got:
                if self._pw_busy:
                    return None         # 그 자리만 비워 그리면 깜빡인다: 지난 그림을 그대로 둔다
                continue
            im, (wx, wy, _, _) = got
            inter = _intersect(fr, rect)
            ix, iy, iw, ih = inter
            canvas.paste(im.crop((ix - wx, iy - wy, ix - wx + iw, iy - wy + ih)), (ix - x, iy - y))
        return canvas

    def _capture(self, o, rect):
        """덮을 영역 원본(PIL RGB, 가림막 크기). 못 받으면 None."""
        x, y, w, h = rect
        if not self.window_mode:
            return self._screen_grab(o, rect)
        if o.kind == "panel":
            return self._composite_under(rect)
        got = self._print_window(o.target)
        if not got:
            return None
        im, (wx, wy, _, _) = got
        left, top = x - wx, y - wy
        return im.crop((left, top, left + w, top + h))

    # ------------------------------------------------- 그리기
    def _spot_on(self, o):
        """마우스 주변을 덜 가릴 가림막인가. '공유 화면만' 가리는 창은 내 화면에 그대로 보이고, 캡처에서 빠져 있어
        내용을 받을 수도 없으므로(까맣게 찍힘) 하지 않는다."""
        return bool(self.cfg.get("spot_mouse", False)) and not (self.idle or o.capture_only or o.aff_applied)

    def _spots(self, o, rect):
        """덜 가릴 곳(마우스, 글자 입력 위치) [(cx, cy)] — 가림막 안 좌표."""
        if not self._spot_on(o) or (o.peek and o.peek.alpha >= 1.0):
            return []
        x, y, w, h = rect
        out = []
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        if x <= pt.x < x + w and y <= pt.y < y + h:
            out.append((pt.x - x, pt.y - y))
        if o.kind == "window":
            tid = user32.GetWindowThreadProcessId(o.target, None)
            gi = GUITHREADINFO()
            gi.cbSize = ctypes.sizeof(GUITHREADINFO)
            if tid and user32.GetGUIThreadInfo(tid, ctypes.byref(gi)) and gi.hwndCaret:
                rc = gi.rcCaret
                if rc.bottom > rc.top:
                    p = wt.POINT(rc.left, (rc.top + rc.bottom) // 2)
                    user32.ClientToScreen(gi.hwndCaret, ctypes.byref(p))
                    if x <= p.x < x + w and y <= p.y < y + h:
                        out.append((p.x - x, p.y - y))
        return out

    def _render(self, o, rect, force=False, reuse=False):
        """가림막을 다시 그린다. 그림이 바뀌었으면 True."""
        x, y, w, h = rect
        if w <= 0 or h <= 0:
            return False
        st = self._st(o)
        mode = st["cover_mode"]
        if o.kind == "window" and (o.gpu or o.gpu_pending or self._want_gpu(o, st)):
            r = self._gpu_render(o, rect, st, force)
            if r is not None:
                return r
        if o.big is None or (o.big.w, o.big.h) != (w, h):
            if o.big:
                o.big.free()
            o.big = Dib(w, h)
            o.prev_key = None
        if mode in ("solid", "image", "decoy"):
            return self._render_flat(o, rect, force, st)
        strength = st["strength"] if st["strength"] is not None else 40
        lab = self._lab(o)
        if mode == "near":
            f = self._near_f(o, lab)          # 글자 획보다 큰 것만 걷어 낸다
        else:
            f = strength_factor(strength)
            if mode == "mosaic":
                f = max(2.0, f * 1.6)
        sw = max(2, int(round(w / f)))
        sh = max(2, int(round(h / f)))

        # 슬라이더를 움직이는 동안(reuse)은 방금 받은 화면을 다시 써서 바로 반영한다
        cached = getattr(o, "src_cache", None)
        if reuse and cached is not None and cached.size == (w, h):
            src_im = cached
        else:
            self._pw_busy = False
            src_im = self._capture(o, rect)
            if src_im is not None:
                src_im = src_im.copy()        # 받는 버퍼는 다음 캡처에 다시 쓰이므로 떼어 둔다
            elif self._pw_busy and o.prev_key is not None and not force:
                self._move_layered(o, x, y)   # 프로그램이 바쁠 뿐이다: 지난 그림으로 계속 덮는다
                return False
            o.src_cache = src_im
        ok = src_im is not None
        if ok != o.capture_ok and self.window_mode and not self._pw_busy:
            o.capture_ok = ok
            if not ok and o.kind == "window":
                self._check_admin(o)
            self._notify()
        if not ok:
            self._draw_lens(o, rect, None, [], st)
            if force or o.prev_key is None:
                # 내용을 못 받았어도 원본이 비치면 안 되므로 회색으로 덮는다.
                ctypes.memmove(o.big.bits, b"\x80\x80\x80\xff" * (w * h), o.big.nbytes)
                o.prev_key = ("fill",)
                self._update_layered(o, x, y, w, h)
                return True
            return False
        self._check_spot(o, False, False, False)     # 못 받으면 capture_ok 가 알린다
        gray = bool(st["gray"])
        spots, lens = self._split_spots(o, rect)
        moved = self._draw_lens(o, rect, src_im, lens, st)
        small = src_im.resize((sw, sh), Image.BOX)
        if mode == "near":
            # 가까이서 보는 사람만: 큰 덩어리(멀리서 보이는 것)는 지우고 가는 획만 흐리게 남긴다
            key_extra = hash(src_im.resize((max(2, w // 3), max(2, h // 3)), Image.BOX).tobytes())
        else:
            key_extra = None
        if gray:
            small = small.convert("L")
        key = (small.tobytes(), key_extra, gray, mode, strength if mode == "near" else 0,
               tuple(spots), st["opacity"], st["cover_text"], st["dim"], st["two_tone"],
               tuple(sorted(lab.items())), f, o.tint)
        if key == o.prev_key and not force:
            self._move_layered(o, x, y)
            return moved
        o.prev_key = key
        if mode not in ("mosaic", "near") and f >= 1.8:
            small = small.filter(ImageFilter.GaussianBlur(1))   # 아주 약한 흐림에서는 더하지 않는다
        small = small.convert("RGB")
        data = small.tobytes("raw", "BGRX")
        src = QImage(data, sw, sh, sw * 4, QImage.Format_RGB32)
        dst = QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32)
        p = QPainter(dst)
        p.setRenderHint(QPainter.SmoothPixmapTransform, mode != "mosaic")
        p.drawImage(QRect(0, 0, w, h), src)
        p.end()
        if mode == "near":
            low = Image.frombuffer("RGB", (w, h), o.big.buffer(), "raw", "BGRX", 0, 1)
            hi_src = src_im.convert("L").convert("RGB") if gray else src_im
            low_ = low.convert("L").convert("RGB") if gray else low
            # 세기 0 -> 획 대비 0.9, 100 -> 0.15. 대비가 낮을수록 떨어진 자리·비스듬한 각도에서는
            # 회색 판으로만 보이고, 화면 앞에 바짝 앉은 사람만 획을 알아본다.
            gain = 0.9 - 0.75 * max(0, min(100, strength)) / 100.0
            out = ImageChops.subtract(hi_src, low_, scale=1.0 / gain, offset=128)
            ctypes.memmove(o.big.bits, out.tobytes("raw", "BGRX"), o.big.nbytes)
        if spots:
            self._draw_spots(o, QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32),
                             src_im, spots, gray)
        self._post(o, st, lab, src_im, rect)     # 덜 가린 자리도 가림막과 같은 색 처리
        self._draw_dim(o, st)
        if DUMP_DIR:
            QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32).copy().save(
                os.path.join(DUMP_DIR, "overlay_%03d.png" % (int(time.time() * 10) % 1000)))
        self._update_layered(o, x, y, w, h)
        return True

    # ------------------------------------------------- GPU로 그리기(창 가림막)
    # 대상 창을 Windows.Graphics.Capture 로 받아 GPU에서 흐리게 해 가림막 창에 바로 그린다
    # (native\wcgpu64.dll). 파이썬은 값이 바뀔 때만 넘긴다. 못 쓰면 늘 지금의 CPU 방식으로.
    # CPU <-> GPU 를 바꿀 때는 새 창을 먼저 그려 옛 창 바로 아래에 띄운 뒤 옛 창을 없앤다
    # (바꾸는 사이에 원본이 비치지 않게).
    _GPU_ERR = {-1: "대상 창 받기가 끝남", -2: "GPU 장치를 잃음", -3: "GPU 자원 오류",
                -4: "화면 받기 오류", -5: "핸들 없음"}

    def _want_gpu(self, o, st):
        return bool(self.cfg.get("use_gpu", True) and self.gpu_available and not self._gpu_broken
                    and o.kind == "window" and not o.special and not o.capture_only
                    and not o.aff_applied and o.gpu_fail is None
                    and (st["cover_mode"] in gpu_mod.MODE_IDS or self._spot_on(o)))   # 그림은 마우스 주변을 섞을 때만

    def _gpu_params(self, o, rect, st):
        """CPU 그리기(_render·_draw_spots·_post·_draw_dim·_blend)와 같은 값을 GPU 쪽 구조체로."""
        x, y, w, h = rect
        mode = st["cover_mode"]
        strength = st["strength"] if st["strength"] is not None else 40
        lab = self._lab(o)
        if mode == "near":
            f = self._near_f(o, lab)
        else:
            f = strength_factor(strength)
            if mode == "mosaic":
                f = max(2.0, f * 1.6)
        p = gpu_mod.WcgParams()
        p.mode = gpu_mod.MODE_IDS.get(mode, gpu_mod.PICTURE)
        p.cover_w, p.cover_h = w, h
        p.sw, p.sh = max(2, int(round(w / f))), max(2, int(round(h / f)))
        p.gauss = int(mode == "blur" and f >= 1.8)
        p.gray = int(bool(st["gray"]))
        p.two_tone = int(bool(st.get("two_tone")) and mode in gpu_mod.MODE_IDS)
        p.gain = 0.9 - 0.75 * max(0, min(100, strength)) / 100.0
        dim = int(st.get("dim") or 0)
        p.dim = round(255 * min(90, dim) / 100) / 255.0 if (mode == "near" and dim > 0) else 0.0
        op = st.get("opacity")
        op = 100 if op is None else max(5, min(100, int(op)))
        p.opacity = op / 100.0 * max(0.0, min(1.0, o.alpha))
        wx, wy, _, _ = window_rect(o.target)
        fx, fy, fw, fh = frame_rect(o.target)
        p.crop_x, p.crop_y = x - wx, y - wy
        p.frame_dx, p.frame_dy, p.frame_w, p.frame_h = fx - wx, fy - wy, fw, fh
        spots = self._spots(o, rect)[:4]
        p.nspots = len(spots)
        if spots:
            for i, (cx, cy) in enumerate(spots):
                p.spot_x[i], p.spot_y[i] = cx, cy
            p.spot_rx, p.spot_ry, p.spot_peak = self._spot_shape(o)
        p.view = int(self._spot_on(o) and self._private(o))
        return p

    def _gpu_set(self, g, o, rect, st, force=False):
        """지금 값을 GPU 가림막에 넘긴다(단색·이미지·위장 화면이면 그림도). 바뀌었으면 True."""
        if st["cover_mode"] not in gpu_mod.MODE_IDS:
            key, paint = self._flat(st, rect[2], rect[3])
            if key != g.picture_key:
                d = Dib(rect[2], rect[3])
                try:
                    paint(d)
                    self._draw_text(o, st, d)
                    g.picture(key, d)
                finally:
                    d.free()
                force = True
        p = self._gpu_params(o, rect, st)
        if g is not o.gpu:
            return g.set(p, force=force)
        lens = bool(p.view and p.nspots)
        if lens and self._need_lens(o, True):
            force = True                # 새 창에는 바뀐 것이 없어도 처음부터 그린다
        changed = g.set(p, force=force)
        self._show_lens(o, lens)
        if not p.view:
            self._drop_lens(o)
        return changed

    def _gpu_push(self, o):
        """GPU 가림막에 지금 값(불투명도·서서히 전환 등)을 바로 반영."""
        if o.gpu is None:
            return
        rect, st = self._rect_of(o), self._st(o)
        if rect[2] > 0 and rect[3] > 0 and self._want_gpu(o, st):   # 단색 등으로 막 바꾼 것은 곧 CPU 로
            self._gpu_set(o.gpu, o, rect, st)

    def _new_cover_window(self, o, gpu):
        ex = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | (WS_EX_NOREDIRECTIONBITMAP if gpu else 0)
        hw = user32.CreateWindowExW(ex, self.CLASS, "창가리기 가림막", WS_POPUP, 0, 0, 10, 10,
                                    None, None, self.hinst, None)
        if not hw:
            log(f"CreateWindowEx failed {ctypes.get_last_error()}")
            return None
        if gpu:
            # LAYERED 창에 DirectComposition 내용을 보이게: 창 전체 알파 255(불투명도는 GPU 쪽에서)
            user32.SetLayeredWindowAttributes(hw, 0, 255, 2)    # LWA_ALPHA
        self._by_hwnd[int(hw)] = o
        self._style(o, hw)
        return hw

    def _drop_window(self, hw):
        self._by_hwnd.pop(int(hw), None)
        user32.DestroyWindow(hw)

    def _gpu_cancel(self, o):
        if o.gpu_pending:
            g, hw, _ = o.gpu_pending
            o.gpu_pending = None
            g.destroy()
            self._drop_window(hw)

    def _gpu_failed(self, o, why):
        if isinstance(why, int):
            if why == -2:
                self._gpu_broken = True
            why = self._GPU_ERR.get(why, f"오류 {why}")
        o.gpu_fail = why or "알 수 없음"
        log(f"gpu -> cpu: {o.gpu_fail}")

    def _place_below(self, new, old, rect, show):
        """새 창을 옛 창 바로 아래(같은 자리·크기)에 띄운다. 옛 창을 없애면 새 창이 그 자리를 잇는다."""
        if not show:
            return
        x, y, w, h = rect
        if user32.GetWindowLongPtrW(old, GWL_EXSTYLE) & WS_EX_TOPMOST:
            user32.SetWindowPos(new, HWND_TOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        user32.SetWindowPos(new, wt.HWND(old), x, y, w, h,
                            SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER)

    def _gpu_render(self, o, rect, st, force):
        """GPU로 그리는(또는 바꾸는 중인) 창 가림막. CPU로 그려야 하면 None."""
        x, y, w, h = rect
        want = self._want_gpu(o, st)
        if o.gpu is not None:
            n, _ = o.gpu.status()
            if n < 0 and not user32.IsWindow(o.target):
                return False                     # 대상 창이 닫힘: sync_all 이 가림막을 없앤다
            if n < 0:
                self._gpu_failed(o, n)
                want = False
            if not want:
                self._gpu_to_cpu(o, rect)
                return True
            if not (o.capture_ok and o.spot_ok):
                o.capture_ok = o.spot_ok = True
                self._notify()
            return self._gpu_set(o.gpu, o, rect, st, force)
        if o.gpu_pending:
            g, hw, t0 = o.gpu_pending
            if not want:
                self._gpu_cancel(o)
                return None
            self._gpu_set(g, o, rect, st)
            n, size = g.status()
            ready = n > 0 and size == (w, h)     # 늦게라도 준비됐으면 시간 초과로 보지 않는다
            if n < 0 or (not ready and time.monotonic() - t0 > 3.0):
                self._gpu_cancel(o)
                self._gpu_failed(o, n if n < 0 else "첫 화면이 오지 않음")
                return None
            if not ready:
                return None                      # 첫 화면을 기다리는 동안은 CPU 가림막이 계속 덮는다
            o.gpu_pending = None
            old = o.hwnd
            self._drop_lens(o)
            self._place_below(hw, old, rect, o.shown)
            self._gpu_set(g, o, rect, st, force=True)     # 창이 보인 뒤 한 번 더 내보낸다
            dwmapi.DwmFlush()
            o.hwnd, o.gpu = hw, g
            self._drop_window(old)
            o.free()
            o.prev_key = None
            if o.shown:
                o.last = None
            log("gpu: on")
            return True
        if not want:
            return None
        hw = self._new_cover_window(o, gpu=True)
        if not hw:
            self._gpu_failed(o, "창을 만들지 못함")
            return None
        try:
            g = gpu_mod.GpuCover(o.target, hw, self._gpu_params(o, rect, st))
        except Exception as e:
            self._drop_window(hw)
            self._gpu_failed(o, str(e))
            return None
        o.gpu_pending = (g, hw, time.monotonic())
        self._kick()
        return None

    def _gpu_to_cpu(self, o, rect):
        """GPU 가림막을 CPU(LAYERED) 가림막으로: 새 창에 먼저 그려 띄운 뒤 GPU 창을 없앤다."""
        hw = self._new_cover_window(o, gpu=False)
        if not hw:
            return
        self._drop_lens(o)
        old, g = o.hwnd, o.gpu
        o.gpu = None
        o.hwnd = hw
        o.prev_key = None
        try:
            self._render(o, rect, force=True)
        except Exception:
            log("cpu render error\n" + traceback.format_exc())
        self._place_below(hw, old, rect, o.shown)
        dwmapi.DwmFlush()
        g.destroy()
        self._drop_window(old)
        if o.shown:
            o.last = None
        log("gpu: off")

    def _lab(self, o=None):
        """실험실 기능 설정. 시험용 가림판(special == "lab")에만 적용하고, 다른 가림막은 늘 끈 값."""
        lab = dict(LAB_DEFAULTS)
        if o is not None and o.special == "lab":
            lab.update({k: v for k, v in (self.cfg.get("lab") or {}).items() if k in LAB_DEFAULTS})
        return lab

    def _near_f(self, o, lab):
        """'가까이서만 보이기'에서 걷어 낼 덩어리 크기(픽셀)."""
        f = 7.0 * _dpi_scale(o.hwnd)
        if lab.get("autosize") and o.pitch:
            f = max(4.0, min(40.0, o.pitch * 0.45))    # 줄 간격에 맞춰 획만 남게
        return f * max(0.4, min(2.5, float(lab.get("near_scale", 1.0))))

    def _measure_pitch(self, o, src_im):
        if time.monotonic() - o.pitch_t > 2.0:
            o.pitch_t = time.monotonic()
            try:
                o.pitch = text_pitch(src_im)
            except Exception:
                o.pitch = None

    def _tint_of(self, o, lab, rect):
        """색 맞추기 기준색: 스포이트로 고른 색, 없으면 창 바깥 주변 색(2초마다 다시 읽음)."""
        if lab.get("tint_color"):
            return lab["tint_color"]
        if time.monotonic() - o.tint_t > 2.0:
            o.tint_t = time.monotonic()
            o.tint = surround_color(rect) or o.tint
        return o.tint or "#808080"

    def _post(self, o, st, lab, src_im, rect):
        """다 그린 가림막에 색 후처리: 큰 덩어리 지우기·색 바꾸기(실험), 두 색 저대비, 어두운 범위(실험)."""
        if lab.get("autosize"):
            self._measure_pitch(o, src_im)
        rc = lab.get("recolor", "off")
        need = lab.get("blobs") or rc != "off" or st.get("two_tone") or lab.get("darkband")
        if not need or o.big is None:
            return
        w, h = o.big.w, o.big.h
        im = Image.frombuffer("RGB", (w, h), o.big.buffer(), "raw", "BGRX", 0, 1).copy()
        if lab.get("blobs"):
            # 사진·로고·큰 아이콘처럼 '큰 덩어리'가 있는 칸만 골라 평평하게 만든다.
            cell = max(16, round(24 * _dpi_scale(o.hwnd)))
            cw, chh = max(1, w // cell), max(1, h // cell)
            coarse = src_im.convert("L").resize((cw * 4, chh * 4), Image.BOX)
            var = coarse.filter(ImageFilter.FIND_EDGES).resize((cw, chh), Image.BOX)
            mask = var.point(lambda v: 255 if v > 22 else 0).resize((w, h), Image.NEAREST)
            flat = src_im.resize((cw, chh), Image.BOX).resize((w, h), Image.BILINEAR)
            flat = flat.convert("L").point(lambda v: 96 + v // 6).convert("RGB")
            im.paste(flat, (0, 0), mask)
        if rc == "invert":
            im = ImageOps.invert(im)
        elif rc == "swap":
            r, g, b = im.split()
            im = Image.merge("RGB", (b, r, g))
        elif rc == "paper":
            L = im.convert("L")
            if sum(L.resize((8, 8), Image.BOX).getdata()) / 64 < 110:
                L = ImageOps.invert(L)                    # 어두운 앱도 흰 종이 문서처럼
            im = ImageOps.colorize(L, (60, 60, 60), (250, 250, 248))
        elif rc == "tint":
            # 주변(또는 스포이트로 고른) 색의 어두운 쪽~밝은 쪽으로 다시 칠해 주변에 섞이게
            tr, tg, tb = _hex_rgb(self._tint_of(o, lab, rect))
            dark = (tr * 35 // 100, tg * 35 // 100, tb * 35 // 100)
            light = (min(255, tr + (255 - tr) * 45 // 100), min(255, tg + (255 - tg) * 45 // 100),
                     min(255, tb + (255 - tb) * 45 // 100))
            im = ImageOps.colorize(im.convert("L"), dark, light)
        if st.get("two_tone"):
            # 색을 없애고 밝기 차가 작은 두 색 사이로만: 가는 획은 떨어진 곳·비스듬한 각도에서 먼저 사라진다
            im = ImageOps.colorize(im.convert("L"), (52, 57, 64), (98, 106, 118))
        if lab.get("darkband"):
            # 아주 어두운 단계 안에서만 보이게(VA·TN 화면은 옆에서 보면 이 단계가 뭉개진다)
            im = ImageOps.colorize(im.convert("L"), (0, 0, 0), (46, 46, 50))
        ctypes.memmove(o.big.bits, im.tobytes("raw", "BGRX"), o.big.nbytes)

    def _spot_shape(self, o):
        """덜 가릴 자리의 (가로 반지름, 세로 반지름, 가운데가 비치는 정도 0~1)."""
        r = max(20, round(int(self.cfg.get("spot_radius", 70)) * _dpi_scale(o.hwnd)))
        band = self.cfg.get("spot_shape", "circle") == "band"
        rx, ry = (int(r * 2.6), max(12, int(r * 0.55))) if band else (r, r)
        return rx, ry, max(0.1, min(1.0, int(self.cfg.get("spot_strength", 55)) / 100.0))

    def _draw_spots(self, o, dst, src_im, spots, gray):
        """마우스·입력 위치 주변만 '조금 덜' 가린다.
        원본을 일부만 섞고 가장자리를 아주 넓게 흐려 경계가 보이지 않게 한다. 색 처리(흑백·회색으로 옅게·어둡게)는
        이 다음에 가림막 전체와 똑같이 적용되므로 그 자리만 색이 튀지 않는다.
        모양: circle(원) / band(가로 띠: 읽는 줄 방향으로 넓게)."""
        rx, ry, peak = self._spot_shape(o)
        w, h = src_im.size
        p = QPainter(dst)
        for cx, cy in spots:
            x0, y0 = max(0, cx - rx), max(0, cy - ry)
            x1, y1 = min(w, cx + rx), min(h, cy + ry)
            if x1 <= x0 or y1 <= y0:
                continue
            patch = src_im.crop((x0, y0, x1, y1))
            if gray:
                patch = patch.convert("L")
            patch = patch.convert("RGBA")
            pw, ph = patch.size
            buf = patch.tobytes("raw", "BGRA")
            q = QImage(buf, pw, ph, pw * 4, QImage.Format_ARGB32).copy()
            mask = QImage(pw, ph, QImage.Format_ARGB32_Premultiplied)
            mask.fill(0)
            mp = QPainter(mask)
            mp.translate(cx - x0, cy - y0)
            mp.scale(1.0, ry / rx)            # 원을 눌러 띠 모양으로
            g = QRadialGradient(0, 0, rx)
            a0 = int(255 * peak)
            g.setColorAt(0.0, QColor(0, 0, 0, a0))
            g.setColorAt(0.35, QColor(0, 0, 0, int(a0 * 0.8)))
            g.setColorAt(0.7, QColor(0, 0, 0, int(a0 * 0.3)))
            g.setColorAt(1.0, QColor(0, 0, 0, 0))
            mp.fillRect(-rx, -rx, rx * 2, rx * 2, g)
            mp.end()
            qp = QPainter(q)
            qp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            qp.drawImage(0, 0, mask)
            qp.end()
            p.drawImage(x0, y0, q)
        p.end()

    def _decoy_source(self, st):
        """위장 화면으로 보여 줄 다른 프로그램 창. decoy_title 이 있으면 제목에 그 글이 든 창을 먼저.
        없으면 None. 1초 동안 결과를 기억한다(창 목록 훑기는 무겁다)."""
        exe = (st.get("decoy_exe") or "").lower()
        title = (st.get("decoy_title") or "").lower()
        if not exe:
            return None
        key = (exe, title)
        cache = getattr(self, "_decoy_cache", None)
        now = time.monotonic()
        if cache and cache[0] == key and now - cache[1] < 1.0 and user32.IsWindow(cache[2] or 0):
            return cache[2]
        best = None
        for h, _ in list_windows():
            if h in self.overlays or user32.IsIconic(h):
                continue
            if process_name(window_pid(h)).lower() != exe:
                continue
            if title and title in window_text(h).lower():
                best = h
                break
            if best is None:
                best = h
        self._decoy_cache = (key, now, best)
        return best

    def _flat(self, st, w, h):
        """단색·이미지·위장 화면 그림: (그림이 달라졌는지 볼 키, 그 크기 Dib 에 그리는 함수)."""
        mode = st["cover_mode"]
        path, mt, sig, decoy_im = None, 0, None, None
        if mode == "image":
            path = st["image"]
        elif mode == "decoy" and st.get("decoy_image"):
            path = decoy_file(st["decoy_image"])
        if path:
            try:
                mt = os.path.getmtime(path)
            except OSError:
                mt = -1
        if mode == "decoy":
            if path:
                decoy_im = _load_pil(path)
            else:
                src = self._decoy_source(st)
                got = self._print_window(src) if src else None
                if got:
                    im, (wx, wy, _, _) = got
                    fx, fy, fw, fh = frame_rect(src)
                    decoy_im = im.crop((fx - wx, fy - wy, fx - wx + fw, fy - wy + fh))
                    sig = hash(decoy_im.resize((max(2, fw // 8), max(2, fh // 8)), Image.BOX).tobytes())
        key = ("flat", mode, st["color"], path, mt, sig, st["image_fit"], st["cover_text"], st.get("text_font"),
               st.get("text_size"), st.get("text_color"), st.get("text_shadow"), st.get("text_underline"),
               st.get("text_align"), w, h)

        def paint(big):
            dst = QImage(big.buffer(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied)
            dst.fill(QColor(*_hex_rgb(st["color"]), 255))
            if mode == "image" and path:
                img = _load_image(path)
                if img is not None:
                    self._draw_image(dst, img, st["image_fit"] or "cover")
            elif decoy_im is not None:
                data = decoy_im.convert("RGB").tobytes("raw", "BGRX")
                q = QImage(data, decoy_im.width, decoy_im.height, decoy_im.width * 4, QImage.Format_RGB32)
                self._draw_image(dst, q, "cover")
        return key, paint

    def _render_flat(self, o, rect, force, st):
        """단색·이미지·위장 화면 가림막. 원본은 마우스 주변(켜 둔 경우)에만 쓴다."""
        x, y, w, h = rect
        lab = self._lab(o)
        hybrid = bool(st["cover_mode"] == "decoy" and lab.get("hybrid") and not self.idle and not o.capture_only)
        base_key, paint = self._flat(st, w, h)
        spot_on, (spots, lens) = self._spot_on(o), self._split_spots(o, rect)
        self._pw_busy = False
        src_im = self._capture(o, rect) if (spots or lens or hybrid) else None
        if o.kind == "window" and not o.gpu_pending:
            self._check_spot(o, spot_on, bool(spots or lens), src_im is not None)
        moved = not (lens and self._pw_busy) and self._draw_lens(o, rect, src_im, lens, st)
        key = (base_key, st["opacity"], tuple(spots),
               hash(src_im.resize((max(2, w // 8), max(2, h // 8)), Image.BOX).tobytes())
               if src_im is not None and (spots or hybrid) else None, hybrid, tuple(sorted(lab.items())))
        if o.prev_key == key and not force:
            self._move_layered(o, x, y)
            return moved
        if spot_on:
            # 마우스를 따라 자주 다시 그리므로 바탕 그림은 한 번만 만들어 두고 쓴다
            if o.base is None or (o.base.w, o.base.h) != (w, h):
                if o.base:
                    o.base.free()
                o.base, o.base_key = Dib(w, h), None
            if o.base_key != base_key:
                paint(o.base)
                self._draw_text(o, st, o.base)
                o.base_key = base_key
            ctypes.memmove(o.big.bits, o.base.bits, o.big.nbytes)
        else:
            if o.base:
                o.base.free()
                o.base = o.base_key = None
            paint(o.big)
            self._draw_text(o, st, o.big)
        if hybrid and src_im is not None:
            # 실험: 위장 화면의 큰 모양·색 위에 진짜 창의 가는 획만 옅게 얹는다
            base = Image.frombuffer("RGB", (w, h), o.big.buffer(), "raw", "BGRX", 0, 1).copy()
            hp = near_filter(src_im, st["strength"] if st["strength"] is not None else 60,
                             self._near_f(o, lab), gray=True)
            mixed = ImageChops.add(base, hp, scale=1.0, offset=-128)
            ctypes.memmove(o.big.bits, mixed.tobytes("raw", "BGRX"), o.big.nbytes)
        if spots and src_im is not None:
            self._draw_spots(o, QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32),
                             src_im, spots, bool(st["gray"]))
        o.prev_key = key
        if not o.capture_ok:
            o.capture_ok = True
            self._notify()
        self._update_layered(o, x, y, w, h)
        return True

    def _check_admin(self, o):
        """관리자 권한 프로그램의 창이라 우리가 내용을 받을 수 없는가(가림막마다 한 번만 알아본다)."""
        if o.admin is None:
            o.admin = needs_admin(window_pid(o.target))
        return o.admin

    def _check_spot(self, o, on, wanted, got):
        """'마우스 주변만 보기'에 쓸 창 내용을 받을 수 있는지 적어 둔다(못 받으면 화면에서 까닭을 알린다)."""
        if not on:
            ok = True
        elif wanted and not self._pw_busy:
            ok = got
        else:
            ok = o.spot_ok and not (self.window_mode and self._check_admin(o))
        if ok != o.spot_ok:
            o.spot_ok = ok
            if not ok:
                self._check_admin(o)
            self._notify()

    def _draw_dim(self, o, st):
        """어둡게: 밝기와 대비를 함께 낮춰 비스듬히·멀리서 보면 거의 안 보이게."""
        dim = int(st.get("dim") or 0)
        if dim <= 0 or o.big is None or st.get("cover_mode") != "near":
            return                       # 밝기는 '가까이서만 보이기'에만 쓴다
        w, h = o.big.w, o.big.h
        dst = QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32)
        p = QPainter(dst)
        p.fillRect(0, 0, w, h, QColor(0, 0, 0, round(255 * min(90, dim) / 100)))
        p.end()

    @staticmethod
    def _draw_image(dst, img, fit):
        w, h = dst.width(), dst.height()
        iw, ih = img.width(), img.height()
        p = QPainter(dst)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if fit == "tile":
            for ty in range(0, h, ih):
                for tx in range(0, w, iw):
                    p.drawImage(tx, ty, img)
        elif fit == "stretch":
            p.drawImage(QRect(0, 0, w, h), img)
        else:
            sc = (max if fit == "cover" else min)(w / iw, h / ih)
            dw, dh = round(iw * sc), round(ih * sc)
            p.drawImage(QRect((w - dw) // 2, (h - dh) // 2, dw, dh), img)
        p.end()

    def _draw_text(self, o, st, big):
        """가림막 가운데 글. 엔진 스레드에서 Qt 글꼴을 쓰면 주 스레드가 바쁠 때 멈출 수 있어(실측)
        스레드에 안전한 PIL 글꼴로 그린다."""
        text = (st.get("cover_text") or "").strip()
        if not text or st["cover_mode"] not in ("solid", "image"):   # 확실히 가리는 가림막에만
            return
        w, h = big.w, big.h
        size = int(st.get("text_size") or 0)          # 0 = 가림막 크기에 맞춰 자동
        if size > 0:
            px = max(8, round(size * _dpi_scale(o.hwnd)))
        else:
            px = max(12, min(int(h * 0.12), int(w / max(4, len(text)) * 1.4),
                             round(40 * _dpi_scale(o.hwnd))))
        color = _hex_rgb(st.get("text_color") or "#ffffff", (255, 255, 255))
        font_path = font_file_for_family(st.get("text_font") or "", True)
        im = Image.frombuffer("RGB", (w, h), big.buffer(), "raw", "BGRX", 0, 1).copy()
        # 글이 밝으면 어두운 그림자, 어두우면 밝은 그림자
        _draw_center_text(im, text, px, shadow=st.get("text_shadow", True) is not False,
                          font_path=font_path, color=color,
                          align=st.get("text_align") or "center",
                          underline=bool(st.get("text_underline", False)))
        ctypes.memmove(big.bits, im.tobytes("raw", "BGRX"), big.nbytes)

    def _blend(self, o):
        """가림막 전체 불투명도(설정 불투명도 x 서서히 전환 알파)."""
        op = self._st(o).get("opacity")
        op = 100 if op is None else max(5, min(100, int(op)))
        # AlphaFormat=0: 픽셀마다의 알파는 쓰지 않는다. 가림막 그림은 늘 불투명하게 그리는데,
        # PIL 의 BGRX 쓰기 등으로 알파 바이트가 0이 되면 AC_SRC_ALPHA 에서는 '더하기' 합성이 되어
        # 원본이 비쳐 보였다(실측). 불투명도는 전체 상수로만 준다.
        return BLENDFUNCTION(0, 0, round(255 * op / 100 * max(0.0, min(1.0, o.alpha))), 0)

    def _move_layered(self, o, x, y):
        """그림은 그대로 두고 위치만 옮긴다.
        원본 DC 없이 blend 를 넘기면 화면 합성이 깨져 원본이 비쳐 보였다(실측) → blend 는 넘기지
        않는다. 불투명도가 바뀌는 중(서서히 전환)이면 그림째 다시 올린다."""
        if o.alpha < 1.0 and o.big is not None:
            self._update_layered(o, x, y, o.big.w, o.big.h)
            return
        user32.UpdateLayeredWindow(o.hwnd, None, ctypes.byref(wt.POINT(x, y)), None,
                                   None, None, 0, None, ULW_ALPHA)

    def _update_layered(self, o, x, y, w, h):
        _paint_layered(o.hwnd, o.big, x, y, self._blend(o))


def _num(label):
    try:
        return int(label.split()[-1])
    except (ValueError, IndexError):
        return 0
