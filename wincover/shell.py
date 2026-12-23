# -*- coding: utf-8 -*-
"""시작 메뉴 바로 가기와 로그온 자동 실행.

- 시작 메뉴: %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\창가리기.lnk
- 자동 실행: HKCU\\...\\CurrentVersion\\Run 의 "WinCover" 값(트레이로 조용히 시작)
둘 다 이 사용자에게만 적용되고 관리자 권한이 필요 없다.
"""
import base64
import os
import subprocess
import sys
import winreg

from . import APP_ID, APP_NAME
from .config import log

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SHORTCUT = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu",
                        "Programs", APP_NAME + ".lnk")


def _target():
    """(실행 파일, 인자, 작업 폴더). 개발 중에는 pythonw 로 진입 스크립트를 켠다."""
    if getattr(sys, "frozen", False):
        exe = sys.executable
        return exe, "", os.path.dirname(exe)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = sys.executable
    return pyw, '"%s"' % os.path.join(root, "wincover_main.pyw"), root


def _run_command():
    exe, args, _ = _target()
    return ('"%s" %s --tray' % (exe, args)).replace("  ", " ")


# ---------------------------------------------------------------- 자동 실행
def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_ID)
            return True
    except OSError:
        return False


def set_autostart(on):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, _run_command())
            else:
                try:
                    winreg.DeleteValue(k, APP_ID)
                except FileNotFoundError:
                    pass
        return True
    except OSError as e:
        log(f"autostart error: {e!r}")
        return False


# ---------------------------------------------------------------- 시작 메뉴
def start_menu_registered():
    return os.path.isfile(SHORTCUT)


def _ps(script):
    """한글 경로도 안전하게: 스크립트를 UTF-16LE base64 로 넘긴다."""
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
                       creationflags=0x08000000, capture_output=True, timeout=20)
    return r.returncode == 0


def _q(s):
    return "'" + s.replace("'", "''") + "'"


def register_start_menu():
    exe, args, cwd = _target()
    os.makedirs(os.path.dirname(SHORTCUT), exist_ok=True)
    script = (
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut(%s);"
        "$s.TargetPath = %s; $s.Arguments = %s; $s.WorkingDirectory = %s;"
        "$s.IconLocation = %s; $s.Description = %s; $s.Save()"
        % (_q(SHORTCUT), _q(exe), _q(args), _q(cwd), _q(_icon_path(exe) + ",0"), _q(APP_NAME)))
    ok = False
    try:
        ok = _ps(script) and start_menu_registered()
    except (OSError, subprocess.SubprocessError) as e:
        log(f"shortcut error: {e!r}")
    return ok


def unregister_start_menu():
    try:
        if os.path.isfile(SHORTCUT):
            os.remove(SHORTCUT)
        return True
    except OSError as e:
        log(f"shortcut remove error: {e!r}")
        return False


def _icon_path(exe):
    if getattr(sys, "frozen", False):
        return exe
    ico = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "assets", "wincover.ico")
    return ico if os.path.isfile(ico) else exe


def heal():
    """프로그램 폴더를 옮겼으면 자동 실행 값과 바로 가기가 새 위치를 가리키게 고친다."""
    if not getattr(sys, "frozen", False):
        return
    try:
        if autostart_enabled():
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                cur, _ = winreg.QueryValueEx(k, APP_ID)
            if cur != _run_command():
                set_autostart(True)
        if start_menu_registered():
            # 바로 가기 대상이 다른 곳이면 다시 만든다(같으면 건드리지 않음).
            script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8;"      # 한글 폴더 이름이 깨지면 켤 때마다 다시 만들게 된다
                      "(New-Object -ComObject WScript.Shell).CreateShortcut(%s).TargetPath" % _q(SHORTCUT))
            enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                                enc], creationflags=0x08000000, capture_output=True, timeout=20)
            cur = r.stdout.decode("utf-8", "replace").strip()
            if cur and os.path.normcase(cur) != os.path.normcase(sys.executable):
                register_start_menu()
    except Exception as e:  # 시작을 막지 않는다
        log(f"heal error: {e!r}")
