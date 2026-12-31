# -*- coding: utf-8 -*-
"""창가리기 시작점: 한 번에 하나만 실행, 엔진·화면·트레이를 묶는다."""
import ctypes
import ctypes.wintypes as wt
import getpass
import hashlib
import os
import subprocess
import sys
import threading
import time
import traceback

from . import APP_NAME, config, installer, uninstall
from . import version as _version


def _install_excepthook():
    def hook(t, v, tb):
        config.log("unhandled\n" + "".join(traceback.format_exception(t, v, tb)))

    def thook(args):
        hook(args.exc_type, args.exc_value, args.exc_traceback)
    sys.excepthook = hook
    threading.excepthook = thook


def _server_name():
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    return "WinCover-" + hashlib.sha1(user.encode("utf-8")).hexdigest()[:12]


def _wait_pid(argv, timeout_ms=20000):
    """관리자 권한으로 다시 켤 때: 이전 것이 끝날 때까지 기다린다."""
    try:
        pid = int(argv[argv.index("--wait-pid") + 1])
        k = ctypes.windll.kernel32
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, pid)       # SYNCHRONIZE
        if h:
            k.WaitForSingleObject(ctypes.c_void_p(h), timeout_ms)
            k.CloseHandle(ctypes.c_void_p(h))
    except (ValueError, IndexError, OSError):
        pass


def _claim(name, msg, seconds=20):
    """한 번에 하나만 실행: 내가 켜져도 되면 True. 이미 켜져 있으면 그쪽에 msg 를 보내고 False.
    동시에 켜지면 뮤텍스를 먼저 쥔 쪽만 뜨고, 쓰던 것이 막 끝나는 중이면 다 끝날 때까지 기다렸다가 뜬다."""
    from PySide6.QtNetwork import QLocalSocket
    k = ctypes.WinDLL("kernel32")
    k.CreateMutexW.restype = wt.HANDLE
    k.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    k.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
    end, lock = time.monotonic() + seconds, None
    while True:
        lock = lock or k.CreateMutexW(None, False, name)        # 관리자 권한으로 켜진 것이 있으면 못 연다
        mine = bool(lock) and k.WaitForSingleObject(lock, 0) in (0, 0x80)   # WAIT_ABANDONED: 쥔 채로 끝났다
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(500):
            sock.write(msg)
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return False
        if mine or time.monotonic() > end:
            return True
        time.sleep(0.1)


def _elevate(argv):
    """'항상 관리자 권한으로 실행': 관리자 권한으로 다시 켠다. 이미 그렇거나 사용자가 거절하면 False(지금 권한으로 쓴다)."""
    from .win import is_admin
    if is_admin():
        return False
    args = argv + ["--elevated"]
    if "--wait-pid" in args:            # 이미 기다린 것
        i = args.index("--wait-pid")
        del args[i:i + 2]
    args += ["--wait-pid", str(os.getpid())]
    script = [] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]
    run = ctypes.windll.shell32.ShellExecuteW
    run.restype = ctypes.c_void_p
    return (run(None, "runas", sys.executable, subprocess.list2cmdline(script + args), None, 1) or 0) > 32


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    _install_excepthook()
    if argv and argv[0] in installer.MODES:     # 받아서 풀어 놓은 새 버전으로 켜졌다: 설치만 한다
        return installer.main(argv)
    if not {"--updated", "--update-failed"} & set(argv) and installer.busy():
        return 0
    if "--wait-pid" in argv:
        _wait_pid(argv)

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtNetwork import QLocalServer
    from PySide6.QtWidgets import QApplication

    # 작업 표시줄이 python 아이콘이 아니라 창가리기 아이콘으로 묶이게(개발 실행에서도)
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("WinCover.App")
    except Exception:
        pass
    app = QApplication([sys.argv[0]] + argv)
    app.setEffectEnabled(Qt.UI_AnimateTooltip, False)       # 도움말이 펼쳐지는 동안 작은 창처럼 번쩍이지 않게
    # Qt 기본 문구(단축키 칸 "Press shortcut", 확인 창 단추 등)를 한국어로
    try:
        from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
        tr = QTranslator(app)
        if tr.load(QLocale(QLocale.Korean), "qtbase", "_",
                   QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
            app.installTranslator(tr)
            app._qt_ko = tr

    except Exception:
        pass
    # 화면을 스크롤하다가 마우스 아래의 선택 상자·슬라이더·숫자 칸 값이 바뀌지 않게:
    # 이런 칸에서는 휠을 값 바꾸기에 쓰지 않고 바깥 스크롤로 넘긴다(열린 목록 안에서는 그대로).
    try:
        from PySide6.QtCore import QEvent, QObject
        from PySide6.QtWidgets import (QAbstractScrollArea, QAbstractSlider, QAbstractSpinBox,
                                       QApplication, QComboBox, QScrollBar)

        class _NoWheel(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Wheel and isinstance(
                        obj, (QComboBox, QAbstractSlider, QAbstractSpinBox)) and \
                        not isinstance(obj, QScrollBar):
                    p = obj.parentWidget()
                    while p is not None and not isinstance(p, QAbstractScrollArea):
                        p = p.parentWidget()
                    if p is not None:       # 바깥 스크롤 영역을 대신 굴린다
                        QApplication.sendEvent(p.verticalScrollBar(), ev)
                    return True
                return False
        app._no_wheel = _NoWheel(app)
        app.installEventFilter(app._no_wheel)
    except Exception:
        pass
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("WinCover")
    app.setApplicationDisplayName(APP_NAME)
    app.setStyle("Fusion")

    # ---- 하나만 실행
    name = _server_name()
    if not _claim(name, b"restart" if "--restart" in argv else b"tray" if "--tray" in argv else b"show"):
        return 0
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(name):
        config.log("local server listen failed: " + server.errorString())
    if not {"--updated", "--update-failed"} & set(argv) and installer.busy():       # 쓰던 것이 업데이트하려고 막 끝났다
        return 0

    from . import engine as eng
    cfg = config.load()
    if cfg["as_admin"] and not {"--updated", "--update-failed", "--elevated"} & set(argv) and _elevate(argv):
        return 0
    eng.INCLUDE_OWN = bool(cfg.get("pick_own_windows", False))
    engine = eng.Engine(cfg)
    engine.launch()             # 화면을 준비하는 동안 함께 준비한다
    from . import theme
    from .gui import Core, MainWindow, Tray
    theme.setup(app)
    theme.set_scale(cfg["ui_scale"])
    engine.ready.wait(5)
    config.log("start build=%s" % _version.BUILD)

    core = Core(cfg, engine)
    # 폴더를 옮긴 경우 자동 실행·시작 메뉴가 새 위치를 가리키게(뒤에서, 시작을 늦추지 않게)
    from . import disguise, shell
    disguise.follow_start_menu()
    threading.Thread(target=shell.heal, daemon=True).start()

    core.instance_release = server.close
    core.instance_restore = lambda: server.listen(name)
    core.bring_back()
    win = MainWindow(core)
    tray = Tray(core, win)
    from .floating import Floating
    floating = Floating(core, lambda: core.let_in() and win.show_settings("boss"))

    def on_conn():
        c = server.nextPendingConnection()
        if c is None:
            return
        c.waitForReadyRead(200)
        msg = bytes(c.readAll())
        if msg.startswith(b"show"):
            engine.post("reopened")
            win.show_and_raise()
        elif msg.startswith(b"restart") and not getattr(sys, "frozen", False):
            # 개발용: 코드를 고친 뒤 "pythonw wincover_main.pyw --restart" 로 가리던 창을 지킨 채 다시 켠다
            QTimer.singleShot(0, lambda: core.relaunch(hidden=not win.isVisible()))
        c.disconnectFromServer()
    server.newConnection.connect(on_conn)

    def shutdown():
        floating.close()
        server.close()          # 끝나는 중에 또 켜면 그쪽이 기다렸다가 뜨게
        try:
            config.save(core._cfg_to_save())    # 엔진을 끄면 가릴 대상 목록이 비므로 먼저 저장한다
        finally:
            engine.stop(timeout=15)
    app.aboutToQuit.connect(shutdown)

    # ---- 시작 옵션
    updated = "--updated" in argv
    failed = "--update-failed" in argv
    show = installer.window_was_open() if updated or failed else "--tray" not in argv
    if updated or failed:       # 창을 보고 있었으면 창에서, 아니면 화면 귀퉁이에서 알린다
        say, why = core.toast.emit if show else tray.message, installer.why()
        if failed and show and why:
            QTimer.singleShot(800, lambda: win.tell_update_failed(why))
        else:
            QTimer.singleShot(800, lambda: say("새 버전으로 업데이트했어요" if updated else "업데이트하지 못해 이전 버전으로 되돌렸어요"))
    elif "--restore" in argv:
        from .win import is_admin
        text = "관리자 권한으로 다시 시작했어요" if is_admin() else "다시 시작했어요"
        QTimer.singleShot(800, lambda: core.toast.emit(text))
    if config.damaged:
        QTimer.singleShot(1200, lambda: core.toast.emit(
            "설정 파일을 읽지 못해서 기본 설정으로 시작했어요. 원래 파일은 settings.json.bad에 있어요"))
    if "--add" in argv:
        i = argv.index("--add")
        if i + 1 < len(argv):
            text = argv[i + 1].lower()
            for h, label in eng.list_windows():
                if text in label.lower():
                    engine.post("add", h, label)

    if show:
        if cfg["password"]:
            QTimer.singleShot(0, win.show_and_raise)
        else:
            win.show_and_raise() if updated or failed else win.show()
        if not cfg.get("first_run_done"):
            QTimer.singleShot(0, lambda: win.open_wizard(first_run=True))
    QTimer.singleShot(1500, installer.mark_started)
    core.start_background_checks()
    code = app.exec()
    if core.removing is not None:
        uninstall.finish(core.removing)
    return code

