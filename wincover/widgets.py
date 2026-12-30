# -*- coding: utf-8 -*-
"""창가리기 화면 부품: 모양 편집기, 가리개별 모양 창, 프로그램 고르기 창.

gui.py 에서 쓰며, gui.py 를 다시 불러오지 않는다(순환 방지). core 는 덕 타이핑으로 쓴다:
core.cfg, core.changed, core.target(id), core.set_target_style(id, dict|None),
core.share_apps(), core.set_share_apps(list), core.share_apps_is_default().
"""
import math
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageOps
from PySide6.QtCore import QEvent, QFileInfo, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontDatabase, QFontInfo, QFontMetrics, QImage, QImageReader, QPainter,
                           QPainterPath, QPen, QPixmap, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QColorDialog, QComboBox, QDialog,
                               QFileDialog, QFileIconProvider, QFontComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout,
                               QLineEdit, QScrollArea, QSizePolicy, QSlider, QSpinBox, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout, QWidget)

from . import config, decoys, meeting, pack, theme
from . import engine as eng
from .config import STYLE_KEYS
from .controls import (TAB_FOCUS, Box, ClearEdit, ElidedLabel, HelpDot, Row, Switch, TileKeys, button, label, plain_tip, run,
                       set_checked, set_quietly)
from .theme import px

MODES = (("blur", "흐림"), ("mosaic", "모자이크"), ("solid", "단색"), ("image", "이미지"),
         ("near", "가까이서만 보이기"), ("decoy", "위장 화면"), ("hide", "창 숨기기"))
MODE_SHORT = {"near": "가까이서만"}
# 이름과 그림만으로 알 수 있는 효과는 설명하지 않는다
MODE_DESC = {"near": "가까이서는 글자가 읽히고, 멀어지면 회색으로 보여요.",
             "decoy": "다른 화면이 떠 있는 것처럼 보여요.",
             "hide": "창이 없는 것처럼 뒤의 화면이 보이고, 클릭도 뒤로 가요.\n창에만 쓸 수 있어요. 영역과 모니터 전체는 흐림으로 가려요."}
FITS = (("cover", "꽉 채우기"), ("contain", "전체 보이기"), ("stretch", "늘이기"),
        ("tile", "바둑판식"))
STYLE_DEFAULT_EMPTY = ("decoy_exe", "decoy_title", "decoy_image", "decoy_name", "text_font")   # 설정에 없으면 ''(안 고름)
CLICK_NOTE = "켜짐: 가려진 채로 평소처럼 클릭할 수 있어요.\n꺼짐: 가린 곳은 클릭되지 않아요."
NOTIFY_NOTE = "Windows 알림은 뜨지 않고 알림 센터에만 쌓여요. 다른 알림이 뜨는 화면 오른쪽 아래도 가려요."
MUTE_NOTE = "가린 것이 있는 동안 PC 전체의 소리를 꺼요."
MUTE_HELP = "‘방송·회의 중 자동 가리기’를 켜 두었으면, 방송·회의 중에는 소리를 끄지 않아요."
IMG_FILTER = "이미지 (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;모든 파일 (*.*)"


def normalize_exe(text):
    """'C:\\a\\Zoom.EXE' / 'zoom' -> 'zoom.exe'. 비면 ''."""
    t = str(text).strip().strip('"').strip()
    t = t.replace("/", "\\").rsplit("\\", 1)[-1].strip().lower()
    if not t:
        return ""
    if "." not in t:
        t += ".exe"
    return t


def any_hwnd():
    """우리 화면의 아무 창이나 하나. 엔진이 화면이 멈췄는지 볼 때 쓴다."""
    return next((int(w.winId()) for w in QApplication.topLevelWidgets() if w.internalWinId()), None)


def decoy_picture(kind):
    """기본 위장 화면의 작은 그림(dev/make_decoys.py 가 만든다)."""
    return pack.path("ui/decoy_%s.png" % kind)


def decoy_groups():
    """기본 위장 화면을 Gallery 에 넣는 모양으로."""
    return [(name, [(k, text, decoy_picture(k)) for k, text in kinds]) for name, kinds in decoys.GROUPS]


_FRIENDLY = {}   # exe 이름 -> 보기 좋은 이름 (실행 중인 창에서 읽은 것만)


def _file_description(path):
    """exe 파일의 '파일 설명'(예: Zoom Workplace). 못 읽으면 ''."""
    if not path or sys.platform != "win32":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        ver = ctypes.WinDLL("version", use_last_error=True)
        ver.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        ver.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        ver.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                            ctypes.c_void_p]
        ver.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR,
                                       ctypes.POINTER(ctypes.c_void_p),
                                       ctypes.POINTER(wintypes.UINT)]
        n = ver.GetFileVersionInfoSizeW(path, None)
        if not n:
            return ""
        buf = ctypes.create_string_buffer(n)
        if not ver.GetFileVersionInfoW(path, 0, n, buf):
            return ""
        ptr, ln = ctypes.c_void_p(), wintypes.UINT()
        langs = []
        if ver.VerQueryValueW(buf, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(ln)) and ln.value >= 4:
            arr = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD))
            langs.append("%04x%04x" % (arr[0], arr[1]))
        langs += ["040904b0", "041204b0", "040904e4"]
        for lc in langs:
            if ver.VerQueryValueW(buf, "\\StringFileInfo\\%s\\FileDescription" % lc,
                                  ctypes.byref(ptr), ctypes.byref(ln)) and ln.value:
                t = ctypes.wstring_at(ptr.value, ln.value).strip("\x00 ").strip()
                if t:
                    return t
    except Exception:
        pass
    return ""


def friendly_name(exe):
    """목록에 보일 이름: 파일에 적힌 이름(예: Zoom Workplace). 모르면 exe 이름에서 만든다."""
    return _FRIENDLY.get(exe) or _pretty_exe(exe)


def program_name(path):
    """그 실행 파일의 보기 좋은 이름."""
    exe = os.path.basename(path).lower()
    if exe not in _FRIENDLY:
        _FRIENDLY[exe] = _file_description(path)
    return meeting.name(exe) or friendly_name(exe)


def running_programs():
    """[(exe 이름, exe 전체 경로, [창 제목...])] 지금 떠 있는 창을 프로그램별로 묶어서(우리 것은 뺀다)."""
    groups, order = {}, []
    try:
        for h, _label in eng.list_windows():
            try:
                if eng.window_pid(h) == eng.MY_PID:
                    continue
                path, exe = eng.window_exe(h)
                title = eng.window_text(h).strip()
            except Exception:
                continue
            if not exe:
                continue
            if exe not in groups:
                groups[exe] = (path, [])
                order.append(exe)
            if title:
                groups[exe][1].append(title)
    except Exception:
        pass
    out = [(e, groups[e][0], groups[e][1]) for e in order]
    for e, path, _t in out:
        if e not in _FRIENDLY:
            _FRIENDLY[e] = _file_description(path)
    out.sort(key=lambda a: a[0])
    return out


def _pretty_exe(exe):
    n = exe[:-4] if exe.endswith(".exe") else exe
    return n[:1].upper() + n[1:]


def decoy_summary(v):
    """고른 위장 화면을 사람이 읽는 글로."""
    img, exe, title = v.get("decoy_image") or "", v.get("decoy_exe") or "", v.get("decoy_title") or ""
    if img:
        return decoys.LABELS.get(decoys.kind_of(img)) or os.path.splitext(os.path.basename(img))[0]
    if exe:
        return "%s - %s" % (_pretty_exe(exe), title) if title else _pretty_exe(exe)
    return "선택 안 함"


def boss_screen(style):
    """보스 키 화면(cfg["boss_style"])이 무엇인가: (BossGallery 의 이름표, 보이는 이름)."""
    mode, img = style.get("cover_mode"), style.get("decoy_image") or ""
    if mode == "solid":
        return "black", "검은 화면"
    if mode == "image":
        return "file", decoy_summary({"decoy_image": style.get("image") or ""})
    return decoys.kind_of(img) or ("file" if img else "program" if style.get("decoy_exe") else decoys.DEFAULT), decoy_summary(style)


class ProgramPickerDialog(QDialog):
    """지금 켜져 있는 프로그램을 '프로그램 > 창' 두 단계 트리로 보여 주고 고르게 하는 창.
    multi_select=True 면 여러 개를 고를 수 있고, 확인하면 chosen_exes = [exe 이름...] 이 채워진다.
    (프로그램이든 그 아래 창이든, 고르면 그 프로그램의 exe 이름이 된다.)
    한 개만 고를 때는 chosen = {"exe", "title"} (title = 고른 창의 제목, 프로그램 전체면 "")."""

    NOTE = "Ctrl·Shift 키를 누른 채 여러 개를 선택할 수 있어요."

    def __init__(self, parent=None, multi_select=True, programs=None, title="실행 중인 프로그램",
                 note=None, ok_text="추가", exclude=(), typed=False):
        """typed = 꺼져 있는 프로그램도 파일 이름을 적어 넣을 수 있다."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self._multi = multi_select
        self._progs_fn = (lambda: programs) if programs is not None else running_programs
        self._exclude = {str(e).lower() for e in exclude}
        self.chosen = None
        self.chosen_exes = []
        em = px(17)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(10))
        self.now = QLabel()
        self.now.setWordWrap(True)
        self.now.setVisible(False)
        lay.addWidget(self.now)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(int(em * 2.2), int(em * 1.5)) if not multi_select
                              else QSize(int(em * 1.5), int(em * 1.5)))
        self.tree.setIndentation(int(em * 1.2))
        self.tree.setUniformRowHeights(False)
        if multi_select:
            self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.tree.itemDoubleClicked.connect(lambda *_: self._ok())
        self.tree.itemSelectionChanged.connect(self._upd)
        self.tree.currentItemChanged.connect(lambda *_: self._upd())
        lay.addWidget(self.tree, 1)
        self.note = QLabel(note if note is not None else self.NOTE)
        self.note.setObjectName("note")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        self.typed = None
        if typed:
            line = QHBoxLayout()
            line.setSpacing(px(8))
            line.addWidget(QLabel("파일 이름으로 추가"))
            self.typed = QLineEdit()
            self.typed.setPlaceholderText("예: zoom.exe")
            self.typed.setAccessibleName("파일 이름으로 추가")
            self.typed.textChanged.connect(lambda _t: self._upd())
            line.addWidget(self.typed, 1)
            lay.addLayout(line)
        row = QHBoxLayout()
        self.btn_refresh = button("새로고침", icon="refresh", on_click=self.reload)
        self.btn_ok = button(ok_text, "primary", on_click=self._ok)
        cancel = button("취소", on_click=self.reject)
        row.addWidget(self.btn_refresh)
        row.addStretch(1)
        row.addWidget(self.btn_ok)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.setMinimumSize(px(420), px(400))

    def _payload(self, exe, title):
        """트리 항목에 달 값. 서브클래스가 바꿀 수 있다."""
        return {"exe": exe, "title": title}

    def _add_programs(self, parent_item, is_current=None):
        """parent_item(없으면 맨 위)에 프로그램 > 창 항목을 채우고, is_current(exe, title)에 맞는 항목을 돌려준다."""
        em = self.fontMetrics().height()
        prov = QFileIconProvider()
        progs = [p for p in self._progs_fn() if p[0].lower() not in self._exclude]
        sel = None

        def put(it):
            if parent_item is None:
                self.tree.addTopLevelItem(it)
            else:
                parent_item.addChild(it)
        if not progs:
            e = QTreeWidgetItem(["(열려 있는 창이 없어요)"])
            e.setFlags(Qt.NoItemFlags)
            put(e)
        for exe, path, titles in progs:
            n = len(titles)
            friendly = _FRIENDLY.get(exe) or _pretty_exe(exe)
            it = QTreeWidgetItem([friendly + (" (창 %d개)" % n if n else "")])
            it.setToolTip(0, exe)
            if path:
                it.setIcon(0, prov.icon(QFileInfo(path)))
            it.setData(0, Qt.UserRole, self._payload(exe, ""))
            put(it)
            if is_current and is_current(exe, ""):
                sel = it
            for t in titles:
                el = self.fontMetrics().elidedText(t, Qt.ElideRight, em * 20)
                c = QTreeWidgetItem([el])
                c.setToolTip(0, plain_tip(t))
                c.setData(0, Qt.UserRole, self._payload(exe, t))
                it.addChild(c)
                if is_current and is_current(exe, t):
                    sel = c
        return sel

    def reload(self):
        self.tree.clear()
        self._add_programs(None)
        self._upd()

    def showEvent(self, e):
        if self.tree.topLevelItemCount() == 0:
            self.reload()
        super().showEvent(e)

    def _selected_payloads(self):
        out = []
        for it in (self.tree.selectedItems() if self._multi else [self.tree.currentItem()]):
            d = it.data(0, Qt.UserRole) if it else None
            if d:
                out.append(d)
        return out

    def _typed_exe(self):
        return normalize_exe(self.typed.text()) if self.typed is not None else ""

    def _upd(self):
        self.btn_ok.setEnabled(bool(self._selected_payloads() or self._typed_exe()))

    def _ok(self):
        ds = self._selected_payloads()
        exe = self._typed_exe()
        if exe:
            ds.append(self._payload(exe, ""))
        if not ds:
            return
        self._accept_payloads(ds)

    def _accept_payloads(self, ds):
        seen = []
        for d in ds:
            if d["exe"] not in seen:
                seen.append(d["exe"])
        self.chosen_exes = seen
        self.chosen = dict(ds[0])
        self.accept()


class PictureTile(QAbstractButton):
    """그림 아래에 이름이 있는, 하나를 고르는 단추."""
    TALL, SHORT = 70, 32            # 그림이 있을 때와 이름만 보일 때의 높이
    WIDE, LEAST = 66, 48

    def __init__(self, text, tip=""):
        super().__init__()
        self.setText(text)
        self.setToolTip(tip)
        self.setAccessibleName(text)
        self._pm = self._scaled = None
        self._glyph = ""
        self._ring = self._compact = False
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_picture(self, pm):
        """QPixmap 이나 아이콘 이름(theme.GLYPHS)."""
        self._pm, self._glyph = (None, pm) if isinstance(pm, str) else (pm, "")
        self._scaled = None
        self.update()

    def picture(self):
        return self._glyph or self._pm

    def set_compact(self, on):
        """자리가 모자라면 그림 없이 이름만."""
        if on != self._compact:
            self._compact = on
            self.updateGeometry()
            self.update()

    def sizeHint(self):
        return QSize(px(self.WIDE), px(self.SHORT if self._compact else self.TALL))

    def minimumSizeHint(self):
        if self._compact:
            f = QFont(self.font())
            f.setPixelSize(px(12))
            f.setBold(True)
            return QSize(QFontMetrics(f).horizontalAdvance(self.text()) + px(11), px(self.SHORT))
        return QSize(px(self.LEAST), px(self.TALL))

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

    def _picture_brush(self, r):
        """그림을 칸에 꽉 차게(넘치는 쪽은 자른다)."""
        dpr = self.devicePixelRatioF()
        want = QSize(max(1, round(r.width() * dpr)), max(1, round(r.height() * dpr)))
        if self._scaled is None or self._scaled.size() != want:
            pm = self._pm.scaled(want, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            self._scaled = pm.copy((pm.width() - want.width()) // 2, (pm.height() - want.height()) // 2,
                                   want.width(), want.height())
        br = QBrush(self._scaled)
        tr = QTransform()
        tr.translate(r.left(), r.top())
        tr.scale(1 / dpr, 1 / dpr)
        br.setTransform(tr)
        return br

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        on, ok = self.isChecked(), self.isEnabled()
        small = self._compact
        r = QRectF(2, 3, self.width() - 4, self.height() - 6) if small else \
            QRectF(3, 3, self.width() - 6, self.height() - px(20) - 6)
        if not ok:
            p.setOpacity(0.35)
        if small:
            p.setBrush(theme.c("soft" if on else "surface"))
        elif self._pm is not None:
            p.setBrush(self._picture_brush(r))
        else:
            p.setBrush(theme.c("sunken"))
        p.setPen(QPen(theme.c("edge_hover" if self.underMouse() and ok else "edge"), 1))
        p.drawRoundedRect(r, px(6), px(6))
        if self._glyph and not small:
            n = px(24)
            theme.paint_icon(p, self._glyph, QRectF(r.center().x() - n / 2, r.center().y() - n / 2, n, n), theme.c("muted"))
        if on or self._ring:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(theme.c("accent"), 2))
            p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), px(7), px(7))
        f = QFont(self.font())
        f.setPixelSize(px(12))
        f.setBold(on)
        p.setFont(f)
        fm = QFontMetrics(f)
        text, over = self.text(), fm.horizontalAdvance(self.text()) / max(1, self.width() - 2)
        if over > 1:
            f.setPixelSize(max(px(9), int(px(12) / over)))      # 좁으면 이름이 잘리지 않게 작게
            p.setFont(f)
            text = QFontMetrics(f).elidedText(text, Qt.ElideRight, self.width() - 2)
        p.setPen(theme.c("accent_text" if on else "text"))
        p.drawText(r if small else QRectF(0, self.height() - px(20), self.width(), px(20)), Qt.AlignCenter, text)


class _GalleryTile(TileKeys, PictureTile):
    TALL, WIDE, LEAST = 92, 108, 84


class Gallery(QWidget):
    """그림을 보고 하나를 고르는 판. 위에서 묶음을 고르면 그 묶음의 것만 보인다.
    groups = [(묶음 이름, [(이름표, 보이는 이름, 그림 파일이나 QPixmap 이나 아이콘 이름)])], always = 어느 묶음에서나 끝에 보이는 것."""
    picked = Signal(str)
    activated = Signal(str)         # 두 번 눌렀다
    OPENS = ("program", "file")     # 누를 때마다 고르는 창이 열리는 것
    COLUMNS = 5

    def __init__(self, groups, always=()):
        super().__init__()
        self.tiles, self.key, self._files, self._off, self._last = {}, "", {}, set(), ""
        self._groups, self._always, self._shown = [[i[0] for i in items] for _name, items in groups], [i[0] for i in always], None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(10))
        head = QWidget()
        line = QHBoxLayout(head)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(px(2))
        self.tabs = []
        for i, (name, _items) in enumerate(groups):
            b = button(name, "tab", on_click=lambda _=False, n=i: self.show_group(n))
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.tabs.append(b)
            line.addWidget(b)
        line.addStretch(1)
        lay.addWidget(head)
        board = QWidget()
        self._grid = QGridLayout(board)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(px(8))
        for c in range(self.COLUMNS):
            self._grid.setColumnStretch(c, 1)
        for key, text, pic in [i for _name, items in groups for i in items] + list(always):
            t = self.tiles[key] = _GalleryTile(text)
            t.setParent(board)
            t.hide()
            t.opens = key in self.OPENS
            if isinstance(pic, str) and (pack.packed(pic) or os.path.isabs(pic)):
                self._files[key] = pic          # 그 묶음을 처음 볼 때 읽는다
            else:
                t.set_picture(pic)
            t.clicked.connect(lambda _=False, k=key: self._click(k))
            t.installEventFilter(self)
        rows = max(math.ceil((len(g) + len(always)) / self.COLUMNS) for g in self._groups)
        board.setMinimumHeight(rows * px(_GalleryTile.TALL) + (rows - 1) * px(8))      # 묶음을 바꿔도 창 크기가 그대로이게
        lay.addWidget(board)
        lay.addStretch(1)
        self.show_group(0)

    def show_group(self, n):
        keys = [k for k in self._groups[n] + self._always if k not in self._off]
        self.tabs[n].setChecked(True)
        self._shown = n
        for t in self.tiles.values():
            self._grid.removeWidget(t)
        for i, k in enumerate(keys):
            t = self.tiles[k]
            if k in self._files:
                t.set_picture(QPixmap(self._files.pop(k)))
            self._grid.addWidget(t, i // self.COLUMNS, i % self.COLUMNS, Qt.AlignTop)
        for k, t in self.tiles.items():
            t.setVisible(k in keys)

    def offer(self, key, on):
        """그것을 고를 수 있게 보일지."""
        if on == (key in self._off):
            self._off ^= {key}
            self.show_group(self._shown)

    def eventFilter(self, o, ev):
        if ev.type() == QEvent.MouseButtonDblClick and ev.button() == Qt.LeftButton:
            self.activated.emit(next(k for k, t in self.tiles.items() if t is o))
        return super().eventFilter(o, ev)

    def _click(self, key):
        self.key = key
        self.picked.emit(key)

    def select(self, key):
        """신호 없이 고른다. 없는 이름표면 아무것도 고르지 않은 모습. 고른 것이 바뀌었으면 그 묶음을 보인다."""
        self.key = key if key in self.tiles else ""
        n = next((i for i, g in enumerate(self._groups) if key in g), self._shown)
        if key != self._last and n != self._shown:
            self.show_group(n)
        self._last = key
        for k, t in self.tiles.items():
            on = k == self.key
            if t.isChecked() != on:
                t.setAutoExclusive(False)
                t.setChecked(on)
                t.setAutoExclusive(True)
            t.update()

    def set_tile(self, key, text, pic=None):
        t = self.tiles[key]
        t.setText(text)
        t.setAccessibleName(text)
        t.setToolTip(text)
        if pic is not None:
            t.set_picture(pic)
        t.update()


class DecoyPickerDialog(QDialog):
    """위장 화면 고르기. 고르는 대로 changed(값의 이름, 값)로 알려서 바로 보이고, 취소하면 열 때의 값으로 되돌린다.
    [확인]을 누르면 chosen = {"decoy_image", "decoy_exe", "decoy_title", "decoy_name"}."""
    changed = Signal(str, str)
    KEYS = ("decoy_exe", "decoy_title", "decoy_name", "decoy_image")
    NOTES = dict(dict.fromkeys(decoys.FULL, "모니터 전체를 가릴 때 어울려요."), program="선택한 프로그램을 계속 켜 두어야 해요.")
    PROGRAM, FILE = "실행 중인 프로그램…", "이미지 파일…"

    def __init__(self, cur, parent=None):
        super().__init__(parent)
        self.setWindowTitle("위장 화면")
        self._v = {k: cur.get(k) or "" for k in self.KEYS}
        self._was, self._told = dict(self._v), dict(self._v)
        self.chosen = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(12))
        self.gallery = Gallery(decoy_groups() + [("직접 고르기", [("program", self.PROGRAM, "window"), ("file", self.FILE, "picture")])])
        self.gallery.picked.connect(self._pick)
        self.gallery.activated.connect(lambda k: self._ok() if k in decoys.LABELS else None)
        lay.addWidget(self.gallery)
        self.note = label("", "note", wrap=True)
        self.name = ClearEdit(self._v["decoy_name"])
        self.name.setMaxLength(100)
        self.name.textEdited.connect(self._named)
        self.name_line = form_line("창 이름", 0, self.name)
        foot = QHBoxLayout()
        foot.setSpacing(px(12))
        foot.addWidget(self.name_line, 1)
        foot.addWidget(self.note, 1)
        self.btn_ok = button("확인", "primary", on_click=self._ok)
        self.btn_ok.setDefault(True)
        foot.addWidget(self.btn_ok, 0, Qt.AlignVCenter)
        foot.addWidget(button("취소", on_click=self.reject), 0, Qt.AlignVCenter)
        lay.addStretch(1)
        lay.addLayout(foot)
        self._show()
        self.resize(px(620), self.sizeHint().height())

    def _kind(self):
        """지금 고른 것의 이름표."""
        img = self._v["decoy_image"]
        return decoys.kind_of(img) or ("file" if img else "program" if self._v["decoy_exe"] else "")

    def _show(self):
        kind = self._kind()
        self.gallery.select(kind)
        self.gallery.set_tile("program", decoy_summary(self._v) if kind == "program" else self.PROGRAM)
        pm = QPixmap(self._v["decoy_image"]) if kind == "file" else None
        self.gallery.set_tile("file", decoy_summary(self._v) if kind == "file" else self.FILE,
                              pm if pm is not None and not pm.isNull() else "picture")
        named = kind in decoys.DEFAULT_NAMES
        self.name_line.setVisible(named)
        self.name.setPlaceholderText(decoys.DEFAULT_NAMES.get(kind, ""))
        self.note.setText(self.NOTES.get(kind, ""))
        self.note.setVisible(not named)
        self.btn_ok.setEnabled(bool(kind))

    def _pick(self, key):
        if key == "program":
            dlg = ProgramPickerDialog(self, multi_select=False, title="프로그램 선택", note="", ok_text="선택")
            if run(dlg) and dlg.chosen:
                self._v.update(decoy_exe=dlg.chosen["exe"], decoy_title=dlg.chosen["title"], decoy_image="")
        elif key == "file":
            cur = self._v["decoy_image"] if self._kind() == "file" else ""
            path, _ = QFileDialog.getOpenFileName(self, "이미지 선택", os.path.dirname(cur), IMG_FILTER)
            if path:
                self._v.update(decoy_exe="", decoy_title="", decoy_image=os.path.normpath(path))
        else:
            self._v.update(decoy_exe="", decoy_title="", decoy_image=key)
        self._show()
        self._tell()

    def _named(self, _text=""):
        self._v["decoy_name"] = " ".join(self.name.text().split())
        self._tell()

    def _tell(self):
        """바뀐 값만 알린다. 그림이 프로그램보다 앞서므로, 바뀌는 사이에 다른 화면이 비치지 않게 그림은 맨 먼저나 맨 나중에."""
        first = bool(self._v["decoy_image"])
        for k in sorted(self.KEYS, key=lambda k: (k == "decoy_image") != first):
            if self._v[k] != self._told[k]:
                self._told[k] = self._v[k]
                self.changed.emit(k, self._v[k])

    def _ok(self):
        self._named()
        self.chosen = dict(self._v)
        self.accept()

    def reject(self):
        self._v = dict(self._was)
        self._tell()
        super().reject()


class SliderValue(QLineEdit):
    """슬라이더 옆 숫자. 보기엔 그냥 숫자지만 눌러서 직접 고칠 수 있다.
    bind(slider, scale): 표시값 = 슬라이더 값 / scale (예: 거리 보정 1.00 = 100/100)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._slider = None
        self._scale = 1
        self.setObjectName("num")
        self.setAlignment(Qt.AlignCenter)
        self.editingFinished.connect(self._commit)
        self.textChanged.connect(self._fit)

    def bind(self, slider, scale=1):
        self._slider, self._scale = slider, scale
        return self

    def _fit(self, _t=""):
        fm = self.fontMetrics()
        self.setFixedWidth(max(fm.horizontalAdvance("000"), fm.horizontalAdvance(self.text())) + px(18))

    def rescaled(self):
        self._fit()

    def setText(self, t):
        if not self.hasFocus():        # 고치는 중에는 덮어쓰지 않는다
            super().setText(t)

    def _commit(self):
        sl = self._slider
        if sl is None:
            return
        m = re.search(r"-?\d+(?:\.\d+)?", self.text())
        if m:
            v = round(float(m.group()) * self._scale)
            v = max(sl.minimum(), min(sl.maximum(), v))
            if v != sl.value():
                sl.setValue(v)
        self.clearFocus()
        sl.valueChanged.emit(sl.value())     # 표시를 원래 형식으로 되돌린다


class FormLabel(QWidget):
    """입력칸 왼쪽의 이름. width = 줄을 세울 너비(화면 비율 100% 때의 값, 0 = 글 길이만큼)."""

    def __init__(self, text, width=0, help=""):
        super().__init__()
        self._w = width
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(2))
        lay.addWidget(QLabel(text))
        if help:
            lay.addWidget(HelpDot(help))
        lay.addStretch(1)
        self.rescaled()

    def rescaled(self):
        if self._w:
            self.setFixedWidth(max(px(self._w), self.sizeHint().width()))


def form_line(title, width, *controls, stretch=False):
    """이름 + 입력칸들. width = FormLabel 의 것. stretch=True 면 칸을 늘리지 않고 왼쪽에 붙인다."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(px(8))
    lay.addWidget(FormLabel(title, width))
    for i, c in enumerate(controls):
        lay.addWidget(c, 0 if stretch or i else 1)
    if stretch:
        lay.addStretch(1)
    return w


class SliderRow(QWidget):
    """이름 · 슬라이더 · 숫자 한 줄."""
    moved = Signal(int)

    def __init__(self, title, lo, hi, width=0, help="", step=10):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        lay.addWidget(FormLabel(title, width, help))
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(lo, hi)
        self.slider.setPageStep(step)
        self.slider.setAccessibleName(title)
        self.val = SliderValue().bind(self.slider)
        self.val.setAccessibleName(title)
        self.slider.valueChanged.connect(self._changed)
        lay.addWidget(self.slider, 1)
        lay.addWidget(self.val)

    def _changed(self, v):
        self.val.setText(str(v))
        self.moved.emit(int(v))

    def value(self):
        return self.slider.value()

    def set_value(self, v):
        """신호 없이 넣는다."""
        if self.slider.value() != int(v):
            set_quietly(self.slider, self.slider.setValue, int(v))
        self.val.setText(str(int(v)))


# ------------------------------------------------------------------ 효과 고르기: 효과를 입힌 그림 단추
_W, _H = 228, 150           # 견본 그림 크기(단추보다 크게 그려서 줄인다)
_base = None
_covers = {}


def _sample_base():
    """가리기 전 화면 견본: 글 몇 줄과 사진 하나."""
    global _base
    if _base is None:
        im = Image.new("RGB", (_W, _H), (255, 255, 255))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, _W, 24], fill=(226, 231, 240))
        for i, col in enumerate(((240, 120, 100), (244, 190, 80), (110, 196, 120))):
            d.ellipse([12 + i * 17, 7, 22 + i * 17, 17], fill=col)
        d.ellipse([16, 40, 52, 76], fill=(243, 156, 62))
        for x, y, w, h, col in ((64, 43, 78, 12, (40, 50, 70)), (64, 63, 58, 9, (140, 150, 168)),
                                (16, 92, 124, 9, (70, 80, 100)), (16, 109, 104, 9, (70, 80, 100)),
                                (16, 126, 116, 9, (70, 80, 100))):
            d.rounded_rectangle([x, y, x + w, y + h], h // 2, fill=col)
        d.rounded_rectangle([156, 40, 212, 136], 7, fill=(64, 156, 214))
        d.ellipse([190, 50, 203, 63], fill=(255, 224, 120))
        d.polygon([(156, 118), (178, 84), (196, 110), (204, 100), (212, 112), (212, 130), (156, 130)],
                  fill=(62, 142, 90))
        _base = im
    return _base.copy()


def _cover_picture(path):
    """그림 파일을 견본 크기에 꽉 채운 것. 못 읽으면 None."""
    try:
        key = (path, 0 if pack.packed(path) else os.path.getmtime(path))
    except OSError:
        return None
    if key not in _covers:
        im = None
        rd = QImageReader(path)
        rd.setAutoTransform(True)
        sz = rd.size()
        if sz.isValid():
            rd.setScaledSize(sz.scaled(_W, _H, Qt.KeepAspectRatioByExpanding))
        q = rd.read()
        if not q.isNull():
            q = q.scaled(_W, _H, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            q = q.copy((q.width() - _W) // 2, (q.height() - _H) // 2, _W, _H)
            q = q.convertToFormat(QImage.Format_RGBA8888)
            im = Image.frombuffer("RGBA", (_W, _H), bytes(q.constBits()), "raw", "RGBA", q.bytesPerLine(), 1)
            im = im.convert("RGB")
        while len(_covers) > 7:
            _covers.pop(next(iter(_covers)))
        _covers[key] = im
    return _covers[key]


def _sample_picture():
    """아직 이미지를 고르지 않았을 때의 견본: 노을."""
    im = Image.new("RGB", (_W, _H))
    d = ImageDraw.Draw(im)
    for y in range(_H):
        t = y / _H
        d.line([0, y, _W, y], fill=(int(88 + 160 * t), int(112 + 60 * t), int(196 - 70 * t)))
    d.ellipse([138, 40, 186, 88], fill=(255, 226, 150))
    d.polygon([(0, 120), (52, 72), (96, 112), (140, 84), (_W, 128), (_W, _H), (0, _H)], fill=(52, 66, 112))
    return im


def effect_sample(mode, v):
    """효과를 입힌 견본 그림(PIL). v = 가림 효과 설정."""
    k = max(0, min(100, int(v.get("strength") or 0))) / 100.0
    im = _sample_base()
    if mode == "blur":
        im = im.filter(ImageFilter.GaussianBlur(2 + 12 * k))
    elif mode == "mosaic":
        n = max(5, int(24 - 17 * k))
        im = im.resize((n, max(3, round(n * _H / _W))), Image.BOX).resize((_W, _H), Image.NEAREST)
    elif mode == "near":
        im = Image.blend(im.convert("L").convert("RGB"), Image.new("RGB", (_W, _H), (222, 226, 232)), 0.62 + 0.24 * k)
    elif mode == "solid":
        col = QColor(v.get("color") or "#505a64")
        im = Image.new("RGB", (_W, _H), (col.red(), col.green(), col.blue()) if col.isValid() else (80, 90, 100))
    elif mode == "image":
        im = _cover_picture(v.get("image") or "") or _sample_picture()
    elif mode == "decoy":
        img = v.get("decoy_image") or decoys.DEFAULT
        kind = decoys.kind_of(img)
        im = _cover_picture(decoy_picture(kind) if kind else img) or Image.new("RGB", (_W, _H), (236, 240, 246))
    elif mode == "hide":
        im = _sample_picture()
        d = ImageDraw.Draw(im)
        for a in range(0, 160, 16):             # 창이 있던 자리
            for y in (30, 118):
                d.rectangle([34 + a, y, 34 + a + 8, y + 3], fill=(255, 255, 255))
            if a < 88:
                for x in (34, 191):
                    d.rectangle([x, 30 + a, x + 3, 30 + a + 8], fill=(255, 255, 255))
    if mode in ("blur", "mosaic", "decoy") and v.get("gray"):
        im = im.convert("L").convert("RGB")
    if mode in ("blur", "mosaic", "near") and v.get("two_tone"):
        im = ImageOps.colorize(im.convert("L"), *eng.LOW_CONTRAST)
    if mode == "near" and v.get("dim"):
        im = Image.blend(im, Image.new("RGB", im.size), min(90, int(v["dim"])) / 100)
    return im


class EffectTile(PictureTile):
    """가림 효과 하나를 견본 그림으로 보여 주는 단추."""

    # 이 효과의 그림에 영향을 주는 값
    USES = {"blur": ("strength", "gray", "two_tone"), "mosaic": ("strength", "gray", "two_tone"), "near": ("strength", "two_tone", "dim"),
            "solid": ("color",), "image": ("image",), "decoy": ("decoy_image", "gray"), "hide": ()}

    def __init__(self, key, text, tip):
        super().__init__(text, tip)
        self.key = key
        self._sig = None

    def set_params(self, v):
        sig = tuple(v.get(k) for k in self.USES[self.key])
        if sig != self._sig:
            self._sig = sig
            im = effect_sample(self.key, v).convert("RGBA")
            self.set_picture(QPixmap.fromImage(QImage(im.tobytes(), im.width, im.height, im.width * 4,
                                                      QImage.Format_RGBA8888).copy()))


def paint_swatch(b, color, text=None):
    """단추를 그 색으로 칠하고 색 이름(또는 text)을 적는다."""
    c = QColor(color)
    if not c.isValid():
        c = QColor("#505a64")
    b.setText(c.name().upper() if text is None else text)
    b.setStyleSheet("QPushButton { background: %s; color: %s; border-color: %s; }"
                    % (c.name(), "#000" if c.lightness() > 140 else "#fff", theme.hex_("edge_hover")))


class _Recent(TileKeys, QAbstractButton):
    """이미지 하나(now = 지금 쓰는 것). 누르면 쓰고, 마우스를 올리면 나오는 ×나 Delete 키로 지운다."""
    removed = Signal(str)

    def __init__(self, path, now=False):
        super().__init__()
        self.path, self.now = path, now
        self._pm = None
        name = os.path.basename(path)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)
        im = _cover_picture(path)
        if im is not None:
            im = im.convert("RGBA")
            self._pm = QPixmap.fromImage(QImage(im.tobytes(), im.width, im.height, im.width * 4, QImage.Format_RGBA8888).copy())

    def usable(self):
        return self._pm is not None

    def sizeHint(self):
        return QSize(px(46), px(30))

    minimumSizeHint = sizeHint

    def _cross(self):
        d = px(15)
        return QRectF(self.width() - d, 0, d, d)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.isDown() and self._cross().contains(ev.position()):
            self.setDown(False)
            self.removed.emit(self.path)
            return
        super().mouseReleaseEvent(ev)

    def mouseMoveEvent(self, ev):
        super().mouseMoveEvent(ev)
        self.setToolTip(("지우기" if self.now else "목록에서 지우기") if self._cross().contains(ev.position()) else self.accessibleName())
        self.update()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.removed.emit(self.path)
        else:
            super().keyPressEvent(ev)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(r, px(5), px(5))
        p.setClipPath(path)
        if self._pm is not None:
            p.drawPixmap(r, self._pm, QRectF(self._pm.rect()))
        else:
            p.fillRect(r, theme.c("hover"))         # 옮기거나 지운 파일
        p.setClipping(False)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(theme.c("accent" if self.now or self.hasFocus() or self.underMouse() else "edge"), 1.5 if self.now or self.hasFocus() else 1))
        p.drawRoundedRect(r, px(5), px(5))
        if self.underMouse() or self.hasFocus():
            c = self._cross().adjusted(1, 1, -1, -1)
            over = self._cross().contains(self.mapFromGlobal(QCursor.pos()))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#d92d20") if over else QColor(20, 24, 33, 200))
            p.drawEllipse(c)
            k = c.width() * .2
            p.setPen(QPen(Qt.white, max(1.0, px(13) / 10), Qt.SolidLine, Qt.RoundCap))
            p.drawLine(c.center() + QPointF(-k, -k), c.center() + QPointF(k, k))
            p.drawLine(c.center() + QPointF(-k, k), c.center() + QPointF(k, -k))


class RecentImages(QWidget):
    """이미지 효과에서 전에 쓴 이미지들(지금 쓰는 것은 뺀다)."""
    picked = Signal(str)
    removed = Signal(str)

    def __init__(self):
        super().__init__()
        self._lay = QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(px(5))
        self._lay.addWidget(label("최근", "note"))
        self._paths, self.thumbs = None, []
        self.hide()

    def set_images(self, paths, now):
        paths = [p for p in paths if p != now][:config.RECENT_IMAGES - 1]
        if paths == self._paths:
            return
        self._paths = paths
        for t in self.thumbs:
            self._lay.removeWidget(t)
            t.hide()
            t.deleteLater()
        self.thumbs = [t for t in map(_Recent, paths) if t.usable()]        # 옮기거나 지운 파일은 보이지 않는다
        for t in self.thumbs:
            t.clicked.connect(lambda _=False, p=t.path: self.picked.emit(p))
            t.removed.connect(self.removed)
            self._lay.addWidget(t)
        self.setVisible(bool(self.thumbs))


class EffectBar(QWidget):
    """효과 그림 단추들 + 고른 효과의 주된 값 한 줄(강도 / 색 / 이미지 / 위장 화면). 메인 창과 효과 창이 함께 쓴다."""
    edited = Signal(str, object)

    def __init__(self, parent=None, width=0):
        """width = 아랫줄 이름 칸 너비(FormLabel)."""
        super().__init__(parent)
        self._v, self._recent = {}, []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        row = QHBoxLayout()
        row.setSpacing(px(6))
        self.tiles = {}
        for key, text in MODES:
            t = EffectTile(key, MODE_SHORT.get(key, text), MODE_DESC.get(key, ""))
            t.clicked.connect(lambda _=False, k=key: self._emit("cover_mode", k))
            row.addWidget(t, 1)
            self.tiles[key] = t
        lay.addLayout(row)
        self.strength = SliderRow("강도", 0, 100, width)
        self.strength.moved.connect(lambda v: self._emit("strength", v))
        lay.addWidget(self.strength)
        self.btn_color = button("", on_click=self._pick_color, tip="색 바꾸기")
        self.btn_image = button("선택…", on_click=self._pick_image)
        self.btn_decoy = button("선택…", on_click=self._pick_decoy)
        self.lbl_image = ElidedLabel()
        self.lbl_decoy = ElidedLabel()
        self.c_box = form_line("색", width, self.btn_color, stretch=True)
        self.recent = RecentImages()
        self.recent.picked.connect(lambda path: self._emit("image", path))
        self.now_box, self.now_image = QHBoxLayout(), None      # 지금 쓰는 이미지
        now = QWidget()
        now.setLayout(self.now_box)
        self.now_box.setContentsMargins(0, 0, 0, 0)
        now.hide()
        self.i_box = form_line("이미지", width, self.lbl_image, self.recent, self.btn_image)
        self.i_box.layout().insertWidget(1, now)
        self.d_box = form_line("위장 화면", width, self.lbl_decoy, self.btn_decoy)
        self.hide_bar = QCheckBox("작업 표시줄과 Alt+Tab에서도 숨기기")
        self.hide_bar.toggled.connect(lambda v: self._emit("hide_bar", bool(v)))
        for w in (self.c_box, self.i_box, self.d_box, self.hide_bar):
            lay.addWidget(w)
        for w in (self.strength, self.c_box, self.i_box, self.d_box, self.hide_bar):       # 어느 효과를 골라도 높이가 같게
            w.setMinimumHeight(px(32))

    def set_values(self, v):
        """설정에 맞춘다(신호 없이)."""
        self._v = v = dict(v)
        mode = v.get("cover_mode")
        for k, t in self.tiles.items():
            t.set_params(v)
            if t.isChecked() != (k == mode):
                set_quietly(t, t.setChecked, k == mode)
                t.update()
        self.strength.set_value(v.get("strength") or 0)
        self.strength.setVisible(mode in ("blur", "mosaic", "near"))
        self.c_box.setVisible(mode == "solid")
        self.i_box.setVisible(mode == "image")
        self.d_box.setVisible(mode == "decoy")
        self.hide_bar.setVisible(mode == "hide")
        set_checked(self.hide_bar, v.get("hide_bar") is not False)
        paint_swatch(self.btn_color, v.get("color") or "#505a64", "바꾸기")
        path = v.get("image") or ""
        self.lbl_image.setFullText(os.path.basename(path) if path else "선택 안 함")
        self._show_recent()
        if mode == "decoy":
            self.lbl_decoy.setFullText(decoy_summary(v))

    def set_recent(self, paths):
        """전에 쓴 이미지들(지금 쓰는 것이 들어 있어도 된다)."""
        self._recent = paths
        self._show_recent()

    def _show_recent(self):
        if self._v.get("cover_mode") != "image":        # 큰 그림은 읽는 데 오래 걸려서 보일 때만
            return
        path, old = self._v.get("image") or "", self.now_image
        self.recent.set_images(self._recent, path)
        if path != (old.path if old else ""):
            if old:
                self.now_box.removeWidget(old)
                old.hide()
                old.deleteLater()
            self.now_image = _Recent(path, True) if path else None
            if path:
                self.now_image.removed.connect(self._drop_image)
                self.now_box.addWidget(self.now_image)
            self.now_box.parentWidget().setVisible(bool(path))

    def _drop_image(self, path):
        """지금 쓰는 이미지를 지운다. 최근 목록에서도 빠진다."""
        self._emit("image", "")
        self.recent.removed.emit(path)

    def set_compact(self, on):
        for t in self.tiles.values():
            t.set_compact(on)

    def _emit(self, key, value):
        self.set_values(dict(self._v, **{key: value}))
        self.edited.emit(key, value)
        if (key, value) == ("cover_mode", "decoy") and not (self._v.get("decoy_image") or self._v.get("decoy_exe")):
            self._emit("decoy_image", decoys.DEFAULT)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self._v.get("color") or "#505a64"), self.window(), "색 선택")
        if c.isValid():
            self._emit("color", c.name())

    def _pick_image(self):
        cur = self._v.get("image") or ""
        path, _ = QFileDialog.getOpenFileName(self.window(), "이미지 선택", os.path.dirname(cur), IMG_FILTER)
        if path:
            self._emit("image", os.path.normpath(path))

    def _pick_decoy(self):
        dlg = DecoyPickerDialog(self._v, self.window())
        dlg.changed.connect(self._emit)
        run(dlg)


TITLE_MODES = (("off", "그대로"), ("clear", "지우기"), ("custom", "바꾸기"))


def title_choice(modes):
    """'작업 표시줄 제목'을 고르는 칸과, '바꾸기'일 때 쓸 제목을 적는 칸."""
    box, edit = QComboBox(), QLineEdit()
    for key, text in modes:
        box.addItem(text, key)
    box.setAccessibleName("작업 표시줄 제목")
    edit.setPlaceholderText("바꿀 제목")
    edit.setAccessibleName("바꿀 제목")
    edit.setMaxLength(100)
    edit.setMinimumWidth(px(110))
    return box, edit


class FontBox(QFontComboBox):
    """글꼴 고르기. 한글 글꼴만 추리는 데 1초 가까이 걸려서, 목록을 처음 볼 때 추린다."""

    def __init__(self):
        super().__init__()
        self.setEditable(False)
        self._all = True

    def _korean_only(self):
        if self._all:
            self._all = False
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                self.setWritingSystem(QFontDatabase.Korean)
            finally:
                QApplication.restoreOverrideCursor()

    def showPopup(self):
        self._korean_only()
        super().showPopup()

    def keyPressEvent(self, ev):
        self._korean_only()
        super().keyPressEvent(ev)


# ------------------------------------------------------------------ 효과 편집기
class StyleEditor(QWidget):
    """가림 효과 한 벌(효과·강도·색·이미지·글·흑백…). 사용자가 바꾸면 edited(key, value)."""
    edited = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = {"cover_mode": "blur", "strength": 40, "gray": False, "color": "#505a64",
                   "opacity": 100, "image": "", "image_fit": "cover", "cover_text": "",
                   "text_font": "", "text_size": 0, "text_color": "#ffffff", "text_shadow": True,
                   "text_underline": False, "text_align": "center", "decoy_exe": "", "dim": 0, "two_tone": False,
                   "decoy_title": "", "decoy_image": "", "decoy_name": "", "hide_bar": True}
        cw = 66                                            # 이름 칸 너비(FormLabel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        self.bar = EffectBar(width=cw)
        self.bar.edited.connect(self._emit)
        lay.addWidget(self.bar)

        self.fit = QComboBox()
        for key, text in FITS:
            self.fit.addItem(text, key)
        self.fit.setAccessibleName("이미지 맞춤")
        self.fit.activated.connect(lambda i: self._emit("image_fit", self.fit.itemData(i)))
        self.keep = QCheckBox("최근 이미지 기억하기")
        self.keep.toggled.connect(lambda v: self.edited.emit("keep_images", bool(v)))
        self.fit_box = form_line("맞춤", cw, self.fit, self.keep, stretch=True)
        self.dim = SliderRow("밝기", 10, 100, cw)          # 저장값 dim = 100 - 밝기
        self.dim.moved.connect(lambda v: self._emit("dim", 100 - v))
        self.opacity = SliderRow("투명도", 0, 95, cw, "높이면 가린 내용이 비쳐 보여요.")    # 저장값 opacity = 100 - 투명도
        self.opacity.moved.connect(lambda v: self._emit("opacity", 100 - v))

        # 글(단색·이미지)
        self.text = ClearEdit()
        self.text.setPlaceholderText("화면에 표시할 문구")
        self.text.textEdited.connect(lambda t: self._emit("cover_text", t))
        self.t_box = form_line("문구", cw, self.text)
        self.font_cb = FontBox()
        self.font_cb.setAccessibleName("글꼴")
        self.font_cb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.font_cb.setMinimumContentsLength(8)
        self.font_cb.activated.connect(self._font_activated)
        self.size_sp = QSpinBox()
        self.size_sp.setRange(0, 200)
        self.size_sp.setSpecialValueText("자동 크기")
        self.size_sp.setSuffix(" px")
        self.size_sp.setAccessibleName("글자 크기")
        self.size_sp.setMaximumWidth(px(118))               # Qt 가 붙이는 22px 는 비율을 따르지 않아 글꼴 칸이 좁아진다
        self.size_sp.valueChanged.connect(lambda n: self._emit("text_size", int(n)))
        self.btn_tcolor = button("", on_click=self._pick_text_color)
        self.tf_box = form_line("", cw, self.font_cb, self.size_sp, self.btn_tcolor)
        self.cb_shadow = QCheckBox("그림자")
        self.cb_shadow.toggled.connect(lambda v: self._emit("text_shadow", bool(v)))
        self.cb_under = QCheckBox("밑줄")
        self.cb_under.toggled.connect(lambda v: self._emit("text_underline", bool(v)))
        self.align_cb = QComboBox()
        for key, txt in (("left", "왼쪽 맞춤"), ("center", "가운데 맞춤"), ("right", "오른쪽 맞춤")):
            self.align_cb.addItem(txt, key)
        self.align_cb.setAccessibleName("문구 맞춤")
        self.align_cb.activated.connect(lambda _i: self._emit("text_align", self.align_cb.currentData()))
        self.tx_box = form_line("", cw, self.align_cb, self.cb_shadow, self.cb_under, stretch=True)

        # 흑백 · 회색 톤
        self.gray = QCheckBox("흑백")
        self.gray.toggled.connect(lambda v: self._emit("gray", bool(v)))
        self.two_tone = QCheckBox("저대비")
        self.two_tone.setToolTip("비슷한 밝기의 어두운 회색으로만 보여요")
        self.two_tone.toggled.connect(lambda v: self._emit("two_tone", bool(v)))
        self.g_box = form_line("색상", cw, self.gray, self.two_tone, stretch=True)
        for w in (self.fit_box, self.dim, self.t_box, self.tf_box, self.tx_box, self.g_box, self.opacity):
            lay.addWidget(w)
        self.desc = label("", "note", wrap=True)
        lay.addWidget(self.desc)
        lay.addStretch(1)       # 남는 높이는 맨 아래로(항목 사이가 벌어지지 않게)
        self.set_values(self._v)

    # ---- 바깥에서 값 넣기(신호 없이)
    def set_values(self, d):
        for k in STYLE_KEYS:
            if k in d:
                self._v[k] = d[k] if d[k] is not None or k not in STYLE_DEFAULT_EMPTY else ""
        v = self._v
        self.bar.set_values(v)
        self.opacity.set_value(max(0, min(95, 100 - int(v["opacity"]))))
        self.dim.set_value(100 - int(v["dim"]))
        for cb, on in ((self.gray, v["gray"]), (self.two_tone, v["two_tone"]),
                       (self.cb_shadow, v.get("text_shadow", True) is not False),
                       (self.cb_under, v.get("text_underline"))):
            set_checked(cb, on)
        for cb, i in ((self.fit, self.fit.findData(v["image_fit"])),
                      (self.font_cb, self.font_cb.findText(self._font_shown())),
                      (self.align_cb, self.align_cb.findData(v.get("text_align") or "center"))):
            if i >= 0 and cb.currentIndex() != i:
                set_quietly(cb, cb.setCurrentIndex, i)
        if self.size_sp.value() != self._text_size():
            set_quietly(self.size_sp, self.size_sp.setValue, self._text_size())
        if self.text.text() != v["cover_text"]:
            set_quietly(self.text, self.text.setText, v["cover_text"])
        self._refresh_view()

    def values(self):
        return dict(self._v)

    def _text_size(self):
        try:
            return max(0, min(200, int(self._v.get("text_size") or 0)))
        except (TypeError, ValueError):
            return 0

    def _font_shown(self):
        return self._v.get("text_font") or "맑은 고딕"

    def _refresh_view(self):
        """고른 효과에 쓰이는 것만 보인다."""
        v = self._v
        mode = v["cover_mode"]
        typed = bool((v.get("cover_text") or "").strip())
        shown = self._rows(mode, typed)
        for w in (self.fit_box, self.dim, self.t_box, self.tf_box, self.tx_box, self.g_box, self.opacity, self.desc):
            w.setVisible(w in shown)
        self.two_tone.setVisible(mode in ("blur", "mosaic", "near"))
        self.desc.setText(MODE_DESC.get(mode, ""))
        paint_swatch(self.btn_tcolor, v.get("text_color") or "#ffffff", "글자 색")

    def _rows(self, mode, typed=True):
        """효과 그림 아래에 보일 줄들. typed = 화면에 표시할 문구를 적었는가."""
        plain = mode in ("solid", "image")
        return [w for w, on in ((self.fit_box, mode == "image"), (self.dim, mode == "near"), (self.t_box, plain),
                                (self.tf_box, plain and typed), (self.tx_box, plain and typed), (self.g_box, not plain and mode != "hide"),
                                (self.opacity, mode != "hide"), (self.desc, mode in MODE_DESC)) if on]

    def tallest(self, typed=None):
        """어느 효과를 골라도 들어가는 높이. 이만큼 잡아 두면 고를 때마다 아래쪽이 오르내리지 않는다. typed = 표시할 문구의 모양을 고르는
        줄까지. 정하지 않으면 문구를 적어 두었을 때만 친다(적지 않는 사람에게는 빈자리로만 보인다)."""
        typed = bool(self._v.get("cover_text")) if typed is None else typed
        gap = self.layout().spacing()
        self.bar.layout().activate()
        return self.bar.sizeHint().height() + max(sum(w.sizeHint().height() + gap for w in self._rows(m, typed)) for m, _name in MODES)

    # ---- 사용자가 바꿈
    def _emit(self, key, value):
        self._v[key] = value
        self.set_values({})
        self.edited.emit(key, value)

    def _font_activated(self, i):
        fam = self.font_cb.itemText(i)
        self._emit("text_font", QFontInfo(QFont(fam)).family() or fam)

    def _pick_text_color(self):
        c = QColorDialog.getColor(QColor(self._v.get("text_color") or "#ffffff"), self.window(), "글자 색")
        if c.isValid():
            self._emit("text_color", c.name())


# ------------------------------------------------------------------ 영역의 크기
def pixel_box(lo, hi, name, on_change=None):
    """픽셀 수를 적는 칸."""
    b = QSpinBox()
    b.setRange(lo, hi)
    b.setKeyboardTracking(False)            # 숫자를 치는 도중의 값은 쓰지 않는다
    b.setFixedWidth(px(92))
    b.setAccessibleName(name)
    if on_change:
        b.valueChanged.connect(lambda _v: on_change())
    b.editingFinished.connect(lambda: b.lineEdit().setModified(False))      # 이제 치는 중이 아니다
    return b


def region_limits(core):
    """영역의 가장 큰 (가로, 세로) = 모니터를 모두 합친 크기. 더 커 봐야 보이는 것은 같고 메모리만 쓴다."""
    rs = [r for _no, r, _prim in core.monitors()]
    if not rs:
        return config.REGION_MAX, config.REGION_MAX
    return tuple(max(r[i] + r[i + 2] for r in rs) - min(r[i] for r in rs) for i in (0, 1))


class RegionDialog(QDialog):
    """크기를 숫자로 정해서 영역을 추가한다. values() = (가로, 세로, 모니터 번호)."""

    def __init__(self, core, parent=None):
        super().__init__(parent)
        self.setWindowTitle("영역 추가")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(12))
        body = Box()
        self.w, self.h = (pixel_box(config.REGION_MIN, most, n) for n, most in zip(("가로", "세로"), region_limits(core)))
        for b, v in zip((self.w, self.h), core.cfg["region_size"]):
            b.setValue(v)
        body.add(Row("크기", self.w, label("×"), self.h, note="가로 × 세로 (픽셀)"))
        self.monitor = QComboBox()
        for no, r, prim in core.monitors():
            self.monitor.addItem("모니터 %d%s  (%d × %d)" % (no, " (주)" if prim else "", r[2], r[3]), no)
        self.monitor.setCurrentIndex(max(0, self.monitor.findData(core.monitor_here(parent))))
        r = body.add(Row("모니터", self.monitor))
        r.setVisible(self.monitor.count() > 1)
        body.setMinimumWidth(px(388))
        lay.addWidget(body)
        lay.setSizeConstraint(QLayout.SetFixedSize)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = button("추가", "primary", on_click=self.accept)
        ok.setDefault(True)
        row.addWidget(ok)
        row.addWidget(button("취소", on_click=self.reject))
        lay.addLayout(row)
        self.w.setFocus()
        self.w.selectAll()

    def values(self):
        for b in (self.w, self.h):
            b.interpretText()
        return self.w.value(), self.h.value(), self.monitor.currentData()


# ------------------------------------------------------------------ 대상 하나의 설정 창 / 기본 효과 창
OWN = (None, True, False)           # 설정대로·켜기·끄기 칸의 차례
IN_USE_NOTE = "이 창을 쓰는 동안 보여요.\n끄면 입력 중에도 가려 둬요."


def sync_mute_row(row, scope):
    """‘공유 화면만’ 가릴 때는 소리를 끄지 않으므로 흐리게."""
    row.setEnabled(scope != "share")
    row.set_note("‘공유 화면만’ 가릴 때는 끄지 않아요." if scope == "share" else MUTE_NOTE)


class StyleDialog(QDialog):
    """바꾸는 동안 바로 미리 보이고, [확인]을 눌러야 확정된다. tid=None 이면 모든 대상에 쓰는 기본 효과."""

    pick_window = Signal(object, object)    # 가릴 창을 다시 고르게 해 달라: (번호, 고른 것을 받을 함수)

    def __init__(self, core, tid=None, parent=None):
        super().__init__(parent)
        self.core, self.tid = core, tid
        self._aim = None                                    # 새로 고른 창 (창, 이름). [확인]을 눌러야 바뀐다
        t = (core.target(tid) or {}) if tid is not None else {}
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._row = t                                       # 바꾸기 전의 모습
        self._ov = dict(t.get("style") or {})               # 이 대상만의 효과(작업 사본)
        self._c_name = eng.strip_exe_suffix(t.get("label") or "")
        self._was = {}                                      # 기본 효과: 여기서 바꾼 값의 {키: (처음 값, 바꾼 값)}
        self._strengths = core.cfg["mode_strength"]         # 취소하면 되돌릴 것
        self._force = False
        self.setWindowTitle("가림 효과" if tid is None else "‘%s’ 설정" % self._c_name)
        lay = self._lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(12))
        self.editor = StyleEditor()
        self.editor.edited.connect(self._edited)
        self.editor.bar.recent.removed.connect(core.forget_image)
        body = Box()
        self.name = self.sw_own = self.size = self.pos = self._sent = self.title_cb = None
        self.rows = {}                                      # {키: 줄}
        if tid is not None:
            if not t.get("special"):
                self.name = QLineEdit(self._c_name)
                self.name.setMaxLength(60)
                self.name.setMinimumWidth(px(230))
                self.name.setCursorPosition(0)
                body.add(Row("이름", self.name))
            self.r_window = None
            if t.get("kind") == "window" and not t.get("special"):
                self.r_window = body.add(Row("가릴 창", button("바꾸기…", tip="이름과 설정은 그대로 두고 가릴 창만 다시 골라요",
                                                            on_click=lambda: self.pick_window.emit(self.tid, self._aimed)), note=" "))
            if self._is_region(t):
                self._late = QTimer(self, singleShot=True, interval=500)        # 보낸 값이 영역에 닿을 때까지
                self._late.timeout.connect(self._sync)
                self.pos = [pixel_box(-30000, 30000, n, lambda i=i: self._rect_edited(i))
                            for i, n in enumerate(("왼쪽에서", "위에서"))]
                self.size = [pixel_box(config.REGION_MIN, max(most, now), n, lambda i=i: self._rect_edited(i))
                             for i, n, most, now in zip((2, 3), ("가로", "세로"), region_limits(core), t["rect"][2:])]
                body.add(Row("크기", self.size[0], label("×"), self.size[1], note="가로 × 세로 (픽셀)"))
                body.add(Row("위치", self.pos[0], label(","), self.pos[1], note="화면 왼쪽 위에서부터 (픽셀)"))
            self.sw_own = Switch(small=True)
            self.sw_own.setChecked(bool(self._ov))
            self.sw_own.toggled.connect(self._own_toggled)
            self.r_own = body.add(Row("개별 설정 쓰기", self.sw_own,
                                      note="켜짐: 메인 화면에서 가림 효과를 바꿔도 이 항목은 바뀌지 않아요.\n꺼짐: 메인 화면에서 정한 가림 효과를 따라가요."))
        self.ed_box = QFrame()
        el = QVBoxLayout(self.ed_box)
        el.setContentsMargins(px(16), px(12), px(16), px(12))
        el.addWidget(self.editor)
        body.add(self.ed_box)
        if tid is not None:
            for key, title, note, put in self._options(t):
                sw = Switch(small=True)
                sw.toggled.connect(lambda on, f=put: f(self.tid, on))
                self.rows[key] = body.add(Row(title, sw, note=note))
            self.choices = {}                               # {키: (고르는 칸, 따르는 설정)}
            if t.get("kind") == "window":
                self._own_choice(body, "in_use", "reveal_when_active", "사용 중에는 보기", IN_USE_NOTE, core.set_in_use)
            if not t.get("special"):
                self._own_choice(body, "spot", "spot_mouse", "마우스 주변만 보기", "", core.set_spot)
            if t.get("kind") == "window":
                self.title_cb, self.title_ed = title_choice([("", "")] + list(TITLE_MODES))
                self.title_cb.activated.connect(self._title_edited)
                self.title_ed.textEdited.connect(self._title_edited)
                body.add(Row("작업 표시줄 제목", self.title_ed, self.title_cb))
                from .iconpick import IconChoice
                self.icon_ch = IconChoice(follow=True)
                self.icon_ch.changed.connect(self._title_edited)
                body.add(Row("작업 표시줄 아이콘", self.icon_ch))
            if t.get("kind") == "window" and not t.get("special"):
                sw = Switch(small=True)
                sw.toggled.connect(lambda on: core.set_boss(self.tid, on))
                self.rows["boss"] = body.add(Row("보스 키로 함께 숨기기", sw, note="보스 키로 창을 숨길 때 이 창도 숨겨요. 꺼 둔 창도 숨겨요."))
        self.general = {}                                   # {설정 키: 스위치 줄}. 기본 효과에만
        if tid is None:
            for key, title, more in (("cover_titlebar", "제목 표시줄도 가리기", {}),
                                     ("cover_mute", "가릴 때 소리도 끄기", {"note": MUTE_NOTE, "help": MUTE_HELP})):
                sw = Switch(small=True)
                sw.toggled.connect(lambda on, k=key: self._option_edited(k, on))
                self.general[key] = body.add(Row(title, sw, **more))
        host = QWidget()
        hl = QVBoxLayout(host)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(body)
        hl.addStretch(1)
        self.sa = QScrollArea()                             # 내용이 화면보다 길면 스크롤
        self.sa.setWidgetResizable(True)
        self.sa.setFrameShape(QFrame.NoFrame)
        self.sa.setWidget(host)
        lay.addWidget(self.sa, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_ok = button("확인", "primary", on_click=self.accept)
        self.btn_cancel = button("취소", on_click=self.reject)
        self.btn_ok.setDefault(True)
        row.addWidget(self.btn_ok)
        row.addWidget(self.btn_cancel)
        lay.addLayout(row)
        if tid is not None and t.get("kind") != "window":
            tile = self.editor.bar.tiles["hide"]
            tile.setEnabled(False)
            tile.setToolTip("창에만 쓸 수 있어요")
        self.setMinimumWidth(px(480))
        core.changed.connect(self._sync)
        self._sync()
        QTimer.singleShot(0, self._fit_size)

    # ---- 대상 하나
    def _options(self, t):
        """(키, 이름, 설명, 바꾸는 함수)"""
        if t.get("special") or t.get("full_monitor"):
            return ()
        return (("locked", "가려도 클릭 가능", CLICK_NOTE, self.core.set_lock),)

    def _own_choice(self, body, key, setting, title, note, put):
        """설정을 따르거나 이 항목만 켜고 끄는 줄."""
        cb = QComboBox()
        cb.addItems(["", "켜기", "끄기"])
        cb.setAccessibleName(title)
        cb.activated.connect(lambda i: put(self.tid, OWN[i]))
        self.choices[key] = cb, setting
        self.rows[key] = body.add(Row(title, cb, note=note))

    @staticmethod
    def _is_region(t):
        return t.get("kind") == "panel" and not t.get("full_monitor") and not t.get("special")

    def _rect_edited(self, i):
        """i 번째 칸만 바꾼다. 나머지는 영역이 지금 있는 그대로(칸에 적힌 뒤로 끌어서 옮겼을 수 있다)."""
        now = self._sent if self._late.isActive() else (self.core.target(self.tid) or self._row)["rect"]
        self._sent = list(now)
        self._sent[i] = (self.pos + self.size)[i].value()
        self._late.start()
        self.core.set_rect(self.tid, self._sent)

    def _aimed(self, h, name):
        """가릴 창을 새로 골랐다."""
        try:
            self._aim = (h, name) if h != self.tid else None
            self._sync()
        except RuntimeError:            # 고르는 사이에 이 창을 닫았다
            pass

    def _window_note(self, t):
        name = eng.strip_exe_suffix((self._aim[1] if self._aim else self.core.engine.title_of(t["id"]) if not t.get("closed") else "") or "")
        name = name if len(name) <= 36 else name[:35] + "…"
        return "[확인]을 누르면 ‘%s’ 창으로 바꿔요" % name if self._aim else name or (
            "닫혀 있어요. 다시 열어도 찾지 못하면 직접 골라 주세요" if t.get("closed") else "(제목 없음)")

    def _title_edited(self, *_):
        mode = self.title_cb.currentData()
        self.title_ed.setEnabled(mode == "custom")
        self.core.set_own_title(self.tid, mode, self.title_ed.text(), self.icon_ch.value)

    def _working_style(self):
        return dict(self._ov) or None

    def _new_name(self):
        return self.name.text().strip() or self._c_name if self.name else self._c_name

    def _before(self):
        """여기서 바꾼 것들의 바꾸기 전 값(이름은 [확인]을 눌러야 바뀐다)."""
        now = self.core.target(self.tid) or self._row
        same = lambda a, b: a == b or a in (None, {}) and b in (None, {})        # noqa: E731
        out = {k: self._row.get(k) for k in ("style", "locked", "in_use", "spot", "boss", "own_title") if not same(now.get(k), self._row.get(k))}
        was = list(self._row.get("rect") or ())
        if self.size and (list(now["rect"]) != was or self._sent not in (None, was)):       # 방금 보낸 것은 아직 안 바뀌었을 수 있다
            out["rect"] = self._row["rect"]
        return out

    def accept(self):
        """확인: 확정하고, 되돌리기(Ctrl+Z) 기록을 남긴다."""
        if self.tid is not None and self._row:
            for b in (self.size or []) + (self.pos or []):
                b.interpretText()           # 숫자를 치고 바로 [확인]을 눌러도
            name, old = self._new_name(), self._before()
            if name != self._c_name:
                self.core.engine.post("rename", self.tid, name)
                old.update(label=self._row.get("label"), named=self._row.get("named"))
            if old:
                self.core.push_edit_undo(self._row, old, name)
            if self._aim:
                self.core.aim(self.tid, self._aim[0], name)
        self._force = True
        super().accept()

    def reject(self):
        """취소·X·Esc: 미리 보인 것을 원래대로 되돌리고 닫는다."""
        if not self._force:
            if self.tid is None:
                back = {k: old for k, (old, new) in self._was.items() if self.core.cfg.get(k) == new}   # 그 사이 다른 곳에서 바꾼 것은 그대로
                for k in self.general:
                    if k in back:
                        self.core.set_option(k, back.pop(k))
                if back:
                    self.core.set_values(dict(back, mode_strength=self._strengths))
            elif self._before():
                self.core.put_back(self.tid, self._before())
        self._force = True
        super().reject()

    # ---- 크기
    def _fit_size(self):
        """창 높이를 가장 긴 내용에 맞추되 화면 작업 영역 안에서만. 넘치면 스크롤."""
        try:
            scr = (self.screen() if self.isVisible() else None) or QApplication.primaryScreen()
            av = scr.availableGeometry()
            w = min(max(self.width() if self.isVisible() else 0, self.minimumWidth()), av.width())
            host = self.sa.widget()
            self.editor.setMinimumHeight(self.editor.tallest())
            for x in (self.ed_box, self.ed_box.parentWidget(), host):       # 안쪽에서 바뀐 높이가 바깥에 닿게
                x.layout().activate()
            m = self._lay.contentsMargins()
            need = host.layout().totalHeightForWidth(w - m.left() - m.right())
            if need <= 0:
                need = host.sizeHint().height()
            need += self.editor.tallest(True) - self.editor.tallest()       # 문구를 적어도 창 크기가 그대로이게
            rest = m.top() + m.bottom() + self._lay.spacing() + self.btn_ok.sizeHint().height()
            self.resize(w, min(need + rest + 2, int(av.height() * 0.9)))
            fr = self.frameGeometry()
            if self.isVisible() and fr.bottom() > av.bottom():
                self.move(fr.x(), max(av.top(), av.bottom() - fr.height()))
        except RuntimeError:            # 그 사이 창이 닫힘
            pass

    rescaled = _fit_size

    # ---- 값
    def _global(self):
        return {k: self.core.cfg.get(k, "" if k in STYLE_DEFAULT_EMPTY else None) for k in STYLE_KEYS}

    def _sync(self):
        vals, cfg = self._global(), self.core.cfg
        set_checked(self.editor.keep, cfg["keep_images"])
        self.editor.bar.set_recent(cfg["recent_images"])
        if self.tid is None:
            self.editor.set_values(vals)
            for key, r in self.general.items():
                set_checked(r.switch, cfg[key])
            sync_mute_row(self.general["cover_mute"], self.core.scope())
            return
        t = self.core.target(self.tid, self._row.get("uid"))
        if t is None:
            self._force = True
            self.close()
            return
        self.tid = t["id"]              # 창이 닫히거나 다시 열리면 바뀐다
        if self.r_window is not None:
            self.r_window.set_note(self._window_note(t))
        for key, r in self.rows.items():
            if r.switch is not None:
                set_checked(r.switch, t.get(key, key == "boss"))
            if key != "boss" and (t["kind"] == "window" or key == "spot"):      # '공유 화면만'이면 나에게는 늘 그대로라 고를 것이 없다
                r.setVisible(self.core.scope() != "share" and not self.core.hidden(t))
        if self.size:
            for b, v in zip(self.pos + self.size, t["rect"]):
                edit = b.lineEdit()             # 고치는 중인 칸은 둔다
                if b.value() != v and not edit.isModified() and not (b.hasFocus() and self._late.isActive()):
                    whole = edit.hasSelectedText()
                    set_quietly(b, b.setValue, v)
                    if whole:
                        b.selectAll()
        for key, (cb, setting) in self.choices.items():
            cb.setItemText(0, "설정대로 (%s)" % ("켜짐" if cfg[setting] else "꺼짐"))
            i = OWN.index(t.get(key))
            if i != cb.currentIndex():
                set_quietly(cb, cb.setCurrentIndex, i)
        if self.title_cb is not None:
            now = t.get("own_title") or {"mode": "", "text": self.title_ed.text()}
            self.icon_ch.show_value(now.get("icon"), cfg["icon_mask"])
            self.title_cb.setItemText(0, "설정대로 (%s)" % dict(TITLE_MODES)[cfg["title_mask"]])
            i = self.title_cb.findData(now["mode"])
            if i != self.title_cb.currentIndex():
                set_quietly(self.title_cb, self.title_cb.setCurrentIndex, i)
            if self.title_ed.text() != now["text"]:
                set_quietly(self.title_ed, self.title_ed.setText, now["text"])
            self.title_ed.setEnabled(now["mode"] == "custom")
        own = self.sw_own.isChecked()
        if own:
            vals.update(self._ov)
        self.editor.set_values(vals)
        self.ed_box.setEnabled(own)

    def _own_toggled(self, on):
        if on:                          # 지금의 공통 효과를 통째로 받아 둔다: 그 뒤에 공통 효과를 바꿔도 그대로이게
            self._ov = self._global()
            if self._ov["cover_mode"] == "hide" and self._row.get("kind") != "window":
                self._ov["cover_mode"] = "blur"
        else:
            self._ov = {}
        self.core.set_target_style(self.tid, self._working_style())     # 미리보기
        self._sync()

    def _option_edited(self, key, on):
        was = self._was[key][0] if key in self._was else self.core.cfg[key]
        self._was[key] = (was, on)
        self.core.set_option(key, on)

    def _edited(self, key, value):
        if key == "cover_text":         # 창 아래쪽에 남겨 둔 자리를 쓴다
            self.editor.setMinimumHeight(max(self.editor.tallest(), self.editor.minimumHeight()))
        if key == "keep_images":
            self.core.set_option(key, value)
            return
        if self.tid is None:
            was = self._global()
            self.core.set_value(key, value)
            for k, now in self._global().items():           # 효과를 바꾸면 강도도 바뀔 수 있다
                if now != was[k]:
                    self._was[k] = (self._was[k][0] if k in self._was else was[k], now)
            return
        now = dict(self._global(), **self._ov)
        if key == "cover_mode":
            self._ov["strength"] = self.core.strength_of(value, now)
        elif key == "image":
            self.core.remember_image(value, now["image"])
        self._ov[key] = value
        self.core.set_target_style(self.tid, dict(self._ov))            # 미리보기

    def done(self, r):
        try:
            self.core.changed.disconnect(self._sync)
        except (RuntimeError, TypeError):
            pass
        super().done(r)
