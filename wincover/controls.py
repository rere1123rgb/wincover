# -*- coding: utf-8 -*-
"""창가리기 화면 부품 중 작은 것들: 스위치, 도움말(?), 설정 줄, 왼쪽 메뉴 버튼, 알림 막대.

색·크기는 theme 에서만 가져온다. gui.py·widgets.py 는 불러오지 않는다(순환 방지).
"""
import html
import math

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractButton, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QToolTip, QVBoxLayout, QWidget)

from . import theme
from .theme import px

TAB_FOCUS = (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)
ARROWS = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}


def repolish(w, deep=False):
    """속성(property)이 바뀐 뒤 모양을 다시 입힌다."""
    for x in [w] + (w.findChildren(QWidget) if deep else []):
        x.style().unpolish(x)
        x.style().polish(x)


def set_quietly(w, setter, value):
    """신호 없이 값을 넣는다(화면을 설정에 맞출 때)."""
    w.blockSignals(True)
    try:
        setter(value)
    finally:
        w.blockSignals(False)


def set_checked(w, on):
    if w.isChecked() != bool(on):
        set_quietly(w, w.setChecked, bool(on))
        w.update()


def rich_tip(text):
    """긴 도움말이 한 줄로 길게 뜨지 않게 한다."""
    return "<div>%s</div>" % html.escape(text).replace("\n", "<br>")


def plain_tip(text):
    """창 제목이나 이름이 든 도움말. 제목에 <img> 같은 것이 있어도 적힌 그대로 보인다."""
    return rich_tip(text) if "<" in text or "&" in text else text


def label(text="", name="", wrap=False):
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    if wrap:
        w.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    elif name in ("tag", "badge", "keycap"):        # 줄 높이만큼 늘어나지 않게
        w.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return w


def broken(text, fm, most):
    """most 픽셀보다 긴 줄을 낱말 사이에서 나눈 글. 낱말 하나가 더 길면(파일 경로 등) 글자 사이에서 나눈다."""
    out = []
    for line in text.split("\n"):
        while fm.horizontalAdvance(line) > most:
            n = len(line) - 1
            while n > 1 and fm.horizontalAdvance(line[:n].rstrip()) > most:
                n -= 1
            at = line.rfind(" ", 1, n + 1)
            out.append(line[:at if at > 0 else n].rstrip())
            line = line[at if at > 0 else n:].lstrip()
        out.append(line)
    return "\n".join(out)


def button(text, name="", icon="", tip="", on_click=None, icon_color="text"):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    if icon:
        theme.set_icon(b, icon, icon_color, gap=6 if text else 0)
    if tip:
        b.setToolTip(tip)
        if not text:
            b.setAccessibleName(tip)
    if on_click:
        b.clicked.connect(lambda _=False: on_click())
    return b


def icon_button(icon, tip, on_click=None):
    """글자 없는 버튼. 이름은 도움말로 보인다."""
    b = button("", "icon", icon, tip, on_click, "muted")
    b.setFixedSize(px(30), px(30))
    return b


class ClearEdit(QLineEdit):
    """[×]로 비우는 입력칸. icon = 왼쪽에 보일 그림. (Qt 가 넣어 주는 것들은 16px 로 고정이라 화면 배율을 따르지 않는다)"""

    def __init__(self, text="", icon=""):
        super().__init__(text)
        self._icon = icon
        self.btn_clear = icon_button("close", "지우기", self._empty)
        self.btn_clear.setParent(self)
        self.btn_clear.setFixedSize(px(20), px(20))
        self.btn_clear.setFocusPolicy(Qt.NoFocus)
        theme.set_icon(self.btn_clear, "close", "muted", 10)
        self.textChanged.connect(self.rescaled)
        self.rescaled()

    def _empty(self):
        self.clear()
        self.textEdited.emit("")

    def rescaled(self):
        on = bool(self.text()) and self.isEnabled()
        self.btn_clear.setVisible(on)
        self.setTextMargins(px(26) if self._icon else 0, 0, px(15) if on else 0, 0)
        s = px(20)
        self.btn_clear.setGeometry(self.width() - px(5) - s, (self.height() - s) // 2, s, s)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.rescaled()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == QEvent.EnabledChange:
            self.rescaled()

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self._icon:
            s = px(16)
            QPainter(self).drawPixmap(px(7), (self.height() - s) // 2,
                                      theme.pixmap(self._icon, s, "muted", self.devicePixelRatioF()))


# ------------------------------------------------------------------ 스위치
class Switch(QAbstractButton):
    """켜기/끄기 스위치. small = 목록·설정 줄용. inverse = 파란 바탕 위에 놓일 때."""

    def __init__(self, small=False, name="", inverse=False):
        super().__init__()
        self.setCheckable(True)
        self.inverse = inverse
        self._small = small
        self._at = None                 # 손잡이 자리 0~1. None = 아직 그린 적 없음
        self._goal = None
        self._ring = False
        self._an = QVariantAnimation(self)
        self._an.setDuration(130)
        self._an.setEasingCurve(QEasingCurve.OutCubic)
        self._an.valueChanged.connect(self._step)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        if name:
            self.setAccessibleName(name)

    def sizeHint(self):
        return QSize(px(38), px(22)) if self._small else QSize(px(52), px(30))

    minimumSizeHint = sizeHint

    def _step(self, v):
        self._at = float(v)
        self.update()

    def focusInEvent(self, ev):
        self._ring = ev.reason() in TAB_FOCUS
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self._ring = False
        super().focusOutEvent(ev)

    def paintEvent(self, ev):
        goal = 1.0 if self.isChecked() else 0.0
        if goal != self._goal:
            first, self._goal = self._goal is None, goal
            self._an.stop()
            if first or not theme.animations_on():
                self._at = goal
            else:
                self._an.setStartValue(self._at)
                self._an.setEndValue(goal)
                self._an.start()
        at, on, ok = self._at, self.isChecked(), self.isEnabled()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        inv = self.inverse and on
        track = theme.c("on_accent" if inv else "accent" if on else "off")
        if not ok:
            track.setAlpha(110)
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        gap = r.height() * 0.14
        d = r.height() - gap * 2
        x = r.left() + gap + (r.width() - gap * 2 - d) * at
        p.setBrush(theme.c("accent" if inv else "on_accent"))
        p.drawEllipse(QRectF(x, r.top() + gap, d, d))
        if self._ring:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(theme.c("text"), 1.5))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.75, 0.75, -0.75, -0.75), r.height() / 2, r.height() / 2)


def run(dlg):
    """창을 띄워 결과를 받는다. 닫힌 뒤에는 지운다(안 지우면 부모 창에 달린 채 계속 쌓인다)."""
    r = dlg.exec()
    dlg.deleteLater()
    return r


def show_if(w, on):
    """보이거나 숨긴다. 아직 어디에도 안 넣은 것을 보이게 하면 작은 창으로 따로 떴다 사라지므로, 그때는 숨기기만 한다
    (숨기지 않은 것은 넣은 곳이 보일 때 함께 보인다)."""
    if not on:
        w.hide()
    elif w.parentWidget() is not None:
        w.show()


# ------------------------------------------------------------------ 도움말(?)
class HelpPop(QFrame):
    """물음표를 눌렀을 때의 설명. 마우스를 치워도 남아 있고, 아무 데나 누르거나 Esc 를 누르면 닫힌다."""

    def __init__(self, dot):
        super().__init__(dot, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setObjectName("helpPop")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.text = QLabel(dot.toolTip(), self)
        self.text.setWordWrap(True)
        self.text.ensurePolished()
        fm = self.text.fontMetrics()
        longest = max(fm.horizontalAdvance(t) for t in dot.accessibleDescription().split("\n"))
        self.text.setFixedWidth(min(longest + px(4), px(340)))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(12), px(9), px(12), px(9))
        lay.addWidget(self.text)
        self.adjustSize()
        at = dot.mapToGlobal(QPoint(0, dot.height() + px(4)))
        av = (QGuiApplication.screenAt(at) or dot.screen()).availableGeometry()
        x = max(av.left(), min(at.x() - px(12), av.right() - self.width() + 1))
        y = at.y() if at.y() + self.height() <= av.bottom() else at.y() - dot.height() - px(8) - self.height()
        self.move(x, max(av.top(), y))

    def mousePressEvent(self, ev):
        dot = self.parentWidget()       # 물음표를 다시 눌러 닫을 때는 또 열리지 않게, 다른 것을 누르면 그것은 눌리게
        self.setAttribute(Qt.WA_NoMouseReplay, dot.rect().contains(dot.mapFromGlobal(ev.globalPosition().toPoint())))
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self.rect().contains(ev.position().toPoint()):
            self.close()

    def keyPressEvent(self, ev):
        self.close()


class HelpDot(QAbstractButton):
    """작은 물음표. 마우스를 올리면 설명이 보이고, 누르면 설명이 닫을 때까지 떠 있다."""

    def __init__(self, text):
        super().__init__()
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAccessibleName("도움말")
        self.setToolTipDuration(60000)
        self.set_text(text)
        self.clicked.connect(self._show)

    def set_text(self, text):
        self.setToolTip(rich_tip(text) if text else "")
        self.setAccessibleDescription(text)
        show_if(self, text)

    def sizeHint(self):
        return QSize(px(18), px(18))

    minimumSizeHint = sizeHint

    def _show(self):
        QToolTip.hideText()
        HelpPop(self).show()

    def event(self, ev):
        if ev.type() == QEvent.ToolTip and self.findChild(HelpPop):
            return True                 # 눌러서 떠 있는 동안에는 겹쳐 뜨지 않게
        return super().event(ev)

    def enterEvent(self, ev):
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self.update()
        super().leaveEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        n = px(14)
        r = QRectF((self.width() - n) / 2, (self.height() - n) / 2, n, n)
        theme.paint_icon(p, "question", r, theme.c("accent_text" if self.underMouse() or self.hasFocus() else "faint"))


# ------------------------------------------------------------------ 글이 길면 ...로 줄이는 라벨
class ElidedLabel(QLabel):
    clicked = Signal()

    def __init__(self, text="", name="", grow=True):
        """grow=False 면 글 길이만큼만 자리를 쓴다(모자라면 줄어든다)."""
        super().__init__()
        self._full = text
        if name:
            self.setObjectName(name)
        self.setSizePolicy(QSizePolicy.Ignored if grow else QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.setToolTip(plain_tip(text))

    def text(self):
        return self._full

    def setFullText(self, t):
        if t != self._full:
            self._full = t
            self.setToolTip(plain_tip(t))
            self.updateGeometry()
            self.update()

    def minimumSizeHint(self):
        fm, grow = self.fontMetrics(), self.sizePolicy().horizontalPolicy() == QSizePolicy.Ignored
        return QSize(min(fm.averageCharWidth() * (8 if grow else 5), fm.horizontalAdvance(self._full) + 2), fm.height())

    def sizeHint(self):
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._full) + 2, fm.height())

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setPen(self.palette().color(self.foregroundRole()))
        t = self.fontMetrics().elidedText(self._full, Qt.ElideRight, self.width())
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, t)

    def mousePressEvent(self, ev):
        self.clicked.emit()


# ------------------------------------------------------------------ 설정 줄
class BellMark(QWidget):
    """알림 스위치 옆의 종. 스위치를 따라 바뀌고, 눌러도 스위치가 바뀐다."""

    def __init__(self, switch):
        super().__init__()
        self.switch, self.shown = switch, ""
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        switch.installEventFilter(self)

    def name(self):
        return "bell" if self.switch.isChecked() else "bell_off"

    def sizeHint(self):
        return QSize(px(18), px(18))

    minimumSizeHint = sizeHint

    def eventFilter(self, o, ev):
        if ev.type() == QEvent.Paint and self.shown != self.name():     # 신호 없이 바뀌었을 때도
            self.update()
        return False

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self.switch.click()

    def paintEvent(self, ev):
        self.shown = self.name()
        p = QPainter(self)
        theme.paint_icon(p, self.shown, QRectF(self.rect()), theme.c("muted"))


class Row(QWidget):
    """설정 한 줄: 왼쪽에 이름(+ ?)과 한 줄 설명, 오른쪽에 스위치·버튼. Box 안에 쌓는다.
    sub = 바로 윗줄에 딸린 줄(들여쓴다)."""

    def __init__(self, title, *controls, note="", help="", sub=False):
        super().__init__()
        self.sub = sub
        self.controls = controls
        self.switch = next((c for c in controls if isinstance(c, Switch)), None)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(px(34 if sub else 16), px(9), px(14), px(9))
        self.v.setSpacing(px(8))
        line = QHBoxLayout()
        line.setSpacing(px(8))
        self.v.addLayout(line)
        left = QVBoxLayout()
        left.setSpacing(px(1))
        head = QHBoxLayout()
        head.setSpacing(px(3))
        self.title = label(title)
        head.addWidget(self.title)
        self.help = HelpDot(help)
        head.addWidget(self.help)
        self.tag = label("", "tag")
        self.tag.setProperty("kind", "on")
        self.tag.hide()
        head.addWidget(self.tag)
        head.addStretch(1)
        left.addStretch(1)
        left.addLayout(head)
        self.note = label(note, "note", wrap=True)
        show_if(self.note, note)
        left.addWidget(self.note)
        left.addStretch(1)
        line.addLayout(left, 1)
        for w in controls:
            line.addWidget(w, 0, Qt.AlignVCenter)
        self.setMinimumHeight(px(44))
        if self.switch is not None and not self.switch.accessibleName():
            self.switch.setAccessibleName(title)

    def set_note(self, text, warn=False):
        if text != self.note.text():
            self.note.setText(text)
            show_if(self.note, text)
        if self.note.objectName() != ("warn" if warn else "note"):
            self.note.setObjectName("warn" if warn else "note")
            repolish(self.note)

    def set_tag(self, text):
        """이름 옆의 작은 표시. 빈 글이면 없앤다."""
        self.tag.setText(text)
        self.tag.setVisible(bool(text))

    def add_below(self, w):
        """이 줄 아래쪽에 넓게 들어갈 것(목록·입력칸)."""
        self.v.addWidget(w)
        return w

    def mouseReleaseEvent(self, ev):
        """이름이나 설명을 눌러도 스위치가 바뀐다."""
        pos = ev.position().toPoint()
        hit = self.childAt(pos)
        if (ev.button() == Qt.LeftButton and self.switch is not None and self.switch.isEnabled()
                and hit in (self.title, self.note)):
            self.switch.click()
        super().mouseReleaseEvent(ev)

    def paintEvent(self, ev):
        if self.y() > 2:                # 맨 윗줄이 아니면 위쪽에 가는 줄
            p = QPainter(self)
            x = px(34 if self.sub else 16)
            p.fillRect(QRectF(x, 0, self.width() - x, 1), theme.c("line"))


class Box(QFrame):
    """설정 줄을 묶는 흰 상자."""

    def __init__(self):
        super().__init__()
        self.setObjectName("box")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(1, 1, 1, 1)
        self.lay.setSpacing(0)
        self.title = None               # 위에 붙은 제목 글(Page.box)
        self._glow = None

    def add(self, row):
        self.lay.addWidget(row)
        return row

    def take(self, row):
        """줄을 뺀다."""
        self.lay.removeWidget(row)
        row.hide()
        row.deleteLater()

    def flash(self):
        """바로 가기로 왔을 때 여기라고 알려 준다: 둘레가 두 번 빛난다."""
        if self._glow is None:
            self._glow = _Glow(self)
        self._glow.start()


class _Glow(QWidget):
    """상자 위에 겹치는 빛나는 테두리."""

    def __init__(self, box):
        super().__init__(box)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._k = 0.0
        self._an = QVariantAnimation(self)
        self._an.setDuration(1700)
        self._an.setStartValue(0.0)
        self._an.setEndValue(1.0)
        self._an.valueChanged.connect(self._step)
        self._an.finished.connect(self.hide)

    def start(self):
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self._an.stop()
        self._an.start()

    def _step(self, v):
        self._k = float(v)
        self.setGeometry(self.parentWidget().rect())
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = min(1.0, (1.0 - self._k) * 6) if not theme.animations_on() else 0.5 - 0.5 * math.cos(self._k * 4 * math.pi)
        col = theme.c("accent")
        col.setAlphaF(0.95 * k)
        p.setPen(QPen(col, px(3)))
        col.setAlphaF(0.07 * k)
        p.setBrush(col)
        m = px(3) / 2
        p.drawRoundedRect(QRectF(self.rect()).adjusted(m, m, -m, -m), px(10), px(10))


class Page(QScrollArea):
    """설정 한 쪽: 제목 있는 상자를 위에서부터 쌓는다."""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        host = QWidget()
        self.lay = QVBoxLayout(host)
        self.lay.setContentsMargins(px(4), px(2), px(14), px(16))
        self.lay.setSpacing(px(7))
        self.lay.addStretch(1)
        self.setWidget(host)

    def add(self, w):
        self.lay.insertWidget(self.lay.count() - 1, w)
        return w

    def box(self, title=""):
        b = Box()
        if title:
            b.title = label(title, "group")
            b.title.setContentsMargins(px(4), px(8) if self.lay.count() > 1 else 0, 0, 0)
            self.add(b.title)
        return self.add(b)

    def go_to(self, box):
        """그 상자가 맨 위에 오게 하고, 여기라고 알려 준다."""
        self.widget().layout().activate()
        self.verticalScrollBar().setValue((box.title or box).y())
        box.flash()


class FitScroll(QScrollArea):
    """내용 높이만큼 자리를 차지하다가, 창이 낮아서 모자라면 스크롤된다(최소 높이 px(least))."""

    def __init__(self, inner, least):
        super().__init__()
        self._least, self._had = least, 0
        self.whole = False                      # 줄이지 않고 다 편다
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.setWidget(inner)
        inner.setAutoFillBackground(False)      # setWidget 이 켠다: 바깥 상자의 색이 비치게
        inner.installEventFilter(self)

    def full_height(self):
        lay = self.widget().layout()
        return lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()

    def hidden_height(self):
        """최소 높이로 줄이면 안 보이게 될 높이."""
        return self.full_height() - self.minimumSizeHint().height()

    def sizeHint(self):
        return QSize(self.widget().sizeHint().width(), self.full_height())

    def minimumSizeHint(self):
        h = self.full_height()
        return QSize(self.widget().minimumSizeHint().width(), h if self.whole else min(px(self._least), h))

    def _check(self):
        h = self.full_height()
        if h != self._had:
            self._had = h
            self.updateGeometry()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._check()

    def eventFilter(self, o, ev):
        if ev.type() == QEvent.LayoutRequest:
            self._check()
        return super().eventFilter(o, ev)


class NavButton(QAbstractButton):
    """설정 창 왼쪽 메뉴의 한 칸."""

    def __init__(self, icon, text):
        super().__init__()
        self.setText(text)
        self._icon = icon
        self._ring = self._short = False
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_short(self, on):
        """아이콘만 남긴다."""
        if on != self._short:
            self._short = on
            self.setToolTip(self.text() if on else "")
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        if self._short:
            return QSize(px(44), px(38))
        f = self.font()
        f.setBold(True)
        return QSize(px(42) + QFontMetrics(f).horizontalAdvance(self.text()) + px(14), px(38))

    minimumSizeHint = sizeHint

    def enterEvent(self, ev):
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self.update()
        super().leaveEvent(ev)

    def focusInEvent(self, ev):
        self._ring = ev.reason() in TAB_FOCUS
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self._ring = False
        super().focusOutEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if on or self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(theme.c("soft" if on else "hover"))
            p.drawRoundedRect(r, px(7), px(7))
        if on:
            h = px(16)
            p.setBrush(theme.c("accent"))
            p.drawRoundedRect(QRectF(r.left() + 1, r.center().y() - h / 2, px(3), h), 1.5, 1.5)
        if self._ring:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(theme.c("accent"), 1.5))
            p.drawRoundedRect(r, px(7), px(7))
        n = px(16)
        theme.paint_icon(p, self._icon, QRectF(px(14), (self.height() - n) / 2, n, n),
                         theme.c("accent_text" if on else "muted"))
        if self._short:
            return
        f = self.font()
        f.setBold(on)
        p.setFont(f)
        p.setPen(theme.c("accent_text" if on else "text"))
        p.drawText(QRectF(px(42), 0, self.width() - px(46), self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())


# ------------------------------------------------------------------ 누르면 창이 열리는 것이 섞인 버튼들
class TileKeys:
    """나란히 놓인 버튼에 섞어 쓰는 것: 방향키로는 옮겨 다니기만 하고 스페이스나 엔터로 누른다.
    (Qt 는 하나를 고르는 버튼이면 방향키로 옮기면서 누르기까지 해서, 지나가기만 해도 창이 열린다)"""
    opens = False                   # 이미 고른 것을 눌러도 창이 열린다

    def keyPressEvent(self, ev):
        if ev.key() in ARROWS:
            (dx, dy), at, near = ARROWS[ev.key()], self.geometry().center(), {}
            for b in self.parentWidget().findChildren(type(self)):
                d = b.geometry().center() - at
                ahead, aside = d.x() * dx + d.y() * dy, abs(d.x() * dy + d.y() * dx)
                if ahead > aside and b.isEnabled() and not b.isHidden():
                    near[ahead + aside] = b
            if near:
                near[min(near)].setFocus(Qt.TabFocusReason)
            else:
                ev.ignore()
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter) and (self.opens or not self.isChecked()):
            self.click()
        else:                       # 이미 고른 것에서 친 엔터는 창의 기본 버튼으로 간다
            super().keyPressEvent(ev)


# ------------------------------------------------------------------ 적용 화면(내 화면·공유 화면) 고르기
class ScopeCard(TileKeys, QAbstractButton):
    """작은 화면 두 개로 어느 쪽이 가려지는지 보여 주는 버튼. mine·shared = 그 화면에서 가리는가."""

    def __init__(self, title, mine, shared):
        super().__init__()
        self.setText(title)
        self._on = (mine, shared)
        self._ring = False
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setAccessibleName(title)

    def sizeHint(self):
        return QSize(px(150), px(112))

    def minimumSizeHint(self):
        return QSize(px(110), px(112))

    def enterEvent(self, ev):
        self.update()
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self.update()
        super().leaveEvent(ev)

    def focusInEvent(self, ev):
        self._ring = ev.reason() in TAB_FOCUS
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self._ring = False
        super().focusOutEvent(ev)

    def nextCheckState(self):
        """누른 것만으로는 바뀌지 않는다(안내를 확인한 뒤 바뀐다)."""

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(theme.c("accent" if on or self._ring else "soft_edge" if self.underMouse() else "line"),
                      2 if on else 1))
        p.setBrush(theme.c("soft" if on else "surface"))
        p.drawRoundedRect(r, px(9), px(9))
        gap, w, h = px(10), min(px(58), (self.width() - px(34)) / 2), px(37)
        x, y = (self.width() - 2 * w - gap) / 2, px(13)
        small = QFont(self.font())
        small.setPixelSize(px(11))
        for name, hide in zip(("내 화면", "공유 화면"), self._on):
            scr = QRectF(x, y, w, h)
            path = QPainterPath()
            path.addRoundedRect(scr, px(4), px(4))
            p.setPen(QPen(theme.c("accent" if hide else "edge_hover"), 1.2))
            p.setBrush(theme.c("accent" if hide else "surface"))
            p.drawPath(path)
            if hide:
                n = px(20)
                theme.paint_icon(p, "hidden", QRectF(scr.center().x() - n / 2, scr.center().y() - n / 2, n, n),
                                 theme.c("on_accent"))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(theme.c("edge"))
                for i, k in enumerate((0.72, 0.5, 0.62)):
                    p.drawRoundedRect(QRectF(x + px(7), y + px(9) + i * px(8), (w - px(14)) * k, px(3)), 1.5, 1.5)
            p.setFont(small)
            p.setPen(theme.c("muted"))
            p.drawText(QRectF(x - gap / 2, y + h + px(3), w + gap, px(16)), Qt.AlignCenter, name)
            x += w + gap
        f = QFont(self.font())
        f.setBold(on)
        p.setFont(f)
        p.setPen(theme.c("accent_text" if on else "text"))
        p.drawText(QRectF(px(4), y + h + px(22), self.width() - px(8), px(24)), Qt.AlignCenter, self.text())


# ------------------------------------------------------------------ 아래쪽 알림 막대
class ToastBar(QFrame):
    """창 안에 잠깐 떴다 사라지는 작은 알림(+ [되돌리기]). 누를 것이 없는 자리에 뜨고, [되돌리기] 말고는 클릭이 아래로 통과한다."""
    MS = 3000

    def __init__(self, parent, on_undo, area, align=Qt.AlignHCenter | Qt.AlignBottom):
        """area() = 알림이 놓일 자리(창 안에서의 사각형)."""
        super().__init__(parent)
        self.setObjectName("toast")
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._area, self._align, self._can, self._step = area, align, False, None
        self.text = QLabel(self)
        self.text.setTextFormat(Qt.PlainText)
        self.undo = button("되돌리기", "toastUndo", on_click=lambda: (self.hide(), on_undo()))
        self.undo.setParent(parent)             # 이 알림 안에 두면 버튼도 클릭을 받지 못한다
        self.undo.hide()
        self.hide()
        self._t = QTimer(self, singleShot=True, interval=self.MS)
        self._t.timeout.connect(self._over)

    def _over(self):
        if self._can and self.undo.underMouse():        # 누르려는 참이다
            self._t.start()
        else:
            self.hide()

    def show_text(self, text, undo=False, step=None):
        """step = [되돌리기]가 되돌릴 일."""
        self.text.setText(text)
        self._can, self._step = undo, step
        self.show()
        self.undo.setVisible(undo)
        self.place()
        self._t.start()

    def undo_changed(self, step):
        """되돌릴 차례인 일이 step 으로 바뀌었다. 여기 적힌 일이 아니면 사라진다."""
        if self._can and self._step is not step:
            self.hide()

    def hideEvent(self, ev):
        self.undo.hide()
        super().hideEvent(ev)

    def showEvent(self, ev):
        self.undo.setVisible(self._can)
        super().showEvent(ev)

    def place(self):
        area, whole = self._area(), self.parentWidget().rect()
        self.text.ensurePolished()
        self.undo.ensurePolished()
        fm, left, gap = self.text.fontMetrics(), px(13), px(4)
        side = self.undo.sizeHint().width() + gap if self._can else left
        most = max(px(150), min(area.width(), whole.width() - px(16)) - px(12))
        said = self.text.property("said") if self.text.text() == self.text.property("cut") else self.text.text()
        cut = broken(said, fm, most - left - side)
        self.text.setText(cut)
        self.text.setProperty("said", said)
        self.text.setProperty("cut", cut)
        n = self.text.sizeHint()
        w, h = left + n.width() + side, max(n.height() + px(12), px(30))
        x = area.right() + 1 - w if self._align & Qt.AlignRight else area.center().x() - w // 2
        y = area.bottom() + 1 - h - px(5) if self._align & Qt.AlignBottom else area.center().y() - h // 2
        x, y = max(px(4), min(x, whole.width() - w - px(4))), max(px(4), min(y, whole.height() - h - px(4)))
        self.setGeometry(x, y, w, h)
        self.text.setGeometry(left, 0, n.width(), h)
        b = self.undo.sizeHint()
        self.undo.setGeometry(x + w - b.width() - gap // 2, y + (h - b.height()) // 2, b.width(), b.height())
        self.raise_()
        self.undo.raise_()


# ------------------------------------------------------------------ 창을 화면 안에
def screen_at_cursor():
    return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()


class OnScreen:
    """창에 섞어 쓰는 것: 처음 크기·자리를 작업 영역에 맞춘다(떠 있는 동안 화면이 바뀌는 것은 scale.Scaler 가 본다)."""

    def fit_to(self, w, h, near=None):
        """near(보이는 창)의 가운데나 마우스가 있는 화면에, 작업 영역의 90%를 넘지 않게."""
        c = near.frameGeometry().center() if near is not None and near.isVisible() else None
        scr = (QGuiApplication.screenAt(c) if c is not None else None) or screen_at_cursor()
        av, wish = scr.availableGeometry(), (w / theme.factor(), h / theme.factor())
        w, h = min(w, int(av.width() * 0.92)), min(h, int(av.height() * 0.9))
        self.resize(w, h)
        self.wanted_size = (*wish, self.size())     # 화면이 작아서 줄였어도 비율을 낮추면 제 크기로(scale._Place)
        c = c or av.center()
        x = max(av.left(), min(c.x() - w // 2, av.right() - w + 1))
        y = max(av.top(), min(c.y() - h // 2, av.bottom() - h + 1))
        self.move(x, y)

    def ensure_on_screen(self):
        scr = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        av, fg = scr.availableGeometry(), self.frameGeometry()
        w, h = min(fg.width(), av.width()), min(fg.height(), av.height())
        if (w, h) != (fg.width(), fg.height()):
            self.resize(self.width() - (fg.width() - w), self.height() - (fg.height() - h))
            fg = self.frameGeometry()
        x = max(av.left(), min(fg.left(), av.right() - fg.width() + 1))
        y = max(av.top(), min(fg.top(), av.bottom() - fg.height() + 1))
        if (x, y) != (fg.left(), fg.top()):
            self.move(x, y)

    def show_and_raise(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.ensure_on_screen()
        self.raise_()
        self.activateWindow()
