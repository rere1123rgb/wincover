# -*- coding: utf-8 -*-
"""플로팅 버튼: 화면에 떠 있는 작은 버튼. 누르면 보스 키처럼 움직이고, 끌어서 옮긴다. 캡처에는 나오지 않는다."""
import ctypes
from ctypes import wintypes as wt

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .theme import px

SIZE, EDGE = 30, 10             # 지름과 화면 가장자리에서 띄우는 거리
FAINT, CLEAR = 0.4, 0.9         # 평소와 마우스를 올렸을 때의 진하기
_user32 = ctypes.WinDLL("user32")
_user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
_user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND] + [ctypes.c_int] * 4 + [wt.UINT]


class FloatButton(QWidget):
    own_affinity = True         # 캡처에서 뺄지 스스로 정한다(gui.HideOwnFilter 가 건드리지 않게)

    def __init__(self, on_press, on_moved):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        for a in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating):
            self.setAttribute(a)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAccessibleName("보스 키")
        self._press, self._moved = on_press, on_moved
        self._from = None           # 누른 자리(화면, 버튼 안)
        self._drag = self.hollow = False
        self.setWindowOpacity(FAINT)

    def enterEvent(self, ev):
        self.setWindowOpacity(CLEAR)

    def leaveEvent(self, ev):
        self.setWindowOpacity(FAINT)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, r = QPointF(self.width() / 2, self.height() / 2), self.width() / 2 - 1.5
        p.setPen(QPen(QColor(255, 255, 255, 190), 1.5))
        p.setBrush(QColor(110, 114, 120, 60 if self.hollow else 255))
        p.drawEllipse(c, r, r)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 210))
        p.drawEllipse(c, r * 0.3, r * 0.3)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._from, self._drag = (ev.globalPosition().toPoint(), ev.position().toPoint()), False

    def mouseMoveEvent(self, ev):
        if self._from is None:
            return
        at = ev.globalPosition().toPoint()
        self._drag = self._drag or (at - self._from[0]).manhattanLength() >= QApplication.startDragDistance()
        if self._drag:
            self.move(at - self._from[1])

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton or self._from is None:
            return
        self._from = None
        if self._drag:
            self._moved()
        elif self.rect().contains(ev.position().toPoint()):
            self._press()


class Floating(QObject):
    """설정과 지금 상태에 맞춰 버튼을 띄우고, 치우고, 제자리에 둔다."""

    def __init__(self, core):
        super().__init__()
        self.core, self.button, self._size, self._seen = core, None, 0, None
        self._t = QTimer(self, interval=1000)
        self._t.timeout.connect(self._on_top)
        core.changed.connect(self.sync)
        app = QApplication.instance()
        for signal in (app.screenAdded, app.screenRemoved, app.primaryScreenChanged):
            signal.connect(self._place_soon)
        for s in app.screens():
            s.availableGeometryChanged.connect(self._place_soon)
        app.screenAdded.connect(lambda s: s.availableGeometryChanged.connect(self._place_soon))
        self.sync()

    def sync(self):
        e = self.core.engine
        on = self.core.cfg["float_button"] and not e.panic and getattr(e, "away", "") != "screen"      # 화면 전체를 덮은 동안에는 비켜 준다
        b = self.button
        if not on:
            self._t.stop()
            if b is not None:
                b.hide()
            return
        if b is None:
            b = self.button = FloatButton(self._press, self._moved)
        if b.hollow != bool(e.vanished):
            b.hollow = bool(e.vanished)
            b.update()
        if self._size != px(SIZE):
            self._size = px(SIZE)
            b.setFixedSize(self._size, self._size)
            self.place()
        if not b.isVisible():
            self.place()
            b.show()
            self._seen = None
            self._t.start()
        seen = bool(self.core.remote_now())         # 원격으로 보는 화면은 캡처라서, 빼면 버튼을 쓸 수 없다
        if seen != self._seen:
            self._seen = seen
            _user32.SetWindowDisplayAffinity(int(b.winId()), 0 if seen else 0x11)

    def _on_top(self):
        if self.button is not None and self.button.isVisible():
            _user32.SetWindowPos(int(self.button.winId()), wt.HWND(-1), 0, 0, 0, 0, 0x13)      # TOPMOST, NOSIZE NOMOVE NOACTIVATE

    def _place_soon(self, *_):
        QTimer.singleShot(300, self, self.place)

    def place(self):
        """적어 둔 자리에. 그 모니터가 없으면 주 모니터의 같은 자리에 둔다(적어 둔 것은 그대로)."""
        if self.button is None or self.button._from is not None:
            return
        app, at = QApplication.instance(), self.core.cfg["float_at"]
        s = next((s for s in app.screens() if at and s.name() == at[0]), None) or app.primaryScreen()
        r = self._room(s)
        fx, fy = at[1:] if at else (1.0, 0.7)
        self.button.move(r.left() + round(fx * r.width()), r.top() + round(fy * r.height()))

    def _room(self, screen):
        """버튼의 왼쪽 위가 있을 수 있는 자리."""
        av, m = screen.availableGeometry(), px(EDGE)
        return QRect(av.left() + m, av.top() + m, max(1, av.width() - 2 * m - self._size), max(1, av.height() - 2 * m - self._size))

    def _moved(self):
        b = self.button
        mid = b.pos() + QPoint(b.width() // 2, b.height() // 2)
        s = QApplication.screenAt(mid) or b.screen() or QApplication.primaryScreen()
        r = self._room(s)
        self.core.set_value("float_at", [s.name(), *(round(min(1.0, max(0.0, v)), 4) for v in (
            (b.x() - r.left()) / r.width(), (b.y() - r.top()) / r.height()))])
        self.place()

    def _press(self):
        if not self.core.engine.vanished or self.core.let_in():     # 숨긴 것을 다시 보이는 버튼은 누구나 누를 수 있다
            self.core.engine.post("press")

    def close(self):
        self._t.stop()
        if self.button is not None:
            self.button.close()
