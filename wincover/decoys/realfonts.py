# -*- coding: utf-8 -*-
"""전체 화면 위장이 진짜 화면의 글꼴로 글을 쓰는 도구.

글 모양(STYLES)은 글꼴 몇 개의 차례다. 글자마다 앞에서부터 그 글자가 있는 첫 글꼴을 쓴다.
부팅 화면 글꼴은 파일에서 QRawFont 로만 읽는다(addApplicationFont 로 등록하면 프로그램의 Segoe UI 가 바뀐다).
"""
import os
import threading

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QPainter, QPainterPath, QRawFont

from .base import NEW_WINDOWS

BOOT_DIR = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "Boot", "Fonts")

_local = threading.local()      # QRawFont 는 만든 스레드에서만 쓸 수 있다


def _cached(key, make):
    cache = getattr(_local, "cache", None)
    if cache is None or len(cache) > 1500:
        cache = _local.cache = {}
    if key not in cache:
        cache[key] = make()
    return cache[key]


def _fill(q, path, color):
    """윤곽선을 칠한다: ClearType 이 켜진 PC 에서도 색 번짐 없이 회색 계조로만 나온다."""
    q.save()
    q.setRenderHint(QPainter.Antialiasing)
    q.fillPath(path, color)
    q.restore()


def _installed(names):
    """names 가운데 이 PC 에 있는 첫 글꼴. 없으면 마지막 이름."""
    have = _cached("families", lambda: set(QFontDatabase.families()))
    return next((n for n in names if n in have), names[-1])


class _Family:
    """설치된 글꼴 하나(힌팅 없이)."""

    def __init__(self, names, px, weight, last):
        f = QFont(_installed(names))
        f.setPixelSize(px)
        f.setWeight(weight)
        f.setHintingPreference(QFont.PreferNoHinting)
        if not last:        # 맨 뒤 글꼴은 없는 글자를 Qt 가 다른 글꼴에서 찾게 둔다(네모로 나오지 않게)
            f.setStyleStrategy(QFont.NoFontMerging)
        self.font, self.metrics = f, QFontMetricsF(f)

    def has(self, c):
        return self.metrics.inFontUcs4(ord(c))

    def width(self, t):
        return self.metrics.horizontalAdvance(t)

    def draw(self, q, x, y, t, c):
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        path.addText(x, y, self.font, t)
        _fill(q, path, c)


class _File:
    """글꼴 파일 하나."""

    def __init__(self, raw):
        self.raw, self.glyphs = raw, {}

    def _glyph(self, c):
        """(윤곽선, 너비). 없는 글자면 None."""
        if c not in self.glyphs:
            ix = self.raw.glyphIndexesForString(c)
            self.glyphs[c] = None
            if len(ix) == 1 and ix[0]:
                self.glyphs[c] = self.raw.pathForGlyph(ix[0]), self.raw.advancesForGlyphIndexes(ix)[0].x()
        return self.glyphs[c]

    def has(self, c):
        return self._glyph(c) is not None

    def width(self, t):
        return sum(self._glyph(c)[1] for c in t)

    def draw(self, q, x, y, t, c):
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        for ch in t:
            outline, advance = self._glyph(ch)
            path.addPath(outline.translated(x, y))
            x += advance
        _fill(q, path, c)


def _file(name, px):
    """부팅 화면 글꼴. 없거나 읽을 수 없으면 None."""
    path = os.path.join(BOOT_DIR, name)

    def make():
        if not os.path.isfile(path):
            return None
        raw = QRawFont(path, px, QFont.PreferNoHinting)
        return _File(raw) if raw.isValid() else None
    return _cached(("file", path, px), make)


def _fam(*names, weight=QFont.Normal):
    return names, weight


_SEMILIGHT = _fam("Segoe UI Variable Display Semilight", "Segoe UI Semilight", "Segoe UI", weight=QFont.Weight(350))
_KO_SEMILIGHT = _fam("Malgun Gothic Semilight", "Malgun Gothic", weight=QFont.Light)
_DISPLAY_BOLD = _fam("Segoe UI Variable Display Semibold", "Segoe UI Semibold", "Segoe UI", weight=QFont.DemiBold)

# 이름 -> 글꼴 차례. 글자열은 부팅 글꼴 파일 이름
STYLES = {
    "boot": ("malgun_boot.ttf", _fam("Malgun Gothic")),                     # 부팅 환경의 글
    "face": ("segoe_slboot.ttf", _fam("Segoe UI Semilight", "Segoe UI", weight=QFont.Weight(350))),
    "logon": (_SEMILIGHT, _KO_SEMILIGHT),                                   # 업데이트 화면
    "clock": (_DISPLAY_BOLD,) if NEW_WINDOWS else (_fam("Segoe UI Light", "Segoe UI", weight=QFont.Light),),
    "date": (_DISPLAY_BOLD, _fam("Malgun Gothic", weight=QFont.Bold)) if NEW_WINDOWS else
            (_fam("Segoe UI Semilight", "Segoe UI", weight=QFont.Weight(350)), _KO_SEMILIGHT)}


def _sources(style, px):
    def make():
        chain = STYLES[style]
        out = []
        for i, s in enumerate(chain):
            if isinstance(s, str):
                src = _file(s, px)
            else:
                src = _Family(s[0], px, s[1], i == len(chain) - 1)
            if src is not None:
                out.append(src)
        return out
    return _cached(("style", style, px, BOOT_DIR), make)


def _runs(style, t, px):
    """t 를 [(글꼴, 글)]로 나눈다."""
    sources = _sources(style, px)
    out = []
    for c in t:
        src = next((s for s in sources if s.has(c)), sources[-1])
        if out and out[-1][0] is src:
            out[-1][1] += c
        else:
            out.append([src, c])
    return out


def width(style, t, px):
    return sum(src.width(s) for src, s in _runs(style, t, px))


def wrap(style, t, px, room):
    """띄어쓰기에서 줄바꿈(긴 낱말은 글자에서). px, room 은 물리 픽셀."""
    lines, cur = [], ""
    for word in t.split(" "):
        trial = word if not cur else cur + " " + word
        if width(style, trial, px) <= room:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = word
        while len(cur) > 1 and width(style, cur, px) > room:
            n = len(cur) - 1
            while n > 1 and width(style, cur[:n], px) > room:
                n -= 1
            lines.append(cur[:n])
            cur = cur[n:]
    lines.append(cur)
    return lines


def text(p, x, cy, t, size, c, style, w=None, align="l"):
    """Pen.text 와 같은 자리(u)에 style 의 글꼴로 한 줄."""
    px = max(1, p.px(size))
    tw = width(style, t, px)
    if w is not None:
        if w <= 0:
            return
        if tw > w * p.s + .5:
            n = len(t) - 1
            while n > 0 and width(style, t[:n] + "…", px) > w * p.s:
                n -= 1
            if not n:
                return
            t = t[:n] + "…"
            tw = width(style, t, px)
    left = x * p.s
    if align != "l":
        room = (w * p.s if w is not None else 0) - tw
        left += room / 2 if align == "c" else room
    left, base = round(left), round(cy * p.s + px * .36)
    color = QColor(c)
    for src, s in _runs(style, t, px):
        src.draw(p.q, left, base, s, color)
        left += src.width(s)


# ───────────────────────── 비트맵 글자 ─────────────────────────

def bitmap_font(px, mono=False):
    """글꼴에 든 비트맵 글자(굴림·굴림체)를 계조 없이 쓰는 QFont."""
    def make():
        f = QFont(_installed(("GulimChe", "DotumChe", "Malgun Gothic") if mono else ("Gulim", "Dotum", "Malgun Gothic")))
        f.setPixelSize(px)
        f.setHintingPreference(QFont.PreferFullHinting)
        f.setStyleStrategy(QFont.NoAntialias | QFont.PreferBitmap)
        return f
    return _cached(("bitmap", px, mono), make)


def enlarge(q, small, x, y, w, h):
    """작게 그린 그림을 물리 픽셀 네모에. 키울 때는 점이 또렷하게, 줄여야 할 때만 부드럽게."""
    q.save()
    q.setRenderHint(QPainter.SmoothPixmapTransform, w < small.width() or h < small.height())
    q.drawImage(QRect(x, y, w, h), small)
    q.restore()
