# -*- coding: utf-8 -*-
"""영역의 위치·크기를 조절하는 동안의 테두리: 자리 계산과 그림. 창을 만들고 옮기는 것은 engine 이 한다."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPen

MOVE = (0, 0)


def part_at(x, y, w, h, grab):
    """영역의 왼쪽 위에서 (x, y)만큼 떨어진 곳을 누르면 무엇을 잡는가: (가로, 세로), -1 = 왼쪽·위, 1 = 오른쪽·아래.
    MOVE 면 통째로 옮긴다. grab = 테두리를 잡을 수 있는 두께. 모서리는 조금 더 넓게 잡힌다."""
    def near(v, n, g):
        g = min(g, n / 3)
        return -1 if v < g else 1 if v >= n - g else 0
    dx, dy = near(x, w, grab), near(y, h, grab)
    if dx and not dy:
        dy = near(y, h, grab * 2)
    elif dy and not dx:
        dx = near(x, w, grab * 2)
    return dx, dy


def dragged(rect, part, dx, dy, least, xs=(), ys=(), near=0):
    """rect 의 part 를 잡고 (dx, dy)만큼 끌었을 때의 자리. least = 가장 작은 크기, xs·ys = 가까이 가면 달라붙을 선, near = 그 거리."""
    def pull(v, lines):
        s = min(lines, key=lambda n: abs(n - v), default=v)
        return s if abs(s - v) <= near else v
    x, y, w, h = rect
    if part == MOVE:
        def move(a, n, lines):
            by = [pull(e, lines) - e for e in (a, a + n)]
            return a + (min((b for b in by if b), key=abs, default=0))
        return move(x + dx, w, xs), move(y + dy, h, ys), w, h
    left, top, right, bottom = x, y, x + w, y + h
    if part[0] < 0:
        left = min(pull(left + dx, xs), right - least)
    elif part[0] > 0:
        right = max(pull(right + dx, xs), left + least)
    if part[1] < 0:
        top = min(pull(top + dy, ys), bottom - least)
    elif part[1] > 0:
        bottom = max(pull(bottom + dy, ys), top + least)
    return left, top, right - left, bottom - top


def paint_frame(dib, m, sc, color, catch, top=True):
    """dib(영역보다 사방으로 m 만큼 큰 그림)에 테두리와 손잡이 여덟 개를 그린다. catch 면 안쪽도 (거의 투명하게 칠해서) 마우스를 받는다.
    top = 위쪽 손잡이도 그리는가(제목 줄이 붙으면 가려진다)."""
    w, h = dib.w, dib.h
    img = QImage(dib.buffer(), w, h, w * 4, QImage.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    if catch:
        p.fillRect(m, m, w - 2 * m, h - 2 * m, QColor(0, 0, 0, 1))
    line = max(2, round(2 * sc))
    col = QColor(*color)
    for x, y, a, b in ((m, m, w - 2 * m, line), (m, h - m - line, w - 2 * m, line),
                       (m, m, line, h - 2 * m), (w - m - line, m, line, h - 2 * m)):
        p.fillRect(x, y, a, b, col)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(col, max(1.5, 1.6 * sc)))
    p.setBrush(Qt.white)
    r = 4.4 * sc
    c = m + line / 2                        # 손잡이의 가운데는 테두리 위에
    xs, ys = (c, w / 2, w - c), (c, h / 2, h - c)
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            if (i, j) != (1, 1) and (j or top) and (i != 1 or w > 12 * r) and (j != 1 or h > 12 * r):
                p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
    p.end()
