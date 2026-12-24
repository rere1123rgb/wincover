# -*- coding: utf-8 -*-
"""모니터 전체로 보이는 화면: Windows 업데이트·블루스크린·디스크 검사·부팅·잠금, 신호 없음, 화면 조정, 깨진 화면."""
import math
import random

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .base import NEW_WINDOWS, Pen, wrap

UPDATE_BACK = "#000000" if NEW_WINDOWS else "#0078d7"


def _fit(v, w, h):
    """w×h(u)는 들어가게, 작은 창에서는 줄여 그리는 붓과 그 붓으로 잰 창 크기."""
    s = min(v.p.s, v.W * v.p.s / w, v.H * v.p.s / h)
    return Pen(v.p.q, max(s, .02)), v.W * v.p.s / max(s, .02), v.H * v.p.s / max(s, .02)


# ───────────────────────── 도는 점들 ─────────────────────────
_RING = ((0.0, -110, None), (.433, 10, (.02, .33, .38, .77)), (1.2, 93, None), (1.617, 205, (.57, .17, .95, .75)),
         (2.017, 357, (0, .19, .07, .72)), (2.783, 439, None), (3.217, 585, (0, 0, .95, .37)))    # (초, 각도, 그 사이의 빠르기)
RING_LAP = 4.305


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


# 이름표 -> (들어가야 할 너비, 높이, 가운데의 세로 자리(비율, 거기에 더할 u), 바탕색)
RINGS = {"update": (380, 330, .5, -86, UPDATE_BACK), "boot": (300, 420, .5, 168, "#000000"), "chkdsk": (420, 470, .5, 120, "#000000")}


def ring_rect(kind, w, h, scale):
    """화면에서 계속 움직이는 부분(물리 픽셀)."""
    least_w, least_h, at, add, _back = RINGS[kind]
    s = min(scale, w / least_w, h / least_h)
    r = round(37 * s)
    return QRect(w // 2 - r, round(h * at + add * s) - r, 2 * r, 2 * r)


def paint_ring(kind, q, w, h, scale, sec):
    """그 부분만 다시 그린다."""
    r = ring_rect(kind, w, h, scale)
    s = r.width() / 74
    q.fillRect(r, QColor(RINGS[kind][4]))
    q.setRenderHint(QPainter.Antialiasing)
    q.setPen(Qt.NoPen)
    q.setBrush(QColor("#ffffff"))
    cx, cy, d = r.x() + r.width() / 2, r.y() + r.height() / 2, 3.4 * s
    for a in _ring_angles(sec):
        a = math.radians(a)
        q.drawEllipse(QPointF(cx + 30 * s * math.sin(a), cy - 30 * s * math.cos(a)), d, d)


def _ring(v, kind):
    d = v.p.q.device()
    v.p.q.fillRect(0, 0, d.width(), d.height(), QColor(RINGS[kind][4]))
    paint_ring(kind, v.p.q, d.width(), d.height(), v.p.s, v.sec)
    return _fit(v, *RINGS[kind][:2])


# ───────────────────────── Windows 업데이트 ─────────────────────────
def update_percent(sec):
    """화면이 뜬 지 sec 초일 때의 진행률. 갈수록 느려져서 끝나지 않는다."""
    return min(99, int(11 * math.log1p(max(0.0, sec) / 30)))


def update(v):
    p, W, H = _ring(v, "update")
    if NEW_WINDOWS:
        lines, end = ("업데이트가 진행 중입니다.", "%d%% 완료됨." % v.step, "컴퓨터를 계속 켜 두세요."), ""
    else:
        lines, end = ("업데이트 작업 중 %d%% 완료" % v.step, "PC를 끄지 마세요. 이 작업은 시간이 걸립니다."), "PC가 여러 번 다시 시작됩니다."
    for i, t in enumerate(lines):
        p.text(0, H * .5 - 2.5 + 35 * i, t, 22, "#ffffff", "ko", w=W, align="c")
    if end and H > 480:
        p.text(0, H - 72.5, end, 22, "#ffffff", "ko", w=W, align="c")


# ───────────────────────── 부팅·디스크 검사 ─────────────────────────
def _logo(p, cx, cy, size):
    """네모 네 개."""
    a, gap = size * .478, size * .044
    x, y = cx - size / 2, cy - size / 2
    for dx, dy in ((0, 0), (a + gap, 0), (0, a + gap), (a + gap, a + gap)):
        p.fill(x + dx, y + dy, a, a, "#0a84de")


def boot(v):
    p, W, H = _ring(v, "boot")
    _logo(p, W / 2, H * .5 - 62, 132)


def disk_percent(sec):
    return min(99, int(9 * math.log1p(max(0.0, sec) / 24)))


def chkdsk(v):
    p, W, H = _ring(v, "chkdsk")
    _logo(p, W / 2, H * .5 - 84, 116)
    p.text(0, H * .5 + 194, "드라이브 검사 및 복구 중 (C:): %d%% 완료" % v.step, 20, "#ffffff", "ko", w=W, align="c")


# ───────────────────────── 블루스크린 ─────────────────────────
def crash_percent(sec):
    """5씩 오른다."""
    return min(95, 5 * int(20 * (1 - math.exp(-max(0.0, sec) / 150))))


def _qr(p, x, y, size):
    """QR 코드처럼 보이는 무늬(읽히지는 않는다)."""
    n = 29
    rnd = random.Random(11)
    cells = [[rnd.random() < .48 for _ in range(n)] for _ in range(n)]
    for ox, oy in ((0, 0), (n - 7, 0), (0, n - 7)):
        for j in range(-1, 8):
            for i in range(-1, 8):
                if 0 <= ox + i < n and 0 <= oy + j < n:
                    ring = max(abs(i - 3), abs(j - 3))
                    cells[oy + j][ox + i] = ring in (0, 1, 3)
    p.fill(x, y, size, size, "#ffffff")
    a = size * .06
    c = (size - 2 * a) / n
    for j in range(n):
        for i in range(n):
            if cells[j][i]:
                p.fill(x + a + i * c, y + a + j * c, c, c, "#0078d7")


def bluescreen(v):
    p, W, H = _fit(v, 760, 560)
    p.fill(0, 0, W + 1, H + 1, "#0078d7")
    x, y = max(46, W * .125), max(40, H * .5 - 330)
    p.text(x - 10, y + 82, ":(", 148, "#ffffff")
    room, y = min(W - 2 * x, 1040), y + 210
    text = ("디바이스" if NEW_WINDOWS else "PC") + "에 문제가 발생하여 다시 시작해야 합니다. 일부 오류 정보를 수집하고 있습니다. 그런 다음 자동으로 다시 시작합니다."
    for t in wrap(p, text, room, 27, "ko"):
        p.text(x, y, t, 27, "#ffffff", "ko")
        y += 39
    y += 26
    p.text(x, y, "%d%% 완료" % v.step, 27, "#ffffff", "ko")
    y += 58
    _qr(p, x, y, 116)
    tx, ty = x + 136, y + 8
    for t in wrap(p, "이 문제와 가능한 해결 방법에 대한 자세한 내용은 https://www.windows.com/stopcode를 방문하세요.", min(room - 136, 640), 15, "ko"):
        p.text(tx, ty, t, 15, "#ffffff", "ko")
        ty += 22
    ty += 12
    for t in ("지원 담당자에게 문의할 경우 이 정보를 전달하세요.", "중지 코드: CRITICAL_PROCESS_DIED"):
        p.text(tx, ty, t, 15, "#ffffff", "ko", w=room - 136)
        ty += 22


# ───────────────────────── 잠금 화면 ─────────────────────────
def _ridge(w, base, height, seed):
    """산등성이: 사인 몇 개를 더한 선(물리 픽셀)."""
    rnd = random.Random(seed)
    waves = [(rnd.uniform(.6, 1.4) * k, rnd.uniform(0, 6.28), .62 ** i) for i, k in enumerate((1.3, 2.9, 5.3, 11, 23, 47))]
    total = sum(a for _f, _p, a in waves)
    for x in range(0, w + 8, max(3, w // 480)):
        t = x / max(1, w) * 6.28
        yield x, base - height * sum(a * math.sin(f * t + p0) for f, p0, a in waves) / total


def lock(v):
    d, q = v.p.q.device(), v.p.q
    w, h = d.width(), d.height()
    sky = QLinearGradient(0, 0, 0, h * .72)
    for at, c in ((0, "#12264f"), (.38, "#3d5a94"), (.68, "#c98aa0"), (.88, "#f4b98e"), (1, "#fbd9a6")):
        sky.setColorAt(at, QColor(c))
    q.fillRect(0, 0, w, h, sky)
    glow = QRadialGradient(w * .64, h * .6, max(w, h) * .34)
    glow.setColorAt(0, QColor(255, 238, 200, 210))
    glow.setColorAt(.25, QColor(255, 214, 160, 90))
    glow.setColorAt(1, QColor(255, 200, 150, 0))
    q.fillRect(0, 0, w, h, glow)
    q.setPen(Qt.NoPen)
    for i, (at, tall, c) in enumerate(((.58, .07, "#8f7f9d"), (.63, .075, "#6a6b8f"), (.69, .08, "#465277"), (.76, .085, "#2b3a5c"), (.87, .08, "#141f38"))):
        path = QPainterPath(QPointF(0, h))
        for x, y in _ridge(w, h * at, h * tall, 40 + i):
            path.lineTo(x, y)
        path.lineTo(w, h)
        path.closeSubpath()
        g = QLinearGradient(0, h * (at - tall), 0, h * (at + .16))
        g.setColorAt(0, QColor(c))
        g.setColorAt(1, QColor(c).lighter(128))
        q.setBrush(g)
        q.drawPath(path)
    p, W, H = _fit(v, 420, 330)
    t = v.now
    clock = "%d:%02d" % (t.tm_hour if not NEW_WINDOWS else t.tm_hour % 12 or 12, t.tm_min)
    date = "%d월 %d일 %s요일" % (t.tm_mon, t.tm_mday, "월화수목금토일"[t.tm_wday])
    if NEW_WINDOWS:
        y = max(74, H * .155)
        p.text(0, y, clock, 112, "#ffffff", bold=True, w=W, align="c")
        p.text(0, y + 82, date, 24, "#ffffff", "ko", bold=True, w=W, align="c")
    else:
        p.text(38, H - 190, clock, 112, "#ffffff")
        p.text(44, H - 96, date, 44, "#ffffff", "ko", w=W - 60)
    for i, code in enumerate((0xE701, 0xE83F)):
        p.glyph(code, W - 82 + 42 * i, H - 40, 21, "#ffffff")


# ───────────────────────── 신호 없음 ─────────────────────────
def nosignal_place(sec):
    """안내 상자가 6초마다 옮겨 간다."""
    return int(max(0.0, sec) / 6) % 997


def nosignal(v):
    p, W, H = _fit(v, 470, 250)
    p.fill(0, 0, W + 1, H + 1, "#000000")
    bw, bh = 430, 206
    n = v.step
    x = (W - bw) * ((.5 + n * .618) % 1)
    y = (H - bh) * ((.5 + n * .755) % 1)
    p.box(x, y, bw, bh, "#1d3f8f", "#7f9ddb", r=6, lw=1.5)
    p.fill(x + 2, y + 2, bw - 4, 40, "#16316f")
    p.text(x + 18, y + 22, "HDMI 1", 15, "#c9d8f7")
    p.text(x + bw - 118, y + 22, "3840 x 2160", 13, "#8fa9e0", w=100, align="r")
    ix, iy = x + 66, y + 104
    p.box(ix - 34, iy - 26, 68, 46, None, "#ffffff", r=4, lw=2.4)
    p.path([(ix - 14, iy + 30), (ix + 14, iy + 30)], "#ffffff", 3)
    p.path([(ix - 9, iy - 12), (ix + 9, iy + 6)], "#ff8d7a", 3.2)
    p.path([(ix + 9, iy - 12), (ix - 9, iy + 6)], "#ff8d7a", 3.2)
    p.text(x + 126, y + 86, "신호 없음", 30, "#ffffff", "ko", bold=True)
    p.text(x + 126, y + 122, "케이블 연결과 입력 신호를 확인하세요.", 14, "#dbe5fb", "ko", w=bw - 140)
    p.hline(x + 18, y + 156, bw - 36, "#4f6fb8")
    p.text(x, y + 180, "잠시 후 절전 모드로 전환됩니다.", 13, "#a9bfec", "ko", w=bw, align="c")


# ───────────────────────── 화면 조정 ─────────────────────────
def colorbar(v):
    p, W, H = v.p, v.W, v.H
    a, b = H * .67, H * .75
    p.fill(0, 0, W, H, "#000000")

    def row(y0, y1, cells):
        x = 0.0
        for width, c in cells:
            p.fill(x * W, y0, width * W, y1 - y0, c)
            x += width
    s = 1 / 7
    row(0, a, [(s, c) for c in ("#c0c0c0", "#c0c000", "#00c0c0", "#00c000", "#c000c0", "#c00000", "#0000c0")])
    row(a, b, [(s, c) for c in ("#0000c0", "#131313", "#c000c0", "#131313", "#00c0c0", "#131313", "#c0c0c0")])
    n = 5 * s / 4
    row(b, H + 1, [(n, "#00214c"), (n, "#ffffff"), (n, "#32006a"), (n, "#131313"), (s / 3, "#090909"), (s / 3, "#131313"), (s / 3, "#1d1d1d"), (s, "#131313")])
    p, W, H = _fit(v, 380, 260)
    bw, bh = 332, 92
    x, y = (W - bw) / 2, H * .335 - bh / 2
    p.fill(x, y, bw, bh, "#000000")
    p.text(x, y + 35, "화면 조정 시간", 30, "#ffffff", "ko", bold=True, w=bw, align="c")
    p.text(x, y + 68, "잠시 기다려 주십시오", 15, "#cfcfcf", "ko", w=bw, align="c")


# ───────────────────────── 깨진 화면 ─────────────────────────
def _blot(q, cx, cy, r, seed, c):
    """번진 얼룩."""
    rnd = random.Random(seed)
    waves = [(k, rnd.uniform(0, 6.28), rnd.uniform(.12, .22) / k) for k in (1, 2, 3, 5, 8, 13, 21)]
    path = QPainterPath()
    for i in range(181):
        a = math.radians(i * 2)
        k = r * (1 + sum(m * math.sin(n * a + f) for n, f, m in waves))
        pt = QPointF(cx + k * math.cos(a), cy + k * math.sin(a))
        path.lineTo(pt) if i else path.moveTo(pt)
    q.setPen(Qt.NoPen)
    q.setBrush(QColor(c))
    q.drawPath(path)


def broken(v):
    d, q = v.p.q.device(), v.p.q
    w, h, rnd = d.width(), d.height(), random.Random(7)
    size, u = min(w, h), max(1.0, min(w / 1600, h / 900))
    back = QLinearGradient(0, 0, w, h)
    for at, c in ((0, "#0c1a36"), (.45, "#17366b"), (.75, "#0d2146"), (1, "#050a16")):
        back.setColorAt(at, QColor(c))
    q.fillRect(0, 0, w, h, back)
    x = 0.0
    while x < w:                                            # 세로줄: 가는 것 많이, 굵은 것 조금
        wide = u * (rnd.choice((1, 1, 1, 2, 3)) if rnd.random() < .9 else rnd.uniform(8, 60))
        c = QColor(rnd.choice(("#ff2fd0", "#25ff9a", "#29d3ff", "#fff35c", "#ffffff", "#ff4b3e", "#0a0a0a", "#5a46ff")))
        c.setAlpha(rnd.choice((26, 40, 60, 210)) if wide < 5 * u else rnd.choice((22, 34)))
        top = 0 if rnd.random() < .75 else rnd.uniform(0, h * .7)
        q.fillRect(QRectF(x, top, wide, h - top), c)
        x += wide + u * rnd.expovariate(1 / 26)
    cx, cy = w * .39, h * .42
    _blot(q, w * .97, h * .06, size * .2, 5, "#020204")
    _blot(q, cx, cy, size * .17, 3, "#020204")
    _blot(q, cx + size * .2, cy + size * .17, size * .06, 9, "#04040a")

    def crack(points, c, width):
        path = QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:
            path.lineTo(*pt)
        for dx, color, k in ((1.6 * u, QColor(0, 0, 0, 150), 1.6), (0, c, 1.0)):
            q.setPen(QPen(color, max(1.0, width * u * k), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            q.setBrush(Qt.NoBrush)
            q.drawPath(path.translated(dx, dx))
    rays = []
    n = 23
    for i in range(n):                                      # 맞은 자리에서 뻗는 금
        a, r, pts = (i + rnd.uniform(-.3, .3)) * 6.283 / n, size * .012, [(cx, cy)]
        reach = size * (rnd.uniform(.35, .7) if rnd.random() < .6 else rnd.uniform(.9, 2.2))
        while r < reach:
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            r += size * rnd.uniform(.025, .075)
            a += rnd.uniform(-.07, .07)
        rays.append(pts)
        crack(pts, QColor(226, 236, 250, rnd.choice((130, 170, 220))), rnd.choice((.8, 1.1, 1.7)))
    for ring in range(1, 9):                                # 그 사이를 잇는 금
        for a, b in zip(rays, rays[1:] + rays[:1]):
            if len(a) > ring + 1 and len(b) > ring + 1 and rnd.random() < .8 - ring * .06:
                (ax, ay), (bx, by) = a[ring], b[ring + rnd.choice((0, 0, 1))]
                k = rnd.uniform(.86, 1.0)
                mid = (cx + ((ax + bx) / 2 - cx) * k, cy + ((ay + by) / 2 - cy) * k)
                crack([(ax, ay), mid, (bx, by)], QColor(214, 226, 244, rnd.choice((90, 130, 180))), rnd.choice((.7, 1.0)))
    shine = QRadialGradient(cx, cy, size * .06)
    shine.setColorAt(0, QColor(255, 255, 255, 235))
    shine.setColorAt(.35, QColor(222, 233, 250, 120))
    shine.setColorAt(1, QColor(200, 215, 240, 0))
    q.setPen(Qt.NoPen)
    q.setBrush(shine)
    q.drawEllipse(QPointF(cx, cy), size * .06, size * .06)


DRAW = {"update": update, "bluescreen": bluescreen, "chkdsk": chkdsk, "boot": boot, "lock": lock, "nosignal": nosignal,
        "colorbar": colorbar, "broken": broken}
STEPS = {"update": update_percent, "bluescreen": crash_percent, "chkdsk": disk_percent, "nosignal": nosignal_place}
