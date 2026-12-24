# -*- coding: utf-8 -*-
"""인터넷 끊김 2: Chrome 의 연결 끊김 화면에서 공룡 게임이 저절로 되는 모습.

게임 띠는 600×150 칸(px)이고 그림의 점 하나는 2×2 px. 어느 순간의 모습은 뜬 지 몇 초인가로만 정해진다.
"""
import math
import random
import threading

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QImage

from .base import wrap
from .browser import frame

INK, FADED, PALE = "#535353", "#757575", "#d6d6d6"
STRIP_W, STRIP_H = 600, 150

# ───────────────────────── 점 그림 ─────────────────────────

_DINO = """
...........########...
..........##.#######..
..........##########..
..........##########..
..........##########..
..........#####.......
..........########....
#........#####........
#.......######........
##....##########......
###..#########.#......
##############........
##############........
.############.........
..###########.........
...#########..........
....#######...........
"""
_LEGS = {"stand": ("""
.....###.##...........
.....##...#...........
.....#....#...........
.....##...##..........
"""), "run1": ("""
.....###..###.........
.....##...............
.....#................
.....##...............
"""), "run2": ("""
......##.##...........
.......##.#...........
..........#...........
..........##..........
""")}

_SMALL = """
...###...
...###...
...###...
...###.##
##.###.##
##.###.##
##.###.##
##.###.##
##.######
######...
.#####...
...###...
...###...
...###...
...###...
...###...
...###...
...###...
"""
_LARGE = """
.....###.....
....#####....
....#####....
....#####....
....#####.##.
....#####.###
.##.#####.###
###.#####.###
###.#####.###
###.#####.###
###.#####.###
###.#####.###
###.#########
#########.##.
.########....
..#######....
....#####....
....#####....
....#####....
....#####....
....#####....
....#####....
....#####....
....#####....
....#####....
"""
_BIRD = (  # (위로 든 날개, 아래로 내린 날개)
    """
........#..............
........##.............
........###............
........####...........
....##..#####..........
...###..######.........
..####..#######........
.###.#...#######.......
#######...#######......
.....###########.......
.......###########.....
.......################
........##########.....
.........############..
..........#######......
.......................
.......................
.......................
.......................
.......................
""", """
.......................
.......................
.......................
.......................
....##.................
...###.................
..####.................
.###.#.................
#######................
.....###########.......
.......###########.....
.......################
........##########.....
........#############..
........#########......
........#######........
........######.........
........####...........
........###............
........#..............
""")
_CLOUD = """
.............######....
...........##......#...
.......####........##..
......#..............#.
....##...............##
.##...................#
#######################
"""
_GLYPHS = dict(zip("0123456789HI", (
    ".###./#..##/#..##/#.#.#/##..#/##..#/.###.", "..#../.##../..#../..#../..#../..#../#####", ".###./#...#/....#/...#./..#../.#.../#####",
    "####./....#/....#/.###./....#/....#/####.", "...#./..##./.#.#./#..#./#####/...#./...#.", "#####/#..../####./....#/....#/#...#/.###.",
    ".###./#..../#..../####./#...#/#...#/.###.", "#####/....#/...#./..#../.#.../.#.../.#...", ".###./#...#/#...#/.###./#...#/#...#/.###.",
    ".###./#...#/#...#/.####/....#/....#/.###.", "#...#/#...#/#...#/#####/#...#/#...#/#...#", "#####/..#../..#../..#../..#../..#../#####")))

GROUND_W, GROUND_TOP = 1200, 122        # 되풀이되는 땅의 길이, 땅 그림의 위쪽


def _ground():
    """땅: 선 한 줄에 낮은 둔덕과 그 아래의 점."""
    rnd = random.Random(5)
    n = GROUND_W // 2
    g = [["."] * n for _ in range(9)]
    line = [3] * n
    x = 20
    while x < n - 20:
        rise, width = rnd.choice((1, 1, 2)), rnd.randint(4, 9)
        for i in range(width):
            line[x + i] = 3 - min(rise, i + 1, width - i)
        x += width + rnd.randint(30, 80)
    for x in range(n):
        for y in range(min(line[x], line[x - 1]), max(line[x], line[x - 1]) + 1):
            g[y][x] = "#"
    for _ in range(130):
        x, y, width = rnd.randrange(n - 3), rnd.randint(5, 8), rnd.choice((1, 1, 1, 2, 3))
        g[y][x:x + width] = "#" * width
    return ["".join(r) for r in g]


def _rows(art):
    return art.strip("\n").split("\n")


ART = {name: _rows(_DINO) + _rows(legs) for name, legs in _LEGS.items()}        # 이름 -> 줄들('#' = 점)
for _n in (1, 2, 3):
    ART["small%d" % _n] = [".".join([r] * _n) for r in _rows(_SMALL)]
    ART["large%d" % _n] = [".".join([r] * _n) for r in _rows(_LARGE)]
ART["bird0"], ART["bird1"] = map(_rows, _BIRD)
ART["cloud"], ART["ground"] = _rows(_CLOUD), _ground()
ART.update((c, t.split("/")) for c, t in _GLYPHS.items())
COLOURS = {"cloud": PALE}

# ───────────────────────── 달리는 길 ─────────────────────────

SPEED0, SPEED1, RAMP = 360.0, 660.0, 180.0      # 처음·나중 빠르기(px/초), 빨라지는 동안(초)
_ACC = (SPEED1 - SPEED0) / RAMP
_RAMP_END = SPEED0 * RAMP + _ACC * RAMP * RAMP / 2
FIRST, BLOCK, JITTER = 760, 620, 180            # 첫 장애물, 장애물 사이의 칸, 칸 안에서 흔들리는 폭
JUMP_TIME, JUMP_HIGH = .62, 90.0
DINO_X, FOOT = 40, 140                          # 공룡의 왼쪽, 발바닥의 높이
_DINO_MID = DINO_X + 22


def distance(sec):
    """sec 초까지 달린 거리."""
    return SPEED0 * sec + _ACC * sec * sec / 2 if sec < RAMP else _RAMP_END + SPEED1 * (sec - RAMP)


def time_of(dist):
    """distance() 의 거꾸로."""
    if dist < _RAMP_END:
        return (math.sqrt(SPEED0 * SPEED0 + 2 * _ACC * dist) - SPEED0) / _ACC
    return RAMP + (dist - _RAMP_END) / SPEED1


def _mix(i, salt):
    """i 번째의 정해진 난수(32비트)."""
    x = (i * 0x9E3779B1 + salt * 0x85EBCA77) & 0xffffffff
    x = ((x ^ x >> 16) * 0x7FEB352D) & 0xffffffff
    x = ((x ^ x >> 15) * 0x846CA68B) & 0xffffffff
    return x ^ x >> 16


def obstacle(i):
    """i 번째 칸의 장애물 (가운데의 길 위 자리, 그림 이름, 위쪽 높이, 뛰어넘는가). 비어 있으면 None."""
    if i < 0 or i and _mix(i, 1) % 100 < 12:
        return None
    at = FIRST + i * BLOCK + _mix(i, 2) % JITTER
    kind = _mix(i, 3) % 100
    if i >= 10 and kind < 16:                               # 익룡: 높이 날면 밑으로 지나간다
        high = _mix(i, 4) % 2
        return at, "bird", 48 if high else 96, not high
    size, n = ("small", "large")[kind % 2], (1, 1, 2, 2, 3)[_mix(i, 5) % 5]
    name = "%s%d" % (size, n)
    return at, name, FOOT - 2 * len(ART[name]), True


def scene(sec, width=STRIP_W):
    """sec 초의 띠에 보이는 것: [(그림 이름, x, y)]. 왼쪽 위가 (0, 0)인 띠 px."""
    sec = max(0.0, sec)
    d = distance(sec)
    out = []
    far = d * .2                                            # 구름은 천천히
    for i in range(int(far // 230) - 1, int((far + width) // 230) + 1):
        out.append(("cloud", i * 230 + _mix(i, 6) % 130 + 90 - far, 24 + _mix(i, 7) % 48))
    x = -(d % GROUND_W)
    while x < width:
        out.append(("ground", x, GROUND_TOP))
        x += GROUND_W
    jump = 0.0
    for i in range(int((d - FIRST - 300) // BLOCK), int((d + width - FIRST + 100) // BLOCK) + 1):
        ob = obstacle(i)
        if ob is None:
            continue
        at, name, top, over = ob
        if name == "bird":
            name = "bird%d" % (int(sec * 6) % 2)
        x = at - d - len(ART[name][0])                      # 그림 너비(px) = 점 수 × 2
        if x < width and x > -100:
            out.append((name, x, top))
        if over:
            u = (sec - time_of(max(0.0, at - _DINO_MID))) / JUMP_TIME + .5
            if 0 < u < 1:
                jump = 4 * JUMP_HIGH * u * (1 - u)
    legs = "stand" if jump else "run%d" % (1 + int(sec * 12) % 2)
    out.append((legs, DINO_X, FOOT - 2 * len(ART[legs]) - jump))
    out.extend(_score(sec, d, width))
    return out


def _score(sec, d, width):
    """오른쪽 위의 점수. 100점마다 잠깐 깜박인다."""
    score = int(d * .025)
    shown = True
    mark = score - score % 100
    if mark:
        since = sec - time_of(mark / .025)
        if since < 1.6:
            score, shown = mark, int(since / .2) % 2 == 1
    out = []
    for text, x, colour in (("HI 01350", width - 180, "hi"), ("%05d" % (score % 100000), width - 60, "")):
        if colour or shown:
            out.extend((colour + c, x + 12 * j, 10) for j, c in enumerate(text) if c != " ")
    return out


# ───────────────────────── 그리기 ─────────────────────────

_lock = threading.Lock()
_cache = {}                 # 띠 배율 -> {그림 이름: QImage}


def _image(rows, colour, k):
    im = QImage(len(rows[0]), len(rows), QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    ink = QColor(colour).rgba()
    for y, row in enumerate(rows):
        for x, c in enumerate(row):
            if c == "#":
                im.setPixel(x, y, ink)
    return im.scaled(max(1, round(im.width() * 2 * k)), max(1, round(im.height() * 2 * k)), Qt.IgnoreAspectRatio, Qt.FastTransformation)


def _sprites(k):
    with _lock:
        got = _cache.get(k)
        if got is None:
            if len(_cache) >= 8:
                _cache.clear()
            got = _cache[k] = {name: _image(rows, COLOURS.get(name, INK), k) for name, rows in ART.items()}
            got.update(("hi" + c, _image(ART[c], FADED, k)) for c in _GLYPHS)
        return got


def layout(w, h, s, caption):
    """(게임 띠의 자리(물리 px), 띠 배율). w×h = 작업 표시줄을 뺀 창, s = 화면 배율."""
    top = round(42 * s) if caption else 0                   # browser.frame 의 탭 줄과 주소 줄
    if h / s - (42 if caption else 0) >= 70:
        top = round((42 * bool(caption) + 44) * s)
    room = h - top
    if w < 4 or room < 4:                                   # 그릴 곳이 없다
        return QRect(), 1.0
    side, edge = max(1, min(round(24 * s), w // 20)), max(1, min(round(8 * s), room // 20))
    col = max(1, min(round(600 * s), w - 2 * side))
    k = max(.01, min(s, col / 300, (room - 2 * edge) / STRIP_H))
    sw, sh = max(1, min(col, round(STRIP_W * k))), max(1, round(STRIP_H * k))
    y = max(edge, min(round(room * .16), (room - round(340 * s)) // 2))
    if y + sh > room - edge:
        y = max(0, (room - sh) // 2)
    return QRect((w - sw) // 2, top + y, sw, min(sh, room - y - 1)), k


def paint_strip(q, rect, k, sec):
    """띠를 바탕까지 다시 그린다."""
    if rect.isEmpty():
        return
    images = _sprites(k)
    q.save()
    q.setClipRect(rect)
    q.fillRect(rect, QColor("#ffffff"))
    for name, x, y in scene(sec, rect.width() / k):
        q.drawImage(rect.x() + round(x * k), rect.y() + round(y * k), images[name])
    q.restore()


def _page(v, x0, y0, x1, y1):
    p = v.p
    p.fill(x0, y0, x1 - x0, y1 - y0, "#ffffff")
    d = p.q.device()
    rect, k = layout(d.width(), round(v.H * p.s), p.s, v.caption)
    paint_strip(p.q, rect, k, v.sec)
    x, w = rect.x() / p.s, rect.width() / p.s
    y = (rect.y() + rect.height()) / p.s + 10
    if w < 200 or k < p.s * .6:
        return
    grey, ink = "#5f6368", "#202124"
    size = 24 if w >= 360 else 18
    for t in wrap(p, "인터넷 연결 없음", w, size, "ui", True):
        if y + size * 1.45 > y1:
            return
        p.text(x, y + size * .7, t, size, ink, "ui", True)
        y += size * 1.45
    y += 14
    if y + 22 > y1:
        return
    p.text(x, y + 10, "다음 방법을 시도해 보세요.", 15, grey, w=w)
    y += 34
    for t in ("네트워크 케이블, 모뎀, 라우터 확인", "Wi-Fi에 다시 연결"):
        if y + 22 > y1:
            return
        p.circle(x + 20, y + 11, 2.5, grey)
        p.text(x + 36, y + 11, t, 15, grey, w=w - 36)
        y += 26
    y += 16
    if y + 16 <= y1:
        p.text(x, y + 8, "ERR_INTERNET_DISCONNECTED", 12, "#80868b", w=w)


def dino(v):
    frame(v, v.name or "사이트에 연결할 수 없음", ("www.example.kr", ""), _page, None)


DRAW = {"dino": dino}
