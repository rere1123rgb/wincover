# -*- coding: utf-8 -*-
"""보스 키 설정의 부품: 보여 줄 화면 고르기, 모니터별로 고르기."""
import os

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QFileDialog, QMenu, QVBoxLayout, QWidget

from . import decoys, theme
from .controls import ClearEdit, TileKeys, label, run, show_if
from .theme import px
from .widgets import (IMG_FILTER, DecoyPickerDialog, Gallery, PictureTile, ProgramPickerDialog, boss_screen, decoy_picture,
                      form_line)

BLACK = {"cover_mode": "solid", "color": "#000000"}


def _black():
    pm = QPixmap(8, 5)
    pm.fill(Qt.black)
    return pm


def screen_picture(style):
    """그 화면을 나타내는 작은 그림(QPixmap)이나 아이콘 이름."""
    key = boss_screen(style)[0]
    if key == "black":
        return _black()
    if key in decoys.LABELS:
        return QPixmap(decoy_picture(key))
    pm = QPixmap(style.get("image") or style.get("decoy_image") or "") if key == "file" else QPixmap()
    return "picture" if key == "file" and pm.isNull() else "window" if pm.isNull() else pm


def screen_name(style):
    """'엑셀 화면', '검은 화면' 처럼 문장에 넣을 이름."""
    key, name = boss_screen(style)
    if key == "file":
        return "이미지 화면"
    return name if name.endswith("화면") else name + " 화면"


class BossScreen(QWidget):
    """보여 줄 화면 고르기. 바꾸면 edited(새 cfg["boss_style"])."""
    edited = Signal(dict)

    def __init__(self):
        super().__init__()
        self._style = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(14), px(14), px(14), px(12))
        lay.setSpacing(px(10))
        kinds = sorted(decoys.KINDS, key=lambda k: k[0] != "update")        # 업데이트 화면이 맨 앞
        self.gallery = Gallery([(k, name, decoy_picture(k)) for k, name in kinds] + [
            ("black", "검은 화면", _black()), ("program", DecoyPickerDialog.PROGRAM, "window"),
            ("file", DecoyPickerDialog.FILE, "picture")], 3)
        self.gallery.picked.connect(self._pick)
        lay.addWidget(self.gallery)
        self.name = ClearEdit()
        self.name.setMaxLength(100)
        self.name.textEdited.connect(lambda t: self._put(dict(self._style, decoy_name=t)))
        self.name_line = form_line("창 이름", 0, self.name)
        lay.addWidget(self.name_line)
        self.note = label(DecoyPickerDialog.NOTES["program"], "note", wrap=True)
        lay.addWidget(self.note)

    def show_style(self, style):
        """설정에 맞춘다(신호 없이)."""
        if style == self._style:
            return
        self._style = dict(style)
        key, name = boss_screen(style)
        self.gallery.select(key)
        self.gallery.set_tile("program", name if key == "program" else DecoyPickerDialog.PROGRAM)
        self.gallery.set_tile("file", name if key == "file" else DecoyPickerDialog.FILE,
                              screen_picture(style) if key == "file" else "picture")
        show_if(self.name_line, key in decoys.DEFAULT_NAMES)
        self.name.setPlaceholderText(decoys.DEFAULT_NAMES.get(key, ""))
        if self.name.text() != (style.get("decoy_name") or ""):
            self.name.setText(style.get("decoy_name") or "")
        show_if(self.note, key == "program")

    def _put(self, style):
        self.show_style(style)
        self.edited.emit(style)

    def _pick(self, key):
        style = None
        if key == "program":
            dlg = ProgramPickerDialog(self.window(), multi_select=False, title="프로그램 선택", note="", ok_text="선택")
            if run(dlg) and dlg.chosen:
                style = {"cover_mode": "decoy", "decoy_exe": dlg.chosen["exe"], "decoy_title": dlg.chosen["title"]}
        elif key == "file":
            cur = self._style.get("image") or ""
            path, _ = QFileDialog.getOpenFileName(self.window(), "이미지 선택", os.path.dirname(cur), IMG_FILTER)
            if path:
                style = {"cover_mode": "image", "image": os.path.normpath(path)}
        elif key == "black":
            style = dict(BLACK)
        else:
            style = {"cover_mode": "decoy", "decoy_image": key}
        if style is None:
            self.gallery.select(boss_screen(self._style)[0])
        else:
            self._put(style)


class MonitorTile(TileKeys, PictureTile):
    """모니터 하나. 보스 키를 누르면 어떤 모습이 되는지 그림으로."""

    def __init__(self, no):
        super().__init__("모니터 %d" % no)
        self.no, self.off = no, False
        self.setCheckable(False)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        p.setBrush(theme.c("sunken") if self.off or self._pm is None else self._picture_brush(r))
        hot = self.underMouse() or self._ring
        p.setPen(QPen(theme.c("accent" if hot else "faint"), 2, Qt.DashLine if self.off else Qt.SolidLine))
        p.drawRoundedRect(r, px(5), px(5))
        f = QFont(self.font())
        if self.off:
            f.setPixelSize(px(12))
            p.setFont(f)
            p.setPen(theme.c("muted"))
            p.drawText(r, Qt.AlignCenter | Qt.TextWordWrap, "가리지 않기")
        elif self._glyph:
            n = px(24)
            theme.paint_icon(p, self._glyph, QRectF(r.center().x() - n / 2, r.center().y() - n / 2, n, n), theme.c("muted"))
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
    """모니터들이 놓인 모습 그대로의 그림. 누르면 그 모니터를 어떻게 할지 고른다. 바꾸면 edited({고유 이름: "black"/"off"})."""
    edited = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setFixedHeight(px(146))
        self.tiles, self._sig, self._keys, self._picks, self._name = {}, None, {}, {}, ""
        self._rects = {}

    def show_state(self, monitors, keys, picks, style):
        """monitors = [(번호, 자리, 주 모니터인가)], keys = 고유 이름을 알려 주는 함수, picks = cfg["boss_monitors"]."""
        sig = tuple((n, tuple(r)) for n, r, _p in monitors)
        if sig != self._sig:
            self._sig, self._keys, self._rects = sig, keys(), {n: r for n, r, _p in monitors}
            for t in self.tiles.values():
                t.deleteLater()
            self.tiles = {}
            for n in self._rects:
                t = self.tiles[n] = MonitorTile(n)
                t.setParent(self)
                t.clicked.connect(lambda _=False, no=n: self._menu(no))
                t.show()
            self._place()
        self._picks, self._name = dict(picks), screen_name(style)
        for n, t in self.tiles.items():
            what = picks.get(self._keys.get(n), "")
            t.off = what == "off"
            t.set_picture(_black() if what == "black" else screen_picture(style))
            t.setAccessibleName("모니터 %d: %s" % (n, self.NAMES.get(what) or self._name))

    NAMES = {"black": "검은 화면", "off": "가리지 않기"}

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

    def menu_for(self, no):
        """그 모니터를 눌렀을 때의 메뉴."""
        key = self._keys.get(no)
        cur = self._picks.get(key, "")
        m = QMenu(self)
        for what, text in (("", self._name), ("black", self.NAMES["black"]), ("off", self.NAMES["off"])):
            if what == "black" and self._name == text:
                continue
            a = m.addAction(text)
            a.setCheckable(True)
            a.setChecked(what == cur)
            if what == "off":       # 하나는 가려야 한다
                a.setEnabled(cur == "off" or sum(self._picks.get(self._keys.get(n), "") != "off" for n in self.tiles) > 1)
            a.triggered.connect(lambda _=False, w=what: self._set(key, w))
        return m

    def _menu(self, no):
        t, m = self.tiles[no], self.menu_for(no)
        m.exec(t.mapToGlobal(QPoint(px(8), t.height() - px(8))))
        m.deleteLater()

    def _set(self, key, what):
        picks = {k: v for k, v in self._picks.items() if k != key}
        if what:
            picks[key] = what
        if picks != self._picks:
            self.edited.emit(picks)
