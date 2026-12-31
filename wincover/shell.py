# -*- coding: utf-8 -*-
"""시작 메뉴 바로 가기와 로그온 자동 실행.

- 시작 메뉴: %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\창가리기.lnk (이름과 아이콘은 disguise 를 따른다)
- 자동 실행: HKCU\\...\\CurrentVersion\\Run 의 "WinCover" 값(트레이로 조용히 시작)
둘 다 이 사용자에게만 적용되고 관리자 권한이 필요 없다.
"""
import glob
import hashlib
import os
import re
import sys
import winreg

from . import APP_ID, APP_NAME
from .config import log
from .win import read_shortcut, write_shortcut

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
MENU = os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")
TASKBAR_IDS = ("WinCover.App", "WinCover.Plain")     # 작업 표시줄에서 묶는 단위: 본래 모습 / 이름이나 아이콘을 바꿨을 때(taskbar_id)
_shown = (APP_NAME, "")         # 시작 메뉴에 보일 이름과 아이콘 파일("" = 프로그램의 것)


def taskbar_id(name, icon):
    """작업 표시줄에서 묶는 단위. Windows 는 단위마다 아이콘과 이름을 기억해 두고 쓰므로, 모습이 바뀌면 단위도 바뀌어야 한다."""
    if (name, icon) == (APP_NAME, ""):
        return TASKBAR_IDS[0]
    return "%s.%s" % (TASKBAR_IDS[1], hashlib.sha1(("%s|%s" % (name, icon)).encode("utf-8")).hexdigest()[:8])


def target():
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
    exe, args, _ = target()
    return " ".join(x for x in ('"%s"' % exe, args, "--tray") if x)


# ---------------------------------------------------------------- 자동 실행
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"      # 작업 관리자나 설정의 '시작 앱'에서 끈 것


def _turned_off():
    """Windows 의 '시작 앱'에서 꺼 두었는가."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED) as k:
            v = winreg.QueryValueEx(k, APP_ID)[0]
            return isinstance(v, bytes) and bool(v) and v[0] % 2 == 1
    except OSError:
        return False


def autostart_enabled():
    return _run_value() is not None and not _turned_off()


def _run_value():
    """자동 실행 값. 없으면 None."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, APP_ID)[0]
    except OSError:
        return None


def set_autostart(on):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            if on:
                winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, _run_command())
                if _turned_off():
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as a:
                        winreg.DeleteValue(a, APP_ID)
            else:
                try:
                    winreg.DeleteValue(k, APP_ID)
                except FileNotFoundError:
                    pass
        return True
    except OSError as e:
        log(f"autostart error: {e!r}")
        return False


def forget():
    """자동 실행과 시작 메뉴에서 이 프로그램을 뺀다(제거할 때). 다른 폴더에 있는 창가리기의 것은 그대로 둔다."""
    if _run_value() == _run_command():
        set_autostart(False)
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, APP_ID)
        except OSError:
            pass
    for p in _mine():
        try:
            if _same([read_shortcut(p)[0]], [target()[0]]):
                os.remove(p)
        except OSError as e:
            log(f"shortcut remove error: {type(e).__name__} {e.winerror}")


# ---------------------------------------------------------------- 시작 메뉴
def _mine():
    """시작 메뉴에 만들어 둔 바로 가기들. 이름은 바뀌므로 안에 적힌 ID 로 찾는다(사용자가 직접 만든 것은 건드리지 않는다)."""
    def ours(path):
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            return False
        return os.path.basename(path) == APP_NAME + ".lnk" or any(i.encode("utf-16-le") in data for i in TASKBAR_IDS)
    return [p for p in glob.glob(os.path.join(glob.escape(MENU), "*.lnk")) if ours(p)]


def _same(a, b):
    return [os.path.normcase(p) for p in a] == [os.path.normcase(p) for p in b]


def _place(mine):
    """만들 바로 가기의 경로. 다른 프로그램의 바로 가기와 이름이 같으면 번호를 붙인다."""
    base = name = re.sub(r'[\\/:*?"<>|]', " ", _shown[0]).strip(" .") or "프로그램"
    i = 2
    while True:
        path = os.path.join(MENU, name + ".lnk")
        if any(_same([path], [p]) for p in mine) or not os.path.exists(path):
            return path
        name, i = "%s (%d)" % (base, i), i + 1


def _right(path):
    exe, _args, icon = read_shortcut(path)
    here = target()[0]
    return _same((exe, icon), (here, _shown[1] or icon_path(here)))


def show_as(name, icon="", now=True):
    """시작 메뉴에 보일 이름과 아이콘 파일을 정한다. now = 이미 등록해 둔 것도 바로 바꾼다."""
    global _shown
    new, _shown = _shown != (name, icon), (name, icon)
    if new and now and start_menu_registered():
        register_start_menu()


def start_menu_registered():
    return bool(_mine())


def register_start_menu():
    exe, args, folder = target()
    mine = _mine()
    path = _place(mine)
    try:
        os.makedirs(MENU, exist_ok=True)
        for p in mine:
            if p != path and _same([p], [path]):        # 대소문자만 다르면 Windows 는 있던 파일의 이름을 그대로 둔다
                os.rename(p, path)
        write_shortcut(path, exe, args, folder, _shown[1] or icon_path(exe), _shown[0], taskbar_id(*_shown))
        for p in mine:
            if not _same([p], [path]):
                os.remove(p)
        return True
    except OSError as e:
        log(f"shortcut error: {type(e).__name__} {e.winerror}")
        return False


def unregister_start_menu():
    try:
        for p in _mine():
            os.remove(p)
        return True
    except OSError as e:
        log(f"shortcut remove error: {type(e).__name__} {e.winerror}")
        return False


def icon_path(exe):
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
        if _run_value() not in (None, _run_command()):          # '시작 앱'에서 꺼 두었어도 고친다. 켜지는 않는다
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, APP_ID, 0, winreg.REG_SZ, _run_command())
        mine = _mine()          # 가리키는 곳·이름·아이콘이 모두 맞으면 건드리지 않는다
        if mine and not ([os.path.basename(p) for p in mine] == [os.path.basename(_place(mine))] and _right(mine[0])):
            register_start_menu()
    except Exception as e:  # 시작을 막지 않는다
        log(f"heal error: {e!r}")
