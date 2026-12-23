# -*- coding: utf-8 -*-
"""'캡처에서만 가리기': 다른 프로그램의 창을 화면 캡처·녹화·공유에서 빼거나 되돌린다.

Windows는 SetWindowDisplayAffinity 를 창을 가진 프로세스 안에서만 허용한다. 그래서 작은 도우미
(native\\wcinject32/64.exe)가 대상 프로세스에 DLL(wcaff32/64.dll)을 올려 그 안에서 부르게 한다.
DLL은 일을 마치면 스스로 내려간다. 본 프로그램에는 주입 코드를 두지 않는다(도우미만 따로 막혀도
나머지 기능은 그대로 쓰이게).

관리자 권한으로 실행 중인 프로그램이 대상이면 도우미도 관리자 권한이 필요하다 → needs_admin 결과.
"""
import ctypes
import ctypes.wintypes as wt
import os
import subprocess
import sys

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32.OpenProcess.restype = wt.HANDLE
kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
kernel32.IsWow64Process.argtypes = [wt.HANDLE, ctypes.POINTER(wt.BOOL)]
kernel32.CloseHandle.argtypes = [wt.HANDLE]
user32.GetWindowDisplayAffinity.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]

WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
REASONS = {2: "알 수 없는 오류", 3: "관리자 권한으로 실행 중인 프로그램이에요", 4: "창가리기 파일이 일부 없어요",
           5: "이 프로그램에서는 쓸 수 없어요", 6: "이 프로그램에서는 쓸 수 없어요"}


def helper_dir():
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for d in (os.path.join(base, "native"), os.path.join(base, "native", "out")):
        if os.path.isfile(os.path.join(d, "wcinject64.exe")):
            return d
    return os.path.join(base, "native", "out")


def available():
    return os.path.isfile(os.path.join(helper_dir(), "wcinject64.exe"))


def window_affinity(hwnd):
    v = wt.DWORD(0)
    if user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(v)):
        return v.value
    return None


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _is_32bit(pid):
    h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    try:
        wow = wt.BOOL(False)
        kernel32.IsWow64Process(h, ctypes.byref(wow))
        return bool(wow.value)
    finally:
        kernel32.CloseHandle(h)


def set_capture_hidden(hwnd, hidden=True):
    """hwnd 를 캡처에서 빼거나(hidden) 되돌린다. 반환 (성공, 이유, 관리자 권한 필요 여부)."""
    want = WDA_EXCLUDEFROMCAPTURE if hidden else WDA_NONE
    if window_affinity(hwnd) == want:
        return True, "", False
    pid = wt.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value:
        return False, "창을 찾지 못했어요", False
    exe = os.path.join(helper_dir(), "wcinject32.exe" if _is_32bit(pid.value) else "wcinject64.exe")
    if not os.path.isfile(exe):
        return False, REASONS[4], False
    try:
        r = subprocess.run([exe, str(pid.value), str(int(hwnd)), str(want)],
                           creationflags=0x08000000, timeout=12, capture_output=True)
        rc = r.returncode
    except (OSError, subprocess.SubprocessError):
        rc = 5
    if rc == 0:
        return True, "", False
    return False, REASONS.get(rc, f"알 수 없는 오류({rc})"), rc == 3 and not is_admin()
