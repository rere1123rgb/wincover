# -*- coding: utf-8 -*-
"""창가리기 제거: 자동 실행과 시작 메뉴, (고르면) 설정, 프로그램 파일을 지운다(Qt 없음).
켜져 있는 실행 파일은 스스로 지울 수 없어서, 끝나기를 기다렸다가 지우는 일은 Windows 의 명령 처리기에 맡긴다.
프로그램 폴더에서는 우리 파일만 지우고, 폴더는 비었을 때만 없앤다."""
import ctypes
import os
import subprocess
import sys

from . import config, installer, shell

GUIDES = ("압축을 먼저 푼 뒤 WinCover.exe를 실행하세요.txt",)
WAIT = 60           # 끝나기를 이만큼(초) 기다린다. 그래도 켜져 있으면 아무 파일도 지우지 않는다


def possible():
    """지울 프로그램 폴더가 있는가(개발 중에는 없다)."""
    return bool(getattr(sys, "frozen", False)) and os.path.isfile(os.path.join(_lib(sys.executable), "assets.rcc"))


def _lib(exe):
    return os.path.join(os.path.dirname(exe), installer.LIB)


def _system():
    return os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32")


def command(exe):
    """실행 파일이 지워질 때까지 다시 해 보고, 지워지면 나머지를 지우는 명령."""
    folder = os.path.dirname(exe)
    rest = ['rmdir /s /q "%s"' % _lib(exe)] + ['del /f /q "%s"' % os.path.join(folder, n) for n in GUIDES] + ['rmdir "%s"' % folder]
    pause = '"%s" /t 1 /nobreak' % os.path.join(_system(), "timeout.exe")       # 이름이 같은 다른 프로그램이 PATH 에 있을 수 있다
    return '/d /c "(for /l %%i in (1,1,%d) do @if exist "%s" (del /f /q "%s" & if exist "%s" %s)) & if not exist "%s" (%s)"' % (
        WAIT, exe, exe, exe, pause, exe, " & ".join(rest))


def begin(exe=None):
    """파일 지우기를 맡긴다. 맡겼으면 True(이제 끝나야 한다). 관리자 권한이 필요한 폴더인데 거절하면 False."""
    exe = exe or sys.executable
    cmd = os.path.join(_system(), "cmd.exe")
    if installer.Files(exe).writable():
        try:
            subprocess.Popen('"%s" %s' % (cmd, command(exe)), cwd=_system(), creationflags=0x08000000, close_fds=True)     # CREATE_NO_WINDOW
            return True
        except OSError as e:
            config.log("uninstall error: %r" % (e,))
            return False
    run = ctypes.windll.shell32.ShellExecuteW
    run.restype = ctypes.c_void_p
    return (run(None, "runas", cmd, command(exe), _system(), 0) or 0) > 32


def finish(wipe):
    """가린 것을 다 되돌리고 끝나기 직전에. wipe = 설정도 지운다."""
    shell.forget()
    installer.Files(sys.executable).clean()
    if wipe:
        installer.drop(config.DATA_DIR)
    else:
        installer.drop(config.UPDATE_DIR)
