# -*- coding: utf-8 -*-
"""창가리기 대신 보일 아이콘 가운데 직접 그리는 것들(목록은 iconset).

작은 크기에서도 또렷하도록 자리를 화소에 맞추고, 테두리는 큰 도형 위에 작은 도형을 덮어 그린다.
"""
import contextlib
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QTransform

from . import iconart


class Sheet:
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

    @staticmethod
    def brush(r, color):
        """색 하나, 또는 (위 색, 아래 색), (왼쪽 위 색, 오른쪽 아래 색, True)."""
        if isinstance(color, str):
            return QColor(color)
        g = QLinearGradient(r.topLeft(), r.bottomRight() if len(color) > 2 else r.bottomLeft())
        g.setColorAt(0, QColor(color[0]))
        g.setColorAt(1, QColor(color[1]))
        return g

    def box(self, r, color, radius=0.0):
        self.p.setBrush(self.brush(r, color))
        self.p.drawRoundedRect(r, radius * self.n, radius * self.n)

    def shape(self, points, color):
        path = QPainterPath(QPointF(*points[0]))
        for q in points[1:]:
            path.lineTo(QPointF(*q))
        path.closeSubpath()
        self.p.setBrush(self.brush(path.boundingRect(), color))
        self.p.drawPath(path)

    @contextlib.contextmanager
    def inside(self, r, radius):
        """이 둥근 네모 안에만 그린다."""
        clip = QPainterPath()
        clip.addRoundedRect(r, radius * self.n, radius * self.n)
        self.p.save()
        self.p.setClipPath(clip)
        yield
        self.p.restore()

    def stroke(self, points, color, width):
        path = QPainterPath(QPointF(*points[0]))
        for q in points[1:]:
            path.lineTo(QPointF(*q))
        self.p.strokePath(path, QPen(QColor(color), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def letters(self, r, text, color, weight=QFont.Bold, family="Segoe UI"):
        """글을 r 안에 꽉 차게."""
        f = QFont(family)
        f.setPixelSize(200)
        f.setWeight(weight)
        path = QPainterPath()
        path.addText(0, 0, f, text)
        b, c = path.boundingRect(), r.center()
        k = min(r.width() / max(1, b.width()), r.height() / max(1, b.height()))
        self.p.setBrush(QColor(color))
        self.p.drawPath(QTransform().translate(c.x(), c.y()).scale(k, k).translate(-b.center().x(), -b.center().y()).map(path))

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


# ------------------------------------------------------------------ 비슷한 것들
def _edged(s, r, edge, fill, radius):
    """테두리가 있는 둥근 네모. 안쪽 네모를 돌려준다."""
    s.box(r, edge, radius)
    inner = r.adjusted(s.line, s.line, -s.line, -s.line)
    s.box(inner, fill, max(0, radius - s.line / s.n))
    return inner


def _note(s, body, strip, fold, ink):
    """모서리를 접은 메모지."""
    r, f = s.rect(.08, .08, .92, .92), s.at(.27)
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    s.shape([(x0, y0), (x1, y0), (x1, y1 - f), (x1 - f, y1), (x0, y1)], body)
    s.box(QRectF(x0, y0, x1 - x0, s.at(.15)), strip)
    s.shape([(x1 - f, y1), (x1 - f, y1 - f), (x1, y1 - f)], fold)
    s.lines(.22, .78, (.40, .60) if s.n <= 20 else (.36, .50), ink)
    if s.n > 20:
        s.lines(.22, .56, (.64,), ink)


def _memo_mac(s):
    r = s.rect(.05, .05, .95, .95)
    inner = _edged(s, r, "#C9CBD1", ("#FFFFFF", "#F0F0F2"), .20)
    with s.inside(inner, .18):
        s.box(s.rect(.05, .05, .95, .32), ("#FFDB52", "#FAB92A"))
        s.box(s.rect(.05, .32, .95, .36), "#D8D9DD")
    s.lines(.20, .80, (.54, .76) if s.n <= 20 else (.50, .64, .78), "#B9BCC4")


def _memo_spiral(s):
    r = s.rect(.17, .05, .92, .95)
    s.box(r, ("#4A88E8", "#2C5FB8"), .08)
    s.box(s.rect(.38, .20, .80, .44), "#F4F8FF", .03)
    if s.n > 20:
        s.lines(.45, .73, (.28, .35), "#8FB0E4")
    n = 4 if s.n <= 24 else 6
    for i in range(n):
        y = s.at(.12) + round(i * (s.at(.80) - s.at(.04)) / (n - 1))
        s.box(QRectF(s.at(.07), y, s.at(.27) - s.at(.07), max(1, s.at(.055))), "#5A6679", .03)


def _memo_clip(s):
    s.box(s.rect(.12, .09, .88, .96), ("#C58A50", "#9E6535"), .09)
    s.box(s.rect(.21, .20, .79, .88), "#FFFFFF", .02)
    s.box(s.rect(.33, .03, .67, .21), ("#AEB9C8", "#77859A"), .05)
    s.box(s.rect(.44, .06, .56, .12), "#E8EDF4", .03)
    for y in (.38, .62) if s.n <= 20 else (.33, .51, .69):
        if s.n > 20:
            a, b = s.n * .29, s.n * (y + .025)
            s.stroke([(a, b), (a + s.n * .035, b + s.n * .035), (a + s.n * .10, b - s.n * .045)], "#2F9E5B", max(1.0, s.n * .035))
        s.lines(.30 if s.n <= 20 else .47, .70, (y,), "#A9B7CA")


def _sheet_of_paper(s, x0, y0, x1, y1, fold, edge="#8593A8"):
    """모서리가 접힌 종이."""
    def page(d, color):
        a, b, c, e, f = s.at(x0) + d, s.at(y0) + d, s.at(x1) - d, s.at(y1) - d, s.at(fold) - d * .4
        s.shape([(a, b), (c - f, b), (c, b + f), (c, e), (a, e)], color)
        return c, b, f
    page(0, edge)
    c, b, f = page(s.line, "#FFFFFF")
    s.shape([(c - f, b), (c, b + f), (c - f, b + f)], "#CDD6E3")


def _paper_with(s, badge, text, family="Segoe UI"):
    """왼쪽에 글자표를 붙인 문서."""
    _sheet_of_paper(s, .22, .04, .94, .96, .24)
    if s.n > 20:
        s.lines(.66, .84, (.45, .57, .69, .81) if s.n > 24 else (.46, .62, .78), "#B6C1D1")
    r = s.rect(.03, .36, .63, .86)
    s.box(r, badge, .06)
    m = max(1.0, s.n * .085)
    s.letters(r.adjusted(m, m * 1.05, -m, -m * 1.05), text, "#FFFFFF", QFont.Bold if s.n > 24 else QFont.Black, family)


_PDF = ("110", "101", "110", "100", "100"), ("110", "101", "101", "101", "110"), ("111", "100", "110", "100", "100")


def _doc_pdf(s):
    _sheet_of_paper(s, .14, .04, .86, .96, .25)
    if s.n > 24:
        s.lines(.26, .56, (.22, .32), "#B6C1D1")
    r = s.rect(.03, .46, .97, .82)
    s.box(r, ("#E5483B", "#C4281E"), .06)
    k = max(1, int(min(r.width() / 13, r.height() / 7)))
    if k > 2:
        m = s.n * .075
        s.letters(r.adjusted(m, m, -m, -m), "PDF", "#FFFFFF")
        return
    x0, y0 = round(r.center().x() - 5.5 * k), round(r.center().y() - 2.5 * k)
    for i, rows in enumerate(_PDF):
        for y, row in enumerate(rows):
            for x, c in enumerate(row):
                if c == "1":
                    s.p.fillRect(QRectF(x0 + (i * 4 + x) * k, y0 + y * k, k, k), QColor("#FFFFFF"))


def _doc_code(s):
    _sheet_of_paper(s, .14, .04, .86, .96, .25)
    w, y, h = max(1.2, s.n * .065), s.n * .62, s.n * .13
    s.stroke([(s.n * .38, y - h), (s.n * .26, y), (s.n * .38, y + h)], "#7A4FD0", w)
    s.stroke([(s.n * .62, y - h), (s.n * .74, y), (s.n * .62, y + h)], "#7A4FD0", w)
    if s.n > 20:
        s.stroke([(s.n * .54, y - h * 1.15), (s.n * .46, y + h * 1.15)], "#2F9E8F", w)


def _flap(s, x0, top, x1, bottom, tab, slope, low, radius):
    """탭이 왼쪽 위에 있는 폴더 모양. tab = 탭의 오른쪽 끝, slope = 비스듬한 부분의 너비, low = 탭보다 낮아지는 만큼."""
    r = radius * s.n
    path = QPainterPath(QPointF(x0, top + r))
    path.quadTo(x0, top, x0 + r, top)
    path.lineTo(tab - slope * .55, top)
    path.cubicTo(tab - slope * .1, top, tab + slope * .1, top + low, tab + slope * .55, top + low)
    path.lineTo(x1 - r, top + low)
    path.quadTo(x1, top + low, x1, top + low + r)
    path.lineTo(x1, bottom - r)
    path.quadTo(x1, bottom, x1 - r, bottom)
    path.lineTo(x0 + r, bottom)
    path.quadTo(x0, bottom, x0, bottom - r)
    path.closeSubpath()
    return path


def _folder_win11(s):
    n, x0, x1 = s.n, s.at(.0625), s.at(.9375)
    top, back, front, end = s.at(.133), s.at(.227), s.at(.29), s.at(.817)
    lip = max(1, round(n * .016)) if n > 20 else 0
    back = max(back, top + 1)
    s.p.setBrush(s.brush(QRectF(x0, 0, x1 - x0, 1), ("#FFC016", "#F0B024", True)))
    s.p.drawPath(_flap(s, x0, top, x1, end, n * .40, n * .11, back - top, .045))
    face = _flap(s, x0, front, x1, end - lip, n * .41, n * .10, min(0, back + lip - front) if n > 24 else 0, .045)
    s.p.setBrush(s.brush(QRectF(x0, back, x1 - x0, end - back), ("#FFE8A2", "#FFC935", True)))
    s.p.drawPath(face)
    if lip:
        s.p.save()
        s.p.setClipPath(_flap(s, x0, top, x1, end, n * .40, n * .11, back - top, .045))
        s.box(QRectF(x0, end - lip, x1 - x0, lip), ("#EBAE25", "#E2A62C", True))
        s.p.restore()


def _folder_flat(s, front="#FFE590", tab="#FCD03C"):
    """평평한 폴더(윈도우 10): 화살표 모양 탭이 앞판 위에 놓인다."""
    x0, x1, top, body, low, end = s.at(.03), s.at(.97), s.at(.11), s.at(.19), s.at(.265), s.at(.855)
    if s.n <= 24:
        body = max(body, top + 1)
    s.box(QRectF(x0, body, x1 - x0, end - body), front, .045)
    r, a, m = .045 * s.n, s.n * .40, s.n * .07
    path = QPainterPath(QPointF(x0, top + r))
    path.quadTo(x0, top, x0 + r, top)
    path.lineTo(a, top)
    path.lineTo(a + m, (top + low) / 2)
    path.lineTo(a, low)
    path.lineTo(x0, low)
    path.closeSubpath()
    s.p.setBrush(QColor(tab))
    s.p.drawPath(path)
    return x0, x1, top, low, end


def _folder_win10(s):
    _folder_flat(s)


def _explorer_win10(s):
    x0, _x1, top, low, _end = _folder_flat(s)
    h = max(1, round(s.n * .042))
    if s.n > 20:
        y = round((top + low - h) / 2)
        s.box(QRectF(x0 + s.at(.06), y, s.at(.20), h), "#FFFFFF")
        s.box(QRectF(x0 + s.at(.06), y, max(1, s.at(.045)), h), "#3BB4E8")
    o, i = s.rect(.185, .50, .815, .895), s.rect(.345, .655, .655, .91)
    path, hole, r = QPainterPath(), QPainterPath(), .085 * s.n
    path.addRoundedRect(QRectF(o.left(), o.top(), o.width(), o.height() + r), r, r)
    hole.addRect(QRectF(i.left(), i.top(), i.width(), i.height() + s.n))
    hole.addRect(QRectF(0, o.bottom(), s.n, s.n))
    s.p.setBrush(QColor("#3BB4E8"))
    s.p.drawPath(path.subtracted(hole))


def _folder_win7(s):
    """앞장이 오른쪽 아래로 벌어진 폴더와 그 사이의 종이."""
    n = s.n
    s.shape([(n * .07, n * .20), (n * .10, n * .15), (n * .36, n * .15), (n * .41, n * .22), (n * .90, n * .22), (n * .90, n * .84),
             (n * .07, n * .84)], ("#E9C25C", "#D49F35"))
    if n > 20:
        s.shape([(n * .13, n * .27), (n * .86, n * .27), (n * .86, n * .60), (n * .13, n * .60)], ("#FFFFFF", "#E4ECF5"))
    s.shape([(n * .19, n * .36), (n * .99, n * .36), (n * .91, n * .85), (n * .07, n * .85)], ("#FFF0B8", "#F0C75A"))
    s.stroke([(n * .195, n * .37), (n * .975, n * .37)], "#FFFBE6", max(1.0, n * .018))


def _folder_mac(s):
    n, x0, x1 = s.n, s.at(.03), s.at(.97)
    top, back, front, end = s.at(.13), s.at(.21), s.at(.31), s.at(.88)
    s.p.setBrush(s.brush(QRectF(0, top, 1, end - top), ("#3FA4E8", "#3595DA")))
    s.p.drawPath(_flap(s, x0, top, x1, end, n * .39, n * .12, max(1, back - top), .07))
    r = QRectF(x0, front, x1 - x0, end - front)
    s.box(r, "#A9E0FC", .065)
    d = max(1, round(n * .012)) if n > 24 else 0
    s.box(r.adjusted(0, d, 0, 0), ("#7CCBF9", "#55B2F0"), .065)


def _folder_linux(s):
    n, x0, x1 = s.n, s.at(.05), s.at(.95)
    top, back, front, end = s.at(.12), s.at(.21), s.at(.34), s.at(.86)
    s.p.setBrush(QColor("#438DE6"))
    s.p.drawPath(_flap(s, x0, top, x1, end, n * .42, n * .06, max(1, back - top), .06))
    lip = max(1, round(n * .03))
    s.box(QRectF(x0, front, x1 - x0, end - front), "#62A0EA", .06)
    s.box(QRectF(x0, front, x1 - x0, end - front - lip), ("#AFD4FF", "#98C1F1"), .06)


def _keys(s, x0, y0, x1, y1, cols, rows, gap, colors, radius):
    """단추판. colors(칸, 줄) = 그 단추의 색."""
    a, b, c, d = s.at(x0), s.at(y0), s.at(x1), s.at(y1)
    g = max(1, round(s.n * gap))
    w, h = max(1, (c - a - (cols - 1) * g) // cols), max(1, (d - b - (rows - 1) * g) // rows)
    for i in range(cols):
        for j in range(rows):
            s.box(QRectF(round(a + i * (c - a - w) / (cols - 1)), round(b + j * (d - b - h) / (rows - 1)), w, h), colors(i, j), radius)


def _calculator(s, edge, body, screen, key, op):
    _edged(s, s.rect(.15, .05, .85, .95), edge, body, .11)
    s.box(s.rect(.27, .17, .73, .35), screen, .03)
    _keys(s, .27, .45, .73, .85, 3, 2 if s.n <= 20 else 3, .06, lambda i, j: op if i == 2 else key, .015)


def _calc_mac(s):
    s.box(s.rect(.05, .05, .95, .95), ("#5A5A5E", "#2E2E31"), .21)
    s.box(s.rect(.17, .15, .83, .32), "#1B1B1D", .04)
    small = s.n <= 24
    cols, rows = (3, 2) if small else (4, 3)
    _keys(s, .17, .42, .83, .84, cols, rows, .05, lambda i, j: "#FF9F0A" if i == cols - 1 else "#D5D5DA" if j == 0 else "#97979D", .05)


def _calc_signs(s):
    boxes = ((.05, .05, "#5F6F8A"), (.53, .05, "#5F6F8A"), (.05, .53, "#5F6F8A"), (.53, .53, "#F0922B"))
    w = max(1.0, s.n * .055)
    for k, (x, y, color) in enumerate(boxes):
        r = s.rect(x, y, x + .42, y + .42)
        s.box(r, color, .07)
        c, d = r.center(), r.width() * .24
        ends = {0: ((-1, 0, 1, 0), (0, -1, 0, 1)), 1: ((-1, 0, 1, 0),), 2: ((-.75, -.75, .75, .75), (-.75, .75, .75, -.75)),
                3: ((-1, -.45, 1, -.45), (-1, .45, 1, .45))}[k]
        for a, b, e, f in ends:
            s.stroke([(c.x() + a * d, c.y() + b * d), (c.x() + e * d, c.y() + f * d)], "#FFFFFF", w)


def _date(s, head, edge):
    """날짜가 크게 적힌 달력."""
    r = s.rect(.07, .07, .93, .93)
    inner = _edged(s, r, edge, "#FFFFFF", .13)
    with s.inside(inner, .11):
        s.box(s.rect(.07, .07, .93, .33), head)
    if s.n > 24:
        for x in (.30, .70):
            s.box(s.rect(x - .035, .15, x + .035, .24), "#FFFFFF", .03)
    s.letters(s.rect(.24, .43, .76, .82), "31", "#39424F", QFont.DemiBold)


def _calendar_mac(s):
    r = s.rect(.05, .05, .95, .95)
    _edged(s, r, "#CFD1D6", ("#FFFFFF", "#F2F2F4"), .20)
    if s.n > 24:
        s.letters(s.rect(.34, .145, .66, .275), "FRI", "#FF3B30", QFont.DemiBold)
        s.letters(s.rect(.20, .37, .80, .82), "17", "#1D1D1F", QFont.Light)
    else:
        s.box(s.rect(.31, .16, .69, .26), "#FF3B30")
        s.letters(s.rect(.22, .36, .78, .84), "17", "#1D1D1F", QFont.Normal)


def _calendar_desk(s):
    n = s.n
    s.shape([(n * .14, n * .20), (n * .86, n * .20), (n * .97, n * .92), (n * .03, n * .92)], ("#A9744A", "#7E5230"))
    s.shape([(n * .15, n * .20), (n * .85, n * .20), (n * .92, n * .78), (n * .08, n * .78)], ("#FFFFFF", "#EEF1F5"))
    s.shape([(n * .15, n * .20), (n * .85, n * .20), (n * .868, n * .34), (n * .132, n * .34)], "#D9534A")
    rings = 4 if n <= 24 else 7
    for i in range(rings):
        x = round(n * .22 + i * n * .56 / (rings - 1) - max(1, n * .03) / 2)
        s.box(QRectF(x, s.at(.10), max(1, round(n * .035)), s.at(.16)), "#59667A", .02)
    cols, rows = (3, 2) if n <= 20 else (5, 3)
    d = max(1, int(n * .075))
    for i in range(cols):
        for j in range(rows):
            x, y = round(n * .20 + i * (n * .60 - d) / (cols - 1)), round(n * .43 + j * (n * .27 - d) / (rows - 1))
            s.box(QRectF(x, y, d, d), "#D9534A" if i == 0 else "#A7B2C2", .012)


def _cog(s, c, r, teeth, color, deep=.74, hole=.36, half=.5):
    """톱니바퀴. deep = 골의 깊이, hole = 구멍의 크기(반지름에 대한 비), half = 이의 너비."""
    path, step = QPainterPath(), 2 * math.pi / teeth
    for i in range(teeth):
        for at, k in ((-half * .5 - .10, deep), (-half * .5 + .03, 1), (half * .5 - .03, 1), (half * .5 + .10, deep)):
            a = (i + at) * step
            q = QPointF(c + r * k * math.sin(a), c - r * k * math.cos(a))
            path.lineTo(q) if path.elementCount() else path.moveTo(q)
    path.closeSubpath()
    inner = QPainterPath()
    inner.addEllipse(QPointF(c, c), r * hole, r * hole)
    s.p.setBrush(s.brush(QRectF(0, c - r, 1, 2 * r), color))
    s.p.drawPath(path.subtracted(inner))


def _gear_win10(s):
    s.box(s.rect(0, 0, 1, 1), "#0078D7")
    c, pen = s.n / 2, max(1.0, s.n * .045)
    s.p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    for i in range(8):
        for at, k in ((-.30, .235), (-.20, .315), (.20, .315), (.30, .235)):
            a = (i + at) * math.pi / 4
            q = QPointF(c + s.n * k * math.sin(a), c - s.n * k * math.cos(a))
            path.lineTo(q) if path.elementCount() else path.moveTo(q)
    path.closeSubpath()
    s.p.strokePath(path, QPen(QColor("#FFFFFF"), pen, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    ring = QPainterPath()
    ring.addEllipse(QPointF(c, c), s.n * .105, s.n * .105)
    s.p.strokePath(ring, QPen(QColor("#FFFFFF"), pen))


def _gear_mac(s):
    s.box(s.rect(.04, .04, .96, .96), ("#ECECEF", "#B4B6BD"), .21)
    c = s.n / 2
    if s.n <= 24:
        _cog(s, c, s.n * .37, 10, ("#6E7078", "#4B4D54"), .78, .40)
        return
    _cog(s, c, s.n * .385, 24, ("#7B7D85", "#4F5158"), .90, .78)
    _cog(s, c, s.n * .27, 14, ("#6E7078", "#45474D"), .84, .34)
    for i in range(3):
        a = i * 2 * math.pi / 3
        s.stroke([(c + s.n * .18 * math.sin(a), c - s.n * .18 * math.cos(a)), (c + s.n * .32 * math.sin(a), c - s.n * .32 * math.cos(a))],
                 "#5F6168", s.n * .045)


def _gear_gray(s):
    _cog(s, s.n / 2, s.n * .475, 8, ("#98A1AF", "#69727F"), .75, .35, .42)


def _gear_slide(s):
    s.box(s.rect(.05, .05, .95, .95), ("#6A7DA0", "#465573"), .14)
    d = max(1.5, s.n * .085)
    for y, x in ((.28, .66), (.50, .36), (.72, .58)):
        cy = s.at(y) + (s.line % 2) / 2
        s.box(QRectF(s.at(.19), cy - s.line / 2, s.at(.81) - s.at(.19), s.line), "#B9C6DE")
        s.p.setBrush(QColor("#FFFFFF"))
        s.p.drawEllipse(QPointF(s.n * x, cy), d, d)


def _win_mac(s):
    r = s.rect(.05, .05, .95, .95)
    s.box(r, ("#E4E5EA", "#9DA1AA"), .21)
    m = max(1, round(s.n * .04))
    s.box(r.adjusted(m, m, -m, -m), ("#3B3B3F", "#151517"), .18)
    w, x, y, h = max(1.2, s.n * .055), s.n * .25, s.n * .36, s.n * .095
    s.stroke([(x, y - h), (x + h * 1.1, y), (x, y + h)], "#FFFFFF", w)
    s.stroke([(x + h * 1.9, y + h), (x + h * 3.6, y + h)], "#FFFFFF", w)


def _program(n, kind):
    """창가리기 아이콘을 다른 색으로."""
    im = iconart.draw(n, True, kind)
    return QImage(im.tobytes("raw", "BGRA"), n, n, n * 4, QImage.Format_ARGB32).convertToFormat(QImage.Format_ARGB32_Premultiplied)


_DRAW = {
    "memo": _memo, "doc": _doc, "folder": _folder, "calc": _calc, "calendar": _calendar, "gear": _gear, "window": _window,
    "none": lambda s: None,
    "memo_yellow": lambda s: _note(s, ("#FFEE9E", "#FFDF69"), "#F9CF45", "#D9A92A", "#C9A544"),
    "memo_pink": lambda s: _note(s, ("#FFCADB", "#FFA6C2"), "#FB8CB0", "#D2628A", "#D0708F"),
    "memo_green": lambda s: _note(s, ("#D3F2B8", "#ACE084"), "#8FCB62", "#6AA440", "#6FA34C"),
    "memo_blue": lambda s: _note(s, ("#C4E6FF", "#93CDF9"), "#6FB6EE", "#4687C2", "#5590C4"),
    "memo_mac": _memo_mac, "memo_spiral": _memo_spiral, "memo_clip": _memo_clip,
    "doc_word": lambda s: _paper_with(s, ("#2F6FCB", "#1C4F9E"), "W"),
    "doc_excel": lambda s: _paper_with(s, ("#27935A", "#14693C"), "X"),
    "doc_ppt": lambda s: _paper_with(s, ("#E2613A", "#B93F1C"), "P"),
    "doc_hwp": lambda s: _paper_with(s, ("#35A7EE", "#1579C6"), "한", "Malgun Gothic"),
    "doc_pdf": _doc_pdf, "doc_code": _doc_code,
    "folder_win11": _folder_win11, "folder_win10": _folder_win10, "folder_explorer10": _explorer_win10, "folder_win7": _folder_win7,
    "folder_mac": _folder_mac, "folder_linux": _folder_linux,
    "calc_mac": _calc_mac, "calc_signs": _calc_signs,
    "calc_white": lambda s: _calculator(s, "#A9B4C4", ("#FFFFFF", "#E6EBF2"), "#C9E0F7", "#B4BFCE", "#F29A2E"),
    "calc_blue": lambda s: _calculator(s, "#2563C4", ("#4B95F5", "#2B6FD6"), "#E9F3FF", "#C4DBFB", "#FFD257"),
    "calc_pink": lambda s: _calculator(s, "#D9588C", ("#FFA3C6", "#F0739F"), "#FFF3F8", "#FFD9E6", "#B92F67"),
    "calendar_mac": _calendar_mac, "calendar_desk": _calendar_desk,
    "calendar_red": lambda s: _date(s, ("#F0584C", "#D93A30"), "#C7847E"),
    "calendar_blue": lambda s: _date(s, ("#4A92F2", "#2A6FD8"), "#7F9CC8"),
    "calendar_green": lambda s: _date(s, ("#46B56C", "#2A9150"), "#7FB291"),
    "calendar_purple": lambda s: _date(s, ("#9A6FE6", "#7747C8"), "#A394C6"),
    "gear_win10": _gear_win10, "gear_mac": _gear_mac, "gear_gray": _gear_gray, "gear_slide": _gear_slide, "win_mac": _win_mac,
}


def draw(kind, n):
    if kind in iconart.COLORS:
        return _program(n, kind)
    s = Sheet(n)
    _DRAW[kind](s)
    s.p.end()
    return s.im


def dot(n, on):
    """아이콘을 없앴을 때 트레이에 남기는 작은 점(누를 곳은 있어야 한다)."""
    s = Sheet(n)
    c = QColor("#8792A2")
    c.setAlphaF(1.0 if on else .45)
    s.p.setBrush(c)
    s.p.drawEllipse(QPointF(n / 2, n / 2), n * .13, n * .13)
    s.p.end()
    return s.im
