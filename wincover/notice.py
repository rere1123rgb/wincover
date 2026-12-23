# -*- coding: utf-8 -*-
"""화면 오른쪽 아래에 잠깐 뜨는 알림.

Windows 알림과 달리 캡처·녹화·화면 공유에 찍히지 않고, 알림 센터에도 남지 않는다.
"""
import ctypes
from ctypes import wintypes as wt

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAccessible, QAccessibleEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import theme
from .controls import broken, button, label, screen_at_cursor
from .theme import px

WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
STAY_MS = 5000
UNLOCK_H = 68               # 모니터 전체를 가렸을 때 오른쪽 아래에 있는 [가림 풀기]의 자리

_user32 = ctypes.WinDLL("user32")
_user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
_shell32 = ctypes.WinDLL("shell32")
_ntdll = ctypes.WinDLL("ntdll")


def quiet():
    """알림을 띄우지 않을 때인가: 전체 화면 프로그램이나 발표 중이거나, Windows 의 방해 금지가 켜져 있다."""
    v = ctypes.c_int(0)
    if _shell32.SHQueryUserNotificationState(ctypes.byref(v)) == 0 and v.value in (2, 3, 4):     # BUSY, 전체 화면 게임, 발표
        return True
    try:
        name = (wt.DWORD * 2)(0xA3BF1C75, 0x0D83063E)       # WNF_SHEL_QUIETHOURS_ACTIVE_PROFILE_CHANGED
        stamp, size, mode = wt.DWORD(), wt.DWORD(4), wt.DWORD()
        ok = _ntdll.NtQueryWnfStateData(ctypes.byref(name), None, None, ctypes.byref(stamp), ctypes.byref(mode), ctypes.byref(size))
        return ok == 0 and size.value == 4 and mode.value in (1, 2)
    except AttributeError:
        return False


class Notice(QWidget):
    own_affinity = True         # 캡처에서 뺄지 스스로 정한다(gui.HideOwnFilter 가 건드리지 않게)

    def __init__(self, text, icon, on_click, on_undo=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        for a in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating, Qt.WA_DeleteOnClose):
            self.setAttribute(a)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self._click = on_click
        box = QFrame()
        box.setObjectName("toast")
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(box)
        lay = QHBoxLayout(box)
        lay.setContentsMargins(px(14), px(9), px(6), px(9))
        lay.setSpacing(px(10))
        if not icon.isNull():
            pic = QLabel()
            pic.setPixmap(icon.pixmap(px(20), px(20)))
            lay.addWidget(pic)
        self.text = label("")
        self.text.setTextFormat(Qt.PlainText)
        self.text.ensurePolished()
        self.text.setText(broken(text, self.text.fontMetrics(), px(300)))
        lay.addWidget(self.text, 1)
        lay.addSpacing(px(4))
        self.undo = button("되돌리기", on_click=lambda: (self.close(), on_undo())) if on_undo else None
        if self.undo:
            lay.addWidget(self.undo)
        shut = button("", tip="닫기", on_click=self.close)
        theme.set_icon(shut, "close", "tip_text", 10)
        shut.setFixedSize(px(28), px(28))
        lay.addWidget(shut)
        self._t = QTimer(self, singleShot=True, interval=STAY_MS)
        self._t.timeout.connect(self.close)

    def pop(self, private, raised=False):
        """마우스가 있는 모니터에 띄운다. private = 캡처에 안 보이게, raised = [가림 풀기]를 덮지 않게 그 위에."""
        self.adjustSize()
        _user32.SetWindowDisplayAffinity(int(self.winId()), WDA_EXCLUDEFROMCAPTURE if private else WDA_NONE)
        av, m = screen_at_cursor().availableGeometry(), px(12)
        self.move(max(av.left(), av.right() + 1 - self.width() - m),
                  max(av.top(), av.bottom() + 1 - self.height() - (UNLOCK_H if raised else m)))
        self.show()
        self._t.start()
        QAccessible.updateAccessibility(QAccessibleEvent(self.text, QAccessible.Event.Alert))

    def enterEvent(self, ev):
        self._t.stop()

    def leaveEvent(self, ev):
        self._t.start()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.close()
            self._click()
