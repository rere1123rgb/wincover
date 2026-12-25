# -*- coding: utf-8 -*-
"""위장 화면을 그리는 도구: 붓(Pen), 글꼴, 프로그램 아이콘, 창 공통 부분.

좌표는 96 DPI 단위(u)이고 그릴 때 배율을 곱해 물리 픽셀에 맞춘다. 작업 스레드에서 부르므로
QImage·QPainter·QFont 만 쓴다(QPixmap·QWidget 없음).
"""
import datetime
import functools
import math
import sys
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter, QPainterPath, QPen

from ..config import asset_path

NEW_WINDOWS = getattr(sys, "getwindowsversion", lambda: None)() is None or sys.getwindowsversion().build >= 22000
FAMILIES = {"ui": "Segoe UI", "ko": "Malgun Gothic", "mono": "Consolas", "emoji": "Segoe UI Emoji", "sign": "Segoe UI Symbol",
            "any": "Malgun Gothic"}


_local = threading.local()
_icon_family = []
_where = {}
_photos = {}


def _icon_font():
    """기호 글꼴 이름(11 은 Fluent, 10 은 MDL2)."""
    if not _icon_family:
        have = set(QFontDatabase.families())
        want = ("Segoe Fluent Icons", "Segoe MDL2 Assets")
        _icon_family.append(next((f for f in want if f in have), "Segoe UI Symbol"))
    return _icon_family[0]


def font_of(fam, px, bold=False, italic=False):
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
            f = _where[fam, c] = next((k for k in (fam, "ko", "emoji", "sign") if font_of(k, 16)[1].inFontUcs4(ord(c))), "any")
        if out and out[-1][0] == f:
            out[-1][1] += c
        else:
            out.append([f, c])
    return out


def width_of(t, fam, px, bold=False, italic=False):
    return sum(font_of(f, px, bold, italic)[1].horizontalAdvance(s) for f, s in _parts(fam, t))


def elide(t, room, fam, px, bold=False, italic=False):
    """room 에 들어가게 뒤를 … 로 줄인다."""
    n = min(len(t) - 1, int(len(t) * room / max(1.0, width_of(t, fam, px, bold, italic))) + 3)
    while n > 0 and width_of(t[:n] + "…", fam, px, bold, italic) > room:
        n -= 1
    return t[:n] + "…" if n > 0 else ""


def photo(name):
    """assets/photos 의 사진. 없으면 None."""
    if name not in _photos:
        im = QImage(asset_path("assets/photos/%s.jpg" % name))
        _photos[name] = None if im.isNull() else im.convertToFormat(QImage.Format_RGB32)
    return _photos[name]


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

    def photo(self, name, x, y, w, h, at=(.5, .5)):
        """사진을 칸에 꽉 차게. 넘치는 쪽은 at(가로, 세로 0~1) 쪽을 남기고 자른다. 사진이 없으면 False."""
        im, rc = photo(name), self.rect(x, y, w, h)
        if im is None or rc.isEmpty():
            return False
        k = max(rc.width() / im.width(), rc.height() / im.height())
        sw, sh = rc.width() / k, rc.height() / k
        self.q.drawImage(rc, im, QRectF((im.width() - sw) * at[0], (im.height() - sh) * at[1], sw, sh))
        return True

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
        return width_of(t, fam, self.px(size), bold, italic) / self.s

    def text(self, x, cy, t, size=12, c="#222222", fam="ui", bold=False, w=None, align="l", italic=False):
        """세로 가운데가 cy 인 한 줄. w 를 주면 넘칠 때 … 로 줄이고 그 안에서 정렬한다. 그린 너비를 돌려준다."""
        look = fam, self.px(size), bold, italic
        tw = width_of(t, *look)
        if w is not None:
            if w <= 0:
                return 0
            if tw > w * self.s + .5:
                t = elide(t, w * self.s, *look)
                tw = width_of(t, *look)
        left = x * self.s
        if align != "l":
            room = (w * self.s if w is not None else 0) - tw
            left += room / 2 if align == "c" else room
        self.q.setPen(QColor(c))
        x, y = round(left), round(cy * self.s + self.px(size) * .36)
        for part, s in _parts(fam, t):
            f, m = font_of(part, *look[1:])
            self.q.setFont(f)
            self.q.drawText(QPointF(x, y), s)
            x += m.horizontalAdvance(s)
        return tw / self.s

    def glyph(self, code, cx, cy, size=16, c="#333333"):
        """기호 글꼴의 글자 하나를 가운데에."""
        f = font_of("icon", self.px(size))[0]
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


ICONS = {}          # 이름표 -> 아이콘을 32×32 칸에 그리는 함수(p). 화면을 그리는 모듈마다 자기 것을 넣는다


def icon(kind, size):
    """제목 줄과 작업 표시줄에 쓰는 작은 프로그램 아이콘."""
    size = max(1, int(size))
    im = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    q = QPainter(im)
    q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    ICONS[kind](Pen(q, size / 32.0))
    q.end()
    return im


# ───────────────────────── 날짜 ─────────────────────────

_FIXED = {(1, 1): "신정", (3, 1): "삼일절", (5, 1): "노동절", (5, 5): "어린이날", (6, 6): "현충일", (7, 17): "제헌절",
          (8, 15): "광복절", (10, 3): "개천절", (10, 9): "한글날", (12, 25): "성탄절"}
_SINCE_2026 = ("노동절", "제헌절")
_NO_SPARE = ("신정", "현충일")          # 대체공휴일이 없는 날
# 해마다 (설날, 부처님오신날, 추석)의 양력 월일
_LUNAR = {2025: (129, 505, 1006), 2026: (217, 524, 925), 2027: (207, 513, 915), 2028: (127, 502, 1003),
          2029: (213, 520, 922), 2030: (203, 509, 912), 2031: (123, 528, 1001), 2032: (211, 516, 919),
          2033: (131, 506, 908), 2034: (219, 525, 927), 2035: (208, 515, 916), 2036: (128, 503, 1004),
          2037: (215, 522, 924), 2038: (204, 511, 913), 2039: (124, 430, 1002), 2040: (212, 518, 921)}


@functools.lru_cache(maxsize=None)
def _holidays(year):
    """그해의 {날짜: 공휴일 이름}. 임시공휴일과 선거일은 없다."""
    days = {}
    seollal, buddha, chuseok = (datetime.date(year, *divmod(n, 100)) if n else None
                                for n in _LUNAR.get(year, (0, 0, 0)))
    for day, name in ((seollal, "설날"), (chuseok, "추석")):
        if day:
            for k in (-1, 0, 1):
                days.setdefault(day + datetime.timedelta(days=k), []).append(name + (" 연휴" if k else ""))
    for (m, d), name in _FIXED.items():
        if year >= 2026 or name not in _SINCE_2026:
            days.setdefault(datetime.date(year, m, d), []).append(name)
    if buddha:
        days.setdefault(buddha, []).append("부처님오신날")
    out = {day: names[0] for day, names in days.items()}
    for day, names in sorted(days.items()):
        # 설날·추석은 일요일, 나머지는 주말에 걸리거나, 다른 공휴일과 겹치면 다음 평일도 쉰다
        rest = 6 if names[0].startswith(("설날", "추석")) else 5
        if names[0] not in _NO_SPARE and (day.weekday() >= rest or len(names) > 1):
            spare = day + datetime.timedelta(days=1)
            while spare.weekday() >= 5 or spare in out:
                spare += datetime.timedelta(days=1)
            out[spare] = "대체공휴일"
    return out


def holiday(day):
    """그날(date)의 공휴일 이름. 공휴일이 아니면 ""."""
    return _holidays(day.year).get(day, "")


def workday(day):
    """그날이나 그 앞의 가장 가까운 평일."""
    while day.weekday() >= 5 or holiday(day):
        day -= datetime.timedelta(days=1)
    return day


# 그날 일이 끝나는 시각. 시계가 여기에 닿기 전에는 지난 평일의 것을 보인다
SWITCH = {"messenger": (15, 12), "mail": (10, 42), "approval": (13, 10), "erp": (15, 42), "explorer": (9, 2)}


def done_day(now, kind):
    """kind 화면에 보일 날: 일이 다 끝난 마지막 평일(시계보다 늦은 시각이 보이지 않게)."""
    day = datetime.date(now.tm_year, now.tm_mon, now.tm_mday)
    return workday(day - datetime.timedelta(days=(now.tm_hour, now.tm_min) < SWITCH[kind]))


# ───────────────────────── 창 공통 ─────────────────────────

class Win:
    """그릴 창 하나: 크기(u), 이름, 제목 줄을 그리는가, 최대화했는가, 어두운 모드인가, 시계(struct_time),
    장면 번호, 뜬 지 몇 초인가, 처음 뜬 때(time.time(), 모르면 None)."""

    def __init__(self, p, W, H, name="", caption=True, maximized=False, dark=False, now=None, step=0, sec=0.0,
                 born=None):
        self.p, self.W, self.H, self.name, self.caption = p, W, H, name, caption
        self.max, self.dark, self.now, self.step, self.sec = maximized, dark, now, step, sec
        self.born = born
        self.place, self.idle = None, False         # 다른 화면의 뒤에 깔리는 탐색기: 보일 폴더(work.explorer), 맨 앞 창이 아닌가

    def start(self, length):
        """장면 0 이 시작한 때(정수 초). length = 장면 하나의 길이(초). 지난 장면들의 시각이 시계를 넘지 않는다."""
        t = time.mktime(self.now) - self.step * length
        return int(t if self.born is None else min(math.floor(self.born), t))


def caption_buttons(v, h, c, y=0):
    """최소화·최대화·닫기. 차지한 너비를 돌려준다."""
    p = v.p
    bw = 46 if v.W >= 240 else 36
    for i, code in enumerate((0xE921, 0xE923 if v.max else 0xE922, 0xE8BB)):
        p.glyph(code, v.W - bw * (3 - i) + bw / 2, y + h / 2, 10, c)
    return bw * 3


def scrollbar(p, x, y, h, frac=.3, pos=0.0, bg="#f1f1f1", thumb="#8a8a8a", w=16, arrows=True):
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


def wrap(p, t, width, size, fam="ui", bold=False):
    """띄어쓰기에서 줄바꿈(긴 낱말은 글자에서)."""
    def fits(s):
        return width_of(s, fam, p.px(size), bold) <= room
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
