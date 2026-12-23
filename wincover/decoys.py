# -*- coding: utf-8 -*-
"""위장 화면: 평범한 사무용 프로그램 창이나 Windows 업데이트 화면을 필요한 크기 그대로 그린다(잘라 붙이지 않는다).

좌표는 96 DPI 단위(u)이고 그릴 때 배율을 곱해 물리 픽셀에 맞춘다. 작업 스레드에서 부르므로
QImage·QPainter·QFont 만 쓴다(QPixmap·QWidget 없음).
"""
import datetime
import math
import re
import sys
import threading
import time
import traceback
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter,
                           QPainterPath, QPen)

KINDS = (("excel", "엑셀"), ("word", "워드"), ("notepad", "메모장"), ("browser", "인터넷"), ("vscode", "코드 편집기"),
         ("update", "Windows 업데이트"))
LABELS = dict(KINDS)
DEFAULT = "excel"
OLD_FILES = {"excel.png": "excel", "word.png": "word", "notepad.png": "notepad", "chrome.png": "browser", "vscode.png": "vscode"}
DEFAULT_NAMES = {"excel": "매출 현황", "word": "업무 추진 보고서", "notepad": "업무 메모",
                 "browser": "스프레드시트 정리 방법", "vscode": "sales_report"}
EXT = {"excel": ".xlsx", "word": ".docx", "notepad": ".txt", "vscode": ".py"}
FAMILIES = {"ui": "Segoe UI", "ko": "Malgun Gothic", "mono": "Consolas", "emoji": "Segoe UI Emoji", "sign": "Segoe UI Symbol",
            "any": "Malgun Gothic"}


def kind_of(value):
    """설정에 적힌 위장 화면이 기본 위장 화면이면 그 이름(KINDS), 그림 파일이면 "". 옛 설정에는 그림 파일의 경로로 적혀 있다."""
    if value in LABELS:
        return value
    path = str(value or "").replace("/", "\\").lower()
    return OLD_FILES.get(path.rsplit("\\", 1)[-1], "") if "\\assets\\decoys\\" in path else ""


_local = threading.local()
_icon_family = []
_where = {}


def _icon_font():
    """기호 글꼴 이름(11 은 Fluent, 10 은 MDL2)."""
    if not _icon_family:
        have = set(QFontDatabase.families())
        want = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
        _icon_family.append(next((f for f in want if f in have), "Segoe UI Symbol"))
    return _icon_family[0]


def _font(fam, px, bold=False, italic=False):
    """(QFont, QFontMetricsF). 스레드마다 따로 담아 둔다."""
    cache = getattr(_local, "fonts", None)
    if cache is None or len(cache) > 300:
        cache = _local.fonts = {}
    key = (fam, px, bold, italic)
    if key not in cache:
        f = QFont(_icon_font() if fam == "icon" else FAMILIES[fam])
        if fam != "any":
            f.setStyleStrategy(QFont.NoFontMerging)
        f.setPixelSize(max(1, px))
        if bold:
            f.setWeight(QFont.DemiBold)
        f.setItalic(italic)
        cache[key] = (f, QFontMetricsF(f))
    return cache[key]


def _parts(fam, t):
    """t 를 [(글꼴, 글)]로 나눈다. 그 글꼴에 없는 글자(Segoe UI 의 한글 등)는 다른 글꼴로 그린다.
    Qt 에게 맡기면(any) 처음 한 번 모든 글꼴을 뒤지느라 1초 가까이 멈춘다."""
    if t.isascii():
        return [(fam, t)]
    out = []
    for c in t:
        f = _where.get((fam, c))
        if f is None:
            f = _where[fam, c] = next((k for k in (fam, "ko", "emoji", "sign") if _font(k, 16)[1].inFontUcs4(ord(c))), "any")
        if out and out[-1][0] == f:
            out[-1][1] += c
        else:
            out.append([f, c])
    return out


def _width(t, fam, px, bold=False, italic=False):
    return sum(_font(f, px, bold, italic)[1].horizontalAdvance(s) for f, s in _parts(fam, t))


def _elide(t, room, fam, px, bold=False, italic=False):
    """room 에 들어가게 뒤를 … 로 줄인다."""
    n = min(len(t) - 1, int(len(t) * room / max(1.0, _width(t, fam, px, bold, italic))) + 3)
    while n > 0 and _width(t[:n] + "…", fam, px, bold, italic) > room:
        n -= 1
    return t[:n] + "…" if n > 0 else ""


class Pen:
    """u 좌표로 그리는 붓."""

    def __init__(self, qp, s):
        self.q, self.s = qp, s

    def px(self, v):
        return int(round(v * self.s))

    def rect(self, x, y, w, h):
        a, b = self.px(x), self.px(y)
        return QRectF(a, b, self.px(x + w) - a, self.px(y + h) - b)

    def fill(self, x, y, w, h, c):
        self.q.fillRect(self.rect(x, y, w, h), QColor(c))

    def hline(self, x, y, w, c, t=1):
        self.q.fillRect(self.px(x), self.px(y), self.px(x + w) - self.px(x), t, QColor(c))

    def vline(self, x, y, h, c, t=1):
        self.q.fillRect(self.px(x), self.px(y), t, self.px(y + h) - self.px(y), QColor(c))

    def box(self, x, y, w, h, fill=None, line=None, r=0, lw=1.0):
        """(둥근) 네모. 테두리는 물리 픽셀에 맞춘다."""
        rc = self.rect(x, y, w, h)
        t = max(1, int(lw * self.s))
        if line:
            rc = rc.adjusted(t / 2, t / 2, -t / 2, -t / 2)
        self.q.setPen(QPen(QColor(line), t) if line else Qt.NoPen)
        self.q.setBrush(QColor(fill) if fill else Qt.NoBrush)
        if r:
            self.q.drawRoundedRect(rc, r * self.s, r * self.s)
        else:
            self.q.drawRect(rc)

    def circle(self, cx, cy, r, fill=None, line=None, lw=1.0):
        self.box(cx - r, cy - r, r * 2, r * 2, fill, line, r, lw)

    def path(self, pts, c, w=1.2, fill=None, close=False):
        p = QPainterPath(QPointF(pts[0][0] * self.s, pts[0][1] * self.s))
        for x, y in pts[1:]:
            p.lineTo(x * self.s, y * self.s)
        if close:
            p.closeSubpath()
        self.q.setPen(QPen(QColor(c), max(1.0, w * self.s), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if c else Qt.NoPen)
        self.q.setBrush(QColor(fill) if fill else Qt.NoBrush)
        self.q.drawPath(p)

    def width(self, t, size=12, fam="ui", bold=False, italic=False):
        return _width(t, fam, self.px(size), bold, italic) / self.s

    def text(self, x, cy, t, size=12, c="#222222", fam="ui", bold=False, w=None, align="l", italic=False):
        """세로 가운데가 cy 인 한 줄. w 를 주면 넘칠 때 … 로 줄이고 그 안에서 정렬한다. 그린 너비를 돌려준다."""
        look = fam, self.px(size), bold, italic
        tw = _width(t, *look)
        if w is not None:
            if w <= 0:
                return 0
            if tw > w * self.s + .5:
                t = _elide(t, w * self.s, *look)
                tw = _width(t, *look)
        left = x * self.s
        if align != "l":
            room = (w * self.s if w is not None else 0) - tw
            left += room / 2 if align == "c" else room
        self.q.setPen(QColor(c))
        x, y = round(left), round(cy * self.s + self.px(size) * .36)
        for part, s in _parts(fam, t):
            f, m = _font(part, *look[1:])
            self.q.setFont(f)
            self.q.drawText(QPointF(x, y), s)
            x += m.horizontalAdvance(s)
        return tw / self.s

    def glyph(self, code, cx, cy, size=16, c="#333333"):
        """기호 글꼴의 글자 하나를 가운데에."""
        f = _font("icon", self.px(size))[0]
        self.q.setFont(f)
        self.q.setPen(QColor(c))
        r = self.px(size) * 2
        self.q.drawText(QRectF(self.px(cx) - r / 2, self.px(cy) - r / 2, r, r), Qt.AlignCenter, chr(code))

    def chevron(self, cx, cy, c="#555555", k=3.0, way="down"):
        pts = {"down": [(-k, -k / 2), (0, k / 2), (k, -k / 2)], "up": [(-k, k / 2), (0, -k / 2), (k, k / 2)],
               "left": [(k / 2, -k), (-k / 2, 0), (k / 2, k)], "right": [(-k / 2, -k), (k / 2, 0), (-k / 2, k)]}[way]
        self.path([(cx + a, cy + b) for a, b in pts], c, 1.0)

    def enter(self, x, cy, size, c):
        """문단 끝 표시(왼쪽으로 꺾인 화살표)."""
        right, low, k = x + size * .66, cy + size * .2, size * .14
        self.path([(right, cy - size * .28), (right, low), (x + size * .2, low)], c, size * .05)
        self.path([(x + size * .06 + k * 1.6, low - k), (x + size * .06, low), (x + size * .06 + k * 1.6, low + k)], None, 0, c, True)

    def icon(self, kind, x, y, size):
        self.q.drawImage(self.px(x), self.px(y), icon(kind, self.px(size)))


def icon(kind, size):
    """제목 줄에 쓰는 작은 프로그램 아이콘."""
    size = max(1, int(size))
    im = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    q = QPainter(im)
    q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    p = Pen(q, size / 32.0)
    if kind in ("excel", "word"):
        light, mid, dark, tile = (("#33c481", "#21a366", "#107c41", "#0f6b37") if kind == "excel"
                                  else ("#41a5ee", "#2b7cd3", "#185abd", "#103f91"))
        p.box(9, 2, 22, 28, light, r=3)
        p.fill(9, 11, 22, 10, mid)
        p.box(9, 20, 22, 10, dark, r=3)
        p.box(1, 8, 17, 17, tile, r=2.5)
        if kind == "excel":
            p.path([(5.5, 12), (13.5, 21)], "#ffffff", 2.6)
            p.path([(13.5, 12), (5.5, 21)], "#ffffff", 2.6)
        else:
            p.path([(4.5, 12.5), (6.8, 20.5), (9.5, 13.5), (12.2, 20.5), (14.5, 12.5)], "#ffffff", 2.2)
    elif kind == "notepad":
        p.box(4, 4, 24, 27, "#4cc2f1", r=3)
        p.box(4, 4, 24, 21, "#8fdcfa", r=3)
        for i in range(4):
            p.fill(9, 11 + i * 4.5, 14, 2, "#17698f")
        for i in range(4):
            p.fill(7.5 + i * 5, 1.5, 2.5, 6, "#3d4750")
    elif kind == "browser":
        p.circle(16, 16, 15, "#1b6fd0")
        for r in (QRectF(9, 1.5, 14, 29), QRectF(2, 8, 28, 16)):
            q.setBrush(Qt.NoBrush)
            q.setPen(QPen(QColor("#bfe0ff"), max(1.0, 1.7 * p.s)))
            q.drawEllipse(QRectF(r.x() * p.s, r.y() * p.s, r.width() * p.s, r.height() * p.s))
        p.path([(2, 16), (30, 16)], "#bfe0ff", 1.7)
    else:
        p.path([(23, 1.5), (30.5, 5), (30.5, 27), (23, 30.5), (8.5, 17), (4, 21), (1.5, 19.5), (1.5, 12.5),
                (4, 11), (8.5, 15)], None, fill="#2aa3ef", close=True)
        p.path([(23, 9.5), (14.5, 16), (23, 22.5)], None, fill="#0b63ad", close=True)
    q.end()
    return im


# ───────────────────────── 창 공통 ─────────────────────────

class Win:
    """그릴 창 하나: 크기(u), 이름, 모드."""

    def __init__(self, p, W, H, name, caption, maximized, dark, now):
        self.p, self.W, self.H, self.name, self.caption = p, W, H, name, caption
        self.max, self.dark, self.now = maximized, dark, now


def _caption_buttons(v, h, c, y=0):
    """최소화·최대화·닫기. 차지한 너비를 돌려준다."""
    p = v.p
    bw = 46 if v.W >= 240 else 36
    for i, code in enumerate((0xE921, 0xE923 if v.max else 0xE922, 0xE8BB)):
        p.glyph(code, v.W - bw * (3 - i) + bw / 2, y + h / 2, 10, c)
    return bw * 3


def _scrollbar(p, x, y, h, frac=.3, pos=0.0, bg="#f1f1f1", thumb="#8a8a8a", w=16, arrows=True):
    """세로 스크롤바."""
    if h < 40:
        return
    p.fill(x, y, w, h, bg)
    a = w if arrows else 2
    if arrows:
        p.path([(x + w / 2 - 4, y + 10), (x + w / 2, y + 5), (x + w / 2 + 4, y + 10)], None, fill=thumb, close=True)
        p.path([(x + w / 2 - 4, y + h - 10), (x + w / 2, y + h - 5), (x + w / 2 + 4, y + h - 10)], None,
               fill=thumb, close=True)
    track = h - 2 * a
    th = max(20, track * frac)
    if th <= track:
        p.box(x + w / 2 - 3, y + a + (track - th) * pos, 6, th, thumb, r=3)


def _wrap(p, t, width, size, fam="ui", bold=False):
    """띄어쓰기에서 줄바꿈(긴 낱말은 글자에서)."""
    def fits(s):
        return _width(s, fam, p.px(size), bold) <= room
    room = width * p.s
    lines, cur = [], ""
    for word in t.split(" "):
        trial = word if not cur else cur + " " + word
        if fits(trial):
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = word
        while len(cur) > 1 and not fits(cur):
            n = len(cur) - 1
            while n > 1 and not fits(cur[:n]):
                n -= 1
            lines.append(cur[:n])
            cur = cur[n:]
    lines.append(cur)
    return lines


# ───────────────────────── 오피스 공통 ─────────────────────────

OFFICE_BG, INK, GREY = "#e6e6e6", "#262626", "#605e5c"
BLUE_ICON = "#2b7cd3"


def _office_title(v, kind, title):
    """제목 줄(48u): 아이콘, 자동 저장, 빠른 실행, 문서 이름, 검색, 계정, 창 단추."""
    p, W = v.p, v.W
    right = W - _caption_buttons(v, 48, "#404040")
    if W >= 560:
        p.circle(right - 22, 24, 12, "#cfcfcf")
        p.glyph(0xE77B, right - 22, 24, 13, "#3b3a39")
        right -= 46
    x = 12
    if W >= 190:
        p.icon(kind, x, 15, 18)
        x += 30
    if W >= 760:
        x += 8 + p.text(x + 4, 24, "자동 저장", 12, INK) + 6
        p.box(x, 16, 38, 17, "#ffffff", "#605e5c", r=8.5)
        p.circle(x + 9.5, 24.5, 5, "#605e5c")
        p.text(x + 19, 24.5, "끔", 11, INK)
        x += 48
    if W >= 600:
        p.glyph(0xE74E, x + 10, 24, 16, "#404040")
        p.glyph(0xE7A7, x + 42, 24, 15, "#404040")
        p.chevron(x + 57, 24, k=2.5)
        p.glyph(0xE7A6, x + 80, 24, 15, "#a19f9d")
        p.path([(x + 102, 21), (x + 110, 21)], "#555555", 1)
        p.chevron(x + 106, 26, k=2.5)
        x += 126
    sw = min(360, W * .34)
    sx = (W - sw) / 2
    full = p.width(title, 12)
    if W >= 900:
        sx = min(max(sx, x + min(full, 260) + 24), right - sw - 12)
    if W >= 760 and sx - x - 16 >= 60:
        p.text(x + 4, 24, title, 12, INK, w=sx - x - 16)
        p.box(sx, 9, sw, 30, "#f5f5f5", "#d1d1d1", r=4)
        p.hline(sx + 3, 38.3, sw - 6, "#b8b8b8")
        p.glyph(0xE721, sx + 18, 24, 14, GREY)
        p.text(sx + 34, 24, "검색", 12.5, GREY, w=sw - 44)
    else:
        if right - x >= 130:
            p.glyph(0xE721, right - 20, 24, 15, "#404040")
            right -= 40
        p.text(x + 2, 24, title, 12, INK, w=right - x - 8)


def _office_tabs(v, y, tabs, accent, word):
    """탭 줄(28u). 좁으면 뒤의 탭부터 빠진다."""
    p, W = v.p, v.W
    rx = W - 10
    buttons = [("공유", 0xE72D, accent, "#ffffff")]
    if word:
        buttons.append(("편집", 0xE70F, "#ffffff", INK))
    buttons.append(("메모", 0xE90A, "#ffffff", INK))
    labels = W >= 640
    if W >= 330:
        for i, (label, code, bg, fg) in enumerate(buttons if labels else buttons[:1]):
            drop = i < len(buttons) - 1 or i == 0 and word
            bw = (p.width(label, 12) + 36 if labels else 34) + (10 if drop and labels else 0)
            rx -= bw
            p.box(rx, y + 2, bw, 23, bg, None if bg == accent else "#8a8886", r=4)
            p.glyph(code, rx + 14, y + 13.5, 12, fg)
            if labels:
                p.text(rx + 26, y + 13.5, label, 12, fg)
                if drop:
                    p.chevron(rx + bw - 9, y + 13.5, fg, 2.5)
            rx -= 6
    x = 8
    for i, t in enumerate(tabs):
        tw = p.width(t, 12.5, bold=i == 1) + 20
        if x + tw > rx - 4:
            break
        p.text(x + 10, y + 13, t, 12.5, INK, bold=i == 1)
        if i == 1:
            p.box(x + 11, y + 23, tw - 22, 3, accent, r=1.5)
        x += tw


def _combo(p, x, cy, w, t):
    p.box(x, cy - 11, w, 22, "#ffffff", "#8a8886", r=3)
    p.text(x + 5, cy, t, 12, INK, w=w - 20)
    p.chevron(x + w - 9, cy, k=2.5)


def _lines(p, cx, cy, kind="left", c="#3b3a39"):
    """정렬 아이콘(가로줄 네 개)."""
    for i, full in enumerate((14, 9, 14, 9)):
        w = 14 if kind == "just" else full
        dx = {"left": -7, "center": -w / 2, "right": 7 - w, "just": -7}[kind]
        p.hline(cx + dx, cy - 6 + i * 4, w, c, max(1, int(p.s)))


def _ga(p, cx, cy, size=13, c=INK, bold=False, italic=False):
    p.text(cx - 10, cy, "가", size, c, "ko", bold, 20, "c", italic)


def _paste(p, cx, y, dim=False):
    p.box(cx - 13, y + 11, 21, 25, "#f6f6f6", "#c9822b" if not dim else "#bbbbbb", r=2, lw=1.6)
    p.box(cx - 8, y + 8, 11, 6, "#8a8886", r=2)
    p.box(cx - 3, y + 19, 16, 21, "#ffffff", "#555555", r=1)


def _clipboard(p, x, y):
    _paste(p, x + 28, y)
    p.text(x + 2, y + 52, "붙여넣기", 12, INK, w=52, align="c")
    p.chevron(x + 28, y + 66)
    cx = x + 68
    p.path([(cx - 4, y + 8), (cx + 3, y + 19)], BLUE_ICON, 1.2)
    p.path([(cx + 4, y + 8), (cx - 3, y + 19)], BLUE_ICON, 1.2)
    p.circle(cx - 4, y + 21, 2.3, line=BLUE_ICON)
    p.circle(cx + 4, y + 21, 2.3, line=BLUE_ICON)
    p.glyph(0xE8C8, cx - 1, y + 40, 15, "#3b3a39")
    p.chevron(x + 84, y + 40, k=2.5)
    p.path([(cx - 7, y + 68), (cx - 1, y + 62), (cx + 4, y + 67), (cx - 2, y + 73)], "#c9822b", 1.2, "#f7c873", True)
    p.path([(cx + 2, y + 64), (cx + 7, y + 59)], "#3b3a39", 2.2)


def _big(label, draw_icon, arrow=True, color=INK, two=None):
    """큰 단추 하나짜리 묶음의 그리기 함수."""
    def f(p, x, y, w):
        draw_icon(p, x + w / 2, y)
        p.text(x, y + 48, label, 12, color, w=w, align="c")
        if two:
            p.text(x, y + 63, two, 12, color, w=w, align="c")
        elif arrow:
            p.chevron(x + w / 2, y + 63, color)
    return f


def _mag(p, cx, y):
    p.circle(cx + 3, y + 18, 9, line="#3b3a39", lw=1.4)
    p.path([(cx - 3.5, y + 25), (cx - 11, y + 33)], "#3b3a39", 1.4)


def _addins(p, cx, y):
    for dx, dy in ((-11, 10), (2, 10), (-11, 23), (2, 23)):
        p.box(cx + dx, y + dy, 10, 10, line="#d83b01", lw=1.4)


def _sense(p, cx, y):
    p.box(cx - 11, y + 11, 18, 25, "#e8e8e8", "#b3b0ad", r=1)
    p.path([(cx - 3, y + 28), (cx + 9, y + 12), (cx + 13, y + 15), (cx + 1, y + 31)], "#a19f9d", 1, "#d2d0ce", True)


def _styles_icon(p, cx, y):
    p.text(cx - 14, y + 22, "가", 24, INK, "ko")
    p.path([(cx + 2, y + 30), (cx + 14, y + 16)], BLUE_ICON, 3.5)


def _mic(p, cx, y):
    p.box(cx - 5, y + 8, 10, 20, "#69afe5", "#185abd", r=5)
    p.path([(cx - 9, y + 22), (cx - 7, y + 29), (cx, y + 32), (cx + 7, y + 29), (cx + 9, y + 22)], "#3b3a39", 1.3)
    p.path([(cx, y + 32), (cx, y + 38)], "#3b3a39", 1.3)


def _editor(p, cx, y):
    p.path([(cx - 8, y + 30), (cx + 8, y + 9), (cx + 13, y + 13), (cx - 3, y + 33), (cx - 10, y + 36)], None,
           fill="#2b7cd3", close=True)
    for i in range(3):
        p.fill(cx + 1 + i, y + 25 + i * 5, 12 - i * 2, 2.5, "#185abd")


def _ribbon(v, y, groups, gallery=None):
    """리본(97u). 좁으면 오른쪽 묶음부터 단추 하나로 접고, 그래도 넘치면 빼고 화살표를 둔다.

    groups = [(이름, 너비, 그리기(p,x,y,w), 접었을 때 아이콘)], 아이콘이 None 이면 원래 단추 하나짜리.
    gallery = (자리 번호, 그리기) 남는 폭을 채우는 스타일 모음.
    """
    p, W = v.p, v.W
    p.box(8, y + 1.5, W - 16, 96, "#d2d2d2", r=8)
    p.box(8, y, W - 16, 96, "#ffffff", r=8)
    room = W - 16 - 26
    folded = [False] * len(groups)
    small = [max(48, p.width(g[0], 12) + 14) for g in groups]
    widths = [g[1] for g in groups]
    for i in range(len(groups) - 1, -1, -1):
        if sum(widths) <= room:
            break
        if groups[i][3] is not None:
            folded[i], widths[i] = True, small[i]
    n = len(groups)
    scroll = sum(widths) > room
    while n and sum(widths[:n]) > room - 4:
        n -= 1
    extra = room - sum(widths[:n])
    x = 10
    for i, (label, _, fn, ic) in enumerate(groups[:n]):
        w = widths[i]
        if gallery and i == gallery[0] and not folded[i] and extra >= 130:
            w = gallery[1](p, x, y, min(extra + w, 620))
            p.text(x, y + 85, label, 11.5, GREY, w=w, align="c")
        elif folded[i]:
            ic(p, x + w / 2, y)
            p.text(x, y + 52, label, 12, INK, w=w, align="c")
            p.chevron(x + w / 2, y + 68)
        else:
            fn(p, x, y, w)
            p.text(x, y + 85, label, 11.5, GREY, w=w, align="c")
        x += w
        p.vline(x, y + 6, 85, "#e1dfdd")
    if scroll:
        p.box(W - 28, y + 3, 17, 90, "#ffffff", "#d2d0ce", r=4)
        p.chevron(W - 19.5, y + 48, k=3.5, way="right")
    else:
        p.chevron(W - 21, y + 84, k=4)


def _status_right(v, y, views, active):
    """상태 표시줄 오른쪽: 보기 단추와 확대 막대. 남은 오른쪽 끝을 돌려준다."""
    p, W = v.p, v.W
    cy = y + 11
    if W < 330:
        return W - 8
    x = W - 46
    p.text(x, cy, "100%", 11.5, INK)
    if W >= 560:
        p.text(x - 16, cy, "+", 14, INK)
        p.hline(x - 122, cy, 100, "#8a8886", max(1, int(p.s)))
        p.fill(x - 74, cy - 6, 4, 12, "#605e5c")
        p.fill(x - 72, cy - 3, 1, 6, "#605e5c")
        p.hline(x - 138, cy, 9, "#404040", max(1, int(p.s)))
        x -= 146
    if W >= 480:
        for i in range(len(views) - 1, -1, -1):
            x -= 32
            if i == active:
                p.fill(x, y, 30, 22, "#d2d0ce")
            views[i](p, x + 15, cy)
    return x


def _view_grid(p, cx, cy):
    p.box(cx - 7, cy - 6, 14, 12, line="#404040")
    p.vline(cx - 2, cy - 6, 12, "#404040")
    p.vline(cx + 3, cy - 6, 12, "#404040")
    p.hline(cx - 7, cy - 2, 14, "#404040")
    p.hline(cx - 7, cy + 2, 14, "#404040")


def _view_page(p, cx, cy):
    p.box(cx - 6, cy - 7, 12, 14, line="#404040")
    for d in (-3, 0, 3):
        p.hline(cx - 3, cy + d, 6, "#404040")


def _view_break(p, cx, cy):
    p.box(cx - 7, cy - 6, 14, 12, line="#404040")
    p.hline(cx - 7, cy + 1, 8, "#404040")
    p.vline(cx + 1, cy - 6, 12, "#404040")


def _view_read(p, cx, cy):
    p.path([(cx, cy - 4), (cx - 7, cy - 6), (cx - 7, cy + 5), (cx, cy + 6), (cx + 7, cy + 5), (cx + 7, cy - 6),
            (cx, cy - 4), (cx, cy + 6)], "#404040", 1)


def _accessibility(p, x, cy):
    p.circle(x + 6, cy - 5, 2, line="#404040")
    p.path([(x + 1, cy - 1), (x + 11, cy - 1)], "#404040", 1.1)
    p.path([(x + 3, cy + 7), (x + 6, cy + 2), (x + 9, cy + 7)], "#404040", 1.1)
    p.path([(x + 6, cy - 1), (x + 6, cy + 2)], "#404040", 1.1)


# ───────────────────────── 엑셀 ─────────────────────────

ITEMS = (("복사용지 A4", "80g 2500매", 24500), ("토너 카트리지", "흑백 표준", 68000), ("무선 마우스", "저소음", 18900),
         ("유선 키보드", "107키", 23500), ("모니터 받침대", "2단", 31000), ("USB 메모리", "64GB", 9800),
         ("결재판", "A4 인조가죽", 4200), ("클리어 파일", "20매입", 3500), ("볼펜 흑색", "12자루", 6000),
         ("형광펜 세트", "5색", 4800), ("접착 메모지", "76×76", 5400), ("스테이플러", "33호", 7300),
         ("문서 세단기", "8매", 145000), ("화이트보드", "900×600", 42000), ("보드 마커", "흑·적·청", 3900),
         ("탁상 달력", "2027년", 5500), ("라벨 용지", "24칸 100매", 12800), ("멀티탭", "6구 3m", 16500),
         ("랜 케이블", "CAT6 3m", 4100), ("웹캠", "FHD", 39000), ("헤드셋", "유선", 27500),
         ("문서 보관 상자", "대", 6700), ("제본 표지", "100매", 11200), ("코팅 필름", "A4 100매", 13900),
         ("건전지 AA", "20개입", 9100), ("손 세정제", "500ml", 4600), ("종이컵", "1000개", 17800),
         ("생수", "500ml 40병", 13200), ("커피 믹스", "180개입", 26900), ("물티슈", "100매 10팩", 12400),
         ("A3 복사용지", "80g 1250매", 27800), ("서류 봉투", "100매", 8900), ("집게", "중 48개", 3200),
         ("가위", "사무용", 2900), ("풀", "35g 10개", 7600), ("테이프", "18mm 10개", 5100))


def _excel_sheet(v, x0, y0, x1, y1):
    """머리글·눈금·표를 그리고 (선택 칸 이름, 수식)을 돌려준다."""
    p = v.p
    heading = f"{v.now.tm_year}년 {v.now.tm_mon}월 사무용품 구매 현황"
    HW, HH, RH = 30, 21, 21
    widths = [20, 132, 96, 56, 76, 100, 86, 108]
    xs = [x0 + HW]
    while xs[-1] < x1:
        i = len(xs) - 1
        xs.append(xs[-1] + (widths[i] if i < len(widths) else 72))
    top = y0 + HH
    nrows = max(0, int((y1 - top) / RH) + 1)
    n = min(len(ITEMS), max(6, nrows - 8))
    first, total_row = 5, 5 + n                  # 엑셀 행 번호
    rows = []
    for i, (item, spec, price) in enumerate(ITEMS[:n]):
        qty = 3 + (i * 7 + 5) % 23
        supply = qty * price
        rows.append((item, spec, qty, price, supply, supply // 10, supply + supply // 10))
    sums = {col: sum(r[k] for r in rows) for col, k in ((3, 2), (5, 4), (6, 5), (7, 6))}

    def full(col):
        return col + 1 < len(xs) and xs[col + 1] <= x1

    def shown(row):
        return top + row * RH <= y1

    sel_col, sel_row = next(((c, total_row) for c in (5, 3) if full(c) and shown(total_row)), (1, 2))
    p.fill(x0, y0, x1 - x0, y1 - y0, "#ffffff")
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, x1 - x0, y1 - y0))
    for k in range(1, len(xs)):
        p.vline(xs[k], top, y1 - top, "#dcdcdc")
    for r in range(1, nrows + 1):
        p.hline(x0 + HW, top + r * RH, x1 - x0 - HW, "#dcdcdc")

    def cell(col, row, t, align="l", bold=False, size=12.5, c="#111111"):
        if col + 1 >= len(xs):
            return
        cx, cw = xs[col], xs[col + 1] - xs[col]
        p.text(cx + 4, top + (row - .5) * RH, t, size, c, "ko", bold, cw - 7 if align != "free" else None,
               "l" if align == "free" else align)

    def span(a, b):
        b = min(b, len(xs) - 1)
        return (xs[a], xs[b] - xs[a]) if a < b else (0, 0)

    tx, tw = span(1, 8)
    if tw:
        p.fill(tx + 1 / p.s, top + RH + 1 / p.s, tw - 2 / p.s, RH - 1 / p.s, "#ffffff")
        cell(1, 2, heading, "free", True, 15)
        p.fill(tx, top + 3 * RH, tw, RH, "#dbe9d5")
        p.fill(tx, top + (total_row - 1) * RH, tw, RH, "#f2f2f2")
        cell(7, 3, "(단위: 원)", "r", size=11, c="#555555")
        for k, t in enumerate(("품목", "규격", "수량", "단가", "공급가액", "부가세", "합계")):
            cell(k + 1, 4, t, "c", True)
        for i, (item, spec, qty, price, supply, vat, total) in enumerate(rows):
            r = first + i
            cell(1, r, item)
            cell(2, r, spec)
            for col, val in ((3, qty), (4, price), (5, supply), (6, vat), (7, total)):
                cell(col, r, f"{val:,}", "r")
        cell(1, total_row, "합계", "c", True)
        for col, val in sums.items():
            cell(col, total_row, f"{val:,}", "r", True)
        for r in range(3, total_row + 1):
            p.hline(tx, top + r * RH, tw, "#7f7f7f")
        for k in range(1, 9):
            if k < len(xs):
                p.vline(xs[k], top + 3 * RH, (total_row - 3) * RH, "#7f7f7f")
        p.hline(tx, top + (total_row - 1) * RH - 1.5, tw, "#7f7f7f")
    # 선택 칸
    if sel_col + 1 < len(xs):
        sx, sw = xs[sel_col], xs[sel_col + 1] - xs[sel_col]
        sy = top + (sel_row - 1) * RH
        p.box(sx - .5, sy - .5, sw + 1.5, RH + 1.5, line="#107c41", lw=2)
        p.box(sx + sw - 3, sy + RH - 3, 6, 6, "#107c41", "#ffffff")
    # 머리글
    p.fill(x0, y0, x1 - x0, HH, "#f5f5f5")
    p.fill(x0, top, HW, y1 - top, "#f5f5f5")
    p.path([(x0 + HW - 4, y0 + 6), (x0 + HW - 4, y0 + HH - 4), (x0 + HW - 17, y0 + HH - 4)], None,
           fill="#b7b7b7", close=True)
    for k in range(len(xs) - 1):
        cw, on = xs[k + 1] - xs[k], k == sel_col
        if on:
            p.fill(xs[k], y0, cw, HH, "#d2d2d2")
            p.fill(xs[k], top - 1.5, cw, 2, "#107c41")
        letter = chr(65 + k) if k < 26 else chr(64 + k // 26) + chr(65 + k % 26)
        p.text(xs[k], y0 + HH / 2, letter, 12, "#0f6b37" if on else "#444444", w=cw, align="c")
        p.vline(xs[k + 1], y0 + 3, HH - 3, "#d0d0d0")
    for r in range(1, nrows + 1):
        cy, on = top + (r - .5) * RH, r == sel_row
        if on:
            p.fill(x0, cy - RH / 2, HW, RH, "#d2d2d2")
            p.fill(x0 + HW - 1.5, cy - RH / 2, 2, RH, "#107c41")
        p.text(x0, cy, str(r), 12, "#0f6b37" if on else "#444444", w=HW, align="c")
        p.hline(x0, top + r * RH, HW, "#d0d0d0")
    p.hline(x0, top, x1 - x0, "#bdbdbd")
    p.vline(x0 + HW, y0, y1 - y0, "#bdbdbd")
    p.q.restore()
    name = chr(65 + sel_col) + str(sel_row)
    letter = chr(65 + sel_col)
    formula = (f"=SUM({letter}{first}:{letter}{total_row - 1})" if sel_row == total_row
               else heading)
    return name, formula


def _excel_groups(p):
    def font(p, x, y, w):
        _combo(p, x + 7, y + 15, 108, "맑은 고딕")
        _combo(p, x + 118, y + 15, 44, "11")
        _ga(p, x + 18, y + 40, bold=True)
        _ga(p, x + 44, y + 40, italic=True)
        _ga(p, x + 70, y + 40)
        p.hline(x + 63, y + 48, 14, INK)
        p.chevron(x + 86, y + 40, k=2.5)
        p.vline(x + 96, y + 30, 20, "#d2d0ce")
        _ga(p, x + 112, y + 41, 14)
        p.chevron(x + 122, y + 35, BLUE_ICON, 2.5, "up")
        _ga(p, x + 142, y + 41, 12)
        p.chevron(x + 152, y + 35, BLUE_ICON, 2.5)
        p.box(x + 11, y + 58, 14, 14, line="#555555")
        p.hline(x + 11, y + 65, 14, "#999999")
        p.vline(x + 18, y + 58, 14, "#999999")
        p.chevron(x + 36, y + 65, k=2.5)
        p.vline(x + 47, y + 55, 20, "#d2d0ce")
        p.path([(x + 58, y + 62), (x + 64, y + 56), (x + 70, y + 62), (x + 64, y + 68)], "#3b3a39", 1, None, True)
        p.fill(x + 56, y + 71, 18, 4, "#ffff00")
        p.chevron(x + 83, y + 65, k=2.5)
        _ga(p, x + 101, y + 63, 13, bold=True)
        p.fill(x + 93, y + 71, 17, 4, "#ff0000")
        p.chevron(x + 119, y + 65, k=2.5)
        p.vline(x + 128, y + 55, 20, "#d2d0ce")
        p.text(x + 133, y + 61, "내천", 9, GREY, "ko")
        p.text(x + 141, y + 71, "川", 10, BLUE_ICON, "ko")
        p.chevron(x + 162, y + 65, k=2.5)

    def align(p, x, y, w):
        p.box(x + 33, y + 4, 24, 23, "#e1dfdd", "#8a8886", r=3)
        for i, dy in enumerate((9, 15, 20)):
            cx = x + 19 + i * 26
            for k in range(3):
                p.hline(cx - 7, y + dy - 2 + k * 4 - (0 if i else 1), 14 if k != 1 else 9, "#3b3a39")
        for i, a in enumerate(("left", "center", "right")):
            _lines(p, x + 19 + i * 26, y + 40, a)
        for i, way in enumerate(("left", "right")):
            cx = x + 19 + i * 26
            _lines(p, cx + 1, y + 65, "right")
            p.path([(cx - 2, y + 65), (cx - 9, y + 65)], BLUE_ICON, 1.2)
            p.chevron(cx - 7 if way == "left" else cx - 3, y + 65, BLUE_ICON, 3, way)
        p.text(x + 90, y + 10, "가나", 9, INK, "ko")
        p.text(x + 90, y + 20, "다", 9, BLUE_ICON, "ko")
        p.enter(x + 99, y + 20, 9, BLUE_ICON)
        p.box(x + 90, y + 33, 18, 14, line="#3b3a39")
        p.path([(x + 93, y + 40), (x + 105, y + 40)], BLUE_ICON, 1.2)
        p.chevron(x + 120, y + 40, k=2.5)
        p.path([(x + 91, y + 72), (x + 105, y + 58)], BLUE_ICON, 1.2)
        p.text(x + 87, y + 62, "가나", 8.5, INK, "ko")
        p.chevron(x + 120, y + 65, k=2.5)

    def number(p, x, y, w):
        _combo(p, x + 7, y + 15, w - 14, "일반")
        p.box(x + 10, y + 34, 16, 11, "#f3f2f1", "#3b3a39", r=1)
        p.circle(x + 23, y + 45, 4.5, "#f7c873", "#c9822b")
        p.chevron(x + 36, y + 40, k=2.5)
        p.text(x + 47, y + 40, "%", 17, INK)
        p.text(x + 75, y + 37, ",", 24, INK, bold=True)
        for cx, a, b in ((x + 21, ".0", ".00"), (x + 57, ".00", ".0")):
            p.text(cx - 6, y + 59, a, 10, INK, w=16, align="r")
            p.text(cx - 6, y + 71, b, 10, INK, w=16, align="r")
            p.path([(cx - 13, y + 62), (cx - 6, y + 62)], BLUE_ICON, 1.3)

    def rows(items):
        def f(p, x, y, w):
            for i, (label, mark) in enumerate(items):
                cy = y + 15 + i * 25
                p.box(x + 8, cy - 7, 15, 14, "#ffffff", "#3b3a39")
                p.hline(x + 8, cy - 2, 15, "#8a8886")
                p.vline(x + 15, cy - 7, 14, "#8a8886")
                p.fill(x + 12, cy - 1, 8, 6, mark)
                used = p.text(x + 28, cy, label, 12, INK)
                p.chevron(x + 36 + used, cy, k=2.5)
        return f

    def table_icon(p, cx, y):
        p.box(cx - 11, y + 10, 22, 22, "#ffffff", "#3b3a39")
        p.fill(cx - 10, y + 17, 20, 7, "#69afe5")
        p.vline(cx - 3, y + 10, 22, "#8a8886")
        p.vline(cx + 4, y + 10, 22, "#8a8886")

    def number_icon(p, cx, y):
        p.text(cx - 9, y + 22, "%", 22, INK)

    def align_icon(p, cx, y):
        _lines(p, cx, y + 22, "center")

    def font_icon(p, cx, y):
        _ga(p, cx, y + 22, 20)

    def find(p, cx, y):
        _mag(p, cx, y)

    def paste_icon(p, cx, y):
        _paste(p, cx, y)

    return [("클립보드", 92, lambda p, x, y, w: _clipboard(p, x, y), paste_icon),
            ("글꼴", 172, font, font_icon), ("맞춤", 134, align, align_icon),
            ("표시 형식", 96, number, number_icon),
            ("스타일", p.width("조건부 서식", 12) + 52,
             rows((("조건부 서식", "#e8615a"), ("표 서식", "#69afe5"), ("셀 스타일", "#8cbf6a"))), table_icon),
            ("셀", 82, rows((("삽입", "#69afe5"), ("삭제", "#e8615a"), ("서식", "#b4a0d8"))), table_icon),
            ("편집", 54, _big("편집", find), None),
            ("민감도", 56, _big("민감도", _sense, color="#a19f9d"), None),
            ("추가 기능", 62, _big("추가", _addins, two="기능"), None)]


def _excel(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, OFFICE_BG)
    y = 0
    if v.caption:
        _office_title(v, "excel", v.name + " - Excel")
        y = 48
    status = H - 22 if H - y >= 100 else H
    if H - y >= 68:
        _office_tabs(v, y, ["파일", "홈", "삽입", "그리기", "페이지 레이아웃", "수식", "데이터", "검토", "보기", "도움말"],
                     "#107c41", False)
        y += 29
    if status - y >= 190:
        _ribbon(v, y, _excel_groups(p))
        y += 104
    bar = None
    if status - y >= 100 and W >= 150:
        bar = y
        y += 32
    tabs_y = status - 29 if status - y >= 90 else status
    sb = 16 if W >= 220 else 0
    cell, formula = _excel_sheet(v, 0, y, W - sb, tabs_y)
    if sb:
        _scrollbar(p, W - sb, y, tabs_y - y, .5)
    if bar is not None:
        cy = bar + 12
        nw = 96 if W >= 360 else 56
        p.box(8, bar, nw, 24, "#ffffff", "#d1d1d1", r=4)
        p.text(14, cy, cell, 12.5, INK)
        p.chevron(8 + nw - 11, cy)
        x = 8 + nw + 4
        if W >= 360:
            for d in (-4, 0, 4):
                p.circle(x + 4, cy + d, 1.1, "#8a8886")
            x += 12
            p.box(x, bar, 82, 24, "#ffffff", "#d1d1d1", r=4)
            p.glyph(0xE711, x + 14, cy, 10, "#a19f9d")
            p.glyph(0xE73E, x + 38, cy, 12, "#a19f9d")
            p.text(x + 55, cy, "fx", 13, INK, italic=True)
            x += 88
        p.box(x, bar, W - 8 - x, 24, "#ffffff", "#d1d1d1", r=4)
        p.text(x + 8, cy, formula, 12.5, INK, "ko", w=W - x - 44)
        p.chevron(W - 20, cy)
    if tabs_y < status:                                   # 시트 탭
        p.fill(0, tabs_y, W, status - tabs_y, "#e6e6e6")
        p.hline(0, tabs_y, W, "#c8c8c8")
        cy = tabs_y + 14.5
        x = 8
        if W >= 420:
            p.chevron(22, cy, "#a19f9d", 4, "left")
            p.chevron(54, cy, "#a19f9d", 4, "right")
            x = 80
        for i, t in enumerate(("구매현황", "거래처", "Sheet3")):
            tw = p.width(t, 12) + 24
            if x + tw > W - 40 or (i and W < 560):
                break
            if i == 0:
                p.box(x, tabs_y + 1, tw, 27, "#ffffff", r=4)
                p.fill(x + 8, tabs_y + 24, tw - 16, 2, "#107c41")
            p.text(x, cy, t, 12, "#0f6b37" if i == 0 else INK, bold=i == 0, w=tw, align="c")
            x += tw + 2
        p.text(x + 12, cy, "+", 18, INK)
        hx = max(x + 70, W * .62)
        if W - hx - 24 >= 90:
            for d in (-4, 0, 4):
                p.circle(hx - 14, cy + d, 1.1, "#605e5c")
            p.path([(hx + 8, cy - 4), (hx + 3, cy), (hx + 8, cy + 4)], None, fill="#8a8a8a", close=True)
            p.path([(W - 24, cy - 4), (W - 19, cy), (W - 24, cy + 4)], None, fill="#8a8a8a", close=True)
            p.box(hx + 16, cy - 3, (W - hx - 48) * .7, 6, "#8a8a8a", r=3)
    if status < H:
        p.fill(0, status, W, 22, "#f3f3f3")
        p.hline(0, status, W, "#d2d0ce")
        rx = _status_right(v, status, (_view_grid, _view_page, _view_break), 0)
        x = 10
        x += p.text(x, status + 11, "준비", 11.5, INK, w=rx - x - 4) + 18
        tail = "접근성: 계속 진행 가능"
        if x + 20 + p.width(tail, 11.5) < rx - 12:
            _accessibility(p, x, status + 11)
            p.text(x + 18, status + 11, tail, 11.5, INK)


# ───────────────────────── 워드 ─────────────────────────

DOC = [
    ("title", "{year}년 {quarter}분기 업무 추진 보고"),
    ("meta", "작성 부서: 운영지원팀        작성일: {year}년 {month}월"),
    ("h", "1. 추진 개요"),
    ("p", "이번 분기에는 사내 문서 관리 절차를 정비하고 반복되는 업무의 처리 시간을 줄이는 데 중점을 두었습니다. "
          "부서별로 흩어져 있던 서식을 하나로 모으고, 결재 단계에서 되돌아오는 원인을 유형별로 정리하였습니다."),
    ("p", "주요 과제는 당초 일정에 따라 대부분 완료되었으며, 일부 항목은 다음 분기까지 이어서 진행할 예정입니다. "
          "세부 내용은 아래와 같습니다."),
    ("b", "공용 서식 통합 및 최신본 배포"),
    ("b", "문서 보관 기간 기준 재정리"),
    ("b", "월간 점검 항목의 자동 집계 도입"),
    ("h", "2. 주요 실적"),
    ("table", (("항목", "목표", "실적", "달성률"), ("서식 정비", "40건", "38건", "95%"),
               ("보관 문서 분류", "1,200건", "1,260건", "105%"), ("직원 안내 교육", "6회", "6회", "100%"),
               ("점검 보고 제출", "12건", "11건", "92%"))),
    ("p", "서식 정비는 검토 의견을 반영하느라 두 건이 남았으며 1월 둘째 주까지 마무리할 계획입니다. 문서 분류는 "
          "예정보다 빠르게 진행되어 목표를 넘겼습니다."),
    ("h", "3. 문제점 및 개선 방안"),
    ("p", "담당자가 바뀔 때 인수 자료가 충분하지 않아 같은 문의가 반복되는 사례가 있었습니다. 업무별 처리 순서와 "
          "자주 묻는 질문을 한 곳에 모아 관리하고, 분기마다 내용을 갱신하도록 하겠습니다."),
    ("p", "또한 파일 이름 규칙이 부서마다 달라 자료를 찾는 데 시간이 걸렸습니다. 날짜, 업무명, 버전 순서의 공통 "
          "규칙을 정해 새로 만드는 문서부터 적용합니다."),
    ("h", "4. 향후 계획"),
    ("b", "1월: 남은 서식 정비 완료 및 안내"),
    ("b", "2월: 점검 결과를 반영한 절차 보완"),
    ("b", "3월: 상반기 교육 일정 수립과 자료 준비"),
    ("p", "각 일정은 관련 부서와 협의하여 조정할 수 있으며, 변경 사항은 주간 회의에서 공유하겠습니다."),
    ("h", "5. 협조 요청 사항"),
    ("p", "새 서식을 적용하는 첫 달에는 작성 방법에 관한 문의가 늘어날 것으로 보입니다. 부서마다 담당자 한 명을 "
          "정해 주시면 안내 자료를 먼저 전달하고, 접수된 의견은 모아서 다음 개정 때 반영하겠습니다."),
    ("b", "부서별 서식 담당자 지정"),
    ("b", "기존 양식 사용 현황 회신"),
    ("b", "보관 기간이 지난 문서의 목록 확인"),
    ("h", "6. 예산 및 자원"),
    ("p", "추가 예산 없이 현재 보유한 장비와 프로그램으로 진행합니다. 다만 종이 문서를 전자 파일로 옮기는 작업은 "
          "시간이 많이 들기 때문에, 업무량이 적은 시기를 골라 나누어 처리할 예정입니다."),
    ("p", "작업 시간은 주 단위로 기록하여 다음 분기 계획을 세울 때 참고하겠습니다. 예상보다 오래 걸리는 항목은 "
          "처리 방식을 다시 검토합니다."),
    ("h", "7. 점검 방법"),
    ("p", "매월 마지막 주에 진행 상황을 확인합니다. 완료 여부만 보지 않고 실제로 사용되고 있는지, 처리 시간이 "
          "줄었는지를 함께 살펴봅니다. 확인한 결과는 한 쪽 분량으로 정리하여 보관합니다."),
    ("b", "완료 항목과 지연 항목 구분"),
    ("b", "지연 사유와 새 완료 예정일 기록"),
    ("b", "다음 달 우선순위 조정"),
]


def _word_groups():
    def font(p, x, y, w):
        _combo(p, x + 7, y + 15, 130, "맑은 고딕(본문 한글)")
        _combo(p, x + 141, y + 15, 44, "10")
        p.text(x + 189, y + 10, "내천", 8, GREY, "ko")
        p.text(x + 195, y + 20, "川", 10, BLUE_ICON, "ko")
        _ga(p, x + 18, y + 40, bold=True)
        _ga(p, x + 43, y + 40, italic=True)
        _ga(p, x + 68, y + 40)
        p.hline(x + 61, y + 48, 14, INK)
        p.chevron(x + 83, y + 40, k=2.5)
        p.text(x + 94, y + 39, "가나", 10, INK, "ko")
        p.hline(x + 93, y + 40, 22, INK)
        for cx, t in ((x + 128, "₂"), (x + 153, "²")):
            p.text(cx - 6, y + 40, "x" + t, 15, INK)
        _ga(p, x + 180, y + 39)
        p.path([(x + 184, y + 46), (x + 189, y + 42)], "#a05ab4", 3)
        p.text(x + 8, y + 65, "가", 17, "#2b7cd3", "ko", True)
        p.chevron(x + 36, y + 65, k=2.5)
        p.path([(x + 50, y + 66), (x + 59, y + 57)], "#3b3a39", 3)
        p.fill(x + 47, y + 71, 18, 4, "#ffff00")
        p.chevron(x + 75, y + 65, k=2.5)
        _ga(p, x + 93, y + 63, bold=True)
        p.fill(x + 85, y + 71, 17, 4, "#ff0000")
        p.chevron(x + 112, y + 65, k=2.5)
        _ga(p, x + 132, y + 66, 14)
        p.chevron(x + 142, y + 59, BLUE_ICON, 2.5, "up")
        _ga(p, x + 162, y + 66, 12)
        p.chevron(x + 172, y + 59, BLUE_ICON, 2.5)
        p.box(x + 182, y + 56, 18, 18, "#c8c6c4")
        _ga(p, x + 191, y + 65, 11)

    def para(p, x, y, w):
        for i in range(3):
            cx = x + 15 + i * 40
            for k in range(3):
                cy = y + 10 + k * 5
                p.hline(cx - 1, cy, 10, "#3b3a39")
                if i == 0:
                    p.fill(cx - 7, cy - 1.5, 3, 3, BLUE_ICON)
                else:
                    p.text(cx - 8 + (k * 2 if i == 2 else 0), cy, str(k + 1), 6, BLUE_ICON)
            p.chevron(cx + 18, y + 15, k=2.5)
        for i, way in enumerate(("left", "right")):
            cx = x + 143 + i * 28
            _lines(p, cx + 1, y + 15, "right")
            p.path([(cx - 2, y + 15), (cx - 9, y + 15)], BLUE_ICON, 1.2)
            p.chevron(cx - 7 if way == "left" else cx - 3, y + 15, BLUE_ICON, 3, way)
        p.box(x + 6, y + 29, 24, 23, "#e1dfdd", "#8a8886", r=3)
        for i, a in enumerate(("left", "center", "right", "just")):
            _lines(p, x + 18 + i * 28, y + 40, a)
        _lines(p, x + 132, y + 40, "just", BLUE_ICON)
        p.vline(x + 148, y + 30, 20, "#d2d0ce")
        _lines(p, x + 166, y + 40, "left")
        p.chevron(x + 183, y + 40, k=2.5)
        p.path([(x + 12, y + 64), (x + 19, y + 57), (x + 26, y + 64), (x + 19, y + 71)], "#3b3a39", 1, None, True)
        p.box(x + 10, y + 71, 18, 4, "#ffffff", "#8a8886")
        p.chevron(x + 39, y + 65, k=2.5)
        p.box(x + 56, y + 58, 14, 14, line="#3b3a39")
        p.hline(x + 56, y + 65, 14, "#8a8886")
        p.vline(x + 63, y + 58, 14, "#8a8886")
        p.chevron(x + 81, y + 65, k=2.5)
        p.text(x + 96, y + 62, "↔", 12, BLUE_ICON)
        _ga(p, x + 103, y + 70, 9)
        p.chevron(x + 119, y + 65, k=2.5)
        p.text(x + 132, y + 61, "ㄱ", 9, BLUE_ICON, "ko")
        p.text(x + 132, y + 71, "ㅎ", 9, INK, "ko")
        p.path([(x + 148, y + 57), (x + 148, y + 72), (x + 145, y + 69)], INK, 1)
        p.enter(x + 164, y + 65, 15, INK)

    def paste_icon(p, cx, y):
        _paste(p, cx, y)

    def font_icon(p, cx, y):
        _ga(p, cx, y + 22, 20)

    def para_icon(p, cx, y):
        _lines(p, cx, y + 22, "just")

    return [("클립보드", 92, lambda p, x, y, w: _clipboard(p, x, y), paste_icon),
            ("글꼴", 210, font, font_icon), ("단락", 196, para, para_icon),
            ("스타일", 58, _big("스타일", _styles_icon), _styles_icon),
            ("편집", 54, _big("편집", _mag), None),
            ("음성", 56, _big("받아", _mic, two="쓰기"), None),
            ("민감도", 56, _big("민감도", _sense, color="#a19f9d"), None),
            ("편집기", 56, _big("편집기", _editor, False), None),
            ("추가 기능", 62, _big("추가", _addins, two="기능"), None)]


def _style_gallery(p, x, y, w):
    styles = (("표준", 13, INK, False), ("간격 없음", 13, INK, False), ("제목 1", 16, "#2e74b5", False),
              ("제목 2", 14, "#2e74b5", False), ("제목", 16.5, INK, False), ("부제", 12, "#767676", False),
              ("강조", 13, "#404040", False), ("굵게", 13, INK, True))
    n = max(1, min(len(styles), int((w - 28) // 72)))
    total = n * 72 + 28
    p.box(x + 5, y + 7, total - 10, 68, "#ffffff", "#d2d0ce", r=3)
    for i, (label, size, c, bold) in enumerate(styles[:n]):
        cx = x + 8 + i * 72
        if i == 0:
            p.box(cx, y + 10, 70, 62, None, "#8a8886", r=2, lw=2)
        p.text(cx, y + 32, "가나다라", size, c, "ko", bold, 70, "c")
        p.text(cx, y + 59, label, 11, INK, "ko", w=70, align="c")
    gx = x + total - 17
    p.vline(gx - 7, y + 7, 68, "#d2d0ce")
    p.chevron(gx, y + 19, "#a19f9d", way="up")
    p.chevron(gx, y + 41)
    p.hline(gx - 3, y + 60, 6, "#555555")
    p.chevron(gx, y + 65)
    return total


def _word_pages(v, x, y, pw, top, bottom):
    """쪽과 본문. 반환: 그린 쪽 수."""
    p = v.p
    mx = min(94, max(18, pw * .11))
    tw = pw - 2 * mx
    PH = max(1123 * pw / 794, 700)
    mark = "#8a8a8a"
    pages = 0

    def new_page(py):
        nonlocal pages
        pages += 1
        p.box(x, py, pw, PH, "#ffffff", "#c6c6c6")
        for a, b, dx, dy in ((mx, 94, -1, -1), (pw - mx, 94, 1, -1)):
            p.hline(x + a + (0 if dx > 0 else -16), py + b, 16, "#b0b0b0")
            p.vline(x + a, py + b - 16, 16, "#b0b0b0")

    page_y = y
    new_page(page_y)
    cy = page_y + 110

    def room(h):
        """h 만큼 쓸 자리. 쪽이 넘어가면 새 쪽. 화면 아래로 벗어나면 False."""
        nonlocal cy, page_y
        if cy + h > page_y + PH - 90:
            page_y += PH + 14
            if page_y >= bottom:
                return False
            new_page(page_y)
            cy = page_y + 100
        return cy < bottom

    def end_mark(mx_, my):
        if mx_ + 10 < x + pw - 4:
            p.enter(mx_ + 2, my, 10, mark)

    t = v.now
    for kind, val in DOC:
        if isinstance(val, str):
            val = val.replace("{year}", str(t.tm_year)).replace("{month}", str(t.tm_mon))
            val = val.replace("{quarter}", str((t.tm_mon + 2) // 3))
        if kind == "table":
            cw = tw / 4
            for r, row in enumerate(val):
                if not room(26):
                    return pages
                if r == 0:
                    p.fill(x + mx, cy, tw, 26, "#deeaf6")
                for k, cell in enumerate(row):
                    p.box(x + mx + k * cw, cy, cw + .6, 26.6, line="#7f7f7f")
                    p.text(x + mx + k * cw + 5, cy + 13, cell, 13, INK, "ko", r == 0, cw - 10, "c")
                cy += 26
            cy += 16
            continue
        size, lh, color, bold, indent, gap = {
            "title": (22, 34, "#1f1f1f", True, 0, 10), "meta": (12, 20, "#595959", False, 0, 18),
            "h": (16, 26, "#2e74b5", True, 0, 6), "p": (13.3, 23, "#222222", False, 0, 10),
            "b": (13.3, 23, "#222222", False, 24, 2)}[kind]
        lines = _wrap(p, val, tw - indent - 14, size, "ko", bold)
        for i, line in enumerate(lines):
            if not room(lh):
                return pages
            if kind == "title":
                used = p.text(x + mx, cy + lh / 2, line, size, color, "ko", bold, tw - 14, "c")
                end_mark(x + mx + (tw - 14 + used) / 2, cy + lh / 2)
            else:
                if kind == "b" and i == 0:
                    p.circle(x + mx + 9, cy + lh / 2, 2.6, "#222222")
                used = p.text(x + mx + indent, cy + lh / 2, line, size, color, "ko", bold)
                if i == len(lines) - 1:
                    end_mark(x + mx + indent + used, cy + lh / 2)
            cy += lh
        cy += gap
    return pages


def _word(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, OFFICE_BG)
    y = 0
    if v.caption:
        _office_title(v, "word", v.name + " - Word")
        y = 48
    status = H - 22 if H - y >= 100 else H
    if H - y >= 68:
        _office_tabs(v, y, ["파일", "홈", "삽입", "그리기", "디자인", "레이아웃", "참조", "편지", "검토", "보기", "도움말"],
                     "#185abd", True)
        y += 29
    if status - y >= 190:
        _ribbon(v, y, _word_groups(), gallery=(3, _style_gallery))
        y += 104
    ruler = status - y >= 240 and W >= 420
    sb = 16 if W >= 220 else 0
    area = W - sb
    pw = min(794, area - (56 if ruler else 20))
    px = max((area - pw) / 2, 4)
    if pw < 120:
        pw, px = area - 8, 4
    top = y + (24 if ruler else 0)
    p.q.save()
    p.q.setClipRect(p.rect(0, top, area, status - top))
    pages = _word_pages(v, px, top + 8, pw, top, status)
    p.q.restore()
    PH = max(1123 * pw / 794, 700)
    total = max(3, pages)
    if ruler:                                             # 가로·세로 눈금자
        mx = min(94, max(18, pw * .11))
        p.fill(px, y + 3, pw, 16, "#c8c8c8")
        p.fill(px + mx, y + 3, pw - 2 * mx, 16, "#ffffff")
        unit = 794 / 42
        for i in range(1, int((pw - mx) / unit) + 1):
            tx = px + mx + i * unit
            if i % 2 == 0:
                p.text(tx - 10, y + 11, str(i), 9, "#444444", w=20, align="c")
            else:
                p.vline(tx, y + 9, 4, "#777777")
        for t in ([(-4, 3), (4, 3), (4, 6), (0, 10), (-4, 6)], [(-4, 21), (4, 21), (4, 18), (0, 14), (-4, 18)]):
            p.path([(px + mx + a, y + b) for a, b in t], "#777777", 1, "#f3f3f3", True)
        p.path([(px + pw - mx + a, y + b) for a, b in [(-4, 21), (4, 21), (4, 18), (0, 14), (-4, 18)]],
               "#777777", 1, "#f3f3f3", True)
        if px >= 40:
            p.fill(8, top + 8, 16, min(94, status - top - 8), "#c8c8c8")
            if status - top > 102:
                p.fill(8, top + 102, 16, status - top - 102, "#ffffff")
            for i in range(1, int((status - top - 102) / unit) + 1):
                ty = top + 102 + i * unit
                if i % 2 == 0:
                    p.text(8, ty, str(i), 9, "#444444", w=16, align="c")
                else:
                    p.hline(14, ty, 4, "#777777")
    if sb:
        _scrollbar(p, area, y, status - y, min(.8, (status - top) / (total * PH)), bg=OFFICE_BG)
    if status < H:
        p.fill(0, status, W, 22, "#f3f3f3")
        p.hline(0, status, W, "#d2d0ce")
        rx = _status_right(v, status, (_view_read, _view_page, _view_break), 1)
        if W >= 900:
            rx -= p.width("포커스", 11.5) + 36
            p.box(rx + 6, status + 5, 12, 12, line="#404040")
            p.text(rx + 23, status + 11, "포커스", 11.5, INK)
        x = 10
        for t, pad in ((f"1/{total} 페이지", 0), (f"{total * 312 - 58}개 단어", 0), ("한국어", 0),
                       ("텍스트 자동 완성: 꺼짐", 0), ("접근성: 계속 진행 가능", 18)):
            tw = p.width(t, 11.5) + pad
            if x + tw > rx - 12:
                break
            if pad:
                _accessibility(p, x, status + 11)
            p.text(x + pad, status + 11, t, 11.5, INK)
            x += tw + 22


# ───────────────────────── 메모장 ─────────────────────────

TASKS = ("주간 회의 자료 취합 - 오전 중 완료", "비품 신청서 확인 후 결재 올리기", "프린터 2층 토너 교체 요청",
         "거래 명세서와 입고 수량 대조", "오후 3시 회의실 예약 확인", "월간 점검표 작성 (누락 항목 2건 보완)",
         "공용 폴더 정리: 지난 자료는 보관함으로 이동", "신규 서식 배포 안내문 초안", "교육 참석 명단 갱신",
         "견적서 3건 비교표 정리", "지난주 요청 사항 처리 현황 정리", "회의록 공유 및 후속 조치 담당 지정",
         "소모품 재고 확인 - A4 용지 5박스 남음", "보안 교육 이수 여부 점검", "분기 보고서 1차 검토 의견 반영",
         "파일 이름 규칙 정리해서 팀에 공유", "회의실 장비 점검 (화면 케이블 교체)", "다음 주 일정표 업데이트",
         "출장비 정산 서류 확인", "우편물 발송 목록 정리", "자산 관리 대장 최신화", "업무 매뉴얼 3장 수정",
         "방문 일정 확인 후 좌석 배치", "백업 상태 점검 및 기록")


def _notes(now):
    """오늘부터 거꾸로 평일마다 적은 업무 메모."""
    out = ["[업무 메모]", ""]
    day = datetime.date(now.tm_year, now.tm_mon, now.tm_mday)
    k = 0
    for i in range(40):
        while day.weekday() >= 5:
            day -= datetime.timedelta(days=1)
        out.append(f"■ {day.month}/{day.day} ({'월화수목금'[day.weekday()]})")
        for _ in range(5 - i % 2):
            out.append("  - " + TASKS[k % len(TASKS)])
            k += 7 if k % len(TASKS) != 17 else 8
        out.append("")
        day -= datetime.timedelta(days=1)
    return out


def _notepad(v):
    p, W, H = v.p, v.W, v.H
    d = v.dark
    strip, bar, body, ink, sub, line = (("#202020", "#2c2c2c", "#272727", "#ffffff", "#c5c5c5", "#3a3a3a") if d else
                                        ("#e8e8e8", "#f9f9f9", "#f9f9f9", "#1a1a1a", "#5d5d5d", "#e5e5e5"))
    p.fill(0, 0, W, H, body)
    y = 0
    if v.caption:
        p.fill(0, 0, W, 40, strip)
        bw = _caption_buttons(v, 32, ink)
        x = 46 if W >= 260 else 8
        if x > 8:
            p.icon("notepad", 16, 14, 16)
        tw = min(232, W - bw - x - (40 if W >= 320 else 4))
        if tw >= 40:
            p.q.save()
            p.q.setClipRect(p.rect(0, 0, W, 40))
            p.box(x, 8, tw, 40, bar, r=8)
            p.q.restore()
            close = tw >= 90
            p.text(x + 12, 24, v.name, 12, ink, w=tw - (44 if close else 18))
            if close:
                p.glyph(0xE8BB, x + tw - 20, 24, 9, ink)
            if W >= 320:
                p.glyph(0xE710, x + tw + 22, 24, 11, ink)
        y = 40
    status = H - 32 if H - y >= 130 else H
    if H - y >= 90:
        p.fill(0, y, W, 40, bar)
        x = 8
        for t in ("파일", "편집", "보기"):
            if x + 46 > W:
                break
            p.text(x, y + 20, t, 14, ink, w=46, align="c")
            x += 50
        if W >= 380:
            p.glyph(0xE713, W - 24, y + 20, 16, ink)
        if W >= 720:
            cx = max(x + 40, W / 2 - 150)
            p.text(cx - 8, y + 20, "H1", 13, ink)
            p.chevron(cx + 20, y + 20, sub)
            p.glyph(0xE8FD, cx + 52, y + 20, 15, ink)
            p.chevron(cx + 72, y + 20, sub)
            p.text(cx + 99, y + 20, "B", 15, ink, bold=True)
            p.text(cx + 131, y + 20, "I", 15, ink, italic=True)
            p.text(cx + 159, y + 20, "S", 15, ink)
            p.hline(cx + 156, y + 20, 14, ink)
            p.glyph(0xE71B, cx + 196, y + 20, 15, ink)
            p.box(cx + 220, y + 13, 14, 14, line=ink)
            p.hline(cx + 220, y + 20, 14, ink)
            p.vline(cx + 227, y + 13, 14, ink)
            p.chevron(cx + 246, y + 20, sub)
        y += 40
        p.hline(0, y - 1, W, line)
    # 본문
    lh, size = 19, 14.5
    bottom = status - 4
    cy, caret, place = y + 8, None, (1, 1)
    notes = _notes(v.now)
    for row, text in enumerate(notes):
        indent = text[:len(text) - len(text.lstrip(" "))]
        for k, part in enumerate(_wrap(p, text.strip(), W - 34, size, "mono") if text else [""]):
            if cy + lh > bottom:
                break
            part = indent + part
            used = p.text(10, cy + lh / 2, part, size, ink, "mono") if part else 0
            if row <= 6 and k == 0:                          # 커서는 오늘 적은 마지막 줄 끝
                caret, place = (10 + used, cy), (row + 1, len(part) + 1)
            cy += lh
        else:
            continue
        break
    if caret:
        p.vline(caret[0] + 1, caret[1] + 1, 17, ink, max(1, int(p.s)))
    if status < H:
        p.fill(0, status, W, H - status, bar)
        p.hline(0, status, W, line)
        cy = status + 16
        chars = sum(len(t) + 1 for t in notes[:60])
        rx = W
        right = [("UTF-8", 120), ("Windows (CRLF)", 140), ("100%", 60)]
        need = 220 if W >= 520 else 0
        for t, w in right:
            if rx - w < max(need, 130):
                break
            rx -= w
            p.vline(rx, status + 7, 18, line)
            p.text(rx + 16, cy, t, 12, sub, w=w - 20)
        x = 24 if W >= 300 else 10
        for t, w in ((f"줄 {place[0]}, 열 {place[1]}", 100), (f"{chars:,}자", 76), ("일반 텍스트", 110)):
            tw = p.width(t, 12)
            if x + tw > rx - 12:
                break
            p.text(x, cy, t, 12, sub)
            x += max(w, tw + 24)
            if x + 40 < rx:
                p.vline(x - 12, status + 7, 18, line)


# ───────────────────────── 인터넷 ─────────────────────────

ARTICLE = [
    ("p", "표 형식의 자료는 처음 입력할 때 구조를 잘 잡아 두면 이후의 정렬, 필터, 합계 계산이 훨씬 수월해집니다. "
          "이 문서에서는 사무 업무에서 자주 쓰는 정리 방법을 단계별로 설명합니다."),
    ("h", "기본 원칙"),
    ("p", "한 행에는 한 건의 기록만 적고, 한 열에는 같은 종류의 값만 넣습니다. 제목 행은 한 줄로 만들며 셀 병합은 "
          "가급적 사용하지 않는 것이 좋습니다. 빈 행이나 빈 열이 중간에 있으면 범위가 끊겨 인식될 수 있습니다."),
    ("n", "날짜는 연-월-일 형식으로 통일합니다."),
    ("n", "숫자와 단위는 서로 다른 열에 적습니다."),
    ("n", "원본 자료는 따로 보관하고 사본에서 작업합니다."),
    ("h", "자주 쓰는 함수"),
    ("p", "합계와 평균처럼 반복되는 계산은 함수를 사용하면 자료가 바뀌어도 결과가 자동으로 갱신됩니다. "
          "아래 표는 용도별로 많이 사용하는 함수를 정리한 것입니다."),
    ("table", (("함수", "용도"), ("SUM", "선택한 범위의 합계"), ("AVERAGE", "평균값 계산"),
               ("COUNTIF", "조건에 맞는 셀의 개수"), ("VLOOKUP", "기준값으로 다른 표에서 찾기"))),
    ("h", "정렬과 필터"),
    ("p", "필터를 적용하면 원본 순서를 바꾸지 않고 원하는 항목만 살펴볼 수 있습니다. 여러 기준으로 정렬할 때는 "
          "중요도가 높은 기준부터 지정합니다. 작업을 마친 뒤에는 필터를 해제했는지 확인하세요."),
    ("h", "보고용으로 다듬기"),
    ("p", "출력하거나 공유하기 전에 열 너비와 표시 형식을 정리합니다. 큰 금액에는 천 단위 구분 기호를 넣고, "
          "제목 행이 모든 쪽에 반복해서 인쇄되도록 설정하면 읽기 편합니다."),
    ("p", "마지막으로 합계가 원본 자료와 일치하는지 한 번 더 점검합니다. 작은 확인 절차만으로도 다시 작업해야 하는 "
          "일을 크게 줄일 수 있습니다."),
]


MORE = [
    ("h", "자주 묻는 질문"),
    ("p", "합계가 맞지 않을 때는 숫자가 글자로 입력된 칸이 있는지 먼저 확인합니다. 왼쪽으로 정렬된 숫자나 앞뒤의 "
          "빈칸이 흔한 원인입니다. 표시 형식을 바꾼 뒤에도 값이 그대로라면 다시 입력해 보세요."),
    ("p", "표가 길어 제목 행이 보이지 않으면 틀 고정 기능을 사용합니다. 화면을 아래로 내려도 제목이 남아 있어 "
          "어느 열을 보고 있는지 바로 알 수 있습니다."),
    ("h", "파일 관리"),
    ("p", "파일 이름에는 작성 날짜와 내용을 함께 적으면 나중에 찾기 쉽습니다. 수정할 때마다 새 이름으로 저장하기보다 "
          "버전 기록을 활용하고, 최종본은 별도의 폴더에 보관하는 방법을 권장합니다."),
    ("n", "폴더는 연도와 업무 순서로 나눕니다."),
    ("n", "임시 파일은 작업이 끝나면 정리합니다."),
    ("n", "중요한 자료는 두 곳 이상에 보관합니다."),
    ("h", "인쇄하기 전에"),
    ("p", "인쇄 미리 보기에서 쪽 나눔을 확인합니다. 열 몇 개가 다음 쪽으로 넘어간다면 용지 방향을 가로로 바꾸거나 "
          "여백을 줄여 한 쪽에 맞출 수 있습니다. 머리글에 문서 이름과 쪽 번호를 넣으면 정리하기 편합니다."),
]


def _page(v, x0, y0, x1, y1):
    """글 한 편짜리 웹 페이지."""
    p, W, d = v.p, x1 - x0, v.dark
    bg, ink, sub, line, link, soft = (("#1f1f1f", "#e8e8e8", "#a8a8a8", "#3c3c3c", "#8ab4f8", "#2a2b2d") if d else
                                      ("#ffffff", "#202124", "#70757a", "#e3e5e8", "#1a5fc4", "#f6f8fa"))
    p.fill(x0, y0, W, y1 - y0, bg)
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, W, y1 - y0))
    y = y0
    if y1 - y0 >= 150:
        p.box(x0 + 20, y + 14, 24, 24, "#2f7d6d", r=6)
        p.text(x0 + 20, y + 26, "지", 13, "#ffffff", "ko", True, 24, "c")
        used = p.text(x0 + 52, y + 26, "생활 지식 도움말", 15, ink, bold=True, w=W - 72)
        end = x0 + 52 + used
        right = x1 - 20
        if W >= 700:
            sw = min(260, W * .25)
            p.box(right - sw, y + 11, sw, 30, soft, line, r=15)
            p.glyph(0xE721, right - sw + 18, y + 26, 13, sub)
            p.text(right - sw + 34, y + 26, "문서 검색", 12.5, sub, w=sw - 44)
            right -= sw + 16
            x = end + 36
            for t in ("사무", "문서 작성", "정보 관리", "생활"):
                tw = p.width(t, 13)
                if x + tw > right:
                    break
                p.text(x, y + 26, t, 13, ink)
                x += tw + 28
        y += 52
        p.hline(x0, y, W, line)
    left = 220 if W >= 1060 else 0
    rside = 260 if W >= 1320 else 0
    pad = 20 if W < 600 else 40
    cw = min(760, W - left - rside - 2 * pad)
    cx = x0 + left + max(pad, (W - left - rside - cw) / 2)
    if left:
        p.text(x0 + 32, y + 40, "목차", 12, sub, bold=True)
        heads = ["개요"] + [t for k, t in ARTICLE if k == "h"]
        for i, t in enumerate(heads):
            cy = y + 72 + i * 30
            if cy > y1 - 12:
                break
            if i == 0:
                p.fill(x0 + 20, cy - 10, 3, 20, link)
            p.text(x0 + 32, cy, t, 13, link if i == 0 else ink, w=left - 48)
    if rside:
        rx = x1 - rside - 10
        items = ("문서 파일 이름 짓는 방법", "회의록을 간단하게 쓰는 요령", "인쇄 여백 설정하기", "자료 백업 주기 정하기",
                 "단축키로 작업 시간 줄이기")
        h = 50 + len(items) * 44
        if y + 30 + h <= y1:
            p.box(rx, y + 30, rside - 30, h, soft, line, r=8)
            p.text(rx + 16, y + 54, "함께 보면 좋은 문서", 13, ink, bold=True)
            for i, t in enumerate(items):
                cy = y + 92 + i * 44
                p.text(rx + 16, cy, t, 12.5, link, w=rside - 62)
                if i < len(items) - 1:
                    p.hline(rx + 16, cy + 22, rside - 62, line)
    y += 24
    if cw >= 60:
        y = _article(v, cx, y, cw, y1, ink, sub, line, link, soft)
    p.q.restore()


def _article(v, x, y, w, bottom, ink, sub, line, link, soft):
    p = v.p
    big = 28 if w >= 500 else 20
    p.text(x, y + 8, "홈  ›  사무  ›  문서 정리", 12, sub, w=w)
    y += 26
    for t in _wrap(p, v.name, w, big, "ui", True):
        p.text(x, y + big * .75, t, big, ink, bold=True)
        y += big * 1.45
    p.text(x, y + 10, f"최종 수정 {v.now.tm_year}년 {v.now.tm_mon}월 · 읽는 데 약 5분", 12, sub, w=w)
    y += 30
    p.hline(x, y, w, line)
    y += 18
    num = 0
    for kind, val in ARTICLE + MORE:
        if y >= bottom:
            return y
        if kind == "h":
            y += 14
            for t in _wrap(p, val, w, 19, "ui", True):
                p.text(x, y + 14, t, 19, ink, bold=True)
                y += 28
            p.hline(x, y + 4, w, line)
            y += 16
            num = 0
        elif kind == "table":
            first = min(180, w * .34)
            for i, (a, b) in enumerate(val):
                if i == 0:
                    p.fill(x, y, w, 32, soft)
                p.text(x + 10, y + 16, a, 13, ink, bold=i == 0, w=first - 16)
                p.text(x + first + 10, y + 16, b, 13, ink, bold=i == 0, w=w - first - 16)
                p.box(x, y, first, 32.8, line=line)
                p.box(x + first, y, w - first, 32.8, line=line)
                y += 32
            y += 14
        else:
            indent = 28 if kind == "n" else 0
            if kind == "n":
                num += 1
                p.text(x + 8, y + 13, f"{num}.", 14.5, ink)
            for t in _wrap(p, val, w - indent, 14.5):
                p.text(x + indent, y + 13, t, 14.5, ink)
                y += 26
            y += 4 if kind == "n" else 14
    if y + 40 < bottom:                                      # 바닥글
        p.hline(x, y + 16, w, line)
        p.text(x, y + 40, "이 문서가 도움이 되었나요?  예 · 아니요", 12.5, sub, w=w)
    return y


def _browser(v):
    p, W, H = v.p, v.W, v.H
    d = v.dark
    strip, bar, omni, ink, sub, line = (("#1f2020", "#3c3c3c", "#282828", "#e3e3e3", "#bfbfbf", "#4a4a4a") if d else
                                        ("#d3e3fd", "#ffffff", "#e9eef6", "#1f1f1f", "#474747", "#e1e3e1"))
    y = 0
    if v.caption:
        p.fill(0, 0, W, 42, strip)
        bw = _caption_buttons(v, 38, ink)
        x = 8
        if W >= 520:
            p.box(x, 8, 28, 28, "#333537" if d else "#e9f0fd", r=9)
            p.chevron(x + 14, 22, ink, 4)
            x += 36
        tw = min(232, W - bw - x - (44 if W >= 340 else 4))
        if tw >= 36:
            p.box(x, 8, tw, 34, bar, r=10)
            p.fill(x, 30, tw, 12, bar)
            for cx, side in ((x - 8, 0), (x + tw, 1)):                  # 탭 아래의 바깥 굽이
                p.fill(cx, 34, 8, 8, bar)
                p.q.save()
                p.q.setClipRect(p.rect(cx, 34, 8, 8))
                p.circle(cx + (0 if side == 0 else 8), 34, 8, strip)
                p.q.restore()
            close = tw >= 100
            if tw >= 60:
                p.icon("browser", x + 10, 17, 16)
                p.text(x + 34, 25, v.name, 12, ink, w=tw - (64 if close else 40))
            if close:
                p.glyph(0xE8BB, x + tw - 18, 25, 8.5, ink)
            if W >= 340:
                p.glyph(0xE710, x + tw + 24, 24, 11, ink)
        y = 42
    if H - y >= 70:
        p.fill(0, y, W, 44, bar)
        cy = y + 21
        x = 22
        p.glyph(0xE72B, x, cy, 14, ink)
        if W >= 420:
            p.glyph(0xE72A, x + 36, cy, 14, "#6f6f6f" if d else "#a8a8a8")
            x += 36
        if W >= 300:
            p.glyph(0xE72C, x + 36, cy, 14, ink)
            x += 36
        x += 24
        rx = W - 8
        if W >= 300:
            for k in (-5, 0, 5):
                p.circle(W - 20, cy + k, 1.6, ink)
            rx = W - 40
        if W >= 520:
            p.circle(rx - 16, cy, 9, line="#a8c7fa" if d else "#0b57d0", lw=1.5)
            p.glyph(0xE77B, rx - 16, cy + .5, 11, "#a8c7fa" if d else "#0b57d0")
            rx -= 40
        ow = rx - x
        if ow >= 50:
            p.box(x, cy - 17, ow, 34, omni, r=17)
            p.circle(x + 18, cy, 12, "#3c3c3c" if d else "#ffffff")
            for dy, dx in ((-3, -2), (3, 2)):
                p.hline(x + 12, cy + dy, 12, sub, max(1, int(p.s)))
                p.circle(x + 18 + dx, cy + dy, 2.4, "#3c3c3c" if d else "#ffffff", sub, 1.3)
            room = ow - 40 - (36 if ow >= 200 else 10)
            used = p.text(x + 38, cy, "guide.example.kr", 14, ink, w=room)
            p.text(x + 38 + used, cy, "/office/spreadsheet-basics", 14, sub, w=room - used)
            if ow >= 200:
                p.glyph(0xE734, x + ow - 20, cy, 15, sub)
        y += 44
        p.hline(0, y - 1, W, line)
    sb = 15 if W >= 300 and H - y >= 80 else 0
    _page(v, 0, y, W - sb, H)
    if sb:
        _scrollbar(p, W - sb, y, H - y, .4, bg="#2c2c2c" if d else "#fafafa", thumb="#8a8a8a", w=sb)


# ───────────────────────── 코드 편집기 ─────────────────────────

CODE = '''"""월별 판매 자료를 읽어 요약표를 만든다."""
import csv
import logging
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

DATA_DIR = Path("data")
OUTPUT_DIR = Path("output")
TAX_RATE = 0.1

log = logging.getLogger(__name__)


@dataclass
class Record:
    """판매 기록 한 건."""
    month: str
    category: str
    quantity: int
    unit_price: int

    @property
    def amount(self) -> int:
        return self.quantity * self.unit_price

    @property
    def tax(self) -> int:
        return int(self.amount * TAX_RATE)


def read_records(path: Path) -> list[Record]:
    """CSV 파일을 읽어 기록 목록으로 바꾼다."""
    records = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        for line_no, row in enumerate(csv.DictReader(f), start=2):
            try:
                records.append(Record(
                    month=row["month"],
                    category=row["category"],
                    quantity=int(row["quantity"]),
                    unit_price=int(row["unit_price"]),
                ))
            except (KeyError, ValueError) as e:
                log.warning("%s %d행 건너뜀: %s", path.name, line_no, e)
    return records


def summarize(records: list[Record]) -> dict[str, int]:
    """분류별 합계를 구한다."""
    totals = defaultdict(int)
    for record in records:
        totals[record.category] += record.amount + record.tax
    return dict(sorted(totals.items(), key=lambda x: x[1], reverse=True))


def write_summary(totals: dict[str, int], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["category", "total"])
        for category, total in totals.items():
            writer.writerow([category, total])
        writer.writerow(["sum", sum(totals.values())])


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    files = sorted(DATA_DIR.glob("sales_*.csv"))
    if not files:
        log.error("입력 파일이 없습니다: %s", DATA_DIR)
        return 1

    records = []
    for path in files:
        records.extend(read_records(path))

    totals = summarize(records)
    write_summary(totals, OUTPUT_DIR / "summary.csv")
    log.info("파일 %d개, 기록 %d건 처리 완료", len(files), len(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''.split("\n")

_TOKEN = re.compile(r'(?P<c>#.*)|(?P<s>[rf]?"""[^"]*"""|[rf]?"[^"]*")|(?P<d>@\w+)|(?P<n>\b\d+(?:\.\d+)?\b)'
                    r'|(?P<k>\b(?:from|import|def|class|return|for|in|with|as|if|not|try|except|raise|lambda)\b)'
                    r'|(?P<f>\b\w+(?=\())|(?P<t>\b(?:int|str|list|dict|Path|Record|None|True|False)\b)'
                    r'|(?P<u>\b[A-Z][A-Z_]{2,}\b)|(?P<w>\w+)|(?P<o>\s+|.)')
_CODE_COLORS = {"c": "#6a9955", "s": "#ce9178", "d": "#dcdcaa", "n": "#b5cea8", "k": "#c586c0", "f": "#dcdcaa",
                "t": "#4ec9b0", "u": "#4fc1ff", "w": "#9cdcfe", "o": "#cccccc"}


def _tokens(line):
    out = []
    for m in _TOKEN.finditer(line):
        kind, t = m.lastgroup, m.group()
        color = _CODE_COLORS[kind]
        if t in ("def", "class", "lambda"):
            color = "#569cd6"
        out.append((t, color))
    return out


def _activity_icon(p, i, cx, cy, c):
    if i == 0:
        p.box(cx - 4, cy - 11, 14, 17, line=c, lw=1.5)
        p.box(cx - 10, cy - 5, 14, 17, "#181818", c, lw=1.5)
    elif i == 1:
        p.circle(cx + 2, cy - 2, 8, line=c, lw=1.6)
        p.path([(cx - 3.5, cy + 4), (cx - 10, cy + 11)], c, 1.6)
    elif i == 2:
        for x, y in ((-6, -8), (-6, 8), (7, -4)):
            p.circle(cx + x, cy + y, 3, line=c, lw=1.5)
        p.path([(cx - 6, cy - 5), (cx - 6, cy + 5)], c, 1.5)
        p.path([(cx + 7, cy - 1), (cx + 5, cy + 3), (cx - 6, cy + 5)], c, 1.5)
    elif i == 3:
        p.path([(cx - 2, cy - 10), (cx + 11, cy - 1), (cx + 3, cy + 5)], c, 1.5)
        p.path([(cx - 2, cy - 10), (cx - 2, cy - 3)], c, 1.5)
        p.circle(cx - 5, cy + 6, 4.5, line=c, lw=1.5)
        p.path([(cx - 12, cy + 6), (cx + 2, cy + 6)], c, 1.2)
    else:
        for x, y in ((-11, -7), (-11, 2), (-2, 2)):
            p.box(cx + x, cy + y, 9.5, 9.5, line=c, lw=1.5)
        p.box(cx + 2, cy - 11, 9.5, 9.5, line=c, lw=1.5)


def _vscode(v):
    p, W, H = v.p, v.W, v.H
    chrome, edit, ink, dim, line = "#181818", "#1f1f1f", "#cccccc", "#858585", "#2b2b2b"
    p.fill(0, 0, W, H, edit)
    fname = v.name
    project = "report_tool"
    y = 0
    if v.caption:
        p.fill(0, 0, W, 35, chrome)
        bw = _caption_buttons(v, 35, ink)
        x = 10
        if W >= 220:
            p.icon("vscode", x, 9, 17)
            x += 27
        cw = min(420, W * .32)
        limit = (W - cw) / 2 - 56 if W >= 640 else W - bw - 40
        menus = ("파일", "편집", "선택 영역", "보기", "이동", "실행", "터미널", "도움말")
        shown = 0
        for t in menus:
            tw = p.width(t, 13) + 16
            if x + tw > limit - (30 if shown < len(menus) - 1 else 0):
                break
            p.text(x + 8, 17.5, t, 13, ink)
            x, shown = x + tw, shown + 1
        if shown < len(menus) and x + 30 <= W - bw:
            p.glyph(0xE712 if shown else 0xE700, x + 14, 17.5, 14, ink)
            x += 30
        if W >= 640:
            cx = max((W - cw) / 2, x + 56)
            cw = min(cw, W - bw - cx - 16)
            p.glyph(0xE72B, cx - 40, 17.5, 12, ink)
            p.glyph(0xE72A, cx - 16, 17.5, 12, "#6a6a6a")
            p.box(cx, 7, cw, 22, "#242424", "#3c3c3c", r=6)
            tw = p.width(project, 12)
            p.glyph(0xE721, cx + (cw - tw) / 2 - 10, 18, 12, dim)
            p.text(cx + (cw - tw) / 2 + 4, 18, project, 12, ink, w=cw - 30)
            if W - bw - (cx + cw) >= 90:
                for i in range(3):
                    bx = W - bw - 78 + i * 28
                    p.box(bx, 11, 14, 13, line=ink)
                    if i == 0:
                        p.fill(bx + 1, 12, 4, 11, ink)
                    elif i == 1:
                        p.hline(bx, 19, 14, ink)
                    else:
                        p.vline(bx + 9, 11, 13, ink)
        p.hline(0, 34.4, W, line)
        y = 35
    status = H - 22 if H - y >= 90 else H
    x = 0
    if W >= 340:                                             # 활동 막대
        p.fill(0, y, 48, status - y, chrome)
        p.vline(47, y, status - y, line)
        for i in range(5):
            cy = y + 24 + i * 48
            if cy + 20 > status:
                break
            if i == 0:
                p.fill(0, cy - 24, 2, 48, "#0078d4")
            _activity_icon(p, i, 24, cy, "#d7d7d7" if i == 0 else dim)
        if status - y >= 360:
            p.circle(24, status - 72, 10, line=dim, lw=1.5)
            p.glyph(0xE77B, 24, status - 71.5, 12, dim)
            p.glyph(0xE713, 24, status - 24, 21, dim)
        x = 48
    if W >= 660:                                             # 탐색기
        sw = 240 if W >= 900 else 190
        p.fill(x, y, sw, status - y, chrome)
        p.vline(x + sw - 1, y, status - y, line)
        p.text(x + 20, y + 18, "탐색기", 11, ink)
        p.glyph(0xE712, x + sw - 22, y + 18, 14, ink)
        tree = [(0, "v", project.upper()), (1, ">", ".venv"), (1, "v", "data"), (2, "csv", "sales_10.csv"),
                (2, "csv", "sales_11.csv"), (2, "csv", "sales_12.csv"), (1, "v", "output"),
                (2, "csv", "summary.csv"), (1, "v", "src"), (2, "py", "__init__.py"), (2, "py", "config.py"),
                (2, "py", fname), (2, "py", "utils.py"), (1, ">", "tests"), (1, "txt", ".gitignore"),
                (1, "md", "README.md"), (1, "txt", "requirements.txt")]
        for i, (level, kind, t) in enumerate(tree):
            cy = y + 45 + i * 22
            if cy + 11 > status - 4:
                break
            ix = x + 8 + level * 10
            if t == fname:
                p.fill(x, cy - 11, sw - 1, 22, "#37373d")
            if kind in ("v", ">"):
                p.chevron(ix + 7, cy, ink, 3.5, "down" if kind == "v" else "right")
                p.text(ix + 18, cy, t, 11 if level == 0 else 13, ink, bold=level == 0, w=x + sw - ix - 26)
            else:
                mark, color = {"py": ("Py", "#519aba"), "csv": ("≡", "#89c563"), "md": ("M↓", "#519aba"),
                               "txt": ("≡", "#9aa0a6")}[kind]
                p.text(ix + 1, cy, mark, 10 if kind == "py" else 11, color, bold=True)
                p.text(ix + 20, cy, t, 13, ink, w=x + sw - ix - 28)
        for i, t in enumerate(("개요", "타임라인")):
            cy = status - 33 + i * 22
            if y + 45 + len(tree) * 22 < status - 56:
                p.hline(x, cy - 11, sw, line)
                p.chevron(x + 14, cy, ink, 3.5, "right")
                p.text(x + 24, cy, t, 11, ink, bold=True)
        x += sw
    top = y
    if status - top >= 120:                                  # 탭과 경로
        p.fill(x, top, W - x, 35, chrome)
        p.hline(x, top + 34.4, W - x, line)
        tx = x
        for i, t in enumerate((fname, "config.py", "utils.py")):
            tw = p.width(t, 13) + 70
            if i and tx + tw > W - 70:
                break
            tw = min(tw, W - tx)
            if i == 0:
                p.fill(tx, top, tw, 35, edit)
                p.fill(tx, top, tw, 1.5, "#0078d4")
            p.text(tx + 12, top + 18, "Py", 10, "#519aba", bold=True)
            p.text(tx + 34, top + 18, t, 13, "#ffffff" if i == 0 else "#9d9d9d", w=tw - 58)
            if i == 0:
                p.glyph(0xE8BB, tx + tw - 16, top + 18, 9, ink)
            tx += tw
            p.vline(tx, top, 35, line)
        if W - tx >= 80:
            p.path([(W - 62, top + 12), (W - 53, top + 17.5), (W - 62, top + 23)], ink, 1.2, None, True)
            p.glyph(0xE712, W - 22, top + 18, 14, ink)
        top += 35
        crumbs = x + 16
        for i, t in enumerate(("src", fname, "summarize")):
            tw = p.width(t, 12.5)
            if crumbs + tw > W - 16:
                break
            p.text(crumbs, top + 11, t, 12.5, "#9d9d9d")
            crumbs += tw + 18
            if i < 2:
                p.chevron(crumbs - 9, top + 11, "#9d9d9d", 3, "right")
        top += 22
    bottom = status
    if status - top >= 560:                                  # 아래 터미널 패널
        bottom = status - 190
        p.fill(x, bottom, W - x, 190, chrome)
        p.hline(x, bottom, W - x, line)
        tx = x + 20
        for i, t in enumerate(("문제", "출력", "디버그 콘솔", "터미널", "포트")):
            tw = p.width(t, 11.5)
            if tx + tw > W - 120:
                break
            p.text(tx, bottom + 18, t, 11.5, "#e7e7e7" if i == 3 else "#9d9d9d")
            if i == 3:
                p.hline(tx, bottom + 29, tw, "#0078d4", max(1, int(p.s)))
            tx += tw + 22
        p.glyph(0xE710, W - 68, bottom + 18, 12, ink)
        p.glyph(0xE8BB, W - 22, bottom + 18, 10, ink)
        prompt = f"PS C:\\work\\{project}> "
        for i, t in enumerate((prompt + f"python src\\{fname}", "INFO 파일 3개, 기록 1482건 처리 완료", prompt)):
            used = p.text(x + 20, bottom + 50 + i * 19, t, 13.5, ink, "mono", w=W - x - 40)
        p.box(x + 21 + used, bottom + 80, 7, 16, None, ink)
    # 편집기
    lh, size = 19, 14
    ew = W - x
    mini = 90 if ew >= 560 else 0
    sb = 14 if ew >= 220 else 0
    gutter = 62 if ew >= 360 else 40
    cw = p.width("0" * 20, size, "mono") / 20
    text_x = x + gutter
    avail = ew - gutter - mini - sb - 6
    lines = CODE
    n = max(0, int((bottom - top - 2) / lh))
    first = 0 if n >= 62 else max(0, min(32, len(CODE) - n))
    cur = next((i for i, t in enumerate(lines) if "totals[record.category]" in t), 0)
    cur = min(max(cur, first), first + max(n - 2, 0))
    for row in range(n):
        i = first + row
        if i >= len(lines):
            break
        cy = top + 2 + row * lh + lh / 2
        if i == cur:
            p.hline(text_x - 4, cy - lh / 2, avail + 4, "#303030")
            p.hline(text_x - 4, cy + lh / 2, avail + 4, "#303030")
        p.text(x, cy, str(i + 1), size, "#cccccc" if i == cur else "#6e7681", "mono", w=gutter - 22, align="r")
        t = lines[i]
        indent = len(t) - len(t.lstrip(" "))
        for k in range(0, indent, 4):
            if k * cw < avail:
                p.vline(text_x + k * cw, cy - lh / 2, lh, "#404040")
        col = 0
        for tok, color in _tokens(t):
            used = p.width(tok, size, "mono")
            if col + used > avail:                           # 화면 밖은 가로 스크롤 영역: 글자 단위까지만
                m = len(tok)
                while m and col + p.width(tok[:m], size, "mono") > avail:
                    m -= 1
                if m and not tok[:m].isspace():
                    p.text(text_x + col, cy, tok[:m], size, color, "mono")
                col = avail
                break
            if not tok.isspace():
                p.text(text_x + col, cy, tok, size, color, "mono")
            col += used
        if i == cur:
            p.vline(text_x + min(col, avail) + 1, cy - 9, 18, "#aeafad", max(1, int(p.s)))
    if mini:
        mx = W - sb - mini
        p.fill(mx - 2, top, mini + 2, bottom - top, edit)
        p.fill(mx, top + first * 2, mini, max(n, 1) * 2 if first * 2 + n * 2 < bottom - top else 0, "#2a2a2a")
        for i, t in enumerate(lines):
            my = top + i * 2
            if my + 2 > bottom:
                break
            col = 0
            for tok, color in _tokens(t):
                if not tok.isspace() and col < mini - 6:
                    c = QColor(color)
                    c.setAlpha(150)
                    p.fill(mx + 4 + col, my, min(len(tok), mini - 6 - col), 1.3, c)
                col += len(tok)
    if sb:
        p.vline(W - sb, top, bottom - top, "#2b2b2b")
        _scrollbar(p, W - sb + 1, top, bottom - top, min(.9, n / len(lines)), first / max(1, len(lines) - n),
                   edit, "#4a4a4a", sb - 1, False)
    if status < H:                                           # 상태 표시줄
        p.fill(0, status, W, 22, chrome)
        p.hline(0, status, W, line)
        cy = status + 11.5
        lx = 0
        if W >= 320:
            p.fill(0, status, 34, 22, "#0078d4")
            p.text(0, cy, "><", 11, "#ffffff", "mono", True, 34, "c")
            lx = 42
        if W >= 420:
            _activity_icon_branch(p, lx + 5, cy, ink)
            lx += 14 + p.text(lx + 13, cy, "main", 11.5, ink) + 14
            p.circle(lx + 6, cy, 5, line=ink)
            p.text(lx + 14, cy, "0", 11.5, ink)
            p.path([(lx + 30, cy - 5), (lx + 36, cy + 5), (lx + 24, cy + 5)], ink, 1, None, True)
            p.text(lx + 39, cy, "0", 11.5, ink)
            lx += 56
        rx = W - 10
        if W >= 560:
            p.glyph(0xEA8F, rx - 6, cy, 12, ink)
            rx -= 24
        for t in ("3.10 (.venv)", "Python", "CRLF", "UTF-8", "공백: 4", f"줄 {cur + 1}, 열 {len(lines[cur]) + 1}"):
            tw = p.width(t, 11.5)
            if rx - tw < lx + 8:
                break
            rx -= tw
            p.text(rx, cy, t, 11.5, ink)
            rx -= 16


def _activity_icon_branch(p, x, cy, c):
    for dx, dy in ((-3, -4), (-3, 4), (4, -3)):
        p.circle(x + dx, cy + dy, 1.8, line=c)
    p.path([(x - 3, cy - 2), (x - 3, cy + 2)], c, 1)
    p.path([(x + 4, cy - 1), (x + 3, cy + 1), (x - 3, cy + 2)], c, 1)


# ───────────────────────── 작업 표시줄 ─────────────────────────

def _taskbar(p, W, y, kind, dark, now):
    """Windows 11 작업 표시줄(48u)."""
    bg, ink, line, hi = (("#1c1c1c", "#ffffff", "#333333", "#333333") if dark else
                         ("#eef1f8", "#1a1a1a", "#d9dde6", "#fbfcfe"))
    p.fill(0, y, W, 48, bg)
    p.hline(0, y, W, line)
    cy = y + 24
    t = now
    clock = f"{'오전' if t.tm_hour < 12 else '오후'} {t.tm_hour % 12 or 12}:{t.tm_min:02d}"
    date = f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d}"
    rx = W
    if W >= 220:
        cw = max(p.width(clock, 12), p.width(date, 12))
        rx = W - 16 - cw
        p.text(rx, cy - 8, clock, 12, ink, w=cw, align="r")
        p.text(rx, cy + 9, date, 12, ink, w=cw, align="r")
    if W >= 520:
        p.glyph(0xE767, rx - 22, cy, 16, ink)
        p.glyph(0xE701, rx - 46, cy, 16, ink)
        rx -= 68
    if W >= 760:
        p.text(rx - 18, cy, "가", 13, ink, "ko")
        p.text(rx - 42, cy, "A", 13, ink)
        p.chevron(rx - 68, cy, ink, 4, "up")
        rx -= 82
    apps = ["start", "search", "tasks", "folder", "browser", "excel", "word", "notepad", "vscode"]
    search = 200 if W >= 1100 else 44
    fit = max(1, int((rx - 16 - search + 44 - 8) // 44))
    drop = ["tasks", "vscode", "notepad", "word", "excel", "browser", "folder", "search", "start"]
    for a in drop:
        if len(apps) <= fit:
            break
        if a != kind:
            apps.remove(a)
    total = sum(search if a == "search" else 44 for a in apps)
    x = max(4, min((W - total) / 2, rx - total - 8))
    for a in apps:
        w = search if a == "search" else 44
        cx = x + w / 2
        if a == kind:
            p.box(x + 2, y + 4, 40, 40, hi, line, r=5)
        if a == "start":
            for dx, dy in ((-10, -10), (.8, -10), (-10, .8), (.8, .8)):
                p.fill(cx + dx, cy + dy, 9.4, 9.4, "#0f7ce0")
        elif a == "search" and w > 44:
            p.box(x + 4, y + 8, w - 8, 32, hi, line, r=16)
            p.glyph(0xE721, x + 24, cy, 15, ink)
            p.text(x + 40, cy, "검색", 13, "#a0a0a0" if dark else "#5d5d5d")
        elif a == "search":
            p.glyph(0xE721, cx, cy, 20, ink)
        elif a == "tasks":
            p.box(cx - 10, cy - 10, 14, 14, "#8a8f98", r=2)
            p.box(cx - 4, cy - 4, 14, 14, ink if dark else "#3b3f46", r=2)
        elif a == "folder":
            p.box(cx - 12, cy - 10, 11, 8, "#e0a028", r=2)
            p.box(cx - 12, cy - 7, 24, 17, "#ffcf4a", r=2)
            p.fill(cx - 12, cy + 5, 24, 3, "#3a96dd")
        else:
            p.icon(a, cx - 12, cy - 12, 24)
        if a == kind:
            p.box(cx - 8, y + 43, 16, 3, "#4cc2ff" if dark else "#0067c0", r=1.5)
        elif a in ("folder", "browser"):
            p.box(cx - 3, y + 43, 6, 3, "#9aa0a8", r=1.5)
        x += w


_DRAW = {"excel": _excel, "word": _word, "notepad": _notepad, "browser": _browser, "vscode": _vscode}


# ───────────────────────── Windows 업데이트 ─────────────────────────
NEW_WINDOWS = getattr(sys, "getwindowsversion", lambda: None)() is None or sys.getwindowsversion().build >= 22000
UPDATE_BACK = "#000000" if NEW_WINDOWS else "#0078d7"
_RING = ((0.0, -110, None), (.433, 10, (.02, .33, .38, .77)), (1.2, 93, None), (1.617, 205, (.57, .17, .95, .75)),
         (2.017, 357, (0, .19, .07, .72)), (2.783, 439, None), (3.217, 585, (0, 0, .95, .37)))    # (초, 각도, 그 사이의 빠르기)
RING_LAP = 4.305


def update_percent(sec):
    """업데이트 화면이 뜬 지 sec 초일 때의 진행률. 갈수록 느려져서 끝나지 않는다."""
    return min(99, int(11 * math.log1p(max(0.0, sec) / 30)))


def _ease(c, x):
    """베지어 곡선 (0,0)-(c0,c1)-(c2,c3)-(1,1)에서 가로가 x 인 곳의 높이."""
    lo, hi = 0.0, 1.0
    for _ in range(18):
        t = (lo + hi) / 2
        if 3 * (1 - t) ** 2 * t * c[0] + 3 * (1 - t) * t * t * c[2] + t ** 3 < x:
            lo = t
        else:
            hi = t
    return 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t * t * c[3] + t ** 3


def _ring_angles(sec):
    """도는 점들의 각도(위쪽이 0, 시계 방향)."""
    for i in range(6):
        t = (sec % RING_LAP) - .167 * i
        if 0 <= t < _RING[-1][0]:
            j = next(j for j in range(1, len(_RING)) if t < _RING[j][0])
            (t0, a0, _), (t1, a1, c) = _RING[j - 1], _RING[j]
            f = (t - t0) / (t1 - t0)
            yield a0 + (a1 - a0) * (_ease(c, f) if c else f) - 6 * i


def _update_size(w, h, s):
    """작은 창에도 들어가게 줄인 배율."""
    return min(s, w / 380, h / 330)


def ring_rect(w, h, scale):
    """업데이트 화면에서 계속 움직이는 부분."""
    s = _update_size(w, h, scale)
    r = round(37 * s)
    return QRect(w // 2 - r, round(h * .5 - 86 * s) - r, 2 * r, 2 * r)


def paint_ring(q, w, h, scale, sec):
    """그 부분만 다시 그린다."""
    r = ring_rect(w, h, scale)
    s = _update_size(w, h, scale)
    q.fillRect(r, QColor(UPDATE_BACK))
    q.setRenderHint(QPainter.Antialiasing)
    q.setPen(Qt.NoPen)
    q.setBrush(QColor("#ffffff"))
    cx, cy, d = r.x() + r.width() / 2, r.y() + r.height() / 2, 3.4 * s
    for a in _ring_angles(sec):
        a = math.radians(a)
        q.drawEllipse(QPointF(cx + 30 * s * math.sin(a), cy - 30 * s * math.cos(a)), d, d)


def _update(q, w, h, scale, percent, sec):
    q.fillRect(0, 0, w, h, QColor(UPDATE_BACK))
    paint_ring(q, w, h, scale, sec)
    s = _update_size(w, h, scale)
    if NEW_WINDOWS:
        lines, end = ("업데이트가 진행 중입니다.", "%d%% 완료됨." % percent, "컴퓨터를 계속 켜 두세요."), ""
    else:
        lines, end = ("업데이트 작업 중 %d%% 완료" % percent, "PC를 끄지 마세요. 이 작업은 시간이 걸립니다."), "PC가 여러 번 다시 시작됩니다."
    q.setPen(QColor("#ffffff"))
    q.setFont(_font("ko", max(6, round(22 * s)))[0])
    y, step = h * .5 - 20 * s, 35 * s
    for t in lines:
        q.drawText(QRectF(0, y, w, step), Qt.AlignCenter, t)
        y += step
    if end and h > 480 * s:
        q.drawText(QRectF(0, h - 90 * s, w, step), Qt.AlignCenter, end)


def draw(kind, w, h, scale=1.0, name="", caption=True, taskbar=False, dark=False, now=None, percent=0, sec=1.0):
    """kind 프로그램 창을 w×h 물리 픽셀로 그린다(Format_RGB32).

    scale=DPI/96, name=문서 이름, caption=False 면 제목 줄 없이(진짜 제목 줄이 위에 남는 경우),
    taskbar=True 면 모니터 전체(최대화 창 + 작업 표시줄), now=시계에 보일 time.struct_time.
    업데이트 화면은 percent(진행률)와 sec(도는 점들의 시각)만 쓴다.
    """
    kind = kind if kind in LABELS else "excel"
    w, h, s = max(1, int(w)), max(1, int(h)), max(.5, float(scale))
    img = QImage(w, h, QImage.Format_RGB32)
    if kind == "update":
        q = QPainter(img)
        _update(q, w, h, s, percent, sec)
        q.end()
        return img
    img.fill(QColor("#ffffff"))
    q = QPainter(img)
    q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    p = Pen(q, s)
    bar = min(h, p.px(48)) if taskbar else 0
    name = " ".join((name or "").split())[:200] or DEFAULT_NAMES[kind]
    ext = EXT.get(kind, "")
    if ext and not name.lower().endswith(ext):
        name += ext
    q.save()
    q.setClipRect(0, 0, w, h - bar)
    now = now or time.localtime()
    _DRAW[kind](Win(p, w / s, (h - bar) / s, name, caption, taskbar, dark, now))
    q.restore()
    if not taskbar:                                          # 창 테두리 1픽셀
        edge = QColor("#3f3f3f" if kind == "vscode" or dark and kind in ("notepad", "browser") else "#a9a9a9")
        q.fillRect(0, 0, 1, h, edge)
        q.fillRect(w - 1, 0, 1, h, edge)
        q.fillRect(0, h - 1, w, 1, edge)
        if caption:
            q.fillRect(0, 0, w, 1, edge)
    else:
        _taskbar(p, w / s, (h - bar) / s, kind, dark, now)
    q.end()
    return img


class Painter:
    """위장 화면을 따로 도는 스레드에서 그린다. 그리는 데 수십 ms 걸려서, 가림막을 옮기는 스레드에서 그리면 그동안
    가림막이 늦게 따라간다."""
    KEEP = 48 * 1024 * 1024         # 그려 둔 그림을 이만큼까지만 들고 있는다(바이트). 지금 쓰는 것은 넘쳐도 버리지 않는다

    def __init__(self, done, log=print):
        self._done, self._log = done, log       # done(누구) = 부탁한 그림을 다 그렸다
        self._want = OrderedDict()              # 누구 -> (그림 이름, 그리는 함수). 가장 나중에 부탁한 것만
        self._got = OrderedDict()               # 그림 이름 -> QImage
        self._using = {}                        # 누구 -> 지금 쓰는 그림 이름
        self._cv = threading.Condition()
        self._thread = None

    def warm(self):
        """작은 그림을 하나 그려서 글꼴을 미리 읽어 둔다."""
        self.get(None, "warm", lambda: draw(DEFAULT, 400, 300))

    def get(self, who, key, make):
        """그려 둔 그림. 없으면 그려 달라고 해 두고 None."""
        with self._cv:
            if who is not None:
                self._using[who] = key
            im = self._got.get(key)
            if im is not None:
                self._got.move_to_end(key)
                self._want.pop(who, None)
            elif self._want.get(who, (None,))[0] != key:
                self._want[who] = (key, make)
                if self._thread is None:
                    self._thread = threading.Thread(target=self._run, name="wincover-decoy", daemon=True)
                    self._thread.start()
                self._cv.notify()
            return im

    def forget(self, who):
        """이제 위장 화면을 쓰지 않는다."""
        with self._cv:
            self._want.pop(who, None)
            if self._using.pop(who, None):
                self._trim()

    def _trim(self):
        using, size = set(self._using.values()), sum(i.sizeInBytes() for i in self._got.values())
        for k in [k for k in self._got if k not in using]:
            if size <= self.KEEP:
                break
            size -= self._got.pop(k).sizeInBytes()

    def _run(self):
        while True:
            with self._cv:
                while not self._want:
                    self._cv.wait()
                who, (key, make) = next(iter(self._want.items()))
            try:
                im = make()
            except Exception:
                self._log("decoy error\n" + traceback.format_exc())
                im = None
            with self._cv:
                if self._want.get(who, (None,))[0] == key:
                    del self._want[who]
                if im is not None:
                    self._got[key] = im
                    self._trim()
            if im is not None:
                self._done(who)
