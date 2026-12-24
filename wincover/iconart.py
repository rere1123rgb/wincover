# -*- coding: utf-8 -*-
"""창가리기 아이콘 그림(작업 표시줄·트레이·exe 공용).

모양: 위에 제목 줄이 있는 창 하나와 감은 눈(= 창을 가린다). 꺼져 있을 때는 회색 창에 뜬 눈.
작은 크기(16~24)에서는 제목 줄을 빼고 눈만 굵게 그린다. 색은 고를 수 있다(COLORS).
"""
from PIL import Image, ImageChops, ImageDraw

ON = ((62, 134, 255), (24, 74, 190))            # 왼쪽 위 색, 오른쪽 아래 색
OFF = ((150, 158, 171), (98, 106, 120))
COLORS = {"app": ON, "app_sky": ((92, 200, 255), (14, 128, 210)), "app_teal": ((48, 204, 190), (6, 118, 126)),
          "app_green": ((92, 204, 104), (20, 122, 56)), "app_yellow": ((255, 222, 84), (240, 172, 20)),
          "app_orange": ((255, 166, 72), (226, 88, 10)), "app_red": ((255, 110, 98), (194, 28, 42)),
          "app_pink": ((255, 146, 194), (216, 48, 124)), "app_purple": ((178, 128, 255), (96, 42, 194)),
          "app_navy": ((84, 108, 172), (22, 34, 84)), "app_black": ((82, 88, 102), (18, 20, 26)),
          "app_white": ((255, 255, 255), (218, 226, 239))}
WHITE = (255, 255, 255, 255)
INKS = {"app_yellow": (92, 58, 0, 255), "app_white": (52, 84, 150, 255)}      # 밝은 바탕에서는 어두운 선으로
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


def _stroke(d, pts, w, ink):
    """끝이 둥근 선."""
    d.line(pts, fill=ink, width=round(w), joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=ink)


def _closed_eye(d, cx, cy, s, w, lashes, ink):
    """s = 눈 너비의 절반, w = 선 굵기."""
    def at(u, v):
        return cx + s * u, cy + s * v
    _stroke(d, _curve(at(-1, -.32), at(0, .80), at(1, -.32)), w, ink)
    for x0, y0, x1, y1 in lashes:
        _stroke(d, [at(x0, y0), at(x1, y1)], w, ink)


def _open_eye(d, cx, cy, s, w):
    left, right = (cx - s, cy), (cx + s, cy)
    top, bottom = _curve(left, (cx, cy - s * 1.15), right), _curve(right, (cx, cy + s * 1.15), left)
    d.line(top + bottom[1:] + top[1:2], fill=WHITE, width=round(w), joint="curve")
    r = s * .30
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=WHITE)


def draw(size, on=True, kind="app"):
    n = size * (8 if size <= 64 or kind == "app" else 4)      # 크게 그린 뒤 줄여서 가장자리를 부드럽게
    small = size <= 24
    m = 0 if small else n * .035
    ink = INKS.get(kind, WHITE) if on else WHITE
    im = _tile(n, COLORS[kind] if on else OFF, m)
    if not small:                           # 제목 줄: 단추 점 셋과 가는 줄
        bar = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(bar)
        d.rectangle([m, n * .235, n - m - 1, n * .257], fill=ink[:3] + (70,))
        for i in range(3):
            x, y, r = n * (.175 + i * .092), n * .143, n * .026
            d.ellipse([x - r, y - r, x + r, y + r], fill=ink[:3] + (215,))
        im.alpha_composite(bar)
    d = ImageDraw.Draw(im)
    if on and kind == "app_white":          # 흰 바탕에서도 보이게
        d.rounded_rectangle([int(m), int(m), n - int(m) - 1, n - int(m) - 1], radius=round(n * .235), outline=(150, 164, 190, 255),
                            width=max(1, round(n * (.05 if small else .022))))
    if on:
        _closed_eye(d, n * .5, n * (.43 if small else .545), n * (.34 if small else .28),
                    n * (.092 if small else .062), LASHES_SMALL if small else LASHES, ink)
    else:
        _open_eye(d, n * .5, n * (.5 if small else .60), n * (.36 if small else .28), n * (.085 if small else .058))
    return im.resize((size, size), Image.LANCZOS)
