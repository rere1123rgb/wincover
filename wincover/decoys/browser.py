# -*- coding: utf-8 -*-
"""인터넷 창과 그 안의 글."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPen

from .base import ICONS, caption_buttons, scrollbar, wrap


# ───────────────────────── 인터넷 ─────────────────────────

ARTICLE = [
    ("p", "표 형식의 자료는 처음 입력할 때 구조를 잘 잡아 두면 이후의 정렬, 필터, 합계 계산이 훨씬 수월해집니다. "
          "이 문서에서는 사무 업무에서 자주 쓰는 정리 방법을 단계별로 설명합니다."),
    ("h", "기본 원칙"),
    ("p", "한 행에는 한 건의 기록만 적고, 한 열에는 같은 종류의 값만 넣습니다. 제목 행은 한 줄로 만들며 셀 병합은 "
          "가급적 사용하지 않는 것이 좋습니다. 빈 행이나 빈 열이 중간에 있으면 범위가 끊겨 인식될 수 있습니다."),
    ("n", "날짜는 연-월-일 형식으로 통일합니다."),
    ("n", "숫자와 단위는 서로 다른 열에 적습니다."),
    ("n", "원본 자료는 따로 보관하고 사본에서 작업합니다."),
    ("h", "자주 쓰는 함수"),
    ("p", "합계와 평균처럼 반복되는 계산은 함수를 사용하면 자료가 바뀌어도 결과가 자동으로 갱신됩니다. "
          "아래 표는 용도별로 많이 사용하는 함수를 정리한 것입니다."),
    ("table", (("함수", "용도"), ("SUM", "선택한 범위의 합계"), ("AVERAGE", "평균값 계산"),
               ("COUNTIF", "조건에 맞는 셀의 개수"), ("VLOOKUP", "기준값으로 다른 표에서 찾기"))),
    ("h", "정렬과 필터"),
    ("p", "필터를 적용하면 원본 순서를 바꾸지 않고 원하는 항목만 살펴볼 수 있습니다. 여러 기준으로 정렬할 때는 "
          "중요도가 높은 기준부터 지정합니다. 작업을 마친 뒤에는 필터를 해제했는지 확인하세요."),
    ("h", "보고용으로 다듬기"),
    ("p", "출력하거나 공유하기 전에 열 너비와 표시 형식을 정리합니다. 큰 금액에는 천 단위 구분 기호를 넣고, "
          "제목 행이 모든 쪽에 반복해서 인쇄되도록 설정하면 읽기 편합니다."),
    ("p", "마지막으로 합계가 원본 자료와 일치하는지 한 번 더 점검합니다. 작은 확인 절차만으로도 다시 작업해야 하는 "
          "일을 크게 줄일 수 있습니다."),
]


MORE = [
    ("h", "자주 묻는 질문"),
    ("p", "합계가 맞지 않을 때는 숫자가 글자로 입력된 칸이 있는지 먼저 확인합니다. 왼쪽으로 정렬된 숫자나 앞뒤의 "
          "빈칸이 흔한 원인입니다. 표시 형식을 바꾼 뒤에도 값이 그대로라면 다시 입력해 보세요."),
    ("p", "표가 길어 제목 행이 보이지 않으면 틀 고정 기능을 사용합니다. 화면을 아래로 내려도 제목이 남아 있어 "
          "어느 열을 보고 있는지 바로 알 수 있습니다."),
    ("h", "파일 관리"),
    ("p", "파일 이름에는 작성 날짜와 내용을 함께 적으면 나중에 찾기 쉽습니다. 수정할 때마다 새 이름으로 저장하기보다 "
          "버전 기록을 활용하고, 최종본은 별도의 폴더에 보관하는 방법을 권장합니다."),
    ("n", "폴더는 연도와 업무 순서로 나눕니다."),
    ("n", "임시 파일은 작업이 끝나면 정리합니다."),
    ("n", "중요한 자료는 두 곳 이상에 보관합니다."),
    ("h", "인쇄하기 전에"),
    ("p", "인쇄 미리 보기에서 쪽 나눔을 확인합니다. 열 몇 개가 다음 쪽으로 넘어간다면 용지 방향을 가로로 바꾸거나 "
          "여백을 줄여 한 쪽에 맞출 수 있습니다. 머리글에 문서 이름과 쪽 번호를 넣으면 정리하기 편합니다."),
]


def _page(v, x0, y0, x1, y1):
    """글 한 편짜리 웹 페이지."""
    p, W, d = v.p, x1 - x0, v.dark
    bg, ink, sub, line, link, soft = (("#1f1f1f", "#e8e8e8", "#a8a8a8", "#3c3c3c", "#8ab4f8", "#2a2b2d") if d else
                                      ("#ffffff", "#202124", "#70757a", "#e3e5e8", "#1a5fc4", "#f6f8fa"))
    p.fill(x0, y0, W, y1 - y0, bg)
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, W, y1 - y0))
    y = y0
    if y1 - y0 >= 150:
        p.box(x0 + 20, y + 14, 24, 24, "#2f7d6d", r=6)
        p.text(x0 + 20, y + 26, "지", 13, "#ffffff", "ko", True, 24, "c")
        used = p.text(x0 + 52, y + 26, "생활 지식 도움말", 15, ink, bold=True, w=W - 72)
        end = x0 + 52 + used
        right = x1 - 20
        if W >= 700:
            sw = min(260, W * .25)
            p.box(right - sw, y + 11, sw, 30, soft, line, r=15)
            p.glyph(0xE721, right - sw + 18, y + 26, 13, sub)
            p.text(right - sw + 34, y + 26, "문서 검색", 12.5, sub, w=sw - 44)
            right -= sw + 16
            x = end + 36
            for t in ("사무", "문서 작성", "정보 관리", "생활"):
                tw = p.width(t, 13)
                if x + tw > right:
                    break
                p.text(x, y + 26, t, 13, ink)
                x += tw + 28
        y += 52
        p.hline(x0, y, W, line)
    left = 220 if W >= 1060 else 0
    rside = 260 if W >= 1320 else 0
    pad = 20 if W < 600 else 40
    cw = min(760, W - left - rside - 2 * pad)
    cx = x0 + left + max(pad, (W - left - rside - cw) / 2)
    if left:
        p.text(x0 + 32, y + 40, "목차", 12, sub, bold=True)
        heads = ["개요"] + [t for k, t in ARTICLE if k == "h"]
        for i, t in enumerate(heads):
            cy = y + 72 + i * 30
            if cy > y1 - 12:
                break
            if i == 0:
                p.fill(x0 + 20, cy - 10, 3, 20, link)
            p.text(x0 + 32, cy, t, 13, link if i == 0 else ink, w=left - 48)
    if rside:
        rx = x1 - rside - 10
        items = ("문서 파일 이름 짓는 방법", "회의록을 간단하게 쓰는 요령", "인쇄 여백 설정하기", "자료 백업 주기 정하기",
                 "단축키로 작업 시간 줄이기")
        h = 50 + len(items) * 44
        if y + 30 + h <= y1:
            p.box(rx, y + 30, rside - 30, h, soft, line, r=8)
            p.text(rx + 16, y + 54, "함께 보면 좋은 문서", 13, ink, bold=True)
            for i, t in enumerate(items):
                cy = y + 92 + i * 44
                p.text(rx + 16, cy, t, 12.5, link, w=rside - 62)
                if i < len(items) - 1:
                    p.hline(rx + 16, cy + 22, rside - 62, line)
    y += 24
    if cw >= 60:
        y = _article(v, cx, y, cw, y1, ink, sub, line, link, soft)
    p.q.restore()


def _article(v, x, y, w, bottom, ink, sub, line, link, soft):
    p = v.p
    big = 28 if w >= 500 else 20
    p.text(x, y + 8, "홈  ›  사무  ›  문서 정리", 12, sub, w=w)
    y += 26
    for t in wrap(p, v.name, w, big, "ui", True):
        p.text(x, y + big * .75, t, big, ink, bold=True)
        y += big * 1.45
    p.text(x, y + 10, f"최종 수정 {v.now.tm_year}년 {v.now.tm_mon}월 · 읽는 데 약 5분", 12, sub, w=w)
    y += 30
    p.hline(x, y, w, line)
    y += 18
    num = 0
    for kind, val in ARTICLE + MORE:
        if y >= bottom:
            return y
        if kind == "h":
            y += 14
            for t in wrap(p, val, w, 19, "ui", True):
                p.text(x, y + 14, t, 19, ink, bold=True)
                y += 28
            p.hline(x, y + 4, w, line)
            y += 16
            num = 0
        elif kind == "table":
            first = min(180, w * .34)
            for i, (a, b) in enumerate(val):
                if i == 0:
                    p.fill(x, y, w, 32, soft)
                p.text(x + 10, y + 16, a, 13, ink, bold=i == 0, w=first - 16)
                p.text(x + first + 10, y + 16, b, 13, ink, bold=i == 0, w=w - first - 16)
                p.box(x, y, first, 32.8, line=line)
                p.box(x + first, y, w - first, 32.8, line=line)
                y += 32
            y += 14
        else:
            indent = 28 if kind == "n" else 0
            if kind == "n":
                num += 1
                p.text(x + 8, y + 13, f"{num}.", 14.5, ink)
            for t in wrap(p, val, w - indent, 14.5):
                p.text(x + indent, y + 13, t, 14.5, ink)
                y += 26
            y += 4 if kind == "n" else 14
    if y + 40 < bottom:                                      # 바닥글
        p.hline(x, y + 16, w, line)
        p.text(x, y + 40, "이 문서가 도움이 되었나요?  예 · 아니요", 12.5, sub, w=w)
    return y


def frame(v, title, address, page, scroll=(.4, 0.0)):
    """인터넷 창의 틀. 내용은 page(v, x0, y0, x1, y1)가 그린다. address = (주소, 그 뒤의 흐린 글), scroll = (막대 길이, 위치)나 None."""
    p, W, H = v.p, v.W, v.H
    d = v.dark
    strip, bar, omni, ink, sub, line = (("#1f2020", "#3c3c3c", "#282828", "#e3e3e3", "#bfbfbf", "#4a4a4a") if d else
                                        ("#d3e3fd", "#ffffff", "#e9eef6", "#1f1f1f", "#474747", "#e1e3e1"))
    y = 0
    if v.caption:
        p.fill(0, 0, W, 42, strip)
        bw = caption_buttons(v, 38, ink)
        x = 8
        if W >= 520:
            p.box(x, 8, 28, 28, "#333537" if d else "#e9f0fd", r=9)
            p.chevron(x + 14, 22, ink, 4)
            x += 36
        tw = min(232, W - bw - x - (44 if W >= 340 else 4))
        if tw >= 36:
            p.box(x, 8, tw, 34, bar, r=10)
            p.fill(x, 30, tw, 12, bar)
            for cx, side in ((x - 8, 0), (x + tw, 1)):                  # 탭 아래의 바깥 굽이
                p.fill(cx, 34, 8, 8, bar)
                p.q.save()
                p.q.setClipRect(p.rect(cx, 34, 8, 8))
                p.circle(cx + (0 if side == 0 else 8), 34, 8, strip)
                p.q.restore()
            close = tw >= 100
            if tw >= 60:
                p.icon("browser", x + 10, 17, 16)
                p.text(x + 34, 25, title, 12, ink, w=tw - (64 if close else 40))
            if close:
                p.glyph(0xE8BB, x + tw - 18, 25, 8.5, ink)
            if W >= 340:
                p.glyph(0xE710, x + tw + 24, 24, 11, ink)
        y = 42
    if H - y >= 70:
        p.fill(0, y, W, 44, bar)
        cy = y + 21
        x = 22
        p.glyph(0xE72B, x, cy, 14, ink)
        if W >= 420:
            p.glyph(0xE72A, x + 36, cy, 14, "#6f6f6f" if d else "#a8a8a8")
            x += 36
        if W >= 300:
            p.glyph(0xE72C, x + 36, cy, 14, ink)
            x += 36
        x += 24
        rx = W - 8
        if W >= 300:
            for k in (-5, 0, 5):
                p.circle(W - 20, cy + k, 1.6, ink)
            rx = W - 40
        if W >= 520:
            p.circle(rx - 16, cy, 9, line="#a8c7fa" if d else "#0b57d0", lw=1.5)
            p.glyph(0xE77B, rx - 16, cy + .5, 11, "#a8c7fa" if d else "#0b57d0")
            rx -= 40
        ow = rx - x
        if ow >= 50:
            p.box(x, cy - 17, ow, 34, omni, r=17)
            p.circle(x + 18, cy, 12, "#3c3c3c" if d else "#ffffff")
            for dy, dx in ((-3, -2), (3, 2)):
                p.hline(x + 12, cy + dy, 12, sub, max(1, int(p.s)))
                p.circle(x + 18 + dx, cy + dy, 2.4, "#3c3c3c" if d else "#ffffff", sub, 1.3)
            room = ow - 40 - (36 if ow >= 200 else 10)
            used = p.text(x + 38, cy, address[0], 14, ink, w=room)
            p.text(x + 38 + used, cy, address[1], 14, sub, w=room - used)
            if ow >= 200:
                p.glyph(0xE734, x + ow - 20, cy, 15, sub)
        y += 44
        p.hline(0, y - 1, W, line)
    sb = 15 if scroll and W >= 300 and H - y >= 80 else 0
    page(v, 0, y, W - sb, H)
    if sb:
        scrollbar(p, W - sb, y, H - y, *scroll, bg="#2c2c2c" if d else "#fafafa", thumb="#8a8a8a", w=sb)


def browser(v):
    frame(v, v.name, ("guide.example.kr", "/office/spreadsheet-basics"), _page)


def _icon(p):
    p.circle(16, 16, 15, "#1b6fd0")
    for r in (QRectF(9, 1.5, 14, 29), QRectF(2, 8, 28, 16)):
        p.q.setBrush(Qt.NoBrush)
        p.q.setPen(QPen(QColor("#bfe0ff"), max(1.0, 1.7 * p.s)))
        p.q.drawEllipse(QRectF(r.x() * p.s, r.y() * p.s, r.width() * p.s, r.height() * p.s))
    p.path([(2, 16), (30, 16)], "#bfe0ff", 1.7)


ICONS["browser"] = _icon
DRAW = {"browser": browser}
