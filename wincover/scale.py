# -*- coding: utf-8 -*-
"""화면 배율(− 100% +): 떠 있는 창을 그대로 둔 채 글자·여백·창 크기를 한꺼번에 바꾼다.

- 만들 때 px() 로 정한 크기는 100% 때의 값을 그 객체에 적어 두고 거기서 다시 셈한다(반올림 오차가 쌓이지 않게).
- 그릴 때나 sizeHint() 에서 px() 를 부르는 것은 저절로 따라온다. 따로 셈해 둔 크기는 그 위젯의 rescaled() 가 고친다.
- 창의 rescaled() 는 창 크기를 정한 뒤에 부른다. 좁으면 버튼 글자를 접는 창은 fit_width(너비) 로 접는다.
- 작업 영역보다 큰 창은 내용을 Scroller 에 담고 foot(맨 아랫줄 위젯)은 밖에 남긴다. 창에 scrolls(on) 이 있으면 부른다.
해상도나 배율이 바뀌어 작업 영역이 달라질 때도 같은 방법으로 맞춘다. 엔진이 그리는 가림막과는 상관없다.
"""
import re
import traceback
import weakref

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QAbstractScrollArea, QApplication, QBoxLayout, QColorDialog,
                               QDialogButtonBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel,
                               QLayout, QLineEdit, QMessageBox, QScrollArea, QStackedLayout, QTreeView, QVBoxLayout, QWidget)

from . import config, theme
from .controls import icon_button, set_quietly
from .theme import px

STEPS = (50, 60, 70, 80, 90, 100, 110, 125, 150, 175, 200, 250, 300)
LO, HI = config.LIMITS["ui_scale"]
WINDOWS = (Qt.Window, Qt.Dialog)
FOREIGN = QFileDialog                       # 윈도우의 창을 쓴다
AWAY = Qt.WindowMaximized | Qt.WindowMinimized | Qt.WindowFullScreen
NO_LIMIT = 16777215                         # QWIDGETSIZE_MAX


def step(now, up):
    """다음 단계의 비율. 이미 끝이면 끝."""
    if up:
        return next((s for s in STEPS if s > now), HI)
    return next((s for s in reversed(STEPS) if s < now), LO)


def parse(text):
    """'130', '130%' 처럼 적은 비율(범위를 넘으면 끝값). 숫자가 아니면 None."""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*[%％]?\s*", text)
    return max(LO, min(HI, round(float(m.group(1))))) if m else None


# ------------------------------------------------------------------ 만들 때 정한 크기를 새 비율로
class _Sizes:
    """객체 하나의 크기들. k0, k1 = 지금과 새 theme.factor()."""

    def __init__(self, obj, k0, k1):
        self.obj, self.k0, self.k1 = obj, k0, k1
        self.keep = obj.property("wcSizes") or {}       # {이름: [100% 때의 값, 마지막으로 넣은 값]}
        self.changed = False

    def new(self, name, now):
        n, last = self.keep.get(name) or (0, None)
        if last != now:                     # 처음 보거나, 그사이 코드가 바꾼 값
            if now <= 0:
                return now
            n = now / self.k0
            if round(round(n) * self.k0) == now:
                n = round(n)
        to = max(1, round(n * self.k1))
        self.keep[name] = [n, to]
        self.changed = True
        return to

    def done(self):
        if self.changed:
            self.obj.setProperty("wcSizes", self.keep)


def _margins(s, obj):
    m = obj.contentsMargins()
    old = [m.left(), m.top(), m.right(), m.bottom()]
    if max(old) > 1:                        # 1 = 테두리 자리(테두리는 비율과 상관없이 1px)
        obj.setContentsMargins(*[s.new("m%d" % i, v) for i, v in enumerate(old)])


def _layout(lay, k0, k1):
    s = _Sizes(lay, k0, k1)
    for i in range(lay.count()):            # 안쪽부터: 간격을 안 정한 안쪽 배치는 바깥 것의 간격을 제 것으로 말한다
        it = lay.itemAt(i)
        sub, gap = it.layout(), it.spacerItem()
        if sub is not None:
            _layout(sub, k0, k1)
        elif gap is not None and (gap.sizeHint().width() > 1 or gap.sizeHint().height() > 1):       # addSpacing·addStrut
            z, pol = gap.sizeHint(), gap.sizePolicy()
            gap.changeSize(s.new("w%d" % i, z.width()), s.new("h%d" % i, z.height()),
                           pol.horizontalPolicy(), pol.verticalPolicy())
    if not isinstance(lay, QStackedLayout):         # 여백을 쓰지 않는다
        _margins(s, lay)
    if isinstance(lay, QGridLayout):
        lay.setHorizontalSpacing(s.new("sx", lay.horizontalSpacing()))
        lay.setVerticalSpacing(s.new("sy", lay.verticalSpacing()))
    elif isinstance(lay, QBoxLayout):
        lay.setSpacing(s.new("s", lay.spacing()))
    s.done()
    lay.invalidate()


_LIMITS = (("minw", "minimumWidth", "setMinimumWidth"), ("minh", "minimumHeight", "setMinimumHeight"),
           ("maxw", "maximumWidth", "setMaximumWidth"), ("maxh", "maximumHeight", "setMaximumHeight"))


def _widget(w, k0, k1):
    s = _Sizes(w, k0, k1)
    for name, get, put in _LIMITS if k1 < k0 else _LIMITS[::-1]:    # 최소가 최대를 넘는 순간이 없게
        now = getattr(w, get)()
        if 1 < now < NO_LIMIT and not w.property("_q_stylesheet_" + name):      # 스타일시트가 정한 것은 이미 바뀌었다
            to = s.new(name, now)
            if to != now:
                getattr(w, put)(to)
    if isinstance(w, QLabel):
        if w.frameRect() != w.rect():               # 스타일시트의 padding 도 여백으로 나오는데, 그것은 이미 바뀌었다
            _margins(s, w)
    elif isinstance(w, QScrollArea):
        _wheel_step(w)
    elif isinstance(w, QAbstractItemView):
        z = w.iconSize()
        if z.width() > 0:
            w.setIconSize(QSize(s.new("iw", z.width()), s.new("ih", z.height())))
        if isinstance(w, QTreeView):
            w.setIndentation(s.new("in", w.indentation()))
    s.done()
    spec = w.property("wcIcon")
    if spec:
        theme.set_icon(w, *spec)


def _wheel_step(area):
    """휠 한 칸에 넘어가는 거리도 비율대로."""
    area.verticalScrollBar().setSingleStep(max(1, round(20 * theme.factor())))


def _scroll_marks():
    """보이는 스크롤마다 맨 위에 걸친 부품과 그 안에서의 자리(0~1)."""
    out = []
    for a in QApplication.allWidgets():
        if isinstance(a, QScrollArea) and a.isVisible() and a.widget() is not None:
            body, v = a.widget(), a.verticalScrollBar().value()
            if v > 0:
                c = body.childAt(body.width() // 3, v) or body
                out.append((a, c, (v - c.mapTo(body, QPoint(0, 0)).y()) / max(1, c.height())))
    return out


def _settle():
    """밀린 배치를 끝낸다(Qt 는 사건마다 한 겹씩 바깥으로 전해서, 그냥 두면 그린 뒤에 또 움직인다)."""
    app = QApplication.instance()
    areas = [a for a in app.allWidgets() if isinstance(a, QAbstractScrollArea) and a.isVisible()]
    for _ in range(8):
        app.sendPostedEvents(None, QEvent.LayoutRequest)
        for a in areas:                         # 스크롤 막대를 보이고 숨기는 것은 따로 온다
            app.sendPostedEvents(a, QEvent.MetaCall)


# ------------------------------------------------------------------ 창을 작업 영역 안에
def work_area(win):
    """제목 줄과 테두리를 빼고 창의 내용이 쓸 수 있는 자리."""
    av = (win.screen() or QGuiApplication.primaryScreen()).availableGeometry()
    f, g = win.frameGeometry(), win.geometry()
    return av.adjusted(g.left() - f.left(), g.top() - f.top(), g.right() - f.right(), g.bottom() - f.bottom())


def _least(lay, width):
    """배치가 이 너비에서 잘리지 않는 가장 작은 크기(Qt 는 꺾이는 글을 좁을 때의 높이로 셈해서 너무 크게 말한다)."""
    lo = lay.totalMinimumSize()
    if lay.hasHeightForWidth():
        lo.setHeight(lay.totalMinimumHeightForWidth(max(lo.width(), width)))
    return lo


class _Body(QWidget):
    def minimumSizeHint(self):
        return _least(self.layout(), self.width())


class Scroller(QScrollArea):
    """창의 내용 전체를 담는 스크롤. 내용이 작업 영역보다 커진 창에만 씌운다(자리가 넉넉하면 없는 것과 같다)."""

    def __init__(self, win):
        super().__init__(win)
        self.used = False                           # 지금 내용이 넘쳐서 막대가 보이는가
        focus, lay, foot = win.focusWidget(), win.layout(), getattr(win, "foot", None)
        self.body, self.foot = _Body(self), QHBoxLayout()
        if foot is not None:
            lay.removeWidget(foot)
            m = lay.contentsMargins()
            self.foot.setContentsMargins(m.left(), lay.spacing(), m.right(), m.bottom())
            self.foot.addWidget(foot)
            lay.setContentsMargins(m.left(), m.top(), m.right(), 0)
        else:
            self.foot.setContentsMargins(0, 0, 0, 0)
        if lay.sizeConstraint() == QLayout.SetFixedSize:    # 배치가 창 크기를 못박는 창(Qt 의 색 고르기)
            lay.setSizeConstraint(QLayout.SetDefaultConstraint)
            win.setMinimumSize(0, 0)
            win.setMaximumSize(NO_LIMIT, NO_LIMIT)
        self.body.setLayout(lay)                    # 배치를 통째로 옮긴다
        outer = QVBoxLayout(win)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self, 1)
        outer.addLayout(self.foot)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setFocusPolicy(Qt.NoFocus)
        self.setWidget(self.body)
        self.body.setAutoFillBackground(False)      # setWidget 이 켠다
        self.lower()                                # 창 위에 떠 있는 알림 막대는 그대로 위에
        if win.isVisible():
            self.show()
        if focus is not None:                       # 옮기는 동안 풀린다
            focus.setFocus()

    def least(self, width):
        """창이 이 너비일 때 스크롤하지 않고 다 보이는 가장 작은 창 크기."""
        lo, foot = _least(self.body.layout(), width), self.foot.minimumSize()
        return QSize(max(lo.width(), foot.width()), lo.height() + foot.height())

    def _most(self):
        z = work_area(self.window()).size()
        return QSize(z.width(), z.height() - self.foot.minimumSize().height())

    def sizeHint(self):
        return self.body.layout().totalSizeHint().boundedTo(self._most())

    def minimumSizeHint(self):
        return self.body.layout().totalMinimumSize().boundedTo(self._most())

    def hasHeightForWidth(self):
        return self.body.layout().hasHeightForWidth()

    def heightForWidth(self, w):
        return min(self.body.layout().totalHeightForWidth(w), self._most().height())


def _scroller(win):
    return next((c for c in win.children() if isinstance(c, Scroller)), None)


def outside(win):
    """전체 스크롤이 있을 때 창에서 내용이 못 쓰는 너비(막대)와 높이(아랫줄)."""
    sc = _scroller(win)
    if sc is None:
        return QSize(0, 0)
    return QSize(sc.verticalScrollBar().sizeHint().width() if sc.used else 0, sc.foot.minimumSize().height())


def _need(win, width, free):
    """창이 이 너비일 때 내용이 잘리지 않는 가장 작은 크기. 작업 영역보다 크면 스크롤을 씌운다.
    free = 최소 높이를 정하지 않은 창: Qt 가 (꺾이는 글을 좁을 때로 셈해 넉넉하게) 정한 높이보다 낮아지지 않는다."""
    sc = _scroller(win)
    lay = win.layout() if sc is None else sc.body.layout()
    if lay is None:
        return QSize(0, 0)
    area = work_area(win).size()
    width = min(width, area.width())
    if sc is not None:
        sc.used = False
    if hasattr(win, "scrolls"):
        win.scrolls(False)
    if hasattr(win, "fit_width"):
        win.fit_width(width)
        for c in win.findChildren(QWidget):         # 접거나 편 것을 바깥 배치가 바로 알게(Qt 는 다음 사건 때 알린다)
            if c.layout() is not None:
                c.updateGeometry()
    lo = _inside(win, sc.least(width) if sc is not None else _least(lay, width), area)
    if free:
        h = win.layout().totalMinimumSize().height()
        if h > area.height():
            Scroller(win)
        lo.setHeight(min(max(lo.height(), h), area.height()))
    return lo


def _inside(win, size, area):
    """작업 영역보다 큰 size 를 그 안으로 줄인다. 넘치는 내용은 스크롤되게 한다."""
    if size.width() > area.width() or size.height() > area.height():
        sc = _scroller(win) or Scroller(win)
        sc.used = True
        if size.height() > area.height():
            size.setWidth(size.width() + sc.verticalScrollBar().sizeHint().width())
        if hasattr(win, "scrolls"):
            win.scrolls(True)
    return size.boundedTo(area)


def fix_size(win, w, h):
    """창 크기를 고정한다. 작업 영역보다 크면 그 안으로 줄이고 내용이 스크롤되게 한다."""
    win.setFixedSize(_inside(win, QSize(w, h), work_area(win).size()))


class _Place:
    """창 하나의 크기·자리·최소 크기. 작업 영역에 맞춰 줄이거나 옮겼더라도 비율을 되돌리면 처음대로 돌아온다.
    (size·pos 라는 이름을 다른 뜻으로 쓰는 창이 있어서 geometry() 로만 읽는다)"""

    def __init__(self, win):
        self._win = weakref.ref(win)        # 서로 물고 있으면 창이 엔진 스레드의 쓰레기 수집에서 지워질 수 있다
        self.k = theme.factor()             # 지금 창이 이 비율의 것이다
        self.due = False                    # 최대화·최소화된 동안 비율이나 화면이 바뀌었다(돌아올 때 맞춘다)
        self.size = None                    # 100% 때의 크기
        self.home = None                    # (비율, 자리): 우리가 옮긴 것 말고 마지막으로 놓인 곳
        self.rect = self.mid = None         # 마지막으로 우리가 둔 자리 / 지킬 가운데
        self.least, self.least_is = [0, 0], [None, None]

    @property
    def win(self):
        return self._win()

    @staticmethod
    def of(win):
        p = getattr(win, "_scale_place", None)
        if p is None:
            p = win._scale_place = _Place(win)
        return p

    def measure(self):
        """바꾸기 직전에: 우리가 정한 뒤로 달라진 것만 새로 적는다."""
        win, now = self.win, self.win.normalGeometry()          # 최대화했으면 되돌아갈 자리
        if not now.isValid():                                   # 한 번도 띄우지 않은 창
            now = win.geometry()
        lay = win.layout()
        fixed = lay is not None and lay.sizeConstraint() == QLayout.SetFixedSize        # 크기는 배치가 정한다. 늦게 바뀌기도 한다
        if self.rect is None or self.rect.size() != now.size() and not fixed:
            full = getattr(win, "wanted_size", None)        # 화면이 작아서 줄여 연 창(OnScreen.fit_to)
            self.size = full[:2] if full and full[2] == now.size() else (now.width() / self.k, now.height() / self.k)
        if self.rect is None or (self.rect.topLeft() != now.topLeft() if fixed else self.rect != now):
            self.home, self.mid = (self.k, now), now.toRectF().center()
        lo = lay.totalMinimumSize() if lay is not None else QSize(0, 0)
        for i, (n, own) in enumerate(((win.minimumWidth(), lo.width()), (win.minimumHeight(), lo.height()))):
            if n != self.least_is[i]:                       # 배치가 정한 최소 크기는 배치가 다시 정한다
                self.least[i] = 0 if fixed or n == own else n / self.k

    def set_least(self, area):
        for i, (hi, put) in enumerate(((area.width(), self.win.setMinimumWidth), (area.height(), self.win.setMinimumHeight))):
            if self.least[i]:
                put(min(round(self.least[i] * theme.factor()), hi))
        self.least_is = [self.win.minimumWidth() if self.least[0] else None,
                         self.win.minimumHeight() if self.least[1] else None]

    def rescale(self, hold=None):
        """새 비율의 크기로 바꾼다. hold = (위젯, 그 안의 자리(0~1), 화면의 점): 그 점이 그대로 있게(누르던 버튼이나
        마우스 아래). 없으면 창 가운데가 그대로 있게."""
        win, k, old = self.win, theme.factor(), self.win.geometry()
        grow, self.k, self.due = k > self.k, k, False
        back, free = abs(self.home[0] - k) < 1e-6, not self.least[1]        # back = 놓였던 때의 비율로 돌아왔다
        w, h = self.home[1].size().toTuple() if back else (round(v * k) for v in self.size)
        lo, area = _need(win, w, free), work_area(win)
        if not back or w > area.width():                    # 놓였던 크기는 그때 이미 내용에 맞춘 것이다
            w = min(max(w, lo.width(), round(self.least[0] * k)), area.width())
            h = max(h, _need(win, w, free).height(), round(self.least[1] * k))      # 좁으면 글이 꺾인다
        w, h = min(w, area.width()), min(h, area.height())
        if not grow:                                        # 작아질 때는 최소 크기부터 줄여야 줄어든다
            self.set_least(area)
            self._lay_out()
        if back:
            x, y = self.home[1].topLeft().toTuple()
        elif hold is not None:
            p = hold[2]
            x, y = p.x() - (p.x() - old.x()) * w / max(1, old.width()), p.y() - (p.y() - old.y()) * h / max(1, old.height())
        else:
            x, y = self.mid.x() - w / 2, self.mid.y() - h / 2
        self._put(x, y, w, h, area)
        if grow:
            self.set_least(area)
        self._lay_out()
        if hasattr(win, "rescaled"):
            win.rescaled()
        z = win.geometry().size()
        if hold is None and z != QSize(w, h):               # 크기를 스스로 정하는 창
            if not back:
                x, y = x + (w - z.width()) / 2, y + (h - z.height()) / 2
            self._put(x, y, z.width(), z.height(), area)
        if back:
            self.mid = self.home[1].toRectF().center()
        if hold is not None:
            src, at, p = hold
            if not (back and QRect(src.mapToGlobal(QPoint(0, 0)), src.size()).contains(p.toPoint())):
                d = p - src.mapToGlobal(QPointF(at.x() * src.width(), at.y() * src.height()))
                if max(abs(d.x()), abs(d.y())) > 2:         # 배치가 끝나야 버튼의 새 자리를 알 수 있다
                    g = win.geometry()
                    self._put(g.x() + d.x(), g.y() + d.y(), g.width(), g.height(), area)
                self.mid = win.geometry().toRectF().center()
        self.rect = win.geometry()

    def _lay_out(self):
        if self.win.layout() is not None:
            self.win.layout().activate()

    def _put(self, x, y, w, h, area):
        x = max(area.left(), min(round(x), area.right() - w + 1))
        y = max(area.top(), min(round(y), area.bottom() - h + 1))
        if (x, y, w, h) != self.win.geometry().getRect():
            self.win.setGeometry(x, y, w, h)

    def opened(self):
        """창이 보이기 직전에: 작업 영역보다 큰 창은 줄이고, 그래서 넘치는 내용은 스크롤되게 한다."""
        win, lay = self.win, self.win.layout()
        self._lay_out()                                     # 최소 크기를 안 정한 창에는 이때 Qt 가 정한다
        free = lay is not None and win.minimumHeight() == lay.totalMinimumSize().height()
        lo, area = _need(win, win.width(), free), work_area(win)
        if win.minimumWidth() > area.width() or win.minimumHeight() > area.height():
            self._lay_out()
            self.measure()
            self.set_least(area)
        now = win.geometry().size()
        size = now.expandedTo(lo).boundedTo(area.size())
        if size != now:
            win.resize(size)
        if win.testAttribute(Qt.WA_Moved):                  # 아니면 Qt 가 부모 창 가운데에 놓는다
            self._put(*win.geometry().getRect(), area)
        for a in win.findChildren(QScrollArea):
            _wheel_step(a)


def keep_inside(win):
    """떠 있는 동안 내용이 바뀌어 커진 창을 작업 영역 안에 둔다."""
    if win.isVisible():
        p = _Place.of(win)
        p.opened()
        p._put(*win.geometry().getRect(), work_area(win))


# ------------------------------------------------------------------ 확인·알림 창(QMessageBox)
def _dress_box(box):
    """Qt 가 정한 여백도 비율대로."""
    k, lay = theme.scale(), box.layout()
    if k != 1 and lay is not None:
        lay.setContentsMargins(*[round(11 * k)] * 4)
        lay.setSpacing(round(6 * k))
        for b in box.findChildren(QDialogButtonBox):
            b.layout().setSpacing(round(6 * k))


def _widen_box(box):
    """Qt 는 너비를 1000px 아래로 못박는다. 크게 볼 때 글이 잘리지 않게 필요한 만큼 넓힌다."""
    lay, area = box.layout(), work_area(box)
    w = min(lay.totalMinimumSize().width(), area.width()) if lay is not None else 0
    if w > box.width():
        box.setFixedSize(w, min(lay.totalHeightForWidth(w), area.height()))


# ------------------------------------------------------------------ 비율 바꾸기
def _measured():
    """우리 창 모두(확인 창과 Qt 의 색 고르기도). 지금 크기와 자리를 적어 둔다."""
    tops = [w for w in QApplication.topLevelWidgets() if w.windowType() in WINDOWS and not isinstance(w, FOREIGN)]
    for w in tops:
        if not _Place.of(w).due:            # 아니면 최대화·최소화된 동안 이미 한 번 바뀌었다(그때 적어 두었다)
            _Place.of(w).measure()
    return tops


class Scaler(QObject):
    """cfg["ui_scale"] 을 우리 창 모두에 적용하고, Ctrl+휠과 Ctrl + +/−/0 을 받는다. 화면이 바뀔 때도 창을 맞춘다."""
    UP, DOWN = (Qt.Key_Plus, Qt.Key_Equal), (Qt.Key_Minus, Qt.Key_Underscore)

    def __init__(self, core, main):
        super().__init__(main)
        self.core, self.main = core, main
        self._hold = None
        self._turned = 0            # 아직 한 칸이 안 된 휠
        self._t = QTimer(self, singleShot=True, interval=25)        # 빠르게 여러 단계를 바꾸면 마지막 것만
        self._t.timeout.connect(self._apply_soon)
        core.changed.connect(self._follow)      # 초기화와 되돌리기로도 바뀐다
        app = QApplication.instance()
        app.installEventFilter(self)
        self._screen_t = QTimer(self, singleShot=True, interval=100)    # 신호가 여러 번 오고, Windows 도 창을 옮긴다
        self._screen_t.timeout.connect(self._fit_screens)
        for s in app.screens():
            self._watch(s)
        app.screenAdded.connect(self._watch)
        for signal in (app.screenRemoved, app.primaryScreenChanged):
            signal.connect(self._screen_changed)

    def value(self):
        return self.core.cfg["ui_scale"]

    def _behind(self):
        return self.value() != round(theme.scale() * 100)

    def set(self, percent, hold=None):
        """비율을 바꾼다. hold = _Place.rescale 참고."""
        if percent != self.value():
            self._hold = hold
            self.core.set_value("ui_scale", percent)

    def _follow(self):
        if self._behind() and not self._t.isActive():
            self._t.start()

    # ---- 화면이 바뀔 때
    def _watch(self, screen):
        screen.availableGeometryChanged.connect(self._screen_changed)

    def _screen_changed(self, *_):
        self._screen_t.start()

    def _fit_screens(self):
        """창마다 최소 크기부터 새 작업 영역에 맞춘다. 전에 줄인 창은 자리가 생기면 제 크기로 돌아온다."""
        for w in _measured():
            self._window(w)
        _settle()

    # ---- 적용
    def _apply_soon(self):
        # 누르는 동안 버튼이 움직이면 뗄 때 눌리지 않고, 펼친 목록은 창을 따라오지 않는다
        if QApplication.mouseButtons() or QApplication.activePopupWidget():
            self._t.start()
        else:
            self.apply()

    def apply(self):
        self._t.stop()
        hold, self._hold = self._hold, None
        if not self._behind():
            return
        app, k0, tops = QApplication.instance(), theme.factor(), _measured()
        # Qt 가 만든 것(색 고르기·펼친 목록·메뉴)은 Qt 가 맞춘다
        ours = {w for w in tops if not isinstance(w, (QMessageBox, QColorDialog))}
        marks, shown = _scroll_marks(), [w for w in tops if w.isVisible()]
        # 파이썬 필터는 하나가 수십 ms 를 더한다(그사이 사건이 만 번쯤 온다). 설치한 순서대로 다시 단다.
        filters = [f for f in (getattr(app, "_no_wheel", None), theme._filter, self.core._hide_filter, self) if f]
        for f in filters:
            app.removeEventFilter(f)
        for w in shown:
            w.setUpdatesEnabled(False)
        try:
            theme.set_scale(self.value())
            k1, hooks = theme.factor(), []
            for w in app.allWidgets():
                if w.window() not in ours:
                    continue
                if w.layout() is not None:
                    _layout(w.layout(), k0, k1)
                if not w.isWindow():
                    _widget(w, k0, k1)
                    if hasattr(w, "rescaled"):
                        hooks.append(w)
                w.updateGeometry()
            for w in hooks:
                w.rescaled()
                w.updateGeometry()
            for w in tops:
                self._window(w, hold if hold is not None and hold[0].window() is w else None)
            _settle()
            for a, c, part in marks:
                a.verticalScrollBar().setValue(round(c.mapTo(a.widget(), QPoint(0, 0)).y() + part * c.height()))
        finally:
            for w in shown:
                w.setUpdatesEnabled(True)
            for f in filters:
                app.installEventFilter(f)

    def _window(self, w, hold=None):
        p = _Place.of(w)
        if isinstance(w, QMessageBox):
            self._box(w)
        elif not w.windowState() & AWAY:
            p.rescale(hold)
        else:                                   # 창 크기는 보통 상태로 돌아올 때 맞춘다(_late)
            p.due = True
            if not w.isMinimized():
                self._least(w)

    @staticmethod
    def _least(w):
        """최소 크기만 맞춘다. 화면보다 크면 줄일 수가 없고, 최대화해도 화면을 넘는다."""
        p = _Place.of(w)
        _need(w, w.width(), not p.least[1])
        p.set_least(work_area(w))
        if hasattr(w, "rescaled"):
            w.rescaled()

    def _moved(self, w):
        """다른 모니터로 옮긴 창. 끌고 있는 중이라 크기는 그대로 두고, 거기에 맞게 줄일 수는 있게."""
        area = work_area(w)
        if w.minimumWidth() > area.width() or w.minimumHeight() > area.height():
            _Place.of(w).measure()
            self._least(w)

    @staticmethod
    def _box(box):
        if box.property("wcBox"):
            theme.box_icon(box, box.property("wcBox"))
        if hasattr(box, "widen"):
            box.widen(box)
        _dress_box(box)                         # 글을 다시 넣으면 Qt 가 배치를 새로 만들므로 그 뒤에
        QApplication.sendEvent(box, QEvent(QEvent.LayoutRequest))       # Qt 가 크기를 다시 정한다
        _widen_box(box)
        p, z = _Place.of(box), box.size()
        p._put(p.mid.x() - z.width() / 2, p.mid.y() - z.height() / 2, z.width(), z.height(), work_area(box))
        p.k, p.rect = theme.factor(), box.geometry()

    def _late(self, w):
        if _Place.of(w).due and not w.isMinimized():
            self._window(w)
            _settle()

    # ---- 창이 뜰 때, 휠과 단축키
    def eventFilter(self, o, ev):
        t = ev.type()
        if t == QEvent.Wheel:
            return isinstance(o, QWidget) and self._wheel(o, ev)
        if t == QEvent.KeyPress:
            return isinstance(o, QWidget) and self._key(o, ev)
        if t == QEvent.Resize:
            if isinstance(o, QMessageBox):
                _widen_box(o)
        elif t == QEvent.Show:
            if isinstance(o, QMessageBox):
                _dress_box(o)
            elif isinstance(o, QWidget) and o.isWindow() and o.windowType() in WINDOWS and not ev.spontaneous() \
                    and not isinstance(o, FOREIGN):
                try:
                    _Place.of(o).opened()
                except Exception:               # 여기서 새어 나간 오류는 프로그램을 끝내 버린다
                    config.log("ui scale error\n" + traceback.format_exc())
        elif t == QEvent.ScreenChangeInternal:
            if isinstance(o, QWidget) and o.windowType() in WINDOWS and not isinstance(o, (FOREIGN, QMessageBox)):
                QTimer.singleShot(0, o, lambda: self._moved(o))
        elif t == QEvent.WindowStateChange:
            if isinstance(o, QWidget) and o.isWindow() and _Place.of(o).due:
                QTimer.singleShot(20, o, lambda: self._late(o))         # 새 자리는 상태보다 늦게 온다
        return False

    def _wheel(self, o, ev):
        if ev.modifiers() != Qt.ControlModifier or QApplication.activePopupWidget() is not None:
            return False
        ev.accept()
        d = ev.angleDelta().y()
        self._turned = d if self._turned * d < 0 else self._turned + d
        v = self.value()
        while abs(self._turned) >= 120:
            v = step(v, self._turned > 0)
            self._turned -= 120 if self._turned > 0 else -120
        win, p = o.window(), ev.globalPosition()
        q = win.mapFromGlobal(p)
        self._change(v, win, (win, QPointF(q.x() / max(1, win.width()), q.y() / max(1, win.height())), p))
        return True

    def _key(self, o, ev):
        if ev.modifiers() & ~(Qt.ShiftModifier | Qt.KeypadModifier) != Qt.ControlModifier \
                or QApplication.activePopupWidget() is not None \
                or isinstance(o, QKeySequenceEdit) or isinstance(o.parentWidget(), QKeySequenceEdit):   # 단축키를 정하는 중
            return False
        key = ev.key()
        if key not in self.UP + self.DOWN + (Qt.Key_0,):
            return False
        ev.accept()
        self._change(100 if key == Qt.Key_0 else step(self.value(), key in self.UP), o.window())
        return True

    def _change(self, percent, win, hold=None):
        if percent == self.value():
            return
        self.set(percent, hold)
        toast = getattr(win, "toast", None)
        if toast is not None and win is not self.main:          # 메인 창에는 숫자가 보인다
            toast.show_text("화면 배율 %d%%" % percent)


# ------------------------------------------------------------------ − 100% +
class _Number(QLineEdit):
    """비율 숫자. 누르면 통째로 골라져서 바로 새 숫자를 칠 수 있다."""

    def __init__(self, box):
        super().__init__()
        self.box = box
        self.setObjectName("num")
        self.setAlignment(Qt.AlignCenter)
        self.setMaxLength(6)
        self.setAccessibleName("화면 배율")
        self.setToolTip("화면 배율 (Ctrl + 마우스 휠)")
        self.returnPressed.connect(self._enter)

    def rescaled(self):
        self.setFixedWidth(self.fontMetrics().horizontalAdvance("000%") + px(14))

    def _enter(self):
        self.box.commit()
        self.selectAll()

    def focusInEvent(self, ev):
        super().focusInEvent(ev)
        QTimer.singleShot(0, self, self.selectAll)      # 누른 자리에 커서가 놓인 뒤에

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        if ev.reason() not in (Qt.PopupFocusReason, Qt.ActiveWindowFocusReason):    # 다른 프로그램에 갔다 와서 마저 칠 수 있게
            self.box.commit()
            self.deselect()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.box.show_value()
            self.clearFocus()
        elif ev.key() != Qt.Key_Space or self.isModified():     # 스페이스로 누르던 [+]가 꺼져서 넘어왔으면 숫자를 지우지 않는다
            super().keyPressEvent(ev)


class ScaleBox(QFrame):
    """− 100% +"""

    def __init__(self, scaler):
        super().__init__()
        self.scaler = scaler
        self._shown = None
        self.setObjectName("scale")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(3), 0, px(3), 0)
        lay.setSpacing(0)
        self.less = icon_button("remove", "작게 (Ctrl + −)", lambda: self._click(self.less, False))
        self.num = _Number(self)
        self.more = icon_button("add", "크게 (Ctrl + +)", lambda: self._click(self.more, True))
        for b, icon in ((self.less, "remove"), (self.more, "add")):
            b.setFixedSize(px(24), px(24))
            b.setFocusPolicy(Qt.TabFocus)           # 끝값에서 꺼질 때 숫자 칸으로 초점이 넘어가지 않게
            theme.set_icon(b, icon, "muted", 12)
        for w in (self.less, self.num, self.more):
            lay.addWidget(w)
        self.num.rescaled()
        scaler.core.changed.connect(self._refresh)
        self.show_value()

    def _click(self, b, up):
        p = QCursor.pos()
        q = b.mapFromGlobal(p)
        if not b.rect().contains(q):                # 키보드로 눌렀다
            q = b.rect().center()
            p = b.mapToGlobal(q)
        self.scaler.set(step(self.scaler.value(), up),
                        (b, QPointF(q.x() / b.width(), q.y() / b.height()), QPointF(p)))

    def commit(self):
        """적은 숫자를 적용한다. 숫자가 아니면 원래대로."""
        v = parse(self.num.text())
        if v is not None:
            self.scaler.set(v)
        self.show_value()

    def _refresh(self):
        if self.scaler.value() != self._shown:      # 다른 설정이 바뀐 것이면 치고 있던 숫자를 지우지 않는다
            self.show_value()

    def full_width(self):
        return self.num.width() + 2 * px(24) + 2 * px(3)

    def set_short(self, on):
        """아주 좁으면 숫자만 남긴다."""
        for b in (self.less, self.more):
            if on:
                self._hand_over(b)
            b.setVisible(not on)

    def show_value(self):
        self._shown = v = self.scaler.value()
        set_quietly(self.num, self.num.setText, "%d%%" % v)
        if self.num.hasFocus():
            self.num.selectAll()
        for b, on in ((self.less, v > LO), (self.more, v < HI)):
            if not on:
                self._hand_over(b)
            b.setEnabled(on)

    def _hand_over(self, b):
        """끄거나 감출 버튼의 초점을 숫자로 옮긴다(그냥 두면 Qt 가 창의 다음 버튼인 [종료]로 넘긴다)."""
        if b.hasFocus():
            self.num.setFocus()
