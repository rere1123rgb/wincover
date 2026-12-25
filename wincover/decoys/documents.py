# -*- coding: utf-8 -*-
"""한글 문서 편집기와 PDF 문서 보기."""
import datetime

from .base import ICONS, Pen, caption_buttons, holiday, scrollbar, workday, wrap


# ───────────────────────── 공통: 쪽 나누기 ─────────────────────────

PAGE_W, PAGE_H = 794, 1123          # A4 (u)
INK, SUB = "#1c1c1c", "#555a62"


def _date(now, days=0):
    return datetime.date(now.tm_year, now.tm_mon, now.tm_mday) + datetime.timedelta(days=days)


def _md(d):
    return f"{d.month}. {d.day}.({'월화수목금토일'[d.weekday()]})"


def _workday(now, days):
    """days 일 뒤. 쉬는 날이면 그다음 평일."""
    d = _date(now, days)
    while d.weekday() >= 5 or holiday(d):
        d += datetime.timedelta(days=1)
    return d


def _flow(blocks, room, count):
    """(높이, 그리기(q, y) 또는 None=빈칸, 뒤에 붙어야 할 높이) 묶음을 count 쪽까지 나눈다. 높이 None 은 쪽 나눔."""
    pages, cur, y = [], [], 0
    for h, fn, keep in blocks:
        if h is None or y and y + h + keep > room:
            if y:
                pages.append(cur)
                cur, y = [], 0
                if len(pages) >= count:
                    return pages
        if h is None or fn is None and not y:
            continue
        if fn:
            cur.append((y, fn))
        y += h
    return pages + [cur]


def _gap(h):
    return h, None, 0


def _para(q, text, x, width, size=14.7, lh=25, mark="", bold=False, keep=0, caret=False):
    """내어쓰기 문단: mark 는 왼쪽에 두고 text 를 그 오른쪽에서 줄바꿈한다. 줄마다 한 묶음. caret 은 끝에 커서."""
    off = q.width(mark + " ", size, "ko", bold) if mark else 0
    lines = wrap(q, text, width - off, size, "ko", bold)
    for i, line in enumerate(lines):
        def fn(q, y, i=i, line=line):
            if i == 0 and mark:
                q.text(x, y + lh / 2, mark, size, INK, "ko", bold)
            used = q.text(x + off, y + lh / 2, line, size, INK, "ko", bold)
            if caret and i == len(lines) - 1:
                q.vline(x + off + used + 2, y + 4, lh - 7, "#000000", 2)
        yield lh, fn, keep if i == len(lines) - 1 else 0


def _table(x, widths, rows, rh=30, head=True, aligns="", size=13, shade="#dfe6f0"):
    """표 하나. head 면 첫 줄에 바탕색. aligns 는 칸마다 c/l/r."""
    def fn(q, y):
        total = sum(widths)
        if head:
            q.fill(x, y, total, rh, shade)
        for r, row in enumerate(rows):
            cx = x
            for k, (w, t) in enumerate(zip(widths, row)):
                top = head and r == 0
                q.text(cx + 8, y + (r + .5) * rh, t, size, INK, "ko", top, w - 16, "c" if top else (aligns[k:k + 1] or "c"))
                cx += w
        for r in range(len(rows) + 1):
            q.hline(x, y + r * rh, total, "#333333")
        if head:
            q.hline(x, y + rh - 2.5, total, "#333333")
        cx = x
        for w in (0,) + tuple(widths):
            cx += w
            q.vline(cx, y, rh * len(rows), "#333333")
    return rh * len(rows) + 2, fn, 0


def _sheet(p, x, y, z, area, draw):
    """area 안에 (x, y)를 왼쪽 위로 하는 z 배 A4 한 장. draw(q)는 쪽 좌표로 그린다."""
    p.q.save()
    p.q.setClipRect(p.rect(*area))
    p.fill(x + 3, y + 3, PAGE_W * z, PAGE_H * z, "#80858d")
    p.fill(x, y, PAGE_W * z, PAGE_H * z, "#ffffff")
    p.q.translate(p.px(x), p.px(y))
    draw(Pen(p.q, p.s * z))
    p.q.restore()


# ───────────────────────── 한글 ─────────────────────────

ML, MT, MB = 92, 112, 100
TW = PAGE_W - ML * 2
BLUE = "#2b66b8"

MENUS = ("파일", "편집", "보기", "입력", "서식", "쪽", "보안", "검토", "도구")

DISCUSS = (("접수 창구", "요청 접수 창구를 공용 양식 하나로 통일", "김민수", 6), ("처리 기준", "긴급 요청 판단 기준과 회신 기한 명시", "이서연", 9),
           ("자료 관리", "공유 폴더 구조 정비 및 보관 연한 설정", "박지훈", 13), ("교육 지원", "신규 직원용 업무 안내서 보완 배포", "최유진", 16),
           ("일정 점검", "격주 점검 회의에서 진행 상황 확인", "정하늘", 20))

TOPICS = ("사무용품 신청 절차", "회의실 예약 운영", "문서 보존 기간 관리", "정기 점검 일정", "업무 인수인계 서식",
          "내부 교육 운영", "장비 대여 관리", "우편물 발송 처리")
NOTES = ("부서별 담당자를 지정하고 처리 현황을 매주 금요일까지 공유하기로 함.",
         "기존 서식은 다음 분기까지 함께 사용하고 이후에는 새 서식만 접수함.",
         "누락 항목은 담당자가 확인한 뒤 보완하여 다시 등록하도록 안내함.",
         "예산이 필요한 사항은 별도 검토를 거쳐 다음 회의에 상정하기로 함.",
         "현장 의견을 반영하여 절차를 간소화하고 안내문을 새로 작성함.")


def _title_box(text):
    def fn(q, y):
        q.box(ML, y, TW, 62, None, "#1c1c1c", lw=1.6)
        q.box(ML + 4, y + 4, TW - 8, 54, "#f1f4f9", "#1c1c1c")
        q.text(ML, y + 31, text, 26, INK, "ko", True, TW, "c")
    return 62, fn, 0


def _hwp_blocks(q, v):
    now = v.now

    def head(t):
        return _para(q, t, ML, TW, 17, 30, bold=True, keep=60)

    def ga(mark, t, caret=False):
        return _para(q, t, ML + 14, TW - 14, mark=mark, caret=caret)

    def num(mark, t):
        return _para(q, t, ML + 36, TW - 36, mark=mark)

    met = workday(_date(now, -1))
    yield _title_box("회의 결과 보고")
    yield _gap(18)
    info = (("일  시", f"{met.year}. {_md(met)} 14:00 ~ 15:30"), ("장  소", "본관 3층 소회의실"),
            ("참 석 자", "김민수 팀장, 이서연 과장, 박지훈 대리, 최유진 주임, 정하늘 사원"),
            ("안  건", "업무 요청 처리 절차 개선 방안 협의"))
    yield 114, _table(ML, (110, TW - 110), info, 28, False, "cl")[1], 0
    yield _gap(16)
    yield from head("1. 추진 배경")
    yield from ga("가.", "부서마다 요청을 받는 방식이 달라 처리 누락과 중복 작업이 반복되고 있음.")
    yield from num("1)", "구두, 메신저, 전자문서가 섞여 접수되어 진행 상황 확인이 어려움.")
    yield from num("2)", "담당자가 바뀌면 이전 처리 내역을 다시 확인하는 데 시간이 많이 소요됨.")
    yield from ga("나.", "접수부터 완료까지 한 곳에서 관리할 수 있는 공통 기준 마련이 필요함.", True)
    yield _gap(14)
    yield from head("2. 주요 논의 내용")
    yield from ga("가.", "요청 접수는 공용 양식을 기본으로 하고, 긴급 건은 유선 연락 후 사후 등록함.")
    yield from ga("나.", "항목별 담당자와 처리 기한은 다음 표와 같이 정함.")
    yield _gap(8)
    rows = [("구분", "내용", "담당", "기한")] + [(a, b, c, _md(_workday(now, d))) for a, b, c, d in DISCUSS]
    yield _table(ML, (92, 340, 80, TW - 512), rows, 31, aligns="clcc")
    yield _gap(18)
    yield from head("3. 향후 계획")
    yield from ga("가.", f"개선 서식 초안 작성 및 부서 의견 수렴: {_md(_workday(now, 7))}까지")
    yield from ga("나.", f"시범 운영: {_md(_workday(now, 12))}부터 4주간 운영지원팀 우선 적용")
    yield from num("1)", "시범 기간 중 접수 건수, 평균 처리 일수, 반려 사유를 기록함.")
    yield from num("2)", "불편 사항은 점검 회의에서 모아 서식과 절차에 반영함.")
    yield from ga("다.", "전 부서 확대 여부는 시범 운영 결과를 검토한 후 결정함.")
    yield _gap(26)
    yield from _para(q, "업무 요청 처리 양식(안) 1부.", ML, TW, mark="붙임  1.")
    yield from _para(q, "항목별 세부 추진 일정 1부.  끝.", ML + q.width("붙임  ", 14.7, "ko"), TW - 60, mark="2.")
    for n in range(1, 10000):
        yield None, None, 0
        topic = TOPICS[(n - 1) % len(TOPICS)]
        yield from _para(q, f"[붙임 {n}]  {topic} 검토 자료", ML, TW, 18, 34, bold=True)
        for k in range(3):
            yield _gap(14)
            yield from head(f"{k + 1}. {('현황', '개선 방향', '협조 사항')[k]}")
            for j, m in enumerate("가나"):
                yield from ga(m + ".", NOTES[(n + k * 2 + j) % len(NOTES)])
            yield _gap(8)
            rows = [("순번", "추진 항목", "담당", "완료 예정")]
            for i in range(3 + (n + k) % 2):
                a, b, c, d = DISCUSS[(n + k + i) % len(DISCUSS)]
                rows.append((str(i + 1), b, c, _md(_workday(now, d + 7 * k))))
            yield _table(ML, (60, 372, 80, TW - 512), rows, 29, aligns="clcc")


def _hwp_page(q, content, number):
    for cx, dx in ((ML, -18), (PAGE_W - ML, 18)):
        for cy, dy in ((MT - 4, -18), (PAGE_H - MB + 4, 18)):
            q.hline(min(cx, cx + dx), cy, 18, "#a8adb5")
            q.vline(cx, min(cy, cy + dy), 18, "#a8adb5")
    for y, fn in content:
        fn(q, MT + y)
    q.text(0, PAGE_H - 62, f"- {number} -", 13, INK, "ko", w=PAGE_W, align="c")


# 리본 그림: (p, 가운데 x, 위 y), 28×28 칸
def _i_cut(p, c, y):
    for d in (-1, 1):
        p.path([(c - 6 * d, y + 2), (c + 4 * d, y + 18)], "#59606b", 1.6)
        p.circle(c + 6 * d, y + 22, 4, line=BLUE, lw=1.7)


def _i_copy(p, c, y):
    p.box(c - 11, y + 2, 15, 19, "#ffffff", "#59606b", r=1)
    p.box(c - 4, y + 7, 15, 19, "#e8f0fb", BLUE, r=1)
    for k in range(3):
        p.hline(c - 1, y + 12 + k * 4, 9, BLUE)


def _i_paste(p, c, y):
    p.box(c - 11, y + 3, 19, 23, "#f4d9a4", "#b97f23", r=2)
    p.box(c - 6, y + 1, 9, 5, "#59606b", r=1)
    p.box(c - 3, y + 10, 15, 17, "#ffffff", "#59606b", r=1)
    for k in range(3):
        p.hline(c, y + 15 + k * 4, 9, "#8a909a")


def _i_brush(p, c, y):
    p.path([(c + 10, y + 2), (c, y + 13)], "#59606b", 3.4)
    p.path([(c - 4, y + 11), (c + 4, y + 18), (c - 3, y + 26), (c - 12, y + 25), (c - 7, y + 20)], "#b97f23", 1.2, "#f6c55e", True)


def _i_marks(p, c, y):
    p.path([(c + 1, y + 24), (c + 1, y + 4), (c + 8, y + 4)], "#3f4651", 1.6)
    p.path([(c + 7, y + 4), (c + 7, y + 24)], "#3f4651", 1.6)
    p.circle(c - 2, y + 10, 6, "#3f4651")


def _i_replace(p, c, y):
    p.text(c - 12, y + 8, "가", 13, INK, "ko", True)
    p.text(c, y + 20, "나", 13, BLUE, "ko", True)
    p.path([(c - 8, y + 17), (c - 8, y + 22), (c - 4, y + 22)], BLUE, 1.4)


def _i_spell(p, c, y):
    p.text(c - 11, y + 10, "가", 17, INK, "ko")
    p.path([(c - 4, y + 21), (c, y + 25), (c + 11, y + 12)], "#2f9a57", 2.6)


def _i_char(p, c, y):
    p.text(c - 14, y + 13, "가", 22, INK, "ko", w=28, align="c")
    p.fill(c - 11, y + 25, 22, 3, "#d0453a")


def _i_shape(p, c, y):
    for k, w in enumerate((22, 16, 22, 16, 22)):
        p.fill(c - 11 + (22 - w), y + 3 + k * 5, w, 2, "#3f4651")
    p.path([(c - 11, y + 8), (c - 7, y + 12), (c - 11, y + 16)], None, fill=BLUE, close=True)


def _i_style(p, c, y):
    p.box(c - 12, y + 3, 24, 22, "#ffffff", "#7b828c", r=2)
    p.fill(c - 9, y + 7, 18, 4, BLUE)
    for k in range(3):
        p.hline(c - 9, y + 14 + k * 4, 18 - k * 3, "#7b828c")


def _i_margin(p, c, y):
    p.box(c - 10, y + 1, 20, 26, "#ffffff", "#59606b", r=1)
    for k in (-6, 6):
        p.vline(c + k, y + 2, 24, BLUE)
    for k in (6, 21):
        p.hline(c - 9, y + k, 18, BLUE)


def _i_master(p, c, y):
    p.box(c - 12, y + 2, 18, 22, "#dbe7f8", BLUE, r=1)
    p.box(c - 6, y + 6, 18, 22, "#ffffff", "#59606b", r=1)
    p.fill(c - 3, y + 9, 12, 3, BLUE)


def _i_table(p, c, y):
    p.box(c - 13, y + 3, 26, 22, "#ffffff", "#3f4651")
    p.fill(c - 12, y + 4, 24, 6, "#9dbbe6")
    for k in (10, 17):
        p.hline(c - 13, y + k, 26, "#3f4651")
    for k in (-4, 5):
        p.vline(c + k, y + 3, 22, "#3f4651")


def _i_chart(p, c, y):
    for k, (h, col) in enumerate(((11, BLUE), (19, "#f0a33a"), (15, "#2f9a57"))):
        p.fill(c - 10 + k * 8, y + 25 - h, 6, h, col)
    p.hline(c - 13, y + 25, 27, "#3f4651")


def _i_figure(p, c, y):
    p.box(c - 12, y + 3, 15, 15, "#9dbbe6", BLUE)
    p.circle(c + 4, y + 18, 8, "#f7cf86", "#b97f23")


def _i_picture(p, c, y):
    p.box(c - 13, y + 4, 26, 21, "#dff0ff", "#59606b", r=2)
    p.path([(c - 11, y + 23), (c - 3, y + 12), (c + 3, y + 19), (c + 6, y + 16), (c + 11, y + 23)], None, fill="#4a9d5f", close=True)
    p.circle(c + 6, y + 10, 2.6, "#f0a33a")


def _i_draw(p, c, y):
    p.circle(c - 1, y + 14, 12, "#f3e3c6", "#a8782f")
    for dx, dy, col in ((-7, -4, "#d0453a"), (1, -7, BLUE), (7, -1, "#2f9a57"), (-6, 5, "#f0a33a")):
        p.circle(c - 1 + dx, y + 14 + dy, 2.6, col)


def _i_textbox(p, c, y):
    p.box(c - 13, y + 4, 26, 21, "#ffffff", BLUE)
    p.text(c - 13, y + 14.5, "가", 14, INK, "ko", True, 26, "c")


def _i_link(p, c, y):
    p.circle(c - 1, y + 14, 12, "#dbe7f8", BLUE)
    p.box(c - 6, y + 2, 10, 24, None, BLUE, r=5)
    p.hline(c - 12, y + 14, 23, BLUE)


def _i_note(p, c, y):
    p.box(c - 10, y + 2, 20, 25, "#ffffff", "#59606b", r=1)
    for k in range(3):
        p.hline(c - 6, y + 7 + k * 4, 12, "#8a909a")
    p.hline(c - 6, y + 20, 7, "#d0453a")
    p.text(c - 6, y + 24, "1)", 8, "#d0453a", bold=True)


def _i_find(p, c, y):
    p.circle(c - 2, y + 11, 9, "#e8f0fb", "#3f4651", lw=1.8)
    p.path([(c + 5, y + 18), (c + 12, y + 26)], "#3f4651", 3)


RIBBON = ((("오려 두기", _i_cut), ("복사하기", _i_copy), ("붙이기", _i_paste), ("모양 복사", _i_brush)),
          (("조판 부호", _i_marks), ("글자 바꾸기", _i_replace), ("맞춤법", _i_spell)),
          (("글자 모양", _i_char), ("문단 모양", _i_shape), ("스타일", _i_style)),
          (("쪽 여백", _i_margin), ("바탕쪽", _i_master)),
          (("표", _i_table), ("차트", _i_chart), ("도형", _i_figure), ("그림", _i_picture), ("그리기마당", _i_draw), ("글상자", _i_textbox)),
          (("하이퍼링크", _i_link), ("각주", _i_note), ("찾기", _i_find)))


def _ribbon(p, y, W):
    x = 8
    for group in RIBBON:
        for label, draw in group:
            bw = max(50, p.width(label, 12, "ko") + 12)
            if x + bw > W - 6:
                return
            draw(p, x + bw / 2, y + 9)
            p.text(x, y + 53, label, 12, INK, "ko", w=bw, align="c")
            x += bw
        x += 8
        p.vline(x - 4, y + 8, 56, "#d4d8de")


def _format_row(p, y, W):
    cy = y + 17
    x = 8

    def combo(w, t):
        def draw():
            p.box(x, cy - 12, w, 24, "#ffffff", "#c3c8d0", r=2)
            p.text(x + 7, cy, t, 12.5, INK, "ko", w=w - 24)
            p.chevron(x + w - 10, cy, k=2.8)
        return w + 6, draw

    def letter(kind):
        def draw():
            p.text(x, cy, "가", 14.5, INK, "ko", kind == "b", 26, "c", kind == "i")
            if kind == "u":
                p.hline(x + 6, cy + 9, 14, INK)
            elif kind in ("#d0453a", "#f5d63d"):
                p.fill(x + 5, cy + 8, 16, 3, kind)
        return 28, draw

    def align(kind):
        def draw():
            if kind == "just":
                p.box(x, cy - 12, 26, 24, "#d5e3f7", "#8fb0e0", r=2)
            for i in range(4):
                w = 14 if kind == "just" or i % 2 == 0 else 9
                dx = {"left": 6, "center": 13 - w / 2, "right": 20 - w, "just": 6, "spread": 6}[kind]
                p.hline(x + dx, cy - 6 + i * 4, w, INK)
            if kind == "spread":
                p.vline(x + 4, cy - 8, 17, BLUE)
                p.vline(x + 21, cy - 8, 17, BLUE)
        return 27, draw

    def sep():
        return 9, lambda: p.vline(x + 1, cy - 10, 20, "#cdd1d8")

    def plain(t, w):
        return w, lambda: p.text(x + 2, cy, t, 12.5, INK)

    def spin():
        p.chevron(x + 6, cy - 4, k=2.5, way="up")
        p.chevron(x + 6, cy + 5, k=2.5)

    for item in (lambda: combo(112, "바탕글"), lambda: combo(78, "대표"), lambda: combo(134, "함초롬바탕"), lambda: combo(64, "10.0"),
                 lambda: plain("pt", 20), lambda: (14, spin), sep, lambda: letter("b"), lambda: letter("i"), lambda: letter("u"),
                 lambda: letter("#d0453a"), lambda: letter("#f5d63d"), sep, lambda: align("just"), lambda: align("left"),
                 lambda: align("center"), lambda: align("right"), lambda: align("spread"), sep, lambda: combo(78, "160 %")):
        w, draw = item()
        if x + w > W - 8:
            return
        draw()
        x += w


def _rulers(p, x0, y, W, bottom, origin, z):
    """가로·세로 눈금자. origin 은 첫 쪽의 (왼쪽, 위), 눈금 하나는 1 cm."""
    px0, py0 = origin
    mm = PAGE_W / 210 * z
    p.fill(0, y, W, 20, "#eef0f3")
    p.fill(0, y, x0, bottom - y, "#eef0f3")
    lo, hi = px0 + ML * z, px0 + (PAGE_W - ML) * z
    p.q.save()
    p.q.setClipRect(p.rect(x0, y, W - x0, 20))
    p.fill(px0, y + 4, PAGE_W * z, 12, "#cfd4dc")
    p.fill(lo, y + 4, hi - lo, 12, "#ffffff")
    for k in range(int(-ML * z / mm / 5), int((PAGE_W - ML) * z / mm / 5) + 1):
        x = lo + k * 5 * mm
        if k % 2:
            p.vline(x, y + 8, 4, "#8a909a")
        elif z > .45:
            p.text(x - 12, y + 10, str(abs(k) // 2), 9, "#3f4651", w=24, align="c")
    for x, up in ((lo, False), (lo, True), (hi, True)):
        pts = ((x - 4, y + 19), (x + 4, y + 19), (x, y + 14)) if up else ((x - 4, y + 1), (x + 4, y + 1), (x, y + 6))
        p.path(pts, None, fill="#4d5663", close=True)
    p.q.restore()
    p.q.save()
    p.q.setClipRect(p.rect(0, y + 20, x0, bottom - y - 20))
    top = py0 + MT * z
    p.fill(3, py0, 12, PAGE_H * z, "#cfd4dc")
    p.fill(3, top, 12, (PAGE_H - MT - MB) * z, "#ffffff")
    for k in range(int(-MT * z / mm / 5), int((bottom - top) / mm / 5) + 1):
        t = top + k * 5 * mm
        if k % 2:
            p.hline(7, t, 4, "#8a909a")
        elif z > .45 and k * 5 < 297 - 50:
            p.text(0, t, str(abs(k) // 2), 9, "#3f4651", w=18, align="c")
    p.q.restore()
    p.hline(0, y + 19, W, "#c3c8d0")
    p.vline(x0 - 1, y + 20, bottom - y - 20, "#c3c8d0")


def _hwp_status(p, y, W, pages, zoom):
    p.fill(0, y, W, 26, "#eef0f3")
    p.hline(0, y, W, "#c3c8d0")
    cy = y + 13
    right = W - 8
    if W >= 520:
        p.text(W - 52, cy, f"{zoom}%", 12, INK, w=44, align="r")
        x = W - 62
        if W >= 900:
            p.text(x - 12, cy, "+", 14, INK)
            p.hline(x - 116, cy, 98, "#8a909a")
            p.fill(x - 68, cy - 6, 4, 12, "#4d5663")
            p.hline(x - 130, cy, 9, INK)
            x -= 150
            for k, code in enumerate((0xE7C3, 0xE8A0, 0xE740)):
                p.glyph(code, x - 48 + k * 24, cy, 13, "#3f4651")
            x -= 66
        right = x - 8
    x = 12
    for t in (f"1/{pages}쪽", "1단", "12줄", "8칸", "1,024글자", "문자 입력", "1/1 구역", "삽입", "변경 내용 [기록 중지]"):
        w = p.width(t, 12, "ko")
        if x + w > right:
            break
        p.text(x, cy, t, 12, INK, "ko")
        x += w + 28
        if x - 12 < right:
            p.vline(x - 14, y + 6, 14, "#c3c8d0")


def hwp(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#b4b9c1")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 32, "#dde6f3")
        right = W - caption_buttons(v, 32, INK)
        if right > 34:
            p.icon("hwp", 10, 8, 16)
            p.text(34, 16, f"{v.name} - 한글", 12, INK, "ko", w=right - 42)
        y = 32
    if H - y >= 90:
        p.fill(0, y, W, 28, "#f8f9fb")
        x = 8
        for i, t in enumerate(MENUS):
            w = p.width(t, 13, "ko") + 22
            if x + w > W:
                break
            if i == 0:
                p.box(x, y + 3, w, 22, BLUE, r=3)
            p.text(x, y + 14, t, 13, "#ffffff" if i == 0 else INK, "ko", w=w, align="c")
            x += w + 2
        y += 28
    if H - y >= 300:
        p.fill(0, y, W, 70, "#f8f9fb")
        p.hline(0, y, W, "#d4d8de")
        _ribbon(p, y, W)
        y += 70
    if H - y >= 190:
        p.fill(0, y, W, 34, "#f8f9fb")
        p.hline(0, y, W, "#d4d8de")
        _format_row(p, y, W)
        y += 34
    p.hline(0, y - 1, W, "#c3c8d0")
    bottom = H - 26 if H - y >= 90 else H
    rulers = W >= 300 and bottom - y >= 100
    left, sb = (18 if rulers else 0), (16 if W >= 200 else 0)
    top = y + (20 if rulers else 0)
    room = W - left - sb
    z = 1.0 if room >= PAGE_W + 32 else max(.05, (room - 20) / PAGE_W)
    cols = max(1, int((room - 24) // (PAGE_W * z + 20)))
    pw, ph = PAGE_W * z, PAGE_H * z
    x0 = left + (room - cols * pw - (cols - 1) * 20) / 2
    rows = max(1, int((bottom - top - 12) // (ph + 14)) + 1)
    count = cols * rows
    if z >= .15 and bottom - top >= 24:
        q = Pen(p.q, p.s * z)
        pages = _flow(_hwp_blocks(q, v), PAGE_H - MT - MB, count)
        area = (left, top, room, bottom - top)
        for i, content in enumerate(pages[:count]):
            px, py = x0 + (i % cols) * (pw + 20), top + 12 + (i // cols) * (ph + 14)
            if py < bottom:
                _sheet(p, px, py, z, area, lambda q: _hwp_page(q, content, i + 1))
    if rulers:
        _rulers(p, left, y, W - sb, bottom, (x0, top + 12), z)
    if sb:
        scrollbar(p, W - sb, y, bottom - y, max(.08, min(1, count / max(3, count + 1))), 0, "#eef0f3", "#9aa1ac", sb)
    if bottom < H:
        _hwp_status(p, bottom, W, max(3, count), round(z * 100))


def _hwp_icon(p):
    p.box(2, 2, 28, 28, "#2a64bd", r=6)
    w = "#ffffff"
    p.path([(8.5, 7), (13.5, 7)], w, 2.2)
    p.path([(6, 11.5), (16, 11.5)], w, 2.2)
    p.circle(11, 17, 3.3, line=w, lw=2.2)
    p.path([(21.5, 6), (21.5, 20)], w, 2.6)
    p.path([(22, 13), (26, 13)], w, 2.2)
    p.path([(9, 22), (9, 26), (24, 26)], w, 2.4)


# ───────────────────────── PDF ─────────────────────────

PL, PT, PB = 86, 104, 96
PW_ = PAGE_W - PL * 2
RED, ACCENT = "#c8372d", "#1463d8"

CHAPTERS = ("업무 처리 절차", "문서의 작성과 관리", "협조 및 회의 운영", "점검과 개선", "자산과 물품 관리", "교육 및 인수인계")
ARTICLES = (
    ("접수", ("모든 업무 요청은 정해진 서식에 따라 접수하며, 접수 담당자는 접수 즉시 처리 대장에 기록하여야 한다.",
            "접수 담당자는 기재 사항이 누락된 경우 요청 부서에 보완을 요구할 수 있다.",
            "긴급한 사안은 구두로 먼저 접수할 수 있으며, 이 경우 다음 근무일까지 서면으로 보완한다.")),
    ("검토", ("담당 부서는 접수한 날부터 3일 이내에 처리 가능 여부와 일정을 검토하여야 한다.",
            "검토 결과 다른 부서의 협조가 필요한 때에는 지체 없이 협의를 요청한다.")),
    ("협의", ("협의를 요청받은 부서는 정해진 기한까지 의견을 회신하여야 한다.",
            "기한 내에 회신이 어려운 경우에는 그 사유와 회신 예정일을 미리 알려야 한다.",
            "부서 간 의견이 다를 때에는 주관 부서장이 조정 회의를 열 수 있다.")),
    ("결재", ("처리 방안은 위임전결 기준에 따라 결재를 받아 확정한다.",
            "결재권자가 부재 중인 때에는 직무 대행자가 결재하고 사후에 보고한다.")),
    ("시행", ("담당자는 확정된 내용을 지체 없이 시행하고 그 결과를 요청 부서에 알려야 한다.",
            "시행 과정에서 변경 사항이 생기면 처리 대장에 사유와 내용을 덧붙여 기록한다.")),
    ("기록 관리", ("처리에 관한 서류와 전자 파일은 업무별 분류 번호를 붙여 보관한다.",
               "보존 기간이 지난 기록은 목록을 작성한 뒤 부서장의 확인을 받아 정리한다.")),
    ("점검", ("주관 부서는 분기마다 처리 현황을 점검하고 미처리 건의 사유를 확인한다.",
            "점검 결과 개선이 필요한 사항은 해당 부서에 통보하여 조치하게 한다.")))
FLOW = ("접수", "검토", "협의", "결재", "시행")


def _figure(q, y):
    w, gap = 98, (PW_ - 98 * 5) / 4
    for i, t in enumerate(FLOW):
        x = PL + i * (w + gap)
        q.box(x, y + 12, w, 46, "#e9f0fb", "#3a5f9e", r=6, lw=1.4)
        q.text(x, y + 35, t, 15, INK, "ko", True, w, "c")
        q.text(x, y + 76, ("담당자", "담당 부서", "관련 부서", "부서장", "담당자")[i], 12, SUB, "ko", w=w, align="c")
        if i < 4:
            a, b = x + w + 4, x + w + gap - 4
            q.path([(a, y + 35), (b - 4, y + 35)], "#444444", 1.6)
            q.path([(b - 7, y + 30), (b, y + 35), (b - 7, y + 40)], None, fill="#444444", close=True)
    a, b = PL + w / 2, PL + w + gap + w / 2
    q.path([(b, y + 86), (b, y + 102), (a, y + 102), (a, y + 92)], "#8a5a2b", 1.3)
    q.path([(a - 4, y + 93), (a, y + 86), (a + 4, y + 93)], None, fill="#8a5a2b", close=True)
    q.text(b + 10, y + 102, "보완 요청 시 반려", 12, "#8a5a2b", "ko")
    q.text(PL, y + 128, "[그림 3-1] 업무 처리 흐름도", 13, INK, "ko", True, PW_, "c")


def _pdf_blocks(q):
    yield 40, None, 0
    no, ch = 7, 3
    while True:
        def chapter(q, y, t=f"제{ch}장 {CHAPTERS[(ch - 3) % len(CHAPTERS)]}"):
            q.text(PL, y + 22, t, 22, INK, "ko", True, PW_, "c")
        yield 62, chapter, 120
        for k, (title, items) in enumerate(ARTICLES):
            yield from _para(q, f"제{no}조({title})", PL, PW_, 15.5, 30, bold=True, keep=56)
            for i, t in enumerate(items):
                yield from _para(q, t, PL + 6, PW_ - 6, 14, 25, "①②③④"[i])
            yield _gap(16)
            if k == 1 and ch == 3:
                yield 146, _figure, 0
                yield _gap(18)
            if k == 3:
                rows = (("구분", "처리 기한", "전결권자", "비고"), ("일반 요청", "5일 이내", "팀장", "처리 대장 기록"),
                        ("협조 요청", "7일 이내", "부서장", "관련 부서 합의"), ("긴급 요청", "당일", "팀장", "사후 서면 보완"),
                        ("반복 업무", "3일 이내", "담당자", "월 1회 보고"))
                yield 30, lambda q, y, c=ch: q.text(PL, y + 14, f"[표 {c}-1] 요청 유형별 처리 기준", 13, INK, "ko", True, PW_, "c"), 150
                yield _table(PL, (130, 120, 110, PW_ - 360), rows, 30)
                yield _gap(20)
            no += 1
        ch += 1
        yield _gap(20)


def _pdf_page(q, content, number):
    q.text(PL, 62, "업무 처리 지침", 12, SUB, "ko", w=PW_, align="r")
    q.hline(PL, 76, PW_, "#8a909a")
    for y, fn in content:
        fn(q, PT + y)
    q.hline(PL, PAGE_H - 82, PW_, "#c3c8d0")
    q.text(0, PAGE_H - 60, f"- {number} -", 13, INK, "ko", w=PAGE_W, align="c")


def _thumb(p, x, y, w, h, n):
    """페이지 축소판: 글줄은 회색 막대로."""
    p.fill(x, y, w, h, "#ffffff")
    k = w / 100

    def bar(a, b, c, t=2.2, col="#a7acb4"):
        p.fill(x + a * k, y + b * k, c * k, max(.8, t * k), col)

    if n == 1:
        p.box(x + 14 * k, y + 32 * k, 72 * k, 20 * k, line="#555b66")
        bar(24, 40, 52, 4.5, "#3f4651")
        bar(34, 108, 32, 3)
        return
    bar(58, 9, 31)
    if n > 2:
        bar(30, 19, 40, 4.5, "#3f4651")
    for i in range(17):
        b = 30 + i * 6.1
        if n == 2:
            bar(12 + (i % 4 > 0) * 6, b, 46 - (i % 4 > 0) * 8 + i * 7 % 13)
            bar(82, b, 6)
        elif n % 3 == 0 and 6 <= i <= 8:
            if i == 6:
                for j in range(5):
                    p.box(x + (12 + j * 16) * k, y + b * k, 11 * k, 9 * k, "#dbe6f8", "#5a7cb5")
        elif n % 4 == 0 and 9 <= i <= 13:
            bar(12, b, 76, 1, "#555b66")
            for j in range(4):
                bar(12 + j * 25, b, 1, 6, "#555b66")
        elif i % 5 == 0:
            bar(12, b, 28, 3, "#3f4651")
        else:
            bar(16, b, 72 - (i * 17 + n * 7) % 23 * (i % 5 == 4))


def _tool(p, kind, cx, cy, c="#33373d"):
    if kind == "open":
        p.path([(cx - 9, cy + 7), (cx - 9, cy - 7), (cx - 3, cy - 7), (cx - 1, cy - 4), (cx + 8, cy - 4), (cx + 8, cy + 7)], c, 1.4,
               close=True)
        p.hline(cx - 9, cy - 1, 17, c)
    elif kind == "hand":
        p.path([(cx - 4, cy + 9), (cx - 9, cy + 1), (cx - 7, cy - 1), (cx - 4, cy + 2), (cx - 4, cy - 6), (cx - 1, cy - 6),
                (cx - 1, cy - 9), (cx + 2, cy - 9), (cx + 2, cy - 7), (cx + 5, cy - 7), (cx + 5, cy - 4), (cx + 8, cy - 4),
                (cx + 8, cy + 3), (cx + 5, cy + 9)], c, 1.3, close=True)
        for dx, top in ((-1, -6), (2, -7), (5, -4)):
            p.path([(cx + dx, cy + top), (cx + dx, cy)], c, 1.1)
    elif kind == "select":
        p.path([(cx - 5, cy - 9), (cx - 5, cy + 7), (cx - 1, cy + 3), (cx + 2, cy + 9), (cx + 5, cy + 8), (cx + 2, cy + 2),
                (cx + 7, cy + 2)], c, 1.3, close=True)
    elif kind == "mark":
        p.path([(cx - 5, cy + 3), (cx + 4, cy - 9), (cx + 9, cy - 5), (cx, cy + 7), (cx - 6, cy + 8)], c, 1.3, close=True)
        p.fill(cx - 9, cy + 9, 18, 3, "#f4d21f")
    elif kind == "comment":
        p.path([(cx - 9, cy - 7), (cx + 9, cy - 7), (cx + 9, cy + 5), (cx - 1, cy + 5), (cx - 6, cy + 10), (cx - 6, cy + 5),
                (cx - 9, cy + 5)], c, 1.4, close=True)
    else:
        p.glyph(kind, cx, cy, 16, c)


def _pdf_toolbar(p, y, W, zoom):
    p.fill(0, y, W, 44, "#ffffff")
    p.hline(0, y + 43, W, "#d5d8dd")
    cy = y + 22
    right = W - 8
    if W >= 640:
        for label, code, fill, fg in (("공유", 0xE72D, ACCENT, "#ffffff"), ("서명", 0xE70F, "#ffffff", INK)):
            bw = p.width(label, 12.5, "ko") + 46
            right -= bw
            p.box(right, cy - 14, bw, 28, fill, None if fill == ACCENT else "#9aa1ac", r=14)
            p.glyph(code, right + 19, cy, 13, fg)
            p.text(right + 32, cy, label, 12.5, fg, "ko", True)
            right -= 8
    x = 8
    for kind in ("open", 0xE74E, 0xE749, 0xE721):
        if x + 34 > right:
            return
        _tool(p, kind, x + 17, cy)
        x += 34

    def line():
        p.vline(x + 7, cy - 11, 22, "#cfd3d9")

    if x + 170 > right:
        return
    line()
    x += 20
    _tool(p, 0xE70E, x + 10, cy)
    _tool(p, 0xE70D, x + 36, cy)
    p.box(x + 56, cy - 13, 40, 26, "#ffffff", "#9aa1ac", r=3)
    p.text(x + 56, cy, "3", 13, INK, w=40, align="c")
    p.text(x + 104, cy, "/ 28", 13, INK)
    x += 140
    if x + 150 > right:
        return
    line()
    x += 20
    p.circle(x + 11, cy, 9, line="#33373d", lw=1.3)
    p.hline(x + 6, cy, 10, "#33373d")
    p.text(x + 26, cy, f"{zoom}%", 13, INK, w=44, align="c")
    p.chevron(x + 76, cy, k=2.8)
    p.circle(x + 99, cy, 9, line="#33373d", lw=1.3)
    p.hline(x + 94, cy, 10, "#33373d")
    p.vline(x + 99, cy - 5, 10, "#33373d")
    x += 118
    if x + 160 > right:
        return
    line()
    x += 20
    for i, kind in enumerate(("select", "hand", "mark", "comment")):
        if x + 36 > right:
            return
        if i == 0:
            p.box(x + 2, cy - 15, 32, 30, "#dfeafc", r=5)
        _tool(p, kind, x + 18, cy)
        x += 40


def pdf(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#d9dbe0")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 38, "#e4e6ea")
        right = W - caption_buttons(v, 38, INK)
        x = 8
        if right - x >= 30:
            p.icon("pdf", x + 4, 10, 18)
            x += 32
        if W >= 620:
            for t in ("홈", "도구"):
                p.text(x, 19, t, 13, INK, "ko", w=52, align="c")
                x += 52
        tw = min(280, right - x - 40)
        if tw >= 50:
            p.box(x, 6, tw, 38, "#ffffff", r=7)
            p.text(x + 12, 22, v.name, 12.5, INK, "ko", w=tw - (40 if tw >= 100 else 18))
            if tw >= 100:
                p.glyph(0xE8BB, x + tw - 18, 22, 9, INK)
            if x + tw + 36 < right:
                p.glyph(0xE710, x + tw + 20, 21, 11, INK)
        y = 38
    side = 172 if W >= 640 else 0
    tools = 46 if W >= 520 else 0
    sb = 16 if W >= 200 else 0
    bar = H - y >= 140
    body = y + 44 if bar else y
    room = W - side - tools - sb
    if room >= PAGE_W * 2 + 48:
        z = 1.0
    else:
        z = 1.1 if room >= PAGE_W * 1.1 + 36 else max(.05, (room - 24) / PAGE_W)
    zoom = round(z * 100)
    if bar:
        _pdf_toolbar(p, y, W, zoom)
    cols = max(1, int((room - 16) // (PAGE_W * z + 16)))
    pw, ph = PAGE_W * z, PAGE_H * z
    x0 = side + (room - cols * pw - (cols - 1) * 16) / 2
    rows = max(1, int((H - body - 12) // (ph + 14)) + 1)
    count = min(cols * rows, 26)
    if z >= .15 and H - body >= 24:
        q = Pen(p.q, p.s * z)
        pages = _flow(_pdf_blocks(q), PAGE_H - PT - PB, count)
        area = (side, body, room, H - body)
        for i, content in enumerate(pages[:count]):
            px, py = x0 + (i % cols) * (pw + 16), body + 12 + (i // cols) * (ph + 14)
            if py < H:
                _sheet(p, px, py, z, area, lambda q: _pdf_page(q, content, i + 3))
    if sb:
        scrollbar(p, W - tools - sb, body, H - body, max(.06, min(.5, count / 28)), .07, "#eceef1", "#9aa1ac", sb)
    if side and H - body >= 60:
        _pdf_thumbs(p, body, side, H)
    if tools and H > body:
        tx = W - tools
        p.fill(tx, body, tools, H - body, "#ffffff")
        p.vline(tx, body, H - body, "#d5d8dd")
        cy = body + 28
        for kind, c in (("comment", "#b8860b"), ("mark", "#33373d"), (0xE70F, "#2f7d4a"), (0xE8A5, RED), (0xE8C8, ACCENT),
                        (0xE7AD, "#6d4fb3"), (0xE72E, "#33373d"), (0xE712, "#33373d")):
            if cy + 18 > H:
                break
            _tool(p, kind, tx + tools / 2, cy, c)
            cy += 44


def _pdf_thumbs(p, top, side, H):
    p.fill(0, top, side, H - top, "#f4f5f7")
    p.vline(side - 1, top, H - top, "#cfd3d9")
    p.text(14, top + 18, "페이지", 13, INK, "ko", True)
    p.glyph(0xE8BB, side - 20, top + 18, 9, SUB)
    p.hline(0, top + 36, side - 1, "#dde0e5")
    tw, th = 104, 147
    x = (side - tw) / 2
    y = top + 48
    first = 1 if H - y >= (th + 30) * 3 - 30 else 3
    p.q.save()
    p.q.setClipRect(p.rect(0, top + 37, side - 1, H - top - 37))
    for n in range(first, 29):
        if y >= H:
            break
        if n == 3:
            p.box(x - 8, y - 8, tw + 16, th + 34, "#d7e5fb", r=4)
            p.box(x - 3, y - 3, tw + 6, th + 6, ACCENT, r=1)
        else:
            p.box(x - 1, y - 1, tw + 2, th + 2, "#c4c8cf")
        _thumb(p, x, y, tw, th, n)
        p.text(x, y + th + 15, str(n), 12, ACCENT if n == 3 else SUB, bold=n == 3, w=tw, align="c")
        y += th + 38
    p.q.restore()


def _pdf_icon(p):
    p.path([(6, 2), (20, 2), (27, 9), (27, 30), (6, 30)], None, fill="#d23b30", close=True)
    p.path([(20, 2), (20, 9), (27, 9)], None, fill="#f5a9a3", close=True)
    for i, w in enumerate((13, 13, 9)):
        p.fill(10, 14 + i * 5, w, 2.5, "#ffffff")


ICONS["hwp"] = _hwp_icon
ICONS["pdf"] = _pdf_icon
DRAW = {"hwp": hwp, "pdf": pdf}
