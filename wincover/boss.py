# -*- coding: utf-8 -*-
"""보스 키 설정의 부품: 모니터 그림, 보여 줄 화면 고르기, 화면을 모니터로 끌어다 놓기."""
import os

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QVBoxLayout, QWidget

from . import decoys, theme
from .controls import ClearEdit, TileKeys, label, run, show_if
from .theme import px
from .widgets import (IMG_FILTER, DecoyPickerDialog, Gallery, PictureTile, ProgramPickerDialog, boss_screen, decoy_groups,
                      decoy_picture, form_line)

OFF = "off"             # 가리지 않기
BLACK = {"cover_mode": "solid", "color": "#000000"}


# ------------------------------------------------------------------ 설정: boss_style(모두 같을 때), boss_monitors(따로 정한 모니터)
def screens(cfg, keys):
    """{모니터 번호: 보스 키를 누르면 거기에 보일 것(OFF 나 화면 모양)}. keys = {번호: 고유 이름}."""
    common, own = cfg["boss_style"], cfg["boss_monitors"]
    out = {n: BLACK if own.get(k) == "black" else own.get(k) or common for n, k in keys.items()}
    return out if any(v != OFF for v in out.values()) else dict.fromkeys(keys, common)      # 하나는 가린다


def with_screen(cfg, keys, no, what):
    """모니터 no(None = 지금 있는 모니터 모두)에 what 을 보이게 한 (boss_style, boss_monitors). 가리는 모니터가 없게 되면 None."""
    common, own = cfg["boss_style"], cfg["boss_monitors"]
    if what == OFF and (no is None or all(v == OFF for n, v in screens(cfg, keys).items() if n != no)):
        return None
    if no is None:
        return what, {k: v for k, v in own.items() if k not in keys.values()}
    own = {k: v for k, v in own.items() if k != keys[no]}
    if what != common:
        own[keys[no]] = "black" if what == BLACK else what
    return common, own


def _black():
    pm = QPixmap(8, 5)
    pm.fill(Qt.black)
    return pm


def screen_picture(style):
    """그 화면을 나타내는 작은 그림(QPixmap)이나 아이콘 이름."""
    if style == OFF:
        return "eye"
    key = boss_screen(style)[0]
    if key == "black":
        return _black()
    if key in decoys.LABELS:
        return QPixmap(decoy_picture(key))
    pm = QPixmap(style.get("image") or style.get("decoy_image") or "") if key == "file" else QPixmap()
    return "picture" if key == "file" and pm.isNull() else "window" if pm.isNull() else pm


def screen_name(style):
    """'엑셀 화면', '검은 화면' 처럼 문장에 넣을 이름."""
    if style == OFF:
        return "가리지 않기"
    key, name = boss_screen(style)
    if key == "file":
        return "이미지 화면"
    return name if name.endswith("화면") else name + " 화면"


class BossScreen(QWidget):
    """보여 줄 화면 고르기. 고르면 edited(OFF 나 화면 모양)."""
    edited = Signal(object)
    SHORT = {"update": "업데이트", "program": "프로그램…", "file": "이미지…"}     # 좁은 칸에 들어가게

    def __init__(self):
        super().__init__()
        self._style = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(14), px(14), px(14), px(12))
        lay.setSpacing(px(10))
        groups = [(name, [(k, self.SHORT.get(k, text), pic) for k, text, pic in items]) for name, items in decoy_groups()]
        full = next(g for g in groups if g[1][0][0] == "update")            # 모니터 전체로 보이는 것을 맨 앞에
        full[1].append(("black", "검은 화면", _black()))
        groups = [full] + [g for g in groups if g is not full]
        self.gallery = Gallery(groups + [("직접 고르기", [("program", self.SHORT["program"], "window"), ("file", self.SHORT["file"], "picture")])],
                               always=[(OFF, "가리지 않기", "eye")])
        self.gallery.picked.connect(self._pick)
        lay.addWidget(self.gallery)
        self.name = ClearEdit()
        self.name.setMaxLength(100)
        self.name.textEdited.connect(lambda t: self._put(dict(self._style, decoy_name=t)))
        self.name_line = form_line("창 이름", 0, self.name)
        lay.addWidget(self.name_line)
        self.note = label("", "note", wrap=True)
        lay.addWidget(self.note)

    def show_style(self, style):
        """지금 보일 것에 맞춘다(신호 없이). None = 모니터마다 다르다."""
        if style == self._style:
            return
        self._style = dict(style) if isinstance(style, dict) else style
        key, name = boss_screen(style) if isinstance(style, dict) else (style or "", "")
        self.gallery.select(key)
        self.gallery.set_tile("program", name if key == "program" else self.SHORT["program"])
        self.gallery.set_tile("file", name if key == "file" else self.SHORT["file"],
                              screen_picture(style) if key == "file" else "picture")
        show_if(self.name_line, key in decoys.DEFAULT_NAMES)
        self.name.setPlaceholderText(decoys.DEFAULT_NAMES.get(key, ""))
        text = style.get("decoy_name") or "" if isinstance(style, dict) else ""
        if self.name.text() != text:
            self.name.setText(text)
        self.note.setText("모니터마다 다른 화면이에요. 여기서 고르면 모두 같은 화면으로 바뀌어요." if style is None else
                          DecoyPickerDialog.NOTES["program"])
        show_if(self.note, style is None or key == "program")

    def _put(self, style):
        self.show_style(style)
        self.edited.emit(style)

    def make(self, key):
        """갤러리의 이름표가 뜻하는 것(OFF 나 화면 모양). 창을 열어 고르는 것을 취소하면 None."""
        if key == "program":
            dlg = ProgramPickerDialog(self.window(), multi_select=False, title="프로그램 선택", note="", ok_text="선택")
            return {"cover_mode": "decoy", "decoy_exe": dlg.chosen["exe"], "decoy_title": dlg.chosen["title"]} \
                if run(dlg) and dlg.chosen else None
        if key == "file":
            cur = self._style.get("image") or "" if isinstance(self._style, dict) else ""
            path, _ = QFileDialog.getOpenFileName(self.window(), "이미지 선택", os.path.dirname(cur), IMG_FILTER)
            return {"cover_mode": "image", "image": os.path.normpath(path)} if path else None
        return OFF if key == OFF else dict(BLACK) if key == "black" else {"cover_mode": "decoy", "decoy_image": key}

    def _pick(self, key):
        what = self.make(key)
        if what is None or what == OFF:         # 취소했거나, 가리지 않을 수 있는지는 받는 쪽이 정한다
            now = self._style
            self.gallery.select(boss_screen(now)[0] if isinstance(now, dict) else now or "")
        if what == OFF:
            self.edited.emit(what)
        elif what is not None:
            self._put(what)


class MonitorTile(TileKeys, PictureTile):
    """모니터 하나. 보스 키를 누르면 어떤 모습이 되는지 그림으로."""

    def __init__(self, no):
        super().__init__("모니터 %d" % no)
        self.no, self.what, self.name = no, None, ""
        self.chosen = self.aimed = False        # 고른 모니터인가 / 끌고 있는 화면을 여기에 놓을 것인가
        self.setCheckable(False)

    def show_screen(self, what, name="", pic=None):
        self.what, self.name = what, name or (screen_name(what) if what == OFF else boss_screen(what)[1])
        self.set_picture(pic if pic is not None else screen_picture(what))
        self.setAccessibleName("모니터 %d: %s" % (self.no, self.name))

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        off, strong = self.what == OFF, self.chosen or self.aimed
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setBrush(theme.c("sunken") if off or self._pm is None else self._picture_brush(r))
        p.setPen(QPen(theme.c("accent" if strong or self.underMouse() or self._ring else "faint"), 3 if strong else 1.5,
                      Qt.DashLine if off and not strong else Qt.SolidLine))
        p.drawRoundedRect(r, px(5), px(5))
        if self._glyph:
            n = px(22)
            theme.paint_icon(p, self._glyph, QRectF(r.center().x() - n / 2, r.center().y() - n / 2 - px(6), n, n), theme.c("muted"))
        f = QFont(self.font())
        f.setPixelSize(px(11))
        p.setFont(f)
        fm = QFontMetrics(f)
        room = r.width() - px(12)
        if fm.horizontalAdvance(self.name) > room:          # 세워 둔 모니터처럼 좁으면 작게
            f.setPixelSize(px(9))
            p.setFont(f)
            fm = QFontMetrics(f)
        text = fm.elidedText(self.name, Qt.ElideRight, int(room))
        w, h = fm.horizontalAdvance(text) + px(8), fm.height() + px(3)
        tag = QRectF(r.center().x() - w / 2, r.bottom() - h - px(5), w, h)
        p.setPen(Qt.NoPen)
        if self._pm is not None:                # 어떤 그림 위에서도 읽히게
            p.setBrush(QColor(20, 24, 33, 190))
            p.drawRoundedRect(tag, px(4), px(4))
        p.setPen(Qt.white if self._pm is not None else theme.c("text"))
        p.drawText(tag, Qt.AlignCenter, text)
        f.setPixelSize(px(12))
        f.setBold(True)
        p.setFont(f)
        n = px(20)
        tag = QRectF(r.left() + px(5), r.top() + px(5), n, n)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.c("accent"))
        p.drawRoundedRect(tag, px(5), px(5))
        p.setPen(theme.c("on_accent"))
        p.drawText(tag, Qt.AlignCenter, str(self.no))


class MonitorMap(QWidget):
    """모니터들이 놓인 모습 그대로의 그림. 누르면 그 모니터를 고른다: picked(번호. 고른 것을 다시 누르면 None = 모두)."""
    picked = Signal(object)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(px(146))
        self.tiles, self.keys, self.chosen = {}, {}, None       # keys = {번호: 고유 이름}
        self._sig, self._rects = None, {}

    def show_monitors(self, monitors, keys):
        """monitors = [(번호, 자리, 주 모니터인가)], keys = {번호: 고유 이름} 을 알려 주는 함수(느려서 모니터가 바뀌었을 때만 부른다)."""
        sig = tuple((n, tuple(r)) for n, r, _p in monitors)
        if sig == self._sig:
            return
        self._sig, self.keys, self._rects = sig, keys(), {n: r for n, r, _p in monitors}
        for t in self.tiles.values():
            t.deleteLater()
        self.tiles = {}
        for n in self._rects:
            t = self.tiles[n] = MonitorTile(n)
            t.setParent(self)
            t.clicked.connect(lambda _=False, no=n: self.picked.emit(None if self.chosen == no else no))
            t.show()
        if self.chosen not in self.tiles:
            self.chosen = None
        self._place()

    def forget(self):
        """다음에 모니터를 새로 알아본다(크기와 자리가 같은 다른 모니터로 바뀌었을 수 있다)."""
        self._sig = None

    def show_screens(self, screens):
        for n, t in self.tiles.items():
            t.chosen, t.aimed = self.chosen in (None, n) and len(self.tiles) > 1, False
            t.show_screen(screens[n])

    def at(self, pos):
        """화면의 이 자리에 보이는 모니터의 번호."""
        p = self.mapFromGlobal(pos)
        return next((n for n, t in self.tiles.items() if t.geometry().contains(p)), None) \
            if self.visibleRegion().contains(p) else None

    def _place(self):
        if not self._rects:
            return
        x0, y0 = min(r[0] for r in self._rects.values()), min(r[1] for r in self._rects.values())
        w = max(r[0] + r[2] for r in self._rects.values()) - x0
        h = max(r[1] + r[3] for r in self._rects.values()) - y0
        m = px(12)
        k = min((self.width() - 2 * m) / max(1, w), (self.height() - 2 * m) / max(1, h))
        dx, dy = (self.width() - w * k) / 2, (self.height() - h * k) / 2
        gap = px(2)
        for n, r in self._rects.items():
            self.tiles[n].setGeometry(QRect(round(dx + (r[0] - x0) * k) + gap, round(dy + (r[1] - y0) * k) + gap,
                                            max(px(24), round(r[2] * k) - 2 * gap), max(px(24), round(r[3] * k) - 2 * gap)))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place()


# ------------------------------------------------------------------ 끌어다 놓기
class _Ghost(QWidget):
    """끄는 동안 마우스를 따라다니는 그림."""

    def __init__(self, pm, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._pm = pm
        self.resize(pm.deviceIndependentSize().toSize())

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setOpacity(.85)
        p.drawPixmap(0, 0, self._pm)


class DragScreens(QObject):
    """갤러리의 화면을 모니터 그림으로 끌어다 놓기. 놓으면 dropped(갤러리의 이름표, 모니터 번호). Esc 는 취소."""
    dropped = Signal(str, int)

    def __init__(self, gallery, monitors, page):
        """page = 갤러리와 모니터 그림이 든 QScrollArea(가장자리로 끌고 가면 스크롤한다)."""
        super().__init__(page)
        self._tiles, self._map, self._page = {t: k for k, t in gallery.tiles.items()}, monitors, page
        self._from = self._ghost = None         # (타일, 누른 자리) / 끌고 있는 그림
        self._pos, self._real = QPoint(), {}
        self._scroll = QTimer(self, interval=16)
        self._scroll.timeout.connect(self._scroll_on)
        for t in self._tiles:
            t.installEventFilter(self)

    def eventFilter(self, o, ev):
        t = ev.type()
        if not o.isWidgetType():
            return False
        if self._ghost is not None:
            if t in (QEvent.KeyPress, QEvent.ShortcutOverride) and ev.key() == Qt.Key_Escape:
                ev.accept()                     # 받지 않으면 설정 창의 단축키(Esc = 닫기)가 된다
                if t == QEvent.KeyPress:
                    self._stop()
                return True
            if t == QEvent.MouseMove:
                self._move(ev.globalPosition().toPoint())
                return True
            if t == QEvent.MouseButtonRelease and ev.button() == Qt.LeftButton:
                self._move(ev.globalPosition().toPoint())
                key, no = self._tiles[self._from[0]], self._map.at(self._pos)
                self._stop()
                if no is not None:
                    self.dropped.emit(key, no)
                return True
            if t == QEvent.WindowDeactivate:
                self._stop()
        elif o in self._tiles:
            if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and ev.button() == Qt.LeftButton:
                self._from = o, ev.globalPosition().toPoint()
            elif t == QEvent.MouseMove and self._from and ev.buttons() & Qt.LeftButton and len(self._map.tiles) > 1:
                at = ev.globalPosition().toPoint()
                if (at - self._from[1]).manhattanLength() >= QApplication.startDragDistance():
                    self._start(o)
                    self._move(at)
                    return True
        return False

    def _start(self, tile):
        tile.setDown(False)                     # 놓아도 눌린 것으로 치지 않는다
        pm = tile.grab(QRect(0, 0, tile.width(), tile.height() - px(20)))       # 이름은 빼고
        self._ghost = _Ghost(pm.scaledToWidth(round(pm.width() * .7), Qt.SmoothTransformation), tile.window())
        self._ghost.show()
        self._real = {n: t.what for n, t in self._map.tiles.items()}
        QApplication.setOverrideCursor(Qt.ClosedHandCursor)
        QApplication.instance().installEventFilter(self)
        self._scroll.start()

    def _move(self, pos):
        self._pos = pos
        g = self._ghost
        g.move(g.parentWidget().mapFromGlobal(pos) + QPoint(px(10), px(10)))        # 놓을 모니터를 가리지 않게 비켜서
        g.raise_()
        self._aim()

    def _aim(self):
        """마우스가 올라간 모니터는 놓았을 때의 모습으로 보인다."""
        no, tile = self._map.at(self._pos), self._from[0]
        for n, t in self._map.tiles.items():
            if t.aimed != (n == no):
                t.aimed = n == no
                if t.aimed:
                    t.show_screen(OFF if self._tiles[tile] == OFF else None, tile.text(), tile.picture())
                else:
                    t.show_screen(self._real.get(n, t.what))

    def _scroll_on(self):
        v, edge = self._page.viewport(), px(36)
        y = v.mapFromGlobal(self._pos).y()
        by = y - edge if y < edge else max(0, y - v.height() + edge)
        if by:
            bar = self._page.verticalScrollBar()
            bar.setValue(bar.value() + max(-px(14), min(px(14), round(by / 3))))
            self._aim()

    def _stop(self):
        self._scroll.stop()
        QApplication.instance().removeEventFilter(self)
        QApplication.restoreOverrideCursor()
        self._ghost.hide()
        self._ghost.deleteLater()
        for n, t in self._map.tiles.items():
            if t.aimed:
                t.aimed = False
                t.show_screen(self._real.get(n, t.what))
        self._ghost = self._from = None
