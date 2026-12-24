# -*- coding: utf-8 -*-
"""작업 표시줄(모니터 전체를 덮을 때)."""
from .base import ICONS

APPS = ["browser", "excel", "word", "powerpoint", "notepad", "vscode"]


def _active(kind):
    """그 화면이 떠 있을 때 눌린 모습이 되는 단추. 자기 아이콘이 없는 것은 인터넷 창 안의 화면이다."""
    return "folder" if kind == "explorer" else kind if kind in ICONS else "browser"


def taskbar(p, W, y, kind, dark, now):
    """Windows 11 작업 표시줄(48u)."""
    bg, ink, line, hi = (("#1c1c1c", "#ffffff", "#333333", "#333333") if dark else
                         ("#eef1f8", "#1a1a1a", "#d9dde6", "#fbfcfe"))
    p.fill(0, y, W, 48, bg)
    p.hline(0, y, W, line)
    cy = y + 24
    t = now
    clock = f"{'오전' if t.tm_hour < 12 else '오후'} {t.tm_hour % 12 or 12}:{t.tm_min:02d}"
    date = f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d}"
    rx = W
    if W >= 220:
        cw = max(p.width(clock, 12), p.width(date, 12))
        rx = W - 16 - cw
        p.text(rx, cy - 8, clock, 12, ink, w=cw, align="r")
        p.text(rx, cy + 9, date, 12, ink, w=cw, align="r")
    if W >= 520:
        p.glyph(0xE767, rx - 22, cy, 16, ink)
        p.glyph(0xE701, rx - 46, cy, 16, ink)
        rx -= 68
    if W >= 760:
        p.text(rx - 18, cy, "가", 13, ink, "ko")
        p.text(rx - 42, cy, "A", 13, ink)
        p.chevron(rx - 68, cy, ink, 4, "up")
        rx -= 82
    kind = _active(kind)
    apps = ["start", "search", "tasks", "folder"] + APPS + [kind] * (kind not in APPS + ["folder"])
    search = 200 if W >= 1100 else 44
    fit = max(1, int((rx - 16 - search + 44 - 8) // 44))
    drop = ["tasks", "vscode", "notepad", "powerpoint", "word", "excel", "browser", "folder", "search", "start"]
    for a in drop:
        if len(apps) <= fit:
            break
        if a != kind:
            apps.remove(a)
    total = sum(search if a == "search" else 44 for a in apps)
    x = max(4, min((W - total) / 2, rx - total - 8))
    for a in apps:
        w = search if a == "search" else 44
        cx = x + w / 2
        if a == kind:
            p.box(x + 2, y + 4, 40, 40, hi, line, r=5)
        if a == "start":
            for dx, dy in ((-10, -10), (.8, -10), (-10, .8), (.8, .8)):
                p.fill(cx + dx, cy + dy, 9.4, 9.4, "#0f7ce0")
        elif a == "search" and w > 44:
            p.box(x + 4, y + 8, w - 8, 32, hi, line, r=16)
            p.glyph(0xE721, x + 24, cy, 15, ink)
            p.text(x + 40, cy, "검색", 13, "#a0a0a0" if dark else "#5d5d5d")
        elif a == "search":
            p.glyph(0xE721, cx, cy, 20, ink)
        elif a == "tasks":
            p.box(cx - 10, cy - 10, 14, 14, "#8a8f98", r=2)
            p.box(cx - 4, cy - 4, 14, 14, ink if dark else "#3b3f46", r=2)
        elif a == "folder":
            p.box(cx - 12, cy - 10, 11, 8, "#e0a028", r=2)
            p.box(cx - 12, cy - 7, 24, 17, "#ffcf4a", r=2)
            p.fill(cx - 12, cy + 5, 24, 3, "#3a96dd")
        else:
            p.icon(a, cx - 12, cy - 12, 24)
        if a == kind:
            p.box(cx - 8, y + 43, 16, 3, "#4cc2ff" if dark else "#0067c0", r=1.5)
        elif a in ("folder", "browser"):
            p.box(cx - 3, y + 43, 6, 3, "#9aa0a8", r=1.5)
        x += w


def taskbar10(p, W, y, kind, now):
    """Windows 10 작업 표시줄(40u). 앱이 밝아도 어둡다."""
    ink, cy, t = "#ffffff", y + 20, now
    p.fill(0, y, W, 40, "#101010")
    clock = f"{'오전' if t.tm_hour < 12 else '오후'} {t.tm_hour % 12 or 12}:{t.tm_min:02d}"
    date = f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d}"
    rx = W
    if W >= 640:                    # 알림
        p.box(rx - 32, cy - 7, 15, 12, None, ink, r=1)
        p.path([(rx - 28, cy + 5), (rx - 28, cy + 8), (rx - 25, cy + 5)], ink, 1)
        rx -= 44
    if W >= 220:
        cw = max(p.width(clock, 12), p.width(date, 12))
        rx -= cw + 8
        p.text(rx, cy - 8, clock, 12, ink, w=cw, align="c")
        p.text(rx, cy + 8, date, 12, ink, w=cw, align="c")
    if W >= 520:
        p.text(rx - 25, cy, "가", 13, ink, "ko")
        p.glyph(0xE767, rx - 44, cy, 15, ink)
        p.glyph(0xE839, rx - 68, cy, 15, ink)
        p.chevron(rx - 92, cy, ink, 4, "up")
        rx -= 106
    for dx, dy in ((-8.4, -8.4), (.6, -8.4), (-8.4, .6), (.6, .6)):
        p.fill(24 + dx, cy + dy, 7.8, 7.8, ink)
    x = 48
    if W >= 1100:
        p.fill(x, y + 1, 344, 38, "#2d2d2d")
        p.glyph(0xE721, x + 21, cy, 15, ink)
        p.text(x + 42, cy, "검색하려면 여기에 입력하십시오.", 13, "#b8b8b8")
        x += 344
    kind = _active(kind)
    apps = ["tasks", "folder"] + APPS + [kind] * (kind not in APPS + ["folder"])
    for a in ("tasks", "vscode", "notepad", "powerpoint", "word", "excel", "browser", "folder"):
        if x + 48 * len(apps) <= rx:
            break
        if a != kind:
            apps.remove(a)
    for a in apps:
        cx = x + 24
        if a == kind:
            p.fill(x, y, 47, 40, "#3a3a3a")
        if a == "tasks":
            p.box(cx - 5, cy - 7, 10, 14, None, ink, r=0)
            p.vline(cx - 9, cy - 5, 10, ink)
            p.vline(cx + 8, cy - 5, 10, ink)
        elif a == "folder":
            p.box(cx - 11, cy - 9, 10, 7, "#e0a028", r=1)
            p.box(cx - 11, cy - 6, 22, 15, "#ffcf4a", r=1)
            p.fill(cx - 11, cy + 4, 22, 3, "#3a96dd")
        else:
            p.icon(a, cx - 11, cy - 11, 22)
        if a == kind or a in ("folder", "browser"):
            p.fill(x if a == kind else x + 5, y + 38, 47 if a == kind else 37, 2, "#76b9ed")
        x += 48
