# -*- coding: utf-8 -*-
"""창가리기 아이콘 고르기: 종류마다 대표 하나씩 늘어놓고, 마우스를 올리면 비슷한 것들을 펼쳐 보인다."""
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QFont, QFontMetrics, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QButtonGroup, QPushButton, QWidget

from . import disguise, iconset, ownicons, theme
from .controls import set_checked
from .gui import FlowLayout
from .theme import px

OPEN_MS, SWITCH_MS, WATCH_MS, LEAVE_MS = 110, 170, 50, 280      # 펼치기까지, 옆 종류로 넘어가기까지, 살피는 간격, 접기까지
PICTURE = 24
MOVES = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}


def _kinds(family):
    return [row[0] for key, _label, rows in iconset.FAMILIES if key == family for row in rows]


class _Tile(QPushButton):
    """종류 하나. 비슷한 것이 더 있으면 오른쪽 아래에 작은 세모."""

    def __init__(self, name, more):
        super().__init__()
        self.setObjectName("swatch")
        self.setCheckable(True)
        self.setAutoDefault(False)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.more = more
        if not more:
            self.setToolTip(name)

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.more:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.c("faint"))
            x, y, n = self.width() - px(5), self.height() - px(5), px(5)
            p.drawPolygon(QPolygonF([QPointF(x, y - n), QPointF(x, y), QPointF(x - n, y)]))


class Similar(QWidget):
    """펼쳐진 아이콘들. 키보드 초점은 가져가지 않는다."""
    picked = Signal(str)
    CELL, GAP, EDGE, SHADE, FOOT = 38, 4, 8, 10, 26        # 칸, 칸 사이, 둘레, 그림자 자리, 이름 줄

    def __init__(self, parent):
        super().__init__(parent, Qt.ToolTip | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.family, self.kinds, self.chosen, self.at, self.cols, self._pics = "", [], "", -1, 1, {}

    def fill(self, family, chosen):
        dpr = self.parentWidget().devicePixelRatioF()
        n = round(px(PICTURE) * dpr)
        self._pics = {}
        for k in _kinds(family):
            im = ownicons.picture(k, n)
            if im is not None:
                pm = self._pics[k] = QPixmap.fromImage(im)
                pm.setDevicePixelRatio(dpr)
        self.family, self.chosen, self.at = family, chosen, -1
        self.kinds = list(self._pics)
        self.cols = min(len(self.kinds), 6 if len(self.kinds) <= 18 else 8)
        rows = -(-len(self.kinds) // self.cols)
        f = self._font()
        wide = max(QFontMetrics(f).horizontalAdvance(iconset.label(k)) for k in self.kinds) + px(8)
        step, side = px(self.CELL) + px(self.GAP), 2 * (px(self.EDGE) + px(self.SHADE))
        self.setFixedSize(max(self.cols * step - px(self.GAP), wide) + side, rows * step - px(self.GAP) + px(self.FOOT) + side)

    def _font(self):
        f = QFont(self.font())
        f.setPixelSize(px(12))
        return f

    def cell(self, i):
        m, step = px(self.EDGE) + px(self.SHADE), px(self.CELL) + px(self.GAP)
        return QRect(m + i % self.cols * step, m + i // self.cols * step, px(self.CELL), px(self.CELL))

    def body(self):
        m = px(self.SHADE)
        return self.rect().adjusted(m, m, -m, -m)

    def index_at(self, pos):
        return next((i for i in range(len(self.kinds)) if self.cell(i).contains(pos)), -1)

    def set_at(self, i):
        if i != self.at:
            self.at = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def step(self, dx, dy):
        """방향키로 한 칸."""
        i = self.kinds.index(self.chosen) if self.at < 0 and self.chosen in self.kinds else self.at
        j = max(0, i) + dx + dy * self.cols if i >= 0 else 0
        if 0 <= j < len(self.kinds) and (dy or j // self.cols == max(0, i) // self.cols):
            self.set_at(j)

    def mouseMoveEvent(self, ev):
        self.set_at(self.index_at(ev.position().toPoint()))

    def leaveEvent(self, ev):
        self.set_at(-1)

    def mousePressEvent(self, ev):
        ev.accept()

    def mouseReleaseEvent(self, ev):
        i = self.index_at(ev.position().toPoint())
        if ev.button() == Qt.LeftButton and i >= 0:
            self.picked.emit(self.kinds[i])

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r, top = QRectF(self.body()), px(10)
        p.setPen(Qt.NoPen)
        shade = theme.c("text") if not theme.is_dark() else theme.c("bg")
        for i in range(px(self.SHADE), 0, -1):
            shade.setAlphaF(.022 if not theme.is_dark() else .07)
            p.setBrush(shade)
            p.drawRoundedRect(r.adjusted(-i, -i + px(2), i, i).intersected(QRectF(self.rect())), top + i, top + i)
        p.setPen(theme.c("edge"))
        p.setBrush(theme.c("surface"))
        p.drawRoundedRect(r.adjusted(.5, .5, -.5, -.5), top, top)
        for i, k in enumerate(self.kinds):
            c, on = QRectF(self.cell(i)), k == self.chosen
            if on or i == self.at:
                w = px(2) if on else 0
                p.setPen(QPen(theme.c("accent"), w) if on else Qt.NoPen)
                p.setBrush(theme.c("soft" if on else "hover"))
                p.drawRoundedRect(c.adjusted(w / 2, w / 2, -w / 2, -w / 2), px(8), px(8))
            n = px(PICTURE)
            p.drawPixmap(QPoint(round(c.center().x() - n / 2), round(c.center().y() - n / 2)), self._pics[k])
        k = self.kinds[self.at] if self.at >= 0 else self.chosen if self.chosen in self.kinds else self.kinds[0]
        p.setFont(self._font())
        p.setPen(theme.c("text" if self.at >= 0 else "muted"))
        p.drawText(QRectF(r.left(), r.bottom() - px(self.FOOT) - px(2), r.width(), px(self.FOOT)), Qt.AlignCenter, iconset.label(k))


class IconStrip(QWidget):
    """대표 아이콘들. 마지막은 파일에서 고른 것(있을 때만)."""
    picked = Signal(str)

    def __init__(self):
        super().__init__()
        self.flow = FlowLayout(self, 4, 4)
        self.flow.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        self.tiles, self.shown = {}, {}         # shown = 그 칸에 지금 보이는 아이콘
        for key, name, rows in iconset.FAMILIES + (("file", "선택한 파일", ()),):
            b = self.tiles[key] = _Tile(name, len(rows) > 1)
            b.clicked.connect(lambda _=False, k=key: self.picked.emit(self.shown[k]))
            b.installEventFilter(self)
            self.group.addButton(b)
            self.flow.addWidget(b)
        theme.set_icon(self.tiles["none"], "none", "muted", 20)
        self.similar, self._next, self._kind, self._keys, self._away, self._place = None, "", "", False, 0, QPoint()
        self._soon = QTimer(self, singleShot=True)
        self._soon.timeout.connect(lambda: self._hovered(self._next))
        self._watch = QTimer(self, interval=WATCH_MS)
        self._watch.timeout.connect(self._look)

    # ---- 보이기
    def show_state(self, kind, has_file):
        self._kind = kind
        home = iconset.FAMILY.get(kind, kind)
        for key, b in self.tiles.items():
            k = self.shown[key] = kind if key == home else key
            if key != "none":
                b.setIcon(disguise.icon(k))
            set_checked(b, key == home)
        self.tiles["file"].setVisible(has_file)
        self.rescaled()
        if self.similar is not None:
            self.similar.chosen = kind
            self.similar.update()

    def rescaled(self):
        for key, b in self.tiles.items():
            if key != "none":
                b.setIconSize(QSize(px(PICTURE), px(PICTURE)))

    def showEvent(self, ev):
        super().showEvent(ev)
        ownicons.warm(round(px(PICTURE) * self.devicePixelRatioF()))

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.fold()

    # ---- 펼치고 접기
    def opened(self):
        """지금 펼쳐진 종류. 없으면 빈 글."""
        return self.similar.family if self.similar is not None else ""

    def unfold(self, key, by_keys=False):
        tile = self.tiles[key]
        if not tile.more or self.opened() == key:
            return
        self.fold()
        s = self.similar = Similar(self.window())
        s.setAttribute(Qt.WA_DeleteOnClose)
        s.fill(key, self._kind)
        s.picked.connect(self.picked)
        self._keys, self._away, self._place = by_keys, 0, tile.mapToGlobal(QPoint(0, 0))
        s.move(self._spot(tile, s))
        s.show()
        if by_keys:
            s.set_at(s.kinds.index(self._kind) if self._kind in s.kinds else 0)
        self._watch.start()

    def fold(self):
        self._soon.stop()
        self._watch.stop()
        self._keys = False
        s, self.similar = self.similar, None
        if s is not None:
            s.close()

    def _spot(self, tile, s):
        """칸 바로 아래, 첫 칸이 그 밑에 오게. 우리 창과 화면을 벗어나면 안쪽으로 당기고, 아래가 모자라면 위로."""
        a, win = tile.mapToGlobal(QPoint(0, 0)), self.window().frameGeometry()
        av = tile.screen().availableGeometry()
        body = s.body()
        x = min(a.x() - body.left() - px(s.EDGE), min(win.right(), av.right()) - px(8) - body.right())
        x = max(av.left() - body.left(), x)
        y = a.y() + tile.height() + px(3) - body.top()
        if y + body.bottom() > av.bottom():
            y = max(av.top() - body.top(), a.y() - px(3) - body.bottom())
        return QPoint(x, y)

    # ---- 마우스
    def _hovered(self, key):
        if self.tiles[key].underMouse() and self.window().isActiveWindow() and not self._keys:
            if self.tiles[key].more:
                self.unfold(key)
            else:
                self.fold()

    def _look(self):
        """마우스가 펼친 칸과 펼쳐진 것 밖에 한동안 있으면 접는다. 창이 움직이거나 가려져도 접는다."""
        s = self.similar
        tile = self.tiles[s.family]
        if not self.isVisible() or not self.window().isActiveWindow() or tile.mapToGlobal(QPoint(0, 0)) != self._place:
            self.fold()
            return
        if self._keys:
            return
        pos, zone = QCursor.pos(), s.body().translated(s.pos())
        here = QRect(self._place, tile.size())
        near = zone.contains(pos) or here.contains(pos) or \
            QRect(QPoint(here.left(), min(here.top(), zone.top())), QPoint(here.right(), max(here.bottom(), zone.bottom()))).contains(pos)
        self._away = 0 if near else self._away + WATCH_MS
        if self._away >= LEAVE_MS:
            self.fold()

    # ---- 키보드
    def _key(self, tile, ev):
        key, s = next(k for k, b in self.tiles.items() if b is tile), self.similar
        if ev.key() == Qt.Key_Down and tile.more and not (self._keys and self.opened() == key):
            self.fold()                 # 마우스로 펼쳐 둔 것이면 키보드로 이어서
            self.unfold(key, True)
        elif s is None or not self._keys:
            return False
        elif ev.key() in MOVES:
            s.step(*MOVES[ev.key()])
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.picked.emit(s.kinds[max(0, s.at)])
            self.fold()
        elif ev.key() == Qt.Key_Escape:
            self.fold()
        else:
            return False
        if self.similar is not None and self.similar.at >= 0:
            tile.setAccessibleDescription(iconset.label(self.similar.kinds[self.similar.at]))
        return True

    def eventFilter(self, o, ev):
        t = ev.type()
        if t == QEvent.Enter:
            self._next = next(k for k, b in self.tiles.items() if b is o)
            self._soon.start(SWITCH_MS if self.similar is not None else OPEN_MS)
        elif t == QEvent.Leave:
            self._soon.stop()
        elif t == QEvent.ShortcutOverride and self.similar is not None and ev.key() == Qt.Key_Escape:
            ev.accept()
            return True
        elif t == QEvent.KeyPress:
            return self._key(o, ev)
        elif t == QEvent.FocusOut and self._keys:
            self.fold()
        return False

