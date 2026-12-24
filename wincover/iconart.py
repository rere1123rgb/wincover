# -*- coding: utf-8 -*-
"""창가리기 아이콘 그림(작업 표시줄·트레이·exe 공용).

모양: 위에 제목 줄이 있는 창 하나와 감은 눈(= 창을 가린다). 꺼져 있을 때는 회색 창에 뜬 눈.
작은 크기(16~24)에서는 제목 줄을 빼고 눈만 굵게 그린다.
"""
from PIL import Image, ImageChops, ImageDraw

ON = ((62, 134, 255), (24, 74, 190))            # 왼쪽 위 색, 오른쪽 아래 색
OFF = ((150, 158, 171), (98, 106, 120))
WHITE = (255, 255, 255, 255)
LASHES = ((-.68, .02, -.98, .42), (-.24, .215, -.36, .68), (.24, .215, .36, .68), (.68, .02, .98, .42))
LASHES_SMALL = ((-.60, .06, -.88, .50), (0, .24, 0, .74), (.60, .06, .88, .50))


def _tile(n, colors, margin):
    """비스듬히 짙어지는 둥근 네모."""
    down = Image.linear_gradient("L").resize((n, n), Image.BILINEAR)
    t = ImageChops.add(down, down.transpose(Image.TRANSPOSE), scale=2)
    body = Image.composite(Image.new("RGB", (n, n), colors[1]), Image.new("RGB", (n, n), colors[0]), t)
    mask = Image.new("L", (n, n), 0)
    box = [int(v) for v in (margin, margin, n - margin - 1, n - margin - 1)]
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=round(n * .235), fill=255)
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    im.paste(body, (0, 0), mask)
    return im


def _curve(a, b, c, k=48):
    """점 a 에서 c 까지, b 쪽으로 휜 선."""
    return [((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * b[0] + t * t * c[0],
             (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * b[1] + t * t * c[1]) for t in (i / k for i in range(k + 1))]


def _stroke(d, pts, w):
    """끝이 둥근 흰 선."""
    d.line(pts, fill=WHITE, width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=WHITE)


def _closed_eye(d, cx, cy, s, w, lashes):
    """s = 눈 너비의 절반, w = 선 굵기."""
    def at(u, v):
        return cx + s * u, cy + s * v
    _stroke(d, _curve(at(-1, -.32), at(0, .80), at(1, -.32)), w)
    for x0, y0, x1, y1 in lashes:
        _stroke(d, [at(x0, y0), at(x1, y1)], w)


def _open_eye(d, cx, cy, s, w):
    left, right = (cx - s, cy), (cx + s, cy)
    top, bottom = _curve(left, (cx, cy - s * 1.15), right), _curve(right, (cx, cy + s * 1.15), left)
    d.line(top + bottom[1:] + top[1:2], fill=WHITE, width=round(w), joint="curve")
    r = s * .30
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)


def draw(size, on=True):
    n = size * 8                            # 크게 그린 뒤 줄여서 가장자리를 부드럽게
    small = size <= 24
    m = 0 if small else n * .035
    im = _tile(n, ON if on else OFF, m)
    if not small:                           # 제목 줄: 단추 점 셋과 가는 줄
        bar = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(bar)
        d.rectangle([m, n * .235, n - m - 1, n * .257], fill=(255, 255, 255, 70))
        for i in range(3):
            x, y, r = n * (.175 + i * .092), n * .143, n * .026
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 215))
        im.alpha_composite(bar)
    d = ImageDraw.Draw(im)
    if on:
        _closed_eye(d, n * .5, n * (.43 if small else .545), n * (.34 if small else .28),
                    n * (.092 if small else .062), LASHES_SMALL if small else LASHES)
    else:
        _open_eye(d, n * .5, n * (.5 if small else .60), n * (.36 if small else .28), n * (.085 if small else .058))
    return im.resize((size, size), Image.LANCZOS)
