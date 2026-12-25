# -*- coding: utf-8 -*-
"""작업 관리자·프로그램 설치·도면 프로그램."""
import bisect
import functools
import itertools
import math
import random
import time

from PySide6.QtGui import QColor, QPainterPath, QPen

from . import work
from .base import ICONS, caption_buttons, scrollbar


def _clip(p, x, y, w, h):
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))


# ───────────────────────── 작업 관리자 ─────────────────────────

RAIL = ((0xE71D, "프로세스"), (0xE9D9, "성능"), (0xE81C, "앱 기록"), (0xE7B5, "시작 앱"), (0xE716, "사용자"), (0xE8FD, "세부 정보"),
        (0xE912, "서비스"))
DEVICES = (("cpu", "CPU", "#117dbb", "#e4f0f9"), ("mem", "메모리", "#8b12ae", "#f4e6f8"), ("d0", "디스크 0(C:)", "#4da60c", "#ebf6e4"),
           ("d1", "디스크 1(D:)", "#4da60c", "#ebf6e4"),
           ("net", "Wi-Fi", "#a74f01", "#f9eee3"), ("gpu", "GPU 0", "#117dbb", "#e4f0f9"))
# 기본값, 긴 물결, 짧은 물결, 잡음
SERIES = {"cpu": (23, 9, 5, 9), "mem": (39, .7, .3, .3), "d0": (2, 2, 1.5, 5), "d1": (0, 0, 0, .9), "net": (12, 8, 6, 14),
          "gpu": (7, 3, 2, 4)}
SPEC = (("기본 속도:", "3.60GHz"), ("소켓:", "1"), ("코어:", "8"), ("논리 프로세서:", "16"), ("가상화:", "사용"),
        ("L1 캐시:", "512KB"), ("L2 캐시:", "4.0MB"), ("L3 캐시:", "16.0MB"))


def _noise(seed, t):
    h = math.sin(seed * 91.7 + t * 12.9898) * 43758.5453
    return h - math.floor(h)


def _value(key, t, core=0):
    """t 초의 이용률(%). t=0 에서 기본값."""
    base, a, b, n = SERIES[key]
    seed = list(SERIES).index(key) + core * 1.37

    def raw(t):
        return (a * math.sin(t / 11 + seed) + b * math.sin(t / 3.7 + seed * 2)
                + n * ((_noise(seed, t) + _noise(seed + 5, t // 3)) / 2 - .5))
    if core:
        base += (_noise(core, 0) - .5) * 20 + 4 - core % 2 * 7
        v = base + raw(t) * 1.6
        return min(100, v if v > 6 else 2 + 4 * _noise(core, t))
    return min(100, max(0, base + raw(t) - raw(0)))


def _graph(p, x, y, w, h, key, t, colour, fill, grid=True, core=0, top=100):
    """테두리, 눈금, 60초 곡선."""
    if w < 4 or h < 4:
        return
    p.fill(x, y, w, h, "#ffffff")
    if grid and h >= 40:
        rows = 10 if h >= 180 else 5 if h >= 90 else 2
        for i in range(1, rows):
            p.hline(x, y + h * i / rows, w, "#dde9f1")
        step = max(24, w / 20)
        gx = x + w - (t % 6) / 60 * w
        while gx > x + 1:
            p.vline(gx, y, h, "#dde9f1")
            gx -= step
    pts = [(x + w * j / 59, y + h - max(1, h - 2) * min(1, _value(key, t - 59 + j, core) / top)) for j in range(60)]
    p.path([(x, y + h)] + pts + [(x + w, y + h)], None, fill=_alpha(fill), close=True)
    p.path(pts, colour, 1.1)
    p.box(x, y, w, h, line=colour)


def _alpha(c):
    """눈금이 비치도록 반투명하게."""
    q = QColor(c)
    q.setAlpha(190)
    return q


def _device_text(key, t):
    u = _value(key, t)
    if key == "cpu":
        return f"{u:.0f}%  {_speed(t):.2f}GHz", ""
    if key == "mem":
        return f"{_mem(t):.1f}/31.9GB ({_mem(t) / 31.9 * 100:.0f}%)", ""
    if key == "d0":
        return "SSD", f"{u:.0f}%"
    if key == "d1":
        return "HDD", f"{u:.0f}%"
    if key == "net":
        return "Wi-Fi", f"S: {u * 4:.0f} R: {u * 42.6:.0f}Kbps"
    return "그래픽 어댑터", f"{u:.0f}% ({45 + u / 7:.0f} °C)"


def _speed(t):
    return 3.42 + (_value("cpu", t) - 23) * .014


def _mem(t):
    return 12.4 + (_value("mem", t) - 39) * .2


def taskmgr(v):
    p, W, H = v.p, v.W, v.H
    t = v.step * 3
    ink, sub, line = "#1b1b1b", "#606060", "#e5e5e5"
    p.fill(0, 0, W, H, "#f3f3f3")
    y = 0
    if v.caption and H >= 60:
        bw = caption_buttons(v, 48, ink) if W >= 130 else 0
        if W >= 210:
            p.icon("taskmgr", 16, 16, 16)
            p.text(42, 24, "작업 관리자", 12, ink, w=W - bw - 50)
        sw = min(420, W * .36)
        sx = max((W - sw) / 2, 140)
        if W >= 560 and sx + sw < W - bw - 8:
            p.box(sx, 9, sw, 30, "#ffffff", "#e0e0e0", r=4)
            p.hline(sx + 3, 38, sw - 6, "#8a8a8a")
            p.glyph(0xE721, sx + 16, 24, 12, sub)
            p.text(sx + 32, 24, "게시자, PID 또는 이름을 입력하여 검색", 12, sub, w=sw - 40)
        y = 48
    rail = 48 if W >= 420 and H - y >= 140 else 0
    if rail:
        items = [0xE700] + [code for code, _ in RAIL]
        for i, code in enumerate(items):
            cy = y + 22 + i * 40
            if cy + 20 > H - (48 if H - y >= 380 else 0):
                break
            if i == 2:
                p.box(5, cy - 18, 38, 36, "#e8e8e8", r=4)
                p.box(5, cy - 8, 3, 16, "#0067c0", r=1.5)
            p.glyph(code, 24, cy, 16, ink)
        if H - y >= 380:
            p.glyph(0xE713, 24, H - 26, 16, ink)
    x0 = rail
    p.box(x0, y, W - x0 + 10, H - y + 10, "#fbfbfb", line, r=8 if rail else 0)
    if W - x0 < 80 or H - y < 30:
        return
    _clip(p, x0 + 1, y + 1, W - x0, H - y)
    if H - y >= 220:
        p.text(x0 + 20, y + 26, "성능", 18, ink, bold=True)
        if W - x0 >= 320:
            p.glyph(0xE712, W - 28, y + 26, 16, ink)
            tw = p.width("새 작업 실행", 12.5)
            p.glyph(0xE8A7, W - 62 - tw - 16, y + 26, 14, "#0067c0")
            p.text(W - 62 - tw, y + 26, "새 작업 실행", 12.5, ink)
        y += 52
        p.hline(x0, y, W - x0, line)
    pw = W - x0
    side = min(300, max(236, pw * .16)) if pw >= 600 else 0
    if side:
        row = 64
        for i, (key, label, colour, fill) in enumerate(DEVICES):
            iy = y + 6 + i * row
            if iy + row > H:
                break
            if i == 0:
                p.box(x0 + 6, iy, side - 10, row - 4, "#ececec", r=5)
                p.box(x0 + 6, iy + 20, 3, 20, "#0067c0", r=1.5)
            _graph(p, x0 + 18, iy + 8, 70, 44, key, t, colour, fill, False, top=50 if key in ("d0", "d1", "net", "gpu") else 100)
            a, b = _device_text(key, t)
            tx, room = x0 + 98, side - 104
            p.text(tx, iy + 14, label, 14, ink, w=room)
            p.text(tx, iy + 32, a, 12, sub, w=room)
            if b:
                p.text(tx, iy + 47, b, 12, sub, w=room)
        p.vline(x0 + side, y + 1, H - y, line)
    _cpu_page(v, x0 + side + 20, y + 8, W - 22, H - 12, t)
    p.q.restore()


def _cpu_page(v, x0, y0, x1, y1, t):
    p = v.p
    w, h = x1 - x0, y1 - y0
    ink, sub = "#1b1b1b", "#6d6d6d"
    if w < 60 or h < 60:
        return
    y = y0
    if h >= 140:
        used = p.text(x0, y + 18, "CPU", 24, ink)
        if w - used >= 150:
            p.text(x0 + used + 24, y + 20, "8코어 프로세서 3.60GHz", 14, ink, w=w - used - 24, align="r")
        y += 42
    figures = 168 if w >= 270 and y1 - y >= 310 else 0
    gh = y1 - y - figures - (36 if h >= 110 else 0)
    big = w >= 1000 and gh >= 360
    if h >= 110:
        p.text(x0, y + 8, "60초 동안의 논리 프로세서별 이용률" if big else "60초 동안의 이용률", 11.5, sub, w=w - 50)
        p.text(x1 - 40, y + 8, "100%", 11.5, sub, w=40, align="r")
        y += 18
    if big:
        cols = min((4, 8, 16), key=lambda c: abs(math.log((w / c) / (gh / (16 / c)) / 1.7)))
        rows = 16 // cols
        cw, ch = (w - (cols - 1) * 8) / cols, (gh - (rows - 1) * 8) / rows
        for i in range(16):
            _graph(p, x0 + i % cols * (cw + 8), y + i // cols * (ch + 8), cw, ch, "cpu", t, "#117dbb", "#dcecf8", True, i)
    else:
        _graph(p, x0, y, w, gh, "cpu", t, "#117dbb", "#dcecf8")
    y += gh
    if h >= 110:
        p.text(x0, y + 9, "60초", 11.5, sub)
        p.text(x1 - 20, y + 9, "0", 11.5, sub, w=20, align="r")
        y += 18
    if not figures:
        return
    y += 12
    u = _value("cpu", t)
    up = 2 * 86400 + 5 * 3600 + 41 * 60 + 13 + t
    cells = ((0, 0, "이용률", f"{u:.0f}%"), (0, 1, "속도", f"{_speed(t):.2f}GHz"),
             (1, 0, "프로세스", f"{231 + int(_noise(7, t // 6) * 5)}"), (1, 1, "스레드", f"{3145 + int(_noise(8, t // 3) * 40):,}"),
             (1, 2, "핸들", f"{98214 + int(_noise(9, t) * 500):,}"),
             (2, 0, "작동 시간", f"{up // 86400}:{up // 3600 % 24:02}:{up // 60 % 60:02}:{up % 60:02}"))
    cw = 92 if w < 560 else 108
    for r, c, label, value in cells:
        cx = x0 + c * cw
        p.text(cx, y + r * 52 + 8, label, 12, sub)
        p.text(cx, y + r * 52 + 30, value, 21, ink, w=None if r == 2 else cw - 4)
    sx = x0 + 3 * cw + 24
    if x1 - sx >= 190:
        for i, (label, value) in enumerate(SPEC):
            p.text(sx, y + 8 + i * 19.5, label, 12, sub, w=100)
            p.text(sx + 108, y + 8 + i * 19.5, value, 12, ink, w=x1 - sx - 108)


def _taskmgr_icon(p):
    p.box(2, 3, 28, 26, "#1f6fb8", r=4)
    p.box(5, 7, 22, 18, "#eaf5fd", r=2)
    p.path([(6, 18), (11, 18), (14, 10), (18, 22), (21, 15), (26, 15)], "#1f6fb8", 2.2)


# ───────────────────────── 프로그램 설치 ─────────────────────────

# (단계, 시작하는 %)
PHASES = (("준비", 0), ("파일 복사", 3), ("구성 요소 등록", 90), ("바로 가기 만들기", 94), ("마무리", 97))
ROOT = "C:\\Program Files\\업무 관리 프로그램\\"
# 차례로 설치하는 묶음: (이름, ((폴더, 확장자들), …), 파일 이름들)
PARTS = (
    ("업무 관리 프로그램", (("bin", ("dll", "exe", "dll")), ("lib", ("dll", "dat")), ("resources\\ko-KR", ("res", "xml")),
                    ("plugins\\report", ("dll", "json"))),
     ("core", "report", "print", "export", "sync", "viewer", "config", "schedule", "approval", "account", "search", "notice")),
    ("공용 구성 요소", (("common", ("dll", "dat", "dll")), ("common\\runtime", ("dll", "config")), ("lib", ("dll",))),
     ("runtime", "common", "network", "crypto", "logging", "update", "xml", "cache", "session", "grid", "chart")),
    ("보고서 서식", (("templates", ("xlsx", "docx", "hwpx")), ("templates\\form", ("xml", "json")), ("data\\forms", ("xml",))),
     ("report", "summary", "plan", "minutes", "budget", "request", "notice", "approval", "monthly", "weekly")),
    ("글꼴", (("fonts", ("ttf", "otf", "ttf")), ("fonts\\print", ("fnt", "map"))),
     ("gothic", "myeongjo", "report_sans", "report_serif", "barcode", "digits", "symbol", "title")),
    ("도움말", (("help\\ko-KR", ("html", "css", "html")), ("help\\images", ("png", "svg"))),
     ("index", "start", "account", "search", "print", "backup", "approval", "schedule", "message", "faq")),
    ("데이터베이스 도구", (("database", ("dll", "sql", "sql")), ("database\\scripts", ("sql", "xml"))),
     ("schema", "migrate", "backup", "restore", "index", "query", "import", "export", "account", "code")),
    ("인쇄 모듈", (("print", ("dll", "dat")), ("print\\drivers", ("inf", "dll", "cat")), ("print\\layout", ("xml",))),
     ("print", "preview", "layout", "page", "label", "spool", "margin", "duplex", "tray")))
UPDATES = (
    ("보안 업데이트", (("update\\security", ("dll", "cat", "xml")),), ("crypto", "cert", "auth", "policy", "token", "audit", "session")),
    ("프로그램 업데이트", (("update\\bin", ("dll", "exe", "dll")), ("update\\lib", ("dll",))),
     ("core", "report", "viewer", "sync", "export", "schedule", "approval", "search", "filter")),
    ("서식 업데이트", (("update\\templates", ("xlsx", "docx", "hwpx", "xml")),), ("report", "plan", "minutes", "budget", "request")),
    ("데이터베이스 업데이트", (("update\\database", ("sql", "xml", "dat")),), ("schema", "migrate", "index", "code", "history")),
    ("설정 정리", (("config", ("json", "xml", "ini")), ("cache", ("dat", "idx"))), ("config", "layout", "account", "cache", "filter")))


def _timeline(seed):
    """한 묶음이 설치되는 동안을 1초마다: (%, 복사한 수, 지금 줄 번호, 남은 시간)들과 복사할 수, 오래 걸린 파일.
    준비하는 동안의 줄 번호는 -1."""
    rnd = random.Random(seed)
    big = {}
    frames = [(0, 0, -1)] * rnd.randint(5, 9)           # (단계, 복사한 수, 줄 번호)
    copied = 0
    goal = len(frames) + rnd.randint(150, 320)
    while len(frames) < goal:
        if copied and rnd.random() < .2:                   # 큰 파일 몇 개: %도 함께 머문다
            for _ in range(rnd.randint(1, 5)):
                big[copied] = rnd.randrange(18000, 90000)
                frames += [(1, copied, copied)] * rnd.randint(2, 5)          # 한 파일에 3~6초
                copied += 1
                frames.append((1, copied, copied))
        else:
            for _ in range(rnd.randint(8, 30)):
                copied += rnd.choice((1, 2, 2, 3, 4, 5, 6))
                frames.append((1, copied, copied))
    lines = copied
    for phase, lo, hi in ((2, 25, 60), (3, 12, 25), (4, 30, 70)):
        for _ in range(rnd.randint(lo, hi)):
            if rnd.random() < .45 or frames[-4][2] == lines:    # 4초 넘게 멈추지 않는다
                lines += 1
            frames.append((phase, copied, lines))
    # %: 복사할 때는 복사한 수를 따라가고, 그 뒤의 단계는 앞쪽에서 오르고 뒤에서 머문다
    pct = []
    for t, (phase, n, _lines) in enumerate(frames):
        lo, hi = PHASES[phase][1], PHASES[phase + 1][1] - 1 if phase < 4 else 99
        if phase == 1:
            pct.append(lo + (PHASES[2][1] - lo) * n // copied if n < copied else PHASES[2][1] - 1)
            continue
        first = next(i for i, f in enumerate(frames) if f[0] == phase)
        span = sum(f[0] == phase for f in frames)
        pct.append(min(hi, lo + int((hi - lo + 1) * (t - first) / (span * .6))))
    # 남은 시간: Windows 처럼 몇 초마다 오르내린다
    remain, text, minutes, left = [], "계산하는 중…", rnd.randint(6, 15), rnd.randint(4, 7)
    for _ in frames:
        if not left:
            left, r = rnd.randint(4, 10), rnd.random()
            if r < .07:
                text = "계산하는 중…"
            elif r < .16:
                text = "1분 미만"
            else:
                minutes = rnd.randint(2, 28) if r < .28 else minutes + rnd.choice((-5, -3, -2, -1, 1, 2, 4, 8))
                minutes = minutes if 2 <= minutes <= 35 else rnd.randint(3, 14)
                text = f"약 {minutes}분"
        left -= 1
        remain.append(text)
    return tuple((p, n, m, r) for p, (_ph, n, m), r in zip(pct, frames, remain)), copied, big


def _install_plan(count, seed):
    """묶음 count 개의 흐름과 시작 초."""
    lines = [_timeline(seed + i) for i in range(count)]
    return lines, list(itertools.accumulate((len(f) for f, _n, _b in lines), initial=0))


@functools.lru_cache(None)
def _plans():
    return _install_plan(len(PARTS), 100), _install_plan(len(UPDATES), 200)


def _state(sec):
    """sec 초의 상태: 몇 번째 판(0 은 처음 설치, 그 뒤는 새로 찾은 업데이트), 판 안의 묶음 번호, 묶음 안의 초."""
    first, more = _plans()
    batch, (_lines, starts) = 0, first
    if sec >= starts[-1]:
        batch, sec = divmod(sec - starts[-1], more[1][-1])
        batch, starts = batch + 1, more[1]
    i = bisect.bisect_right(starts, sec) - 1
    return batch, i, sec - starts[i]


def _part(batch, i):
    """(이름, 폴더, 파일 이름들, 흐름, 복사할 수, 오래 걸린 파일, 판의 묶음 수)"""
    parts, plan = (UPDATES, _plans()[1]) if batch else (PARTS, _plans()[0])
    return parts[i] + plan[0][i] + (len(parts),)


def _entry(batch, i, k):
    """그 묶음 목록의 k 번째 줄: (한 일, 파일, KB)."""
    _name, folders, stems, _frames, total, big, _count = _part(batch, i)
    n = k + i * 37 + batch * 101
    folder, exts = folders[(k // 14) % len(folders)]
    stem = stems[(k * 5 + k // len(stems) + i) % len(stems)]
    tail = ("", "_util", "_view", "_model", "_ko", "_service", "_item")[(n * 3 + n // 7) % 7]
    num = k // (len(stems) * 7) + 1
    name = f"{folder}\\{stem}{tail}{f'_{num:02}' if num > 1 else ''}.{exts[k % len(exts)]}"
    verb = "복사함" if k < total else ("등록함", "확인함", "등록함")[k % 3]
    return verb, name, big.get(k) or 4 + (n * 379 + 113) % 1900


VERSION = "4.2.1"
WIZARD = 600, 452           # 설치 창의 크기. 이보다 꽤 큰 자리에는 탐색기 위에 띄운다
DIALOG, DIALOG_LINE = "#f0f0f0", "#d0d0d0"
DOWNLOADS = (("회의 자료", "powerpoint"), ("거래 명세서", "pdf"), ("견적서", "pdf"), ("현장 사진", "zip"), ("비품 구매 내역", "excel"),
             ("사내 공지", "pdf"), ("IMG_2041", "picture"), ("업무 협조 요청서", "word"), ("교육 이수증", "pdf"), ("출장비 정산서", "excel"),
             ("첨부 파일 모음", "zip"), ("사업자 등록증", "pdf"), ("연락망", "excel"), ("영수증", "picture"), ("제품 안내서", "pdf"),
             ("신규 입사자 안내", "word"), ("재고 실사표", "excel"), ("설문 결과", "excel"), ("납품 확인서", "pdf"), ("행사 일정", "picture"))


def _downloads(v):
    """설치 파일을 받아 둔 다운로드 폴더: 날짜 묶음마다 제목이 있고, 새것부터."""
    born = time.localtime(v.start(1))
    today = work._today(born)
    at = max(0, born.tm_hour * 60 + born.tm_min - 9)                        # 설치를 시작하기 조금 전에 받았다
    items = [(f"{v.name.replace(' ', '')}_설치_{VERSION}.exe", "install", today, at // 60, at % 60, "응용 프로그램", "186,432KB")]
    ago = 0
    for k in range(60):
        name, kind = DOWNLOADS[k * 7 % len(DOWNLOADS)]
        ago += (0, 1, 0, 3, 1, 2, 0, 5, 3, 1, 8, 4)[k % 12] + (k > 12) * (k % 5)
        day = work._before(today, ago) if ago else today - work.datetime.timedelta(days=1)
        name += ("", f"_{day:%Y%m%d}", " (1)", f"({day.month}월)")[(k * 3 + k // 20) % 4]
        items.append((f"{name}.{work.KINDS_OF[kind][1]}", kind, day, 9 + k * 5 % 9, k * 37 % 60, work.KINDS_OF[kind][0],
                      f"{(k * 397 + 53) % 2900 + 12:,}KB"))
    rows, last = [], ""
    week = today - work.datetime.timedelta(days=today.weekday())
    for r in items:
        gone = (today - r[2]).days
        group = ("오늘" if not gone else "어제" if gone == 1 else "이번 주 초" if r[2] >= week else
                 "지난 주" if r[2] >= week - work.datetime.timedelta(days=7) else "이번 달 초" if r[2].month == today.month and gone < 32 else
                 "지난 달" if gone < 62 else "올해 초" if r[2].year == today.year else "오래 전")
        if group != last:
            rows.append((group, "group") + (None,) * 5)
            last = group
        rows.append(r)
    return {"path": ("내 PC", "다운로드"), "rows": rows, "sel": 1, "size": "182MB"}


def install(v):
    p, W, H = v.p, v.W, v.H
    w, h = WIZARD
    if W < w + 170 or H < h + 100:
        p.fill(0, 0, W, H, DIALOG)
        _wizard(v, 0, 0, W, H, v.caption)
        return
    v.place, v.idle = _downloads(v), True
    work.explorer(v)
    x, y = round((W - w) / 2), round((H - h) * .45)
    for i in range(16, 0, -1):          # 창의 그림자
        p.box(x - i * 1.5, y - i * 1.5 + 7, w + i * 3, h + i * 3, QColor(0, 0, 0, 5), r=8 + i)
    whole = QPainterPath()
    whole.addRoundedRect(p.rect(x, y, w, h), 8 * p.s, 8 * p.s)
    p.q.save()
    p.q.setClipPath(whole)
    p.fill(x, y, w, h, DIALOG)
    _wizard(v, x, y, w, h, True)
    p.q.restore()
    p.box(x, y, w, h, line="#a9a9a9", r=8)


def _wizard(v, x, y, w, h, caption):
    """설치 창. 자리가 좁으면 덜 중요한 것부터 뺀다."""
    p = v.p
    ink, sub = "#1b1b1b", "#5f5f5f"
    batch, part, t = _state(v.step)
    title, _folders, _stems, frames, total, _big, count = _part(batch, part)
    pct, copied, lines, remaining = frames[t]
    phase = max(i for i, (_, at) in enumerate(PHASES) if pct >= at)
    y1 = y + h
    if caption and h >= 60:
        p.fill(x, y, w, 32, "#ffffff")
        bw = 0
        if w >= 130:
            for i, (code, c) in enumerate(((0xE921, ink), (0xE922, "#b8b8b8"), (0xE8BB, ink))):     # 크기는 바꿀 수 없는 창
                p.glyph(code, x + w - 46 * (3 - i) + 23, y + 16, 10, c)
            bw = 138
        if w >= 190:
            p.icon("install", x + 10, y + 8, 16)
            p.text(x + 33, y + 16, f"{v.name} {VERSION} 설치", 12, ink, w=w - bw - 40)
        y += 32
    if y1 - y >= 190:
        p.fill(x, y, w, 60, "#ffffff")
        icon = 36 if w >= 320 else 0
        p.text(x + 20, y + 20, "업데이트 설치 중" if batch else "설치 중", 13, ink, bold=True, w=w - 50 - icon)
        p.text(x + 28, y + 41, "추가 업데이트를 설치하는 동안 잠시 기다려 주세요." if batch else
               f"{v.name}을(를) 설치하는 동안 잠시 기다려 주세요.", 12, "#333333", w=w - 62 - icon)
        if icon:
            p.icon("install", x + w - 56, y + 12, icon)
        p.hline(x, y + 60, w, DIALOG_LINE)
        y += 61
    if y1 - y >= 120 and w >= 200:
        y1 -= 48
        p.hline(x, y1, w, DIALOG_LINE)
        p.hline(x, y1 + 1, w, "#ffffff")
        right = x + w - 14
        for name, on in (("취소", True), ("다음 >", False), ("< 뒤로", False)):
            right -= 82
            if right < x + 8:
                break
            p.box(right, y1 + 12, 78, 25, "#fdfdfd" if on else "#f5f5f5", "#bdbdbd" if on else "#dcdcdc", r=4)
            p.text(right, y1 + 24.5, name, 12, ink if on else "#a3a3a3", w=78, align="c")
        if right - x >= 150:
            p.text(x + 14, y1 + 24.5, f"{v.name} {VERSION}", 11.5, "#9a9a9a", w=right - x - 30)
    pad = 24 if w >= 360 else 10
    cx, cw = x + pad, w - 2 * pad
    if cw < 40 or y1 - y < 24:
        return
    y += 14 if y1 - y >= 110 else 4
    verb = ("복사", "등록", "바로 가기 만들기", "정리")[phase - 1]
    if phase:
        doing = f"{verb}: {_entry(batch, part, lines)[1]}"
    else:
        doing = "준비 중: " + ("디스크 공간 확인", "설치 파일 검사", "이전 설정 백업", "구성 요소 확인", "설치 목록 작성")[(t + 1) // 2 % 5]
    side = 48 if cw >= 160 else 0
    p.text(cx, y + 9, doing, 12, ink, w=cw - side)
    if side:
        p.text(cx + cw - 44, y + 9, f"{pct}%", 12, ink, w=44, align="r")
    y += 21
    if y1 - y >= 22:
        p.box(cx, y, cw, 17, "#e6e6e6", "#bcbcbc")
        p.fill(cx + 1, y + 1, (cw - 2) * pct / 100, 15, "#06b025")
        y += 25
    if y1 - y >= 24:
        p.text(cx, y + 8, f"남은 시간: {remaining}", 12, ink, w=cw * .5)
        if cw >= 330:
            p.text(cx + cw * .5, y + 8, f"{title} ({part + 1}/{count}) · 파일 {copied:,} / {total:,}개", 12, sub, w=cw * .5, align="r")
        y += 25
    if y1 - y >= 56 and cw >= 120:
        _details(p, cx, y, cw, y1 - y - 14, v.name, batch, part, lines, t)


def _details(p, x, y, w, h, name, batch, part, last, t):
    """설치 기록. 폴더가 바뀔 때마다 출력 폴더를 적고, 맨 아랫줄이 지금 하는 것이다."""
    p.box(x, y, w, h, "#ffffff", "#a0a0a0")
    rows = max(1, int((h - 8) // 17))
    out, b, i, k = [], batch, part, last
    while len(out) < rows:
        if k < 0:                                           # 앞 묶음으로
            if not (b or i):
                break
            i, b = (i - 1, b) if i else (len(UPDATES if b > 1 else PARTS) - 1, b - 1)
            k = _part(b, i)[3][-1][2] - 1
        verb, file, _size = _entry(b, i, k)
        folder, _, stem = file.rpartition("\\")
        now = k == last and (b, i) == (batch, part)
        verb = {"복사함": "복사", "등록함": "등록", "확인함": "확인"}[verb]
        out.append(f"{verb}: {stem}... {(t * 37 + k * 11) % 90 + 5 if now else 100}%")
        if not k or _entry(b, i, k - 1)[1].rpartition("\\")[0] != folder:
            out.append(f"출력 폴더: C:\\Program Files\\{name}\\{folder}")
        k -= 1
    lines = out[:rows][::-1]
    bar = 17 if w >= 60 else 0
    for n, line in enumerate(lines):
        p.text(x + 6, y + 13 + n * 17, line, 12, "#222222", w=w - 12 - bar)
    if bar:
        done = sum(_part(batch, j)[3][-1][2] for j in range(part)) + last + 1
        scrollbar(p, x + w - bar, y + 1, h - 2, max(.08, rows / max(1, done)), 1.0, "#f0f0f0", "#cdcdcd")


def _install_icon(p):
    p.box(3, 12, 26, 17, "#c98a3c", r=2)
    p.box(3, 12, 26, 5, "#e2ab5e", r=2)
    p.path([(13, 2), (19, 2), (19, 13), (24, 13), (16, 22), (8, 13), (13, 13)], "#ffffff", 1.2, "#1a73d9", True)


# ───────────────────────── 도면 ─────────────────────────

BG, PANEL, BAR, EDGE, TEXT, DIM_TEXT = "#212830", "#3b4453", "#2b323c", "#20262e", "#e4e8ee", "#9aa4b3"
WHITE, CYAN, YELLOW, GREEN, MAGENTA, RED, GREY = "#e6e9ee", "#45d6e6", "#e8d44d", "#62c768", "#d074d6", "#e0605c", "#7d8796"
LAYERS = (("0", WHITE), ("A-WALL", WHITE), ("A-COL", YELLOW), ("A-DOOR", YELLOW), ("A-WIND", CYAN), ("A-FURN", MAGENTA),
          ("A-STAIR", CYAN), ("A-DIM", GREEN), ("A-GRID", RED), ("A-TEXT", WHITE), ("A-SYMB", GREEN), ("A-TITLE", GREY),
          ("E-LIGHT", YELLOW), ("M-SANI", CYAN), ("Defpoints", GREY))
XS = (0, 5000, 10000, 15000, 20000, 25000, 30000)
YS = (0, 3500, 7000, 9500, 16000)
SHEET = (-5800, -4600, 38600, 21400)        # 왼쪽, 아래, 오른쪽, 위 (mm)
# 벽: (가로인가, 위치, 시작, 끝, 두께)
WALLS = ((True, 0, 0, 30000, 300), (True, 16000, 0, 30000, 300), (False, 0, 0, 16000, 300), (False, 30000, 0, 16000, 300),
         (True, 7000, 0, 30000, 180), (True, 9500, 0, 30000, 180), (False, 5000, 0, 7000, 180), (False, 10000, 0, 7000, 180),
         (False, 15000, 0, 7000, 180), (False, 20000, 0, 7000, 180), (False, 15000, 9500, 16000, 180),
         (False, 25000, 9500, 16000, 180), (False, 7500, 0, 7000, 120))
# 문: (가로벽인가, 위치, 시작, 폭, 열리는 쪽, 양여닫이)
DOORS = ((True, 7000, 2000, 1200, -1, False), (True, 7000, 5700, 900, -1, False), (True, 7000, 8300, 900, -1, False),
         (True, 7000, 11000, 900, -1, False), (True, 7000, 16200, 900, -1, False), (True, 7000, 21500, 1800, -1, True),
         (True, 9500, 1800, 900, 1, False), (True, 9500, 12300, 900, 1, False), (True, 9500, 16000, 1800, 1, True),
         (True, 9500, 26200, 900, 1, False), (True, 0, 24000, 1800, 1, True), (False, 0, 7700, 1100, 1, False))
WINDOWS = tuple((True, 16000, x + 1100, 2800) for x in XS[:5]) + tuple((True, 0, x + 1300, 2400) for x in (0, 10000, 20000)) + (
    (True, 0, 27000, 2000), (False, 30000, 1800, 3400), (False, 30000, 11000, 3400), (False, 0, 11000, 3400),
    (False, 0, 2000, 2600))
ROOMS = (("사무실", 7500, 12750, 97.5), ("회의실", 20000, 15150, 65.0), ("창고", 27500, 15000, 32.5), ("복도", 9000, 8250, 75.0),
         ("계단", 2500, 6400, 35.0), ("남자 화장실", 6250, 4700, 17.5), ("여자 화장실", 8750, 4700, 17.5), ("탕비실", 12500, 5600, 35.0),
         ("전산실", 17500, 5700, 35.0), ("사무실", 25000, 5800, 70.0))
FINISH = (("실명", "바닥", "벽", "천장"), ("사무실", "카펫타일", "수성페인트", "흡음텍스"), ("회의실", "카펫타일", "흡음패널", "석고보드"),
          ("복도", "자기질타일", "수성페인트", "흡음텍스"), ("탕비실", "자기질타일", "타일", "석고보드"), ("화장실", "자기질타일", "도기질타일", "알루미늄"),
          ("전산실", "이중바닥", "수성페인트", "흡음텍스"), ("창고", "에폭시", "수성페인트", "노출"), ("계단", "화강석", "수성페인트", "수성페인트"))
OPENINGS = (("기호", "규격 (W×H)", "수량", "비고"), ("SD-1", "900×2100", "8", "강제문"), ("SD-2", "1200×2100", "1", "방화문"),
            ("WD-1", "1800×2100", "2", "양여닫이"), ("AD-1", "1800×2400", "1", "출입문"), ("AW-1", "2800×1500", "5", "복층유리"),
            ("AW-2", "2400×1500", "3", "복층유리"), ("AW-3", "3400×1500", "3", "복층유리"), ("AW-4", "2000×1500", "1", "복층유리"))


class _Draft:
    """mm 좌표(위가 +)로 그리는 붓. k = mm 당 u."""

    def __init__(self, p, k, ox, oy):
        self.p, self.k, self.ox, self.oy = p, k, ox, oy

    def at(self, x, y):
        return self.ox + x * self.k, self.oy - y * self.k

    def line(self, x1, y1, x2, y2, c):
        (a, b), (d, e) = self.at(x1, y1), self.at(x2, y2)
        if x1 == x2:
            self.p.vline(a, e if e < b else b, abs(e - b), c)
        elif y1 == y2:
            self.p.hline(min(a, d), b, abs(d - a), c)
        else:
            self.p.path([(a, b), (d, e)], c, .8)

    def rect(self, x, y, w, h, c, fill=None):
        a, b = self.at(x, y + h)
        if fill:
            self.p.fill(a, b, w * self.k, h * self.k, fill)
        if c:
            self.line(x, y, x + w, y, c)
            self.line(x, y + h, x + w, y + h, c)
            self.line(x, y, x, y + h, c)
            self.line(x + w, y, x + w, y + h, c)

    def circle(self, x, y, r, c, fill=None):
        a, b = self.at(x, y)
        self.p.circle(a, b, r * self.k, fill, c)

    def arc(self, x, y, r, a0, a1, c):
        pts = [self.at(x + r * math.cos(math.radians(a0 + (a1 - a0) * i / 12)),
                       y + r * math.sin(math.radians(a0 + (a1 - a0) * i / 12))) for i in range(13)]
        self.p.path(pts, c, .8)

    def poly(self, pts, c, fill=None):
        self.p.path([self.at(*q) for q in pts], c, .8, fill, True)

    def text(self, x, y, t, mm, c, turn=False, bold=False):
        """(x, y)를 가운데로. 너무 작으면 그리지 않는다."""
        p, size = self.p, min(40, mm * self.k)
        if size < 6:
            return
        a, b = self.at(x, y)
        tw = p.width(t, size, bold=bold)
        if turn:
            p.q.save()
            p.q.translate(p.px(a), p.px(b))
            p.q.rotate(-90)
            p.text(-tw / 2, 0, t, size, c, bold=bold)
            p.q.restore()
        else:
            p.text(a - tw / 2, b, t, size, c, bold=bold)

    def dashdot(self, x1, y1, x2, y2, c):
        pen = QPen(QColor(c), 1)
        pen.setDashPattern([14, 4, 2, 4])
        self.p.q.setPen(pen)
        (a, b), (d, e) = self.at(x1, y1), self.at(x2, y2)
        px = self.p.px
        self.p.q.drawLine(px(a), px(b), px(d), px(e))


def _walls(d):
    p = d.p
    # 굵게 한 번, 안쪽을 바탕색으로 한 번 더 칠하면 만나는 곳이 깔끔한 두 줄 벽이 된다
    for inner in (False, True):
        for hor, at, a, b, th in WALLS:
            x, y, w, h = (a - th / 2, at - th / 2, b - a + th, th) if hor else (at - th / 2, a - th / 2, th, b - a + th)
            sx, sy = d.at(x, y + h)
            rc = p.rect(sx, sy, w * d.k, h * d.k)
            if inner:
                t = max(1, int(p.s))
                p.q.fillRect(rc.adjusted(t, t, -t, -t), QColor(BG))
            else:
                p.q.fillRect(rc, QColor(WHITE))

    def cut(hor, at, a, w, th):
        x, y, cw, ch = (a, at - th / 2 - 30, w, th + 60) if hor else (at - th / 2 - 30, a, th + 60, w)
        sx, sy = d.at(x, y + ch)
        p.fill(sx, sy, cw * d.k, ch * d.k, BG)
        for e in (a, a + w):
            if hor:
                d.line(e, at - th / 2, e, at + th / 2, WHITE)
            else:
                d.line(at - th / 2, e, at + th / 2, e, WHITE)

    def thick(at):
        return 300 if at in (0, 16000, 30000) else 180

    for hor, at, a, w, side, double in DOORS:
        cut(hor, at, a, w, thick(at))
        leaf = w / 2 if double else w
        ends = ((a, 1), (a + w, -1)) if double else ((a, 1),)
        for hinge, way in ends:
            if hor:
                y = at + side * thick(at) / 2
                d.line(hinge, y, hinge, y + side * leaf, YELLOW)
                d.arc(hinge, y, leaf, 90 * side, 0 if way > 0 and side > 0 else 180 * side if way < 0 else 0, GREY)
            else:
                x = at + side * thick(at) / 2
                d.line(x, hinge, x + side * leaf, hinge, YELLOW)
                d.arc(x, hinge, leaf, 0, 90, GREY)
    for hor, at, a, w in WINDOWS:
        cut(hor, at, a, w, 300)
        for off in (-150, -35, 35, 150):
            c = CYAN if abs(off) < 100 else WHITE
            if hor:
                d.line(a, at + off, a + w, at + off, c)
            else:
                d.line(at + off, a, at + off, a + w, c)
    for x in XS:
        for y in (0, 7000, 9500, 16000):
            if x in (0, 30000) or y in (0, 16000):
                d.rect(x - 250, y - 250, 500, 500, YELLOW, "#5b5a3a")
                d.line(x - 250, y - 250, x + 250, y + 250, YELLOW)


def _desk(d, x, y, face):
    """책상과 의자. face = 의자가 놓이는 쪽(+1 위, -1 아래)."""
    d.rect(x, y, 1500, 750, MAGENTA)
    d.rect(x + 450, y + (90 if face > 0 else 510), 600, 150, GREY)
    cy = y + (1120 if face > 0 else -370)
    d.circle(x + 750, cy, 270, MAGENTA)
    d.arc(x + 750, cy, 340, 40 * face, 140 * face, MAGENTA)


def _furniture(d):
    for x in (1300, 5500, 9700):                # 사무실 책상 묶음
        for i in range(2):
            _desk(d, x + i * 1500, 13900, 1)
            _desk(d, x + i * 1500, 11150, -1)
        d.line(x, 14700, x + 3000, 14700, GREY)
        d.line(x, 11100, x + 3000, 11100, GREY)
    for y in (10700, 12400, 14100):
        d.rect(13900, y, 600, 1200, MAGENTA)
    # 회의실
    d.rect(17200, 11500, 5600, 2000, MAGENTA)
    d.rect(17350, 11650, 5300, 1700, GREY)
    for i in range(6):
        d.circle(17700 + i * 920, 13900, 260, MAGENTA)
        d.circle(17700 + i * 920, 11100, 260, MAGENTA)
    d.circle(16600, 12500, 260, MAGENTA)
    d.circle(23400, 12500, 260, MAGENTA)
    d.rect(24550, 11300, 180, 2400, CYAN)
    # 창고 선반
    for x in (25500, 27200, 28900):
        for i in range(3):
            d.rect(x, 10400 + i * 1200, 700, 1200, MAGENTA)
            d.line(x, 10400 + i * 1200, x + 700, 11600 + i * 1200, GREY)
    # 계단
    for side in (250, 2650):
        for i in range(15):
            d.line(side, 1600 + i * 280, side + 2100, 1600 + i * 280, CYAN)
        d.line(side, 1600, side, 5520, CYAN)
        d.line(side + 2100, 1600, side + 2100, 5520, CYAN)
    d.line(1300, 1900, 1300, 5200, WHITE)
    d.poly(((1150, 5000), (1300, 5400), (1450, 5000)), WHITE, WHITE)
    d.text(1300, 1150, "UP", 320, WHITE)
    d.line(3700, 1900, 3700, 5200, WHITE)
    d.poly(((3550, 2100), (3700, 1700), (3850, 2100)), WHITE, WHITE)
    d.text(3700, 1150, "DN", 320, WHITE)
    # 화장실
    for x0 in (5150, 7650):
        for i in range(2):
            x = x0 + i * 1100
            d.rect(x, 250, 1100, 1700, WHITE)
            d.rect(x + 330, 300, 440, 200, CYAN)
            d.circle(x + 550, 800, 250, CYAN)
        for i in range(3):
            d.rect(x0 + 100 + i * 700, 2900, 560, 500, CYAN)
            d.circle(x0 + 380 + i * 700, 3140, 170, CYAN)
    # 탕비실
    d.rect(10200, 250, 4600, 650, MAGENTA)
    d.rect(11000, 340, 900, 470, CYAN)
    d.circle(11450, 575, 110, CYAN)
    d.rect(13800, 340, 700, 470, MAGENTA)
    d.circle(12500, 3000, 700, MAGENTA)
    for dx, dy in ((-1100, 0), (1100, 0), (0, 1100), (0, -1100)):
        d.circle(12500 + dx, 3000 + dy, 270, MAGENTA)
    # 전산실
    for y in (900, 3200):
        for i in range(5):
            x = 15800 + i * 700
            d.rect(x, y, 700, 1100, MAGENTA)
            d.line(x, y, x + 700, y + 1100, GREY)
            d.line(x, y + 1100, x + 700, y, GREY)
    # 아래쪽 사무실
    for i in range(3):
        for j in range(2):
            _desk(d, 21000 + i * 1500, 3500 if j else 2700, 1 if j else -1)
    d.line(21000, 3480, 25500, 3480, GREY)
    d.rect(28900, 700, 800, 3000, MAGENTA)
    for i in range(1, 4):
        d.line(28900, 700 + i * 750, 29700, 700 + i * 750, MAGENTA)


def _dims(d, hor, at, points, ext):
    """points 사이 치수. at = 치수선 위치, ext = 보조선이 시작하는 위치."""
    for q in points:
        if hor:
            d.line(q, ext, q, at + 250, GREEN)
            d.line(q - 130, at - 130, q + 130, at + 130, GREEN)
        else:
            d.line(ext, q, at - 250, q, GREEN)
            d.line(at - 130, q - 130, at + 130, q + 130, GREEN)
    if hor:
        d.line(points[0], at, points[-1], at, GREEN)
    else:
        d.line(at, points[0], at, points[-1], GREEN)
    for a, b in zip(points, points[1:]):
        if hor:
            d.text((a + b) / 2, at + 320, f"{b - a:,}", 380, GREEN)
        else:
            d.text(at - 320, (a + b) / 2, f"{b - a:,}", 380, GREEN, True)


def _table(d, x, y, title, rows, widths):
    """왼쪽 위 (x, y)인 도면 속 표."""
    total, rh = sum(widths), 850
    d.text(x + total / 2, y + 700, title, 520, WHITE, bold=True)
    for i in range(len(rows) + 1):
        d.line(x, y - i * rh, x + total, y - i * rh, GREY)
    cx = x
    for c, w in enumerate((*widths, 0)):
        d.line(cx, y, cx, y - len(rows) * rh, GREY)
        for i, row in enumerate(rows[:len(rows) if w else 0]):
            d.text(cx + w / 2, y - i * rh - rh / 2, row[c], 340, CYAN if i == 0 else WHITE)
        cx += w


def _plan(v, d, left_mm, right_mm):
    """평면도 한 장. left_mm, right_mm = 도면 양옆에 남는 너비."""
    for i, x in enumerate(XS):
        d.dashdot(x, -2300, x, 19300, RED)
        d.circle(x, 19900, 600, GREEN)
        d.text(x, 19900, f"X{i + 1}", 520, WHITE)
    for i, y in enumerate(YS):
        d.dashdot(-3700, y, 31500, y, RED)
        d.circle(-4300, y, 600, GREEN)
        d.text(-4300, y, f"Y{i + 1}", 520, WHITE)
    _walls(d)
    _furniture(d)
    for name, x, y, area in ROOMS:
        small = name.endswith("화장실")
        for t, dy, mm, c in ((name, 0, 370 if small else 480, WHITE), (f"{area:.1f}㎡", -520, 340, DIM_TEXT)):
            size = mm * d.k
            if size >= 6:
                a, b = d.at(x, y + dy)
                tw = d.p.width(t, size)
                d.p.fill(a - tw / 2 - 2, b - size * .65, tw + 4, size * 1.3, BG)
                d.text(x, y + dy, t, mm, c)
    _dims(d, True, 17300, XS, 16500)
    _dims(d, True, 18500, (0, 30000), 16500)
    _dims(d, False, -2000, YS, -450)
    _dims(d, False, -3200, (0, 16000), -450)
    _dims(d, True, -1500, (0, 1300, 3700, 11300, 13700, 21300, 23700, 24000, 25800, 27000, 29000, 30000), -450)
    for y, ly in ((16350, 16850), (-2350, -2850)):         # 단면 표시 A-A
        d.circle(13100, ly, 360, WHITE)
        d.text(13100, ly, "A", 420, WHITE)
        d.line(12500, y - 250, 12500, y + 750 if y > 0 else y - 750, WHITE)
        d.poly(((12500, ly + 250), (12050, ly), (12500, ly - 250)), WHITE, WHITE)
    d.text(20000, -3050, "1층 평면도", 750, WHITE, bold=True)
    d.line(17400, -3600, 22600, -3600, WHITE)
    d.line(17400, -3720, 22600, -3720, WHITE)
    d.text(20000, -4100, "축척  1 : 100", 420, DIM_TEXT)
    # 방위표
    d.circle(34800, 17600, 1300, GREEN)
    d.poly(((34800, 18900), (34200, 16750), (34800, 17200)), GREEN, GREEN)
    d.poly(((34800, 18900), (35400, 16750), (34800, 17200)), GREEN)
    d.text(34800, 19500, "N", 700, WHITE, bold=True)
    for i, t in enumerate(("1. 치수 단위는 mm 임.", "2. 실측 후 시공할 것.", "3. 마감은 실내재료", "    마감표를 따를 것.", "4. 창호는 창호도 참조.")):
        a, b = d.at(32000, 14200 - i * 650)
        if 360 * d.k >= 6:
            d.p.text(a, b, t, 360 * d.k, WHITE)
    # 표제란
    x, w = 31900, 6300
    d.rect(x, -4200, w, 8400, WHITE)
    date = f"{v.now.tm_year}-{v.now.tm_mon:02}-{v.now.tm_mday:02}"
    rows = (("공사명", "사옥 내부 공사"), ("도면명", "1층 평면도"), ("축척", "1 : 100"), ("날짜", date), ("작성", "김민수 대리"),
            ("검토", "이서연 과장"), ("도면번호", "A - 101"))
    for i, (label, value) in enumerate(rows):
        y = 4200 - i * 1200
        d.line(x, y - 1200, x + w, y - 1200, WHITE)
        d.text(x + 900, y - 600, label, 340, DIM_TEXT)
        d.text(x + 4050, y - 600, value, 440 if i < 6 else 620, YELLOW if i == 6 else WHITE)
    d.line(x + 1800, -4200, x + 1800, 4200, WHITE)
    a, b = SHEET[0] - 200, SHEET[2] + 200
    d.rect(a, SHEET[1] - 200, b - a, SHEET[3] - SHEET[1] + 400, GREY)
    if left_mm >= 16000:
        _table(d, a - 15000, 17000, "실내재료 마감표", FINISH, (3000, 3600, 3600, 3400))
    if right_mm >= 16000:
        _table(d, b + 1400, 17000, "창호 일람표", OPENINGS, (2600, 4400, 2000, 3600))


def _drawing(v, x0, y0, x1, y1):
    p, w, h = v.p, x1 - x0, y1 - y0
    if w < 4 or h < 4:
        return
    p.fill(x0, y0, w, h, BG)
    _clip(p, x0, y0, w, h)
    cell = 22
    for i in range(1, int(w / cell) + 1):
        p.vline(x0 + i * cell, y0, h, "#2f3844" if i % 5 == 0 else "#272f39")
    for i in range(1, int(h / cell) + 1):
        p.hline(x0, y1 - i * cell, w, "#2f3844" if i % 5 == 0 else "#272f39")
    cube = w >= 620 and h >= 340
    mr = 92 if cube else 8
    ml = 16
    sw, sh = SHEET[2] - SHEET[0], SHEET[3] - SHEET[1]
    fit = min((w - ml - mr) / sw, (h - 28) / sh)
    k, cx, cy = fit, (SHEET[0] + SHEET[2]) / 2, (SHEET[1] + SHEET[3]) / 2
    if fit < .019:                              # 작은 창에서는 건물 쪽만 크게
        k, cx, cy = max(.018, min(.019, (w - 16) / 34000, h / 19500)), 14000, 8300
        cube = False
    mid = x0 + ml + (w - ml - mr) / 2
    spare = ((w - ml - mr) / k - sw) / 2 if k == fit else 0
    d = _Draft(p, k, mid - cx * k, y0 + h / 2 + cy * k)
    _plan(v, d, spare, spare)
    if w >= 200 and h >= 120:
        a, b = x0 + 24, y1 - 24
        p.path([(a, b), (a + 46, b)], RED, 1.6)
        p.path([(a, b), (a, b - 46)], GREEN, 1.6)
        p.box(a - 5, b - 5, 10, 10, line=WHITE)
        p.text(a + 50, b, "X", 12, WHITE)
        p.text(a - 4, b - 56, "Y", 12, WHITE)
    if cube:
        a, b = x1 - 54, y0 + 56
        p.circle(a, b, 33, line="#6b7687", lw=7)
        for t, dx, dy in (("북", 0, -33), ("남", 0, 33), ("동", 33, 0), ("서", -33, 0)):
            p.text(a + dx - 8, b + dy, t, 9.5, "#ffffff", w=16, align="c")
        p.box(a - 17, b - 17, 34, 34, "#a9b3c2", "#d5dbe5")
        p.text(a - 17, b, "평면도", 10, "#222a35", w=34, align="c")
        p.box(a - 24, b + 46, 48, 18, "#343d4a", "#55606f", r=3)
        p.text(a - 24, b + 55, "WCS", 10, TEXT, w=48, align="c")
    if w >= 140 and h >= 90:
        mx, my = x0 + w * .44, y0 + h * .48
        arm = min(max(w, h) * .05, 90)
        p.hline(mx - arm, my, arm * 2, "#ffffff")
        p.vline(mx, my - arm, arm * 2, "#ffffff")
        p.box(mx - 4, my - 4, 8, 8, line="#ffffff")
    p.q.restore()


def _tool(p, kind, cx, cy, c=TEXT):
    """리본의 작은 선 아이콘(16×16)."""
    x, y = cx - 8, cy - 8

    def line(*pts, col=c):
        p.path([(x + a, y + b) for a, b in pts], col, 1.2)
    if kind == "line":
        line((2, 14), (14, 2))
        p.box(x, y + 12, 4, 4, CYAN)
        p.box(x + 12, y, 4, 4, CYAN)
    elif kind == "poly":
        line((1, 14), (5, 4), (10, 11), (15, 2))
    elif kind == "circle":
        p.circle(cx, cy, 7, line=c, lw=1.2)
        p.box(cx - 1.5, cy - 1.5, 3, 3, CYAN)
    elif kind == "arc":
        line((1, 14), (2, 8), (5, 4), (9, 2), (15, 2))
        p.box(x, y + 12, 4, 4, CYAN)
    elif kind == "rect":
        p.box(x + 1, y + 3, 14, 10, line=c, lw=1.2)
    elif kind == "hatch":
        p.box(x + 1, y + 1, 14, 14, line=c)
        for a in (6, 11):
            line((1, a), (a, 1))
            line((a, 15), (15, a))
        line((1, 15), (15, 1))
    elif kind == "move":
        line((8, 1), (8, 15))
        line((1, 8), (15, 8))
        for a, b, e, f, g, h in ((5, 4, 8, 1, 11, 4), (5, 12, 8, 15, 11, 12), (4, 5, 1, 8, 4, 11), (12, 5, 15, 8, 12, 11)):
            line((a, b), (e, f), (g, h))
    elif kind == "copy":
        p.circle(x + 6, y + 6, 5, line=c)
        p.circle(x + 10, y + 10, 5, line=CYAN)
    elif kind == "turn":
        line((13, 4), (10, 2), (5, 2), (2, 6), (2, 11), (5, 14), (11, 14), (14, 10))
        line((13, 0), (13, 4), (9, 4))
    elif kind == "trim":
        line((2, 2), (12, 12))
        line((14, 2), (4, 12))
        p.circle(x + 3, y + 13, 2.3, line=c)
        p.circle(x + 13, y + 13, 2.3, line=c)
    elif kind == "mirror":
        line((8, 0), (8, 16), col=CYAN)
        line((1, 13), (6, 4), (6, 13), (1, 13))
        line((15, 13), (10, 4), (10, 13), (15, 13))
    elif kind == "offset":
        line((2, 15), (2, 2), (15, 2))
        line((7, 15), (7, 7), (15, 7), col=CYAN)
    elif kind == "text":
        p.text(x, cy, "A", 16, c, bold=True, w=16, align="c")
    elif kind == "dim":
        line((2, 3), (2, 14))
        line((14, 3), (14, 14))
        line((2, 6), (14, 6), col=GREEN)
    elif kind == "leader":
        line((1, 15), (7, 5), (15, 5))
        line((1, 15), (1, 10))
        line((1, 15), (5, 13))
    elif kind == "table":
        p.box(x + 1, y + 2, 14, 12, line=c)
        line((1, 6), (15, 6))
        line((8, 2), (8, 14))
    elif kind == "layer":
        for i, col in enumerate((CYAN, c, c)):
            p.path([(cx - 8, y + 4 + i * 4), (cx, y + i * 4), (cx + 8, y + 4 + i * 4), (cx, y + 8 + i * 4)], col, 1.1, None, True)
    elif kind == "block":
        p.box(x + 2, y + 2, 9, 9, line=c)
        p.box(x + 7, y + 7, 8, 8, BAR, CYAN)
    else:
        p.box(x + 3, y + 1, 10, 14, line=c)
        line((5, 5), (11, 5))
        line((5, 8), (11, 8))
        line((5, 11), (9, 11))


# 묶음: (이름, 큰 단추, 작은 단추 열 수, 작은 단추)
RIBBON = (("그리기", (("line", "선"), ("poly", "폴리선"), ("circle", "원"), ("arc", "호")), 2, ("rect", "hatch")),
          ("수정", (), 4, ("move", "turn", "trim", "copy", "mirror", "offset", "rect", "block")),
          ("주석", (("text", "문자"), ("dim", "치수")), 1, ("leader", "table")),
          ("도면층", (("layer", "특성"),), 0, ()),
          ("블록", (("block", "삽입"),), 2, ("prop", "text", "rect")),
          ("특성", (("prop", "일치"),), 0, ()))


def _ribbon(v, y):
    p, W = v.p, v.W
    p.fill(0, y, W, 86, PANEL)
    x = 6
    for name, big, cols, small in RIBBON:
        extra = 150 if name in ("도면층", "특성") else 0
        rows = (len(small) + cols - 1) // cols if cols else 0
        w = len(big) * 44 + cols * 24 + extra + 12
        if x + w > W - 4:
            break
        bx = x + 4
        for kind, label in big:
            _tool(p, kind, bx + 20, y + 22)
            p.text(bx, y + 46, label, 11.5, TEXT, w=40, align="c")
            bx += 44
        for i, kind in enumerate(small[:cols * rows]):
            _tool(p, kind, bx + i % cols * 24 + 12, y + 14 + i // cols * 22)
        bx += cols * 24
        if extra:
            rowsdata = ((("A-WALL", WHITE), ("A-DOOR", YELLOW), ("A-DIM", GREEN)) if name == "도면층" else
                        (("ByLayer", WHITE), ("─── ByLayer", WHITE), ("━━ 0.25 mm", WHITE)))
            for i, (t, col) in enumerate(rowsdata):
                ry = y + 5 + i * 20
                p.box(bx + 2, ry, extra - 8, 18, "#303846", "#566072", r=2)
                if i == 0 or name == "도면층":
                    p.box(bx + 7, ry + 4, 10, 10, col, "#8a94a4")
                    p.text(bx + 22, ry + 9, t, 11, TEXT, w=extra - 44)
                else:
                    p.text(bx + 7, ry + 9, t, 11, TEXT, w=extra - 30)
                p.chevron(bx + extra - 14, ry + 9, DIM_TEXT, 2.5)
        p.text(x, y + 75, name, 11, DIM_TEXT, w=w, align="c")
        x += w
        p.vline(x, y + 5, 76, "#566072")


def _panels(v, x, y, w, h):
    p = v.p
    p.fill(x, y, w, h, BAR)
    p.vline(x, y, h, EDGE, 2)
    _clip(p, x, y, w, h)

    def head(y, t):
        p.fill(x + 2, y, w, 26, PANEL)
        p.text(x + 12, y + 13, t, 12, TEXT, bold=True)
        p.glyph(0xE8BB, x + w - 14, y + 13, 8, DIM_TEXT)
        return y + 26

    cy = head(y, "특성")
    p.box(x + 8, cy + 5, w - 16, 22, "#303846", "#566072", r=2)
    p.text(x + 14, cy + 16, "선택 항목 없음", 12, TEXT)
    p.chevron(x + w - 18, cy + 16, DIM_TEXT)
    cy += 34
    for section, rows in (("일반", (("색상", "ByLayer"), ("도면층", "A-WALL"), ("선종류", "ByLayer"), ("선종류 축척", "1.0000"),
                                   ("선가중치", "ByLayer"), ("투명도", "ByLayer"), ("두께", "0.0000"))),
                          ("3D 시각화", (("재료", "ByLayer"),)),
                          ("뷰", (("중심 X", "14862.5000"), ("중심 Y", "8120.0000"), ("높이", "27400.0000"), ("폭", "51180.0000")))):
        p.fill(x + 2, cy, w - 2, 20, "#353e4b")
        p.chevron(x + 12, cy + 10, DIM_TEXT)
        p.text(x + 22, cy + 10, section, 11.5, TEXT, bold=True)
        cy += 20
        for label, value in rows:
            p.text(x + 14, cy + 10, label, 11.5, DIM_TEXT, w=w * .42)
            p.text(x + w * .48, cy + 10, value, 11.5, TEXT, w=w * .5)
            p.hline(x + 2, cy + 20, w, "#39424f")
            p.vline(x + w * .46, cy, 20, "#39424f")
            cy += 20
    cy = head(cy + 6, "도면층")
    p.text(x + 12, cy + 12, "현재 도면층: A-WALL", 11.5, TEXT, w=w - 24)
    cy += 24
    p.fill(x + 2, cy, w - 2, 20, "#353e4b")
    for t, dx in (("켜기", 10), ("동결", 38), ("색상", 66), ("이름", 96)):
        p.text(x + dx, cy + 10, t, 11, DIM_TEXT)
    cy += 20
    for name, colour in LAYERS:
        if cy + 20 > y + h:
            break
        if name == "A-WALL":
            p.fill(x + 2, cy, w - 2, 20, "#40557a")
        off = name in ("E-LIGHT", "Defpoints")
        p.circle(x + 20, cy + 10, 4.5, None if off else YELLOW, YELLOW if not off else GREY)
        p.circle(x + 48, cy + 10, 4, line=CYAN)
        p.box(x + 72, cy + 5, 10, 10, colour, "#8a94a4")
        p.text(x + 96, cy + 10, name, 11.5, TEXT, w=w - 104)
        cy += 20
    p.q.restore()


def cad(v):
    p, W, H = v.p, v.W, v.H
    name = v.name or "1층 평면도"
    if not name.lower().endswith(".dwg"):
        name += ".dwg"
    p.fill(0, 0, W, H, BG)
    y = 0
    if v.caption and H >= 60:
        p.fill(0, 0, W, 32, "#1b2027")
        bw = caption_buttons(v, 32, TEXT) if W >= 130 else 0
        if W >= 190:
            p.icon("cad", 8, 8, 16)
            x = 32
            if W >= 700:
                for code in (0xE7C3, 0xE8E5, 0xE74E, 0xE749, 0xE7A7, 0xE7A6):
                    p.glyph(code, x + 10, 16, 13, TEXT)
                    x += 28
            title = f"도면 편집기 - {name}"
            tw = p.width(title, 12)
            p.text(max(x + 8, min((W - tw) / 2, W - bw - tw - 8)), 16, title, 12, TEXT, w=W - bw - x - 16)
        y = 32
    if H - y >= 330 and W >= 240:
        p.fill(0, y, W, 26, "#2b323c")
        x = 4
        for i, t in enumerate(("홈", "삽입", "주석", "파라메트릭", "뷰", "관리", "출력", "협업")):
            tw = p.width(t, 12) + 24
            if x + tw > W:
                break
            if i == 0:
                p.fill(x, y + 2, tw, 24, PANEL)
            p.text(x + 12, y + 14, t, 12, TEXT if i == 0 else "#c3cad5")
            x += tw
        y += 26
        _ribbon(v, y)
        y += 86
    if H - y >= 180:
        p.fill(0, y, W, 28, "#1b2027")
        x = 4
        for i, t in enumerate(("시작", name + "*", "2층 평면도.dwg")):
            tw = min(200, p.width(t, 12) + (44 if i else 24))
            if x + tw > W - 30:
                continue
            p.box(x, y + 4, tw - 2, 24, PANEL if i == 1 else "#2b323c")
            p.text(x + 10, y + 16, t, 12, TEXT if i == 1 else DIM_TEXT, w=tw - (34 if i else 18))
            if i:
                p.glyph(0xE8BB, x + tw - 14, y + 16, 8, DIM_TEXT)
            x += tw
        p.glyph(0xE710, x + 14, y + 16, 11, DIM_TEXT)
        y += 28
    status = 26 if H - y >= 90 else 0
    command = 78 if H - y >= 300 and W >= 260 else 0
    bottom = H - status - command
    side = 264 if W >= 1180 and bottom - y >= 300 else 0
    _drawing(v, 0, y, W - side, bottom)
    if side:
        _panels(v, W - side, y, side, bottom - y)
    if command:
        p.fill(0, bottom, W, command, "#2b323c")
        p.hline(0, bottom, W, EDGE, 2)
        for i, t in enumerate(("명령: Z  ZOOM  전체(A)/범위(E)/윈도우(W) <실시간>: E", "명령: _DIMLINEAR  첫 번째 치수보조선 원점 지정:",
                               "치수 문자 = 5000")):
            p.text(10, bottom + 12 + i * 16, t, 11.5, DIM_TEXT, "ko", w=W - 20)
        iy = bottom + 53
        p.box(6, iy, W - 12, 21, "#e9ecf1", "#8a94a4", r=2)
        used = p.text(14, iy + 10.5, "명령: _LINE 첫 번째 점 지정:", 12, "#151a21", "ko", w=W - 34)
        p.vline(14 + used + 5, iy + 4, 13, "#151a21")
    if status:
        sy = H - status
        p.fill(0, sy, W, status, "#1b2027")
        x = 4
        for i, t in enumerate(("모형", "배치1", "배치2")):
            tw = p.width(t, 11.5) + 22
            if x + tw > W:
                break
            if i == 0:
                p.fill(x, sy, tw, 24, PANEL)
            p.text(x + 11, sy + 12, t, 11.5, TEXT if i == 0 else DIM_TEXT)
            x += tw
        rx = W - 8
        for kind in ("prop", "dim", "layer", "rect", "circle", "arc", "poly", "block"):
            if rx - 26 < x + 10:
                break
            rx -= 26
            on = kind not in ("dim", "arc")
            _tool(p, kind, rx + 13, sy + 13, "#5ab0ff" if on else GREY)
        for t in ("1:100", "모형", "18245.3720, 8312.5518, 0.0000"):
            tw = p.width(t, 11.5) + 20
            if rx - tw < x + 10:
                break
            rx -= tw
            p.text(rx + 10, sy + 13, t, 11.5, TEXT)
            p.vline(rx, sy + 5, 16, "#444d5b")


def _cad_icon(p):
    p.box(2, 2, 28, 28, "#14706b", r=5)
    p.path([(6, 26), (6, 9), (23, 26)], None, fill="#f1c84b", close=True)
    p.path([(10, 22), (10, 18), (14, 22)], None, fill="#14706b", close=True)
    p.path([(14, 17), (20, 6), (26, 18)], "#ffffff", 2)
    p.circle(20, 6, 2.6, "#ffffff")


ICONS.update(taskmgr=_taskmgr_icon, install=_install_icon, cad=_cad_icon)
DRAW = {"taskmgr": taskmgr, "install": install, "cad": cad}
STEPS = {"taskmgr": lambda sec: int(sec // 3), "install": lambda sec: int(sec)}
