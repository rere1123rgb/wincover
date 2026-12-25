# -*- coding: utf-8 -*-
"""전자결재(그룹웨어), ERP(구매 발주), 파일 탐색기."""
import datetime

from .base import ICONS, caption_buttons, done_day, holiday, scrollbar, wrap
from .browser import frame

WEEK = "월화수목금토일"


def _today(now):
    return datetime.date(now.tm_year, now.tm_mon, now.tm_mday)


def _before(day, n):
    """day 에서 평일로 n 일 앞."""
    while n > 0:
        day -= datetime.timedelta(days=1)
        if day.weekday() < 5 and not holiday(day):
            n -= 1
    return day


def _filed(now):
    """열어 둔 결재 문서의 날짜: 처리 이력(13:10 까지)이 다 지난 날."""
    return done_day(now, "approval")


def _ordered(now):
    """가장 새 발주의 날짜: 최종 수정(15:42 까지)이 다 지난 날."""
    return done_day(now, "erp")


def _clip(p, x, y, w, h):
    p.q.save()
    p.q.setClipRect(p.rect(x, y, max(0, w), max(0, h)))


def _fit(cols, room, grow=()):
    """cols = [(이름, 너비, …)]. room 에 들어가는 앞의 열만 남기고, 남는 폭은 grow 이름의 열(없으면 모든 열)에 나눈다."""
    out, used = [], 0
    for c in cols:
        if used + c[1] > room and out:
            break
        out.append(list(c))
        used += c[1]
    extra = room - used
    if out:
        wide = [c for c in out if c[0] in grow] or out
        total = sum(c[1] for c in wide)
        for c in wide:
            c[1] += extra * c[1] / total
    return out


# ───────────────────────── 전자결재 ─────────────────────────

GW_BLUE, GW_INK, GW_SUB, GW_LINE, GW_HEAD = "#2563b8", "#222831", "#6b7280", "#dde1e7", "#f4f6f9"
GW_MENUS = ("메일", "전자결재", "게시판", "일정", "근태", "자원 예약", "주소록")
GW_SIDE = (("결재함", (("결재할 문서", 5), ("결재 진행 문서", 0), ("완료 문서", 0), ("반려 문서", 0), ("참조 문서", 12),
                    ("임시 저장", 2))),
           ("문서함", (("부서 문서함", 0), ("수신 문서함", 3), ("발신 문서함", 0), ("공람 문서함", 0))),
           ("설정", (("결재선 관리", 0), ("부재 설정", 0), ("서식함", 0))))
SUPPLY = (("복사용지 A4", "80g 2500매", 12, 24500, ""), ("토너 카트리지", "흑백 표준", 4, 68000, "2층 복합기"),
          ("무선 마우스", "저소음", 6, 18900, "신규 입사"), ("모니터 받침대", "2단", 5, 31000, ""),
          ("결재판", "A4 인조가죽", 10, 4200, ""), ("클리어 파일", "20매입", 30, 3500, ""),
          ("볼펜 흑색", "12자루", 20, 6000, ""), ("접착 메모지", "76×76", 25, 5400, ""),
          ("문서 보관 상자", "대", 15, 6700, "보존 문서"), ("라벨 용지", "24칸 100매", 3, 12800, ""),
          ("멀티탭", "6구 3m", 4, 16500, "회의실"), ("랜 케이블", "CAT6 3m", 10, 4100, ""),
          ("화이트보드", "900×600", 1, 42000, "3층"), ("보드 마커", "흑·적·청", 12, 3900, ""),
          ("업무 수첩", "A5 무지", 40, 5500, ""), ("손 세정제", "500ml", 18, 4600, ""),
          ("종이컵", "1000개", 3, 17800, ""), ("생수", "500ml 40병", 5, 13200, "접견실"),
          ("커피 믹스", "180개입", 3, 26900, ""), ("서류 봉투", "100매", 4, 8900, ""),
          ("제본 표지", "100매", 2, 11200, ""), ("코팅 필름", "A4 100매", 2, 13900, ""),
          ("건전지 AA", "20개입", 3, 9100, ""), ("스테이플러", "33호", 6, 7300, ""))
DOC_TITLES = ("출장비 정산 신청", "연차 휴가 신청", "교육 참가 신청", "비품 수리 요청", "회의실 장비 교체 품의",
              "외근 교통비 청구", "소프트웨어 사용 연장 품의", "사무실 자리 배치 변경", "정기 점검 결과 보고",
              "업무 협조 요청", "초과 근무 신청", "도서 구입 신청", "월간 업무 실적 보고", "우편 발송비 청구")
PEOPLE = (("이서연", "경영지원팀"), ("박지훈", "영업1팀"), ("최유진", "총무팀"), ("정하늘", "기획팀"), ("강도윤", "생산관리팀"),
          ("윤지아", "품질관리팀"), ("임서준", "영업2팀"), ("한예린", "인사팀"), ("오민재", "자재팀"), ("서다은", "회계팀"))
APPROVERS = (("담당", "김민수", "대리", True), ("팀장", "이서연", "팀장", True), ("부서장", "박지훈", "부장", True),
             ("대표", "정하늘", "대표", False))


def _words(n):
    """금액을 한글로."""
    digits, out, g = "영일이삼사오육칠팔구", "", 0
    while n:
        n, part = divmod(n, 10000)
        if part:
            s = "".join(digits[int(c)] + u for c, u in zip(f"{part:04d}", ("천", "백", "십", "")) if c != "0")
            out = s + ("", "만", "억", "조")[g] + out
        g += 1
    return out


def _stamp(p, cx, cy, name):
    p.circle(cx, cy, 17, line="#d0342c", lw=1.6)
    p.text(cx - 16, cy - 6, name[0], 11, "#d0342c", "ko", True, 32, "c")
    p.text(cx - 16, cy + 7, "승인", 9, "#d0342c", "ko", False, 32, "c")


def _gw_top(v, x0, y0, W):
    p = v.p
    p.fill(x0, y0, W, 48, "#ffffff")
    p.hline(x0, y0 + 47, W, GW_LINE)
    cy = y0 + 24
    p.box(x0 + 16, y0 + 13, 22, 22, GW_BLUE, r=5)
    for dx, dy in ((0, 0), (8, 0), (0, 8), (8, 8)):
        p.fill(x0 + 20 + dx, y0 + 17 + dy, 6, 6, "#ffffff")
    p.text(x0 + 46, cy, "그룹웨어", 16, GW_INK, bold=True, w=W - 56)
    right = x0 + W - 16
    if W >= 640:
        p.circle(right - 82, cy, 13, "#d8e3f5")
        p.text(right - 95, cy, "정", 12, GW_BLUE, "ko", True, 26, "c")
        p.text(right - 62, cy, "정하늘", 12.5, GW_INK)
        right -= 108
        p.glyph(0xEA8F, right - 8, cy, 16, GW_SUB)
        p.circle(right - 1, cy - 8, 4, "#e5484d")
        right -= 34
    if W >= 1200:
        p.box(right - 220, y0 + 10, 220, 28, GW_HEAD, GW_LINE, r=14)
        p.glyph(0xE721, right - 203, cy, 12, GW_SUB)
        p.text(right - 188, cy, "문서, 사람 검색", 12, GW_SUB, w=180)
        right -= 240
    x = x0 + 150
    for t in GW_MENUS:
        on = t == "전자결재"
        tw = p.width(t, 13.5, bold=on) + 26
        if x + tw > right:
            break
        p.text(x + 13, cy, t, 13.5, GW_BLUE if on else GW_INK, bold=on)
        if on:
            p.fill(x + 10, y0 + 45, tw - 20, 3, GW_BLUE)
        x += tw


def _gw_side(v, x0, y0, w, y1):
    p = v.p
    p.fill(x0, y0, w, y1 - y0, "#fbfcfd")
    p.vline(x0 + w - 1, y0, y1 - y0, GW_LINE)
    _clip(p, x0, y0, w - 1, y1 - y0)
    p.box(x0 + 14, y0 + 14, w - 28, 36, GW_BLUE, r=6)
    p.text(x0 + 14, y0 + 32, "기안하기", 13.5, "#ffffff", bold=True, w=w - 28, align="c")
    y = y0 + 66
    for head, items in GW_SIDE:
        if y + 26 > y1:
            break
        p.text(x0 + 16, y + 13, head, 11.5, GW_SUB, bold=True)
        y += 28
        for t, n in items:
            if y + 30 > y1:
                break
            on = t == "결재할 문서"
            if on:
                p.fill(x0 + 8, y, w - 16, 30, "#e6eefb")
            p.glyph(0xE8A5, x0 + 24, y + 15, 12, GW_BLUE if on else GW_SUB)
            p.text(x0 + 38, y + 15, t, 13, GW_BLUE if on else GW_INK, bold=on, w=w - 80)
            if n:
                p.box(x0 + w - 40, y + 7, 24, 16, "#e5484d" if on else "#eceff3", r=8)
                p.text(x0 + w - 40, y + 15, str(n), 10.5, "#ffffff" if on else GW_SUB, w=24, align="c")
            y += 31
        p.hline(x0 + 14, y + 6, w - 28, GW_LINE)
        y += 14
    p.q.restore()


def _gw_list(v, x0, y0, w, y1):
    """결재할 문서·최근 문서 목록(넓은 창)."""
    p = v.p
    today = _filed(v.now)
    p.fill(x0, y0, w, y1 - y0, "#ffffff")
    p.vline(x0 + w - 1, y0, y1 - y0, GW_LINE)
    _clip(p, x0, y0, w - 1, y1 - y0)
    p.text(x0 + 16, y0 + 24, "결재 문서 목록", 14, GW_INK, bold=True, w=w - 32)
    cols = [("제목", 220), ("기안자", 80), ("기안일", 92), ("상태", 64), ("부서", 110), ("문서 번호", 160), ("보존 연한", 80),
            ("첨부", 50)]
    cols = _fit(cols, w - 24)
    y = y0 + 48
    p.fill(x0, y, w, 30, GW_HEAD)
    p.hline(x0, y, w, GW_LINE)
    x = x0 + 12
    for name, cw in cols:
        p.text(x + 4, y + 15, name, 12, GW_SUB, bold=True, w=cw - 8, align="l" if name == "제목" else "c")
        x += cw
    y += 30
    p.hline(x0, y, w, GW_LINE)
    i = 0
    while y < y1:
        if i == 0:
            title, who, dep, state = "지출 결의서 - 사무용품 구매", "김민수", "총무팀", "대기"
        else:
            title = DOC_TITLES[(i * 5 + i // 14) % len(DOC_TITLES)]
            who, dep = PEOPLE[(i * 3 + i // 10) % len(PEOPLE)]
            state = "대기" if i < 5 else ("반려" if i % 17 == 9 else "진행" if i < 9 else "완료")
        day = _before(today, i // 3)
        if i == 0:
            p.fill(x0, y, w - 1, 34, "#e6eefb")
            p.fill(x0, y, 3, 34, GW_BLUE)
        vals = {"제목": title, "기안자": who, "기안일": f"{day.month:02d}-{day.day:02d}", "상태": state, "부서": dep,
                "문서 번호": f"{dep[:2]}-{day.year}-{147 - i:04d}" if i < 147 else f"{dep[:2]}-{day.year - 1}-{900 - i % 800:04d}",
                "보존 연한": ("5년", "3년", "1년")[i % 3], "첨부": str(i % 3 + 1) if i % 4 != 2 else "-"}
        x = x0 + 12
        for name, cw in cols:
            c = GW_INK if name in ("제목", "기안자") else GW_SUB
            if name == "상태":
                c = {"대기": "#d9730d", "진행": GW_BLUE, "완료": "#2e8b57", "반려": "#d0342c"}[state]
            p.text(x + 4, y + 17, vals[name], 12.5, c, bold=i == 0 and name == "제목", w=cw - 8,
                   align="l" if name == "제목" else "c")
            x += cw
        y += 34
        p.hline(x0, y, w, "#eceef2")
        i += 1
    p.q.restore()


def _gw_line(v, x0, y0, w, y1):
    """오른쪽 결재선(세로 흐름)."""
    p = v.p
    today = _filed(v.now)
    p.fill(x0, y0, w, y1 - y0, "#ffffff")
    p.vline(x0, y0, y1 - y0, GW_LINE)
    _clip(p, x0 + 1, y0, w - 1, y1 - y0)
    p.text(x0 + 20, y0 + 26, "결재선", 14, GW_INK, bold=True)
    p.text(x0 + 20, y0 + 26, "3 / 4 완료", 12, GW_SUB, w=w - 40, align="r")
    times = ("09:12", "10:05", "11:30", "")
    y = y0 + 68
    for i, (role, name, rank, done) in enumerate(APPROVERS):
        col = "#2e8b57" if done else "#d9730d"
        if i < len(APPROVERS) - 1:
            p.vline(x0 + 31, y + 10, 68, "#2e8b57" if done else GW_LINE, max(1, int(2 * p.s)))
        p.circle(x0 + 32, y, 11, col if done else "#ffffff", col, 2)
        if done:
            p.path([(x0 + 27, y), (x0 + 31, y + 4), (x0 + 37, y - 4)], "#ffffff", 1.8)
        else:
            p.circle(x0 + 32, y, 4, col)
        p.text(x0 + 54, y - 3, f"{name} {rank}", 13.5, GW_INK, bold=True, w=w - 130)
        p.text(x0 + 54, y + 18, "기안" if i == 0 else role + " 결재", 12, GW_SUB, w=w - 70)
        p.text(x0 + w - 72, y - 3, ("승인" if done else "대기") if i else "상신", 12.5, col, bold=True, w=52, align="r")
        if done:
            p.text(x0 + 54, y + 37, f"{today.month:02d}-{today.day:02d} {times[i]}", 11.5, GW_SUB, w=w - 70)
        y += 88
    p.hline(x0 + 20, y - 20, w - 40, GW_LINE)
    p.text(x0 + 20, y + 6, "참조", 13, GW_INK, bold=True)
    y += 34
    for name, dep in PEOPLE[1:4] + PEOPLE[8:10]:
        if y + 20 > y1:
            break
        p.circle(x0 + 32, y, 11, "#e8ecf2")
        p.text(x0 + 21, y, name[0], 11, GW_SUB, "ko", True, 22, "c")
        p.text(x0 + 52, y, f"{name}  {dep}", 12.5, GW_INK, w=w - 70)
        y += 32
    if y + 140 < y1:
        p.hline(x0 + 20, y, w - 40, GW_LINE)
        p.text(x0 + 20, y + 26, "관련 문서", 13, GW_INK, bold=True)
        y += 54
        k = 0
        while y + 12 < y1 and k < 24:
            day = _before(today, 3 + k * 4)
            p.glyph(0xE8A5, x0 + 28, y, 12, GW_SUB)
            year, month = divmod(today.year * 12 + today.month - 2 - k, 12)
            p.text(x0 + 42, y, f"{year}년 {month + 1}월 사무용품 구매", 12.5, GW_BLUE, w=w - 112)
            p.text(x0 + w - 70, y, f"{day.month:02d}-{day.day:02d}", 11.5, GW_SUB, w=50, align="r")
            y += 30
            k += 1
    p.q.restore()


def _table_row(p, x, y, cols, vals, h=30, fill=None, bold=False, c=GW_INK, aligns=None):
    """테두리 있는 표의 한 줄. cols = [(이름, 너비)]."""
    w = sum(cw for _n, cw in cols)
    if fill:
        p.fill(x, y, w, h, fill)
    cx = x
    for name, cw in cols:
        a = aligns.get(name, "l") if aligns else "c"
        p.text(cx + 7, y + h / 2, vals.get(name, ""), 12.5, c, "ko", bold, cw - 14, a)
        p.vline(cx, y, h, GW_LINE)
        cx += cw
    p.vline(x + w - .5, y, h, GW_LINE)
    p.hline(x, y, w, GW_LINE)
    p.hline(x, y + h, w, GW_LINE)


def _gw_sheet(v, x, y, w, y1):
    """흰 종이 위의 지출 결의서."""
    p = v.p
    today = _filed(v.now)
    p.box(x, y, w, y1 - y + 8, "#ffffff", GW_LINE, r=4)
    _clip(p, x + 1, y + 1, w - 2, y1 - y - 1)
    pad = 36 if w >= 700 else 14
    ix, iw = x + pad, w - 2 * pad
    # 제목과 결재란
    cell = 66 if iw >= 560 else min(66, (iw - 22) / 4)
    tw = 22 + cell * 4
    beside = iw >= 620
    if beside:
        p.text(ix, y + 76, "지출 결의서", 28, GW_INK, "ko", True, iw - tw - 24, "c")
        ty = y + 28
    else:
        p.text(ix, y + 36, "지출 결의서", 22, GW_INK, "ko", True, iw, "c")
        ty = y + 66
    if cell >= 40:
        tx = ix + iw - tw
        p.fill(tx, ty, 22, 96, GW_HEAD)
        p.box(tx, ty, tw, 96, line="#b9c0ca")
        for i, ch in enumerate("결재"):
            p.text(tx, ty + 34 + i * 28, ch, 12.5, GW_INK, "ko", w=22, align="c")
        for i, (role, name, _rank, done) in enumerate(APPROVERS):
            cx = tx + 22 + i * cell
            p.fill(cx, ty, cell, 22, GW_HEAD)
            p.vline(cx, ty, 96, "#b9c0ca")
            p.text(cx, ty + 11, role, 12, GW_INK, "ko", w=cell, align="c")
            if done:
                _stamp(p, cx + cell / 2, ty + 48, name)
                p.text(cx, ty + 85, f"{today.month:02d}/{today.day:02d}", 11, GW_SUB, w=cell, align="c")
        p.hline(tx + 22, ty + 22, tw - 22, "#b9c0ca")
        p.hline(tx + 22, ty + 74, tw - 22, "#b9c0ca")
        y = ty + 96 + 22
    else:
        y = ty + 10
    # 문서 정보
    info = (("문서 번호", f"총무-{today.year}-0147", "기안 부서", "경영지원본부 총무팀"),
            ("기안자", "김민수 대리", "기안일", f"{today.year}-{today.month:02d}-{today.day:02d} ({WEEK[today.weekday()]})"),
            ("보존 연한", "5년", "보안 등급", "일반"))
    pairs = [(a, b) for r in info for a, b in ((r[0], r[1]), (r[2], r[3]))]
    two = iw >= 520
    lab = 96 if iw >= 360 else 68
    rows = [pairs[i:i + 2] for i in range(0, 6, 2)] if two else [[q] for q in pairs]
    rows.append([("제목", f"{today.month}월 사무용품 및 소모품 구매 비용 지출의 건")])
    for r in rows:
        each = iw / len(r)
        for i, (a, b) in enumerate(r):
            cx = ix + i * each
            _table_row(p, cx, y, [("a", lab), ("b", each - lab)], {"a": a, "b": b}, aligns={"b": "l", "a": "l"})
            p.fill(cx + 1, y + 1, lab - 1, 29, GW_HEAD)
            p.text(cx + 8, y + 15, a, 12.5, GW_INK, "ko", True, lab - 12)
        y += 30
    y += 22
    if y > y1:
        p.q.restore()
        return
    text = (f"{today.month}월 부서 업무에 필요한 사무용품 및 소모품을 아래와 같이 구매하고자 하오니 검토 후 결재하여 주시기 "
            "바랍니다. 구매 품목은 각 팀의 신청 내역을 취합한 것이며, 납품 후 수량 확인을 거쳐 비용을 지급할 예정입니다.")
    for t in wrap(p, text, iw, 13.5, "ko"):
        p.text(ix, y + 11, t, 13.5, GW_INK, "ko")
        y += 23
    y += 12
    p.text(ix, y + 9, "1. 지출 내역", 13.5, GW_INK, "ko", True)
    p.text(ix, y + 9, "(단위: 원, 부가세 포함)", 12, GW_SUB, "ko", w=iw, align="r")
    y += 26
    names = ("품목", "규격", "수량", "단가", "금액", "비고")
    widths = {"품목": 160, "규격": 120, "수량": 62, "단가": 96, "금액": 110, "비고": 130}
    for drop in ("비고", "규격", "단가"):
        if sum(widths[n] for n in names) <= iw:
            break
        names = tuple(n for n in names if n != drop)
    total_w = sum(widths[n] for n in names)
    cols = [(n, widths[n] * iw / total_w) for n in names]
    aligns = {"수량": "r", "단가": "r", "금액": "r"}
    fit = int((y1 - y - 30 * 3 - 190) // 29)
    n = min(len(SUPPLY), max(8, fit))
    _table_row(p, ix, y, cols, dict(zip(names, names)), fill=GW_HEAD, bold=True)
    y += 30
    total = qtys = 0
    for item, spec, qty, price, memo in SUPPLY[:n]:
        total += qty * price
        qtys += qty
        _table_row(p, ix, y, cols, {"품목": item, "규격": spec, "수량": f"{qty:,}", "단가": f"{price:,}",
                                    "금액": f"{qty * price:,}", "비고": memo}, 29, aligns=aligns)
        y += 29
    _table_row(p, ix, y, cols, {"품목": "소계", "수량": f"{qtys:,}", "금액": f"{total:,}"}, fill="#fafbfc", bold=True,
               aligns=aligns)
    y += 30
    _table_row(p, ix, y, [("a", lab), ("b", iw - lab)],
               {"a": "합계 금액", "b": f"일금 {_words(total)}원정 (₩{total:,})"}, 34, GW_HEAD, True, aligns={"a": "l"})
    y += 56
    p.text(ix, y, "2. 첨부 파일 (3)", 13.5, GW_INK, "ko", True)
    y += 18
    files = ((f"견적서_{today.month}월_사무용품.pdf", "248KB"), ("부서별_신청_내역.xlsx", "36KB"), ("비교_견적표.xlsx", "22KB"))
    p.box(ix, y, iw, len(files) * 26 + 10, line=GW_LINE, r=4)
    for i, (name, size) in enumerate(files):
        cy = y + 18 + i * 26
        p.glyph(0xE723, ix + 18, cy, 12, GW_SUB)
        used = p.text(ix + 34, cy, name, 12.5, GW_BLUE, w=iw - 120)
        p.text(ix + 44 + used, cy, size, 11.5, GW_SUB, w=iw - 54 - used)
    y += len(files) * 26 + 36
    p.text(ix, y, "3. 결재 의견 (3)", 13.5, GW_INK, "ko", True)
    y += 20
    notes = (("김민수", "대리", "09:12", "각 팀 신청분을 취합하여 상신합니다. 견적서와 비교표를 첨부했습니다."),
             ("이서연", "팀장", "10:05", "신청 수량과 재고를 확인했습니다. 승인합니다."),
             ("박지훈", "부장", "11:30", "예산 범위 안에서 집행 가능합니다. 납품 일정만 챙겨 주세요."))
    for name, rank, at, note in notes:
        p.hline(ix, y, iw, "#eceef2")
        p.circle(ix + 18, y + 24, 13, "#e3e9f5")
        p.text(ix + 5, y + 24, name[0], 12, GW_BLUE, "ko", True, 26, "c")
        used = p.text(ix + 42, y + 16, f"{name} {rank}", 12.5, GW_INK, bold=True, w=iw - 42)
        p.text(ix + 52 + used, y + 16, f"{today.month:02d}-{today.day:02d} {at}", 11.5, GW_SUB, w=iw - 52 - used)
        p.text(ix + 42, y + 35, note, 12.5, GW_INK, w=iw - 42)
        y += 52
    if y + 90 < y1:
        y += 18
        p.text(ix, y, "4. 처리 이력", 13.5, GW_INK, "ko", True)
        y += 16
        cols = _fit([("일시", 140), ("처리자", 110), ("구분", 90), ("내용", 200)], iw, ("내용",))
        _table_row(p, ix, y, cols, {n: n for n, _w in cols}, 28, GW_HEAD, True)
        log = (("08:47", "김민수", "작성", "문서 작성"), ("09:03", "김민수", "첨부", "파일 3건 추가"),
               ("09:12", "김민수", "상신", "결재 요청"), ("09:58", "이서연", "열람", "문서 확인"),
               ("10:05", "이서연", "승인", "팀장 결재"), ("11:22", "박지훈", "열람", "문서 확인"),
               ("11:30", "박지훈", "승인", "부서장 결재"), ("13:10", "정하늘", "열람", "문서 확인"))
        for at, who, kind, what in log:
            y += 28
            if y + 28 > y1:
                break
            _table_row(p, ix, y, cols, {"일시": f"{today.month:02d}-{today.day:02d} {at}", "처리자": who, "구분": kind,
                                        "내용": what}, 28)
    p.q.restore()


def _gw_page(v, x0, y0, x1, y1):
    p, W = v.p, x1 - x0
    _clip(p, x0, y0, W, y1 - y0)
    p.fill(x0, y0, W, y1 - y0, "#eef1f5")
    y = y0
    if y1 - y0 >= 120:
        _gw_top(v, x0, y, W)
        y += 48
    left = 208 if W >= 820 else 0
    right = 290 if W >= 1400 else 0
    listw = 0
    if W >= 1900:
        listw = min(2600, max(400, W - left - right - 1040))
    if left:
        _gw_side(v, x0, y, left, y1)
    if listw:
        _gw_list(v, x0 + left, y, listw, y1)
    if right:
        _gw_line(v, x1 - right, y, right, y1)
    mx, mw = x0 + left + listw, W - left - listw - right
    pad = 24 if mw >= 700 else 8
    sw = min(1100, mw - 2 * pad)
    sx = mx + (mw - sw) / 2
    if y1 - y >= 120:
        x = sx
        for t in ("결재", "반려", "보류", "의견", "인쇄", "목록"):
            tw = max(58, p.width(t, 13) + 28) if mw >= 440 else 46
            if x + tw > mx + mw - pad:
                break
            main = t == "결재"
            p.box(x, y + 10, tw, 30, GW_BLUE if main else "#ffffff", None if main else "#c6ccd5", r=4)
            p.text(x, y + 25, t, 13, "#ffffff" if main else GW_INK, bold=main, w=tw, align="c")
            x += tw + 6
        if sx + sw - x > 110:
            p.text(x, y + 25, "1 / 5", 12, GW_SUB, w=sx + sw - x - 56, align="r")
            p.chevron(sx + sw - 34, y + 25, GW_SUB, 4, "left")
            p.chevron(sx + sw - 10, y + 25, GW_SUB, 4, "right")
        y += 50
    else:
        y += 6
    if sw >= 140 and y1 - y >= 30:
        _gw_sheet(v, sx, y, sw, y1)
    p.q.restore()


def approval(v):
    day = _filed(v.now)
    frame(v, v.name, ("groupware.example.kr", f"/approval/doc/{day:%Y%m%d}-0147"), _gw_page, (.55, 0.0))


# ───────────────────────── ERP ─────────────────────────

ERP_INK, ERP_SUB, ERP_LINE, ERP_GRID, ERP_HEAD = "#1c2126", "#5a6570", "#b7c0c9", "#dde2e7", "#e7ecf2"
ERP_MENUS = ("기준정보", "영업", "구매", "자재", "생산", "회계", "인사", "시스템", "창", "도움말")
ERP_TOOLS = (("조회", "find"), ("신규", "new"), ("저장", "save"), ("삭제", "delete"), ("행 추가", "add"), ("행 삭제", "remove"),
             ("엑셀", "sheet"), ("인쇄", "print"), ("닫기", "close"))
TREE = (("기준정보", ("품목 등록", "거래처 관리", "창고 등록", "단가 관리")),
        ("구매 관리", ("구매 요청", "견적 비교", "구매 발주 관리", "발주 현황", "입고 등록", "입고 현황", "매입 마감", "반품 관리")),
        ("자재 관리", ("재고 현황", "재고 이동", "재고 실사", "수불부", "안전 재고 관리")),
        ("영업 관리", ("견적 등록", "수주 등록", "수주 현황", "출하 지시", "매출 마감")),
        ("생산 관리", ("생산 계획", "작업 지시", "실적 등록", "공정 현황")),
        ("회계 관리", ("전표 입력", "매입 장부", "매출 장부", "지급 예정 현황", "월 마감")),
        ("인사 관리", ("사원 등록", "근태 현황", "급여 대장")),
        ("시스템", ("사용자 관리", "권한 설정", "공통 코드")))
VENDORS = ("새솔산업", "가온테크", "다온상사", "누리정밀", "해든물산", "아라유통", "미르전자", "은솔포장", "한결금속", "도담케미칼",
           "라온시스템", "푸른자재", "온누리기공", "새벽정공", "큰들상역", "예담산업", "소담지업", "마루공구")
PARTS = (("RM-1001", "냉연 강판", "1.2T×1219", "매", 38500), ("RM-1014", "알루미늄 프로파일", "40×40", "M", 6200),
         ("RM-1102", "스테인리스 봉", "Ø12", "EA", 4300), ("PT-2003", "베어링", "6204ZZ", "EA", 2850),
         ("PT-2011", "육각 볼트", "M8×25", "BOX", 12400), ("PT-2012", "육각 너트", "M8", "BOX", 7800),
         ("PT-2045", "오링", "P-20", "BOX", 5600), ("EL-3007", "제어 케이블", "4C×1.5", "M", 1900),
         ("EL-3018", "근접 센서", "M12 NPN", "EA", 18500), ("EL-3022", "전원 공급기", "DC24V 5A", "EA", 32000),
         ("PK-4001", "골판지 상자", "450×300", "EA", 980), ("PK-4009", "완충 필름", "500mm", "ROLL", 14200),
         ("PK-4015", "포장 테이프", "48mm", "BOX", 26500), ("CS-5003", "절삭유", "20L", "CAN", 74000),
         ("CS-5008", "작업 장갑", "중", "BOX", 19800), ("CS-5012", "연마 디스크", "4인치", "BOX", 22600),
         ("PT-2080", "타이밍 벨트", "5M-450", "EA", 8700), ("PT-2091", "공압 실린더", "Ø32×100", "EA", 46000))
BUYERS = ("김민수", "이서연", "박지훈", "최유진", "정하늘", "강도윤")
STATES = (("발주 확정", "#1565c0"), ("입고 대기", "#c25e00"), ("부분 입고", "#7b3fb5"), ("입고 완료", "#2e7d32"),
          ("작성 중", "#6b7280"))


def _lines_of(i):
    """i 번째 발주의 품목 줄."""
    out = []
    for k in range(9 if i == 2 else 1 + (i * 7 + 3) % 6):
        code, name, spec, unit, price = PARTS[(i * 5 + k * 7) % len(PARTS)]
        qty = ((i * 13 + k * 29) % 19 + 1) * (10 if price < 10000 else 1)
        out.append((code, name, spec, unit, qty, price, qty * price))
    return out


def _order(i, today):
    lines = _lines_of(i)
    day = _before(today, i // 7)
    supply = sum(x[6] for x in lines)
    state = STATES[4 if i == 0 else 0 if i < 5 else 1 if i < 16 else 2 if i % 9 == 4 else 3]
    return {"발주 번호": f"PO-{day:%y%m}-{1248 - i:04d}", "발주일": f"{day:%Y-%m-%d}", "거래처": VENDORS[(i * 7 + i // 18) % 18],
            "품명": lines[0][1] + (f" 외 {len(lines) - 1}건" if len(lines) > 1 else ""),
            "수량": sum(x[4] for x in lines), "공급가액": supply, "부가세": supply // 10, "합계": supply + supply // 10,
            "납기일": f"{day + datetime.timedelta(days=7 + i % 8):%Y-%m-%d}", "상태": state, "담당자": BUYERS[(i * 5 + 1) % 6],
            "창고": ("본사 자재창고", "제2창고", "현장 창고")[i % 3], "결제 조건": ("월말 30일", "월말 60일", "현금")[(i + i // 4) % 3],
            "부서": ("구매팀", "자재팀", "생산관리팀")[(i // 2) % 3], "통화": "KRW", "프로젝트": f"PJ-26{(i * 3) % 14 + 1:03d}",
            "최종 수정": f"{day:%m-%d} {9 + i % 9:02d}:{(i * 17) % 60:02d}",
            "비고": ("", "분할 납품", "", "", "긴급", "", "단가 협의분", "")[i % 8]}


def _tool_icon(p, kind, x, cy):
    """도구 모음의 16u 아이콘."""
    y = cy - 8
    if kind == "find":
        p.circle(x + 7, y + 7, 5, "#d7ecff", "#1d6fc0", 2)
        p.path([(x + 11, y + 11), (x + 15, y + 15)], "#1d6fc0", 2.4)
    elif kind == "new":
        p.path([(x + 3, y + 1), (x + 10, y + 1), (x + 13, y + 4), (x + 13, y + 15), (x + 3, y + 15)], "#4a5966", 1.1, "#ffffff", True)
        p.circle(x + 12, y + 12, 4, "#f2a51a")
    elif kind == "save":
        p.box(x + 1, y + 1, 14, 14, "#3a6fb5", r=2)
        p.fill(x + 4, y + 2, 8, 4, "#ffffff")
        p.fill(x + 4, y + 9, 8, 6, "#dfe8f5")
    elif kind == "delete":
        p.path([(x + 3, y + 3), (x + 13, y + 13)], "#d13a32", 2.6)
        p.path([(x + 13, y + 3), (x + 3, y + 13)], "#d13a32", 2.6)
    elif kind in ("add", "remove"):
        p.box(x + 1, y + 2, 13, 12, "#ffffff", "#4a5966")
        p.hline(x + 1, y + 8, 13, "#4a5966")
        p.circle(x + 12, y + 12, 4.5, "#2e8b45" if kind == "add" else "#d13a32")
        p.fill(x + 9.5, y + 11.3, 5, 1.5, "#ffffff")
        if kind == "add":
            p.fill(x + 11.3, y + 9.5, 1.5, 5, "#ffffff")
    elif kind == "sheet":
        p.box(x + 1, y + 1, 14, 14, "#1f7a47", r=2)
        for d in (5, 10):
            p.hline(x + 2, y + d, 12, "#ffffff")
        p.vline(x + 8, y + 2, 12, "#ffffff")
    elif kind == "print":
        p.fill(x + 4, y + 1, 8, 5, "#9aa7b4")
        p.box(x + 1, y + 5, 14, 7, "#4a5966", r=1)
        p.box(x + 4, y + 9, 8, 6, "#ffffff", "#4a5966")
    else:
        p.box(x + 1, y + 1, 14, 14, "#8a96a3", r=2)
        p.path([(x + 5, y + 5), (x + 11, y + 11)], "#ffffff", 1.6)
        p.path([(x + 11, y + 5), (x + 5, y + 11)], "#ffffff", 1.6)


def _erp_tree(v, x, y, w, y1):
    p = v.p
    p.fill(x, y, w, y1 - y, "#ffffff")
    _clip(p, x, y, w, y1 - y)
    p.fill(x, y, w, 26, ERP_HEAD)
    p.text(x + 8, y + 13, "업무 메뉴", 12, ERP_INK, bold=True)
    p.hline(x, y + 26, w, ERP_LINE)
    cy = y + 40
    for i, (folder, pages) in enumerate(TREE):
        if cy > y1:
            break
        opened = i < 3 or y1 - y > 720
        p.chevron(x + 12, cy, ERP_SUB, 3, "down" if opened else "right")
        p.box(x + 22, cy - 6, 7, 4, "#d99a20", r=1)
        p.box(x + 22, cy - 4, 15, 10, "#f5c451", r=1.5)
        p.text(x + 42, cy, folder, 12, ERP_INK, bold=True, w=w - 48)
        cy += 22
        if not opened:
            continue
        for t in pages:
            if cy > y1:
                break
            on = t == "구매 발주 관리"
            if on:
                p.fill(x + 30, cy - 10, w - 34, 20, "#cfe3fb")
            p.box(x + 36, cy - 6, 10, 12, "#ffffff", "#7d8a97")
            for d in (-2, 1):
                p.hline(x + 38, cy + d, 6, "#7d8a97")
            p.text(x + 52, cy, t, 12, ERP_INK, w=w - 56)
            cy += 21
    p.q.restore()
    p.vline(x + w, y, y1 - y, ERP_LINE)


def _erp_search(v, x, y, w, maxrows):
    """조회 조건 칸. 차지한 높이를 돌려준다."""
    p = v.p
    today = _today(v.now)
    start = today - datetime.timedelta(days=30)
    fields = (("사업장", "combo", "본사", 120), ("발주 기간", "range", "", 262), ("거래처", "find", "", 170),
              ("담당자", "combo", "전체", 100), ("상태", "combo", "전체", 100), ("품목", "find", "", 170),
              ("발주 번호", "edit", "", 130), ("창고", "combo", "전체", 120))
    places, cx, row = [], 10, 0
    for f in fields:
        need = 62 + f[3] + 18
        if cx + need > w and cx > 10:
            cx, row = 10, row + 1
        if row >= maxrows:
            break
        places.append((cx, row, f))
        cx += need
    if not places:
        return 0
    h = (places[-1][1] + 1) * 28 + 10
    p.fill(x, y, w, h, "#f4f7fa")
    p.hline(x, y + h - 1, w, ERP_LINE)
    _clip(p, x, y, w, h)
    for cx, row, (label, kind, val, fw) in places:
        fx, cy = x + cx, y + 19 + row * 28
        p.text(fx, cy, label, 12, ERP_INK, w=56, align="r")
        fx += 62
        if kind == "range":
            for k, day in enumerate((start, today)):
                bx = fx + k * 141
                p.box(bx, cy - 11, 121, 22, "#ffffff", ERP_LINE)
                p.text(bx + 6, cy, f"{day:%Y-%m-%d}", 12, ERP_INK, w=90)
                p.box(bx + 101, cy - 8, 16, 16, "#ffffff", "#6b7886")
                p.fill(bx + 101, cy - 8, 16, 4, "#6b7886")
                for d in (0, 5, 10):
                    p.fill(bx + 104 + d, cy, 2, 2, "#6b7886")
            p.text(fx + 121, cy, "~", 12, ERP_INK, w=20, align="c")
            continue
        p.box(fx, cy - 11, fw, 22, "#fffbe6" if label == "사업장" else "#ffffff", ERP_LINE)
        p.text(fx + 6, cy, val, 12, ERP_INK, w=fw - 26)
        if kind == "combo":
            p.chevron(fx + fw - 11, cy, ERP_SUB, 3)
        elif kind == "find":
            p.box(fx + fw - 21, cy - 9, 19, 18, ERP_HEAD, ERP_LINE)
            p.glyph(0xE721, fx + fw - 11.5, cy, 11, ERP_INK)
    p.q.restore()
    return h


def _grid_head(p, x, y, cols, filters=True):
    w = sum(c[1] for c in cols)
    p.fill(x, y, w, 26, ERP_HEAD)
    cx = x
    for name, cw, *_ in cols:
        p.text(cx + 4, y + 13, name, 12, ERP_INK, "ko", True, cw - (18 if filters and cw > 55 else 8), "c")
        if filters and cw > 55:
            p.path([(cx + cw - 13, y + 11), (cx + cw - 5, y + 11), (cx + cw - 9, y + 16)], None, fill="#8b97a4", close=True)
        cx += cw
        p.vline(cx - 1, y, 26, ERP_LINE)
    p.hline(x, y, w, ERP_LINE)
    p.hline(x, y + 25.5, w, ERP_LINE)


def _cells(p, x, cy, cols, vals, c=ERP_INK, bold=False):
    cx = x
    for name, cw, align in cols:
        val = vals.get(name, "")
        col = c
        if isinstance(val, tuple):
            val, col = val
        elif isinstance(val, int):
            val = f"{val:,}"
        if val:
            p.text(cx + 5, cy, val, 12, col, "ko", bold, cw - 10, align)
        cx += cw


def _erp_master(v, x, y, w, h):
    p = v.p
    cols = [("순번", 40, "c"), ("발주 번호", 108, "c"), ("발주일", 86, "c"), ("거래처", 100, "l"), ("품명", 180, "l"),
            ("수량", 60, "r"), ("공급가액", 92, "r"), ("부가세", 82, "r"), ("합계", 98, "r"), ("납기일", 86, "c"),
            ("상태", 72, "c"), ("담당자", 62, "c"), ("창고", 100, "l"), ("결제 조건", 84, "c"), ("부서", 90, "l"),
            ("프로젝트", 90, "c"), ("통화", 50, "c"), ("최종 수정", 96, "c"), ("비고", 160, "l")]
    bar = 14 if w >= 200 else 0
    cols = _fit(cols, w - bar)
    p.fill(x, y, w, h, "#ffffff")
    _clip(p, x, y, w, h)
    _grid_head(p, x, y, cols)
    total = 248
    newest = _ordered(v.now)
    orders = [_order(i, newest) for i in range(total)]
    foot = h >= 100
    bottom = y + h - (25 if foot else 0)
    gw = w - bar
    cy = y + 26
    i = 0
    while cy < bottom and i < total:
        o = orders[i]
        if i == 2:
            p.fill(x, cy, gw, 24, "#bcd8fa")
        elif i % 2:
            p.fill(x, cy, gw, 24, "#f5f8fb")
        _cells(p, x, cy + 12, cols, dict(o, 순번=str(i + 1)))
        cy += 24
        p.hline(x, cy - 1, gw, ERP_GRID)
        i += 1
    cx, frozen = x, 0
    for name, cw, _a in cols:
        cx += cw
        p.vline(cx - 1, y + 26, min(cy, bottom) - y - 26, ERP_GRID)
        if name == "발주 번호":
            frozen = cx
    if frozen:
        p.vline(frozen - 1, y, h, "#6d7c8c", max(1, int(2 * p.s)))
    if foot:
        p.fill(x, bottom, w, 25, "#fdf3d0")
        p.hline(x, bottom, w, ERP_LINE)
        sums = {k: sum(o[k] for o in orders) for k in ("수량", "공급가액", "부가세", "합계")}
        sums["발주 번호"] = f"합계 {total}건"
        # 큰 합계가 좁은 칸에서 잘리지 않게 글을 작게
        cx = x
        for name, cw, align in cols:
            val = sums.get(name)
            if val:
                t = val if isinstance(val, str) else f"{val:,}"
                size = 12 if p.width(t, 12, "ko", True) <= cw - 6 else 10.5
                p.text(cx + 2, bottom + 12.5, t, size, ERP_INK, "ko", True, cw - 5, align)
            cx += cw
    if bar:
        scrollbar(p, x + w - bar, y + 26, bottom - y - 26, max(.03, (bottom - y - 26) / 24 / total), 0.0, w=bar)
    p.q.restore()


def _erp_detail(v, x, y, w, h):
    p = v.p
    order = _order(2, _ordered(v.now))
    p.fill(x, y, w, h, "#ffffff")
    _clip(p, x, y, w, h)
    p.fill(x, y, w, 26, "#dfe5ec")
    cx = x + 4
    for i, t in enumerate(("발주 상세", "입고 내역", "첨부", "이력")):
        tw = p.width(t, 12, bold=i == 0) + 28
        if i == 0:
            p.fill(cx, y + 3, tw, 23, "#ffffff")
            p.fill(cx, y + 3, tw, 2, "#1d6fc0")
        p.text(cx, y + 15, t, 12, ERP_INK if i == 0 else ERP_SUB, bold=i == 0, w=tw, align="c")
        cx += tw + 2
    p.text(cx + 12, y + 14, f"{order['발주 번호']}  {order['거래처']}", 12, ERP_SUB, w=x + w - cx - 20, align="r")
    y += 26
    cols = [("순번", 40, "c"), ("품목 코드", 90, "c"), ("품목명", 150, "l"), ("규격", 100, "l"), ("단위", 46, "c"),
            ("수량", 64, "r"), ("단가", 80, "r"), ("공급가액", 96, "r"), ("부가세", 84, "r"), ("납기일", 86, "c"),
            ("입고 수량", 72, "r"), ("미입고", 64, "r"), ("창고", 110, "l"), ("검사 구분", 76, "c"), ("비고", 160, "l")]
    cols = _fit(cols, w)
    _grid_head(p, x, y, cols, False)
    cy = y + 26
    for i, (code, name, spec, unit, qty, price, supply) in enumerate(_lines_of(2)):
        if cy >= y - 26 + h:
            break
        if i % 2:
            p.fill(x, cy, w, 24, "#f5f8fb")
        _cells(p, x, cy + 12, cols, {"순번": str(i + 1), "품목 코드": code, "품목명": name, "규격": spec, "단위": unit, "수량": qty,
                                     "단가": price, "공급가액": supply, "부가세": supply // 10, "납기일": order["납기일"],
                                     "입고 수량": "0", "미입고": qty, "창고": order["창고"],
                                     "검사 구분": "검사" if i % 3 == 0 else "무검사"})
        cy += 24
        p.hline(x, cy - 1, w, ERP_GRID)
    cx = x
    for _name, cw, _a in cols:
        cx += cw
        p.vline(cx - 1, y + 26, cy - y - 26, ERP_GRID)
    p.q.restore()


def erp(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#e9edf2")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 32, "#ffffff")
        bw = caption_buttons(v, 32, "#333333")
        x = 10
        if W >= bw + 34:
            p.icon("erp", 10, 8, 16)
            x = 34
        p.text(x, 16, f"<통합 정보 시스템> - [{'구매 발주 관리' if v.name in ('', 'ERP') else v.name}]", 12, ERP_INK, w=W - bw - x - 8)
        y = 32
    if H - y >= 90:
        p.fill(0, y, W, 26, "#f7f9fb")
        x = 6
        for t in ERP_MENUS:
            tw = p.width(t, 12) + 20
            if x + tw > W:
                break
            p.text(x + 10, y + 13, t, 12, ERP_INK)
            x += tw
        p.hline(0, y + 25, W, ERP_GRID)
        y += 26
    if H - y >= 130:
        p.fill(0, y, W, 38, "#eef2f6")
        x = 8
        for i, (label, kind) in enumerate(ERP_TOOLS):
            tw = 34 + p.width(label, 12) + 6
            if x + tw > W:
                break
            if i in (4, 6, 8):
                p.vline(x + 1, y + 8, 22, ERP_LINE)
                x += 8
            if x + tw > W:
                break
            _tool_icon(p, kind, x + 8, y + 19)
            p.text(x + 29, y + 19, label, 12, ERP_INK)
            x += tw
        p.hline(0, y + 37, W, ERP_LINE)
        y += 38
    bottom = H - 24 if H - y >= 120 else H
    left = 0
    if W >= 720 and bottom - y >= 100:
        left = 196 if W < 1800 else 230
        _erp_tree(v, 0, y, left, bottom)
        left += 5
    mx, mw = left, W - left
    my = y
    if bottom - my >= 90:
        p.fill(mx, my, mw, 26, "#cfd8e2")
        x = mx + 4
        for i, t in enumerate(("메인", "구매 발주 관리", "거래처 관리")):
            on = i == 1
            tw = p.width(t, 12, bold=on) + 40
            if x + tw > mx + mw:
                break
            p.box(x, my + 3, tw, 23, "#ffffff" if on else "#e1e7ee", ERP_LINE)
            if on:
                p.fill(x, my + 3, tw, 2, "#1d6fc0")
            p.text(x + 10, my + 15, t, 12, ERP_INK, bold=on)
            p.glyph(0xE8BB, x + tw - 13, my + 15, 7, ERP_SUB)
            x += tw + 2
        my += 26
    if bottom - my >= 180 and mw >= 100:
        my += _erp_search(v, mx, my, mw, max(1, min(4, int((bottom - my - 140) // 56))))
    room = bottom - my
    if room >= 40:
        low = min(280, max(130, room * .3)) if room >= 320 else 0
        _erp_master(v, mx, my, mw, room - low - (5 if low else 0))
        if low:
            _erp_detail(v, mx, bottom - low, mw, low)
    if bottom < H:
        p.fill(0, bottom, W, H - bottom, "#e4e9ef")
        p.hline(0, bottom, W, ERP_LINE)
        cy = bottom + 12
        rx = W - 10
        today = _today(v.now)
        for t, need in ((f"{today:%Y-%m-%d} ({WEEK[today.weekday()]})", 360), ("사업장: 본사", 480), ("사용자: 김민수(구매팀)", 620)):
            if W < need:
                break
            tw = p.width(t, 12)
            rx -= tw
            p.text(rx, cy, t, 12, ERP_INK)
            p.vline(rx - 12, bottom + 4, 16, ERP_LINE)
            rx -= 24
        p.text(10, cy, "조회되었습니다. (248건)", 12, ERP_INK, w=rx - 16)


def _erp_icon(p):
    p.box(2, 2, 28, 28, "#15616b", r=6)
    for i in range(3):
        for k in range(3):
            p.box(7 + k * 6.3, 7 + i * 6.3, 5, 5, "#ffd166" if (i, k) == (0, 2) else "#d6f0f2", r=1)


# ───────────────────────── 파일 탐색기 ─────────────────────────

EX_INK, EX_SUB, EX_LINE, EX_SEL = "#1b1b1b", "#606060", "#e5e5e5", "#cce8ff"
FOLDERS = ("결재 서류", "계약서", "교육 자료", "월간 보고", "참고 자료", "회의록", "서식 모음", "공지 사항", "거래처 자료", "견적 모음",
           "사진 자료", "지난 연도", "예산 관리", "인수인계", "점검 기록", "제안서")
TOPICS = (("비품 구매 내역", "excel"), ("주간 업무 보고", "word"), ("회의 자료", "powerpoint"), ("지출 결의 현황", "excel"),
          ("출장비 정산서", "excel"), ("견적서", "pdf"), ("업무 협조 요청서", "word"), ("재고 실사표", "excel"),
          ("교육 참석 명단", "excel"), ("거래 명세서", "pdf"), ("업무 인수인계서", "word"), ("점검 결과 보고", "word"),
          ("부서 운영 계획", "powerpoint"), ("연락망", "excel"), ("자산 관리 대장", "excel"), ("회의록", "word"),
          ("근무 일정표", "excel"), ("예산 집행 내역", "excel"), ("발주 요청서", "pdf"), ("안전 점검표", "excel"),
          ("신규 입사자 안내", "powerpoint"), ("우편 발송 목록", "excel"), ("작업 지시서", "word"), ("현장 사진", "picture"),
          ("첨부 자료 모음", "zip"), ("업무 메모", "notepad"), ("납품 확인서", "pdf"), ("차량 운행 일지", "excel"))
KINDS_OF = {"excel": ("Microsoft Excel 워크시트", "xlsx"), "word": ("Microsoft Word 문서", "docx"),
            "powerpoint": ("Microsoft PowerPoint 프레...", "pptx"), "pdf": ("PDF 문서", "pdf"), "zip": ("압축(ZIP) 폴더", "zip"),
            "picture": ("JPG 파일", "jpg"), "notepad": ("텍스트 문서", "txt")}
NAV = ((("home", "홈"), ("gallery", "갤러리")),
       (("desktop", "바탕 화면"), ("download", "다운로드"), ("docs", "문서"), ("pictures", "사진"), ("music", "음악"),
        ("video", "동영상")),
       (("pc", "내 PC"), ("drive", "로컬 디스크 (C:)"), ("drive", "로컬 디스크 (D:)"), ("network", "네트워크")))


def _file_name(i, today):
    """i 번째 파일 (이름, 종류, 이름에 맞는 수정한 날짜). i 가 다르면 이름도 다르다."""
    n = len(TOPICS)
    topic, kind = TOPICS[(i * 11) % n]
    round_ = i // n
    month = (today.month - 1 - round_ - i % 3) % 12 + 1
    year = today.year - (month > today.month) - round_ // 12
    day = (i * 7) % 27 + 1
    if (year, month) == (today.year, today.month):
        day = (day - 1) % today.day + 1
    style = (i * 11 % n + round_) % 4
    if style == 0:
        name = f"{year}년 {(month + 2) // 3}분기 {topic}" if i % 12 == 0 else f"{year}년 {month}월 {topic}"
    elif style == 1:
        name = f"{topic}_{year}{month:02d}{day:02d}"
    elif style == 2:
        name = f"{topic}({month}월)" if round_ < 12 else f"{topic}({year}년 {month}월)"
    else:
        name = f"{topic}_{year}년 {month}월_{('최종', '수정본', '검토', '취합')[round_ % 4]}"
    changed = min(_before(today, 1 + i % 4), datetime.date(year, month, day))
    return f"{name}.{KINDS_OF[kind][1]}", kind, changed


def _folder(p, x, y, s):
    k = s / 16
    p.box(x + k, y + 2 * k, 7 * k, 5 * k, "#e0a028", r=1.5 * k)
    p.box(x + k, y + 4 * k, 14 * k, 10 * k, "#ffcf4a", r=1.5 * k)


def _file_icon(p, kind, x, y):
    if kind == "folder":
        _folder(p, x, y, 16)
    elif kind in ("excel", "word", "powerpoint", "notepad", "install") and kind in ICONS:
        p.icon(kind, x, y, 16)
    else:
        p.box(x + 2, y, 12, 16, "#ffffff", "#9a9a9a", r=1.5)
        if kind == "pdf":
            p.box(x, y + 7, 14, 7, "#d93831", r=1)
            p.text(x, y + 10.5, "PDF", 5.5, "#ffffff", bold=True, w=14, align="c")
        elif kind == "zip":
            p.box(x + 2, y, 12, 16, "#ffcf4a", "#b8860b", r=1.5)
            for i in range(5):
                p.fill(x + 7 + i % 2 * 1.5, y + 1.5 + i * 2.4, 1.6, 1.6, "#5c4300")
        else:
            p.fill(x + 3.5, y + 3, 9, 10, "#bfe3fb")
            p.circle(x + 10, y + 6, 1.6, "#f5b800")
            p.path([(x + 3.5, y + 13), (x + 7, y + 8), (x + 12.5, y + 13)], None, fill="#3c8f4e", close=True)


def _nav_icon(p, kind, cx, cy):
    if kind == "home":
        p.path([(cx - 8, cy - 1), (cx, cy - 8), (cx + 8, cy - 1), (cx + 8, cy + 8), (cx - 8, cy + 8)], None, fill="#e8913a", close=True)
        p.fill(cx - 2.5, cy + 2, 5, 6, "#ffffff")
    elif kind == "gallery":
        p.box(cx - 8, cy - 7, 16, 14, "#4a9fe0", r=2)
        p.path([(cx - 7, cy + 6), (cx - 2, cy - 1), (cx + 7, cy + 6)], None, fill="#ffffff", close=True)
    elif kind in ("desktop", "pc"):
        p.box(cx - 8, cy - 7, 16, 11, "#3b9ae1", r=1.5)
        p.fill(cx - 2, cy + 4, 4, 3, "#6b7280")
        p.fill(cx - 5, cy + 7, 10, 1.5, "#6b7280")
    elif kind == "download":
        p.path([(cx, cy - 7), (cx, cy + 3)], "#1e9e6a", 2)
        p.path([(cx - 5, cy - 2), (cx, cy + 3), (cx + 5, cy - 2)], "#1e9e6a", 2)
        p.fill(cx - 7, cy + 6, 14, 2, "#1e9e6a")
    elif kind == "docs":
        p.box(cx - 6, cy - 8, 12, 16, "#7d8ea3", r=1.5)
        for d in (-4, 0, 4):
            p.fill(cx - 3, cy + d, 6, 1.4, "#ffffff")
    elif kind == "pictures":
        p.box(cx - 8, cy - 7, 16, 14, "#35a8d8", r=2)
        p.circle(cx + 3, cy - 2, 2, "#ffffff")
        p.path([(cx - 6, cy + 5), (cx - 2, cy), (cx + 4, cy + 5)], None, fill="#ffffff", close=True)
    elif kind == "music":
        p.circle(cx, cy, 8, "#e5573f")
        p.circle(cx - 1.5, cy + 2.5, 2.2, "#ffffff")
        p.path([(cx + .5, cy + 2.5), (cx + .5, cy - 4), (cx + 4, cy - 2)], "#ffffff", 1.3)
    elif kind == "video":
        p.box(cx - 8, cy - 7, 16, 14, "#8257d0", r=2)
        p.path([(cx - 2, cy - 3.5), (cx + 4, cy), (cx - 2, cy + 3.5)], None, fill="#ffffff", close=True)
    elif kind == "drive":
        p.box(cx - 8, cy - 4, 16, 9, "#c9ced6", "#7c8591", r=2)
        p.fill(cx + 3, cy + 1, 3, 1.6, "#2a9d4b")
    else:
        p.box(cx - 8, cy - 7, 11, 8, "#3b9ae1", r=1)
        p.box(cx - 2, cy, 11, 8, "#2a7fc4", r=1)


def _ex_nav(v, x, y, w, y1):
    p = v.p
    _clip(p, x, y, w, y1 - y)
    cy = y + 18
    for g, group in enumerate(NAV):
        for i, (kind, label) in enumerate(group):
            if cy + 10 > y1:
                break
            indent = 16 if g == 2 and kind == "drive" else 0
            on = label == (v.place["path"][-1] if v.place else "문서")
            if on:
                p.box(x + 8, cy - 15, w - 16, 30, "#e8e8e8", r=4)
            if g == 2 and kind != "drive":
                p.chevron(x + 18, cy, EX_SUB, 3, "down" if kind == "pc" else "right")
            _nav_icon(p, kind, x + 38 + indent, cy)
            p.text(x + 54 + indent, cy, label, 12.5, EX_INK, w=w - 82 - indent)
            if g == 1:
                p.glyph(0xE718, x + w - 22, cy, 11, "#8a8a8a")
            cy += 32
        if g < 2 and cy < y1:
            p.hline(x + 16, cy - 8, w - 32, EX_LINE)
            cy += 8
    p.q.restore()


def _when(day, hh, mm):
    return f"{day:%Y-%m-%d} {'오전' if hh < 12 else '오후'} {(hh - 1) % 12 + 1}:{mm:02d}"


def _ex_rows(v, visible):
    """(항목들, 고른 번호). 폴더가 먼저이고 이름순. v.place 가 있으면 거기 적힌 것들."""
    if v.place:
        return v.place["rows"], v.place["sel"]
    today = _today(v.now)
    total = max(34, visible + 9)
    nf = 7 if total < 50 else min(len(FOLDERS), total // 6)
    rows = []
    for i, name in enumerate(sorted(FOLDERS[:nf])):
        rows.append((name, "folder", _before(today, 1 + (i * 5) % 23), 9 + i % 9, (i * 19) % 60, "파일 폴더", ""))
    files = sorted(_file_name(i, today) for i in range(total - nf))
    sel = nf + 3
    for i, (name, kind, day) in enumerate(files):
        size = f"{(i * 397 + 53) % 2900 + 12:,}KB"
        if nf + i == sel:
            size = "25KB"
        rows.append((name, kind, day, 9 + (i * 5) % 9, (i * 37) % 60,
                     KINDS_OF[kind][0], size))
    return rows, sel


def _ex_list(v, x, y, w, y1):
    """자세히 보기 목록. 항목 수를 돌려준다."""
    p = v.p
    visible = max(0, int((y1 - y - 36) // 28))
    rows, sel = _ex_rows(v, visible)
    cols = [("이름", 300), ("수정한 날짜", 160), ("유형", 170), ("크기", 90), ("만든 날짜", 160), ("만든 이", 110), ("태그", 110),
            ("제목", 220), ("회사 구분", 130), ("상태", 100)][:4 if v.place else None]
    bar = 14 if w >= 200 else 0
    out, used = [], 0
    for name, cw in cols:
        if used + cw > w - bar - 16 and out:
            break
        out.append([name, cw])
        used += cw
    k = max(1.0, (w - bar - 16) / used)
    for c in out:
        c[1] *= min(k, 1.9)
    if len(out) == 1:
        out[0][1] = w - bar - 16
    _clip(p, x, y, w, y1 - y)
    cx = x + 12
    for name, cw in out:
        p.text(cx + (30 if name == "이름" else 8), y + 15, name, 12, EX_SUB, w=cw - 36)
        if name == "이름":
            p.chevron(cx + cw / 2, y + 3, "#8a8a8a", 3, "up")
        cx += cw
        p.vline(cx - 1, y + 4, 24, EX_LINE)
    cy = y + 32
    for i, (name, kind, day, hh, mm, typ, size) in enumerate(rows):
        if cy >= y1:
            break
        if kind == "group":                                 # 날짜 묶음의 제목
            p.chevron(x + 18, cy + 15, EX_SUB, 3)
            p.text(x + 30, cy + 15, name, 12.5, "#1f3b6d", w=w - bar - 40)
            cy += 28
            continue
        if i == sel:
            p.box(x + 12, cy + 1, min(used * min(k, 1.9), w - bar - 16), 26, "#dcdcdc" if v.idle else EX_SEL, "#c4c4c4" if v.idle else "#99d1ff", r=3)
        made = _before(day, i % 6)
        vals = {"이름": name, "수정한 날짜": _when(day, hh, mm), "유형": typ, "크기": size, "만든 날짜": f"{made:%Y-%m-%d}",
                "만든 이": BUYERS[(i * 5) % 6], "태그": ("", "업무", "", "보고", "", "")[i % 6],
                "제목": "" if kind in ("folder", "zip", "picture") else name.rsplit(".", 1)[0].split("_")[0],
                "회사 구분": "" if kind == "folder" else ("공통", "부서", "개인")[(i // 3) % 3],
                "상태": "" if kind == "folder" else ("사용 가능", "동기화됨")[i % 5 == 2]}
        cx = x + 12
        for col, cw in out:
            if col == "이름":
                if cw >= 40:
                    _file_icon(p, kind, cx + 8, cy + 6)
                    p.text(cx + 30, cy + 14, name, 12.5, EX_INK, w=cw - 36)
            else:
                p.text(cx + 8, cy + 14, vals[col], 12.5, EX_SUB, w=cw - 18, align="r" if col == "크기" else "l")
            cx += cw
        cy += 28
    if bar and y1 - y - 32 >= 40:
        scrollbar(p, x + w - bar, y + 32, y1 - y - 32, max(.05, visible / len(rows)), 0.0, "#ffffff", "#b5b5b5", bar, False)
    p.q.restore()
    return sum(r[1] != "group" for r in rows)


def _ex_info(v, x, y, w, y1):
    """오른쪽 세부 정보 창."""
    p = v.p
    rows, sel = _ex_rows(v, max(0, int((y1 - y - 36) // 28)))
    name, kind, day, hh, mm, typ, size = rows[sel]
    p.vline(x, y, y1 - y, EX_LINE)
    _clip(p, x + 1, y, w - 1, y1 - y)
    ph = min(220, w - 80)
    px = x + (w - ph * .76) / 2
    p.box(px, y + 20, ph * .76, ph, "#ffffff", "#cfcfcf")
    accent = {"excel": "#1f7a47", "word": "#2b579a", "powerpoint": "#c2492a", "pdf": "#d93831"}.get(kind, "#6b7280")
    p.fill(px + 10, y + 34, ph * .4, 8, accent)
    for i in range(int((ph - 46) // 11)):
        p.fill(px + 10, y + 50 + i * 11, (ph * .76 - 20) * (1 - (i * 37 % 5) * .08), 3, "#d5d8dc")
    cy = y + ph + 46
    for t in wrap(p, name, w - 40, 14, "ui", True)[:3]:
        p.text(x + 20, cy, t, 14, EX_INK, bold=True, w=w - 40)
        cy += 21
    p.text(x + 20, cy + 2, typ, 12, EX_SUB, w=w - 40)
    cy += 28
    p.hline(x + 20, cy, w - 40, EX_LINE)
    cy += 24
    p.text(x + 20, cy, "세부 정보", 13, EX_INK, bold=True)
    cy += 30
    made = _before(day, sel % 6)
    for a, b in (("크기", "24.5KB"), ("파일 위치", f"내 PC\\문서\\{v.name}"), ("수정한 날짜", _when(day, hh, mm)),
                 ("만든 날짜", _when(made, 9, 14)), ("액세스한 날짜", _when(done_day(v.now, "explorer"), 9, 2)),
                 ("만든 이", "김민수"), ("마지막으로 저장한 사람", "김민수"), ("가용성", "이 장치에서 사용 가능")):
        if cy > y1:
            break
        p.text(x + 20, cy, a, 12, EX_SUB, w=100)
        p.text(x + 130, cy, b, 12, EX_INK, w=w - 140)
        cy += 27
    p.q.restore()


def explorer(v):
    """v.place = 문서 폴더 대신 보일 것 {path: 경로, rows: 항목들(_ex_rows), sel: 고른 번호, size: 고른 것의 크기}."""
    p, W, H = v.p, v.W, v.H
    where = v.place["path"] if v.place else ("내 PC", "문서", v.name)
    p.fill(0, 0, W, H, "#ffffff")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 40, "#f3f3f3" if v.idle else "#e8eef7")
        bw = caption_buttons(v, 40, "#8a8a8a" if v.idle else EX_INK)
        x = 10
        tw = min(240, W - bw - x - (40 if W >= 340 else 4))
        if tw >= 34:
            p.box(x, 7, tw, 33, "#f7f9fc", r=8)
            p.fill(x, 30, tw, 10, "#f7f9fc")
            _folder(p, x + 9, 16, 16)
            if tw >= 60:
                p.text(x + 32, 24, where[-1], 12, EX_SUB if v.idle else EX_INK, w=tw - (62 if tw >= 110 else 38))
            if tw >= 110:
                p.glyph(0xE8BB, x + tw - 17, 24, 8.5, EX_INK)
            if W >= 340:
                p.glyph(0xE710, x + tw + 22, 24, 11, EX_INK)
        y = 40
    if H - y >= 110:                                         # 이동 단추, 경로, 검색
        p.fill(0, y, W, 48, "#f7f9fc")
        cy = y + 24
        x = 24
        for code, col, need in ((0xE72B, EX_INK, 0), (0xE72A, "#a8a8a8", 420), (0xE74A, EX_INK, 320), (0xE72C, EX_INK, 260)):
            if W >= need:
                p.glyph(code, x, cy, 14, col)
                x += 40
        x -= 12
        sw = min(320, W * .24) if W >= 640 else 0
        aw = W - x - 12 - (sw + 10 if sw else 0)
        if aw >= 50:
            p.box(x, cy - 16, aw, 32, "#ffffff", EX_LINE, r=5)
            _nav_icon(p, "pc", x + 18, cy)
            cx = x + 34
            parts = list(where)
            while len(parts) > 1 and sum(p.width(t, 12.5) + 30 for t in parts) > aw - 40:
                parts.pop(0)
            for t in parts:
                p.chevron(cx + 4, cy, EX_SUB, 3, "right")
                used = p.text(cx + 16, cy, t, 12.5, EX_INK, w=x + aw - cx - 22)
                cx += used + 30
        if sw:
            sx = W - 12 - sw
            p.box(sx, cy - 16, sw, 32, "#ffffff", EX_LINE, r=5)
            p.text(sx + 12, cy, f"{where[-1]} 검색", 12.5, EX_SUB, w=sw - 40)
            p.glyph(0xE721, sx + sw - 18, cy, 13, EX_SUB)
        y += 48
    if H - y >= 140:                                         # 명령 모음
        p.hline(0, y, W, EX_LINE)
        cy = y + 24
        rx = W - 12
        if W >= 760:
            tw = p.width("미리 보기", 12.5) + 30
            p.glyph(0xE8A0, rx - tw + 8, cy, 15, EX_INK)
            p.text(rx - tw + 22, cy, "미리 보기", 12.5, EX_INK)
            rx -= tw + 12
        x = 14
        if x + 110 <= rx:
            p.circle(x + 8, cy, 8, line="#0067c0", lw=1.4)
            p.fill(x + 4, cy - .7, 8, 1.4, "#0067c0")
            p.fill(x + 7.3, cy - 4, 1.4, 8, "#0067c0")
            used = p.text(x + 24, cy, "새로 만들기", 12.5, EX_INK)
            p.chevron(x + 36 + used, cy, EX_SUB, 3)
            x += used + 56
        for code in (0xE8C6, 0xE8C8, 0xE77F, 0xE8AC, 0xE72D, 0xE74D):
            if x + 40 > rx:
                break
            if code == 0xE8C6:
                p.vline(x - 6, cy - 12, 24, EX_LINE)
            p.glyph(code, x + 16, cy, 16, "#9a9a9a" if code == 0xE77F else EX_INK)
            x += 42
        for i, (label, code) in enumerate((("정렬", 0xE8CB), ("보기", 0xE8FD))):
            tw = p.width(label, 12.5) + 56
            if x + tw > rx:
                break
            if i == 0:
                p.vline(x + 2, cy - 12, 24, EX_LINE)
                x += 8
            p.glyph(code, x + 12, cy, 15, EX_INK)
            used = p.text(x + 26, cy, label, 12.5, EX_INK)
            p.chevron(x + 36 + used, cy, EX_SUB, 3)
            x += tw
        if x + 40 <= rx:
            for k in (-6, 0, 6):
                p.circle(x + 18 + k, cy, 1.5, EX_INK)
        y += 48
        p.hline(0, y - 1, W, EX_LINE)
    bottom = H - 26 if H - y >= 100 else H
    left = 0
    if W >= 640 and bottom - y >= 60:
        left = 220 if W < 2200 else 280
        _ex_nav(v, 0, y, left, bottom)
        p.vline(left - 1, y, bottom - y, EX_LINE)
    right = 0
    if W >= 1300 and bottom - y >= 300 and not v.place:
        right = 300 if W < 2200 else 420
        _ex_info(v, W - right, y, right, bottom)
    count = 34
    if bottom - y >= 30:
        count = _ex_list(v, left, y + 4 if bottom - y > 60 else y, W - left - right, bottom)
    if bottom < H:
        p.fill(0, bottom, W, H - bottom, "#ffffff")
        p.hline(0, bottom, W, EX_LINE)
        cy = bottom + 13
        rx = W - 8
        if W >= 420:
            p.box(rx - 24, cy - 10, 22, 20, "#dbeeff", "#7ab8ee", r=2)
            p.box(rx - 19, cy - 5, 12, 10, line=EX_INK)
            for d in (-5, 0, 5):
                p.hline(rx - 46, cy + d, 14, EX_INK)
                p.fill(rx - 50, cy + d, 2, 1.5, EX_INK)
            rx -= 62
        used = p.text(14, cy, f"{count}개 항목", 12, EX_INK, w=rx - 20)
        x = 14 + used + 26
        if rx - x >= 170:
            p.vline(x - 13, bottom + 6, 14, "#c8c8c8")
            p.text(x, cy, "1개 항목 선택함 " + (v.place["size"] if v.place else "24.5KB"), 12, EX_INK, w=rx - x)


def _explorer_icon(p):
    p.box(3, 5, 12, 9, "#e0a028", r=2.5)
    p.box(3, 8, 26, 20, "#ffcf4a", r=2.5)
    p.box(3, 21, 26, 7, "#3a96dd", r=2)


ICONS["erp"] = _erp_icon
ICONS["explorer"] = _explorer_icon
DRAW = {"approval": approval, "erp": erp, "explorer": explorer}
