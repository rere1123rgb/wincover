# -*- coding: utf-8 -*-
"""창가리기 아이콘과, 그 대신 쓸 그림: 어느 프로그램에나 있을 법한 아이콘 몇 가지, 사용자가 고른 파일의 아이콘.

그림은 QImage 로 주고받는다. 작은 크기에서도 또렷하도록 자리를 화소에 맞추고, 테두리는 큰 도형 위에 작은 도형을 덮어 그린다.
"""
import ctypes
import ctypes.wintypes as wt
import functools
import math
import os
import struct

from PySide6.QtCore import QBuffer, QByteArray, QFileInfo, QIODevice, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPainterPath, QPixmap

from PIL import Image

from . import iconart
from .config import asset_path

KINDS = (("memo", "메모"), ("doc", "문서"), ("folder", "폴더"), ("calc", "계산기"), ("calendar", "달력"), ("gear", "설정"),
         ("window", "빈 창"), ("none", "없음"))
SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
FILE_TYPES = "*.exe *.dll *.lnk *.ico *.png *.jpg *.jpeg *.bmp *.webp"


# ------------------------------------------------------------------ 그리기
class _Sheet:
    """n×n 그림판. 자리는 0~1 로 적고, 화소에 맞춰 그린다."""

    def __init__(self, n):
        self.n = n
        self.im = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
        self.im.fill(Qt.transparent)
        self.p = QPainter(self.im)
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setPen(Qt.NoPen)
        self.line = max(1, int(n * .045 + .3))  # 테두리·글줄의 굵기(화소)

    def at(self, v):
        return round(v * self.n)

    def rect(self, x0, y0, x1, y1, inset=0):
        x, y = self.at(x0) + inset, self.at(y0) + inset
        return QRectF(x, y, max(1, self.at(x1) - inset - x), max(1, self.at(y1) - inset - y))

    def box(self, r, color, radius=0.0):
        self.p.setBrush(QColor(color))
        self.p.drawRoundedRect(r, radius * self.n, radius * self.n)

    def shape(self, points, color):
        path = QPainterPath(QPointF(*points[0]))
        for q in points[1:]:
            path.lineTo(QPointF(*q))
        path.closeSubpath()
        self.p.setBrush(QColor(color))
        self.p.drawPath(path)

    def lines(self, x0, x1, ys, color):
        for y in ys:
            r = self.rect(x0, y, x1, y)
            r.setHeight(self.line)
            self.box(r, color)


def _memo(s):
    r = s.rect(.13, .06, .87, .94)
    s.box(r, "#C98B1E", .11)
    inner = r.adjusted(s.line, s.line, -s.line, -s.line)
    s.box(inner, "#FFF2C2", .07)
    clip = QPainterPath()
    clip.addRoundedRect(r, .11 * s.n, .11 * s.n)
    s.p.save()
    s.p.setClipPath(clip)
    s.box(s.rect(.13, .06, .87, .27), "#F0A336")
    s.p.restore()
    s.lines(.29, .71, (.44, .64) if s.n <= 20 else (.42, .56, .70), "#CDA962")


def _doc(s):
    def page(d, color):
        x0, y0, x1, y1, f = s.at(.17) + d, s.at(.05) + d, s.at(.83) - d, s.at(.95) - d, s.at(.27) - d * .4
        s.shape([(x0, y0), (x1 - f, y0), (x1, y0 + f), (x1, y1), (x0, y1)], color)
        return x1, y0, f
    page(0, "#7E8DA5")
    x, y, f = page(s.line, "#FFFFFF")
    s.shape([(x - f, y), (x, y + f), (x - f, y + f)], "#C9D4E3")
    if s.n <= 20:
        s.lines(.33, .67, (.50, .70), "#9FB0C7")
    else:
        s.lines(.31, .52, (.35,), "#3F7FD9")
        s.lines(.31, .69, (.50, .63, .76), "#A9B7CA")


def _folder(s):
    n = s.n
    x0, x1, y0, y1, r = s.at(.05), s.at(.95), s.at(.15), s.at(.86), n * .07
    back = QPainterPath()
    back.addRoundedRect(QRectF(x0, y0, s.at(.45) - x0, s.at(.45) - y0), r, r)
    back.addRoundedRect(QRectF(x0, s.at(.24), x1 - x0, y1 - s.at(.24)), r, r)
    back.setFillRule(Qt.WindingFill)
    s.p.setBrush(QColor("#DB9A2B"))
    s.p.drawPath(back)
    s.box(QRectF(x0, s.at(.35), x1 - x0, y1 - s.at(.35)), "#FFCE5E", .07)


def _calc(s):
    s.box(s.rect(.15, .05, .85, .95), "#465266", .11)
    s.box(s.rect(.27, .17, .73, .35), "#DDE8F4", .03)
    rows = 2 if s.n <= 20 else 3
    top, bottom, left, right = s.at(.45), s.at(.85), s.at(.27), s.at(.73)
    gap = max(1, round(s.n * .06))
    w, h = (right - left - 2 * gap) // 3, (bottom - top - (rows - 1) * gap) // rows
    for i in range(3):
        for j in range(rows):
            x, y = round(left + i * (right - left - w) / 2), round(top + j * (bottom - top - h) / (rows - 1))
            s.box(QRectF(x, y, w, h), "#F2A33A" if i == 2 else "#A9B6C9", .015)


def _calendar(s):
    r = s.rect(.07, .13, .93, .93)
    s.box(r, "#8292A9", .11)
    s.box(r.adjusted(s.line, s.line, -s.line, -s.line), "#FFFFFF", .07)
    clip = QPainterPath()
    clip.addRoundedRect(r, .11 * s.n, .11 * s.n)
    s.p.save()
    s.p.setClipPath(clip)
    s.box(s.rect(.07, .13, .93, .37), "#3B9C8C")
    s.p.restore()
    for x in (.29, .71):
        q = s.rect(x, .05, x, .25)
        q.setWidth(max(2, round(s.n * .08)))
        q.moveLeft(round(x * s.n - q.width() / 2))
        s.box(q, "#4D5D74", .04)
    cols, rows = (3, 2) if s.n <= 20 else (4, 3)
    d, x0, x1, y0, y1 = max(2, int(s.n * .1)), s.at(.20), s.at(.80), s.at(.47), s.at(.83)
    for i in range(cols):
        for j in range(rows):
            x, y = round(x0 + (x1 - x0 - d) * i / (cols - 1)), round(y0 + (y1 - y0 - d) * j / (rows - 1))
            s.box(QRectF(x, y, d, d), "#3B9C8C" if (i, j) == (cols - 2, 1) else "#B9C5D5", .02)


def _gear(s):
    n, teeth = s.n, 8
    path, c = QPainterPath(), n / 2
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for da, r in ((-.27, .355), (-.17, .475), (.17, .475), (.27, .355)):
            q = QPointF(c + n * r * math.sin(a + da), c - n * r * math.cos(a + da))
            path.lineTo(q) if path.elementCount() else path.moveTo(q)
    path.closeSubpath()
    hole = QPainterPath()
    hole.addEllipse(QPointF(c, c), n * .165, n * .165)
    s.p.setBrush(QColor("#5C80B5"))
    s.p.drawPath(path.subtracted(hole))


def _window(s):
    r = s.rect(.05, .13, .95, .87)
    s.box(r, "#7E8DA5", .08)
    s.box(r.adjusted(s.line, s.line, -s.line, -s.line), "#FFFFFF", .04)
    bar = s.rect(.05, .13, .95, .36, s.line)
    s.box(bar, "#6C9BE0")


_DRAW = {"memo": _memo, "doc": _doc, "folder": _folder, "calc": _calc, "calendar": _calendar, "gear": _gear,
         "window": _window, "none": lambda s: None}


def draw(kind, n):
    paint, s = _DRAW[kind], _Sheet(n)
    paint(s)
    s.p.end()
    return s.im


def faded(im):
    """트레이에서 '꺼짐': 색을 빼고 옅은 회색 쪽으로(밝은 작업 표시줄에서도 어두운 곳에서도 보이게)."""
    im = im.convertToFormat(QImage.Format_ARGB32)
    gray = im.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32)
    gray.setAlphaChannel(im.convertToFormat(QImage.Format_Alpha8))
    out = QImage(im.size(), QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setOpacity(.72)
    p.drawImage(0, 0, gray)
    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    p.fillRect(out.rect(), QColor(150, 156, 166, 150))
    p.end()
    return out


def dot(n, on):
    """아이콘을 없앴을 때 트레이에 남기는 작은 점(누를 곳은 있어야 한다)."""
    s = _Sheet(n)
    c = QColor("#8792A2")
    c.setAlphaF(1.0 if on else .45)
    s.p.setBrush(c)
    s.p.drawEllipse(QPointF(n / 2, n / 2), n * .13, n * .13)
    s.p.end()
    return s.im


# ------------------------------------------------------------------ QIcon 으로
def to_icon(images):
    ic = QIcon()
    for im in images:
        ic.addPixmap(QPixmap.fromImage(im))
    return ic


@functools.lru_cache(None)
def make_icon(on):
    """창가리기 아이콘. 켜짐=파랑, 꺼짐=회색. 여러 크기를 한 QIcon 에 담는다."""
    sizes = (16, 20, 24, 32, 48, 64, 128, 256)
    try:
        with Image.open(asset_path("assets/" + ("wincover.ico" if on else "wincover_off.ico"))) as f:       # iconart 로 그려 둔 것
            ims = [f.ico.getimage((n, n)).convert("RGBA") for n in sizes]
    except OSError:
        ims = [iconart.draw(n, on) for n in sizes]          # 그리는 데는 0.2초가 걸린다
    return to_icon([QImage(im.tobytes("raw", "BGRA"), *im.size, im.width * 4, QImage.Format_ARGB32).copy() for im in ims])


# ------------------------------------------------------------------ 파일에서
_SHGFI_ICONLOCATION = 0x1000


class _FileInfo(ctypes.Structure):
    _fields_ = [("hIcon", wt.HICON), ("iIcon", ctypes.c_int), ("attrs", wt.DWORD), ("name", wt.WCHAR * 260), ("type", wt.WCHAR * 80)]


def _sources(path):
    """아이콘이 들어 있을 (파일, 번호)들. 바로 가기는 따로 정한 아이콘이 먼저고, 없으면 가리키는 프로그램의 것."""
    if not path.lower().endswith(".lnk"):
        return [(path, 0)]
    info, shell = _FileInfo(), ctypes.windll.shell32
    shell.SHGetFileInfoW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.c_void_p, wt.UINT, wt.UINT]
    shell.SHGetFileInfoW.restype = ctypes.c_size_t
    shell.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info), _SHGFI_ICONLOCATION)
    return [s for s in ((os.path.expandvars(info.name), info.iIcon), (QFileInfo(path).symLinkTarget(), 0)) if s[0]]


def _extract(path, index, n):
    """실행 파일·아이콘 파일에 든 아이콘을 n 화소로."""
    user = ctypes.windll.user32
    user.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.HICON),
                                          ctypes.POINTER(wt.UINT), wt.UINT, wt.UINT]
    user.DestroyIcon.argtypes = [wt.HICON]
    h, i = wt.HICON(), wt.UINT()
    if user.PrivateExtractIconsW(path, index, n, n, ctypes.byref(h), ctypes.byref(i), 1, 0) != 1 or not h.value:
        return None
    im = QImage.fromHICON(h.value)
    user.DestroyIcon(h)
    return None if im.isNull() else im


def _picture(path):
    """그림 파일. 정사각형이 아니면 투명한 바탕 가운데에 놓는다."""
    rd = QImageReader(path)
    rd.setAutoTransform(True)
    size = rd.size()
    if size.isValid() and max(size.width(), size.height()) > 512:
        rd.setScaledSize(size.scaled(512, 512, Qt.KeepAspectRatio))
    im = rd.read()
    if im.isNull():
        return None
    n = max(im.width(), im.height())
    out = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawImage((n - im.width()) // 2, (n - im.height()) // 2, im)
    p.end()
    return out


def read(path):
    """고른 파일의 아이콘을 크기마다 하나씩. 아이콘이 없거나 읽지 못하면 빈 목록."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".exe", ".dll", ".lnk", ".ico"):
        for src in _sources(path):
            ims = [im for im in (_extract(*src, n) for n in SIZES) if im is not None]
            if ims:
                return ims
    im = _picture(path) if ext not in (".exe", ".dll", ".lnk") else None
    return [im.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation) for n in SIZES] if im is not None else []


def ico(images):
    """여러 크기의 그림을 .ico 한 파일로 묶은 내용(bytes)."""
    blobs = []
    for im in images:
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        im.save(buf, "PNG")
        blobs.append(data.data())
    head, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for im, b in zip(images, blobs):
        head += struct.pack("<BBBBHHII", im.width() % 256, im.height() % 256, 0, 0, 1, 32, len(b), at)
        at += len(b)
    return head + b"".join(blobs)


def load(path):
    """저장해 둔 .ico 의 그림들. 없거나 깨졌으면 빈 목록."""
    ic = QIcon(path)
    return [ic.pixmap(s, 1.0).toImage() for s in sorted(ic.availableSizes(), key=QSize.width)]
