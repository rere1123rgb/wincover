# -*- coding: utf-8 -*-
"""엑셀·워드·파워포인트."""
import re

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor

from .base import ICONS, caption_buttons, scrollbar, wrap


# ───────────────────────── 오피스 공통 ─────────────────────────

OFFICE_BG, INK, GREY = "#e6e6e6", "#262626", "#605e5c"
BLUE_ICON = "#2b7cd3"


def _office_title(v, kind, title):
    """제목 줄(48u): 아이콘, 자동 저장, 빠른 실행, 문서 이름, 검색, 계정, 창 단추."""
    p, W = v.p, v.W
    right = W - caption_buttons(v, 48, "#404040")
    if W >= 560:
        p.circle(right - 22, 24, 12, "#cfcfcf")
        p.glyph(0xE77B, right - 22, 24, 13, "#3b3a39")
        right -= 46
    x = 12
    if W >= 190:
        p.icon(kind, x, 15, 18)
        x += 30
    if W >= 760:
        x += 8 + p.text(x + 4, 24, "자동 저장", 12, INK) + 6
        p.box(x, 16, 38, 17, "#ffffff", "#605e5c", r=8.5)
        p.circle(x + 9.5, 24.5, 5, "#605e5c")
        p.text(x + 19, 24.5, "끔", 11, INK)
        x += 48
    if W >= 600:
        p.glyph(0xE74E, x + 10, 24, 16, "#404040")
        p.glyph(0xE7A7, x + 42, 24, 15, "#404040")
        p.chevron(x + 57, 24, k=2.5)
        p.glyph(0xE7A6, x + 80, 24, 15, "#a19f9d")
        p.path([(x + 102, 21), (x + 110, 21)], "#555555", 1)
        p.chevron(x + 106, 26, k=2.5)
        x += 126
    sw = min(360, W * .34)
    sx = (W - sw) / 2
    full = p.width(title, 12)
    if W >= 900:
        sx = min(max(sx, x + min(full, 260) + 24), right - sw - 12)
    if W >= 760 and sx - x - 16 >= 60:
        p.text(x + 4, 24, title, 12, INK, w=sx - x - 16)
        p.box(sx, 9, sw, 30, "#f5f5f5", "#d1d1d1", r=4)
        p.hline(sx + 3, 38.3, sw - 6, "#b8b8b8")
        p.glyph(0xE721, sx + 18, 24, 14, GREY)
        p.text(sx + 34, 24, "검색", 12.5, GREY, w=sw - 44)
    else:
        if right - x >= 130:
            p.glyph(0xE721, right - 20, 24, 15, "#404040")
            right -= 40
        p.text(x + 2, 24, title, 12, INK, w=right - x - 8)


def _office_tabs(v, y, tabs, accent, word):
    """탭 줄(28u). 좁으면 뒤의 탭부터 빠진다."""
    p, W = v.p, v.W
    rx = W - 10
    buttons = [("공유", 0xE72D, accent, "#ffffff")]
    if word:
        buttons.append(("편집", 0xE70F, "#ffffff", INK))
    buttons.append(("메모", 0xE90A, "#ffffff", INK))
    labels = W >= 640
    if W >= 330:
        for i, (label, code, bg, fg) in enumerate(buttons if labels else buttons[:1]):
            drop = i < len(buttons) - 1 or i == 0 and word
            bw = (p.width(label, 12) + 36 if labels else 34) + (10 if drop and labels else 0)
            rx -= bw
            p.box(rx, y + 2, bw, 23, bg, None if bg == accent else "#8a8886", r=4)
            p.glyph(code, rx + 14, y + 13.5, 12, fg)
            if labels:
                p.text(rx + 26, y + 13.5, label, 12, fg)
                if drop:
                    p.chevron(rx + bw - 9, y + 13.5, fg, 2.5)
            rx -= 6
    x = 8
    for i, t in enumerate(tabs):
        tw = p.width(t, 12.5, bold=i == 1) + 20
        if x + tw > rx - 4:
            break
        p.text(x + 10, y + 13, t, 12.5, INK, bold=i == 1)
        if i == 1:
            p.box(x + 11, y + 23, tw - 22, 3, accent, r=1.5)
        x += tw


def _combo(p, x, cy, w, t):
    p.box(x, cy - 11, w, 22, "#ffffff", "#8a8886", r=3)
    p.text(x + 5, cy, t, 12, INK, w=w - 20)
    p.chevron(x + w - 9, cy, k=2.5)


def _lines(p, cx, cy, kind="left", c="#3b3a39"):
    """정렬 아이콘(가로줄 네 개)."""
    for i, full in enumerate((14, 9, 14, 9)):
        w = 14 if kind == "just" else full
        dx = {"left": -7, "center": -w / 2, "right": 7 - w, "just": -7}[kind]
        p.hline(cx + dx, cy - 6 + i * 4, w, c, max(1, int(p.s)))


def _ga(p, cx, cy, size=13, c=INK, bold=False, italic=False):
    p.text(cx - 10, cy, "가", size, c, "ko", bold, 20, "c", italic)


def _paste(p, cx, y, dim=False):
    p.box(cx - 13, y + 11, 21, 25, "#f6f6f6", "#c9822b" if not dim else "#bbbbbb", r=2, lw=1.6)
    p.box(cx - 8, y + 8, 11, 6, "#8a8886", r=2)
    p.box(cx - 3, y + 19, 16, 21, "#ffffff", "#555555", r=1)


def _clipboard(p, x, y):
    _paste(p, x + 28, y)
    p.text(x + 2, y + 52, "붙여넣기", 12, INK, w=52, align="c")
    p.chevron(x + 28, y + 66)
    cx = x + 68
    p.path([(cx - 4, y + 8), (cx + 3, y + 19)], BLUE_ICON, 1.2)
    p.path([(cx + 4, y + 8), (cx - 3, y + 19)], BLUE_ICON, 1.2)
    p.circle(cx - 4, y + 21, 2.3, line=BLUE_ICON)
    p.circle(cx + 4, y + 21, 2.3, line=BLUE_ICON)
    p.glyph(0xE8C8, cx - 1, y + 40, 15, "#3b3a39")
    p.chevron(x + 84, y + 40, k=2.5)
    p.path([(cx - 7, y + 68), (cx - 1, y + 62), (cx + 4, y + 67), (cx - 2, y + 73)], "#c9822b", 1.2, "#f7c873", True)
    p.path([(cx + 2, y + 64), (cx + 7, y + 59)], "#3b3a39", 2.2)


def _big(label, draw_icon, arrow=True, color=INK, two=None):
    """큰 단추 하나짜리 묶음의 그리기 함수."""
    def f(p, x, y, w):
        draw_icon(p, x + w / 2, y)
        p.text(x, y + 48, label, 12, color, w=w, align="c")
        if two:
            p.text(x, y + 63, two, 12, color, w=w, align="c")
        elif arrow:
            p.chevron(x + w / 2, y + 63, color)
    return f


def _mag(p, cx, y):
    p.circle(cx + 3, y + 18, 9, line="#3b3a39", lw=1.4)
    p.path([(cx - 3.5, y + 25), (cx - 11, y + 33)], "#3b3a39", 1.4)


def _addins(p, cx, y):
    for dx, dy in ((-11, 10), (2, 10), (-11, 23), (2, 23)):
        p.box(cx + dx, y + dy, 10, 10, line="#d83b01", lw=1.4)


def _sense(p, cx, y):
    p.box(cx - 11, y + 11, 18, 25, "#e8e8e8", "#b3b0ad", r=1)
    p.path([(cx - 3, y + 28), (cx + 9, y + 12), (cx + 13, y + 15), (cx + 1, y + 31)], "#a19f9d", 1, "#d2d0ce", True)


def _styles_icon(p, cx, y):
    p.text(cx - 14, y + 22, "가", 24, INK, "ko")
    p.path([(cx + 2, y + 30), (cx + 14, y + 16)], BLUE_ICON, 3.5)


def _mic(p, cx, y):
    p.box(cx - 5, y + 8, 10, 20, "#69afe5", "#185abd", r=5)
    p.path([(cx - 9, y + 22), (cx - 7, y + 29), (cx, y + 32), (cx + 7, y + 29), (cx + 9, y + 22)], "#3b3a39", 1.3)
    p.path([(cx, y + 32), (cx, y + 38)], "#3b3a39", 1.3)


def _editor(p, cx, y):
    p.path([(cx - 8, y + 30), (cx + 8, y + 9), (cx + 13, y + 13), (cx - 3, y + 33), (cx - 10, y + 36)], None,
           fill="#2b7cd3", close=True)
    for i in range(3):
        p.fill(cx + 1 + i, y + 25 + i * 5, 12 - i * 2, 2.5, "#185abd")


def _ribbon(v, y, groups, gallery=None):
    """리본(97u). 좁으면 오른쪽 묶음부터 단추 하나로 접고, 그래도 넘치면 빼고 화살표를 둔다.

    groups = [(이름, 너비, 그리기(p,x,y,w), 접었을 때 아이콘)], 아이콘이 None 이면 원래 단추 하나짜리.
    gallery = (자리 번호, 그리기) 남는 폭을 채우는 스타일 모음.
    """
    p, W = v.p, v.W
    p.box(8, y + 1.5, W - 16, 96, "#d2d2d2", r=8)
    p.box(8, y, W - 16, 96, "#ffffff", r=8)
    room = W - 16 - 26
    folded = [False] * len(groups)
    small = [max(48, p.width(g[0], 12) + 14) for g in groups]
    widths = [g[1] for g in groups]
    for i in range(len(groups) - 1, -1, -1):
        if sum(widths) <= room:
            break
        if groups[i][3] is not None:
            folded[i], widths[i] = True, small[i]
    n = len(groups)
    scroll = sum(widths) > room
    while n and sum(widths[:n]) > room - 4:
        n -= 1
    extra = room - sum(widths[:n])
    x = 10
    for i, (label, _, fn, ic) in enumerate(groups[:n]):
        w = widths[i]
        if gallery and i == gallery[0] and not folded[i] and extra >= 130:
            w = gallery[1](p, x, y, min(extra + w, 620))
            p.text(x, y + 85, label, 11.5, GREY, w=w, align="c")
        elif folded[i]:
            ic(p, x + w / 2, y)
            p.text(x, y + 52, label, 12, INK, w=w, align="c")
            p.chevron(x + w / 2, y + 68)
        else:
            fn(p, x, y, w)
            p.text(x, y + 85, label, 11.5, GREY, w=w, align="c")
        x += w
        p.vline(x, y + 6, 85, "#e1dfdd")
    if scroll:
        p.box(W - 28, y + 3, 17, 90, "#ffffff", "#d2d0ce", r=4)
        p.chevron(W - 19.5, y + 48, k=3.5, way="right")
    else:
        p.chevron(W - 21, y + 84, k=4)


def _status_right(v, y, views, active):
    """상태 표시줄 오른쪽: 보기 단추와 확대 막대. 남은 오른쪽 끝을 돌려준다."""
    p, W = v.p, v.W
    cy = y + 11
    if W < 330:
        return W - 8
    x = W - 46
    p.text(x, cy, "100%", 11.5, INK)
    if W >= 560:
        p.text(x - 16, cy, "+", 14, INK)
        p.hline(x - 122, cy, 100, "#8a8886", max(1, int(p.s)))
        p.fill(x - 74, cy - 6, 4, 12, "#605e5c")
        p.fill(x - 72, cy - 3, 1, 6, "#605e5c")
        p.hline(x - 138, cy, 9, "#404040", max(1, int(p.s)))
        x -= 146
    if W >= 480:
        for i in range(len(views) - 1, -1, -1):
            x -= 32
            if i == active:
                p.fill(x, y, 30, 22, "#d2d0ce")
            views[i](p, x + 15, cy)
    return x


def _view_grid(p, cx, cy):
    p.box(cx - 7, cy - 6, 14, 12, line="#404040")
    p.vline(cx - 2, cy - 6, 12, "#404040")
    p.vline(cx + 3, cy - 6, 12, "#404040")
    p.hline(cx - 7, cy - 2, 14, "#404040")
    p.hline(cx - 7, cy + 2, 14, "#404040")


def _view_page(p, cx, cy):
    p.box(cx - 6, cy - 7, 12, 14, line="#404040")
    for d in (-3, 0, 3):
        p.hline(cx - 3, cy + d, 6, "#404040")


def _view_break(p, cx, cy):
    p.box(cx - 7, cy - 6, 14, 12, line="#404040")
    p.hline(cx - 7, cy + 1, 8, "#404040")
    p.vline(cx + 1, cy - 6, 12, "#404040")


def _view_read(p, cx, cy):
    p.path([(cx, cy - 4), (cx - 7, cy - 6), (cx - 7, cy + 5), (cx, cy + 6), (cx + 7, cy + 5), (cx + 7, cy - 6),
            (cx, cy - 4), (cx, cy + 6)], "#404040", 1)


def _accessibility(p, x, cy):
    p.circle(x + 6, cy - 5, 2, line="#404040")
    p.path([(x + 1, cy - 1), (x + 11, cy - 1)], "#404040", 1.1)
    p.path([(x + 3, cy + 7), (x + 6, cy + 2), (x + 9, cy + 7)], "#404040", 1.1)
    p.path([(x + 6, cy - 1), (x + 6, cy + 2)], "#404040", 1.1)


# ───────────────────────── 엑셀 ─────────────────────────

ITEMS = (("복사용지 A4", "80g 2500매", 24500), ("토너 카트리지", "흑백 표준", 68000), ("무선 마우스", "저소음", 18900),
         ("유선 키보드", "107키", 23500), ("모니터 받침대", "2단", 31000), ("USB 메모리", "64GB", 9800),
         ("결재판", "A4 인조가죽", 4200), ("클리어 파일", "20매입", 3500), ("볼펜 흑색", "12자루", 6000),
         ("형광펜 세트", "5색", 4800), ("접착 메모지", "76×76", 5400), ("스테이플러", "33호", 7300),
         ("문서 세단기", "8매", 145000), ("화이트보드", "900×600", 42000), ("보드 마커", "흑·적·청", 3900),
         ("탁상 달력", "2027년", 5500), ("라벨 용지", "24칸 100매", 12800), ("멀티탭", "6구 3m", 16500),
         ("랜 케이블", "CAT6 3m", 4100), ("웹캠", "FHD", 39000), ("헤드셋", "유선", 27500),
         ("문서 보관 상자", "대", 6700), ("제본 표지", "100매", 11200), ("코팅 필름", "A4 100매", 13900),
         ("건전지 AA", "20개입", 9100), ("손 세정제", "500ml", 4600), ("종이컵", "1000개", 17800),
         ("생수", "500ml 40병", 13200), ("커피 믹스", "180개입", 26900), ("물티슈", "100매 10팩", 12400),
         ("A3 복사용지", "80g 1250매", 27800), ("서류 봉투", "100매", 8900), ("집게", "중 48개", 3200),
         ("가위", "사무용", 2900), ("풀", "35g 10개", 7600), ("테이프", "18mm 10개", 5100))


def _excel_sheet(v, x0, y0, x1, y1):
    """머리글·눈금·표를 그리고 (선택 칸 이름, 수식)을 돌려준다."""
    p = v.p
    heading = f"{v.now.tm_year}년 {v.now.tm_mon}월 사무용품 구매 현황"
    HW, HH, RH = 30, 21, 21
    widths = [20, 132, 96, 56, 76, 100, 86, 108]
    xs = [x0 + HW]
    while xs[-1] < x1:
        i = len(xs) - 1
        xs.append(xs[-1] + (widths[i] if i < len(widths) else 72))
    top = y0 + HH
    nrows = max(0, int((y1 - top) / RH) + 1)
    n = min(len(ITEMS), max(6, nrows - 8))
    first, total_row = 5, 5 + n                  # 엑셀 행 번호
    rows = []
    for i, (item, spec, price) in enumerate(ITEMS[:n]):
        qty = 3 + (i * 7 + 5) % 23
        supply = qty * price
        rows.append((item, spec, qty, price, supply, supply // 10, supply + supply // 10))
    sums = {col: sum(r[k] for r in rows) for col, k in ((3, 2), (5, 4), (6, 5), (7, 6))}

    def full(col):
        return col + 1 < len(xs) and xs[col + 1] <= x1

    def shown(row):
        return top + row * RH <= y1

    sel_col, sel_row = next(((c, total_row) for c in (5, 3) if full(c) and shown(total_row)), (1, 2))
    p.fill(x0, y0, x1 - x0, y1 - y0, "#ffffff")
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, x1 - x0, y1 - y0))
    for k in range(1, len(xs)):
        p.vline(xs[k], top, y1 - top, "#dcdcdc")
    for r in range(1, nrows + 1):
        p.hline(x0 + HW, top + r * RH, x1 - x0 - HW, "#dcdcdc")

    def cell(col, row, t, align="l", bold=False, size=12.5, c="#111111"):
        if col + 1 >= len(xs):
            return
        cx, cw = xs[col], xs[col + 1] - xs[col]
        p.text(cx + 4, top + (row - .5) * RH, t, size, c, "ko", bold, cw - 7 if align != "free" else None,
               "l" if align == "free" else align)

    def span(a, b):
        b = min(b, len(xs) - 1)
        return (xs[a], xs[b] - xs[a]) if a < b else (0, 0)

    tx, tw = span(1, 8)
    if tw:
        p.fill(tx + 1 / p.s, top + RH + 1 / p.s, tw - 2 / p.s, RH - 1 / p.s, "#ffffff")
        cell(1, 2, heading, "free", True, 15)
        p.fill(tx, top + 3 * RH, tw, RH, "#dbe9d5")
        p.fill(tx, top + (total_row - 1) * RH, tw, RH, "#f2f2f2")
        cell(7, 3, "(단위: 원)", "r", size=11, c="#555555")
        for k, t in enumerate(("품목", "규격", "수량", "단가", "공급가액", "부가세", "합계")):
            cell(k + 1, 4, t, "c", True)
        for i, (item, spec, qty, price, supply, vat, total) in enumerate(rows):
            r = first + i
            cell(1, r, item)
            cell(2, r, spec)
            for col, val in ((3, qty), (4, price), (5, supply), (6, vat), (7, total)):
                cell(col, r, f"{val:,}", "r")
        cell(1, total_row, "합계", "c", True)
        for col, val in sums.items():
            cell(col, total_row, f"{val:,}", "r", True)
        for r in range(3, total_row + 1):
            p.hline(tx, top + r * RH, tw, "#7f7f7f")
        for k in range(1, 9):
            if k < len(xs):
                p.vline(xs[k], top + 3 * RH, (total_row - 3) * RH, "#7f7f7f")
        p.hline(tx, top + (total_row - 1) * RH - 1.5, tw, "#7f7f7f")
    # 선택 칸
    if sel_col + 1 < len(xs):
        sx, sw = xs[sel_col], xs[sel_col + 1] - xs[sel_col]
        sy = top + (sel_row - 1) * RH
        p.box(sx - .5, sy - .5, sw + 1.5, RH + 1.5, line="#107c41", lw=2)
        p.box(sx + sw - 3, sy + RH - 3, 6, 6, "#107c41", "#ffffff")
    # 머리글
    p.fill(x0, y0, x1 - x0, HH, "#f5f5f5")
    p.fill(x0, top, HW, y1 - top, "#f5f5f5")
    p.path([(x0 + HW - 4, y0 + 6), (x0 + HW - 4, y0 + HH - 4), (x0 + HW - 17, y0 + HH - 4)], None,
           fill="#b7b7b7", close=True)
    for k in range(len(xs) - 1):
        cw, on = xs[k + 1] - xs[k], k == sel_col
        if on:
            p.fill(xs[k], y0, cw, HH, "#d2d2d2")
            p.fill(xs[k], top - 1.5, cw, 2, "#107c41")
        letter = chr(65 + k) if k < 26 else chr(64 + k // 26) + chr(65 + k % 26)
        p.text(xs[k], y0 + HH / 2, letter, 12, "#0f6b37" if on else "#444444", w=cw, align="c")
        p.vline(xs[k + 1], y0 + 3, HH - 3, "#d0d0d0")
    for r in range(1, nrows + 1):
        cy, on = top + (r - .5) * RH, r == sel_row
        if on:
            p.fill(x0, cy - RH / 2, HW, RH, "#d2d2d2")
            p.fill(x0 + HW - 1.5, cy - RH / 2, 2, RH, "#107c41")
        p.text(x0, cy, str(r), 12, "#0f6b37" if on else "#444444", w=HW, align="c")
        p.hline(x0, top + r * RH, HW, "#d0d0d0")
    p.hline(x0, top, x1 - x0, "#bdbdbd")
    p.vline(x0 + HW, y0, y1 - y0, "#bdbdbd")
    p.q.restore()
    name = chr(65 + sel_col) + str(sel_row)
    letter = chr(65 + sel_col)
    formula = (f"=SUM({letter}{first}:{letter}{total_row - 1})" if sel_row == total_row
               else heading)
    return name, formula


def _excel_groups(p):
    def font(p, x, y, w):
        _combo(p, x + 7, y + 15, 108, "맑은 고딕")
        _combo(p, x + 118, y + 15, 44, "11")
        _ga(p, x + 18, y + 40, bold=True)
        _ga(p, x + 44, y + 40, italic=True)
        _ga(p, x + 70, y + 40)
        p.hline(x + 63, y + 48, 14, INK)
        p.chevron(x + 86, y + 40, k=2.5)
        p.vline(x + 96, y + 30, 20, "#d2d0ce")
        _ga(p, x + 112, y + 41, 14)
        p.chevron(x + 122, y + 35, BLUE_ICON, 2.5, "up")
        _ga(p, x + 142, y + 41, 12)
        p.chevron(x + 152, y + 35, BLUE_ICON, 2.5)
        p.box(x + 11, y + 58, 14, 14, line="#555555")
        p.hline(x + 11, y + 65, 14, "#999999")
        p.vline(x + 18, y + 58, 14, "#999999")
        p.chevron(x + 36, y + 65, k=2.5)
        p.vline(x + 47, y + 55, 20, "#d2d0ce")
        p.path([(x + 58, y + 62), (x + 64, y + 56), (x + 70, y + 62), (x + 64, y + 68)], "#3b3a39", 1, None, True)
        p.fill(x + 56, y + 71, 18, 4, "#ffff00")
        p.chevron(x + 83, y + 65, k=2.5)
        _ga(p, x + 101, y + 63, 13, bold=True)
        p.fill(x + 93, y + 71, 17, 4, "#ff0000")
        p.chevron(x + 119, y + 65, k=2.5)
        p.vline(x + 128, y + 55, 20, "#d2d0ce")
        p.text(x + 133, y + 61, "내천", 9, GREY, "ko")
        p.text(x + 141, y + 71, "川", 10, BLUE_ICON, "ko")
        p.chevron(x + 162, y + 65, k=2.5)

    def align(p, x, y, w):
        p.box(x + 33, y + 4, 24, 23, "#e1dfdd", "#8a8886", r=3)
        for i, dy in enumerate((9, 15, 20)):
            cx = x + 19 + i * 26
            for k in range(3):
                p.hline(cx - 7, y + dy - 2 + k * 4 - (0 if i else 1), 14 if k != 1 else 9, "#3b3a39")
        for i, a in enumerate(("left", "center", "right")):
            _lines(p, x + 19 + i * 26, y + 40, a)
        for i, way in enumerate(("left", "right")):
            cx = x + 19 + i * 26
            _lines(p, cx + 1, y + 65, "right")
            p.path([(cx - 2, y + 65), (cx - 9, y + 65)], BLUE_ICON, 1.2)
            p.chevron(cx - 7 if way == "left" else cx - 3, y + 65, BLUE_ICON, 3, way)
        p.text(x + 90, y + 10, "가나", 9, INK, "ko")
        p.text(x + 90, y + 20, "다", 9, BLUE_ICON, "ko")
        p.enter(x + 99, y + 20, 9, BLUE_ICON)
        p.box(x + 90, y + 33, 18, 14, line="#3b3a39")
        p.path([(x + 93, y + 40), (x + 105, y + 40)], BLUE_ICON, 1.2)
        p.chevron(x + 120, y + 40, k=2.5)
        p.path([(x + 91, y + 72), (x + 105, y + 58)], BLUE_ICON, 1.2)
        p.text(x + 87, y + 62, "가나", 8.5, INK, "ko")
        p.chevron(x + 120, y + 65, k=2.5)

    def number(p, x, y, w):
        _combo(p, x + 7, y + 15, w - 14, "일반")
        p.box(x + 10, y + 34, 16, 11, "#f3f2f1", "#3b3a39", r=1)
        p.circle(x + 23, y + 45, 4.5, "#f7c873", "#c9822b")
        p.chevron(x + 36, y + 40, k=2.5)
        p.text(x + 47, y + 40, "%", 17, INK)
        p.text(x + 75, y + 37, ",", 24, INK, bold=True)
        for cx, a, b in ((x + 21, ".0", ".00"), (x + 57, ".00", ".0")):
            p.text(cx - 6, y + 59, a, 10, INK, w=16, align="r")
            p.text(cx - 6, y + 71, b, 10, INK, w=16, align="r")
            p.path([(cx - 13, y + 62), (cx - 6, y + 62)], BLUE_ICON, 1.3)

    def rows(items):
        def f(p, x, y, w):
            for i, (label, mark) in enumerate(items):
                cy = y + 15 + i * 25
                p.box(x + 8, cy - 7, 15, 14, "#ffffff", "#3b3a39")
                p.hline(x + 8, cy - 2, 15, "#8a8886")
                p.vline(x + 15, cy - 7, 14, "#8a8886")
                p.fill(x + 12, cy - 1, 8, 6, mark)
                used = p.text(x + 28, cy, label, 12, INK)
                p.chevron(x + 36 + used, cy, k=2.5)
        return f

    def table_icon(p, cx, y):
        p.box(cx - 11, y + 10, 22, 22, "#ffffff", "#3b3a39")
        p.fill(cx - 10, y + 17, 20, 7, "#69afe5")
        p.vline(cx - 3, y + 10, 22, "#8a8886")
        p.vline(cx + 4, y + 10, 22, "#8a8886")

    def number_icon(p, cx, y):
        p.text(cx - 9, y + 22, "%", 22, INK)

    def align_icon(p, cx, y):
        _lines(p, cx, y + 22, "center")

    def font_icon(p, cx, y):
        _ga(p, cx, y + 22, 20)

    def find(p, cx, y):
        _mag(p, cx, y)

    def paste_icon(p, cx, y):
        _paste(p, cx, y)

    return [("클립보드", 92, lambda p, x, y, w: _clipboard(p, x, y), paste_icon),
            ("글꼴", 172, font, font_icon), ("맞춤", 134, align, align_icon),
            ("표시 형식", 96, number, number_icon),
            ("스타일", p.width("조건부 서식", 12) + 52,
             rows((("조건부 서식", "#e8615a"), ("표 서식", "#69afe5"), ("셀 스타일", "#8cbf6a"))), table_icon),
            ("셀", 82, rows((("삽입", "#69afe5"), ("삭제", "#e8615a"), ("서식", "#b4a0d8"))), table_icon),
            ("편집", 54, _big("편집", find), None),
            ("민감도", 56, _big("민감도", _sense, color="#a19f9d"), None),
            ("추가 기능", 62, _big("추가", _addins, two="기능"), None)]


def excel(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, OFFICE_BG)
    y = 0
    if v.caption:
        _office_title(v, "excel", v.name + " - Excel")
        y = 48
    status = H - 22 if H - y >= 100 else H
    if H - y >= 68:
        _office_tabs(v, y, ["파일", "홈", "삽입", "그리기", "페이지 레이아웃", "수식", "데이터", "검토", "보기", "도움말"],
                     "#107c41", False)
        y += 29
    if status - y >= 190:
        _ribbon(v, y, _excel_groups(p))
        y += 104
    bar = None
    if status - y >= 100 and W >= 150:
        bar = y
        y += 32
    tabs_y = status - 29 if status - y >= 90 else status
    sb = 16 if W >= 220 else 0
    cell, formula = _excel_sheet(v, 0, y, W - sb, tabs_y)
    if sb:
        scrollbar(p, W - sb, y, tabs_y - y, .5)
    if bar is not None:
        cy = bar + 12
        nw = 96 if W >= 360 else 56
        p.box(8, bar, nw, 24, "#ffffff", "#d1d1d1", r=4)
        p.text(14, cy, cell, 12.5, INK)
        p.chevron(8 + nw - 11, cy)
        x = 8 + nw + 4
        if W >= 360:
            for d in (-4, 0, 4):
                p.circle(x + 4, cy + d, 1.1, "#8a8886")
            x += 12
            p.box(x, bar, 82, 24, "#ffffff", "#d1d1d1", r=4)
            p.glyph(0xE711, x + 14, cy, 10, "#a19f9d")
            p.glyph(0xE73E, x + 38, cy, 12, "#a19f9d")
            p.text(x + 55, cy, "fx", 13, INK, italic=True)
            x += 88
        p.box(x, bar, W - 8 - x, 24, "#ffffff", "#d1d1d1", r=4)
        p.text(x + 8, cy, formula, 12.5, INK, "ko", w=W - x - 44)
        p.chevron(W - 20, cy)
    if tabs_y < status:                                   # 시트 탭
        p.fill(0, tabs_y, W, status - tabs_y, "#e6e6e6")
        p.hline(0, tabs_y, W, "#c8c8c8")
        cy = tabs_y + 14.5
        x = 8
        if W >= 420:
            p.chevron(22, cy, "#a19f9d", 4, "left")
            p.chevron(54, cy, "#a19f9d", 4, "right")
            x = 80
        for i, t in enumerate(("구매현황", "거래처", "Sheet3")):
            tw = p.width(t, 12) + 24
            if x + tw > W - 40 or (i and W < 560):
                break
            if i == 0:
                p.box(x, tabs_y + 1, tw, 27, "#ffffff", r=4)
                p.fill(x + 8, tabs_y + 24, tw - 16, 2, "#107c41")
            p.text(x, cy, t, 12, "#0f6b37" if i == 0 else INK, bold=i == 0, w=tw, align="c")
            x += tw + 2
        p.text(x + 12, cy, "+", 18, INK)
        hx = max(x + 70, W * .62)
        if W - hx - 24 >= 90:
            for d in (-4, 0, 4):
                p.circle(hx - 14, cy + d, 1.1, "#605e5c")
            p.path([(hx + 8, cy - 4), (hx + 3, cy), (hx + 8, cy + 4)], None, fill="#8a8a8a", close=True)
            p.path([(W - 24, cy - 4), (W - 19, cy), (W - 24, cy + 4)], None, fill="#8a8a8a", close=True)
            p.box(hx + 16, cy - 3, (W - hx - 48) * .7, 6, "#8a8a8a", r=3)
    if status < H:
        p.fill(0, status, W, 22, "#f3f3f3")
        p.hline(0, status, W, "#d2d0ce")
        rx = _status_right(v, status, (_view_grid, _view_page, _view_break), 0)
        x = 10
        x += p.text(x, status + 11, "준비", 11.5, INK, w=rx - x - 4) + 18
        tail = "접근성: 계속 진행 가능"
        if x + 20 + p.width(tail, 11.5) < rx - 12:
            _accessibility(p, x, status + 11)
            p.text(x + 18, status + 11, tail, 11.5, INK)


# ───────────────────────── 워드 ─────────────────────────

DOC = [
    ("title", "{year}년 {quarter}분기 업무 추진 보고"),
    ("meta", "작성 부서: 운영지원팀        작성일: {year}년 {month}월"),
    ("h", "1. 추진 개요"),
    ("p", "이번 분기에는 사내 문서 관리 절차를 정비하고 반복되는 업무의 처리 시간을 줄이는 데 중점을 두었습니다. "
          "부서별로 흩어져 있던 서식을 하나로 모으고, 결재 단계에서 되돌아오는 원인을 유형별로 정리하였습니다."),
    ("p", "주요 과제는 당초 일정에 따라 대부분 완료되었으며, 일부 항목은 다음 분기까지 이어서 진행할 예정입니다. "
          "세부 내용은 아래와 같습니다."),
    ("b", "공용 서식 통합 및 최신본 배포"),
    ("b", "문서 보관 기간 기준 재정리"),
    ("b", "월간 점검 항목의 자동 집계 도입"),
    ("h", "2. 주요 실적"),
    ("table", (("항목", "목표", "실적", "달성률"), ("서식 정비", "40건", "38건", "95%"),
               ("보관 문서 분류", "1,200건", "1,260건", "105%"), ("직원 안내 교육", "6회", "6회", "100%"),
               ("점검 보고 제출", "12건", "11건", "92%"))),
    ("p", "서식 정비는 검토 의견을 반영하느라 두 건이 남았으며 1월 둘째 주까지 마무리할 계획입니다. 문서 분류는 "
          "예정보다 빠르게 진행되어 목표를 넘겼습니다."),
    ("h", "3. 문제점 및 개선 방안"),
    ("p", "담당자가 바뀔 때 인수 자료가 충분하지 않아 같은 문의가 반복되는 사례가 있었습니다. 업무별 처리 순서와 "
          "자주 묻는 질문을 한 곳에 모아 관리하고, 분기마다 내용을 갱신하도록 하겠습니다."),
    ("p", "또한 파일 이름 규칙이 부서마다 달라 자료를 찾는 데 시간이 걸렸습니다. 날짜, 업무명, 버전 순서의 공통 "
          "규칙을 정해 새로 만드는 문서부터 적용합니다."),
    ("h", "4. 향후 계획"),
    ("b", "1월: 남은 서식 정비 완료 및 안내"),
    ("b", "2월: 점검 결과를 반영한 절차 보완"),
    ("b", "3월: 상반기 교육 일정 수립과 자료 준비"),
    ("p", "각 일정은 관련 부서와 협의하여 조정할 수 있으며, 변경 사항은 주간 회의에서 공유하겠습니다."),
    ("h", "5. 협조 요청 사항"),
    ("p", "새 서식을 적용하는 첫 달에는 작성 방법에 관한 문의가 늘어날 것으로 보입니다. 부서마다 담당자 한 명을 "
          "정해 주시면 안내 자료를 먼저 전달하고, 접수된 의견은 모아서 다음 개정 때 반영하겠습니다."),
    ("b", "부서별 서식 담당자 지정"),
    ("b", "기존 양식 사용 현황 회신"),
    ("b", "보관 기간이 지난 문서의 목록 확인"),
    ("h", "6. 예산 및 자원"),
    ("p", "추가 예산 없이 현재 보유한 장비와 프로그램으로 진행합니다. 다만 종이 문서를 전자 파일로 옮기는 작업은 "
          "시간이 많이 들기 때문에, 업무량이 적은 시기를 골라 나누어 처리할 예정입니다."),
    ("p", "작업 시간은 주 단위로 기록하여 다음 분기 계획을 세울 때 참고하겠습니다. 예상보다 오래 걸리는 항목은 "
          "처리 방식을 다시 검토합니다."),
    ("h", "7. 점검 방법"),
    ("p", "매월 마지막 주에 진행 상황을 확인합니다. 완료 여부만 보지 않고 실제로 사용되고 있는지, 처리 시간이 "
          "줄었는지를 함께 살펴봅니다. 확인한 결과는 한 쪽 분량으로 정리하여 보관합니다."),
    ("b", "완료 항목과 지연 항목 구분"),
    ("b", "지연 사유와 새 완료 예정일 기록"),
    ("b", "다음 달 우선순위 조정"),
]


def _word_groups():
    def font(p, x, y, w):
        _combo(p, x + 7, y + 15, 130, "맑은 고딕(본문 한글)")
        _combo(p, x + 141, y + 15, 44, "10")
        p.text(x + 189, y + 10, "내천", 8, GREY, "ko")
        p.text(x + 195, y + 20, "川", 10, BLUE_ICON, "ko")
        _ga(p, x + 18, y + 40, bold=True)
        _ga(p, x + 43, y + 40, italic=True)
        _ga(p, x + 68, y + 40)
        p.hline(x + 61, y + 48, 14, INK)
        p.chevron(x + 83, y + 40, k=2.5)
        p.text(x + 94, y + 39, "가나", 10, INK, "ko")
        p.hline(x + 93, y + 40, 22, INK)
        for cx, t in ((x + 128, "₂"), (x + 153, "²")):
            p.text(cx - 6, y + 40, "x" + t, 15, INK)
        _ga(p, x + 180, y + 39)
        p.path([(x + 184, y + 46), (x + 189, y + 42)], "#a05ab4", 3)
        p.text(x + 8, y + 65, "가", 17, "#2b7cd3", "ko", True)
        p.chevron(x + 36, y + 65, k=2.5)
        p.path([(x + 50, y + 66), (x + 59, y + 57)], "#3b3a39", 3)
        p.fill(x + 47, y + 71, 18, 4, "#ffff00")
        p.chevron(x + 75, y + 65, k=2.5)
        _ga(p, x + 93, y + 63, bold=True)
        p.fill(x + 85, y + 71, 17, 4, "#ff0000")
        p.chevron(x + 112, y + 65, k=2.5)
        _ga(p, x + 132, y + 66, 14)
        p.chevron(x + 142, y + 59, BLUE_ICON, 2.5, "up")
        _ga(p, x + 162, y + 66, 12)
        p.chevron(x + 172, y + 59, BLUE_ICON, 2.5)
        p.box(x + 182, y + 56, 18, 18, "#c8c6c4")
        _ga(p, x + 191, y + 65, 11)

    def para(p, x, y, w):
        for i in range(3):
            cx = x + 15 + i * 40
            for k in range(3):
                cy = y + 10 + k * 5
                p.hline(cx - 1, cy, 10, "#3b3a39")
                if i == 0:
                    p.fill(cx - 7, cy - 1.5, 3, 3, BLUE_ICON)
                else:
                    p.text(cx - 8 + (k * 2 if i == 2 else 0), cy, str(k + 1), 6, BLUE_ICON)
            p.chevron(cx + 18, y + 15, k=2.5)
        for i, way in enumerate(("left", "right")):
            cx = x + 143 + i * 28
            _lines(p, cx + 1, y + 15, "right")
            p.path([(cx - 2, y + 15), (cx - 9, y + 15)], BLUE_ICON, 1.2)
            p.chevron(cx - 7 if way == "left" else cx - 3, y + 15, BLUE_ICON, 3, way)
        p.box(x + 6, y + 29, 24, 23, "#e1dfdd", "#8a8886", r=3)
        for i, a in enumerate(("left", "center", "right", "just")):
            _lines(p, x + 18 + i * 28, y + 40, a)
        _lines(p, x + 132, y + 40, "just", BLUE_ICON)
        p.vline(x + 148, y + 30, 20, "#d2d0ce")
        _lines(p, x + 166, y + 40, "left")
        p.chevron(x + 183, y + 40, k=2.5)
        p.path([(x + 12, y + 64), (x + 19, y + 57), (x + 26, y + 64), (x + 19, y + 71)], "#3b3a39", 1, None, True)
        p.box(x + 10, y + 71, 18, 4, "#ffffff", "#8a8886")
        p.chevron(x + 39, y + 65, k=2.5)
        p.box(x + 56, y + 58, 14, 14, line="#3b3a39")
        p.hline(x + 56, y + 65, 14, "#8a8886")
        p.vline(x + 63, y + 58, 14, "#8a8886")
        p.chevron(x + 81, y + 65, k=2.5)
        p.text(x + 96, y + 62, "↔", 12, BLUE_ICON)
        _ga(p, x + 103, y + 70, 9)
        p.chevron(x + 119, y + 65, k=2.5)
        p.text(x + 132, y + 61, "ㄱ", 9, BLUE_ICON, "ko")
        p.text(x + 132, y + 71, "ㅎ", 9, INK, "ko")
        p.path([(x + 148, y + 57), (x + 148, y + 72), (x + 145, y + 69)], INK, 1)
        p.enter(x + 164, y + 65, 15, INK)

    def paste_icon(p, cx, y):
        _paste(p, cx, y)

    def font_icon(p, cx, y):
        _ga(p, cx, y + 22, 20)

    def para_icon(p, cx, y):
        _lines(p, cx, y + 22, "just")

    return [("클립보드", 92, lambda p, x, y, w: _clipboard(p, x, y), paste_icon),
            ("글꼴", 210, font, font_icon), ("단락", 196, para, para_icon),
            ("스타일", 58, _big("스타일", _styles_icon), _styles_icon),
            ("편집", 54, _big("편집", _mag), None),
            ("음성", 56, _big("받아", _mic, two="쓰기"), None),
            ("민감도", 56, _big("민감도", _sense, color="#a19f9d"), None),
            ("편집기", 56, _big("편집기", _editor, False), None),
            ("추가 기능", 62, _big("추가", _addins, two="기능"), None)]


def _style_gallery(p, x, y, w):
    styles = (("표준", 13, INK, False), ("간격 없음", 13, INK, False), ("제목 1", 16, "#2e74b5", False),
              ("제목 2", 14, "#2e74b5", False), ("제목", 16.5, INK, False), ("부제", 12, "#767676", False),
              ("강조", 13, "#404040", False), ("굵게", 13, INK, True))
    n = max(1, min(len(styles), int((w - 28) // 72)))
    total = n * 72 + 28
    p.box(x + 5, y + 7, total - 10, 68, "#ffffff", "#d2d0ce", r=3)
    for i, (label, size, c, bold) in enumerate(styles[:n]):
        cx = x + 8 + i * 72
        if i == 0:
            p.box(cx, y + 10, 70, 62, None, "#8a8886", r=2, lw=2)
        p.text(cx, y + 32, "가나다라", size, c, "ko", bold, 70, "c")
        p.text(cx, y + 59, label, 11, INK, "ko", w=70, align="c")
    gx = x + total - 17
    p.vline(gx - 7, y + 7, 68, "#d2d0ce")
    p.chevron(gx, y + 19, "#a19f9d", way="up")
    p.chevron(gx, y + 41)
    p.hline(gx - 3, y + 60, 6, "#555555")
    p.chevron(gx, y + 65)
    return total


def _word_pages(v, x, y, pw, top, bottom):
    """쪽과 본문. 반환: 그린 쪽 수."""
    p = v.p
    mx = min(94, max(18, pw * .11))
    tw = pw - 2 * mx
    PH = max(1123 * pw / 794, 700)
    mark = "#8a8a8a"
    pages = 0

    def new_page(py):
        nonlocal pages
        pages += 1
        p.box(x, py, pw, PH, "#ffffff", "#c6c6c6")
        for a, b, dx, dy in ((mx, 94, -1, -1), (pw - mx, 94, 1, -1)):
            p.hline(x + a + (0 if dx > 0 else -16), py + b, 16, "#b0b0b0")
            p.vline(x + a, py + b - 16, 16, "#b0b0b0")

    page_y = y
    new_page(page_y)
    cy = page_y + 110

    def room(h):
        """h 만큼 쓸 자리. 쪽이 넘어가면 새 쪽. 화면 아래로 벗어나면 False."""
        nonlocal cy, page_y
        if cy + h > page_y + PH - 90:
            page_y += PH + 14
            if page_y >= bottom:
                return False
            new_page(page_y)
            cy = page_y + 100
        return cy < bottom

    def end_mark(mx_, my):
        if mx_ + 10 < x + pw - 4:
            p.enter(mx_ + 2, my, 10, mark)

    t = v.now
    for kind, val in DOC:
        if isinstance(val, str):
            val = val.replace("{year}", str(t.tm_year)).replace("{month}", str(t.tm_mon))
            val = val.replace("{quarter}", str((t.tm_mon + 2) // 3))
        if kind == "table":
            cw = tw / 4
            for r, row in enumerate(val):
                if not room(26):
                    return pages
                if r == 0:
                    p.fill(x + mx, cy, tw, 26, "#deeaf6")
                for k, cell in enumerate(row):
                    p.box(x + mx + k * cw, cy, cw + .6, 26.6, line="#7f7f7f")
                    p.text(x + mx + k * cw + 5, cy + 13, cell, 13, INK, "ko", r == 0, cw - 10, "c")
                cy += 26
            cy += 16
            continue
        size, lh, color, bold, indent, gap = {
            "title": (22, 34, "#1f1f1f", True, 0, 10), "meta": (12, 20, "#595959", False, 0, 18),
            "h": (16, 26, "#2e74b5", True, 0, 6), "p": (13.3, 23, "#222222", False, 0, 10),
            "b": (13.3, 23, "#222222", False, 24, 2)}[kind]
        lines = wrap(p, val, tw - indent - 14, size, "ko", bold)
        for i, line in enumerate(lines):
            if not room(lh):
                return pages
            if kind == "title":
                used = p.text(x + mx, cy + lh / 2, line, size, color, "ko", bold, tw - 14, "c")
                end_mark(x + mx + (tw - 14 + used) / 2, cy + lh / 2)
            else:
                if kind == "b" and i == 0:
                    p.circle(x + mx + 9, cy + lh / 2, 2.6, "#222222")
                used = p.text(x + mx + indent, cy + lh / 2, line, size, color, "ko", bold)
                if i == len(lines) - 1:
                    end_mark(x + mx + indent + used, cy + lh / 2)
            cy += lh
        cy += gap
    return pages


def word(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, OFFICE_BG)
    y = 0
    if v.caption:
        _office_title(v, "word", v.name + " - Word")
        y = 48
    status = H - 22 if H - y >= 100 else H
    if H - y >= 68:
        _office_tabs(v, y, ["파일", "홈", "삽입", "그리기", "디자인", "레이아웃", "참조", "편지", "검토", "보기", "도움말"],
                     "#185abd", True)
        y += 29
    if status - y >= 190:
        _ribbon(v, y, _word_groups(), gallery=(3, _style_gallery))
        y += 104
    ruler = status - y >= 240 and W >= 420
    sb = 16 if W >= 220 else 0
    area = W - sb
    pw = min(794, area - (56 if ruler else 20))
    px = max((area - pw) / 2, 4)
    if pw < 120:
        pw, px = area - 8, 4
    top = y + (24 if ruler else 0)
    p.q.save()
    p.q.setClipRect(p.rect(0, top, area, status - top))
    pages = _word_pages(v, px, top + 8, pw, top, status)
    p.q.restore()
    PH = max(1123 * pw / 794, 700)
    total = max(3, pages)
    if ruler:                                             # 가로·세로 눈금자
        mx = min(94, max(18, pw * .11))
        p.fill(px, y + 3, pw, 16, "#c8c8c8")
        p.fill(px + mx, y + 3, pw - 2 * mx, 16, "#ffffff")
        unit = 794 / 42
        for i in range(1, int((pw - mx) / unit) + 1):
            tx = px + mx + i * unit
            if i % 2 == 0:
                p.text(tx - 10, y + 11, str(i), 9, "#444444", w=20, align="c")
            else:
                p.vline(tx, y + 9, 4, "#777777")
        for t in ([(-4, 3), (4, 3), (4, 6), (0, 10), (-4, 6)], [(-4, 21), (4, 21), (4, 18), (0, 14), (-4, 18)]):
            p.path([(px + mx + a, y + b) for a, b in t], "#777777", 1, "#f3f3f3", True)
        p.path([(px + pw - mx + a, y + b) for a, b in [(-4, 21), (4, 21), (4, 18), (0, 14), (-4, 18)]],
               "#777777", 1, "#f3f3f3", True)
        if px >= 40:
            p.fill(8, top + 8, 16, min(94, status - top - 8), "#c8c8c8")
            if status - top > 102:
                p.fill(8, top + 102, 16, status - top - 102, "#ffffff")
            for i in range(1, int((status - top - 102) / unit) + 1):
                ty = top + 102 + i * unit
                if i % 2 == 0:
                    p.text(8, ty, str(i), 9, "#444444", w=16, align="c")
                else:
                    p.hline(14, ty, 4, "#777777")
    if sb:
        scrollbar(p, area, y, status - y, min(.8, (status - top) / (total * PH)), bg=OFFICE_BG)
    if status < H:
        p.fill(0, status, W, 22, "#f3f3f3")
        p.hline(0, status, W, "#d2d0ce")
        rx = _status_right(v, status, (_view_read, _view_page, _view_break), 1)
        if W >= 900:
            rx -= p.width("포커스", 11.5) + 36
            p.box(rx + 6, status + 5, 12, 12, line="#404040")
            p.text(rx + 23, status + 11, "포커스", 11.5, INK)
        x = 10
        for t, pad in ((f"1/{total} 페이지", 0), (f"{total * 312 - 58}개 단어", 0), ("한국어", 0),
                       ("텍스트 자동 완성: 꺼짐", 0), ("접근성: 계속 진행 가능", 18)):
            tw = p.width(t, 11.5) + pad
            if x + tw > rx - 12:
                break
            if pad:
                _accessibility(p, x, status + 11)
            p.text(x + pad, status + 11, t, 11.5, INK)
            x += tw + 22


# ───────────────────────── 파워포인트 ─────────────────────────

ORANGE, DECK, DECK2, SOFT = "#c43e1c", "#1f3864", "#c55a11", "#f2f2f2"
SHOWN = 3               # 가운데에 크게 보일 슬라이드


class _Slide:
    """슬라이드 한 장(960×540)을 (x, y)에 너비 w 로 그리는 붓."""

    def __init__(self, p, x, y, w):
        self.p, self.x, self.y, self.k = p, x, y, w / 960

    def fill(self, x, y, w, h, c):
        self.p.fill(self.x + x * self.k, self.y + y * self.k, w * self.k, h * self.k, c)

    def box(self, x, y, w, h, c=None, line=None, r=0):
        self.p.box(self.x + x * self.k, self.y + y * self.k, w * self.k, h * self.k, c, line, r * self.k)

    def path(self, pts, c, w=1.0, fill=None, close=False):
        self.p.path([(self.x + x * self.k, self.y + y * self.k) for x, y in pts], c, max(.6, w * self.k), fill, close)

    def dot(self, x, y, r, c):
        self.p.circle(self.x + x * self.k, self.y + y * self.k, r * self.k, c)

    def text(self, x, cy, t, size, c="#262626", bold=False, w=None, align="l"):
        """작은 그림에서는 글자 대신 읽히지 않는 줄로."""
        if size * self.k * self.p.s < 4:
            n = len(t) * size * .72
            n = min(n, w) if w else n
            x += {"l": 0, "c": ((w or n) - n) / 2, "r": (w or n) - n}[align]
            return self.fill(x, cy - size * .16, n, size * .36, c)
        self.p.text(self.x + x * self.k, self.y + cy * self.k, t, size * self.k, c, "ko", bold, w and w * self.k, align)


def _slide_title(s, t):
    s.fill(0, 0, 960, 540, "#ffffff")
    s.fill(48, 44, 7, 34, DECK2)
    s.text(68, 61, t, 27, DECK, True)
    s.fill(48, 92, 864, 1.6, "#d9d9d9")


def _slide_cover(s, t):
    s.fill(0, 0, 960, 540, DECK)
    s.fill(0, 372, 960, 168, "#ffffff")
    s.fill(72, 244, 64, 5, DECK2)
    s.text(72, 186, t["name"], 42, "#ffffff", True, 816)
    s.text(72, 284, "%d년 %d분기 추진 실적과 계획" % (t["year"], t["quarter"]), 21, "#d6dcea")
    s.text(72, 446, "운영지원팀", 20, DECK, True)
    s.text(72, 478, "%d년 %d월" % (t["year"], t["month"]), 17, "#7f7f7f")


def _slide_agenda(s, t):
    _slide_title(s, "목차")
    for i, x in enumerate(("추진 배경", "주요 실적", "세부 일정", "개선 사항", "협조 요청")):
        y = 146 + i * 72
        s.box(110, y - 24, 48, 48, DECK if i else DECK2, r=6)
        s.text(110, y, str(i + 1), 22, "#ffffff", True, 48, "c")
        s.text(184, y, x, 23)
        s.fill(184, y + 30, 660, 1, "#e4e4e4")


def _slide_chart(s, t):
    _slide_title(s, "주요 실적")
    for i, (head, line) in enumerate((("처리 건수 증가", "지난 분기보다 접수와 처리가 모두 늘었습니다."),
                                      ("처리 기간 단축", "평균 4.2일에서 2.8일로 줄었습니다."),
                                      ("문서 서식 통합", "부서별 양식 12종을 5종으로 정리했습니다."),
                                      ("만족도 조사", "응답자의 87%가 이전보다 편하다고 답했습니다."))):
        y = 146 + i * 88
        s.dot(62, y, 6, DECK2)
        s.text(80, y, head, 21, DECK, True)
        s.text(80, y + 32, line, 16, "#595959", w=360)
    s.box(478, 122, 434, 340, SOFT, r=8)
    s.text(500, 148, "월별 처리 현황 (건)", 16, DECK, True)
    for i in range(5):
        s.fill(532, 190 + i * 52, 356, 1, "#d9d9d9")
        s.text(490, 190 + i * 52, str(200 - i * 50), 12, "#7f7f7f", w=34, align="r")
    first, line = (t["quarter"] - 1) * 3 + 1, []
    for i, (a, b) in enumerate(((118, 96), (141, 128), (172, 163))):
        x = 566 + i * 116
        s.fill(x, 398 - a * 1.04, 36, a * 1.04, DECK)
        s.fill(x + 40, 398 - b * 1.04, 36, b * 1.04, DECK2)
        s.text(x - 6, 398 - a * 1.04 - 12, str(a), 13, w=48, align="c")
        s.text(x + 34, 398 - b * 1.04 - 12, str(b), 13, w=48, align="c")
        s.text(x - 12, 418, "%d월" % (first + i), 14, "#595959", w=100, align="c")
        line.append((x + 38, 398 - a * 1.04 - 34))
    for x, c, name in ((590, DECK, "접수"), (700, DECK2, "처리")):
        s.fill(x, 438, 14, 10, c)
        s.text(x + 20, 443, name, 13, "#595959")
    s.text(48, 500, "* 집계 기준: 업무 관리 시스템 등록 문서", 13, "#8c8c8c")


def _slide_table(s, t):
    _slide_title(s, "세부 일정")
    first = (t["quarter"] - 1) * 3 + 1
    rows = (("구분", "내용", "기간", "담당"), ("준비", "현황 조사와 의견 수렴", "%d월 1~2주" % first, "운영지원팀"),
            ("설계", "서식 정리와 절차 초안 작성", "%d월 3~4주" % first, "운영지원팀"),
            ("시범", "두 개 부서에서 먼저 적용", "%d월" % (first + 1), "총무팀"),
            ("보완", "시범 결과 반영", "%d월 1~2주" % (first + 2), "운영지원팀"),
            ("확대", "전 부서 적용과 안내 교육", "%d월 3~4주" % (first + 2), "각 부서"))
    for r, row in enumerate(rows):
        y, x = 124 + r * 58, 48
        s.fill(48, y, 864, 58, DECK if not r else SOFT if r % 2 == 0 else "#ffffff")
        for cell, w in zip(row, (128, 396, 180, 160)):
            s.text(x + 14, y + 29, cell, 17, "#ffffff" if not r else "#262626", not r, w - 28, "c" if w != 396 or not r else "l")
            x += w
        s.fill(48, y + 57, 864, 1, "#c9c9c9")


def _slide_compare(s, t):
    _slide_title(s, "개선 사항")
    for x, head, c, items in ((48, "이전", "#7f7f7f", ("부서마다 다른 양식", "메일로 주고받는 첨부 파일", "담당자만 아는 진행 상황")),
                              (516, "이후", DECK, ("공용 양식 한 벌", "공유 폴더에서 함께 편집", "한눈에 보이는 진행 현황"))):
        s.box(x, 128, 396, 340, SOFT, r=10)
        s.box(x, 128, 396, 58, c, r=10)
        s.fill(x, 160, 396, 26, c)
        s.text(x, 157, head, 22, "#ffffff", True, 396, "c")
        for i, line in enumerate(items):
            s.dot(x + 38, 240 + i * 74, 6, c)
            s.text(x + 58, 240 + i * 74, line, 19)
    s.path([(456, 280), (484, 280), (484, 264), (508, 298), (484, 332), (484, 316), (456, 316)], None, fill=DECK2, close=True)


def _slide_numbers(s, t):
    _slide_title(s, "기대 효과")
    for i, (n, head, line) in enumerate((("33%", "처리 기간 단축", "평균 4.2일 → 2.8일"), ("5종", "서식 통합", "12종에서 정리"),
                                         ("87%", "만족 응답", "직원 설문 결과"))):
        x = 48 + i * 298
        s.box(x, 140, 268, 300, SOFT, r=12)
        s.fill(x, 140, 268, 8, (DECK, DECK2, "#548235")[i])
        s.text(x, 232, n, 56, (DECK, DECK2, "#548235")[i], True, 268, "c")
        s.text(x, 318, head, 22, "#262626", True, 268, "c")
        s.text(x, 358, line, 17, "#7f7f7f", w=268, align="c")


def _slide_requests(s, t):
    _slide_title(s, "협조 요청")
    for i, line in enumerate(("부서별 담당자 한 명을 지정해 주세요.", "기존 양식의 사용 현황을 회신해 주세요.",
                              "보관 기간이 지난 문서의 목록을 확인해 주세요.", "안내 교육에 참석할 인원을 알려 주세요.")):
        s.box(64, 138 + i * 82, 28, 28, None, DECK, r=4)
        s.text(112, 152 + i * 82, line, 21)


def _slide_end(s, t):
    s.fill(0, 0, 960, 540, DECK)
    s.text(0, 250, "감사합니다", 46, "#ffffff", True, 960, "c")
    s.fill(448, 306, 64, 5, DECK2)
    s.text(0, 350, "운영지원팀", 19, "#d6dcea", w=960, align="c")


SLIDES = (_slide_cover, _slide_agenda, _slide_chart, _slide_table, _slide_compare, _slide_numbers, _slide_requests, _slide_end)


def _new_slide(p, cx, y):
    p.box(cx - 13, y + 12, 24, 17, "#ffffff", "#3b3a39", r=1.5)
    p.fill(cx - 9, y + 16, 12, 2, "#a19f9d")
    p.fill(cx - 9, y + 21, 16, 1.5, "#c8c6c4")
    p.circle(cx + 11, y + 29, 6.5, "#ffffff", ORANGE)
    p.hline(cx + 7.5, y + 29, 7, ORANGE, max(1, int(p.s)))
    p.vline(cx + 11, y + 25.5, 7, ORANGE, max(1, int(p.s)))


def _shapes_icon(p, cx, y):
    p.circle(cx - 5, y + 18, 8, "#dce6f2", BLUE_ICON)
    p.box(cx - 2, y + 18, 14, 14, "#fbe5d6", ORANGE)


def _arrange_icon(p, cx, y):
    p.box(cx - 12, y + 10, 14, 14, "#f7c873", "#c9822b")
    p.box(cx - 3, y + 19, 14, 14, "#ffffff", "#555555")


def _designer_icon(p, cx, y):
    p.box(cx - 12, y + 11, 24, 18, "#ffffff", "#3b3a39", r=1.5)
    p.path([(cx + 2, y + 15), (cx - 5, y + 23), (cx, y + 23), (cx - 3, y + 34), (cx + 8, y + 21), (cx + 2, y + 21), (cx + 7, y + 15)],
           None, fill="#f2a33a", close=True)


def _shape_gallery(p, x, y, w):
    """도형 모음과 [정렬]·[빠른 스타일]. 쓴 너비를 돌려준다."""
    n = max(4, min(9, int((w - 150) // 24)))
    p.box(x + 6, y + 7, n * 24 + 24, 68, "#ffffff", "#d2d0ce", r=3)
    c = "#3b3a39"
    for i in range(n * 3):
        cx, cy = x + 20 + i % n * 24, y + 19 + i // n * 22
        kind = (i * 5 + i // n) % 8
        if kind == 0:
            p.box(cx - 7, cy - 5, 14, 10, line=c)
        elif kind == 1:
            p.circle(cx, cy, 6, line=c)
        elif kind == 2:
            p.path([(cx - 6, cy + 5), (cx + 6, cy - 5)], c, 1)
        elif kind == 3:
            p.path([(cx - 6, cy + 5), (cx, cy - 6), (cx + 6, cy + 5)], c, 1, close=True)
        elif kind == 4:
            p.path([(cx - 7, cy - 2), (cx + 1, cy - 2), (cx + 1, cy - 6), (cx + 7, cy), (cx + 1, cy + 6), (cx + 1, cy + 2), (cx - 7, cy + 2)], c, 1, close=True)
        elif kind == 5:
            p.box(cx - 7, cy - 5, 14, 10, line=c, r=3.5)
        elif kind == 6:
            p.path([(cx, cy - 6), (cx + 7, cy), (cx, cy + 6), (cx - 7, cy)], c, 1, close=True)
        else:
            p.path([(cx - 6, cy - 5), (cx - 6, cy + 5), (cx + 6, cy + 5)], c, 1)
    gx = x + n * 24 + 19
    p.vline(gx - 7, y + 7, 68, "#d2d0ce")
    p.chevron(gx, y + 19, "#a19f9d", way="up")
    p.chevron(gx, y + 41)
    p.hline(gx - 3, y + 60, 6, "#555555")
    p.chevron(gx, y + 65)
    x0 = x + n * 24 + 34
    _big("정렬", _arrange_icon)(p, x0, y, 44)
    _big("빠른", _styles_icon, two="스타일")(p, x0 + 46, y, 50)
    return n * 24 + 34 + 102


def _powerpoint_groups():
    def slides(p, x, y, w):
        _new_slide(p, x + 29, y)
        p.text(x + 2, y + 48, "새", 12, INK, w=54, align="c")
        p.text(x + 2, y + 63, "슬라이드", 12, INK, w=54, align="c")
        for i, (t, more) in enumerate((("레이아웃", True), ("다시 설정", False), ("구역", True))):
            cy = y + 15 + i * 25
            p.box(x + 64, cy - 6, 15, 12, "#ffffff", "#3b3a39", r=1)
            p.hline(x + 67, cy - 2, 9, ORANGE)
            p.hline(x + 67, cy + 2, 9, "#a19f9d")
            end = x + 85 + p.text(x + 85, cy, t, 12, INK)
            if more:
                p.chevron(end + 8, cy, k=2.5)
    word = _word_groups()
    return [word[0], ("슬라이드", 158, slides, _new_slide), word[1], word[2],
            ("그리기", 58, _big("도형", _shapes_icon), _shapes_icon), ("편집", 54, _big("편집", _mag), None),
            ("음성", 56, _big("받아", _mic, two="쓰기"), None), ("추가 기능", 62, _big("추가", _addins, two="기능"), None),
            ("디자이너", 62, _big("디자이너", _designer_icon, False), None)]


def _view_normal(p, cx, cy):
    p.box(cx - 7, cy - 6, 14, 12, line="#404040")
    p.vline(cx - 3, cy - 6, 12, "#404040")
    p.hline(cx - 3, cy + 2, 10, "#404040")


def _view_sorter(p, cx, cy):
    for dx, dy in ((-7, -6), (1, -6), (-7, 1), (1, 1)):
        p.box(cx + dx, cy + dy, 6, 5, line="#404040")


def _view_show(p, cx, cy):
    p.hline(cx - 7, cy - 6, 14, "#404040")
    p.box(cx - 6, cy - 6, 12, 8, line="#404040")
    p.vline(cx, cy + 2, 3, "#404040")
    p.hline(cx - 3, cy + 5, 6, "#404040")


def powerpoint(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, OFFICE_BG)
    y = 0
    if v.caption:
        _office_title(v, "powerpoint", v.name + " - PowerPoint")
        y = 48
    status = H - 22 if H - y >= 100 else H
    if H - y >= 68:
        _office_tabs(v, y, ["파일", "홈", "삽입", "그리기", "디자인", "전환", "애니메이션", "슬라이드 쇼", "녹화", "검토", "보기", "도움말"],
                     ORANGE, False)
        y += 29
    if status - y >= 190:
        _ribbon(v, y, _powerpoint_groups(), gallery=(4, _shape_gallery))
        y += 104
    about = {"name": re.sub(r"\.pptx?$", "", v.name, flags=re.I), "year": v.now.tm_year, "month": v.now.tm_mon, "quarter": (v.now.tm_mon + 2) // 3}
    pane = max(150, min(236, W * .15)) if W >= 520 else 0
    p.q.save()
    p.q.setClipRect(p.rect(0, y, W, status - y))
    if pane:                                              # 왼쪽의 작은 슬라이드들
        tw = pane - 46
        th, ty = tw * 9 / 16, y + 10
        for i, one in enumerate(SLIDES):
            if ty >= status:
                break
            on = i + 1 == SHOWN
            p.text(4, ty + 8, str(i + 1), 12, ORANGE if on else GREY, bold=on, w=22, align="r")
            if on:
                p.box(30, ty - 3, tw + 6, th + 6, "#ffffff", ORANGE, r=4, lw=2)
            one(_Slide(p, 33, ty, tw), about)
            p.box(33, ty, tw, th, None, "#c8c6c4")
            ty += th + 14
        p.vline(pane, y, status - y, "#cfcdcb")
    note = 30 if status - y >= 320 else 0
    sb = 16 if W >= 220 else 0
    left, room, tall = pane + 1 if pane else 0, W - (pane + 1 if pane else 0) - sb, status - y - note
    sw = max(40, min(room - 28, (tall - 28) * 16 / 9))
    sh = sw * 9 / 16
    sx, sy = left + (room - sw) / 2, y + (tall - sh) / 2
    p.box(sx + 1, sy + 1.5, sw, sh, "#c2c2c2")
    SLIDES[SHOWN - 1](_Slide(p, sx, sy, sw), about)
    p.box(sx, sy, sw, sh, None, "#bdbdbd")
    if note:
        p.fill(left, status - note, W - left, note, "#ffffff")
        p.hline(left, status - note, W - left, "#cfcdcb")
        p.text(left + 14, status - note / 2, "슬라이드 노트를 추가하려면 클릭하십시오.", 12, "#8a8886", w=room - 24)
    p.q.restore()
    if sb:
        scrollbar(p, W - sb, y, status - note - y, 1 / len(SLIDES), (SHOWN - 1) / (len(SLIDES) - 1), bg=OFFICE_BG)
    if status < H:
        p.fill(0, status, W, 22, "#f3f3f3")
        p.hline(0, status, W, "#d2d0ce")
        rx = _status_right(v, status, (_view_normal, _view_sorter, _view_read, _view_show), 0)
        if W >= 900:
            rx -= p.width("슬라이드 노트", 11.5) + 36
            for d in (0, 4, 8):
                p.hline(rx + 6, status + 7 + d, 11, "#404040")
            p.text(rx + 23, status + 11, "슬라이드 노트", 11.5, INK)
        x = 10
        for t, pad in ((f"슬라이드 {SHOWN}/{len(SLIDES)}", 0), ("한국어", 0), ("접근성: 계속 진행 가능", 18)):
            tw = p.width(t, 11.5) + pad
            if x + tw > rx - 12:
                break
            if pad:
                _accessibility(p, x, status + 11)
            p.text(x + pad, status + 11, t, 11.5, INK)
            x += tw + 22


# ───────────────────────── 아이콘 ─────────────────────────

def _page_icon(light, mid, dark, tile, letter):
    def draw(p):
        p.box(9, 2, 22, 28, light, r=3)
        p.fill(9, 11, 22, 10, mid)
        p.box(9, 20, 22, 10, dark, r=3)
        p.box(1, 8, 17, 17, tile, r=2.5)
        for pts, w in letter:
            p.path(pts, "#ffffff", w)
    return draw


def _powerpoint_icon(p):
    p.circle(18, 16, 13.5, "#d35230")
    p.q.setBrush(QColor("#ff8f6b"))
    p.q.drawPie(QRectF(4.5 * p.s, 2.5 * p.s, 27 * p.s, 27 * p.s), 0, 90 * 16)
    p.box(1, 8, 17, 17, "#b7360f", r=2.5)
    p.path([(6.6, 21), (6.6, 12.3), (10, 12.3), (12.2, 13.3), (12.8, 15), (12.2, 16.8), (10, 17.8), (6.6, 17.8)], "#ffffff", 2.4)


ICONS["excel"] = _page_icon("#33c481", "#21a366", "#107c41", "#0f6b37", (([(5.5, 12), (13.5, 21)], 2.6), ([(13.5, 12), (5.5, 21)], 2.6)))
ICONS["word"] = _page_icon("#41a5ee", "#2b7cd3", "#185abd", "#103f91",
                           (([(4.5, 12.5), (6.8, 20.5), (9.5, 13.5), (12.2, 20.5), (14.5, 12.5)], 2.2),))
ICONS["powerpoint"] = _powerpoint_icon
DRAW = {"excel": excel, "word": word, "powerpoint": powerpoint}
