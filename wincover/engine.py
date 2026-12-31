# -*- coding: utf-8 -*-
"""가림막 엔진: 고른 창 위에 흐림·흑백 가림막을 띄우고 따라다니게 한다.

가림막 창을 만들고 옮기고 그리는 일은 모두 엔진 스레드(Win32 메시지 루프) 한 곳에서만 한다.
다른 스레드는 post() 로 명령을 넣는다.

그리기 방식(capture_blur 설정)
- 켜짐(기본, "window"): 대상 창 자체를 PrintWindow 로 받아 그린다. 가림막이 화면 캡처·공유에도
  잡히므로 녹화·공유 화면에서도 흐리게 보인다.
- 꺼짐("screen"): 화면에서 대상 영역을 받아 그린다. 가림막은 캡처에서 빠지므로(WDA_EXCLUDEFROMCAPTURE)
  공유 화면에는 원본이 보인다. 대상 창 위에 뜬 팝업까지 함께 흐려진다.

'공유 화면만'(capture_only_all)이면 가림막은 켜짐과 같게 두고, 캡처에서 빠지는 창(Peek)을 그 위에 띄워
내 화면에는 아래 모습을 그대로 비춘다.

흐림 = 작게 줄였다(GDI HALFTONE, 상자 평균) 살짝 블러 후 부드럽게 늘리기(Qt 양선형).

지킬 것: 다른 프로세스의 창을 가림막의 owner 로 삼지 않는다(입력 큐가 묶여 키보드가 먹통이 될 수 있음).
"""
import ctypes
import ctypes.wintypes as wt
import itertools
import json
import re
import os
import queue
import secrets
import threading
import time
import traceback
import types
import winreg

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps
from PySide6.QtCore import QRect, QRectF
from PySide6.QtGui import QColor, QImage, QPainter, QRadialGradient

from . import adjust, aside, decoys, disguise, faces, labfx, meeting, recall, sound, veil
from . import gpu as gpu_mod
from .config import DATA_DIR, STYLE_KEYS, log
from .win import is_admin, window_affinity

TITLE_STATE = os.path.join(DATA_DIR, "title_orig.json")     # 바꾼 창 제목의 원래 글(비정상 종료 뒤 되돌리기용)
FACE_STATE = os.path.join(DATA_DIR, "icon_orig.json")       # 아이콘을 바꾼 창의 원래 것(〃)
ASIDE_STATE = os.path.join(DATA_DIR, "aside.json")          # 숨긴 프로그램의 소리와 트레이 아이콘(〃)
MUTE_STATE = os.path.join(DATA_DIR, "muted.json")           # 보스 키로 소리를 끈 장치(〃)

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


class LAYEREDINFO(ctypes.Structure):       # UPDATELAYEREDWINDOWINFO
    _fields_ = [("cbSize", wt.DWORD), ("hdcDst", wt.HDC), ("pptDst", ctypes.c_void_p), ("psize", ctypes.c_void_p),
                ("hdcSrc", wt.HDC), ("pptSrc", ctypes.c_void_p), ("crKey", wt.DWORD), ("pblend", ctypes.c_void_p),
                ("dwFlags", wt.DWORD), ("prcDirty", ctypes.c_void_p)]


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
user32.FillRect.argtypes = [wt.HDC, ctypes.POINTER(wt.RECT), wt.HANDLE]
gdi32.GetStockObject.argtypes = [ctypes.c_int]
gdi32.GetStockObject.restype = wt.HANDLE
user32.UpdateLayeredWindowIndirect.argtypes = [wt.HWND, ctypes.c_void_p]
user32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT),
                                       ctypes.POINTER(wt.SIZE), wt.HDC, ctypes.POINTER(wt.POINT),
                                       wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
user32.IsHungAppWindow.argtypes = [wt.HWND]
user32.SetPropW.argtypes = [wt.HWND, wt.LPCWSTR, wt.HANDLE]
user32.GetPropW.argtypes = user32.RemovePropW.argtypes = [wt.HWND, wt.LPCWSTR]
user32.GetPropW.restype = user32.RemovePropW.restype = wt.HANDLE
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
user32.GetTopWindow.argtypes, user32.GetTopWindow.restype = [wt.HWND], wt.HWND
user32.ShowWindowAsync.argtypes = [wt.HWND, ctypes.c_int]
user32.GetAncestor.argtypes = [wt.HWND, wt.UINT]
user32.GetAncestor.restype = wt.HWND
user32.GetForegroundWindow.restype = wt.HWND
user32.WindowFromPoint.argtypes = [wt.POINT]
user32.WindowFromPoint.restype = wt.HWND
user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
user32.FindWindowExW.restype = wt.HWND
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
user32.InternalGetWindowText.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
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
GW_OWNER, GW_HWNDPREV, GW_HWNDNEXT = 4, 3, 2
GA_ROOT, GA_ROOTOWNER = 2, 3
# 차례로: 최소화·복원 애니메이션 끄기, 미리보기에 내용 대신 아이콘만, 크게 미리 보기 막기, 다른 창을 크게 미리 볼 때 안 사라지기
DWMWA_NO_ANIMATION, DWMWA_FORCE_ICONIC, DWMWA_DISALLOW_PEEK, DWMWA_STAY = 3, 7, 11, 12
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAK, DWMWA_CLOAKED = 13, 14
DWMWA_CAPTION_BUTTON_BOUNDS = 5
WM_TIMER, WM_APP, WM_HOTKEY = 0x113, 0x8000, 0x312
SHARED_EXES = {"explorer.exe", "python.exe", "pythonw.exe", "java.exe", "javaw.exe", "wscript.exe", "mshta.exe"}      # 서로 다른 프로그램이 함께 쓰는 실행 파일
LIST_HK = 100                # 목록마다의 단축키 번호 = 이것 + 목록 번호
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
EVENT_SYSTEM_FOREGROUND = 0x3
EVENT_SYSTEM_MINIMIZEEND = 0x17
EVENT_OBJECT_CREATE, EVENT_OBJECT_DESTROY, EVENT_OBJECT_LOCATIONCHANGE = 0x8000, 0x8001, 0x800B
EVENT_OBJECT_SHOW, EVENT_OBJECT_HIDE, EVENT_OBJECT_NAMECHANGE = 0x8002, 0x8003, 0x800C
EVENT_OBJECT_UNCLOAKED = 0x8018      # 가상 데스크톱을 옮겨 오거나 스토어 앱 창이 나타남
WM_SETTEXT, SMTO_BLOCK, SMTO_ABORTIFHUNG = 0xC, 0x1, 0x2
PW_CACHE_MAX = 10            # 합성용 PrintWindow 그림 보관 수(최근에 쓴 것부터)
PW_CACHE_IDLE = 5.0          # 이만큼 안 쓴 그림은 놓는다(초)
GATHER_AT = (-32000, 20000)     # Gather 가 있는 곳. 감춰 두지만(cloak) 혹시라도 화면에 걸치지 않게
SIGN, SIGN_RGB = 4, (18, 171, 94)       # Gather 맨 아랫줄에 함께 비추는 표시의 크기와 색(_gather)
WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0x0, 0x2
WDA_NONE, WDA_MONITOR, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x1, 0x11
SRCCOPY = 0x00CC0020
HALFTONE = 4
ULW_ALPHA = 2
PW_RENDERFULLCONTENT = 2

MY_PID = os.getpid()
INCLUDE_OWN = False   # '창가리기' 프로그램 창도 가릴 대상으로 고를 수 있게(설정 pick_own_windows)


def _topmost(hwnd):
    return bool(user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)


def _band(hwnd):
    """Windows 가 창을 쌓는 층. 1 = 보통 프로그램의 창(그보다 크면 '항상 위'로도 그 위에 못 올라간다)."""
    v = wt.DWORD(1)
    try:
        user32.GetWindowBand(wt.HWND(hwnd), ctypes.byref(v))
    except AttributeError:
        pass
    return v.value


def _own_helper(hwnd):
    """우리 가림막·강조·클릭 막이 같은 엔진 창인가(이것들은 절대 대상이 아니다)."""
    return class_name(hwnd) == "WinCoverOverlay"
DUMP_DIR = os.environ.get("WINCOVER_DUMP")   # 시험용: 가림막에 그린 그림을 png 로 남김

FAST_MS = 33      # 화면이 바뀌는 동안(약 30fps)
GUARD_SEC = 0.4   # 작업 표시줄에서 마우스가 떠난 뒤에도 미리보기가 남아 있을 수 있는 동안
GUARD_NEAR = 90   # 마우스가 작업 표시줄에 이만큼(96 DPI 기준 픽셀) 다가오면 미리 준비한다
GUARD_REST = 3.0  # 작업 표시줄 위라도 이만큼 가만히 있고 미리보기가 없으면 그만둔다(GPU 를 못 쓰는 PC)
MIRROR_WAIT = 0.25  # Mirror 의 첫 그림을 이만큼 기다린다
PLAIN = {"cover_mode": "blur", "strength": 0, "gray": False}     # 아무 효과도 없이 그대로
TASKBARS = ("Shell_TrayWnd", "Shell_SecondaryTrayWnd")
# 작업 표시줄 미리보기, Alt+Tab, 작업 보기, 화면 나누기에서 창 고르기(Windows 판마다 다르다)
SHELL_VIEWS = ("TaskListThumbnailWnd", "XamlExplorerHostIslandWindow", "Xaml_WindowedPopupClass", "MultitaskingViewFrame",
               "TaskSwitcherWnd", "TaskSwitcherOverlayWnd", "Windows.UI.Core.CoreWindow")
GUARD_TIMER = 3
SOON_MS = 10      # 막 나타나거나 크기가 바뀐 가림막의 그림
SPOT_MS = 15      # 마우스 주변을 따라 여는 동안(GPU 로 그려 가볍다). 16 이면 타이머가 31ms 로 밀린다
SLOW_MS = 100     # 1초 넘게 그대로면 이만큼 쉬엄쉬엄 확인
FADE_SEC = 0.15   # 서서히 전환에 걸리는 시간
BUTTON_FADE_SEC = 0.25      # [가림 풀기]가 나타나거나 사라지는 시간
IDLE_AFTER = 1.0


def strength_factor(strength):
    """흐림 세기 0~100 -> 줄이는 배율. 0 = 흐림 없음(1배), 100 = 24배.
    제곱 곡선이라 낮은 쪽(살짝 흐림)을 잘게 나눠 조절하고, 높은 쪽은 금방 '거의 안 보임'에 닿는다.
    (예: 10→1.2배, 20→1.9배, 30→3.1배, 50→6.8배, 70→12배)"""
    s = max(0, min(100, strength)) / 100.0
    return 1.0 + 23.0 * s * s


def near_gain(strength):
    """'가까이서만 보이기'에 남기는 획의 진하기. 낮을수록 떨어진 자리·비스듬한 각도에서 먼저 회색 판으로만 보인다.
    0 = 0.9, 60 = 0.45, 그 위로는 한 칸마다 같은 배로 옅어져 100 이면 바로 앞에서도 겨우 보인다(0.03)."""
    s = max(0, min(100, strength))
    return 0.9 - 0.0075 * s if s <= 60 else 0.45 * (1 / 15) ** ((s - 60) / 40)


# ---------------------------------------------------------------- 창 정보
def window_text(hwnd):
    """창의 제목. 우리 창의 것도 GUI 스레드의 대답을 기다리지 않고 읽는다(끝낼 때 서로 기다리지 않게)."""
    buf = ctypes.create_unicode_buffer(4096)
    user32.InternalGetWindowText(hwnd, buf, 4096)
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


def app_path(hwnd):
    """창을 띄운 프로그램의 전체 경로. Microsoft Store 앱의 창은 Windows 가 대신 띄우므로 그 안에 든 앱의 것."""
    path = process_path(window_pid(hwnd))
    if os.path.basename(path).lower() == "applicationframehost.exe":
        app = user32.FindWindowExW(hwnd, None, "Windows.UI.Core.CoreWindow", None)
        path = app and process_path(window_pid(app)) or path
    return path


def is_cloaked(hwnd):
    v = ctypes.c_int(0)
    dwmapi.DwmGetWindowAttribute(hwnd, DWMWA_CLOAKED, ctypes.byref(v), 4)
    return v.value != 0


def class_name(hwnd):
    buf = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(hwnd, buf, 64)
    return buf.value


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


def restored_rect(hwnd):
    """최소화된 창이 다시 열릴 자리(보이지 않는 테두리까지). 모르면 None."""
    p, mi = WINDOWPLACEMENT(), MONITORINFO()
    p.length, mi.cbSize = ctypes.sizeof(p), ctypes.sizeof(mi)
    if not user32.GetWindowPlacement(hwnd, ctypes.byref(p)):
        return None
    r = p.rcNormalPosition
    if not user32.GetMonitorInfoW(user32.MonitorFromRect(ctypes.byref(r), 2), ctypes.byref(mi)):       # MONITOR_DEFAULTTONEAREST
        return None
    at = mi.rcWork
    if p.flags & 0x2:                       # WPF_RESTORETOMAXIMIZED
        return at.left, at.top, at.right - at.left, at.bottom - at.top
    dx, dy = at.left - mi.rcMonitor.left, at.top - mi.rcMonitor.top         # 적힌 자리는 작업 표시줄을 뺀 곳에서 잰 것이다
    return (r.left + dx, r.top + dy, r.right - r.left, r.bottom - r.top) if r.right > r.left and r.bottom > r.top else None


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
        if not window_text(hwnd).strip() and window_pid(hwnd) != MY_PID:     # 이름을 지운 우리 창은 제목이 없다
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


def _dragging():
    """지금 쓰는 창을 마우스나 키보드로 옮기거나 크기를 바꾸는 중인가."""
    gi = GUITHREADINFO()
    gi.cbSize = ctypes.sizeof(GUITHREADINFO)
    return bool(user32.GetGUIThreadInfo(0, ctypes.byref(gi)) and gi.flags & 0x2)      # GUI_INMOVESIZE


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
                if ex & WS_EX_TRANSPARENT or window_alpha(hwnd) <= 1:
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

    def part(self, x, y, w, h):
        """그 부분만의 PIL RGB. 큰 그림을 통째로 바꾼 뒤 자르는 것보다 훨씬 빠르다."""
        if x < 0 or y < 0 or x + w > self.w or y + h > self.h:
            return Image.frombuffer("RGB", (self.w, self.h), self.buffer(), "raw", "BGRX", 0, 1).crop((x, y, x + w, y + h))
        data = (ctypes.c_char * (((h - 1) * self.w + w) * 4)).from_address(self.bits + (y * self.w + x) * 4)
        return Image.frombuffer("RGB", (w, h), data, "raw", "BGRX", self.w * 4, 1)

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
user32.GetLayeredWindowAttributes.argtypes = [wt.HWND, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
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


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT), ("ptMinPosition", wt.POINT), ("ptMaxPosition", wt.POINT),
                ("rcNormalPosition", wt.RECT)]


user32.GetWindowPlacement.argtypes = [wt.HWND, ctypes.POINTER(WINDOWPLACEMENT)]
user32.MonitorFromRect.argtypes = [ctypes.POINTER(wt.RECT), wt.DWORD]
user32.MonitorFromRect.restype = wt.HANDLE
user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
user32.EnumDisplayMonitors.argtypes = [wt.HDC, ctypes.c_void_p, ctypes.c_void_p, wt.LPARAM]

HWND_MESSAGE = wt.HWND(-3)
WM_NCHITTEST, WM_MOUSEACTIVATE, WM_SETCURSOR = 0x84, 0x21, 0x20
WM_WINDOWPOSCHANGED, WM_RBUTTONUP = 0x47, 0x205
WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEMOVE, WM_KEYDOWN = 0x201, 0x202, 0x200, 0x100
WM_CAPTURECHANGED = 0x215
HTCLIENT = 1
WM_CLOSE = 0x10
GWL_STYLE, WS_CAPTION, WS_THICKFRAME = -16, 0xC00000, 0x40000
MA_NOACTIVATE = 3
IDC_CROSS, IDC_ARROW = 32515, 32512
TPM_RETURNCMD, TPM_RIGHTBUTTON = 0x100, 0x2
MF_STRING, MF_CHECKED, MF_SEPARATOR = 0x0, 0x8, 0x800
LWA_ALPHA = 2
VK_ESCAPE = 0x1B
MODES = ("blur", "mosaic", "solid", "image", "near", "decoy", "hide")
LOW_CONTRAST = (52, 57, 64), (98, 106, 118)     # '저대비'의 가장 어두운 색과 밝은 색(wcgpu.cpp 와 같게)
ACCENT = (36, 104, 229)         # 화면 위에 그리는 버튼·테두리 색(theme 의 accent 와 같다)
# 보스 키 화면의 바탕: 가림 효과의 다른 설정(흑백·밝기·문구 등)이 섞이지 않게 한다
BOSS_PLAIN = {"cover_mode": "decoy", "opacity": 100, "gray": False, "dim": 0, "two_tone": False, "cover_text": "", "image": "",
              "image_fit": "cover", "decoy_exe": "", "decoy_title": "", "decoy_image": "", "decoy_name": ""}
TYPING_VKS = [0x08, 0x0D, 0x20] + list(range(0x30, 0x3A)) + list(range(0x41, 0x5B)) \
    + list(range(0x60, 0x70)) + list(range(0xBA, 0xC1)) + list(range(0xDB, 0xDF)) + [0xE5, 0x15]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.SetWindowTextW.argtypes = [wt.HWND, wt.LPCWSTR]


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


def bar_image(sc, name, size="", done=True):
    """영역을 조절하는 동안 그 위에 띄우는 막대: 손잡이 점 · 이름 · 크기 · [완료]. (그림, [완료]의 왼쪽 끝. 없으면 None)"""
    f, b = _font_from("malgun.ttf", round(13 * sc)), _font_from("malgunbd.ttf", round(13 * sc))
    dr = ImageDraw.Draw(Image.new("L", (1, 1)))
    if dr.textlength(name, font=b) > 420 * sc:
        while name and dr.textlength(name + "…", font=b) > 420 * sc:
            name = name[:-1]
        name += "…"
    h, pad = round(32 * sc), round(11 * sc)
    at_name = pad + round(18 * sc)
    at_size = at_name + round(dr.textlength(name, font=b)) + (round(10 * sc) if name and size else 0)
    end = at_size + round(dr.textlength(size, font=f)) + pad
    at_done, w = None, end
    if done:
        at_done = end + round(2 * sc)
        w = at_done + round(dr.textlength("완료", font=b)) + round(24 * sc) + round(4 * sc)

    def paint(d, k):
        d.rounded_rectangle((0, 0, w * k - 1, h * k - 1), radius=round(9 * sc * k), fill=(38, 43, 54, 240),
                            outline=(255, 255, 255, 90), width=max(1, round(sc * k)))
        r = 1.5 * sc * k
        for i in (-1, 0, 1):
            for j in (0, 1):
                x, y = (pad + 3 * sc + j * 5.5 * sc) * k, (h / 2 + i * 5.5 * sc) * k
                d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 220))
        if done:
            g = round(4 * sc)
            d.rounded_rectangle((at_done * k, g * k, (w - g) * k - 1, (h - g) * k - 1), radius=round(6 * sc * k), fill=ACCENT + (255,))
    im = _smooth(w, h, paint)
    dr = ImageDraw.Draw(im)
    mid = h / 2
    dr.text((at_name, mid), name, font=b, fill=(255, 255, 255, 255), anchor="lm")
    dr.text((at_size, mid), size, font=f, fill=(206, 214, 228, 255), anchor="lm")
    if done:
        dr.text(((at_done + w - round(4 * sc)) / 2, mid), "완료", font=b, fill=(255, 255, 255, 255), anchor="mm")
    return im, at_done


def title_image(sc, name, hint, w):
    """시험용 영역 위에 붙는 제목 줄(창의 제목 표시줄처럼): 손잡이 점 · 이름 · 자리가 있으면 오른쪽에 안내."""
    f, b = _font_from("malgun.ttf", round(12 * sc)), _font_from("malgunbd.ttf", round(13 * sc))
    w, h, r, pad = max(w, round(120 * sc)), round(30 * sc), round(8 * sc), round(11 * sc)
    im = Image.new("RGBA", (w, h), ACCENT + (255,))
    corner = _smooth(r, r, lambda d, k: d.ellipse((0, 0, 2 * r * k, 2 * r * k), fill=ACCENT + (255,)))
    im.paste(corner, (0, 0))
    im.paste(corner.transpose(Image.FLIP_LEFT_RIGHT), (w - r, 0))

    def dots(d, k):
        for i in range(6):
            x, y, q = (3 + i % 2 * 5.5) * sc * k, (h / 2 + (i // 2 - 1) * 5.5 * sc) * k, 1.5 * sc * k
            d.ellipse((x - q, y - q, x + q, y + q), fill=(255, 255, 255, 230))
    im.alpha_composite(_smooth(round(12 * sc), h, dots), (pad, 0))
    dr = ImageDraw.Draw(im)
    at, end = pad + round(18 * sc), w - pad
    if dr.textlength(name, font=b) > end - at:
        while name and dr.textlength(name + "…", font=b) > end - at:
            name = name[:-1]
        name += "…"
    dr.text((at, h / 2), name, font=b, fill=(255, 255, 255, 255), anchor="lm")
    if at + dr.textlength(name, font=b) + round(16 * sc) + dr.textlength(hint, font=f) <= end:
        dr.text((end, h / 2), hint, font=f, fill=(222, 232, 255, 255), anchor="rm")
    return im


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


def caption_buttons(hwnd, frame, scale):
    """창 오른쪽 위의 최소화·최대화·닫기가 차지하는 폭과 높이. 모르면 보통 크기."""
    r = wt.RECT()
    if dwmapi.DwmGetWindowAttribute(hwnd, 5, ctypes.byref(r), ctypes.sizeof(r)) == 0 and r.right > r.left:   # DWMWA_CAPTION_BUTTON_BOUNDS
        x = window_rect(hwnd)[0]
        return max(0, frame[0] + frame[2] - x - r.left), max(1, r.bottom - max(0, r.top))
    return round(140 * scale), round(32 * scale)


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


def same_monitor(mid, dev, mid2, dev2):
    """같은 모니터인가: 고유 이름으로, 어느 한쪽이 그것을 모르면 화면 장치로."""
    return mid == mid2 if mid and mid2 else bool(dev) and dev == dev2


def is_monitor(t):
    """가릴 대상 하나(목록·프리셋·저장해 둔 것)가 모니터 전체인가."""
    return bool(t.get("full_monitor")) or t.get("kind") == "monitor"


def is_region(t):
    return t["kind"] == "panel" and not is_monitor(t) and not t.get("special")


def chosen(t):
    """목록의 한 줄에서 사용자가 정한 것만(되돌릴 때 견주려고). 방송·회의 때문에 켜진 것은 꺼진 것으로 보고, 창 제목과 모니터의 크기처럼
    저절로 바뀌는 것은 뺀다."""
    region = is_region(t)
    return dict({k: t.get(k) for k in ("style", "locked", "in_use", "spot", "own_title", "boss", "was")}, enabled=bool(t["enabled"] and not t.get("by_share")),
                label=t["label"] if region or t.get("named") else None, rect=tuple(t["rect"]) if region else None)


AIM = ("id", "closed", "trace", "who", "auto", "stand", "hid")       # 목록의 한 줄에서 어느 창인지를 말하는 것


def window_who(hwnd):
    """저장해 둔 창 번호가 아직 그 창의 것인지 알아보는 값: [프로세스 번호, 스레드 번호, 창 종류].
    창이 닫히면 번호를 다른 창이 다시 쓸 수 있다. 제목은 개인 정보일 수 있어 쓰지 않는다."""
    pid, buf = wt.DWORD(), ctypes.create_unicode_buffer(256)
    tid = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    user32.GetClassNameW(hwnd, buf, 256)
    return [pid.value, tid, buf.value]


def window_open(t):
    """목록의 한 줄(snapshot_ex)이 가리키는 창이 아직 열려 있는가. 창이 닫히면 그 번호를 다른 창이 다시 쓸 수 있다."""
    h = 0 if t.get("closed") else int(t["id"])
    return bool(user32.IsWindow(h)) and t.get("who") in (None, window_who(h))


def same_window(a, b):
    """목록의 두 줄이 같은 창인가. a 의 창이 닫혔으면 그 뒤에 다시 연 창도 같은 창이다."""
    if a["id"] == b["id"]:
        return True
    last, marks = ((t.get("trace") or {}).get("marks") for t in (a, b))
    return bool(last and marks and last[-1] in marks and not window_open(a))


SHARE_APPS_DEFAULT = meeting.DEFAULT     # 방송·회의 프로그램. 설정에서 더하거나 뺄 수 있다
SHARE_HOLD = 10.0       # 방송·회의가 이만큼 끊겨 있어야 끝난 것으로 본다(통화방을 옮기는 사이에 풀리지 않게)
CLOSED_MAX = 30         # 목록에 남겨 두는 닫힌 창의 수(오래된 것부터 빠진다)
FRESH = 300.0           # 창이 뜬 뒤 이만큼은 제목이 바뀔 때마다 닫힌 창인지 본다(제목이 나중에 정해지는 프로그램이 많다)
FIRST_WAIT = 2.0        # 프로그램만 같은 창은 이만큼 기다렸다가 잇는다(제목까지 같은 창이 뒤따라 뜰 수 있다)
ANEW = 2.0              # 새 창을 띄우고 나서 옛 창을 닫는 프로그램도 있어서, 닫히기 이만큼 전에 뜬 창까지 본다
TOGETHER = 5.0          # 이만큼 안에 뜬 창들은 프로그램을 켤 때 함께 뜬 것으로 본다
SHARE_KEEP = 60.0       # 방송·회의 살피기를 끈 뒤 이만큼은 계속 듣는다(잠깐 껐다 켜도 통화를 처음부터 다시 알아보지 않게)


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
    if is_admin():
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


def _corner_rect(w, h):
    """주 모니터 작업 영역의 오른쪽 아래 귀퉁이(w, h = 96 DPI 기준)."""
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    mon = user32.MonitorFromPoint(wt.POINT(0, 0), 1)  # MONITOR_DEFAULTTOPRIMARY
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork
    sc = monitor_dpi_scale(r.left + 1, r.top + 1)
    w = min(round(w * sc), (r.right - r.left) // 2)
    h = min(round(h * sc), (r.bottom - r.top) * 2 // 3)
    return r.right - w, r.bottom - h, w, h


def notify_corner_rect():
    """알림들이 뜨는 자리."""
    return _corner_rect(400, 560)


# Windows 알림은 보통 창이 올라갈 수 없는 층에 떠서 가림막으로 덮을 수 없다. 그래서 알림이 뜨는 창을 완전히 투명하게 해 둔다(클릭도 그 아래로
# 간다). 알림은 알림 센터에 그대로 쌓인다. 셸은 창 하나를 만들어 두고 계속 쓰므로 되돌려 놓아야 한다.
CORE_WINDOW = "Windows.UI.Core.CoreWindow"
TOAST_TITLES = {"새 알림", "New notification", "新しい通知", "新通知"}


def toast_rect():
    """Windows 알림 하나가 뜨는 자리(글이 가장 짧을 때)."""
    return _corner_rect(396, 150)


def toast_window():
    """Windows 알림이 뜨는 창. 켜고 나서 알림이 온 적이 없으면 아직 없다(None)."""
    h = None
    while True:
        h = user32.FindWindowExW(None, h, CORE_WINDOW, None)
        if not h:
            return None
        if window_text(h) in TOAST_TITLES and process_name(window_pid(h)).lower() == "shellexperiencehost.exe":
            return int(h)


def toast_faded(h):
    """알림 창이 완전히 투명한가."""
    alpha, flags = ctypes.c_ubyte(255), wt.DWORD()
    return bool(user32.GetLayeredWindowAttributes(h, None, ctypes.byref(alpha), ctypes.byref(flags))) and \
        bool(flags.value & LWA_ALPHA) and alpha.value == 0


def fade_toast(h, on):
    ex, see = user32.GetWindowLongPtrW(h, GWL_EXSTYLE), WS_EX_LAYERED | WS_EX_TRANSPARENT
    if on:
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex | see)
        user32.SetLayeredWindowAttributes(h, 0, 0, LWA_ALPHA)
    else:
        user32.SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA)
        user32.SetWindowLongPtrW(h, GWL_EXSTYLE, ex & ~see)


def monitor_dpi_scale(x, y):
    try:
        mon = user32.MonitorFromPoint(wt.POINT(x, y), 2)
        dx, dy = wt.UINT(), wt.UINT()
        if ctypes.windll.shcore.GetDpiForMonitor(mon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0:
            return dx.value / 96.0
    except Exception:
        pass
    return _dpi_scale()


def _paint_layered(hwnd, dib, x, y, blend=None):
    """LAYERED 창에 그림을 올린다(자리와 크기도 그림에 맞춘다). blend 가 없으면 그림의 픽셀마다 투명도를 쓴다. 되면 True."""
    sdc = user32.GetDC(None)
    try:
        return bool(user32.UpdateLayeredWindow(hwnd, sdc, ctypes.byref(wt.POINT(x, y)), ctypes.byref(wt.SIZE(dib.w, dib.h)),
                                               dib.dc, ctypes.byref(wt.POINT(0, 0)), 0,
                                               ctypes.byref(blend or BLENDFUNCTION(0, 0, 255, 1)), ULW_ALPHA))
    finally:
        user32.ReleaseDC(None, sdc)


def _paint_part(hwnd, dib, part, blend):
    """LAYERED 창에서 그림의 일부(x, y, w, h)만 새로 올린다."""
    x, y, w, h = part
    size, src, dirty = wt.SIZE(dib.w, dib.h), wt.POINT(0, 0), wt.RECT(x, y, x + w, y + h)
    info = LAYEREDINFO(cbSize=ctypes.sizeof(LAYEREDINFO), psize=ctypes.addressof(size), hdcSrc=dib.dc, pptSrc=ctypes.addressof(src),
                       pblend=ctypes.addressof(blend), dwFlags=ULW_ALPHA, prcDirty=ctypes.addressof(dirty))
    return user32.UpdateLayeredWindowIndirect(hwnd, ctypes.byref(info))


def _marked(draw):
    """그리는 동안 self._drawing 을 올려 둔다. 다른 창의 그림을 기다리는 사이에 온 메시지(모니터가 빠져 영역들이 옮겨질 때 등)가 그 안에서
    또 그리면, 쓰던 그림이 없어져 프로그램이 죽는다 → 메시지를 받아 그리는 곳은 이것을 보고 다음 틱에 맡긴다."""
    def run(self, *a, **k):
        self._drawing += 1
        try:
            return draw(self, *a, **k)
        finally:
            self._drawing -= 1
    return run


def apps_dark():
    """Windows 설정의 앱 모드가 '어둡게'인가."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def window_alpha(hwnd):
    """창 전체에 준 불투명도(0~255). 실시간 그림(DWM 미리보기)에는 빠져 있어 따로 맞춰야 한다."""
    if user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_LAYERED:
        key, alpha, flags = wt.DWORD(), ctypes.c_ubyte(), wt.DWORD()
        if user32.GetLayeredWindowAttributes(hwnd, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags)) and flags.value & LWA_ALPHA:
            return alpha.value
    return 255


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
    return _monitor_info(user32.MonitorFromPoint(pt, 2), work)  # MONITOR_DEFAULTTONEAREST


def monitor_rect_of(hwnd):
    """그 창이 있는 모니터 전체. hwnd 가 없으면 마우스가 있는 모니터."""
    return _monitor_info(user32.MonitorFromWindow(hwnd, 2), False) if hwnd else monitor_rect_at_cursor(False)


def _monitor_info(mon, work):
    mi = MONITORINFO()
    mi.cbSize = ctypes.sizeof(MONITORINFO)
    user32.GetMonitorInfoW(mon, ctypes.byref(mi))
    r = mi.rcWork if work else mi.rcMonitor
    return r.left, r.top, r.right - r.left, r.bottom - r.top


# ---------------------------------------------------------------- 가림막
class Overlay:
    """kind="window": 고른 창을 따라다니는 가림막(id = 대상 hwnd).
    kind="panel": 화면에 둔 가림판/영역(id = 음수 번호). locked 면 클릭이 통과하고 움직이지 않는다."""
    uids = itertools.count(1)

    def __init__(self, oid, label, kind="window", rect=None, locked=False):
        self.id = oid
        self.uid = next(self.uids)  # 뺐다가 되살려도 그대로인 번호. id 는 다른 가림막이 다시 쓸 수 있다(되돌리기용)
        self.kind = kind
        self.target = oid if kind == "window" else None
        self.who = None           # 다시 켰을 때 같은 창인지 알아볼 값(window_who)
        self.trace = None         # 닫혔다 다시 열려도 알아볼 자취(recall.Trace)
        self.closed = False       # 닫혀서 목록에만 남은 창인가(그동안 target 과 hwnd 가 없다)
        self.since = None         # 〃 닫힌 때(monotonic). 그 뒤에 뜬 창만 그 창일 수 있다(None = 언제 떴든)
        self.auto = None          # '항상 가릴' 목록 때문에 저절로 가렸으면 그 까닭 [설정 키, 값](그것을 목록에서 빼면 함께 푼다)
        self.label = label
        self.first_label = label  # 처음 이름(사용자가 바꾼 이름인지 알아보려고)
        self.rect = rect
        self.locked = locked
        self.enabled = True
        self.hwnd = None
        self.hook = None
        self.last = None
        self.parked = None        # 대상 창이 최소화되어 있는 동안의 자리
        self.home = None          # 마지막으로 덮은 (자리, 그때의 창 테두리)
        self.home_t = 0.0         # 복원하는 창의 자리를 미리 덮은 때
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
        self.bar_ok = True        # 작업 표시줄에서 제목과 미리보기를 숨길 수 있는가
        self.title_bad = False    # 제목을 못 바꾸게 하는 창인가
        self.admin = None         # 관리자 권한으로 실행한 프로그램이라 우리가 읽을 수 없는 창인가(None = 아직 안 봄)
        self.style = None         # 이 가림막만의 모양(없으면 전체 설정을 따름)
        self.special = None       # "notify" = 알림 자리(설정으로 켜고 끔, 저장하지 않음)
        self.open = False         # 아래 모습을 나에게만 보여 주는 중인가(공유 화면에서는 계속 가려져 있다): 잠깐 보기, '공유 화면만'
        self.peek = None          # 그것을 보여 주는 창(Peek)
        self.lens = None          # 마우스 주변을 나에게만 보여 주는 창(Lens)
        self.mirror = None        # 미리보기가 보일 수 있는 동안 peek 을 대신하는 창(Mirror)
        self.rest = 0.0           # 이 시각(monotonic) 전에는 다시 그리지 않음(나에게 안 보이는 동안 쉬엄쉬엄)
        self.full_monitor = False  # 모니터 전체를 덮는 가림([가림 풀기] 버튼이 붙음)
        self.monitor_dev = None    # full_monitor 가 덮는 화면 장치(해상도·배치가 바뀌면 따라간다)
        self.monitor_id = ""       # 그 모니터의 고유 이름(monitor_ids)
        self.stand = None          # 프리셋이 넣은 닫힌 창: 대신 가린 창의 번호(없으면 0)
        self.old = None            # 닫힌 창: 열려 있을 때의 번호
        self.place = rect          # 영역이 있어야 할 자리. 모니터를 뽑으면 Windows 가 창을 다른 모니터로 옮기기도 한다
        self.away = False          # 그 모니터(영역은 그 자리)가 지금 연결되어 있지 않은가
        self.stray = False         # 그런데 그 자리에 다른 모니터가 들어와 있는가(엉뚱한 화면을 가리지 않게 숨긴다)
        self.parent = None         # 가린 창이 띄운 대화상자를 가리는 것이면 그 창의 id(목록에는 안 보인다)
        self.alpha = 1.0          # 서서히 전환용 현재 불투명 비율(0~1)
        self.fading_out = False
        self.faded = 0.0          # 마지막으로 옅게 한 때
        self.thin = False         # 올려 둔 그림이 옅어진 것인가
        self.orig_title = None    # 제목 바꾸기 전 원래 제목
        self.click = None         # 창 가림막의 클릭 통과(None = 설정의 기본값을 따름)
        self.blank = False        # '창 숨기기': 대상 창이 투명하니 가림막도 아무것도 그리지 않는다
        self.leave_t = 0.0        # 숨기면서 포커스를 넘긴 뒤 제대로 넘어갔는지 볼 때까지
        self.veil_bad = False     # 숨길 수 없는 창(흐림으로 가린다)
        self.in_use = None        # 쓰는 동안에는 보이기(None = 설정의 '사용 중에는 보기'를 따름)
        self.spot = None          # 마우스 주변만 보기(None = 설정을 따름)
        self.boss = True          # 보스 키로 창을 숨길 때 함께 숨길 창인가
        self.hid = False          # 목록의 눈 단추로 숨겨 둔 창. 켜고 끈 것과 효과는 그대로다. 창이 닫히면 풀린다
        self.folded = 0           # 숨길 수 없어서 대신 최소화한 창: 되돌릴 때 쓸 ShowWindow 값
        self.own_title = None     # 이 창만의 '작업 표시줄 제목' {"mode": off/clear/custom, "text": 글, "icon": 아이콘}(없거나 mode 가 빈칸이면 설정을 따름)
        self.icon_bad = False     # 아이콘을 바꾸지 못하는 창인가
        self.adjust = False       # 위치·크기를 조절하는 중인 영역인가(그동안만 테두리와 막대가 보이고 끌 수 있다. 저장하지 않는다)
        self.adjust_from = None   # 조절을 시작할 때의 자리(되돌리기용)
        self.lab = None           # 시험용 영역: 지금 보여 주는 실험실 기능, 제목 줄에 적을 이름과 안내
        self.note = self.hint = ""
        self.gather = None        # 영역 아래의 모습을 모으는 창(Gather)
        self.under = None         # 〃 마지막으로 받은 (넓게 받은 자리, 그 가운데 화면 안, 그림, 그 바이트)
        self.dark = None          # 〃 어두운 화면으로 보고 있는가
        self.tint = None          # 〃 둘레에서 읽은 색, 읽은 때
        self.tint_t = 0.0
        self.frame = None         # 조절하는 동안의 테두리 창 [hwnd, Dib, 그린 모습, 자리]
        self.bar = None           # 그 위의 막대 창 [hwnd, Dib, 그린 모습, 자리, [완료]의 왼쪽 끝]
        self.masked_title = None  # 우리가 마지막으로 써 넣은 제목(앱이 스스로 바꿨는지 가리기 위함)
        self.title_saved = None   # 파일에 남긴 (원래 제목, 써 넣을 글)
        self.hook_pid = None      # 이 가림막이 쓰는 프로세스별 창 이벤트 훅의 pid
        self.decoy = None         # 마지막으로 올린 기본 위장 화면 (이름, QImage)
        self.shot = None          # 위장 화면으로 비춘 프로그램 창의 마지막 모습 (창, 그림, 달라졌는지 볼 키)
        self.corners = None       # 모서리를 맞춘 창과 그 모양 (hwnd, 둥근가)
        self.moving = ""          # 일부가 움직이는 위장 화면(decoys.MOVING)이 떠 있으면 그 이름표
        self.moving_frame = (True, False)     # 그 화면의 (제목 줄을 그리는가, 작업 표시줄이 있는가)
        self.gpu = None           # GPU로 그리는 중이면 gpu.GpuCover(이때 hwnd 는 GPU 창)
        self.gpu_pending = None   # GPU로 바꾸는 중: (GpuCover, 새 창, 시작 시각) — 첫 화면이 나오면 바꿈
        self.gpu_fail = None      # GPU로 못 그린 이유(restyle 전까지 다시 시도하지 않음)

    @property
    def region(self):
        """사용자가 그린 영역인가."""
        return self.kind == "panel" and not self.full_monitor and not self.special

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


class Gather:
    """영역 아래의 모습을 모으는, 화면에 나오지 않는 창. 거기 있는 창들의 실시간 그림을 겹쳐 두고 이 창 하나만 받는다:
    반투명하거나 눈에 안 보이는 창도 화면에서와 같게 겹치고, 다른 프로그램의 답을 기다리지 않는다."""

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.size = None
        self.sign = None          # 맨 위에 비추는 표시(SIGN)의 미리보기 핸들
        self.under_sign = None    # 그때의 wins(바뀌면 표시를 다시 맨 위에 놓는다)
        self.slot = 0             # 표시가 있는 칸(0, 1)
        self.wide = None          # 끄는 동안 넓게 받아 둔 것 (자리, 그림, 받은 때)
        self.used = 0.0           # 마지막으로 쓴 때
        self.wins = []            # Peek 과 같다
        self.thumbs = []


class Mirror:
    """Peek 대신 내용을 보여 주는 창. 작업 표시줄이나 Alt+Tab 의 미리보기에 아이콘만 나오게 해 둔 동안에는 같은 그림을 쓰는
    Peek 에도 아이콘이 나온다. gpu 면 wcgpu 가 그리고, 아니면 창 그림을 이따금 새로 올린다."""
    box = None                    # 가림막과 같은 자리·크기

    def __init__(self, hwnd, gpu):
        self.hwnd = hwnd
        self.gpu = gpu            # GpuCover
        self.dib = None
        self.t0 = time.monotonic()
        self.next = 0.0           # 그림을 새로 올릴 때
        self.shown = False
        self.on = False           # 화면에 나왔다: 미리보기를 아이콘으로 바꿔도 된다
        self.leaving = 0.0        # 미리보기를 되돌리기 시작한 때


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
        cfg["salt"] = cfg.get("salt") or secrets.token_hex(16)
        self.overlays = {}          # id -> Overlay
        self.closed = {}            # 고른 뒤에 닫힌 창 id(uid << 40: 창 번호와 겹치지 않는다) -> Overlay. 최근 것부터
        self._there = {}            # 보이는 창 -> 처음 본 때(monotonic)
        self._looked = {}           # 닫힌 창인지 본 창 -> 그때의 제목(_watch_new)
        self._tried = set()         # 프로그램만 같아도 되는지까지 본 창
        self._look_all = False      # 오래된 창까지 모두 다시 볼 것인가
        self._looked_t = 0.0        # 프리셋이 넣은 것 때문에 마지막으로 모두 본 때
        self._ready_t = 0.0
        self._trace_t = 0.0         # 자취가 바뀌었는데 아직 저장하지 않은 때
        self._by_hwnd = {}          # 가림막 hwnd -> Overlay
        self._handles = {}          # 영역을 조절하는 창(테두리·막대) hwnd -> Overlay
        self._drag = None           # 끄는 중: (Overlay, 잡은 곳, 누른 자리, 그때의 사각형, 배율)
        self._drag_last = (None, 0.0)   # 마지막으로 누른 (영역, 시각): 두 번 누른 것을 알아보려고
        self._drawing = 0           # 지금 그리는 도중인가(_marked)
        self._drag_rest = 0.0       # 이때(perf_counter)까지는 끌어도 그리지 않는다
        self._drag_slow = 0         # 이번에 끄는 동안 그리는 데 오래 걸린 횟수
        self.lock = threading.Lock()
        self.cmds = queue.Queue()
        self.tid = None
        self.msgwnd = None
        self.ready = threading.Event()
        self.on_change = None       # 목록·상태가 바뀌면 부름(엔진 스레드에서)
        self.on_hotkey = None       # 단축키로 전체를 켜고 껐을 때 on_hotkey(on)
        self.on_event = None        # on_event(name, data): "region_done"(bool) 등
        self._wndproc = WNDPROC(self._proc)
        self._evproc, self._ownproc = WINEVENTPROC(self._event), WINEVENTPROC(self._own_shown)
        self._fg_hook = None
        self._interval = None
        self._last_change = 0.0
        self._drawn = 0.0           # 마지막 그리기가 끝난 때와 그때 걸린 시간(초)
        self._draw_cost = 0.0
        self._thread = None
        self.hotkey_ok = None
        self.panic_hotkey_ok = None
        self.vanish_hotkey_ok = None
        self.next_list_hotkey_ok = None
        self.list_hotkeys = {}      # 목록마다의 단축키를 등록했는가 {목록 번호: 참/거짓}
        self.list_id = cfg.get("list_now", 1)       # 지금 이 엔진에 있는 목록
        self._switching = False     # 목록을 바꾸는 중(반만 바뀐 것을 저장하지 않게)
        self.window_hotkey_ok = None
        self._dismissed = set()
        self._previews = {}         # 미리보기와 애니메이션을 바꿔 둔 창 -> 무엇을 바꿨는가(_set_preview)
        self._previews_bad = set()  # 미리보기를 바꾸지 못한 창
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
        self._meet_seen = None      # 알림 자리: 방송·회의를 마지막으로 본 때
        self._share_on = set()      # 방송·회의가 시작돼서 우리가 켠 가림막(끝나면 이것만 끈다)
        self._was_before = set()    # 그때의 _was_on
        self._watch_quit = threading.Event()
        self._ready = False         # 저장해 둔 가림막을 다 되살렸는가
        self._born = time.monotonic()
        self.remote_on = False      # 원격 접속을 받는 중인가(원격 화면이 곧 '내 화면')
        self._was_on = set()        # 모두 끄기 직전에 켜져 있던 가림막
        self._busy = {}             # 응답이 없던 프로그램의 스레드 -> 다시 물어볼 시각
        self._titles_due = {}       # 바빠서 제목을 아직 되돌리지 못한 창 -> (원래 제목, 우리가 써 넣은 제목)
        self._pw_busy = False       # 방금 그림을 못 받은 까닭이 '바빠서'인가
        self._sign = None           # 모든 Gather 가 비추는 표시 창
        self._gather_miss, self._gather_rest = 0, 0.0      # _gather 가 잇따라 안 된 횟수, 이때까지는 해 보지 않는다
        self._name_hook = None      # 제목으로 자동 가리기를 쓰는 동안의 제목 바뀜 알림
        self._own_hook = None       # 우리 창을 캡처에서 빼는 동안, 우리 프로그램에 뜨는 창 알림
        self._shield = None         # 화면에서 고르는 동안의 클릭 막이
        self._shield_owner = None   # 그것을 부탁한 우리 창
        self._remote_proc = False   # 살펴보는 스레드가 남긴 결과: 원격 접속을 받을 때만 도는 프로그램이 있는가
        self.panic = False          # 보스 키로 가리는 중
        self._was_hid = set()       # 모두 끌 때 숨겨 두었던 것
        self.vanished = False       # 보스 키로 창을 숨긴 동안
        self._vanish_front = None   # 그때 쓰고 있던 창
        self._boss_front = None     # 보스 키를 누를 때 쓰고 있던 창
        self._muter = sound.Muter(MUTE_STATE)
        self._quiet = False         # 소리를 끄게 했는가(_sync_mute)
        self._faces = faces.Faces(FACE_STATE, disguise.icon_path, window_who, log)
        self._aside = aside.Aside(ASIDE_STATE, process_path, log)
        self._hidden_exes = frozenset()     # 창을 숨겨 둔 프로그램들(그 소리·트레이 아이콘·알림도 숨길 때만)
        self.mouse_ok = None        # 마우스 버튼을 단축키로 쓰고 있는가(쓰지 않으면 None)
        self._mouse_now = 0         # 지금 듣고 있는 마우스 버튼
        self._unlock = {}           # [가림 풀기] 버튼: {덮은 모니터의 자리: 버튼}
        self._unlock_out = []       # 서서히 사라지는 중인 [가림 풀기]
        self._boss_try = False      # 설정의 [실행]으로 띄운 보스 키 화면인가
        self._mouse = ((0, 0), 0.0, 0.0)    # 마우스의 자리, 마지막으로 움직인 때, 움직이기 시작한 때
        self.idle = False           # 자리 비움(입력 없음)이나 잠금 때문에 가리는 중
        self.away = ""              # 어떻게: solid(가리는 중인 것을 단색으로) / all(모두 켜기) / screen(화면 전체를 단색으로)
        self._away_on = set()       # 자리를 비워서 우리가 켠 가림막(돌아오면 이것만 끈다)
        self._away_share = False    # 자리를 비울 때 이미 방송·회의 중이었는가
        self._lock_hold = None      # 화면이 잠겨서 가려 두는 중: 잠금을 푼 시각(아직 잠겨 있으면 -1)
        self.revealing = False      # '누르는 동안 보기' 키를 누르고 있음
        self._typed_t = 0.0         # 마지막으로 글자를 친 시각
        self._front = (0, False)    # (맨 앞 프로그램의 pid, 우리에게 눌린 키가 안 보이는 관리자 권한 프로그램인가)
        self._hold = None           # 그동안만 단축키로 등록해 둔 '누르는 동안 보기' 키
        self._hold_until = 0.0      # 그 키를 이때까지는 누르고 있는 것으로 본다
        self._border = {}           # 가리는 곳 테두리 창 {가림막 id: (hwnd, Dib, 그림의 (너비, 높이, 배율))}
        self._notify_id = None      # 알림 자리 가림판 id
        self._toast = None          # Windows 알림이 뜨는 창
        self._toasts_off = False    # 그 창을 숨겨 두었는가
        self._in_tick = False
        self._draining = False
        self._drain_pending = False
        self._pid_hooks = {}           # pid -> [훅, 쓰는 가림막 수]
        self._auto_hook = None
        self._cloak_hook = None
        self._popups = {}           # 가린 창이 지금 띄운 메뉴·목록 창 -> 그 가린 창의 id
        self._last_auto = 0.0
        self._in_auto = False
        self._auto_due = False      # 창이 잇달아 떠서 미뤄 둔 자동 가리기 검사가 있다
        self._decoy_cache = None       # (exe, 시각, hwnd)
        self._decoys = decoys.Painter(lambda oid: self.post("decoy", oid), log)
        self._decoy_times = {}         # 위장 화면 이름표 -> (처음 뜬 때, 마지막으로 본 때, 처음 뜬 시각)
        self._moving = False           # 위장 화면의 움직이는 부분을 돌리는 타이머가 켜져 있는가
        self._dark = (-1e9, False)     # (확인한 때, Windows 앱 모드가 어두운가)
        self._pw_use = {}              # hwnd -> 마지막으로 쓴 시각
        self.gpu_available = False     # GPU로 그리기를 쓸 수 있는 PC인가(엔진 시작 때 확인)
        self._gpu_broken = False       # GPU 장치를 잃음: 이번 실행 동안 CPU로만
        self._peeking = False          # 나에게만 보여 주는 것이 하나라도 있는가
        self._guard = 0.0              # 이때까지는 작업 표시줄이나 Alt+Tab 의 미리보기가 보일 수 있다
        self._guarding = False
        self._guard_on = False         # 그것을 살피는 타이머가 켜져 있는가
        self._pass = 0.0               # 이번 sync_all 을 시작한 때
        self._made = -1.0              # Mirror 를 마지막으로 만든 _pass
        self._shell_views = set()      # 지금 떠 있는, 창들의 작은 그림이 나오는 Windows 의 창
        self._bars = ([], 0.0)         # 작업 표시줄들의 자리와 마지막으로 본 때
        self._bar_mouse = ((0, 0), 0.0)     # 작업 표시줄 근처에 있는 마우스의 자리와 거기로 온 때
        self._lifted = set()           # '공유 화면만'인 영역에 덮여 까맣게 보이지 않게 '항상 위'로 올려 둔 우리 창
        self._lift_t = 0.0
        self._leaving = []             # 목록에서는 빠졌고 서서히 사라지는 중인 가림막

    # ================================================= 다른 스레드에서 부르는 API
    def start(self):
        self.launch()
        self.ready.wait(5)

    def launch(self):
        """준비가 끝나기를 기다리지 않고 켠다(부른 쪽이 나중에 ready 를 기다린다)."""
        self._thread = threading.Thread(target=self.run, name="wincover-engine", daemon=True)
        self._thread.start()

    def post(self, *cmd):
        """명령: add(hwnd,label) toggle(id) enable(id,bool) all(bool)
        remove(id) = 사용자가 뺐다(저절로 다시 가리지 않는다)
        restore(대상) = 저장해 둔 것을 그 모습대로 되살린다  set_up(id, 값들) = 있는 것에서 그 값들만 바꾼다
        swap(대상들, regions=False) = 목록(regions 면 그 가운데 영역)을 통째로 바꾼다
        note(기록, "before"|"after") = 되돌리기 기록에 지금의 목록을 적는다  undo(기록) = 그 사이에 바뀐 것만 되돌린다
        restyle() redraw() hotkey() highlight(hwnd|None)
        add_panel(rect, locked=설정값, label=None, style=None, enabled=True)
        add_monitor(번호)
        lab_panel(기능, 제목, 실험실 창의 자리) = 실험실 기능을 보여 줄 시험용 영역(저장 안 함). 기능이 None 이면 없앤다
        select_region() lock(id,bool) style(id, dict|None) in_use(id, bool|None) spot(id, bool|None) own_title(id, dict|None)
        hide(id, bool) = 창 하나를 바로 숨긴다  boss(id, bool) = 보스 키로 함께 숨길 것인가  vanish() = 보스 키로 창을 숨기거나 되돌린다
        adjust(id,bool) = 영역의 위치·크기 조절  rect(id, 사각형)  add_sized(가로, 세로, 모니터 번호=None)
        ready() = 저장해 둔 가림막을 다 되살렸다(그 뒤부터 방송·회의를 살핀다)
        shield(bool, 부탁한 창) = 고르는 동안 화면 전체에 클릭 막이(투명, 캡처엔 안 찍힘) quit()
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
        """목록에 보일 것: [{id, kind, label, enabled, capture_ok, locked, rect, …}]. by_share = 방송·회의나 자리 비움 때문에 저절로 켜졌다"""
        with self.lock:
            return [self._row(o) for o in self._in_order() if o.parent is None and o.special not in ("away", "vanish")]

    def _in_order(self):
        """목록에 보이는 차례: 가린 순서대로, 닫힌 창은 맨 뒤(다시 열리면 제자리로 돌아간다)."""
        return sorted([*self.overlays.values(), *self.closed.values()], key=lambda o: (o.closed, o.uid))

    def _row(self, o):
        t = o.id
        return dict(id=t, uid=o.uid, kind=o.kind, label=o.label, enabled=o.enabled, by_share=t in self._share_on or t in self._away_on, was=t in self._was(),
                    capture_ok=o.capture_ok, locked=self._click_through(o), rect=o.place if o.region else o.rect,
                    style=o.style, spot=o.spot, boss=o.boss, hid=o.hid, adjust=o.adjust,
                    special=o.special, lab=o.lab, tint=o.tint,
                    full_monitor=o.full_monitor, monitor_id=o.monitor_id, monitor_dev=o.monitor_dev, away=o.away,
                    named=o.named, who=o.who, gpu=o.gpu is not None,
                    spot_ok=o.spot_ok, bar_ok=o.bar_ok, hide_ok=not o.veil_bad, admin=bool(o.admin), in_use=o.in_use, own_title=o.own_title, auto=o.auto,
                    closed=o.closed, trace=o.trace and o.trace.state(), stand=o.stand)

    def _was(self):
        """'모두 켜기'로 다시 켜질 것들(방송·회의가 끝난 뒤를 기준으로)."""
        return self._was_on - self._share_on | self._was_before if self.sharing else self._was_on

    def covers_state(self):
        """다시 켰을 때 이어서 가릴 것: {panels: 영역, windows: 창, monitors: 모니터 전체}. at = 목록에서의 차례.
        지난번 것을 아직 다 되살리지 못했으면 None(반만 된 목록을 저장하지 않게)."""
        if not self._ready or self._switching:
            return None
        out = {"list": self.list_id, "panels": [], "windows": [], "monitors": []}
        with self.lock:
            own = [o for o in self._in_order() if not o.special and o.parent is None]
        was, uids = self._was(), sorted(o.uid for o in own)
        for o in own:
            # 회의 때문에 켠 것은 꺼 둔 것으로 적는다(다시 켰을 때 아직 회의 중이면 다시 켜진다)
            r = dict(at=uids.index(o.uid), enabled=o.enabled and o.id not in self._share_on | self._away_on, was=o.id in was, style=o.style, spot=o.spot)
            if o.kind == "window":      # 제목은 개인 정보일 수 있으니 사용자가 붙인 이름만 적는다
                out["windows"].append(dict(r, id=o.target or 0, who=o.who, locked=self._click_through(o), in_use=o.in_use, boss=None if o.boss else False, hid=o.hid or None,
                                           own_title=o.own_title, named=o.named, label=o.label if o.named else None, auto=o.auto,
                                           closed=o.closed, trace=o.trace and o.trace.state(), stand=o.stand))
            elif o.full_monitor:
                out["monitors"].append(dict(r, rect=list(o.rect), named=o.named, label=o.label,
                                            monitor_id=o.monitor_id, monitor_dev=o.monitor_dev))
            else:
                out["panels"].append(dict(r, rect=list(o.place), label=o.label, locked=o.locked))
        out["windows"] += [dict(id=h, who=window_who(h), out=True) for h in list(self._dismissed) if user32.IsWindow(h)]
        return out

    def any_on(self):
        """가리기가 켜져 있는가. 열린 것이 없으면 닫힌 창이 켜져 있는지로 본다."""
        with self.lock:
            return any(o.enabled or o.hid for o in [o for o in self.overlays.values() if not o.special] or self.closed.values())

    def title_of(self, hwnd):
        """창의 제목. '창 제목 숨기기'로 우리가 바꿔 둔 창이면 원래 제목."""
        o, now = self.overlays.get(int(hwnd)), window_text(hwnd)
        orig, mask = self._titles_due.get(int(hwnd), (None, ""))
        if o is not None and o.orig_title is not None:
            orig, mask = o.orig_title, o.masked_title
        if orig is not None and now.strip() in ("", (mask or "").strip()):
            return orig
        return now

    def cover_rect(self, hwnd, frame=None):
        """창 가림막이 덮을 영역. 제목 줄 포함이 꺼져 있으면 제목 줄 아래만."""
        x, y, w, h = frame or frame_rect(hwnd)
        if not self.cfg.get("cover_titlebar", True):
            c = caption_height(hwnd, (x, y, w, h))
            y, h = y + c, h - c
        return x, y, w, h

    def _sync_corners(self, o, hw=None):
        """윈도우 11에서 창의 둥근 모서리에 맞춘다. 네모나야 하는 때(제목 줄은 안 덮거나, 최대화·화면 나누기)에는 네모로."""
        if not decoys.NEW_WINDOWS or o.kind != "window":
            return
        t = o.target
        on = bool(self.cfg.get("cover_titlebar", True) and not user32.IsZoomed(t) and not user32.IsWindowArranged(t)
                  and user32.GetWindowLongPtrW(t, GWL_STYLE) & (WS_CAPTION | WS_THICKFRAME))
        if hw is None and o.corners == (o.hwnd, on):
            return
        h = hw or o.hwnd
        if hw is None:
            o.corners = (h, on)
        for attr, v in ((33, 2 if on else 1), (34, 0xFFFFFFFE)):    # 모서리 모양, 테두리 없음
            dwmapi.DwmSetWindowAttribute(h, attr, ctypes.byref(wt.DWORD(v)), 4)

    @property
    def window_mode(self):
        """가림막이 캡처에 찍힐 수 있는가. 그러면 화면이 아니라 대상 창을 직접 받아 그린다(흐린 것을 또 흐리지 않게)."""
        return bool(self.cfg.get("capture_blur", True) or self.cfg.get("capture_only_all", False)) or self.remote_now()

    def _only_shared(self, o):
        """'공유 화면만': 내 화면에는 늘 그대로 보이게 둘 가림막인가. 보스 키와 자리 비움은 내 화면을 가리려고 쓰는 것이라 빼고,
        시험용 영역은 효과를 보려는 것이라 뺀다."""
        return bool(self.cfg.get("capture_only_all", False)) and not self.idle and o.special not in ("panic", "lab")

    def remote_now(self):
        """원격으로 이 화면을 보는 중인가(알아낸 것 + 설정에서 직접 켠 것).
        원격 화면은 캡처라서, 캡처에서 뺀 것은 거기서 안 보인다."""
        return bool(self.remote_on or self.cfg.get("remote_view", False))

    def _in_capture(self, o):
        """이 가림막이 캡처에도 찍혀야 하는가."""
        if self.cfg.get("capture_blur", True) or self.cfg.get("capture_only_all", False):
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
        self._restore_leftover_titles()
        self._stage("faces", self._faces.restore_leftover)
        self._restore_leftover_previews()
        self._stage("toasts", self._restore_leftover_toasts)
        self._stage("veils", self._restore_leftover_veils)
        try:
            os.remove(os.path.join(DATA_DIR, "capture_hidden.json"))    # 예전 판이 쓰던 파일
        except OSError:
            pass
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
        if self._quiet:
            self._muter.set(False).join(2)
        self._listen_mouse(0)
        if self.vanished:
            self._set_vanish(False)
        self._shutdown_restore()
        for t in list(self.overlays):
            self._remove(t, notify=False, final=True)
        self._leave_step(now=True)
        if self.gpu_available:
            gpu_mod.shutdown()
        self._aside.close()
        if self._fg_hook:
            user32.UnhookWinEvent(self._fg_hook)
        if self._auto_hook:
            user32.UnhookWinEvent(self._auto_hook)
        for hk in (self._name_hook, self._cloak_hook, self._own_hook):
            if hk:
                user32.UnhookWinEvent(hk)
        for hk, _n in list(self._pid_hooks.values()):
            user32.UnhookWinEvent(hk)
        self._pid_hooks.clear()
        for hid in (1, 2, 3, 4, 5, 6, *(LIST_HK + i for i in self.list_hotkeys)):
            user32.UnregisterHotKey(self.msgwnd, hid)
        self._highlight(None)
        self._end_select(False, notify=False)
        self._set_shield(False, final=True)
        for b in [*self._unlock.values(), *self._unlock_out]:
            user32.DestroyWindow(b.hwnd)
            b.dib.free()
        self._unlock, self._unlock_out = {}, []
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
                for name, fn in (("windows", self._note_windows), ("auto", self._scan_auto_apps), ("share", self._scan_share_apps),
                                 ("remote", self._scan_remote), ("own", self._sync_own_hook),
                                 ("notify", self._sync_notify_corner),
                                 ("monitors", self._sync_monitor_covers),
                                 ("titles", self._sync_titles), ("gc", self._gc_cache),
                                 ("dialogs", self._scan_dialogs), ("names", self._sync_name_hook)):
                    self._stage(name, fn)
            if self._auto_due and time.monotonic() - self._last_auto >= 0.1:
                self._stage("auto", self._auto_soon)
            self._stage("reopen", self._watch_new)
            self._stage("idle", self._check_idle)
            self._stage("reveal", self._poll_reveal)
            self._stage("drag", self._drag_step)
            panel_open = any(o.open and o.kind == "panel" for o in self.overlays.values())
            if panel_open and self.cfg.get("capture_only_all", False):
                panel_open = _dragging()        # 늘 열려 있으니, 창을 끄는 동안에만
            if self._stage("fading", self._fading) or panel_open:   # 연 영역 아래의 창이 움직이면 바로 따라간다
                self._kick()
            if self._shield_owner and user32.IsHungAppWindow(self._shield_owner):
                self._stage("shield", lambda: self._set_shield(False, final=True))   # 우리 화면이 멈추면 클릭 막이도 푼다
            if getattr(self, "_shield_closing", False):
                self._stage("shield", lambda: self._set_shield(False))
            if self._hl_target:
                self._stage("highlight", lambda: self._highlight(self._hl_target))
            self._stage("sync", self.sync_all)
            self._stage("previews", self._sync_previews)
            self._stage("guard", self._set_guard)
            self._stage("unlock", self._sync_unlock)
            self._stage("border", self._sync_border)
            self._stage("moving", self._sync_moving)
            self._stage("mute", self._sync_mute)
            self._stage("aside", self._sync_aside)
            t1 = time.perf_counter()
            base = (t1 - t0) * 1000
            # 한 번 그리는 데 오래 걸리면 그만큼 쉬었다 그려 CPU를 다 쓰지 않게 한다. 자리와 순서는 그와 상관없이
            # 늘 제때 맞춘다(그리기를 기다리느라 가림막이 늦게 따라오면 그 사이 내용이 보인다).
            if t1 >= self._draw_due():
                if self._stage("render", self.render_all):
                    self._last_change = time.monotonic()
                self._drawn = time.perf_counter()
                self._draw_cost = self._drawn - t1
            smooth = self._buttons_fading()
            if smooth or self._active():
                smooth = smooth or panel_open or any(o.gpu is not None and o.gpu.params.nspots for o in self.overlays.values())
                wait = max(SPOT_MS if smooth else FAST_MS, int(base * 1.6))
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

    def _kick(self, ms=FAST_MS):
        self._last_change = time.monotonic()
        self._set_interval(min(ms, self._interval or ms))

    # ------------------------------------------------- 단축키
    def _register_hotkey(self):
        """1 = 전체 켜기/끄기, 2 = 급할 때 모니터 전체 가리기, 3 = 현재 창 가리기, 5 = 급할 때 창 숨기기, 6 = 다음 목록, LIST_HK 부터 = 목록마다. 결과는 ..._ok."""
        for hid, key, attr in ((1, "hotkey", "hotkey_ok"), (2, "panic_hotkey", "panic_hotkey_ok"),
                               (3, "window_hotkey", "window_hotkey_ok"), (5, "vanish_hotkey", "vanish_hotkey_ok"), (6, "next_list_hotkey", "next_list_hotkey_ok")):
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
        self._listen_mouse({"back": 1, "forward": 2}.get(self.cfg.get("mouse_button"), 0))
        for i in self.list_hotkeys:
            user32.UnregisterHotKey(self.msgwnd, LIST_HK + i)
        self.list_hotkeys = {}
        for p in self.cfg.get("lists", ()):
            spec = parse_hotkey(p.get("hotkey", ""))
            if spec:
                self.list_hotkeys[p["id"]] = bool(user32.RegisterHotKey(self.msgwnd, LIST_HK + p["id"], spec[0] | MOD_NOREPEAT, spec[1]))

    def _listen_mouse(self, no):
        if no != self._mouse_now:
            ok = gpu_mod.mouse_button(self.msgwnd, no)
            self._mouse_now, self.mouse_ok = no if ok else 0, ok if no else None
            if not ok:
                log("mouse button failed")

    def _press(self, key):
        """플로팅 버튼(float_do)이나 마우스 버튼(mouse_do)을 눌렀다. 정해 둔 보스 키의 단축키와 똑같이 움직인다."""
        if self.cfg.get(key) == "panic":
            self._set_panic(not self.panic)
        else:
            self._set_vanish(not self.vanished)

    # ---- 목록 바꾸기
    def _switch(self, rows, to):
        """목록을 rows 로 바꾼다(to = 그 목록의 번호). 새로 가릴 것을 먼저 가린 뒤에 나머지를 푼다. 쓰던 목록의 마지막 모습은 알림(list)으로 돌려준다."""
        old = self.covers_state()
        if old is None:                 # 지난번 것을 아직 다 되살리지 못했다
            self._fire("list", (None, to))
            return
        self._switching = True
        try:
            self._dismissed, self._was_hid = set(), set()
            self._swap(rows)
            self.list_id = to
            self._scan_auto_apps()
            self.sync_all()
        finally:
            self._switching = False
        self._fire("list", (old, to))

    def _set_all(self, on):
        """모두 끄기 / 켜기. 다시 켤 때는 끄기 직전에 켜져 있던 것만 켠다(일부러 꺼 둔 것은 꺼진 채로)."""
        here = [o for o in self.overlays.values() if not o.special]   # 보스 키·알림 자리는 각자 자기 설정으로
        own = here + list(self.closed.values())
        was = self._was_on & {o.id for o in own} if on else set()
        hid = self._was_hid & {o.id for o in here} if on else set()
        if not (was | hid) & {o.id for o in here or own}:       # 닫힌 창만 켜지면 켠 보람이 없다
            was = set()
        if not on and any(o.enabled for o in own):
            self._was_on = {o.id for o in own if o.enabled}
        if not on:
            self._was_hid = {o.id for o in here if o.hid}
        for o in own:
            o.enabled, o.hid = on and (not (was or hid) or o.id in was), o.id in hid
            o.last = None
        if on:
            self._was_on = self._was_hid = set()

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
            self._away_on.discard(h)
            o = self.overlays.get(h)
            if o is not None and o.enabled:
                o.enabled, o.last, state = False, None, "off"
            else:
                self._dismissed.discard(h)
                state = "on" if self._pick(h, window_label(h)) else None
            self.sync_all()
            self._stage("titles", self._sync_titles)
            self._kick()
        self._fire("window_hotkey", state)
        self._notify()

    # ------------------------------------------------- 앱 자동 적용
    def _auto_soon(self):
        """새 창이 뜨거나 앞 창이 바뀌면 바로 자동 가리기를 검사한다(1초 주기를 기다리지 않게). 초당 10번까지, 넘치면 잠깐 뒤에."""
        if not (self.cfg.get("auto_apps") or self.cfg.get("title_keywords")):
            return
        now = time.monotonic()
        if self._in_auto or now - self._last_auto < 0.1:
            self._auto_due = True
            self._kick()
            return
        self._auto_due = False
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

    def _rule_of(self, h):
        """이 창에 맞는 '항상 가릴' 프로그램이나 창 제목 [설정 키, 값]. 없으면 None."""
        apps, words = self.cfg.get("auto_apps", []), [k for k in self.cfg.get("title_keywords", []) if k]
        exe = process_name(window_pid(h)).lower() if apps else ""
        title = self.title_of(h).lower() if words else ""
        return next((["auto_apps", a] for a in apps if a and a.lower() == exe), None) \
            or next((["title_keywords", w] for w in words if w.lower() in title), None)

    def _ruled(self, h):
        """'항상 가릴' 프로그램이나 창 제목에 맞는 창인가."""
        return self._rule_of(h) is not None

    def _rule_gone(self, key, values):
        """'항상 가릴' 목록에서 뺐다: 그 때문에 가린 창도 뺀다. 다른 것에도 맞는 창은 그대로 둔다."""
        for o in [o for o in self.overlays.values() if o.auto and o.auto[0] == key and o.auto[1] in values]:
            o.auto = self._rule_of(o.id)
            if o.auto is None:
                self._remove(o.id, notify=False)
        for o in [o for o in self.closed.values() if o.auto and o.auto[0] == key and o.auto[1] in values]:
            self._forget(o.id)

    def _scan_auto_apps(self):
        if not any(self.cfg.get("auto_apps", []) + self.cfg.get("title_keywords", [])) or self._early():
            return
        added = False
        for h, label in list_windows():
            why = None if h in self.overlays or h in self._dismissed else self._rule_of(h)
            added |= bool(why) and self._add_ruled(h, label, why)
        if added:
            self._notify()

    def _add_ruled(self, h, label, why):
        """'항상 가릴' 창을 가린다. 닫히기 전에 사용자가 바꿔 둔 것이 있으면 그 모습대로."""
        o = self._closed_for(h)
        if o is not None:
            return self._take(o, h)
        if not self._add(h, label):
            return False
        self.overlays[h].auto = why
        return True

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
        words = [k for k in self.cfg.get("title_keywords", []) if k]
        if not words or hwnd in self._dismissed or self._early() or user32.GetAncestor(hwnd, GA_ROOT) != hwnd:
            return
        title = window_text(hwnd).lower()
        word = next((w for w in words if w.lower() in title), None)
        if word and is_pickable(hwnd) and self._add_ruled(hwnd, window_label(hwnd), ["title_keywords", word]):
            self.sync_all()
            self._kick()
            self._notify()

    # ------------------------------------------------- 닫힌 창
    # 고른 창이 닫히면 마지막 모습 그대로 목록에 남겨 두고, 그 창이 다시 열리면 이어서 가린다. 켜고 끈 것도 그대로다.
    # 알아보는 법은 recall 에 있다. 이미 열려 있던 다른 창은 제목이 같아도 그 창이 아니다.
    def _shut(self, h):
        """목록에 있던 창이 닫혔다."""
        o = self.overlays.get(h)
        if o is None:           # 띄운 창과 함께 닫힌 대화상자
            return
        t = self._row(o)
        self._remove(h, notify=False)
        if o.parent is None and not o.special and self.keeps(t):
            i = self._keep(t, time.monotonic())
            self.closed[i].old = h

    def keeps(self, t):
        """닫힌 뒤에도 목록에 남길 것인가(t = snapshot_ex 의 한 줄). '항상 가릴' 창은 다시 열면 또 가려지니, 사용자가 바꾼 것이 있을 때만."""
        known = bool((t.get("trace") or {}).get("marks"))
        if not known or not t.get("auto"):
            return known
        same = self._click_default()
        return bool(t["style"] or t["named"] or t["in_use"] is not None or t.get("spot") is not None or not t.get("boss", True) or t["own_title"] or t.get("locked", same) != same
                    or not (t["enabled"] and not t.get("by_share") or t.get("was")))

    def _keep(self, how, since=None):
        """닫힌 창을 how 의 모습으로 목록에 둔다."""
        o = Overlay(0, "" if how["named"] else how["label"] or "")
        o.uid = how.get("uid") or o.uid
        o.id, o.target, o.closed, o.since, o.who = o.uid << 40, None, True, since, how.get("who")
        o.trace, o.stand = recall.Trace(self.cfg["salt"], how["trace"]), how.get("stand")
        o.click = self._click_default()
        self._set_up(o, how)
        o.hid = False               # 다시 열었는데 안 보이면 고장 난 줄 안다
        rest = [c for c in self.closed.values() if c.id != o.id]
        with self.lock:
            self.closed = {c.id: c for c in [o, *rest][:CLOSED_MAX]}
        self._looked.clear()
        self._look_all |= since is None
        return o.id

    def _forget(self, i):
        with self.lock:
            self.closed.pop(i, None)
        self._was_on.discard(i)
        self._was_before.discard(i)

    def _closed_for(self, h, first=False, picked=False, covered=False):
        """창 h 는 닫힌 창 가운데 어느 것인가. first = 제목이 달라도, 그 프로그램을 새로 켜서 처음 뜬 창이면 된다.
        picked = 사용자가 골랐으니 언제 뜬 창이든 된다."""
        if not self.closed or h in self.overlays and not covered:
            return None
        exes = {os.path.basename(p).lower() for p in (app_path(h), process_path(window_pid(h)))}
        title, born = self.title_of(h), self._there.get(h, time.monotonic())
        found, sure = None, 0
        for o in sorted(self.closed.values(), key=lambda o: not o.enabled):        # 제목으로 가리지 못하면 켜 둔 것부터
            fits = o.trace.fits(exes, title) if picked or o.since is None or born >= o.since - ANEW else 0
            if fits > sure and (fits > recall.PROGRAM or first and self._is_first(h, exes, o, born)):
                found, sure = o, fits
        return found

    def _is_first(self, h, exes, o, born):
        """그 프로그램을 새로 켜서 뜬 창인가. 함께 뜬 창이 닫힌 창보다 많으면 어느 것인지 알 수 없으니 아니라고 본다."""
        if o.since and born < o.since or born <= self._ready_t and o.who and window_pid(h) == o.who[0]:     # 전부터 돌던 프로그램
            return False
        exe, rows = window_exe(h)[1], sum(c.trace.many and c.trace.exe in exes for c in self.closed.values())
        more = {w: t for w, t in self._there.items() if w != h and is_pickable(w) and window_exe(w)[1] == exe}
        return min(more.values(), default=born) >= born - TOGETHER and len(more.keys() - self.overlays.keys()) < rows

    def _take(self, o, h):
        """닫혔던 창 o 가 h 로 다시 열렸다: 그 모습 그대로 이어서 가린다."""
        how = self._row(o)
        self._forget(o.id)
        if self._add(h, how=how):
            return True
        self._keep(how, o.since)
        return False

    def _reopen(self, h, first=False):
        o = None if h in self._dismissed or self._early() or not is_pickable(h) else self._closed_for(h, first)
        return o is not None and self._take(o, h)

    def _retarget(self, o, h):
        """항목 o 를 창 h 로 옮긴다. 이름·설정·켜짐은 그대로다. h 가 이미 목록에 있으면 그 항목은 이 항목이 된다."""
        if o.kind != "window" or o.special or o.parent is not None or h == o.id or not is_pickable(h):
            return False
        row = self._row(o)
        how = dict(row, trace=None, stand=None, auto=None, hid=False)
        if o.closed:
            self._forget(o.id)
        else:
            self._dismissed.add(o.id)
            self._remove(o.id, notify=False)
        self._dismissed.discard(h)
        if self._add(h, how=how):
            return True
        self._restore(row)
        return False

    def _late(self, h):
        """'항상 가릴' 목록 때문에 먼저 가린 창이, 제목이 정해지고 보니 닫힌 창이었으면 그 모습으로 바꾼다."""
        o = self.overlays[h]
        if not o.auto or self.keeps(self._row(o)):
            return False
        c = self._closed_for(h, covered=True)
        if c is None:
            return False
        how = self._row(c)
        self._forget(c.id)
        self._set_up(o, how)
        o.trace = recall.Trace(self.cfg["salt"], how["trace"], o.trace.path)
        o.trace.see(self.title_of(h))
        return True

    def _pick(self, h, label):
        """사용자가 고른 창을 가린다. 닫힌 채 목록에 남아 있던 창이면 그것을 잇는다."""
        self._dismissed.discard(h)
        if h in self.overlays:
            return self._add(h, label)
        o = self._closed_for(h, picked=True)
        if o is not None and self._take(o, h):
            self._set_up(self.overlays[h], {"enabled": True})
            return True
        if not self._add(h, label):
            return False
        for o in list(self.closed.values()):    # 제목으로 알아볼 수 없던 브라우저 창을 다시 골랐으면, 닫힌 채 남아 있던 것과 바꾼다
            new = self.overlays[h].trace
            if (new.exe in recall.BROWSERS or len(new.marks) >= recall.MANY) and (o.trace.exe, o.trace.tail) == (new.exe, new.tail) and not (
                    o.style or o.named or o.own_title or o.in_use is not None or o.spot is not None or not o.boss):
                self._forget(o.id)
                break
        return True

    def _note_windows(self):
        """보이는 창마다 언제부터 있었는지 적고, 가린 창의 자취를 새로 적는다."""
        now, there = time.monotonic(), {}

        def cb(hwnd, _):
            if user32.IsWindowVisible(hwnd):
                there[int(hwnd)] = self._there.get(int(hwnd), now)
            return True
        user32.EnumWindows(WNDENUMPROC(cb), 0)
        self._there = there
        self._dismissed = {h for h in self._dismissed if user32.IsWindow(h)}
        self._looked = {h: v for h, v in self._looked.items() if h in there}
        self._tried &= there.keys()
        same = []
        for o in self.overlays.values():
            title = self.title_of(o.target) if o.trace is not None else ""
            if title and o.trace.see(title):
                self._trace_t = self._trace_t or now
                same += [c.id for c in self.closed.values() if c.stand == o.id and c.trace.fits({o.trace.exe}, title) > recall.PROGRAM]
        for i in same:              # 프리셋에서 대신 가린 창이 알고 보니 그 창이다
            self._forget(i)
        if same:
            self._notify()
        if self._trace_t and now - self._trace_t > 20:      # 갑자기 꺼져도 알아볼 수 있게 가끔 저장한다
            self._trace_t = 0.0
            self._notify()

    def _watch_new(self):
        """새로 뜬 창 가운데 닫혔던 창이 있는지 본다."""
        if not self.closed or self._early():
            return
        now, everything, self._look_all = time.monotonic(), self._look_all, False
        if now - self._looked_t > 1.0:          # 프리셋이 넣은 것은, 열려 있던 창의 제목이 그렇게 바뀌어도 그 창으로 본다
            self._looked_t = now
            everything |= any(c.stand is not None for c in self.closed.values())
        again = False
        for h, born in list(self._there.items()):
            fresh = now - born < FRESH
            if not fresh and not everything or window_pid(h) == MY_PID and not INCLUDE_OWN:
                continue
            look = window_text(h), user32.FindWindowExW(h, None, "Windows.UI.Core.CoreWindow", None)
            first = fresh and now - born > FIRST_WAIT and h not in self._tried
            if (first or self._looked.get(h) != look) and is_pickable(h):
                self._looked[h] = look
                if first:
                    self._tried.add(h)
                again |= self._late(h) if h in self.overlays else self._reopen(h, first)
        if again:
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
        o.in_use = p.in_use
        now = (p.enabled, p.style, p.click, p.spot)
        if now != (o.enabled, o.style, o.click, o.spot):
            o.enabled, o.style, o.click, o.spot = now
            o.last = o.prev_key = None
            self._style(o)
        return True

    def _fire(self, name, data):
        if self.on_event:
            try:
                self.on_event(name, data)
            except Exception:
                log("on_event error\n" + traceback.format_exc())

    def _shutdown_restore(self):
        """끝낼 때: 바꾼 제목과 미리보기를 모두 되돌린다."""
        for o in list(self.overlays.values()):
            try:
                self._restore_title(o)
            except Exception:
                log("restore title error\n" + traceback.format_exc())
        self._titles_due = {h: v for h, v in self._titles_due.items() if window_pid(h) != MY_PID}   # 우리 창은 어차피 사라진다
        t0 = time.monotonic()
        while self._titles_due and time.monotonic() - t0 < 1.5:     # 그래도 안 되면 파일에 남아, 다음에 켤 때 되돌린다
            time.sleep(0.1)
            self._busy.clear()
            self._put_back_titles()
        self._stage("faces", self._faces.close)
        for hw in list(self._previews):
            self._set_preview(hw, None)
        self._stage("toasts", lambda: self._sync_toasts(False))

    # ------------------------------------------------- 보스 키
    take_focus = True               # 보스 키 화면이 키보드 입력을 받는가(시험할 때는 끈다)

    def _boss_styles(self):
        """{화면 장치 이름: 거기에 띄울 모양}. 가리지 않기로 한 모니터는 뺀다(남는 것이 없으면 모두 가린다)."""
        pick, devs = self.cfg.get("boss_monitors") or {}, monitor_devices()
        ids = monitor_ids() if pick else {}
        main = dict(BOSS_PLAIN, **(self.cfg.get("boss_style") or {}))
        out = {}
        for d in devs:
            what = next((pick[i] for i in ids.get(d, []) + [d] if i in pick), "")
            if what != "off":
                out[d] = dict(BOSS_PLAIN, cover_mode="solid", color="#000000") if what == "black" else \
                    dict(BOSS_PLAIN, **what) if what else main
        return out or dict.fromkeys(devs, main)

    def _add_panic_covers(self):
        have = {o.monitor_dev for o in self.overlays.values() if o.special == "panic"}
        styles = self._boss_styles()
        for no, r, _ in list_monitors():
            dev = monitor_device_at(r)
            if dev in have or dev not in styles:
                continue
            oid = self._add_panel(r, bool(self.cfg.get("boss_click", False)), f"전체 가림 {no}")
            if oid:
                o = self.overlays[oid]
                o.special, o.full_monitor, o.monitor_dev, o.style = "panic", True, dev, styles[dev]

    def _boss_button(self):
        """보스 키 화면에 [가림 풀기]가 나오는가. 단축키로 풀 수 없을 때는 꺼 두었어도 나온다."""
        return self._boss_try or bool(self.cfg.get("boss_button", True)) or not self.panic_hotkey_ok

    def _set_panic(self, on, trying=False):
        """trying = 설정에서 해 보는 것(늘 [가림 풀기]가 나온다)."""
        if on == self.panic:
            return
        self.panic, self._boss_try = on, trying
        self._mouse = (self._mouse[0],) + (time.monotonic(),) * 2      # 누르기 전에 움직이던 것은 치지 않는다
        if on:
            self._boss_front = user32.GetForegroundWindow()
            self._add_panic_covers()
        covers = [o for o in self.overlays.values() if o.special == "panic"]
        if on:
            self.sync_all()
            if covers and self.take_focus and not self.cfg.get("boss_click", False):    # 누르는 키가 가린 창으로 가지 않게
                user32.SetForegroundWindow(covers[0].hwnd)
        else:
            if user32.GetForegroundWindow() in [o.hwnd for o in covers] and user32.IsWindow(self._boss_front):
                user32.SetForegroundWindow(self._boss_front)
            for o in covers:
                self._remove(o.id, notify=False)
            self.sync_all()
        self._stage("toasts", self._sync_toasts)
        self._sync_mute()
        log("panic " + ("on" if on else "off"))
        self._fire("panic", on)
        self._notify()

    def _sync_mute(self):
        """소리를 끄거나 도로 켠다: 보스 키를 쓰는 동안(boss_mute, vanish_mute), 가린 것이 있는 동안(cover_mute. 통화가 안 들리게 되는 방송·회의 중은
        빼고). 나에게 열려 있는 것은 치지 않는다."""
        want = bool(self.panic and self.cfg.get("boss_mute", True) or self.vanished and self.cfg.get("vanish_mute", True) or self.cfg.get("cover_mute", False) and not self.sharing and any(
            self._on(o) and not o.open and not o.special and not o.away for o in self.overlays.values()))
        if want != self._quiet:
            self._quiet = want
            self._muter.set(want)

    # ---- 숨긴 창의 프로그램이 남기는 소리, 트레이 아이콘, 알림
    def _sync_aside(self):
        mute, tray, notify = (bool(self.cfg.get(k, False)) for k in ("hide_mute", "hide_tray", "hide_notify"))
        now = frozenset()
        if mute or tray or notify:
            now = frozenset(o.trace.path.lower() for o in self.overlays.values() if o.kind == "window" and o.trace and not o.open
                            and (self._gone(o) or o.enabled and self._st(o)["cover_mode"] == "hide")
                            and window_pid(o.target) != MY_PID and o.trace.exe not in SHARED_EXES)
        new, self._hidden_exes = now != self._hidden_exes, now
        self._aside.want(now if mute else (), now if tray else ())
        if new:
            self._sync_toasts()

    def _hide_popup(self, h):
        """창을 숨긴 프로그램이 스스로 띄운 알림 창이면 감춘다. 감췄으면 True. 메뉴와 대화상자는 알림이 아니다."""
        if not (self._hidden_exes and self.cfg.get("hide_notify", False)) or h in self.overlays:
            return False
        ex = user32.GetWindowLongPtrW(h, GWL_EXSTYLE)
        if not (ex & WS_EX_TOPMOST and ex & (WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)) or class_name(h) in ("#32768", "tooltips_class32") \
                or process_path(window_pid(h)).lower() not in self._hidden_exes:
            return False
        x, y, w, hh = window_rect(h)
        mx, my, mw, mh = next((r for _n, r, _p in list_monitors() if _intersect(r, (x + w // 2, y + hh // 2, 1, 1))), (x, y, 0, 0))
        if mw and (w > 0.5 * mw or hh > 0.5 * mh):
            return False
        fg = user32.GetForegroundWindow()
        if fg and process_path(window_pid(fg)).lower() == process_path(window_pid(h)).lower() and (x + w // 2 < mx + 0.6 * mw or y + hh // 2 < my + 0.6 * mh):
            return False                    # 쓰고 있는 다른 창이 띄운 목록이나 말풍선
        user32.ShowWindowAsync(h, 0)
        return True

    def _reopened(self):
        """창가리기를 또 켰다. [가림 풀기]가 없는 보스 키 화면이 떠 있으면, 단축키를 잊은 것으로 보고 걷는다."""
        if self.panic and not self._boss_button():
            self._set_panic(False)

    # ---- 창 숨기기: 목록에 있는 창을 켜고 끈 것과 효과에 상관없이 숨긴다. 켜고 끈 값은 바꾸지 않으므로, 풀면 누르기 전으로 돌아간다
    def _gone(self, o):
        """효과와 상관없이 숨겨 둔 창인가: 보스 키("boss"), 목록의 눈 단추("hid"). 대화상자는 띄운 창을 따른다."""
        p = self.overlays.get(o.parent) if o.parent else o
        if o.kind != "window" or p is None:
            return ""
        return "boss" if self.vanished and (p.special == "vanish" or not p.special and p.boss) else "hid" if p.hid else ""

    def _on(self, o):
        return bool(o.enabled or self._gone(o))

    def _set_vanish(self, on, trying=False):
        """trying = 설정에서 해 보는 것(우리 창은 그대로 둔다)."""
        if on == self.vanished:
            return
        fg = user32.GetForegroundWindow()
        if on:
            now = next((int(w) for w in (fg and user32.GetAncestor(fg, GA_ROOTOWNER), fg) if w and is_pickable(w)), None)
            if (self.cfg.get("vanish_active", False) and not trying and now and now not in self.overlays and window_pid(now) != MY_PID
                    and self._add(now)):
                self.overlays[now].special = "vanish"
            if not any(o.kind == "window" and (o.boss or o.special == "vanish") for o in self.overlays.values()):
                self._fire("vanish", (None, trying))        # 숨길 창이 없다
                return
            self._vanish_front = fg
        self.vanished = on
        self._scan_dialogs()
        if not on:
            for o in [o for o in self.overlays.values() if o.special == "vanish"]:
                self._remove(o.id, notify=False)
        self.sync_all()
        if on and self.take_focus and not trying:       # 누르는 키가 숨긴 창으로 가지 않게
            front = user32.GetForegroundWindow()
            if not front or window_pid(front) == MY_PID or window_alpha(front) <= 1 or user32.IsIconic(front):
                self._focus_next(None)
        elif not on and self.take_focus and self._vanish_front and user32.IsWindow(self._vanish_front) and window_pid(self._vanish_front) != MY_PID:
            user32.SetForegroundWindow(self._vanish_front)
        self._sync_mute()
        log("vanish " + ("on" if on else "off"))
        self._fire("vanish", (on, trying))
        self._notify()

    def _fold(self, o, on):
        """숨길 수 없는 창은 대신 최소화한다."""
        t = o.target
        if on and not o.folded and not user32.IsIconic(t) and user32.IsWindowVisible(t):
            o.folded = 3 if user32.IsZoomed(t) else 4       # SW_SHOWMAXIMIZED, SW_SHOWNOACTIVATE
            user32.ShowWindowAsync(t, 7)                    # SW_SHOWMINNOACTIVE
            veil.off_bar(t)
        elif not on and o.folded:
            veil.on_bar(t)
            if user32.IsIconic(t):
                user32.ShowWindowAsync(t, o.folded)
            o.folded = 0

    def _hides_pointer(self, o):
        """마우스 포인터가 보이면 어색한 보스 키 화면인가(업데이트 중, 꺼진 듯한 까만 화면). [가림 풀기]가 나와 있으면 보인다."""
        b, st = self._unlock.get(tuple(o.rect)), o.style or {}
        return (st.get("cover_mode") == "solid" or decoys.kind_of(st.get("decoy_image")) in decoys.NO_POINTER) \
            and not (b and user32.IsWindowVisible(b.hwnd))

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
        """[잠깐 보기]로 지금 열어 둘 가림막인가(누르는 동안·사용 중·입력 중). 자리를 비웠거나 잠갔다 푼 뒤에는
        열지 않는다. 사용 중·입력 중은 그 창이 띄운 대화상자도 함께 연다."""
        if self.idle or (o.special and o.special != "dialog"):
            return False
        if self.revealing:
            return True
        if o.kind != "window" or o.in_use is False or self._st(o)["cover_mode"] == "hide":    # 따로 끈 것이 설정보다 먼저고, 숨긴 창은 쓸 일이 없다
            return False
        typing = (self.cfg.get("reveal_typing", False) and time.monotonic() - self._typed_t
                  <= float(self.cfg.get("reveal_typing_sec", 1.2)))
        if not (typing or o.in_use or self.cfg.get("reveal_when_active", False)):
            return False
        fg = user32.GetForegroundWindow()
        return bool(fg) and (o.parent or o.target) in (fg, user32.GetAncestor(fg, GA_ROOTOWNER))

    # ------------------------------------------------- 나에게만 보여 주기
    # 가림막이 공유·녹화 화면에도 찍힐 때는, 잠깐 보려고 가림막을 걷으면 그 순간 공유 화면에도 내용이 나온다.
    # 그래서 가림막은 그대로 두고, 캡처에서 빠지는 창을 그 바로 위에 띄워 나만 보게 한다(규칙: 공유 화면은 가림을
    # 끌 때까지 계속 가려져 있다). '공유 화면만'은 늘 이렇게 열어 두는 것이다. 원격으로 쓰는 중이면 그 화면이 내 화면이므로
    # 잠깐 볼 때는 가림막 자체를 연다.
    def _private(self, o):
        """잠깐 보기로 연 것을 나에게만 보여 줘야 하는가."""
        return not (self.remote_now() or not self._in_capture(o) or self._hides_itself(o))

    @staticmethod
    def _hides_itself(o):
        """프로그램이 스스로 캡처를 막은 창인가. 가림막을 걷어도 공유 화면에 안 나오고, 실시간 그림으로는 까맣다."""
        return o.kind == "window" and bool(window_affinity(o.target))

    def _how(self, o):
        """이 가림막을 지금 어떻게 둘 것인가: "cover" = 가린다, "open" = 공유 화면에서는 가린 채 나에게만 보여 준다, "hide" = 걷는다."""
        gone = self._gone(o)
        revealed, only = gone != "boss" and self._revealed(o), not gone and self._only_shared(o)
        if not (revealed or only):
            return "cover"
        if self._hides_itself(o) or revealed and not self._private(o):
            return "hide"
        return "open"

    def _outlined(self, o):
        """'공유 화면만'인 영역인가: 내 화면에서는 보이지 않으니 어디인지 테두리로 알려 준다."""
        return o.kind == "panel" and not o.full_monitor and not o.special and self._only_shared(o)

    @staticmethod
    def _stay(hwnd):
        """작업 표시줄에서 다른 창을 크게 미리 보는 동안에도 자리를 지키게 한다(보통 창은 투명해진다)."""
        dwmapi.DwmSetWindowAttribute(hwnd, DWMWA_STAY, ctypes.byref(wt.BOOL(True)), 4)

    def _private_window(self, gpu=False):
        """캡처에서 빠지고 클릭이 통과하는 창. 캡처에서 뺄 수 없으면 만들지 않는다(안 열리는 편이 새는 것보다 낫다)."""
        h = user32.CreateWindowExW(
            WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TRANSPARENT
            | (WS_EX_NOREDIRECTIONBITMAP if gpu else 0), self.CLASS, "창가리기 잠깐 보기", WS_POPUP,
            0, 0, 10, 10, None, None, self.hinst, None)
        if h and not any(user32.SetWindowDisplayAffinity(h, a) for a in (WDA_EXCLUDEFROMCAPTURE, WDA_MONITOR)):
            user32.DestroyWindow(h)
            h = None
        if h:
            self._stay(h)
        return h

    @staticmethod
    def _views(o):
        """가림막 위에 겹쳐 둔 나에게만 보이는 창들(아래부터)."""
        return [v for v in (o.lens, o.peek, o.mirror) if v is not None]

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
        if rect and o.peek:
            o.peek.rect = tuple(rect)
        if insert is HWND_TOPMOST or chain and _topmost(insert.value):
            steps += self._keep_above(o)
        self._at_once(steps)

    def _keep_above(self, o):
        """가림막 o 를 맨 위로 올려도 그 위에 있어야 하는 우리 창들을 다시 올리는 단계: 화면 전체를 덮은 것(잠금, 보스 키), 그 위의 [가림 풀기],
        화면에서 고르는 동안의 막이."""
        over, sel = ("away", "panic")[1 if o.special == "away" else 2 if o.special == "panic" else 0:], self._sel or {}
        hs = [c.hwnd for s in over for c in self.overlays.values() if c.special == s and c.shown]
        hs += [b.hwnd for b in self._unlock.values() if user32.IsWindowVisible(b.hwnd)]
        hs += [h for h in (self._shield, sel.get("dim"), sel.get("box")) if h]
        return [(h, HWND_TOPMOST, (0, 0, 0, 0), KEEP_POS) for h in hs]

    @staticmethod
    def _at_once(steps):
        """[(창, 어느 창 아래에, 자리, flags)]를 한꺼번에 옮긴다(따로 옮기면 그 사이의 모습이 잠깐 보인다)."""
        if len(steps) > 1:
            d = user32.BeginDeferWindowPos(len(steps))
            for hw, after, r, f in steps:
                d = user32.DeferWindowPos(d, hw, after, *r, f) if d else None
            if d and user32.EndDeferWindowPos(d):
                return
        for hw, after, r, f in steps:
            user32.SetWindowPos(hw, after, *r, f)

    # '공유 화면만'이면 내 화면은 가리기 전과 똑같아야 한다. 쓰는 중인 창의 가림막을 맨 위로 올리면 그 위에 떠 있던 '항상 위' 창
    # (회의 조작 막대, 작은 동영상 창, 한글 후보 창 등)이 밑에 깔리므로, '항상 위' 창들의 맨 아래에 둔다: 보통 창이 스스로 앞으로
    # 나와도 그 위로 올라오지 못한다. 대상이 '항상 위' 창이면 바로 그 위에 둔다.
    def _low_base(self, o, key):
        """가림막이 이 창보다는 위에 있어야 한다."""
        p = self.overlays.get(o.parent) if o.parent else None
        if key == "low" and p is not None and p.shown and _topmost(p.hwnd):
            return self._top_of(p)      # 가린 창의 가림막에 대화상자의 것이 깔리지 않게
        return o.target

    def _low_ok(self, o, key):
        """가림막이 이미 그 자리에 있는가."""
        if not _topmost(o.hwnd):
            return False
        w = user32.GetWindow(self._low_base(o, key), GW_HWNDPREV)
        while w and w != o.hwnd:
            if _topmost(w) and user32.IsWindowVisible(w) and not is_cloaked(w) and not _own_helper(w):
                return False            # 이 창이 밑에 깔렸다
            w = user32.GetWindow(w, GW_HWNDPREV)
        return w == o.hwnd

    def _low_ref(self, o, key):
        """어느 창 바로 아래에 넣으면 그 자리인가."""
        mine = {o.hwnd, *(v.hwnd for v in self._views(o))}
        w = user32.GetWindow(self._low_base(o, key), GW_HWNDPREV)
        while w:
            if w not in mine and _topmost(w) and self._usable(w):
                return wt.HWND(w)
            w = user32.GetWindow(w, GW_HWNDPREV)
        return HWND_TOPMOST

    def _place_low(self, o, ref, rect=None, flags=SWP_NOACTIVATE | SWP_NOOWNERZORDER):
        """'항상 위' 창 ref 바로 아래에 '항상 위'로 둔다."""
        if ref is not HWND_TOPMOST and not all(_topmost(h) for h in (o.hwnd, *(v.hwnd for v in self._views(o)))):
            self._place(o, HWND_TOPMOST)        # 보통 창을 '항상 위' 창 아래에 넣으면 보통 창으로 남는다
        self._place(o, ref, rect, flags)

    def _panel_ref(self, o):
        """'공유 화면만'인 영역·모니터를 어느 창 아래에 둘 것인가: 보통은 맨 위. 공유 화면에 안 나오는 '항상 위' 창(회의 조작 막대 등)은
        덮으면 나에게 까맣게 보이고, 덮지 않아도 새지 않으니 그 아래에 둔다. 우리 창이 그런 창이면 올려서 그렇게 만든다."""
        wins = self._over_region(o.rect)
        own = [i for i, w in enumerate(wins) if w[1]]
        now = time.monotonic()
        if own and not self.panic and now - self._lift_t > 0.9 and not all(hidden and top for _w, _o, hidden, top in wins[:own[-1] + 1]):
            for i in reversed(own):             # 아래 것부터 올려 저희끼리의 순서는 그대로
                if not wins[i][3]:
                    self._lifted.add(wins[i][0])
                user32.SetWindowPos(wins[i][0], HWND_TOPMOST, 0, 0, 0, 0, KEEP_POS | SWP_ASYNCWINDOWPOS)
            self._lift_t, self._last_top = now, 0.0     # 우리 화면이 답하기를 기다리지 않고, 다음 번에 그 아래로 간다
        ref = HWND_TOPMOST
        for hw, _own, hidden, top in wins:
            if not (hidden and top):
                break
            if self._usable(hw):
                ref = wt.HWND(hw)
        return ref

    def _over_region(self, rect):
        """rect 와 겹치는 '항상 위' 창과 캡처에서 뺀 우리 창 [(창, 그런 우리 창인가, 캡처에서 빠지는가, '항상 위'인가)], 위에서부터.
        우리가 어차피 덮을 수 없는 창(시작 메뉴처럼 Windows 가 더 위에 두는 것)은 뺀다."""
        out = []

        def cb(hwnd, _):
            hw = int(hwnd)
            if user32.IsWindowVisible(hw) and not user32.IsIconic(hw) and not is_cloaked(hw):
                top, ours = _topmost(hw), window_pid(hw) == MY_PID
                if (top or ours) and not (ours and _own_helper(hw)) and _band(hw) <= 1 and _intersect(frame_rect(hw), rect):
                    hidden = bool(window_affinity(hw))
                    if top or hidden:
                        out.append((hw, ours and hidden, hidden, top))
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)
        return out

    def _settle(self):
        """'공유 화면만'인 영역에 덮이지 않게 올려 둔 우리 창을, 그럴 일이 없어지면 보통 창으로 되돌린다."""
        rects = [o.rect for o in self.overlays.values()
                 if o.kind == "panel" and o.open and o.shown and self._only_shared(o)]
        for hw in list(self._lifted):
            if user32.IsWindow(hw):
                if window_affinity(hw) and any(_intersect(frame_rect(hw), r) for r in rects):
                    continue
                user32.SetWindowPos(hw, HWND_NOTOPMOST, 0, 0, 0, 0, KEEP_POS | SWP_ASYNCWINDOWPOS)
            self._lifted.discard(hw)

    def _stack(self, o):
        """겹쳐 둔 창들이 가림막 바로 위에 차례로 있게 한다(가림막이 '항상 위'면 그것들도)."""
        top = user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST
        below = o.hwnd
        for v in self._views(o):
            if user32.GetWindow(below, GW_HWNDPREV) != v.hwnd:
                if (user32.GetWindowLongPtrW(v.hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST) != top:
                    self._at_once([(v.hwnd, HWND_TOPMOST if top else HWND_NOTOPMOST, (0, 0, 0, 0), KEEP_POS)]
                                  + (self._keep_above(o) if top else []))
                self._put_on(v.hwnd, below)
            if v.shown and not user32.IsWindowVisible(v.hwnd):
                user32.ShowWindow(v.hwnd, 4)
            below = v.hwnd

    def _sync_views(self, o):
        """겹쳐 둔 창을 지금 상태에 맞춘다. 가림막 자리를 맞춘 바로 뒤에 부른다."""
        if not (o.open or self._views(o)) or o.fading_out:
            return                      # 서서히 사라지는 중이면 다 사라진 뒤에 함께 없앤다
        if not o.shown:
            if not o.parked:
                self._drop_views(o)
            return
        if o.open:
            self._sync_peek(o, self._rect_of(o))
        elif o.peek:
            self._drop_peek(o)
        self._sync_mirror(o)
        self._stack(o)

    def _marker_window(self):
        return user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, self.CLASS, "창가리기 자리", WS_POPUP,
                                      0, 0, 1, 1, None, None, self.hinst, None)

    def _drop_views(self, o):
        self._drop_lens(o)
        self._drop_mirror(o)
        self._drop_peek(o)

    def _transparent(self, o):
        """클릭이 지금 아래 창으로 가는가. 통째로 연 동안에는 늘 그렇다(가림막을 걷은 것과 같게)."""
        return bool(o.blank or self._click_through(o) or o.peek or o.mirror)

    def _pass_clicks(self, o):
        if not user32.IsWindow(o.hwnd):
            return
        cur = user32.GetWindowLongPtrW(o.hwnd, GWL_EXSTYLE)
        want = cur | WS_EX_TRANSPARENT if self._transparent(o) else cur & ~WS_EX_TRANSPARENT
        if want != cur:
            user32.SetWindowLongPtrW(o.hwnd, GWL_EXSTYLE, want)

    # ---- 통째로 열기
    def _sync_peek(self, o, rect, after=False, at=None):
        """after: 가림막을 곧 이 창 아래로(HWND_TOPMOST = 맨 위로) 옮길 것이니 거기서부터 아래의 창들을 비춘다.
        at: 비출 창과 자리를 이미 알 때 {창: 자리}."""
        if self._guarding and self._icon_only(o.target):
            return                      # 여기에도 아이콘이 나온다: Mirror 가 대신한다
        p = o.peek
        if p is None:
            h = self._private_window()
            if not h:
                return
            user32.SetLayeredWindowAttributes(h, 0, 255, 0x1 | LWA_ALPHA)   # 비춘 창이 없는 곳(검은 바탕)은 비친다
            p = o.peek = Peek(h)
            if o.shown and self.cfg.get("fade", True) and o.mirror is None:
                p.alpha = 0.0
            self._pass_clicks(o)
        elif p.alpha < 1.0:
            p.alpha = min(1.0, (time.monotonic() - p.t0) / FADE_SEC)
        x, y, w, h = rect
        at = at or dict(self._windows_under(o, rect, after))
        if list(at) != p.wins and not self._guarding:
            for hw in at:
                if self._icon_only(hw):
                    self._set_preview(hw, (False,) + self._previews[hw][1:])
        shown = {v.target for v in self.overlays.values() if v.blank and v.open}        # 숨겼지만 나에게는 보이는 창
        moved, old = self._aim(p, rect, at, p.alpha, o.target, shown)
        if p.rect != tuple(rect):       # 그림을 먼저 맞춰 두면 창이 커질 때 가장자리에 가림막이 비치지 않는다
            p.rect = tuple(rect)
            user32.SetWindowPos(p.hwnd, None, x, y, w, h, SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER)
        for t in old:                   # 새것을 위에 올린 뒤에 없애야 깜빡이지 않는다
            dwmapi.DwmUnregisterThumbnail(t[1])
        if moved and o.kind == "panel":
            self._kick()                # 아래의 창이 움직이는 중이다

    @staticmethod
    def _aim(p, rect, at, alpha=1.0, sure=None, shown=()):
        """p(Peek, Gather)에 창들 at {창: 자리}(맨 아래부터)의 실시간 그림을 화면에서와 같게 겹쳐 놓는다. sure 는 그림의
        크기를 볼 것 없는 창, shown 은 숨기지 않은 모습으로 비출 창. 돌려주는 것: (바뀐 것이 있는가, 이제 없앨 그림들)."""
        x, y = rect[:2]
        old, moved = [], False
        if list(at) != p.wins:
            old, p.thumbs, p.wins = p.thumbs, [], list(at)
            for hw in p.wins:
                th = ctypes.c_void_p()
                if dwmapi.DwmRegisterThumbnail(p.hwnd, hw, ctypes.byref(th)) == 0:
                    p.thumbs.append([hw, th, None, hw != sure])
        for t in p.thumbs:
            fx, fy, fw, fh = at[t[0]]
            if t[3]:                    # 보이는 창이라지만 한 번도 그려지지 않은 창은 엉뚱한 크기의 빈 그림을 준다
                size = wt.SIZE()
                dwmapi.DwmQueryThumbnailSourceSize(t[1], ctypes.byref(size))
                if abs(size.cx - fw) > 64 or abs(size.cy - fh) > 64:
                    continue
                t[3] = False
            now = (fx - x, fy - y, fw, fh, round((veil.own_alpha if t[0] in shown else window_alpha)(t[0]) * alpha))
            if now != t[2]:
                t[2], moved = now, True
                pr = THUMBNAIL(flags=0x1 | 0x4 | 0x8 | 0x10, opacity=now[4], visible=True, client_only=False)
                pr.dest = wt.RECT(now[0], now[1], now[0] + fw, now[1] + fh)
                dwmapi.DwmUpdateThumbnailProperties(t[1], ctypes.byref(pr))
        return moved, old

    def _drop_peek(self, o):
        p, o.peek = o.peek, None
        if p is None:
            return
        user32.DestroyWindow(p.hwnd)
        for t in p.thumbs:
            dwmapi.DwmUnregisterThumbnail(t[1])
        o.rest = 0.0
        self._pass_clicks(o)

    # ---- 작업 표시줄이나 Alt+Tab 의 미리보기가 보일 수 있는 동안
    # 가린 창의 미리보기에는 아이콘만 나오게 하는데, Peek 으로 열어 둔 창은 그럴 수 없다(같은 그림을 쓴다). 그대로 두면 공유 화면에서
    # 미리보기로 내용이 보인다. 그래서 미리보기가 보일 수 있는 잠깐 동안만 Mirror 를 얹고 아이콘으로 바꾼다.
    def _watch_previews(self):
        """30ms 마다, 그리고 그런 창이 뜰 때."""
        if self._in_tick or self._drawing or not self._guard_on:
            return
        now = time.monotonic()
        if self._shell_busy():
            self._guard = now + GUARD_SEC
        if self._guarding != (now < self._guard):
            self._guarding = not self._guarding
            if self._guarding:
                self._sync_previews()       # 벌써 떠 있으면 아이콘부터
            self.sync_all()
            self._sync_previews()
        if self._guarding and self._peeking:
            self._kick()

    def _set_guard(self):
        """나에게만 보일 수 있는 가린 창이 있을 때만 살핀다."""
        cfg, wins = self.cfg, [o for o in self.overlays.values() if o.kind == "window" and o.enabled]
        opens = any(cfg.get(k) for k in ("capture_only_all", "reveal_when_active", "reveal_typing", "reveal_key"))
        on = bool(cfg.get("preview_mask", True) and wins and (opens or any(o.in_use or o.open for o in wins)))
        if on != self._guard_on:
            self._guard_on = on
            if on:
                user32.SetTimer(self.msgwnd, GUARD_TIMER, 30, None)
            else:
                user32.KillTimer(self.msgwnd, GUARD_TIMER)
                self._guard, self._guarding = 0.0, False
                self._kick()

    def _shell_busy(self):
        """미리보기가 떠 있거나 곧 뜰 수 있는가: 그런 창이 있거나, Alt·Win 을 누르고 있거나, 마우스가 작업 표시줄 가까이에 있다."""
        if self._shell_open():
            return True
        if any(user32.GetAsyncKeyState(k) & 0x8000 for k in (0x12, 0x5B, 0x5C)):
            return True
        pt, now = wt.POINT(), time.monotonic()
        user32.GetCursorPos(ctypes.byref(pt))
        if now - self._bars[1] > 1.0:
            bars = []
            for name in TASKBARS:
                h = user32.FindWindowExW(None, None, name, None)
                while h:
                    near = round(GUARD_NEAR * _dpi_scale(h))
                    x, y, w, hh = window_rect(h)
                    bars.append((x - near, y - near, x + w + near, y + hh + near))
                    h = user32.FindWindowExW(None, h, name, None)
            self._bars = bars, now
        if not any(x0 <= pt.x < x1 and y0 <= pt.y < y1 for x0, y0, x1, y1 in self._bars[0]):
            return False
        if self._bar_mouse[0] != (pt.x, pt.y):
            self._bar_mouse = (pt.x, pt.y), now
        return self.gpu_available or now - self._bar_mouse[1] < GUARD_REST

    def _shell_open(self):
        self._shell_views = {h for h in self._shell_views if user32.IsWindowVisible(h) and not is_cloaked(h)}
        return bool(self._shell_views)

    def _icon_only(self, hwnd):
        """미리보기에 아이콘만 나오게 해 둔 창인가."""
        return bool((self._previews.get(hwnd) or (False,))[0])

    def _sync_mirror(self, o):
        m, now = o.mirror, time.monotonic()
        if not (self._guarding and o.open and o.kind == "window" and o.parent is None):
            if m is not None:
                if m.on and not m.leaving:
                    m.leaving = now             # _sync_previews 가 되돌린 그림이 Peek 에 나올 때까지 둔다
                elif not m.on or now - m.leaving > 0.12:
                    self._drop_mirror(o)
                self._kick()
            return
        rect = self._rect_of(o)
        if rect[2] <= 0 or rect[3] <= 0:
            return
        if m is None:
            if self._made == self._pass:        # 한 번에 하나씩: 그 사이에 미리보기가 뜨거나 창이 움직이면 그것부터
                self._kick(SOON_MS)
                return
            self._made = self._pass
            m = self._new_mirror(o, rect)
            if m is None:
                return
        m.leaving = 0.0
        if m.gpu is not None:
            p = self._gpu_params(o, rect, PLAIN)
            m.gpu.set(p)
            n, size = m.gpu.status()
            ready = n > 0 and size == rect[2:]
            if n < 0 or not ready and not m.shown and now - m.t0 > MIRROR_WAIT:
                self._drop_mirror(o)
                self._new_mirror(o, rect, gpu=False)
                return
        else:
            ready = self._paint_mirror(o, m, rect, now)
        if ready and not m.shown:
            m.shown = True
            self._stack(o)
            if m.gpu is not None:
                m.gpu.set(p, force=True)        # 창이 보인 뒤 한 번 더 내보낸다
        elif not m.shown and now - m.t0 > MIRROR_WAIT:
            m.on = True                         # 그림을 못 받는 창: 그동안은 나에게도 가린 모습으로 둔다
            self._drop_peek(o)

    def _new_mirror(self, o, rect, gpu=True):
        g = None
        gpu = gpu and self.cfg.get("use_gpu", True) and self.gpu_available and not self._gpu_broken
        h = self._private_window(gpu)
        if not h:
            return None
        user32.SetWindowPos(h, None, *rect, SWP_NOACTIVATE | SWP_NOZORDER | SWP_NOOWNERZORDER)
        self._sync_corners(o, h)
        if gpu:
            user32.SetLayeredWindowAttributes(h, 0, 255, LWA_ALPHA)
            try:
                g = gpu_mod.GpuCover(o.target, h, self._gpu_params(o, rect, PLAIN))
            except Exception:
                user32.DestroyWindow(h)
                return self._new_mirror(o, rect, gpu=False)
        o.mirror = Mirror(h, g)
        self._pass_clicks(o)
        return o.mirror

    def _paint_mirror(self, o, m, rect, now):
        """창 그림을 받아 올린다. 올려 둔 것이 있으면 True."""
        size = (m.dib.w, m.dib.h) if m.dib else None
        if size == rect[2:] and now < m.next:
            return True
        im = self._capture(o, rect)
        if im is None:
            return size is not None
        if size != rect[2:]:
            if m.dib:
                m.dib.free()
            m.dib = Dib(*rect[2:])
        ctypes.memmove(m.dib.bits, im.tobytes("raw", "BGRX"), m.dib.nbytes)
        _paint_layered(m.hwnd, m.dib, rect[0], rect[1], BLENDFUNCTION(0, 0, 255, 0))
        t = time.monotonic()
        m.next = t + max(0.2, 6 * (t - now))
        return True

    def _drop_mirror(self, o):
        m, o.mirror = o.mirror, None
        if m is None:
            return
        if m.gpu is not None:
            m.gpu.destroy()
        user32.DestroyWindow(m.hwnd)
        if m.dib:
            m.dib.free()
        self._pass_clicks(o)

    def _windows_under(self, o, rect, after=False):
        """이 가림막이 없다면 그 자리에 보일 창들 [(창, 눈에 보이는 자리)], 맨 아래부터. 거기 있는 다른 가림막도
        들어간다(그것까지 열리지 않게). after: _sync_peek 와 같다."""
        out = []
        if after is not False:
            start = after.value if after is not HWND_TOPMOST else None
        else:
            start = o.hwnd if o.shown else o.target     # 여기부터 아래로. 새로 띄울 영역(None)이면 맨 위부터
        seen = start is None

        def cb(hwnd, _):
            nonlocal seen
            try:
                hw = int(hwnd)
                if not seen:
                    seen = hw == start
                    if after is not False:
                        return True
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
            im = ImageOps.colorize(im.convert("L"), *LOW_CONTRAST)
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

    # ------------------------------------------------- 창 숨기기
    # 대상 창을 투명하게 하고, 가림막은 아무것도 그리지 않은 채 제자리에 둔다(나에게만 보이는 창들이 그 위에 놓인다). 완전히 투명한 창은
    # 클릭도 뒤로 지나간다. 나에게만 보이는 동안에는 클릭을 받도록 불투명도를 1로 둔다.
    def _sync_veil(self, o):
        t, on = o.target, self._on(o)
        self._fold(o, bool(o.veil_bad and self._gone(o)))
        if not (on and self._st(o)["cover_mode"] == "hide"):
            if o.folded:
                return
            if o.blank and on and o.shown:
                self._set_blank(o, False)       # 먼저 덮고 나서 드러낸다
                dwmapi.DwmFlush()
            self._unveil(o)
            if not o.shown:
                self._set_blank(o, False)
            if not on:
                o.veil_bad = False
            return
        how = self._how(o)
        alpha = {"cover": 0, "open": 1}.get(how, 255)
        alpha = veil.own_alpha(t) if alpha == 255 else alpha
        if not veil.right(t, alpha):
            if not self._answers(t):
                return                          # 바쁜 프로그램: 답할 때까지는 회색으로 덮어 둔다
            front = alpha == 0 and t in (user32.GetForegroundWindow(), user32.GetAncestor(user32.GetForegroundWindow(), GA_ROOTOWNER))
            if not (veil.fits(t) and veil.veil(t, alpha)):
                o.veil_bad = True
                self._check_admin(o)
                self._set_blank(o, False)
                veil.on_bar(t)
                self._fold(o, bool(self._gone(o)))
                self._notify()
                return
            if front and self.take_focus:
                self._focus_next(t)
                o.leave_t = time.monotonic() + 1.0
        elif o.leave_t:                         # Windows 가 포커스 넘기기를 막았으면 잠깐 더 해 본다
            if alpha == 0 and time.monotonic() < o.leave_t and user32.GetForegroundWindow() == t:
                self._focus_next(t)
            else:
                o.leave_t = 0.0
        self._set_blank(o, True)
        (veil.off_bar if self._st(o).get("hide_bar") is not False else veil.on_bar)(t)

    def _unveil(self, o):
        t = o.target
        if veil.owner(t):
            veil.unveil(t, self._answers(t))
            veil.on_bar(t)

    def _set_blank(self, o, on):
        """가림막을 비우거나(on) 다시 회색으로 채운다. 내용은 다음에 그릴 때 그린다."""
        if o.blank == on:
            return
        o.blank, o.prev_key = on, None
        if o.shown and o.gpu is None and o.big is not None:
            if not on:
                ctypes.memmove(o.big.bits, b"\x80\x80\x80\xff" * (o.big.w * o.big.h), o.big.nbytes)
            r = self._rect_of(o)
            self._update_layered(o, r[0], r[1], o.big.w, o.big.h)
        self._pass_clicks(o)

    def _render_hidden(self, o, x, y, w, h):
        if o.lens is not None:
            self._drop_lens(o)
        if not o.blank or o.prev_key == ("hide", w, h):
            return False
        o.prev_key = ("hide", w, h)
        self._update_layered(o, x, y, w, h)
        if not (o.capture_ok and o.spot_ok):
            o.capture_ok = o.spot_ok = True
            self._notify()
        return True

    @staticmethod
    def _focus_next(t):
        """숨긴 창에 글자가 쳐지지 않게, 그 아래에 있던 창을 쓰는 창으로. t = None 이면 맨 위의 창부터."""
        w = user32.GetWindow(t, GW_HWNDNEXT) if t else user32.GetTopWindow(None)
        while w and not (is_pickable(w) and window_pid(w) != MY_PID and not user32.IsIconic(w) and window_alpha(w) > 1):
            w = user32.GetWindow(w, GW_HWNDNEXT)
        if w:
            user32.SetForegroundWindow(w)

    @staticmethod
    def _restore_leftover_veils():
        """지난번에 비정상 종료해서 숨은 채 남은 창을 되돌린다. 아직 켜져 있는 창가리기가 숨긴 것은 둔다."""
        def cb(hwnd, _):
            pid = veil.owner(hwnd)
            if pid and (pid == MY_PID or not process_name(pid).lower().startswith(("wincover", "python"))):
                veil.unveil(hwnd)
                veil.on_bar(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)

    # ------------------------------------------------- 가린 창 제목 바꾸기
    def _title_for(self, o):
        own = o.own_title if o.own_title and o.own_title["mode"] else {"mode": self.cfg.get("title_mask", "off"), "text": self.cfg.get("title_text", "")}
        return None if own["mode"] == "off" else own["mode"] == "custom" and own["text"].strip() and own["text"] or " "

    def _set_title(self, hwnd, text):
        """다른 프로그램 창 제목을 바꾼다. 그 프로그램이 바빠서 지금 못 바꾸면 False."""
        res = ctypes.c_size_t(0)
        return self._answers(hwnd) and bool(_SendMsgTimeout(hwnd, WM_SETTEXT, 0, text, SMTO_ABORTIFHUNG | SMTO_BLOCK,
                                                            100, ctypes.byref(res)))

    def _save_titles(self):
        d = {str(h): [title, mask] for h, (title, mask) in self._titles_due.items()}
        d.update((str(o.target), [o.orig_title, self._title_for(o) or o.masked_title]) for o in list(self.overlays.values())
                 if o.kind == "window" and o.orig_title is not None)
        try:
            if d:
                os.makedirs(DATA_DIR, exist_ok=True)
                with open(TITLE_STATE, "w", encoding="utf-8", errors="backslashreplace") as f:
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
        for k, v in d.items() if isinstance(d, dict) else ():
            title, mask = v if isinstance(v, list) and len(v) == 2 else (v, self.cfg.get("title_text", ""))     # 예전에는 제목만 적었다
            try:
                h = int(k)
                if isinstance(title, str) and window_text(h) in (" ", mask or " "):
                    self._titles_due[h] = (title, mask or " ")
            except ValueError:
                pass
        self._put_back_titles()

    def _sync_titles(self):
        self._faces.keep_only({o.target for o in self.overlays.values() if o.kind == "window"})
        for o in list(self.overlays.values()):
            self._stage("title", lambda o=o: self._sync_title(o))
        if self._titles_due:
            self._put_back_titles()

    def _sync_title(self, o):
        if o.kind != "window" or o.parent is not None or not user32.IsWindow(o.target):
            return
        want = self._title_for(o) if o.enabled else None
        cur = window_text(o.target)
        if want is not None:
            if o.orig_title is None and o.target in self._titles_due:       # 되돌리기 전에 다시 가렸다
                o.orig_title, o.masked_title = self._titles_due.pop(o.target)
            if o.orig_title is None or cur != want and cur != o.masked_title:       # 가린 사이에 앱이 스스로 바꾼 제목도 새 '원래 제목'이다
                o.orig_title = cur
            if o.title_saved != (o.orig_title, want):       # 바꾸기 전에 파일에 남긴다
                o.title_saved = o.orig_title, want
                self._save_titles()
            if cur == want or self._set_title(o.target, want):
                o.masked_title, o.title_bad = want, False
            else:
                o.title_bad = self._check_admin(o)      # 잠깐 바쁜 것은 다시 해 본다
        else:
            o.title_bad = False
            if o.orig_title is not None:
                self._restore_title(o)
        self._sync_face(o)
        self._check_bar(o)

    def _sync_face(self, o):
        """창의 아이콘. 작업 표시줄에서 빼 둔 동안에는 건드리지 않는다."""
        t = o.target
        want = (o.own_title or {}).get("icon")
        want = (self.cfg.get("icon_mask", "") if want is None else want) if o.enabled and window_pid(t) != MY_PID else ""
        if (want or t in self._faces._was) and not user32.GetPropW(t, veil.OFF_BAR) and self._answers(t):
            o.icon_bad = not self._faces.dress(t, want)
        elif not want:
            o.icon_bad = False

    def _check_bar(self, o):
        """작업 표시줄에 제목이나 미리보기가 그대로 보이는 창인지 적어 둔다(화면에서 까닭을 알린다). Windows 는 관리자 권한 프로그램의
        창에 손대지 못하게 한다."""
        ok = not (o.enabled and (o.title_bad or o.icon_bad or o.target in self._previews_bad))
        if ok != o.bar_ok:
            o.bar_ok = ok
            self._notify()

    def _restore_title(self, o):
        if o.orig_title is not None:
            self._titles_due[o.target] = (o.orig_title, o.masked_title)
            o.orig_title = o.masked_title = o.title_saved = None
            self._put_back_titles()

    def _put_back_titles(self):
        """원래 제목으로 되돌린다. 바쁜 프로그램의 것은 남겨 두고 1초마다 다시 해 본다. 앱이 그 사이 스스로 바꾼 제목이면 그대로 둔다."""
        for hw, (title, mask) in list(self._titles_due.items()):
            if window_text(hw) not in (mask, " ", "") or not user32.IsWindow(hw) or self._set_title(hw, title):
                del self._titles_due[hw]
        self._save_titles()

    # ------------------------------------------------- 가린 창의 미리보기(작업 표시줄, Alt+Tab)와 애니메이션
    PREVIEW_MARK = "WinCoverPreview"        # 바꿔 둔 창에 남기는 표시. 값은 바꾼 프로세스의 번호

    def _sync_previews(self):
        """가린 창의 내용이 가림막 밖으로 새지 않게 한다: 작업 표시줄과 Alt+Tab 의 미리보기, 최소화·복원·최대화 애니메이션(가림막과 다른
        자리에 그려진다). 통째로 연 곳(Peek)도 미리보기와 같은 그림을 쓰므로, 거기에 비추는 창과 '공유 화면만'인 창은 미리보기에 마우스를
        올렸을 때 크게 보이는 것만 막고, 미리보기가 보일 수 있는 동안에는 Mirror 로 바꾼 뒤에 아이콘으로 바꾼다."""
        late = set()
        if self._guarding and self._shell_open():
            for o in self.overlays.values():        # 벌써 떴는데 아직 준비가 안 된 것: 그동안은 나에게도 가린 모습으로
                if o.kind == "window" and o.parent is None and not (o.mirror and o.mirror.shown) and not self._icon_only(o.target):
                    self._drop_peek(o)
                    late.add(o.target)
        fresh = [o.mirror for o in self.overlays.values() if o.mirror and o.mirror.shown and not o.mirror.on]
        if fresh:
            dwmapi.DwmFlush()           # 화면에 나온 다음에 바꿔야 그 사이에 아이콘이 보이지 않는다
            for m in fresh:
                m.on = True
        want, mask = {}, bool(self.cfg.get("preview_mask", True))
        live = {hw for o in self.overlays.values() if o.peek and o.shown for hw in o.peek.wins}
        for o in self.overlays.values():
            if o.kind == "window" and o.enabled:
                own = mask and o.parent is None         # 대화상자는 미리보기가 따로 없다
                icon = o.target not in live and not self._only_shared(o)
                if self._guarding and not icon:         # 한번 바꾼 것은 이 동안이 끝날 때까지 그대로
                    icon = not o.shown or o.target in late or self._icon_only(o.target) or o.mirror is not None and o.mirror.on
                want[o.target] = (own and icon, own)
        for hw in [hw for hw in self._previews if hw not in want]:
            self._set_preview(hw, None)
        for hw, what in want.items():
            if self._previews.get(hw) != what:
                self._set_preview(hw, what)
                self._check_bar(self.overlays[hw])

    def _set_preview(self, hwnd, what):
        """what: (미리보기에 내용 대신 아이콘만, 크게 보기 막기). 애니메이션은 늘 끈다. None = 모두 본래대로."""
        if what is None:
            self._previews.pop(hwnd, None)
        else:
            self._previews[hwnd] = what
            user32.SetPropW(hwnd, self.PREVIEW_MARK, MY_PID)
        icon, small = what or (False, False)
        done = [dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(wt.BOOL(on)), 4) == 0 for attr, on in (
            (DWMWA_FORCE_ICONIC, icon), (DWMWA_DISALLOW_PEEK, small), (DWMWA_NO_ANIMATION, what is not None))]
        (self._previews_bad.discard if all(done) or not (icon or small) else self._previews_bad.add)(hwnd)
        if what is None:
            user32.RemovePropW(hwnd, self.PREVIEW_MARK)

    def _restore_leftover_previews(self):
        """지난번에 비정상 종료해서 바뀐 채 남은 것을 되돌린다. 아직 켜져 있는 창가리기가 바꾼 것은 둔다."""
        def cb(hwnd, _):
            pid = user32.GetPropW(hwnd, self.PREVIEW_MARK)
            if pid and not process_name(pid).lower().startswith(("wincover", "python")):
                self._set_preview(int(hwnd), None)
            return True

        user32.EnumWindows(WNDENUMPROC(cb), 0)

    # ------------------------------------------------- 모니터 전체 가림의 [가림 풀기] 버튼
    def _disguised(self, o):
        """다른 화면인 척하는 가림막인가(보스 키, 위장 화면)."""
        return o.special == "panic" or self._st(o)["cover_mode"] == "decoy"

    def _sync_unlock(self):
        """모니터 전체를 덮으면 작업 표시줄·트레이까지 가려져 끄는 법을 못 찾을 수 있다. 덮인 모니터마다 오른쪽 아래에
        [가림 풀기] 버튼을 띄운다(캡처에는 안 찍힘). 다른 화면인 척할 때는 티가 나지 않게, 찾는 듯할 때만 보인다."""
        want = {}                       # {모니터 자리: 숨겨 두는가}
        for o in self.overlays.values():
            if o.full_monitor and o.enabled and o.rect and not o.away and not self._only_shared(o):
                r = tuple(o.rect)
                want[r] = want.get(r, True) and self._disguised(o)
        want.update({tuple(o.rect): True for o in self.overlays.values() if o.special == "panic"})  # 그 아래 무엇이 있든
        if self._lock_hold is not None and self._lock_hold >= 0 and any(
                o.enabled for o in self.overlays.values() if not o.special):
            prim = next((r for _, r, p in list_monitors() if p), None)
            if prim:
                want.setdefault(tuple(prim), False)
        if self.panic and not self._boss_button():
            for o in self.overlays.values():
                if o.special == "panic":
                    want.pop(tuple(o.rect), None)
        self._unlock_out += [self._unlock.pop(r) for r in list(self._unlock) if r not in want]
        for b in list(self._unlock_out):
            if not self._fade_button(b, False):
                self._unlock_out.remove(b)
                user32.DestroyWindow(b.hwnd)
                b.dib.free()
        if want:
            self._watch_mouse()
        for r, hide in want.items():
            b = self._unlock.get(r)
            if b is None:
                b = self._unlock[r] = self._make_unlock(r)
            if self._fade_button(b, not hide or self._looks_for(b, r)):
                user32.SetWindowPos(b.hwnd, HWND_TOPMOST, 0, 0, 0, 0,           # 다른 '항상 위' 창보다 위에
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)

    def _fade_button(self, b, show):
        """[가림 풀기]를 서서히 보이거나 숨긴다. 조금이라도 보이면 True."""
        now, was = time.monotonic(), b.alpha
        step = min(now - b.t, 0.05) / BUTTON_FADE_SEC if self.cfg.get("fade", True) else 1.0
        b.t, b.alpha = now, min(1.0, was + step) if show else max(0.0, was - step)
        if b.alpha != was:
            _paint_layered(b.hwnd, b.dib, *b.at, BLENDFUNCTION(0, 0, round(255 * b.alpha), 1))
            if not was:
                user32.ShowWindow(b.hwnd, 4)            # SW_SHOWNOACTIVATE
            elif not b.alpha:
                user32.ShowWindow(b.hwnd, 0)
        return b.alpha > 0.0

    def _buttons_fading(self):
        return bool(self._unlock_out) or any(0.0 < b.alpha < 1.0 for b in self._unlock.values())

    def _make_unlock(self, r):
        x, y, w, h = r
        sc = monitor_dpi_scale(x + 1, y + 1)
        d = _to_dib(unlock_image(sc))
        m = round(16 * sc)
        at = (x + w - d.w - m, y + h - d.h - m - round(48 * sc))
        hw = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TOPMOST, self.CLASS,
                                    "창가리기 가림 풀기", WS_POPUP, 0, 0, d.w, d.h, None, None, self.hinst, None)
        user32.SetWindowDisplayAffinity(hw, self.helper_affinity())
        return types.SimpleNamespace(hwnd=hw, dib=d, at=at, until=0.0, alpha=0.0, t=0.0)

    def _watch_mouse(self):
        """마우스가 지금 어디 있고 얼마 동안 움직이고 있는가."""
        now, p = time.monotonic(), wt.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        at, moved, since = self._mouse
        if (p.x, p.y) != at:
            self._mouse = ((p.x, p.y), now, now if now - moved > 0.6 else since)

    def _looks_for(self, b, r):
        """숨겨 둔 [가림 풀기]를 보일 때인가: 마우스가 버튼 자리 가까이로 왔거나, 클릭이 막힌 보스 키 화면에서 마우스를
        한참 움직이고 있거나."""
        now, (at, moved, since) = time.monotonic(), self._mouse
        near = (b.at[0] - 1.2 * b.dib.w <= at[0] < r[0] + r[2] and b.at[1] - 2 * b.dib.h <= at[1] < r[1] + r[3])
        if near or self.panic and not self.cfg.get("boss_click", False) and now - moved < 0.6 and now - since > 3:
            b.until = now + 2
        return now < b.until

    def release_lock_hold(self):
        """잠금 뒤 가림을 푼다(엔진 스레드 밖에서는 post("release_lock"))."""
        if self._lock_hold is not None:
            self._lock_hold = None
            self._check_idle()

    def _unlock_all(self, at):
        """at = [가림 풀기]를 누른 모니터의 자리."""
        boss = [tuple(o.rect) for o in self.overlays.values() if o.special == "panic"]
        if at in boss:                  # 보스 키로 덮은 것만 걷는다
            return self._set_panic(False)
        if self._lock_hold is not None:     # 잠기기 전의 모습으로
            self.release_lock_hold()
            self._notify()
            return
        for o in self.overlays.values():
            if o.full_monitor and tuple(o.rect) not in boss:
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
        """자리를 비웠거나(입력 없음) 화면이 잠겼으면 가린다. 잠금 때문에 가린 것은 [가림 풀기]·트레이·단축키로 직접 푼다."""
        sec = int(self.cfg.get("idle_cover_sec", 0) or 0)
        all_on = self.cfg.get("lock_mode", "solid") == "all"
        if self._lock_hold is not None and self._lock_hold >= 0 and all_on:
            own = [o for o in self.overlays.values() if not o.special]
            if not own or self.away == "all" and not any(o.enabled for o in own):
                self._lock_hold = None      # 켤 것이 없거나, 돌아와서 모두 껐다
        if self._lock_hold is not None:
            away = "all" if all_on else "screen"
        elif sec and idle_seconds() >= sec:
            away = "all" if self.cfg.get("idle_mode", "solid") == "all" else "solid"
        else:
            away = ""
        if away != self.away:
            was, self.away, self.idle = self.away, away, bool(away)
            if "all" in (was, away):
                self._set_away(away == "all")
            self._sync_curtains()
            for o in self.overlays.values():
                o.prev_key = None
            self._kick()
            self._notify()

    def _sync_curtains(self):
        """잠금 때문에 화면 전체를 덮어 두는 단색(모니터마다 하나)."""
        have = {tuple(o.rect): o.id for o in self.overlays.values() if o.special == "away"}
        want = {tuple(r) for _n, r, _p in list_monitors()} if self.away == "screen" else set()
        for r in set(have) - want:
            self._remove(have[r], notify=False)
        for r in want - set(have):
            o = self.overlays.get(self._add_panel(r, False, "잠금 뒤 가림"))
            if o is not None:
                o.special, o.full_monitor, o.monitor_dev = "away", True, monitor_device_at(r)
                o.style = dict(BOSS_PLAIN, cover_mode="solid", color=self.cfg.get("color"))
                o.last = o.prev_key = None

    def _set_away(self, on):
        """자리를 비우면 꺼 둔 것까지 모두 켜고, 돌아오면 그때 켠 것만 끈다."""
        own = {o.id: o for o in self.overlays.values() if not o.special}
        if on:
            turned = [o for o in own.values() if not o.enabled]
            self._away_on, self._away_share = {o.id for o in turned}, self.sharing
        elif self.sharing and not self._away_share:     # 그사이 회의가 시작됐다: 회의 때문에 켠 것으로 넘긴다
            self._share_on |= self._away_on
            turned, self._away_on = [], set()
        else:
            turned = [o for i, o in own.items() if i in self._away_on and o.enabled]
            self._away_on = set()
        for o in turned:
            o.enabled, o.last = on, None
        if turned:
            self.sync_all()

    # ------------------------------------------------- 공유 중 표시 테두리(캡처엔 안 찍힘)
    def _sync_border(self):
        """가리는 중인 곳마다 둘레에 얇은 파란 테두리(내 화면에만, 캡처엔 안 찍힘).
        무엇을 가리고 있는지 한눈에 보이게. 가림막 바로 위에 놓는다. '공유 화면만'인 영역은 달리 보이는 것이 없어
        어디인지 모르므로 늘 두른다."""
        want = bool(self.cfg.get("share_border", False))
        live = {}
        for oid, o in self.overlays.items():
            if (not (self.panic or self.away == "screen") and (want or o.open and self._outlined(o)) and o.shown and o.enabled and o.hwnd and not o.frame and not self._gone(o)
                    and o.special not in ("panic", "dialog", "away") and user32.IsWindowVisible(o.hwnd)):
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
            if window_rect(o.hwnd)[2] <= 0 or window_rect(o.hwnd)[3] <= 0:
                continue
            if oid not in self._border:
                self._border[oid] = (self._make_helper_window("창가리기 표시", WS_EX_TRANSPARENT), None, None)
            self._fit_border(oid, o)
            h = self._border[oid][0]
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

    def _fit_border(self, oid, o):
        """테두리를 가림막의 지금 자리와 크기에 맞춘다. 창이 모니터를 오가거나 모니터가 바뀌면 Windows 가 테두리 창을 따로 옮기기도 하고
        그림을 올리는 것이 안 될 때도 있어서, 지난번에 둔 자리가 아니라 실제로 있는 자리와 견준다."""
        h, d, was = self._border[oid]
        r = window_rect(o.hwnd)
        if not user32.IsWindowVisible(o.hwnd):      # 다음 틱에 치운다
            user32.ShowWindow(h, 0)
            return
        if r[2] <= 0 or r[3] <= 0:
            return
        now = (r[2], r[3], _dpi_scale(o.hwnd))
        if was == now and window_rect(h) == r:
            return
        if was != now:
            if d:
                d.free()
            d = self._frame_image(r[2], r[3], now[2] * 0.6, fill_alpha=0)
        done = _paint_layered(h, d, r[0], r[1])
        self._border[oid] = (h, d, now if done else None)
        if not done:                                # 자리라도 맞추고 다음 틱에 다시 그린다
            user32.SetWindowPos(h, None, r[0], r[1], r[2], r[3], SWP_NOACTIVATE | SWP_NOZORDER)

    # ------------------------------------------------- 실행 중인 프로그램 살피기(원격 접속, 방송·회의)
    def _watch(self):
        """원격 접속을 받는 중인지, 방송·회의 중인지 본다. 프로그램 목록은 PC 에 따라 0.1초까지 걸리고 소리 장치도 늦게 답할 수
        있어서, 그동안 가림막이 멈칫하지 않게 따로 돈다. 바뀐 것만 엔진에 알리고, 그에 맞춰 바꾸는 것은 _scan_remote·_scan_share_apps."""
        table, unsure, again, meet, asked, failed = [], set(), False, None, 0.0, False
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
                on = self._wants_meet()
                if on:
                    asked = time.monotonic()
                if on or meet and time.monotonic() - asked < SHARE_KEEP:
                    meet = meet or meeting.Watcher()
                    app = meet.check(self._share_apps(), table)
                    # 처음에는 확실해진 다음에 알린다(그때까지는 가린 것을 끄지 않는다: _set_up)
                    if on and app != self._share_now and (app or self._share_now is not None or not meet.unsure):
                        self._share_now = app
                        self.post("watch")
                elif meet:
                    meet.close()
                    meet = None
                self._muter.check()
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
            if self._quiet or self._wants_meet() or any(o.enabled for o in list(self.overlays.values()) if not o.special):
                break
        return False

    # ------------------------------------------------- 방송·회의 프로그램 연동
    def _share_apps(self):
        return {a.lower() for a in (self.cfg.get("share_apps") or SHARE_APPS_DEFAULT)}

    def _wants_meet(self):
        """방송·회의 중인지 알아야 하는 설정이 켜져 있는가."""
        return self.cfg.get("share_auto", False) or self.cfg.get("notify_cover", False) and self.cfg.get("notify_only_sharing", False)

    def _meeting(self):
        """알림 자리를 가릴 만큼 방송·회의 중인가. 잠깐 끊긴 것은 이어진 것으로 본다."""
        now = time.monotonic()
        if self._share_now:
            self._meet_seen = now
        elif self._share_now is None:
            self._meet_seen = None
        return self._meet_seen is not None and now - self._meet_seen < SHARE_HOLD

    def _scan_share_apps(self):
        if not self.cfg.get("share_auto", False):
            if not self._wants_meet():
                self._share_now = None
            self._share_on, self._was_before = set(), set()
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
        turn = bool(app) != self.sharing
        if not turn and (app or not self._share_on):        # 없다는 대답을 듣고 끌 것이 남아 있을 수 있다(_set_up)
            if app != self.sharing_app:
                self.sharing_app = app
                self._notify()
            return
        self.sharing, self.sharing_app = bool(app), app
        own = {o.id: o for o in self.overlays.values() if not o.special}
        if app:
            turned = [o for o in own.values() if not o.enabled]
            self._share_on |= {o.id for o in turned}
            self._was_before = set(self._was_on)
        else:
            if self.away == "all":         # 자리를 비운 동안에는 돌아올 때 끈다
                self._away_on |= {i for i in self._share_on if i in own and own[i].enabled}
            turned = [o for i, o in own.items() if i in self._share_on - self._away_on and o.enabled]
            # 끝난 뒤의 '전체 켜기'가 회의 때만 켜지던 것까지 켜지 않게
            self._was_on = self._was_on - self._share_on | self._was_before
            self._share_on = set()
        for o in turned:
            o.enabled = bool(app)
            o.last = None
        if turn:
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
        뽑힌(꺼진) 모니터의 것은 그 자리에 그대로 두어, 다시 켜지면 그 모니터를 계속 가린다. 영역도 사용자가 정한 자리를 지킨다."""
        if self.panic:
            self._add_panic_covers()        # 보스 키로 가린 사이에 켜진 모니터도
        if self.away == "screen":
            self._sync_curtains()
        covers = [o for o in self.overlays.values() if o.full_monitor and (o.monitor_dev or o.monitor_id)]
        regions = [o for o in self.overlays.values() if o.region]
        if not covers and not regions:
            return
        rects, ids, was = monitor_devices(), monitor_ids() if covers else {}, [(o.away, o.stray) for o in covers + regions]
        for o in regions:
            o.away = not any(_intersect(o.place, r) for r in rects.values())
            if tuple(o.rect) != tuple(o.place) and not (self._drag and self._drag[0] is o):
                user32.SetWindowPos(o.hwnd, None, *o.place, SWP_NOACTIVATE | SWP_NOZORDER)
        for o in covers:
            now = find_monitor(o.monitor_id, o.monitor_dev, rects, ids)
            o.monitor_dev, r = now or o.monitor_dev, rects.get(now)
            o.away = r is None
            o.stray = o.away and any(_intersect(o.rect, q) for q in rects.values())
            if r and tuple(o.rect) != tuple(r):
                user32.SetWindowPos(o.hwnd, None, r[0], r[1], r[2], r[3],
                                    SWP_NOACTIVATE | SWP_NOZORDER)
        if was != [(o.away, o.stray) for o in covers + regions]:
            self._notify()

    def _add_monitor(self, no=None, how=None):
        """모니터 전체를 덮는 가림. no = 지금의 모니터 번호, how = 저장해 둔 것(그 모니터가 연결되어 있지 않아도 목록에 둔다).
        이미 가린 모니터면 또 만들지 않는다. 그 가림막의 번호를 돌려준다."""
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
            return None
        o = next((v for v in self.overlays.values() if v.full_monitor and not v.special
                  and same_monitor(mid, dev, v.monitor_id, v.monitor_dev)), None)
        new = o is None
        if new:
            name = f"모니터 {no}" if no is not None else "모니터" if how.get("named") else how.get("label") or "모니터"
            o = self.overlays.get(self._add_panel(rect, True, name, oid=how and how.get("id")))
            if o is None:
                return None
            o.full_monitor, o.monitor_dev, o.monitor_id = True, dev, mid
            self._style(o)              # 모니터 전체 가림은 캡처 규칙이 다르다
            self._sync_monitor_covers()
        elif how is None:
            o.enabled, o.last = True, None
        if how is not None:
            self._set_up(o, how, new)
        return o.id

    # ------------------------------------------------- 알림 자리 가리기
    def _sync_notify_corner(self):
        want = bool(self.cfg.get("notify_cover", False))
        if want and self.cfg.get("notify_only_sharing", False):
            want = self._meeting()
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
        elif o:
            r = notify_corner_rect()       # 해상도·작업 표시줄이 바뀌면 따라간다
            if tuple(o.rect) != r and o.locked:
                user32.SetWindowPos(o.hwnd, None, r[0], r[1], r[2], r[3],
                                    SWP_NOACTIVATE | SWP_NOZORDER)
                o.rect = r
        self._sync_toasts()

    def _over_toasts(self):
        """Windows 알림이 뜰 자리를 덮고 있는가."""
        at = toast_rect()
        for o in self.overlays.values():
            if o.kind == "panel" and o.shown and not o.fading_out and o.special != "lab":
                q = _intersect(o.rect, at)
                if q and q[2] * q[3] >= 0.9 * at[2] * at[3]:
                    return True
        return False

    def _sync_toasts(self, want=None):
        """덮어 둔 자리에 뜨는 Windows 알림은 가림막보다 위에 나오므로 알림 창 자체를 숨긴다. 숨긴 프로그램의 알림도 숨길 때는 자리와 상관없이."""
        if want is None:
            want = bool(self._hidden_exes and self.cfg.get("hide_notify", False)) or self._over_toasts()
        if not (want or self._toasts_off):
            return
        if not (self._toast and class_name(self._toast) == CORE_WINDOW):
            self._toast = toast_window()
        if self._toast and toast_faded(self._toast) != want:
            fade_toast(self._toast, want)
        self._toasts_off = want

    @staticmethod
    def _restore_leftover_toasts():
        """지난번에 비정상 종료해서 숨은 채 남은 알림 창을 되돌린다."""
        h = toast_window()
        if h and toast_faded(h):
            fade_toast(h, False)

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

    def _sync_own_hook(self):
        """'창가리기 창 숨기기'를 쓰면, 우리 프로그램이 띄우는 Windows 의 창(파일 고르기, 오른쪽 단추 메뉴)이 뜨는 것을 듣고 캡처에서 뺀다.
        Qt 로 만든 창은 GUI 가 스스로 한다."""
        want = bool(self.cfg.get("hide_own_windows", False)) and not self.remote_now()
        if want == bool(self._own_hook):
            return
        if want:
            self._own_hook = user32.SetWinEventHook(EVENT_OBJECT_CREATE, EVENT_OBJECT_SHOW, None, self._ownproc, MY_PID, 0,
                                                    WINEVENT_OUTOFCONTEXT)
        else:
            user32.UnhookWinEvent(self._own_hook)
            self._own_hook = None

        def one(h, _):
            if user32.IsWindowVisible(h) and window_pid(h) == MY_PID:
                self._own_shown(None, 0, h, 0, 0, 0, 0)
            return True
        user32.EnumWindows(WNDENUMPROC(one), 0)         # 벌써 떠 있는 것도

    def _own_shown(self, _hook, _event, hwnd, id_obj, _child, _thread, _t):
        try:
            if id_obj == 0 and hwnd and user32.GetAncestor(hwnd, GA_ROOT) == hwnd:
                name = class_name(hwnd)
                if not name.startswith("Qt") and name != self.CLASS:
                    user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if self._own_hook else WDA_NONE)
        except Exception:
            log("own window error\n" + traceback.format_exc())

    def _apply_helper_affinity(self):
        hs = [self._hl] + [v[0] for v in self._border.values()] + list(self._handles) + [b.hwnd for b in self._unlock.values()]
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
        if self._sel and user32.IsWindow(self._sel["dim"]):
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
            oid = self._add_panel(rect, self._click_default())
            created = oid is not None
            if created:
                self._set_adjust(self.overlays[oid], True)      # 너무 크게 골랐어도 바로 줄일 수 있게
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
        if on and not self._shield:
            vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
            vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
            h = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TOPMOST
                                       | WS_EX_NOACTIVATE, self.CLASS, "창가리기 고르기", WS_POPUP,
                                       vx, vy, vw, vh, None, None, self.hinst, None)
            user32.SetWindowDisplayAffinity(h, WDA_EXCLUDEFROMCAPTURE)
            user32.SetLayeredWindowAttributes(h, 0, 1, LWA_ALPHA)
            user32.ShowWindow(h, 4)   # SW_SHOWNOACTIVATE
            self._shield = h
        elif not on and self._shield:
            if not final and any(user32.GetAsyncKeyState(k) & 0x8000 for k in (1, 2)):
                # 누른 채 없애면 떼는 신호가 아래 프로그램으로 가 메뉴가 뜬다: 뗄 때 없앤다
                self._shield_closing = True
                self._kick()
                return
            self._shield_closing = False
            user32.DestroyWindow(self._shield)
            self._shield = None

    # ------------------------------------------------- 가림판
    def _add_panel(self, rect, locked=True, label=None, style=None, oid=None):
        """oid = 쓰던 번호(되살릴 때. 그사이 다른 영역이 쓰고 있으면 빈 번호로)."""
        if rect is None:
            mx, my, mw, mh = monitor_rect_at_cursor()
            sc = monitor_dpi_scale(mx + mw // 2, my + mh // 2)
            w, h = round(420 * sc), round(260 * sc)
            rect = (mx + (mw - w) // 2, my + (mh - h) // 2, w, h)
        rect = tuple(int(v) for v in rect)
        if label is None:
            self._region_no += 1
            label = f"영역 {self._region_no}"
        if oid is None or oid >= 0 or oid in self.overlays:
            oid = next(i for i in itertools.count(-1, -1) if i not in self.overlays)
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

    def _add_sized(self, w, h, no=None):
        """크기를 숫자로 정한 영역. 그 모니터 가운데에 두고, 바로 옮길 수 있게 조절을 켠다."""
        mx, my, mw, mh = next((r for n, r, _p in list_monitors() if n == no), None) or monitor_rect_at_cursor()
        oid = self._add_panel((mx + max(0, (mw - w) // 2), my + max(0, (mh - h) // 2), w, h), self._click_default())
        if oid is not None:
            self._set_adjust(self.overlays[oid], True)
        return oid is not None

    # ------------------------------------------------- 실험실의 시험용 영역
    def _set_lab(self, feature, title="", beside=None):
        """시험용 영역을 그 기능으로 만들거나 바꾼다. feature 가 없으면 없앤다. beside = 실험실 창의 자리."""
        o = next((c for c in self.overlays.values() if c.special == "lab"), None)
        if not feature:
            if o is not None:
                self._remove(o.id, notify=False)
            return
        if o is not None and not any(_intersect(o.rect, r) for _n, r, _p in list_monitors()):
            self._remove(o.id, notify=False)        # 있던 모니터가 빠졌다: 보이는 곳에 다시 만든다
            o = None
        if o is None:
            o = self.overlays.get(self._add_panel(beside and self._place_beside(beside), True, "시험용 영역"))
            if o is None:
                return
            o.special, o.hint = "lab", "끌어서 옮기기"
        o.lab, o.note, o.prev_key = feature, f"{o.label} · {title}", None
        o.style = dict(BOSS_PLAIN, decoy_image=decoys.DEFAULT)      # 전체 설정의 투명도·문구 등이 섞이지 않게
        if o.shown:
            self._render(o, o.rect, force=True)
            self._sync_adjust(o)

    def _place_beside(self, rect):
        """시험용 영역의 처음 자리: 실험실 창 옆의 넓은 쪽. 자리가 모자라면 영역을 줄이고, 그래도 안 되면 None(화면 가운데)."""
        x, y, w, h = rect
        mx, my, mw, mh = self._monitor_of(rect)
        sc = monitor_dpi_scale(x + w // 2, y + h // 2)
        gap, tall = round(20 * sc), round(260 * sc)
        left, right = x - mx, mx + mw - x - w
        wide = min(round(420 * sc), max(left, right) - 2 * gap)
        if wide < round(240 * sc):
            return None
        return (x + w + gap if right >= left else x - gap - wide,
                max(my, min(y + round(40 * sc), my + mh - tall - gap)), wide, tall)

    # ------------------------------------------------- 영역의 위치·크기 조절
    # 켜 둔 동안만 영역 둘레에 테두리 창을 겹쳐 마우스를 받는다: 안쪽을 끌면 옮기고 테두리를 끌면 크기가 바뀐다.
    # 영역 자체는 그대로다(클릭 통과, 공유 화면만, 그리는 방식과 얽히지 않게). 테두리와 막대는 캡처에 안 찍힌다.
    def _adjusting(self, o):
        return (o.kind == "panel" and not o.full_monitor and (o.adjust and not o.special or o.special == "lab")
                and not self.panic and o.enabled and o.shown and not o.fading_out and (not o.open or self._outlined(o)))

    def _set_adjust(self, o, on):
        if bool(on) == o.adjust:
            return
        o.adjust = bool(on)
        if on:
            o.adjust_from = tuple(o.place)
            if not o.enabled:           # 꺼 둔 영역은 보이지 않아서 조절할 수 없다
                o.enabled, o.last = True, None
            if o.away:                  # 있던 모니터가 빠졌다: 보이는 곳으로
                mx, my, mw, mh = monitor_rect_at_cursor()
                w, h = min(o.place[2], mw), min(o.place[3], mh)
                self._move_to(o, (mx + (mw - w) // 2, my + (mh - h) // 2, w, h))
                o.away = False
        elif tuple(o.place) != o.adjust_from:
            self._fire("adjusted", (o.id, o.adjust_from))
        self._sync_adjust(o)
        self._notify()

    def _move_to(self, o, rect):
        """영역을 그 자리·크기로."""
        least = round(24 * monitor_dpi_scale(rect[0] + rect[2] // 2, rect[1] + rect[3] // 2))
        o.place = int(rect[0]), int(rect[1]), max(least, int(rect[2])), max(least, int(rect[3]))
        user32.SetWindowPos(o.hwnd, None, *o.place, SWP_NOACTIVATE | SWP_NOZORDER)

    def _handle_window(self, o, title):
        h = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | WS_EX_TOPMOST, self.CLASS, title,
                                   WS_POPUP, 0, 0, 10, 10, None, None, self.hinst, None)
        user32.SetWindowDisplayAffinity(h, self.helper_affinity())
        self._handles[int(h)] = o
        return h

    def _drop_adjust(self, o):
        for ent in (o.frame, o.bar):
            if ent:
                self._handles.pop(int(ent[0]), None)
                user32.DestroyWindow(ent[0])
                if ent[1]:
                    ent[1].free()
        o.frame = o.bar = None
        if self._drag and self._drag[0] is o:
            self._drag = None

    def _sync_adjust(self, o, retop=False):
        """조절하는 중이면 테두리와 막대를 영역에 맞춰 띄우고, 아니면 없앤다."""
        if not self._adjusting(o):
            if o.frame or o.bar:
                self._drop_adjust(o)
            return
        x, y, w, h = o.rect
        dragging = self._drag and self._drag[0] is o
        sc = self._drag[4] if dragging else monitor_dpi_scale(x + w // 2, y + h // 2)      # 끄는 동안 배율이 바뀌면 흔들린다
        m, lab = round(5 * sc), o.special == "lab"
        look = (w, h, sc)
        if o.frame is None:
            o.frame, retop = [self._handle_window(o, "창가리기 영역 테두리"), None, None, None], True
        f = o.frame
        if f[2] != look:
            if f[1] is None or (f[1].w, f[1].h) != (w + 2 * m, h + 2 * m):
                if f[1]:
                    f[1].free()
                f[1] = Dib(w + 2 * m, h + 2 * m)
            adjust.paint_frame(f[1], m, sc, ACCENT, catch=not lab, top=not lab)
            _paint_layered(f[0], f[1], x - m, y - m)
        elif f[3] != (x - m, y - m):
            user32.SetWindowPos(f[0], None, x - m, y - m, 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
        f[2], f[3] = look, (x - m, y - m)

        look = (sc, o.note, o.hint, w) if lab else (sc, o.label, "%d × %d" % (w, h))
        if o.bar is None:
            o.bar, retop = [self._handle_window(o, "창가리기 영역 막대"), None, None, None, None], True
        b = o.bar
        new = b[2] != look
        if new:
            im, done = (title_image(*look), None) if lab else bar_image(*look)
            if b[1]:
                b[1].free()
            b[1], b[2], b[4] = _to_dib(im), look, done
        mx, my, mw, mh = self._monitor_of(o.rect)
        gap = round(7 * sc)
        bx, by = x, y - m - gap - b[1].h
        if by < my:                             # 위에 자리가 없으면 영역 안쪽에
            bx, by = x + gap + m, y + gap + m
        at = (max(mx, min(bx, mx + mw - b[1].w)), max(my, min(by, my + mh - b[1].h)))
        if lab:                                 # 제목 줄은 영역에 붙어 있다
            at = (x, y - b[1].h if y - b[1].h >= my else max(y, my))
        if new:
            _paint_layered(b[0], b[1], *at)
        elif at != b[3]:
            user32.SetWindowPos(b[0], None, at[0], at[1], 0, 0, SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOZORDER)
        b[3] = at
        if retop:
            for ent in (f, b):
                user32.SetWindowPos(ent[0], HWND_TOPMOST, 0, 0, 0, 0, KEEP_POS)
                user32.ShowWindow(ent[0], 4)        # SW_SHOWNOACTIVATE

    @staticmethod
    def _monitor_of(rect):
        """그 사각형이 가장 많이 걸친 모니터."""
        def shared(r):
            q = _intersect(rect, r)
            return q[2] * q[3] if q else 0
        return max((r for _n, r, _p in list_monitors()), key=shared, default=tuple(rect))

    def _handle_part(self, o, hwnd):
        """마우스 아래가 무엇인가: 잡을 곳(adjust.part_at) 또는 "done"([완료] 단추)."""
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        if o.bar and hwnd == o.bar[0]:
            return "done" if o.bar[4] is not None and pt.x - o.bar[3][0] >= o.bar[4] else adjust.MOVE
        x, y, w, h = o.rect
        return adjust.part_at(pt.x - x, pt.y - y, w, h, round(9 * o.frame[2][2]))

    CURSORS = {(0, 0): 32646, (1, 0): 32644, (0, 1): 32645, (1, 1): 32642, (1, -1): 32643}     # 옮기기, 가로, 세로, 두 대각선

    def _handle_proc(self, o, hwnd, msg, wp, lp):
        """조절하는 동안의 테두리와 막대가 받는 것."""
        if msg == WM_MOUSEACTIVATE:
            return MA_NOACTIVATE
        if msg == WM_NCHITTEST:
            return HTCLIENT
        if msg == WM_SETCURSOR:
            part = self._drag[1] if self._drag else self._handle_part(o, hwnd)
            if part == "done":
                no = 32649                      # 손 모양
            else:
                no = self.CURSORS.get(part) or self.CURSORS[(-part[0], -part[1])]
            user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(no)))
            return 1
        if msg == WM_LBUTTONDOWN:
            part, now, last = self._handle_part(o, hwnd), time.monotonic(), self._drag_last
            if part == "done" or last[0] is o and now - last[1] < 0.4 and o.adjust:       # 두 번 누르면 끝낸다
                self._drag_last = (None, 0.0)
                self._drag = (o, "done", None, None, o.frame[2][2])
            else:
                pt = wt.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                self._drag_last = (o, now)
                self._drag, self._drag_slow = (o, part, (pt.x, pt.y), tuple(o.rect), o.frame[2][2]), 0
            user32.SetCapture(hwnd)
            return 0
        if msg == WM_MOUSEMOVE:
            if self._drag and self._drag[0] is o and time.perf_counter() >= self._drag_rest:
                self._drag_step()
            return 0
        if msg in (WM_LBUTTONUP, WM_CAPTURECHANGED):
            if msg == WM_LBUTTONUP:
                self._drag_step()
            drag, self._drag = self._drag, None
            if drag:
                if msg == WM_LBUTTONUP:
                    user32.ReleaseCapture()
                if drag[1] != "done":
                    self._sync_adjust(o)
                    self._notify()
                elif msg == WM_LBUTTONUP:
                    self._set_adjust(o, False)
            return 0
        if msg in (0x204, 0xA4):                # 오른쪽 단추를 누름: 뗄 때 메뉴를 띄운다
            return 0
        if msg in (WM_RBUTTONUP, 0x7B):
            if not o.special:
                self._panel_menu(o)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wp, lp)

    def _drag_step(self):
        """끄는 영역을 마우스가 있는 데로. 그리는 데 걸린 만큼 쉬어서 그 사이 다른 가림막도 돌본다(쉬는 동안의 움직임은 _tick 이나 놓을 때 맞춘다)."""
        if self._drag and self._drag[1] != "done" and not self._drawing:
            t0 = time.perf_counter()
            self._drag_to(*self._drag)
            now = time.perf_counter()
            self._drag_rest = now + min(0.03, (now - t0) / 2)
            self._drag_slow += now - t0 > 0.04

    def _drag_to(self, o, part, start, rect, sc):
        pt = wt.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        dx, dy = pt.x - start[0], pt.y - start[1]
        if abs(dx) + abs(dy) > 4:
            self._drag_last = (None, 0.0)       # 끌었으면 두 번 누른 것으로 치지 않는다
        screens = [r for _n, r, _p in list_monitors()]
        new = adjust.dragged(rect, part, dx, dy, round(24 * sc), [v for r in screens for v in (r[0], r[0] + r[2])],
                             [v for r in screens for v in (r[1], r[1] + r[3])], round(7 * sc))
        if new == tuple(o.rect):
            return
        o.place = new
        if part == adjust.MOVE:
            o.hint = ""                         # 옮기는 법을 알았다
        if self._views(o) or self._drag_slow > 2:       # 그리기가 느릴 만큼 크면 자리부터 옮긴다
            user32.SetWindowPos(o.hwnd, None, *new, SWP_NOACTIVATE | SWP_NOZORDER)
            return
        # 창만 먼저 옮기면 지난 자리의 그림이 따라왔다가 제자리로 돌아가 떨린다: 새 자리의 그림을 그려 자리와 한 번에 바꾼다
        resized = new[2:] != tuple(o.rect[2:])
        o.rect, o.last = new, None
        self._render(o, new, force=resized)
        if window_rect(o.hwnd) != new:          # 그림이 그대로라 다시 그리지 않았으면 자리만
            user32.SetWindowPos(o.hwnd, None, *new, SWP_NOACTIVATE | SWP_NOZORDER)
        self._sync_adjust(o)
        self._kick()

    def _set_panel_locked(self, o, locked):
        o.locked = bool(locked)
        self._style(o)
        self._notify()

    def _panel_menu(self, o):
        m = user32.CreatePopupMenu()
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if o.adjust else 0), 3, "위치·크기 조절")
        user32.AppendMenuW(m, MF_STRING | (MF_CHECKED if o.locked else 0), 1, "가려도 클릭 가능")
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
            self._set_adjust(o, not o.adjust)
        elif cmd == 1:
            self._set_panel_locked(o, not o.locked)
        elif cmd == 2:
            # 화면(GUI)이 "정말 없앨까요?"를 묻고, 되돌리기 기록을 남긴 뒤 remove 를 보낸다
            if self.on_event:
                self._fire("remove_request", o.id)
            else:
                self._remove(o.id, notify=False)
                self._notify()

    # ------------------------------------------------- 창 프로시저
    def _name_windows(self):
        """우리 이름을 감추면 엔진 창의 제목도 비운다(제목이 있는 창은 공유할 창을 고르는 목록에 나올 수 있다)."""
        hide = self.cfg.get("own_name", "off") != "off"

        def one(h, _):
            if _own_helper(h) and hide == bool(window_text(h)):
                user32.SetWindowTextW(h, "" if hide else "창가리기")
            return True
        user32.EnumThreadWindows(self.tid, WNDENUMPROC(one), 0)
        for o in self.overlays.values():        # 우리 창을 가리며 제목도 바꿔 두었으면, 나중에 되돌릴 제목에도 이름을 남기지 않는다
            if hide and "창가리기" in (o.orig_title or "") and window_pid(o.target) == MY_PID:
                o.orig_title = window_text(o.target)

    def _proc(self, hwnd, msg, wp, lp):
        try:
            if msg == 0x1 and self.cfg.get("own_name", "off") != "off":      # WM_CREATE
                user32.SetWindowTextW(hwnd, "")
            if hwnd == self.msgwnd:
                if msg == WM_APP:
                    self._drain()
                    return 0
                if msg == WM_TIMER and wp == GUARD_TIMER:
                    self._watch_previews()
                    return 0
                if msg == WM_TIMER:
                    if wp == 2:
                        self._moving_step()
                    else:
                        self._tick()
                    return 0
                if msg == 0x2B1:   # WM_WTSSESSION_CHANGE
                    if self.cfg.get("lock_cover", False) and wp in (0x7, 0x8):      # 잠김, 풀림
                        self._lock_hold = time.monotonic() if wp == 0x8 else -1.0
                        self._check_idle()
                        self._sync_curtains()       # 잠긴 사이 모니터가 달라졌을 수 있다
                    return 0
                if msg == WM_HOTKEY:
                    if wp == 6 or wp > LIST_HK:
                        self._fire("list_hotkey", None if wp == 6 else wp - LIST_HK)
                    elif wp == 5:
                        self._set_vanish(not self.vanished)
                    elif wp == 7:
                        self._press("mouse_do")
                    elif wp == 2:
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
                if msg in (WM_RBUTTONUP, WM_CLOSE) or (msg == WM_KEYDOWN and wp == VK_ESCAPE):
                    self._end_select(False)
                    return 0
                if msg == WM_CAPTURECHANGED and time.monotonic() - s["t0"] > 0.3:
                    self._end_select(False)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            at = next((r for r, b in self._unlock.items() if hwnd and hwnd == b.hwnd), None)
            if at:
                if msg == WM_SETCURSOR:
                    user32.SetCursor(user32.LoadCursorW(None, ctypes.c_void_p(32649)))  # 손 모양
                    return 1
                if msg == WM_MOUSEACTIVATE:
                    return MA_NOACTIVATE
                if msg == WM_NCHITTEST:
                    return HTCLIENT
                if msg == WM_LBUTTONUP:
                    self._unlock_all(at)
                    return 0
                return user32.DefWindowProcW(hwnd, msg, wp, lp)
            if hwnd and hwnd == self._shield:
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
            held = self._handles.get(int(hwnd)) if hwnd else None
            if held is not None:
                return self._handle_proc(held, hwnd, msg, wp, lp)
            o = self._by_hwnd.get(int(hwnd)) if hwnd else None
            if msg == 0x7E:         # WM_DISPLAYCHANGE: 해상도나 모니터가 바뀌면 1초 주기를 기다리지 않는다
                self._last_scan = 0.0
                self._kick()
            if msg == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            if msg == WM_CLOSE:         # 보스 키 화면에서 Alt+F4
                return 0
            if msg == WM_SETCURSOR and o and o.special == "panic":
                user32.SetCursor(None if self._hides_pointer(o) else user32.LoadCursorW(None, ctypes.c_void_p(IDC_ARROW)))
                return 1
            if msg == WM_NCHITTEST:
                return HTCLIENT  # 클릭 통과가 꺼져 있을 때는 클릭을 막는다(켜져 있으면 창 모양 때문에 여기로 오지 않는다)
            if o and o.kind == "panel":
                if msg == 0x117 and self._own_hook:         # WM_INITMENUPOPUP: 메뉴가 곧 나타난다
                    m = user32.FindWindowExW(None, None, "#32768", None)
                    while m:
                        if window_pid(m) == MY_PID:
                            self._own_shown(None, 0, m, 0, 0, 0, 0)
                        m = user32.FindWindowExW(None, m, "#32768", None)
                    return 0
                if msg == 0x204:            # 오른쪽 단추를 누름: 뗄 때 메뉴를 띄운다
                    return 0
                if msg in (WM_RBUTTONUP, 0x7B):   # 0x7B = WM_CONTEXTMENU
                    if not o.special and not o.full_monitor:
                        self._panel_menu(o)
                    return 0
                if msg == WM_WINDOWPOSCHANGED:
                    wp_ = ctypes.cast(lp, ctypes.POINTER(WINDOWPOS)).contents
                    if not (wp_.flags & SWP_NOMOVE and wp_.flags & SWP_NOSIZE):
                        r = window_rect(hwnd)
                        if r[2] > 0 and r[3] > 0 and r != o.rect:
                            resized = (r[2], r[3]) != tuple(o.rect[2:])
                            o.rect = r
                            o.last = None
                            if resized and o.shown and not self._drawing:
                                self._render(o, r, force=True)
                            self._sync_adjust(o)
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
                    if self._hide_popup(int(hwnd)):
                        return
                    self._there.setdefault(int(hwnd), time.monotonic())
                    if self.closed and self._reopen(int(hwnd)):
                        self.sync_all()
                        self._kick()
                        self._notify()
                    self._auto_soon()
                    if class_name(hwnd) in SHELL_VIEWS and window_pid(hwnd) == window_pid(user32.FindWindowExW(None, None, TASKBARS[0], None)):
                        self._shell_views.add(int(hwnd))
                        self._watch_previews()
                        self._sync_previews()
                    if int(hwnd) not in self.overlays:
                        self._owned_shown(int(hwnd))
                    if self._toasts_off and class_name(hwnd) == CORE_WINDOW:
                        self._sync_toasts()
                    over = self.panic or self._on_panel(int(hwnd))
                    if over or self._peeking and self.cfg.get("capture_only_all", False):
                        self._last_top = 0.0        # 영역이나 화면 전체 가림 위로 뜬 창을 바로 덮는다
                    if over or int(hwnd) in self.overlays or int(hwnd) in self._popups or self._peeking:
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

    def _on_panel(self, hwnd):
        """'항상 위' 창이 영역이나 모니터 전체 가림의 자리에 있는가."""
        return _topmost(hwnd) and any(o.kind == "panel" and o.shown and _intersect(o.rect, window_rect(hwnd)) for o in self.overlays.values())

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

    BY_ID = {"set_up", "toggle", "enable", "remove", "rename", "style", "lock", "in_use", "spot", "boss", "hide", "own_title", "adjust", "rect", "aim"}     # 목록의 번호를 받는 명령

    def _drain_once(self):
        changed = False
        while True:
            try:
                cmd = self.cmds.get_nowait()
            except queue.Empty:
                break
            op = cmd[0]
            try:
                if op in self.BY_ID:
                    cmd = (op, self._now(cmd[1]), *cmd[2:])
                if op == "add":
                    if self._pick(int(cmd[1]), cmd[2]):
                        self.overlays[int(cmd[1])].auto, changed = None, True       # 직접 골랐다
                elif op == "rule_gone":
                    self._rule_gone(cmd[1], cmd[2])
                    changed = True
                elif op == "restore":
                    i = self._restore(cmd[1])
                    changed |= i is not None
                    if i in self.overlays and cmd[1]["kind"] == "window" and "auto" not in cmd[1]:     # 까닭을 적지 않던 판이 적은 것
                        self.overlays[i].auto = self._rule_of(i)
                elif op == "swap":
                    self._swap(*cmd[1:])
                    changed = True
                elif op == "note":
                    self._note(*cmd[1:])
                elif op == "undo":
                    self._revert(cmd[1]["before"], cmd[1]["after"], cmd[1].get("aim"))
                    changed = True
                elif op == "set_up":
                    if self._find(cmd[1]):
                        self._set_up(self._find(cmd[1]), cmd[2])
                        changed = True
                elif op in ("toggle", "enable"):
                    o = self._find(cmd[1])
                    if o:
                        self._share_on.discard(cmd[1])  # 직접 켜고 끈 것은 회의가 끝나거나 자리에 돌아와도 그대로 둔다
                        self._away_on.discard(cmd[1])
                        o.enabled = (not o.enabled) if op == "toggle" else bool(cmd[2])
                        o.last = None
                        changed = True
                elif op == "remove":
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "window":
                        self._dismissed.add(int(cmd[1]))
                    self._remove(cmd[1], notify=False)
                    self._forget(cmd[1])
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
                elif op == "own_name":
                    self._name_windows()
                elif op == "highlight":
                    self._highlight(cmd[1])
                elif op == "add_panel":
                    changed |= self._restore(dict(zip(("rect", "locked", "label", "style", "enabled"), cmd[1:]),
                                                  kind="panel")) is not None
                elif op == "decoy":         # 부탁한 위장 화면을 다 그렸다
                    o = self.overlays.get(cmd[1])
                    if o and o.shown:
                        self._render(o, self._rect_of(o))
                elif op == "add_sized":     # 크기를 숫자로 정한 영역(가로, 세로, 모니터 번호)
                    changed |= self._add_sized(*cmd[1:])
                elif op == "select_region":
                    self._begin_select()
                elif op == "style":     # 가림막별 모양(dict) / None = 전체 설정 따르기
                    o = self._find(cmd[1])
                    if o:
                        o.style = dict(cmd[2]) if cmd[2] else None
                        o.prev_key = None
                        if o.shown:
                            self._render(o, self._rect_of(o), force=True)
                        changed = True
                elif op == "add_monitor":   # 모니터 전체를 덮는 고정 가림판
                    changed |= self._add_monitor(cmd[1]) is not None
                elif op == "lab_panel":
                    self._set_lab(*cmd[1:])
                    changed = True
                elif op == "aim":           # 이 항목이 가릴 창을 바꾼다
                    o = self._find(cmd[1])
                    changed |= bool(o) and self._retarget(o, int(cmd[2]))
                elif op == "rename":        # 목록에 보이는 이름 바꾸기
                    o = self._find(cmd[1])
                    name = (cmd[2] or "").strip()
                    if o and name:
                        o.rename(name)
                        changed = True
                elif op == "ready":
                    self._ready = changed = True
                    self._note_windows()
                    self._ready_t = time.monotonic()
                    self._watch_new()
                    if self.cfg.get("cover_mode") == "decoy" or self.cfg.get("panic_hotkey"):
                        t = threading.Timer(5, self._decoys.warm)
                        t.daemon = True
                        t.start()
                elif op == "watch":
                    self._stage("remote", self._scan_remote)
                    self._stage("share", self._scan_share_apps)
                elif op == "list":          # 다른 목록으로
                    self._switch(*cmd[1:])
                    changed = True
                elif op == "list_is":       # 지금 있는 것이 이 번호의 목록이다(초기화, 되돌리기)
                    self.list_id = cmd[1]
                elif op == "vanish":
                    self._set_vanish(not self.vanished, trying=True)
                elif op == "press":         # 플로팅 버튼
                    self._press("float_do")
                elif op == "hide":          # 창 하나를 바로 숨기거나 다시 보인다
                    o = self._find(cmd[1])
                    if o and o.kind == "window" and not o.closed:
                        o.hid, o.last = bool(cmd[2]), None
                        changed = True
                elif op == "boss":          # 보스 키로 함께 숨길 창인가
                    o = self._find(cmd[1])
                    if o:
                        o.boss = bool(cmd[2])
                        changed = True
                elif op == "panic":
                    self._set_panic(not self.panic, trying=True)
                elif op == "reopened":
                    self._reopened()
                elif op == "release_lock":
                    self.release_lock_hold()
                    changed = True
                elif op == "shield":
                    self._set_shield(bool(cmd[1]), owner=cmd[2] if len(cmd) > 2 else None)
                elif op == "adjust":        # 영역의 위치·크기 조절 켜기/끄기
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "panel" and not o.full_monitor:
                        self._set_adjust(o, bool(cmd[2]))
                elif op == "rect":          # 영역의 자리와 크기
                    o = self.overlays.get(cmd[1])
                    if o and o.kind == "panel" and not o.full_monitor:
                        self._move_to(o, cmd[2])
                        changed = True
                elif op == "lock":          # 클릭 통과 켜기/끄기 (가림막마다)
                    o = self._find(cmd[1])
                    if o and o.kind == "panel":
                        o.locked = bool(cmd[2])
                        self._style(o)
                        changed = True
                    elif o:
                        o.click = bool(cmd[2])
                        self._style(o)
                        changed = True
                elif op == "in_use":        # 쓰는 동안에는 보이기(None = 설정을 따름)
                    o = self._find(cmd[1])
                    if o and o.kind == "window":
                        o.in_use = cmd[2]
                        changed = True
                elif op == "spot":          # 마우스 주변만 보기(None = 설정을 따름)
                    o = self._find(cmd[1])
                    if o:
                        o.spot = cmd[2]
                        o.prev_key = None
                        if o.shown:
                            self._render(o, self._rect_of(o), force=True)
                        changed = True
                elif op == "own_title":
                    o = self._find(cmd[1])
                    if o and o.kind == "window":
                        o.own_title = cmd[2]
                        self._sync_title(o)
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

    def _find(self, i):
        """목록에 있는 것(닫힌 창까지)."""
        return self.overlays.get(i) or self.closed.get(i)

    def _now(self, i):
        """명령을 보내는 사이에 그 창이 닫히거나 다시 열려 번호가 바뀌었으면 지금의 번호."""
        if self._find(i) or not i or i < 0:
            return i
        return next((o.id for o in (*self.closed.values(), *self.overlays.values()) if i in (o.old, o.uid << 40)), i)

    def _click_default(self):
        """새로 만드는 가림막이 클릭을 통과시키는가(설정의 '가려도 클릭 가능'). 만든 뒤에는 저마다 바꾼다."""
        return bool(self.cfg.get("click_through", True))

    def _click_through(self, o):
        """이 가림막이 클릭을 아래로 통과시키는가."""
        return bool(o.locked if o.kind == "panel" else o.click)

    def _style(self, o, hwnd=None):
        """hwnd: 바꿀 창(기본 o.hwnd). GPU 가림막 창은 만들 때만 정해지는 WS_EX_NOREDIRECTIONBITMAP 을
        그대로 둔다(LAYERED 도 함께 둔다: LAYERED+TRANSPARENT 여야 클릭이 다른 프로세스 창으로 통과한다)."""
        hwnd = hwnd or o.hwnd
        if o.closed:
            return
        cur = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        gpu_wnd = bool(cur & WS_EX_NOREDIRECTIONBITMAP)
        ex = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_LAYERED | (WS_EX_NOREDIRECTIONBITMAP if gpu_wnd else 0)
        if o.kind == "panel":
            ex |= WS_EX_TOPMOST
        if self._transparent(o):
            ex |= WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, (cur & WS_EX_TOPMOST) | ex)
        if o.kind == "panel":
            self._stay(hwnd)
        # 화면 방식에서는 가림막이 캡처에 안 잡혀야 흐린 화면을 또 흐리게 하지 않는다.
        aff = WDA_NONE if self._in_capture(o) else WDA_EXCLUDEFROMCAPTURE
        if not user32.SetWindowDisplayAffinity(hwnd, aff):
            log(f"SetWindowDisplayAffinity failed {ctypes.get_last_error()}")
        o.capture_ok = True

    # ------------------------------------------------- 목록을 통째로 바꾸기 · 되돌리기
    def _own_rows(self):
        """사용자가 가린 것들. 알림 자리·보스 키처럼 저절로 생긴 것은 뺀다."""
        return [r for r in self.snapshot_ex() if not r["special"]]

    def _swap(self, rows, regions=False):
        """목록을 rows 로 바꾼다(프리셋, 초기화, 가져오기). regions = 영역만. 이미 있는 것은 그것을 고친다(뺐다 넣으면 그 사이에 드러난다)."""
        left = {t["id"]: t for t in self._own_rows() if not regions or is_region(t)}
        if not regions:
            self._was_on, self._was_before = set(), set()
        for r in rows:
            same = [t for t in left.values() if is_region(r) and is_region(t) and list(t["rect"]) == list(r["rect"])]
            t = min(same, key=lambda t: t["label"] != r.get("label"), default={})
            left.pop(self._restore(r, t.get("id")), None)
        self._let_go(left)

    def _note(self, e, key, uid=None, old=None):
        """되돌리기 기록 e 에 지금의 목록을 적는다. uid = 그것 하나만, old = 그것을 바꾸기 전의 값들."""
        if key == "after":              # 바뀐 설정 때문에 저절로 켜지고 꺼지고 더해지는 것까지 그 일로 친다
            self._scan_share_apps()
            self._scan_auto_apps()
        e[key] = [r for r in self._own_rows() if uid in (None, r["uid"])]
        if old:
            e["before"] = [dict(r, **old) for r in e[key]]

    def _revert(self, before, after, aimed=None):
        """되돌리기: before 에서 after 로 바뀐 것만 되돌린다. 그 뒤에 또 달라진 것은 그대로 둔다(그때 들어온 것을 꺼 두었으면 뺀다).
        aimed = 가릴 창을 바꾼 항목: 먼저 바꾸기 전의 창으로 돌려놓는다."""
        old, cur = (next((r for r in rows if r["uid"] == aimed), None) for rows in (before, self._own_rows()))
        if old and cur:
            self._remove(cur["id"], notify=False)
            self._forget(cur["id"])
            self._restore(dict(cur, **{k: old.get(k) for k in AIM}, **({} if cur.get("named") else {"label": old["label"]})))
        was, then, now = ({r["uid"]: r for r in rows} for rows in (before, after, self._own_rows()))
        for i, r in was.items():
            if i in then and i in now:
                old, new, cur = chosen(r), chosen(then[i]), chosen(now[i])
                how = {k: v for k, v in old.items() if v != new[k] == cur[k]}
                if how:
                    self._set_up(self._find(now[i]["id"]), how)
            elif i not in then and i not in now and not any(       # 그 뒤에 다시 가렸으면 그대로
                    same_window(r, t) if r["kind"] == "window" else is_monitor(r) and is_monitor(t) and same_monitor(
                        r["monitor_id"], r["monitor_dev"], t["monitor_id"], t["monitor_dev"])
                    for j, t in now.items() if r["kind"] != "window" or j not in was and j not in then):
                self._restore(r)
        self._let_go([now[i]["id"] for i, r in then.items() if i not in was and i in now
                      and (not now[i]["enabled"] or chosen(r) == chosen(now[i]))])

    def _let_go(self, ids):
        """목록에서 빼되 '항상 가릴' 창은 켜서 남긴다(빼도 곧 다시 가리게 된다). 새로 가릴 것이 다 나타난 뒤에 뺀다(잠깐 드러나지 않게)."""
        if ids:
            self.sync_all()
        for i in ids:
            if i in self.closed:
                self._forget(i)
            elif i in self.overlays and i > 0 and self._ruled(i):
                self._set_up(self.overlays[i], {"enabled": True})
            else:
                self._remove(i, notify=False)

    def _restore(self, how, at=None):
        """저장해 둔 대상 하나를 그 모습대로 되살리고 그 번호를 돌려준다(다시 켰을 때, 되돌리기, 프리셋). how = snapshot_ex 나 covers_state 의
        한 줄. 이미 가리는 창·모니터면 그것을 바꾼다. at = 새로 만들지 않고 바꿀 영역의 번호."""
        how = dict({"enabled": True, "style": None, "label": None, "named": False, "in_use": None, "spot": None, "boss": True, "hid": False, "own_title": None}, **how)
        if how["kind"] == "window":
            h = int(how["id"])
            if not window_open(how):
                return self._keep(how) if not how.get("out") and self.keeps(how) else None
            if how.get("out"):          # 사용자가 목록에서 뺀 창: 저절로 다시 가리지 않게
                self._dismissed.add(h)
                return None
            self._dismissed.discard(h)
            return h if self._add(h, how=how) else None
        if is_monitor(how):
            return self._add_monitor(how=how)
        label, locked = how.get("label") or "", how.get("locked")
        if label.startswith("영역 "):
            self._region_no = max(self._region_no, _num(label))
        elif re.fullmatch(r"가림판 \d+", label):
            label = ""                  # 예전 이름: '영역 N'으로 바꿔 부른다
        how["label"] = label
        o = self.overlays.get(at) or self.overlays.get(self._add_panel(
            how.get("rect"), self._click_default() if locked is None else bool(locked), label or None, oid=how.get("id")))
        if o is None:
            return None
        self._set_up(o, how, at is None)
        return o.id

    def _set_up(self, o, how, new=False):
        """이 가림막을 how 에 든 값대로(들어 있지 않은 것은 그대로 둔다). new = 방금 만들었다."""
        if how.get("enabled") is not None:
            on = bool(how["enabled"]) and not how.get("by_share")
            self._share_on.discard(o.id)
            self._away_on.discard(o.id)
            # 꺼 두었던 것도 방송·회의가 끝날 때까지는 가린다. 회의 중인지 아직 모르면, 가리고 있던 것은 알게 될 때까지 가린다
            if not on and not o.closed and self.cfg.get("share_auto", False) and (
                    o.enabled or how.get("by_share") if self.sharing else o.enabled and not new and self._share_now != ""):
                on = True
                self._share_on.add(o.id)
            o.enabled = on
        if "style" in how:
            o.style = dict(how["style"]) if how["style"] else None
        if "spot" in how:
            o.spot = how["spot"] if isinstance(how["spot"], bool) else None
        o.last = o.prev_key = None
        o.uid = how.get("uid") or o.uid
        if "was" in how:
            for ids in (self._was_on, self._was_before):
                (ids.add if how["was"] else ids.discard)(o.id)
        if "label" in how:
            if o.kind == "window" or o.full_monitor:
                o.rename(how["label"] if how.get("named", True) else None)
            elif how["label"]:
                o.rename(how["label"])
        if o.kind == "window":
            if "in_use" in how:
                o.in_use = how["in_use"]
            if "boss" in how:
                o.boss = how["boss"] is not False
            if "hid" in how:
                o.hid = how["hid"] is True
            if "own_title" in how:
                o.own_title = how["own_title"]
            if "auto" in how:
                o.auto = how["auto"]
            if how.get("locked") is not None:
                o.click = bool(how["locked"])
                self._style(o)
        elif not o.full_monitor:
            if how.get("locked") is not None and o.locked != bool(how["locked"]):
                o.locked = bool(how["locked"])
                self._style(o)
            if how.get("rect") and tuple(how["rect"]) != tuple(o.rect):
                self._move_to(o, how["rect"])
        if o.shown and o.enabled:
            self._render(o, self._rect_of(o), force=True)

    def _add(self, target, label=None, parent=None, how=None):
        target = int(target)
        if target in self.overlays:
            o = self.overlays[target]
            if o.special == "vanish":       # 숨겨 둔 사이에 목록에 넣었다
                o.special = None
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
        o.click = self._click_default()         # (대화상자는 띄운 창을 따른다: _follow_parent)
        self._style(o)
        o.who = window_who(target)
        if parent is None:
            o.trace = recall.Trace(self.cfg["salt"], (how or {}).get("trace"), app_path(target))
            o.trace.see(self.title_of(target))
        if how:
            self._set_up(o, how, True)
        there = restored_rect(target) if user32.IsIconic(target) else None
        if there:                   # 처음 열 때도 나타나기 전에 덮게
            o.home = self.cover_rect(target, there), there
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
        """final=True 는 끝낼 때: 제목 되돌리기는 _shutdown_restore 가 이미 했다."""
        with self.lock:
            o = self.overlays.pop(oid, None)
        if not o:
            return
        for ids in (self._was_on, self._was_hid, self._was_before, self._share_on, self._away_on):    # 영역은 빈 번호를 다시 쓴다
            ids.discard(oid)
        for h in [h for h, c in self.overlays.items() if c.parent == oid]:
            self._remove(h, notify=False, final=final)
        if not final:
            self._restore_title(o)
            if o.kind == "window":
                self._faces.undress(o.target)
        if o.kind == "window":
            self._unveil(o)
        self._decoys.forget(oid)
        if o.hook_pid is not None:
            self._unhook_pid(o.hook_pid)
            o.hook_pid = None
        self._drop_adjust(o)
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
        """사라질 때 서서히 사라지게 할 것인가(통째로 열려 있었으면 가림막이 안 보이니 바로 없앤다). 최소화되거나 숨은 창의 것도 바로:
        옅어진 그림이 남아 있으면 창이 다시 나타날 때 내용이 비친다."""
        t = o.target
        return (o.shown and not o.blank and self.cfg.get("fade", True) and o.alpha > 0.0 and not (o.peek and o.peek.alpha >= 1.0)
                and (t is None or bool(user32.IsWindowVisible(t)) and not user32.IsIconic(t)))

    def _destroy(self, o):
        if o.gpu:
            o.gpu.destroy()
            o.gpu = None
        if o.hwnd:
            user32.DestroyWindow(o.hwnd)
        self._drop_views(o)         # 가림막보다 나중에: 연 채로 지울 때 가림막이 잠깐 비치지 않게
        self._drop_gather(o)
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
        gone = self._gone(o)
        if gone:
            st["cover_mode"] = "hide"
            if gone == "boss":
                st["hide_bar"] = True
        if st["cover_mode"] == "hide" and (o.kind != "window" or o.veil_bad):      # 영역에는 숨길 창이 없다
            st["cover_mode"] = "blur"
        if self.away == "solid" and o.special != "panic" and st["cover_mode"] != "hide":      # 자리 비움: 무조건 단색으로
            st.update(cover_mode="solid", opacity=100, cover_text="")
        return st

    def _rect_of(self, o):
        return o.rect if o.kind == "panel" else self.cover_rect(o.target)

    # ------------------------------------------------- 위치 맞추기
    def sync_all(self):
        gone = [t for t, o in list(self.overlays.items())
                if o.kind == "window" and not user32.IsWindow(t)]
        for t in gone:
            self._shut(t)
        now = self._pass = time.monotonic()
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
                    if o.id in self._border:        # 틱을 기다리지 않고 가림막과 함께 옮긴다
                        self._fit_border(o.id, o)
            except Exception:
                log("sync error\n" + traceback.format_exc())
        self._leave_step()
        self._peeking = any(o.open for o in self.overlays.values())
        if self._lifted:
            self._settle()
        if gone:
            self._notify()

    def _hide(self, o):
        self._drop_adjust(o)
        if o.adjust and not o.enabled:
            self._set_adjust(o, False)      # 꺼 둔 영역은 조절도 끝낸다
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
        if o.parked and o.peek:         # 최소화한 동안에는 남겨 둔다: 다시 열 때 바로 함께 나타나게
            self._drop_lens(o)
            self._drop_mirror(o)
            o.peek.alpha = 1.0
            user32.ShowWindow(o.peek.hwnd, 0)
        else:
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
        """내용을 받아 그리는 동안 원본이 비치지 않게 먼저 덮을 그림: 지난 그림을 그 크기로 늘린 것, 없으면 회색."""
        x, y, w, h = rect
        old = o.big
        if old is None or (old.w, old.h) != (w, h):
            o.big = Dib(w, h)
            im = QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32)
            if old is None:
                im.fill(QColor(128, 128, 128))
            else:
                last = QImage(old.buffer(), old.w, old.h, old.w * 4, QImage.Format_RGB32)
                p = QPainter(im)
                p.drawImage(QRect(0, 0, w, h), last)
                p.end()
                old.free()
        self._update_layered(o, x, y, w, h)

    def _sync_panel(self, o, retop):
        how = self._how(o) if o.enabled and not o.stray else "hide"
        o.open = how == "open"
        if how == "hide":
            self._hide(o)
            return
        self._fade_in(o)
        if not o.shown or retop:        # 다른 '항상 위' 창이 올라와도 가림판이 맨 위에 있게
            ref = self._panel_ref(o) if o.open and self._only_shared(o) else HWND_TOPMOST
            if not o.shown:
                self._cover_first(o, o.rect)
            if o.open:
                self._sync_peek(o, o.rect, ref)     # 이제 덮일 창도 미리 비춰 둔다
            if not o.shown:
                self._place_low(o, ref, o.rect, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER)
                o.shown = True
                o.last = tuple(o.rect)
                self._render(o, o.rect, force=True)
            else:
                if o.frame and ref is HWND_TOPMOST:     # 테두리와 막대부터 올리고 그 아래로: 잠깐이라도 덮으면 깜빡인다
                    self._sync_adjust(o, True)
                    ref, retop = wt.HWND(o.frame[0]) if o.frame else ref, False
                self._place_low(o, ref)
        self._sync_adjust(o, retop)

    def _cover_home(self, o):
        """복원하는 창이 나타나기 전에 돌아갈 자리를 먼저 덮는다. 나타난 뒤에 덮으면 한 장면이 보일 수 있다.
        창의 테두리(frame_rect)나 놓인 자리를 물으면 복원이 끝날 때까지 기다리게 되므로 여기서는 묻지 않는다."""
        if o.home is None:
            return
        rect, full = o.home
        self._fade_in(o)
        if o.gpu is None:
            if o.thin or o.big is None or (o.big.w, o.big.h) != rect[2:]:
                self._cover_first(o, rect)
        elif o.thin or (o.gpu.params.cover_w, o.gpu.params.cover_h) != rect[2:]:
            self._render(o, rect, force=True)
        if o.peek and (not o.open or self._guarding and self._icon_only(o.target)):
            self._drop_peek(o)
        self._place(o, HWND_TOPMOST, rect, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER)
        o.shown = True
        o.last = (*rect, "home", False)
        if o.open and o.peek is None:
            self._sync_peek(o, rect, at={o.target: full})

    def _sync(self, o):
        t = o.target
        self._sync_veil(o)
        how = "hide"
        if self._on(o) and user32.IsWindowVisible(t) and not user32.IsIconic(t) and not is_cloaked(t):
            how = self._how(o)
        o.open = how == "open"
        if how == "hide":
            o.parked = window_rect(t) if user32.IsIconic(t) else None
            self._hide(o)
            return
        if o.parked:
            # 복원하는 중이다. 아직 최소화된 자리에 있으면 따라가지 않는다: 정작 제자리로 갔을 때 늦는다
            still, now = o.parked == window_rect(t), time.monotonic()
            if not (o.last and o.last[4:] == ("home", False)):
                o.home_t = now
                self._cover_home(o)
            if still and now - o.home_t < 0.5:
                return
            o.parked = None
        self._fade_in(o)
        self._sync_corners(o)
        full = frame_rect(t)
        x, y, w, h = self.cover_rect(t, full)
        if w <= 0 or h <= 0:
            return
        fg = user32.GetForegroundWindow()
        fg_root = user32.GetAncestor(fg, GA_ROOTOWNER) if fg else None
        target_top = _topmost(t)
        target_active = target_top or ((o.parent or t) in (fg, fg_root)
                                       and (o.parent or t) not in self._popups.values())
        low = target_active and o.open and self._only_shared(o)
        if low:
            key_z = "next" if target_top else "low"
            z_ok = self._low_ok(o, key_z)
        else:
            # '항상 위' 대상이 스스로 앞으로 오면 가림막 위로 올라간다: 위에 있는지 매번 본다
            top_ok = (not target_top) or _just_above(t, o.hwnd)
            if o.parent and target_active:      # 대화상자 가림막은 가린 창의 가림막보다도 위에
                top_ok = _just_above(self._top_of(self.overlays[o.parent]), o.hwnd) and _just_above(t, o.hwnd)
            key_z = "top" if target_active else "above"
            z_ok = top_ok if target_active else self._next_to(o)     # o.last 와 같은 방식으로 계산해야 매 틱 안 흔들린다
        state = (x, y, w, h, key_z, z_ok)
        if state == o.last and (z_ok or (_just_above(t, o.hwnd) and (
                not o.blocked or self._over(o, t) == o.blocked))):
            return
        prev_last = o.last
        size_changed = not (isinstance(prev_last, tuple) and prev_last[2:4] == (w, h))
        if o.gpu is None:
            first = not o.shown or size_changed
            if first:
                self._cover_first(o, (x, y, w, h))
        else:
            p = o.gpu.params
            first = not o.shown and (p.cover_w, p.cover_h) == (w, h)        # 숨기기 전의 그림이 그대로 맞는다
            if not first and (not o.shown or size_changed):
                self._render(o, (x, y, w, h), force=True)
        if o.open and (not o.shown or size_changed):
            self._sync_peek(o, (x, y, w, h))        # 가림막과 한꺼번에 나타나게 미리 마련한다
        flags = SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOOWNERZORDER
        if low:
            o.blocked = None
            if z_ok:
                self._place(o, None, (x, y, w, h), flags | SWP_NOZORDER)
            else:
                self._place_low(o, self._low_ref(o, key_z), (x, y, w, h), flags)
        else:
            self._place_cover(o, target_active, z_ok, (x, y, w, h), flags)
        o.shown = True
        if first and o.gpu is not None:
            self._render(o, (x, y, w, h), force=True)
        elif first:
            o.prev_key, o.rest = ("first",), 0.0
            self._kick(SOON_MS)     # 그리기는 밀린 창 이벤트부터 본 뒤에: 그리는 동안에는 창이 또 움직여도 따라가지 못한다
        if low:
            z_ok = self._low_ok(o, key_z)
        else:
            z_ok = target_active and (not (target_top or o.parent) or _just_above(t, o.hwnd)) or self._next_to(o)
        o.last = (x, y, w, h, key_z, z_ok)
        o.home = (x, y, w, h), full

    @staticmethod
    def _next_to(o):
        """가림막이 보통 창으로서 대상 바로 위에 있는가."""
        return user32.GetWindow(o.target, GW_HWNDPREV) == o.hwnd and not _topmost(o.hwnd)

    def _place_cover(self, o, on_top, z_ok, rect, flags):
        """대상 창을 쓰는 중이면(on_top) 가림막을 '항상 위'로, 아니면 대상 바로 위에."""
        t = o.target
        # '항상 위' 창 바로 아래여도 그 창을 기준으로 넣는다(보통 창으로 남는다). HWND_NOTOPMOST 로는
        # PC 가 바쁘면 올라가지 않을 수 있다
        insert = HWND_TOPMOST if on_top else None if z_ok else self._insert_after(o, t)
        if insert is None:
            flags |= SWP_NOZORDER
        elif insert is HWND_NOTOPMOST and not _topmost(o.hwnd):
            # 이미 보통 창이면 HWND_NOTOPMOST 는 순서를 바꾸지 않는다(대상이 활성화 없이 앞으로 나온 경우
            # 가림막이 뒤에 남는다): '항상 위'를 거쳐 보통 창들의 맨 위로 올린다
            self._place(o, HWND_TOPMOST)
        self._place(o, insert, rect, flags)
        if not on_top and _topmost(o.hwnd):
            self._place(o, HWND_NOTOPMOST)
            if user32.GetWindow(t, GW_HWNDPREV) != o.hwnd:
                insert = self._insert_after(o, t)
                if insert not in (None, HWND_NOTOPMOST):
                    self._place(o, insert)

    def render_all(self):
        changed = False
        now = time.monotonic()
        for o in list(self.overlays.values()):
            if o.shown and now >= o.rest:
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
        got = self._print_dib(hwnd)
        return got and (_unstretch(got[0].part(0, 0, got[0].w, got[0].h), hwnd), got[1])

    def _answers(self, hwnd):
        """그 창의 프로그램이 지금 답하는가. 답을 못 하는 프로그램을 기다리면 다른 가림막까지 모두 멈춘다: 0.5초 뒤에 다시 물어본다."""
        tid, now = user32.GetWindowThreadProcessId(hwnd, None), time.monotonic()
        if now < self._busy.get(tid, 0.0):
            return False
        if answers(hwnd):
            return True
        self._busy = {t: v for t, v in self._busy.items() if v > now}
        self._busy[tid] = time.monotonic() + 0.5
        return False

    def _print_dib(self, hwnd, age=0.0):
        """〃 (Dib, 창 사각형). age: 받은 지 이만큼(초) 안 된 그림이 있으면 그것을 쓴다."""
        now = time.monotonic()
        d = self._pw_cache.get(hwnd)
        if d is not None and now - self._pw_use.get(hwnd, 0.0) < age and window_rect(hwnd)[2:] == (d.w, d.h):
            return d, window_rect(hwnd)
        if not self._answers(hwnd):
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
            self._pw_use[hwnd] = 0.0
            return None
        gdi32.GdiFlush()
        return d, (wx, wy, ww, wh)

    def _gc_cache(self):
        now = time.monotonic()
        for h in [h for h in self._pw_cache
                  if not user32.IsWindow(h) or now - self._pw_use.get(h, 0.0) > PW_CACHE_IDLE]:
            self._pw_cache.pop(h).free()
            self._pw_use.pop(h, None)
        for o in self.overlays.values():
            if o.gather and now - o.gather.used > PW_CACHE_IDLE:
                self._drop_gather(o)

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

    def _gather(self, o, rect):
        """이 가림막이 없다면 rect 에 보일 모습(PIL RGB). 캡처에서 빠지는 창은 없는 것으로 친다. 못 받으면 None.

        옮긴 그림들은 Windows 가 다음 장면에서야 옮긴다. 그래서 맨 아랫줄의 표시도 마지막에 함께 옮겨, 표시가 새 칸에
        보일 때까지 다시 받는다. 표시가 어디에도 없으면 실시간 그림이 안 나오는 곳이다."""
        x, y, w, h = rect
        p = o.gather
        if p is None:
            hw = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT, self.CLASS, "창가리기 영역 아래",
                                        WS_POPUP, *GATHER_AT, 10, 10, None, None, self.hinst, None)
            if not hw:
                return None
            dwmapi.DwmSetWindowAttribute(hw, DWMWA_CLOAK, ctypes.byref(wt.BOOL(True)), 4)
            p = o.gather = Gather(hw)
        p.used = time.monotonic()
        moved = p.size != (w, h)
        if moved:
            p.size = (w, h)
            user32.SetWindowPos(p.hwnd, None, 0, 0, w, h + SIGN, SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOZORDER
                                | SWP_NOOWNERZORDER | SWP_SHOWWINDOW)
            dc = user32.GetDC(p.hwnd)
            user32.FillRect(dc, ctypes.byref(wt.RECT(0, 0, w, h)), gdi32.GetStockObject(2))     # 창이 없는 곳은 회색
            user32.ReleaseDC(p.hwnd, dc)
        at = {hw: fr for hw, fr in self._windows_under(o, rect) if window_affinity(hw) != WDA_EXCLUDEFROMCAPTURE}
        shifted, old = self._aim(p, rect, at)
        old = [t[1] for t in old]
        if p.under_sign is not p.wins:
            old.append(p.sign)
            p.sign, p.under_sign = ctypes.c_void_p(), p.wins
            dwmapi.DwmRegisterThumbnail(p.hwnd, self._sign_window(), ctypes.byref(p.sign))
            moved = True
        if moved or shifted:
            p.slot = 1 - p.slot
            left = p.slot * 2 * SIGN
            pr = THUMBNAIL(flags=0x1 | 0x4 | 0x8, opacity=255, visible=True, dest=wt.RECT(left, h, left + SIGN, h + SIGN))
            dwmapi.DwmUpdateThumbnailProperties(p.sign, ctypes.byref(pr))
        for th in old:
            dwmapi.DwmUnregisterThumbnail(th)
        if o.cap is None or (o.cap.w, o.cap.h) != (w, h + SIGN):
            if o.cap:
                o.cap.free()
            o.cap = Dib(w, h + SIGN)
        for _ in range(4):
            if not user32.PrintWindow(p.hwnd, o.cap.dc, PW_RENDERFULLCONTENT):
                return None
            gdi32.GdiFlush()
            signs = [max(abs(a - b) for a, b in zip(o.cap.part(i * 2 * SIGN + SIGN // 2, h + SIGN // 2, 1, 1).getpixel((0, 0)), SIGN_RGB)) < 8
                     for i in (p.slot, 1 - p.slot)]
            if signs == [True, False]:
                return o.cap.part(0, 0, w, h)
        return None

    def _gather_dragged(self, o, rect):
        """영역을 끄는 동안의 _gather: 모니터만큼 넓게 받아 둔 것에서 잘라 쓴다(1초마다 새로). 자리마다 받으면 뚝뚝 끊긴다."""
        x, y, w, h = rect
        wide = o.gather and o.gather.wide
        if not wide or _intersect(rect, wide[0]) != tuple(rect) or time.monotonic() - wide[2] > 1.0:
            mx, my, mw, mh = m = self._monitor_of(rect)
            if _intersect(m, rect):
                left, top = min(x, mx), min(y, my)
                m = (left, top, max(x + w, mx + mw) - left, max(y + h, my + mh) - top)
            else:
                m = tuple(rect)
            im = self._gather(o, m)
            if im is None:
                return None
            o.gather.wide = wide = (m, im, time.monotonic())
        left, top = x - wide[0][0], y - wide[0][1]
        return wide[1].crop((left, top, left + w, top + h))

    def _sign_window(self):
        if self._sign is None:
            self._sign = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TRANSPARENT | WS_EX_LAYERED, self.CLASS,
                                                "창가리기 표시", WS_POPUP, *GATHER_AT, SIGN, SIGN, None, None, self.hinst, None)
            d = Dib(SIGN, SIGN)
            ctypes.memmove(d.bits, bytes((*SIGN_RGB[::-1], 255)) * SIGN * SIGN, d.nbytes)
            _paint_layered(self._sign, d, GATHER_AT[0], GATHER_AT[1] - 100)
            d.free()
            user32.ShowWindow(self._sign, 8)        # SW_SHOWNA
        return self._sign

    def _drop_gather(self, o):
        p, o.gather = o.gather, None
        if p is None:
            return
        user32.DestroyWindow(p.hwnd)
        for th in [p.sign] + [t[1] for t in p.thumbs]:
            dwmapi.DwmUnregisterThumbnail(th)
        if self._sign and not any(v.gather for v in self.overlays.values()):
            user32.DestroyWindow(self._sign)
            self._sign = None

    def _composite_under(self, o, rect):
        """_gather 가 안 될 때: 창들을 하나씩 PrintWindow 로 받아 겹쳐 그린다. 투명한 곳을 알 수 없어, 덧띄운 투명한 창은 뺀다."""
        x, y, w, h = rect
        canvas = Image.new("RGB", (w, h), (128, 128, 128))
        for hwnd, fr in self._windows_under(o, rect):
            ex = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            if window_pid(hwnd) == MY_PID or window_alpha(hwnd) < 128 or ex & WS_EX_LAYERED and ex & WS_EX_TRANSPARENT:
                continue
            got = self._print_dib(hwnd, 1.0 if self._drag else 0.0)     # 끄는 동안 매번 받으면 뚝뚝 끊긴다
            if not got:
                if self._pw_busy:
                    return None         # 그 자리만 비워 그리면 깜빡인다: 지난 그림을 그대로 둔다
                continue
            d, (wx, wy, _, _) = got
            ix, iy, iw, ih = _intersect(fr, rect)
            if abs(print_scale(hwnd) - 1.0) < 0.01:
                im = d.part(ix - wx, iy - wy, iw, ih)
            else:
                im = _unstretch(d.part(0, 0, d.w, d.h), hwnd).crop((ix - wx, iy - wy, ix - wx + iw, iy - wy + ih))
            canvas.paste(im, (ix - x, iy - y))
        return canvas

    def _capture(self, o, rect):
        """덮을 영역 원본(PIL RGB, 가림막 크기). 못 받으면 None."""
        x, y, w, h = rect
        if not self.window_mode:
            return self._screen_grab(o, rect)
        if o.kind == "panel":
            im = None
            if self._drag and self._drag[0] is o and time.monotonic() >= self._gather_rest:
                im = self._gather_dragged(o, rect)
            elif time.monotonic() >= self._gather_rest:
                im = self._gather(o, rect)
                if o.gather:
                    o.gather.wide = None
            if im is not None:
                self._gather_miss = 0
                return im
            self._gather_miss += 1
            if self._gather_miss == 3:          # 안 되는 PC 이거나 화면이 잠겼다: 1분 뒤에 다시
                self._gather_miss, self._gather_rest = 0, time.monotonic() + 60
            return self._composite_under(o, rect)
        got = self._print_window(o.target)
        if not got:
            return None
        im, (wx, wy, _, _) = got
        left, top = x - wx, y - wy
        return im.crop((left, top, left + w, top + h))

    # ------------------------------------------------- 그리기
    def _spot_on(self, o):
        """마우스 주변을 덜 가릴 가림막인가. '공유 화면만'이면 내 화면에는 어차피 다 보인다."""
        return bool(self.cfg.get("spot_mouse", False) if o.spot is None else o.spot) and not (
            self.idle or o.special == "panic" or self._only_shared(o) or self._st(o)["cover_mode"] == "hide")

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
            if tid and self.cfg.get("spot_caret", True) and user32.GetGUIThreadInfo(tid, ctypes.byref(gi)) and gi.hwndCaret:
                rc = gi.rcCaret
                if rc.bottom > rc.top:
                    p = wt.POINT(rc.left, (rc.top + rc.bottom) // 2)
                    user32.ClientToScreen(gi.hwndCaret, ctypes.byref(p))
                    if x <= p.x < x + w and y <= p.y < y + h:
                        out.append((p.x - x, p.y - y))
        return out

    @_marked
    def _render(self, o, rect, force=False, reuse=False):
        """가림막을 다시 그린다. 그림이 바뀌었으면 True."""
        x, y, w, h = rect
        if w <= 0 or h <= 0:
            return False
        st = self._st(o)
        mode = st["cover_mode"]
        if mode == "hide":
            self._sync_veil(o)
            st = self._st(o)
            mode = st["cover_mode"]
        elif o.blank:                           # 다른 효과로 바꿨다: 덮은 다음에 _sync 가 창을 드러낸다
            self._set_blank(o, False)
            force = True
        if mode != "decoy" and (o.decoy or o.shot):
            o.decoy, o.shot, o.moving = None, None, ""
            self._decoys.forget(o.id)
        if o.kind == "window" and (o.gpu or o.gpu_pending or self._want_gpu(o, st)):
            r = self._gpu_render(o, rect, st, force)
            if r is not None:
                return r
        if o.big is None or (o.big.w, o.big.h) != (w, h):
            if o.big:
                o.big.free()
            o.big = Dib(w, h)
            o.prev_key = None
        if mode == "hide":
            return self._render_hidden(o, x, y, w, h)
        if o.special == "lab" and not self.idle:
            return self._render_lab(o, rect, force, reuse, st)
        if mode in ("solid", "image", "decoy"):
            return self._render_flat(o, rect, force, st)
        strength = st["strength"] if st["strength"] is not None else 40
        if mode == "near":
            f = self._near_f(o)               # 글자 획보다 큰 것만 걷어 낸다
        else:
            f = strength_factor(strength)
            if mode == "mosaic":
                f = max(2.0, f * 1.6)
        sw = max(2, int(round(w / f)))
        sh = max(2, int(round(h / f)))

        was = window_rect(o.target) if o.kind == "window" and o.shown else None
        # 슬라이더를 움직이는 동안(reuse)은 방금 받은 화면을 다시 써서 바로 반영한다
        cached = getattr(o, "src_cache", None)
        if reuse and cached is not None and cached.size == (w, h):
            src_im = cached
        else:
            self._pw_busy = False
            src_im = self._capture(o, rect)
            x, y = self._keep_up(o, was, rect)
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
               tuple(spots), st["opacity"], st["cover_text"], st["dim"], st["two_tone"], f)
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
            out = ImageChops.subtract(hi_src, low_, scale=1.0 / near_gain(strength), offset=128)
            ctypes.memmove(o.big.bits, out.tobytes("raw", "BGRX"), o.big.nbytes)
        if spots:
            self._draw_spots(o, QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32),
                             src_im, spots, gray)
        self._post(o, st)                        # 덜 가린 자리도 가림막과 같은 색 처리
        self._draw_dim(o, st)
        if DUMP_DIR:
            QImage(o.big.buffer(), w, h, w * 4, QImage.Format_RGB32).copy().save(
                os.path.join(DUMP_DIR, "overlay_%03d.png" % (int(time.time() * 10) % 1000)))
        x, y = self._keep_up(o, was, rect)
        self._update_layered(o, x, y, w, h)
        return True

    def _keep_up(self, o, was, rect):
        """그리는 사이에 대상 창이 옮겨졌으면 가림막부터 따라 옮긴다: 다 그릴 때까지 두면 그동안 내용이 보인다. was = 그리기 시작할 때의
        대상 창 자리. 그림을 올릴 자리 (x, y)를 돌려준다."""
        x, y, w, h = rect
        now = window_rect(o.target) if was else None
        if was and now[2:] == was[2:] and now != was:
            x, y = x + now[0] - was[0], y + now[1] - was[1]
            if window_rect(o.hwnd)[:2] != (x, y):
                self._place(o, None, (x, y, w, h), SWP_NOACTIVATE | SWP_NOOWNERZORDER | SWP_NOZORDER)
        return x, y

    # ------------------------------------------------- 시험용 영역 그리기
    def _render_lab(self, o, rect, force, reuse, st):
        """시험용 영역에 고른 실험실 기능을 그린다. 받은 화면과 값이 그대로면 아무것도 하지 않는다."""
        x, y, w, h = rect
        sc = self._drag[4] if self._drag and self._drag[0] is o else monitor_dpi_scale(x + w // 2, y + h // 2)
        m = labfx.margin(sc)
        wide = (x - m, y - m, w + 2 * m, h + 2 * m)
        old = o.under
        if reuse and old and old[0] == wide:
            part, src, raw = old[1:]
        else:
            seen = [r for _n, r, _p in list_monitors() if _intersect(r, rect)]      # 화면 밖은 받지 못한다
            part = wide
            if seen:
                left, top = min(r[0] for r in seen), min(r[1] for r in seen)
                part = _intersect(wide, (left, top, max(r[0] + r[2] for r in seen) - left, max(r[1] + r[3] for r in seen) - top))
            self._pw_busy = False
            src = self._capture(o, part)
            if src is None:
                if o.prev_key is not None and not force:
                    self._move_layered(o, x, y)         # 지난 그림으로 계속 덮는다
                    return False
                ctypes.memmove(o.big.bits, b"\x80\x80\x80\xff" * (w * h), o.big.nbytes)
                o.prev_key, o.under = ("fill",), None
                self._update_layered(o, x, y, w, h)
                return True
            src = labfx.widen(src, part[0] - wide[0], part[1] - wide[1], wide[0] + wide[2] - part[0] - part[2],
                              wide[1] + wide[3] - part[1] - part[3])
            raw = src.tobytes()
        o.under = (wide, part, src, raw)
        v = labfx.values(self.cfg.get("lab"))
        tint = v["tint_color"] or self._around(o, rect, part, sc) if o.lab == "recolor" and v["recolor"] == "tint" else ""
        if o.lab == "recolor" and v["recolor"] == "paper":
            o.dark = labfx.is_dark(src, o.dark)
        base_key, base = None, None
        if o.lab == "hybrid":
            base_key, paint = self._flat(o, st, rect)
        key = ("lab", o.lab, tuple(v.values()), tint, o.dark, base_key, wide, sc)
        if key == o.prev_key and not force and raw == old[3]:
            self._move_layered(o, x, y)
            return False
        if base_key:
            if o.base is None or (o.base.w, o.base.h) != (w, h):
                if o.base:
                    o.base.free()
                o.base, o.base_key = Dib(w, h), None
            if o.base_key != base_key:
                paint(o.base)
                o.base_key = base_key
            base = Image.frombuffer("RGB", (w, h), o.base.buffer(), "raw", "BGRX", 0, 1)
        t0 = time.perf_counter()
        im = labfx.draw(o.lab, v, src, (x, y), sc, base, tint, o.dark)
        ctypes.memmove(o.big.bits, im.convert("RGB").tobytes("raw", "BGRX"), o.big.nbytes)
        o.prev_key = key
        took = time.perf_counter() - t0
        if took > 0.03:                         # 크게 늘려 놓았다: 다른 가림막이 늦어지지 않게 쉬엄쉬엄 그린다
            o.rest = time.monotonic() + 3 * took
        self._update_layered(o, x, y, w, h)
        return True

    def _around(self, o, rect, part, sc):
        """시험용 영역 둘레의 색. 화면을 읽는 일은 무거우니, 무언가 달라졌을 때만 2초에 한 번까지 읽는다."""
        now = time.monotonic()
        if now - o.tint_t > 2 and (o.tint is None or self._last_change > o.tint_t):
            o.tint_t = now
            im = self._screen_grab(o, part)
            if im is not None:
                x, y, w, h = rect[0] - part[0], rect[1] - part[1], rect[2], rect[3]
                d, whole = round(8 * sc), (0, 0, part[2], part[3])
                lines = [_intersect(r, whole) for r in ((x - d, y, 1, h), (x + w + d, y, 1, h), (x, y + h + d, w, 1))]     # 테두리 바깥, 제목 줄이 없는 쪽
                got = labfx.main_color([im.crop((a, b, a + c, b + e)) for a, b, c, e in filter(None, lines)])
                if got and labfx.far_apart(got, o.tint):
                    o.tint = got
                    self._notify()
        return o.tint or "#808080"

    # ------------------------------------------------- GPU로 그리기(창 가림막)
    # 대상 창을 Windows.Graphics.Capture 로 받아 GPU에서 흐리게 해 가림막 창에 바로 그린다
    # (native\wcgpu64.dll). 파이썬은 값이 바뀔 때만 넘긴다. 못 쓰면 늘 지금의 CPU 방식으로.
    # CPU <-> GPU 를 바꿀 때는 새 창을 먼저 그려 옛 창 바로 아래에 띄운 뒤 옛 창을 없앤다
    # (바꾸는 사이에 원본이 비치지 않게).
    _GPU_ERR = {-1: "대상 창 받기가 끝남", -2: "GPU 장치를 잃음", -3: "GPU 자원 오류",
                -4: "화면 받기 오류", -5: "핸들 없음"}

    def _want_gpu(self, o, st):
        return bool(self.cfg.get("use_gpu", True) and self.gpu_available and not self._gpu_broken
                    and o.kind == "window" and not o.special and o.gpu_fail is None
                    and (st["cover_mode"] in gpu_mod.MODE_IDS or self._spot_on(o)))   # 그림은 마우스 주변을 섞을 때만

    def _gpu_params(self, o, rect, st):
        """CPU 그리기(_render·_draw_spots·_post·_draw_dim·_blend)와 같은 값을 GPU 쪽 구조체로."""
        x, y, w, h = rect
        mode = st["cover_mode"]
        strength = st["strength"] if st["strength"] is not None else 40
        if mode == "near":
            f = self._near_f(o)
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
        p.gain = near_gain(strength)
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
        o.thin = o.alpha < 1.0
        if st["cover_mode"] not in gpu_mod.MODE_IDS:
            key, paint = self._flat(o, st, rect)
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
        self._sync_corners(o, hw)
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

    def _near_f(self, o):
        """'가까이서만 보이기'에서 걷어 낼 덩어리 크기(픽셀)."""
        return 7.0 * _dpi_scale(o.hwnd)

    def _post(self, o, st):
        """두 색 저대비: 색을 없애고 밝기 차가 작은 두 색 사이로만. 가는 획은 떨어진 곳·비스듬한 각도에서 먼저 사라진다."""
        if not st.get("two_tone") or o.big is None:
            return
        im = Image.frombuffer("RGB", (o.big.w, o.big.h), o.big.buffer(), "raw", "BGRX", 0, 1)
        im = ImageOps.colorize(im.convert("L"), *LOW_CONTRAST)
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

    def _own_caption(self, o):
        """가림막이 제목 표시줄까지 덮는가(위장 화면에 제목 표시줄을 그려야 하는가)."""
        return o.kind == "panel" or bool(self.cfg.get("cover_titlebar", True))

    def _apps_dark(self):
        """Windows 앱 모드가 '어둡게'인가(5초마다 다시 본다)."""
        now = time.monotonic()
        if now - self._dark[0] > 5:
            self._dark = (now, apps_dark())
        return self._dark[1]

    def _decoy_age(self, kind):
        """그 위장 화면이 뜬 지 몇 초인가. 한동안 아무 데도 없었으면 처음부터 다시 센다."""
        now = time.monotonic()
        t0, seen, born = self._decoy_times.get(kind) or (now, now, time.time())
        if now - seen > 20:
            t0, born = now, time.time()
        self._decoy_times[kind] = t0, now, born
        return now - t0

    def _drawn_decoy(self, o, st, kind, rect):
        """기본 위장 화면: (그림. 아직 그리는 중이면 None, 달라졌는지 볼 키)."""
        x, y, w, h = rect
        sc = monitor_dpi_scale(x + w // 2, y + h // 2)
        now, step = time.localtime(), decoys.step(kind, self._decoy_age(kind))
        if kind in decoys.FULL:
            name, cap, full, dark = "", False, False, False
        else:
            name, cap = st.get("decoy_name") or "", self._own_caption(o)
            full, dark = bool(o.full_monitor or o.special == "panic"), self._apps_dark()
        o.moving_frame = (cap, full)
        clock = full or kind == "lock"                              # 작업 표시줄과 잠금 화면에는 시계가 있다
        born = self._decoy_times[kind][2]
        key = (kind, w, h, sc, name, cap, full, dark, step, int(born) if kind in decoys.STEPS else 0, now[:5] if clock else (*now[:3], decoys.phase(kind, now)))
        im = self._decoys.get(o.id, key, lambda: decoys.draw(kind, w, h, sc, name, cap, full, dark, now, step, born=born))
        if im is None:              # 느린 PC에서는 다음 장면이 될 때까지 다 못 그리기도 한다: 마지막으로 그린 장면을 쓴다
            im = self._decoys.last(o.id, key[:8])
        return im, key + (im.cacheKey() if im is not None else 0,)

    def _flat(self, o, st, rect):
        """단색·이미지·위장 화면 그림: (그림이 달라졌는지 볼 키, 그 크기 Dib 에 그리는 함수)."""
        mode = st["cover_mode"]
        w, h = rect[2:]
        path, mt, sig, decoy_im, drawn = None, 0, None, None, None
        kind = decoys.kind_of(st.get("decoy_image")) if mode == "decoy" else ""
        if mode == "image":
            path = st["image"]
        elif mode == "decoy" and not kind:
            path = st.get("decoy_image")
        if path:
            try:
                mt = os.path.getmtime(path)
            except OSError:
                mt = -1
        if mode == "decoy" and mt == -1:
            path = None
        if mode == "decoy" and not kind and not path:
            src = self._decoy_source(st)
            self._pw_busy = False
            got = self._print_window(src) if src else None
            if got:
                im, (wx, wy, _, _) = got
                frame = fx, fy, fw, fh = frame_rect(src)
                sc = monitor_dpi_scale(fx + fw // 2, fy + fh // 2)
                skip = 0 if self._own_caption(o) else caption_height(src)    # 진짜 제목 줄이 보이는 창에는 그 아래만
                decoy_im = (im.crop((fx - wx, fy - wy + skip, fx - wx + fw, fy - wy + fh)),
                            (0, 0) if skip else caption_buttons(src, frame, sc))
                sig = hash(decoy_im[0].resize((max(2, fw // 8), max(2, fh // 8)), Image.BOX).tobytes())
                o.shot = (src, decoy_im, sig)
            elif self._pw_busy and o.shot and o.shot[0] == src:
                decoy_im, sig = o.shot[1:]      # 그 프로그램이 잠깐 답하지 못한다: 지난 모습 그대로
            else:
                kind = decoys.DEFAULT           # 고른 프로그램이 꺼져 있거나 그림 파일이 없어졌다
        if decoy_im is None:
            o.shot = None
        if kind:
            drawn, sig = self._drawn_decoy(o, st, kind, rect)
        key = ("flat", mode, st["color"], path, mt, sig, st["image_fit"], st["cover_text"], st.get("text_font"),
               st.get("text_size"), st.get("text_color"), st.get("text_shadow"), st.get("text_underline"),
               st.get("text_align"), w, h)

        def paint(big):
            dst = QImage(big.buffer(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied)
            dst.fill(QColor(*_hex_rgb(st["color"]), 255))
            o.moving = ""
            if path:
                img = _load_image(path)
                if img is not None and mode == "image":
                    self._draw_image(dst, img, st["image_fit"] or "cover")
                elif img is not None:
                    self._draw_shot(dst, img, (0, 0))
            elif kind:
                self._draw_drawn(o, dst, drawn, kind, rect)
            elif decoy_im is not None:
                im, buttons = decoy_im
                data = im.convert("RGB").tobytes("raw", "BGRX")
                self._draw_shot(dst, QImage(data, im.width, im.height, im.width * 4, QImage.Format_RGB32), buttons)
        return key, paint

    def _draw_drawn(self, o, dst, im, kind, rect):
        """기본 위장 화면을 올린다. 아직 그리는 중이면 지난 그림을 왼쪽 위에 맞춰 두고 남는 곳은 바탕색으로."""
        p = QPainter(dst)
        if im is None:
            dst.fill(QColor(decoys.BACKS.get(kind, "#ffffff")))
            if o.decoy and o.decoy[0] == kind:
                p.drawImage(0, 0, o.decoy[1])
        else:
            p.drawImage(0, 0, im)
            o.decoy = (kind, im)
            if kind in decoys.MOVING:
                self._paint_moving(p, rect, kind, o.moving_frame)
        p.end()
        o.moving = kind if kind in decoys.MOVING else ""

    @staticmethod
    def _draw_shot(dst, img, buttons):
        """다른 창의 모습이나 화면 그림: 왼쪽 위에 맞춰 원래 크기로(모자라면 덮을 만큼만 키운다). 오른쪽이 잘리면
        창 단추(buttons = 폭, 높이)는 오른쪽 위로 옮겨 그린다."""
        w, h, iw, ih = dst.width(), dst.height(), img.width(), img.height()
        k = max(1.0, w / max(1, iw), h / max(1, ih))
        p = QPainter(dst)
        p.setRenderHint(QPainter.SmoothPixmapTransform, k > 1)
        p.drawImage(QRectF(0, 0, iw * k, ih * k), img)
        bw, bh = buttons
        if iw * k > w + 1 and 0 < bw * k < w / 2:
            p.drawImage(QRectF(w - bw * k, 0, bw * k, bh * k), img, QRectF(iw - bw, 0, bw, bh))
        p.end()

    # ---- 위장 화면의 움직이는 부분(도는 점들, 공룡 게임)
    def _moving_covers(self):
        """지금 움직이는 위장 화면이 떠 있는 가림막들."""
        return [o for o in self.overlays.values()
                if o.moving and o.shown and o.gpu is None and o.big is not None and not o.fading_out]

    def _sync_moving(self):
        want = bool(self._moving_covers())
        if want != self._moving:
            self._moving = want
            if want:
                user32.SetTimer(self.msgwnd, 2, 30, None)      # 1초에 32번(타이머는 15.6 ms 단위로 온다)
            else:
                user32.KillTimer(self.msgwnd, 2)

    def _paint_moving(self, p, rect, kind, frame):
        x, y, w, h = rect
        sc = monitor_dpi_scale(x + w // 2, y + h // 2)
        decoys.paint_moving(kind, p, w, h, sc, self._decoy_age(kind), *frame)
        r = decoys.moving_rect(kind, w, h, sc, *frame)
        return r.x(), r.y(), r.width(), r.height()

    def _moving_step(self):
        """움직이는 자리만 다시 그려 올린다."""
        for o in self._moving_covers():
            rect, part = self._rect_of(o)[:2] + (o.big.w, o.big.h), None
            for d in (o.big, o.base):               # base = 마우스 주변을 볼 때 쓰는 바탕 그림
                if d is not None and (d.w, d.h) == rect[2:]:
                    img = QImage(d.buffer(), d.w, d.h, d.w * 4, QImage.Format_RGB32)     # (QPainter 는 그림을 붙들어 두지 않는다)
                    p = QPainter(img)
                    part = self._paint_moving(p, rect, o.moving, o.moving_frame)
                    p.end()
            _paint_part(o.hwnd, o.big, part, self._blend(o))

    def _render_flat(self, o, rect, force, st):
        """단색·이미지·위장 화면 가림막. 원본은 마우스 주변(켜 둔 경우)에만 쓴다."""
        x, y, w, h = rect
        base_key, paint = self._flat(o, st, rect)
        spot_on, (spots, lens) = self._spot_on(o), self._split_spots(o, rect)
        self._pw_busy = False
        src_im = self._capture(o, rect) if (spots or lens) else None
        if o.kind == "window" and not o.gpu_pending:
            self._check_spot(o, spot_on, bool(spots or lens), src_im is not None)
        moved = not (lens and self._pw_busy) and self._draw_lens(o, rect, src_im, lens, st)
        key = (base_key, st["opacity"], tuple(spots),
               hash(src_im.resize((max(2, w // 8), max(2, h // 8)), Image.BOX).tobytes())
               if src_im is not None and spots else None)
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
        """가림막 가운데 글. 엔진 스레드에서 Qt 글꼴을 쓰면 주 스레드가 바쁠 때 멈출 수 있어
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
        if o.blank:
            return BLENDFUNCTION(0, 0, 0, 0)
        op = self._st(o).get("opacity")
        op = 100 if op is None else max(5, min(100, int(op)))
        # AlphaFormat=0: 픽셀마다의 알파는 쓰지 않는다. 가림막 그림은 늘 불투명하게 그리는데,
        # PIL 의 BGRX 쓰기 등으로 알파 바이트가 0이 되면 AC_SRC_ALPHA 에서는 '더하기' 합성이 되어
        # 원본이 비쳐 보인다. 불투명도는 전체 상수로만 준다.
        return BLENDFUNCTION(0, 0, round(255 * op / 100 * max(0.0, min(1.0, o.alpha))), 0)

    def _move_layered(self, o, x, y):
        """그림은 그대로 두고 위치만 옮긴다.
        원본 DC 없이 blend 를 넘기면 화면 합성이 깨져 원본이 비쳐 보인다 → blend 는 넘기지
        않는다. 불투명도가 바뀌는 중(서서히 전환)이면 그림째 다시 올린다."""
        if o.alpha < 1.0 and o.big is not None:
            self._update_layered(o, x, y, o.big.w, o.big.h)
            return
        user32.UpdateLayeredWindow(o.hwnd, None, ctypes.byref(wt.POINT(x, y)), None, None, None, 0, None, 0)

    def _update_layered(self, o, x, y, w, h):
        """그림을 올린다. 모니터가 바뀌는 사이 등 Windows 가 받지 않을 때가 있다. 그대로 두면 가림막이 빈 채로 남으므로 다시 그린다:
        처음에는 곧바로, 그래도 안 되면 0.2초마다."""
        o.thin = o.alpha < 1.0
        if _paint_layered(o.hwnd, o.big, x, y, self._blend(o)):
            o.refused = False
            return
        if getattr(o, "refused", False):
            o.rest = time.monotonic() + 0.2
        else:
            self._kick(SOON_MS)
        o.refused, o.prev_key = True, None


def _num(label):
    try:
        return int(label.split()[-1])
    except (ValueError, IndexError):
        return 0
