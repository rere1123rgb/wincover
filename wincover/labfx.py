# -*- coding: utf-8 -*-
"""실험실 기능의 그림 처리(PIL 그림 → PIL 그림). 엔진은 시험용 영역을, 실험실 창은 미리보기를 이것으로 그린다.

src 는 영역 아래 화면을 둘레로 margin(배율) 픽셀씩 넓게 받은 그림, at 은 영역 왼쪽 위의 화면 좌표, sc 는 화면 배율이다.
뭉개는 칸을 영역이 아니라 화면에 맞추므로, 영역을 옮겨도 그림이 제자리에 있고 획 가장자리가 떨리지 않는다."""
import math

from PIL import Image, ImageChops, ImageFilter, ImageOps

DEFAULTS = {"distance": 50, "letters": 50, "dark": 50, "recolor": "invert", "tint_color": ""}
RECOLORS = ("invert", "swap", "paper", "tint")


def values(raw):
    """저장된 실험실 값(cfg["lab"]). 없거나 쓸 수 없는 것(옛 버전의 값, 손으로 고친 값)은 처음 값으로."""
    out = dict(DEFAULTS)
    for k, v in (raw if isinstance(raw, dict) else {}).items():
        if isinstance(DEFAULTS.get(k), int):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                out[k] = round(max(0, min(100, v)))
        elif k == "recolor" and v in RECOLORS or k == "tint_color" and _is_color(v):
            out[k] = v
    return out


def _is_color(v):
    return isinstance(v, str) and len(v) == 7 and v[0] == "#" and all(c in "0123456789abcdefABCDEF" for c in v[1:])


def margin(sc):
    """둘레로 더 받을 폭. 뭉갤 때와 사진을 알아볼 때 이웃한 칸까지 본다."""
    return math.ceil(24 * sc)


def widen(im, left, top, right, bottom):
    """받지 못한 둘레(화면 밖)를 가장자리 줄을 되풀이해 채운다."""
    if not (left or top or right or bottom):
        return im
    w, h = im.width + left + right, im.height + top + bottom
    out = Image.new(im.mode, (w, h))
    out.paste(im, (left, top))
    x1, y1 = left + im.width, top + im.height
    for part, size, at in (((left, 0, left + 1, h), (left, h), (0, 0)), ((x1 - 1, 0, x1, h), (right, h), (x1, 0)),
                           ((0, top, w, top + 1), (w, top), (0, 0)), ((0, y1 - 1, w, y1), (w, bottom), (0, y1))):
        if size[0] and size[1]:
            out.paste(out.crop(part).resize(size), at)
    return out


def gain(v):
    """0~100 을 글자의 진하기로. 눈은 몇 배인지로 느끼므로 한 칸마다 같은 배로 커진다: 0 = 바로 앞에서도 안 읽힌다, 100 = 또렷하다."""
    return 0.004 * 150 ** (max(0, min(100, v)) / 100)       # 0.004 ~ 0.6


def soft(src, at, sc, f, blur=False, paint=None):
    """영역만큼을 f 픽셀 칸으로 뭉갠 그림. paint = 점마다 색을 바꾸는 일: 늘리기 전의 작은 그림에 하는 편이 훨씬 싸다."""
    m = margin(sc)
    w, h = src.width - 2 * m, src.height - 2 * m
    n = 4 if blur else 1                    # 흐릴 때 이웃 칸이 모자라면 영역의 가장자리만 떨린다
    x0, y0 = math.floor(at[0] / f) - n, math.floor(at[1] / f) - n
    x1, y1 = math.ceil((at[0] + w) / f) + n, math.ceil((at[1] + h) / f) + n
    left, top = m + x0 * f - at[0], m + y0 * f - at[1]
    small = src.resize((x1 - x0, y1 - y0), Image.BOX, (left, top, left + (x1 - x0) * f, top + (y1 - y0) * f))
    if blur:
        small = small.filter(ImageFilter.GaussianBlur(1))
    if paint:
        small = paint(small)
    u, v = at[0] / f - x0, at[1] / f - y0
    return small.resize((w, h), Image.BILINEAR, (u, v, u + w / f, v + h / f))


def near(src, at, sc, k):
    """'가까이서만 보이기'처럼 가는 획만 남긴 회색 그림. k = 획의 진하기(gain)."""
    gray = src.convert("L")
    low = soft(gray, at, sc, 7.0 * sc)
    m = margin(sc)
    d = ImageChops.subtract(gray.crop((m, m, m + low.width, m + low.height)), low, scale=2, offset=128)
    return d.point([max(0, min(255, round(128 + (v - 128) * 2 * k))) for v in range(256)])


def _grow(im, n):
    """점마다 둘레 n x n 안에서 가장 밝은 값."""
    w, h, size = im.width, im.height, 1
    while size < n:
        s = min(size, n - size)
        im = ImageChops.lighter(im, im.crop((-s, 0, w - s, h)))
        im = ImageChops.lighter(im, im.crop((0, -s, w, h - s)))
        size += s
    c = (n - 1) // 2
    return im.crop((c, c, w + c, h + c))


def _shrink(im, n):
    return ImageChops.invert(_grow(ImageChops.invert(im), n))


def _ramp(lo, hi):
    """lo 이하는 0, hi 이상은 255 로 바꾸는 표."""
    return [max(0, min(255, round((v - lo) * 255 / (hi - lo)))) for v in range(256)]


def letters(src, at, sc):
    """글자가 있는 곳은 밝고 사진·그림이 있는 곳은 까만 그림.
    글자가 있는 곳: 얇은 획이 있고, 거의 모든 점이 둘레의 가장 밝은 값 아니면 가장 어두운 값이다(압축된 원격 화면도 그렇다).
    사진: 그 사이 밝기인 점이 많다. 큰 도형·로고: 얇은 획이 없다."""
    m, c, s = margin(sc), 8, round(8 * sc)      # 100 % 화면의 크기로 줄여서 c 픽셀 칸으로 본다. s = 그 칸의 화면 픽셀
    left, top = (m - at[0]) % s, (m - at[1]) % s
    nx, ny = (src.width - left) // s, (src.height - top) // s
    g = src.convert("L").resize((nx * c, ny * c), Image.BOX, (left, top, left + nx * s, top + ny * s))
    top_, low = _grow(g, 7), _shrink(g, 7)
    thin = ImageChops.lighter(ImageChops.subtract(g, _grow(low, 7)), ImageChops.subtract(_shrink(top_, 7), g))
    thin = thin.resize((nx, ny), Image.BOX).filter(ImageFilter.MaxFilter(3)).point(_ramp(2, 7))
    hi = top_.resize((nx, ny), Image.NEAREST).filter(ImageFilter.MaxFilter(3))
    lo = low.resize((nx, ny), Image.NEAREST).filter(ImageFilter.MinFilter(3))
    some = [0] + [255] * 255
    mid = ImageChops.darker(
        ImageChops.subtract(g, Image.blend(lo, hi, 0.15).resize(g.size, Image.NEAREST)).point(some),
        ImageChops.subtract(Image.blend(lo, hi, 0.85).resize(g.size, Image.NEAREST), g).point(some))
    photo = mid.resize((nx, ny), Image.BOX).filter(ImageFilter.BoxBlur(1)).point(_ramp(80, 105))
    photo = photo.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))
    mask = ImageChops.multiply(thin, ImageChops.invert(photo))
    w, h, u, v = src.width - 2 * m, src.height - 2 * m, (m - left) / s, (m - top) / s
    return mask.resize((w, h), Image.BILINEAR, (u, v, u + w / s, v + h / s))


def only_letters(im, mask):
    """near 로 만든 그림에서 글자가 아닌 곳을 바탕 회색으로."""
    return Image.composite(im, Image.new("L", im.size, 128), mask)


def overlay(base, src, at, sc, v):
    """위장 화면(base) 위에 진짜 글자의 획만 옅게 얹는다: 밝은 바탕에는 어둡게, 어두운 바탕에는 밝게. v = 0~100, 클수록 진하다."""
    gray = src.convert("L")
    d = only_letters(near(gray, at, sc, 0.05 * 12 ** (max(0, min(100, v)) / 100)), letters(gray, at, sc))      # 0.05 ~ 0.6
    bright = [0] * 128 + [255] * 128
    dark_ink, light_ink = d.point([max(0, 128 - i) for i in range(256)]), d.point([max(0, i - 128) for i in range(256)])
    ink = Image.composite(dark_ink, light_ink, soft(gray, at, sc, 7.0 * sc).point(bright))      # 밝은 화면의 글자는 어두운 획이다
    ink = Image.merge("RGB", (ink, ink, ink))
    cells = max(1, base.width // round(16 * sc)), max(1, base.height // round(16 * sc))
    ground = base.convert("L").resize(cells, Image.BOX).resize(base.size, Image.BILINEAR).point(bright)
    return Image.composite(ImageChops.subtract(base, ink), ImageChops.add(base, ink), ground)


def darken(im, v):
    """아주 어두운 밝기 안에서만 보이게. v = 0~100, 클수록 어둡다."""
    top = 110 * (12 / 110) ** (max(0, min(100, v)) / 100)       # 흰색이 이만큼 밝다: 110 ~ 12
    return im.point([round(i * top / 255) for i in range(256)] * len(im.getbands()))


def is_dark(im, was=None):
    """어두운 화면인가. 밝은 창과 어두운 창에 걸쳐 있을 때 왔다 갔다 하지 않게, 한번 정하면 뚜렷이 바뀔 때까지 그대로 둔다."""
    mean = sum(im.convert("L").resize((8, 8), Image.BOX).getdata()) / 64
    return mean < (110 if was is None else 145 if was else 80)


def recolor(im, how, tint="#808080", dark=False):
    """색 바꾸기. dark = 어두운 화면(흰 종이처럼 보이게 하려면 뒤집어야 한다)."""
    if how == "invert":
        return ImageOps.invert(im)
    if how == "swap":
        r, g, b = im.split()
        return Image.merge("RGB", (b, r, g))
    gray = im.convert("L")
    if how == "paper":
        return ImageOps.colorize(ImageOps.invert(gray) if dark else gray, (60, 60, 60), (250, 250, 248))
    rgb = [int(tint[i:i + 2], 16) for i in (1, 3, 5)]       # 그 색의 어두운 쪽 ~ 밝은 쪽
    return ImageOps.colorize(gray, tuple(c * 35 // 100 for c in rgb), tuple(c + (255 - c) * 45 // 100 for c in rgb))


def main_color(strips):
    """그림들의 대표 색 "#rrggbb": 밝기 차례로 놓아 가운데 절반의 평균. 글자에 끌려가지 않고, 둘레가 조금 바뀌었다고 확 달라지지 않는다."""
    n = 64
    px = sorted((p for s in strips for p in s.resize((n, 1) if s.width >= s.height else (1, n), Image.NEAREST).getdata()), key=sum)
    px = px[len(px) // 4:len(px) - len(px) // 4]
    return "#%02x%02x%02x" % tuple(round(sum(p[i] for p in px) / len(px)) for i in range(3)) if px else None


def far_apart(a, b):
    """색 a 가 지금 색 b(없으면 None)와 눈에 띄게 다른가."""
    return not b or max(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) >= 14


def draw(feature, v, src, at, sc, base=None, tint="", dark=False):
    """그 기능의 그림. v = values(), base = 위장 화면(hybrid 만), tint = 맞출 색, dark = 어두운 화면인가(recolor 만)."""
    m = margin(sc)
    if feature == "scale":
        return near(src, at, sc, gain(v["distance"]))
    if feature == "blobs":
        return only_letters(near(src, at, sc, 0.45), letters(src, at, sc))      # 0.45 = '가까이서만'의 처음 강도
    if feature == "hybrid":
        return overlay(base, src, at, sc, v["letters"])
    if feature == "darkband":
        return darken(src.crop((m, m, src.width - m, src.height - m)), v["dark"])
    return soft(src, at, sc, 2.0 * sc, blur=True, paint=lambda im: recolor(im, v["recolor"], tint or "#808080", dark))
