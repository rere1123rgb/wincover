# -*- coding: utf-8 -*-
"""플로팅 버튼: 화면에 떠 있는 작은 버튼. 누르면 보스 키처럼 움직이고, 끌어서 옮긴다. 캡처에는 나오지 않는다."""
import ctypes
from ctypes import wintypes as wt

import os

from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from . import disguise
from .theme import px

SIZES = {"circle": (30, 30), "dot": (16, 16), "ring": (30, 30), "bar": (12, 56), "icon": (34, 34), "file": (34, 34)}
EDGE = 10                       # 화면 가장자리에서 띄우는 거리
CLEAR = 0.9                     # 마우스를 올렸을 때의 진하기
_user32 = ctypes.WinDLL("user32")
_user32.GetForegroundWindow.restype = wt.HWND
_user32.SetForegroundWindow.argtypes = [wt.HWND]
_user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
_user32.SetWindowPos.argtypes = [wt.HWND, wt.HWND] + [ctypes.c_int] * 4 + [wt.UINT]


class FloatButton(QWidget):
    own_affinity = True         # 캡처에서 뺄지 스스로 정한다(gui.HideOwnFilter 가 건드리지 않게)

    def __init__(self, on_press, on_moved, on_menu):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        for a in (Qt.WA_TranslucentBackground, Qt.WA_ShowWithoutActivating):
            self.setAttribute(a)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self.setAccessibleName("보스 키")
        self._press, self._moved, self._menu = on_press, on_moved, on_menu
        self._from = None           # 누른 자리(화면, 버튼 안)
        self._drag = self.hollow = False
        self.look, self.icon, self.faint = "circle", QIcon(), 1.0

    def show_as(self, look, icon, faint, hollow):
        """모양, 그림, 평소의 진하기, 창을 숨겨 둔 동안인가."""
        self.look, self.icon, self.faint, self.hollow = look, icon, faint, hollow
        self.setWindowOpacity(max(CLEAR, faint) if self.underMouse() else faint)
        self.update()

    def enterEvent(self, ev):
        self.setWindowOpacity(max(CLEAR, self.faint))

    def leaveEvent(self, ev):
        self.setWindowOpacity(self.faint)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))         # 고리의 가운데나 아이콘의 빈 곳도 눌리게
        if self.look in ("icon", "file") and not self.icon.isNull():
            p.setOpacity(0.5 if self.hollow else 1)
            self.icon.paint(p, self.rect().adjusted(1, 1, -1, -1))
            return
        c, r = QPointF(self.width() / 2, self.height() / 2), self.width() / 2 - 1.5
        gray = QColor(110, 114, 120, 60 if self.hollow else 255)
        if self.look == "ring":
            p.setBrush(Qt.NoBrush)
            for color, w in ((QColor(255, 255, 255, 190), px(6)), (gray, px(3))):
                p.setPen(QPen(color, w))
                p.drawEllipse(c, r - px(3), r - px(3))
            return
        p.setPen(QPen(QColor(255, 255, 255, 190), 1.5))
        p.setBrush(gray)
        if self.look == "bar":
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), r, r)
            return
        p.drawEllipse(c, r, r)
        if self.look != "dot":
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
        if ev.button() == Qt.RightButton and self._from is None and self.rect().contains(ev.position().toPoint()):
            self._menu(ev.globalPosition().toPoint())
        if ev.button() != Qt.LeftButton or self._from is None:
            return
        self._from = None
        if self._drag:
            self._moved()
        elif self.rect().contains(ev.position().toPoint()):
            self._press()


class Floating(QObject):
    """설정과 지금 상태에 맞춰 버튼을 띄우고, 치우고, 제자리에 둔다."""

    def __init__(self, core, open_settings=lambda: None):
        super().__init__()
        self.open_settings = open_settings
        self.core, self.button, self._size, self._seen, self._sig, self._at = core, None, (0, 0), None, None, None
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
            b = self.button = FloatButton(self._press, self._moved, self._menu)
        cfg = self.core.cfg
        look = cfg["float_look"]
        sig = look, cfg["float_icon"], cfg["float_file"], cfg["float_clear"], bool(e.vanished) and cfg["float_do"] == "vanish"
        if sig != self._sig:
            self._sig = sig
            icon = disguise.icon(cfg["float_icon"]) if look == "icon" else \
                QIcon(os.path.join(disguise.FOLDER, cfg["float_file"])) if look == "file" and cfg["float_file"] else QIcon()
            b.show_as(look, icon, 1 - cfg["float_clear"] / 100, sig[-1])
        size = tuple(px(n) for n in SIZES[look])
        if self._size != size or self._at != cfg["float_at"]:
            self._size, self._at = size, cfg["float_at"]
            b.setFixedSize(*size)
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
        return QRect(av.left() + m, av.top() + m, max(1, av.width() - 2 * m - self._size[0]), max(1, av.height() - 2 * m - self._size[1]))

    def _moved(self):
        b = self.button
        mid = b.pos() + QPoint(b.width() // 2, b.height() // 2)
        s = QApplication.screenAt(mid) or b.screen() or QApplication.primaryScreen()
        r = self._room(s)
        self.core.set_value("float_at", [s.name(), *(round(min(1.0, max(0.0, v)), 4) for v in (
            (b.x() - r.left()) / r.width(), (b.y() - r.top()) / r.height()))])
        self.place()

    def _press(self):
        back = self.core.engine.vanished and self.core.cfg["float_do"] == "vanish"
        if not back or self.core.let_in():     # 숨긴 것을 다시 보이는 버튼은 누구나 누를 수 있다
            self.core.engine.post("press")

    def _name(self):
        """누르면 하는 일."""
        return "화면 가리기" if self.core.cfg["float_do"] == "panic" else "숨긴 창 다시 보기" if self.core.engine.vanished else "창 숨기기"

    def _menu(self, at):
        """오른쪽 클릭 메뉴."""
        m = QMenu(self.button)
        m.own_affinity = True
        todo = {m.addAction(self._name()): self._press}
        m.addSeparator()
        if self.core.cfg["float_at"]:
            todo[m.addAction("처음 위치로")] = lambda: self.core.set_value("float_at", [])
        todo[m.addAction("버튼 없애기")] = lambda: self.core.set_option("float_button", False)
        todo[m.addAction("설정")] = self.open_settings
        _user32.SetWindowDisplayAffinity(int(m.winId()), 0 if self._seen else 0x11)
        before = _user32.GetForegroundWindow()
        _user32.SetForegroundWindow(int(self.button.winId()))       # 앞에 있는 프로그램이 아니면 바깥을 클릭해도 메뉴가 안 닫힌다
        self._t.stop()                  # 버튼이 메뉴 위로 올라오지 않게
        try:
            picked = self._ask(m, at)
        finally:
            if before and _user32.GetForegroundWindow() == int(self.button.winId()):
                _user32.SetForegroundWindow(before)
            if self.button.isVisible():
                self._t.start()
        m.deleteLater()
        if picked in todo:
            todo[picked]()

    @staticmethod
    def _ask(m, at):
        return m.exec(at)

    def close(self):
        self._t.stop()
        if self.button is not None:
            self.button.close()
