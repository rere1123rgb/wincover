# -*- coding: utf-8 -*-
"""인터넷 창 속 화면: 사내 온라인 교육, 인터넷 끊김, 서버 모니터링."""
import math

from .base import wrap
from .browser import frame

# ───────────────────────── 온라인 교육 ─────────────────────────

LESSONS = (("산업안전보건법의 이해", "18:20"), ("사업장 안전 수칙", "21:05"), ("작업장 위험성 평가", "23:40"),
           ("보호구의 종류와 착용", "19:12"), ("근골격계 부담 작업", "22:48"), ("화재 예방과 대피 요령", "24:31"),
           ("전기 작업 안전", "17:56"), ("화학물질 취급과 표시", "20:14"), ("직무 스트레스 관리", "16:42"),
           ("비상 상황 대응 절차", "21:37"), ("재해 사례와 예방", "25:03"), ("과정 정리 및 평가", "12:30"))
FILES = (("3강_위험성평가_강의자료.pdf", "2.4 MB"), ("위험성 평가표 서식.xlsx", "38 KB"), ("작업장 점검 체크리스트.hwpx", "112 KB"),
         ("안전보건 관리 규정 요약.pdf", "860 KB"), ("과정 수료 기준 안내.pdf", "154 KB"))
QUESTIONS = (("위험성 평가는 얼마나 자주 실시해야 하나요?", "이서연", "답변 완료"), ("평가표의 빈도와 강도 점수는 어떻게 정하나요?", "박지훈", "답변 완료"),
             ("사무실 근무자도 평가 대상에 포함되는지 궁금합니다.", "최유진", "답변 완료"), ("강의 자료를 다시 내려받을 수 있나요?", "정하늘", "답변 완료"),
             ("수료증은 언제부터 출력할 수 있나요?", "한지원", "답변 대기"), ("중간에 멈춘 강의는 이어서 볼 수 있나요?", "오현석", "답변 완료"))
ABOUT = ("이 강의에서는 작업장에서 발생할 수 있는 유해·위험 요인을 찾아내고, 위험의 크기를 판단하여 개선 대책을 세우는 절차를 "
         "살펴봅니다. 부서별 점검 결과를 평가표에 기록하는 방법과 개선 조치 이후의 확인 절차까지 함께 다룹니다.")
POINTS = ("유해·위험 요인 파악", "위험성 결정 (빈도 × 강도)", "감소 대책 수립 및 실행", "결과 기록·공유 및 재평가")
COURSES = (("개인정보 보호 기본", "정보 보호", "2시간", "#3b6ea8"), ("직장 내 괴롭힘 예방", "조직 문화", "1시간", "#7a5ea8"),
           ("문서 작성 실무", "직무 역량", "4시간", "#2f7d6d"), ("표 계산 활용", "직무 역량", "6시간", "#3f8a4e"),
           ("장애인 인식 개선", "법정 필수", "1시간", "#a8663b"), ("신규 입사자 안내", "온보딩", "3시간", "#4a5a78"),
           ("보고서 구성과 발표", "직무 역량", "3시간", "#2d7f8f"), ("화재 대피 훈련", "안전", "1시간", "#b0524a"),
           ("업무 시간 관리", "자기 계발", "2시간", "#8a7a35"))
START, TOTAL = 494, 1420
BLUE = "#1d5fd1"


def _slide(v, x, y, w, h):
    """16:9 교육 슬라이드."""
    p = v.p
    k = w / 800
    p.fill(x, y, w, h, "#ffffff")
    if w < 120:
        return
    p.fill(x, y, w, 78 * k, "#17457a")
    p.fill(x, y + 78 * k, w, 6 * k, "#f2b01e")
    p.text(x + 36 * k, y + 40 * k, "3강. 작업장 위험성 평가", 30 * k, "#ffffff", "ko", True, w - 60 * k)
    p.text(x + 36 * k, y + 120 * k, "위험성 평가의 4단계", 21 * k, "#17457a", "ko", True, 420 * k)
    for i, t in enumerate(POINTS):
        cy = y + (170 + i * 54) * k
        p.circle(x + 50 * k, cy, 14 * k, "#1d5fd1" if i == 1 else "#8aa3bf")
        p.text(x + 36 * k, cy, str(i + 1), 15 * k, "#ffffff", bold=True, w=28 * k, align="c")
        p.text(x + 76 * k, cy, t, 20 * k, "#1f2933", "ko", i == 1, 380 * k)
    # 안전모를 쓴 작업자와 경고 표지
    p.circle(x + 610 * k, y + 245 * k, 135 * k, "#eef3f9")
    cx = x + 575 * k

    def pts(seq):
        return [(cx + a * k, y + b * k) for a, b in seq]

    p.path(pts(((-70, 370), (-62, 300), (-34, 272), (34, 272), (62, 300), (70, 370))), None, fill="#2f5d8c", close=True)
    p.path(pts(((-38, 275), (-20, 270), (-8, 370), (-42, 370))), None, fill="#f28c28", close=True)
    p.path(pts(((38, 275), (20, 270), (8, 370), (42, 370))), None, fill="#f28c28", close=True)
    p.circle(cx, y + 232 * k, 36 * k, "#f1c9a5")
    dome = [(-44 * math.cos(math.pi * i / 16), 218 - 46 * math.sin(math.pi * i / 16)) for i in range(17)]
    p.path(pts(dome), None, fill="#f2b01e", close=True)
    p.box(cx - 52 * k, y + 214 * k, 104 * k, 10 * k, "#d99a0b", r=4 * k)
    p.box(cx - 6 * k, y + 170 * k, 12 * k, 34 * k, "#ffd45c", r=4 * k)
    for a in (-13, 13):
        p.circle(cx + a * k, y + 238 * k, 3.2 * k, "#33404d")
    p.path(pts(((-10, 253), (0, 257), (10, 253))), "#a5654a", 2 * k)
    cx = x + 697 * k
    p.path(pts(((0, 148), (50, 234), (-50, 234))), "#2b2b2b", 6 * k, "#ffcc33", True)
    p.box(cx - 4 * k, y + 176 * k, 8 * k, 30 * k, "#2b2b2b", r=3 * k)
    p.circle(cx, y + 219 * k, 5 * k, "#2b2b2b")
    p.hline(x + 36 * k, y + 404 * k, 620 * k, "#d8dee6")
    p.text(x + 36 * k, y + 426 * k, "사내 교육원 · 산업안전보건 교육", 13 * k, "#7a8591", "ko", w=360 * k)
    p.text(x + 500 * k, y + 426 * k, "7 / 24", 14 * k, "#7a8591", w=70 * k, align="c")
    # 강사 화면
    bx, by, bw, bh = x + 676 * k, y + 330 * k, 112 * k, 108 * k
    p.fill(bx, by, bw, bh, "#3b4654")
    p.circle(bx + bw / 2, by + 42 * k, 21 * k, "#aab4c0")
    dome = [(bx + bw / 2 - 40 * k * math.cos(math.pi * i / 16), by + bh - 37 * k * math.sin(math.pi * i / 16)) for i in range(17)]
    p.path(dome, None, fill="#aab4c0", close=True)


def _player(v, x, y, w, h):
    """영상과 그 아래 조작 줄. h 는 조작 줄(46u)까지."""
    p = v.p
    vh = h - 46
    p.fill(x, y, w, h, "#101215")
    sw = min(w, vh * 16 / 9)
    sh = sw * 9 / 16
    _slide(v, x + (w - sw) / 2, y + (vh - sh) / 2, sw, sh)
    now = min(START + v.step * 5, TOTAL - 30)
    by = y + vh
    p.fill(x + 12, by + 5, w - 24, 4, "#4a4f57")
    done = (w - 24) * now / TOTAL
    p.fill(x + 12, by + 5, done, 4, "#4b8df8")
    p.circle(x + 12 + done, by + 7, 6, "#ffffff")
    cy = by + 27
    p.glyph(0xE769, x + 22, cy, 14, "#ffffff")
    left = x + 44
    right = x + w - 12
    if w >= 300:
        p.glyph(0xE740, right - 10, cy, 14, "#ffffff")
        right -= 36
    if w >= 460:
        for t, bw in (("1.0x", 40), ("자막", 40)):
            p.text(right - bw, cy, t, 12.5, "#ffffff", "ui", False, bw, "c")
            right -= bw + 6
        p.glyph(0xE767, left + 10, cy, 15, "#ffffff")
        p.fill(left + 28, cy - 1.5, 54, 3, "#ffffff")
        left += 94
    p.text(left, cy, f"{now // 60:02d}:{now % 60:02d} / {TOTAL // 60:02d}:{TOTAL % 60:02d}", 12.5, "#e8eaed", w=right - left)


def _card(p, x, y, w, h):
    p.box(x, y, w, h, "#ffffff", "#e2e5ea", r=8)


def _lessons(v, x, y, w, bottom):
    """강의 목차와 이전·다음 단추, 남는 곳에는 수료 조건."""
    p = v.p
    rows = min(len(LESSONS), int((bottom - y - 52 - 54) // 50))
    if rows < 1:
        return
    first = 0 if rows >= 6 else min(2, len(LESSONS) - rows)
    h = 52 + rows * 50
    _card(p, x, y, w, h)
    p.text(x + 16, y + 26, "강의 목차", 15, "#1f2933", "ko", True, w - 120)
    p.text(x + w - 96, y + 26, "2 / 12강 완료", 12, "#6b7280", w=80, align="r")
    p.hline(x + 1, y + 51, w - 2, "#e2e5ea")
    for n, i in enumerate(range(first, first + rows)):
        title, length = LESSONS[i]
        ry = y + 52 + n * 50
        ink = "#1f2933" if i <= 3 else "#9aa1ac"
        if i == 2:
            p.fill(x + 1, ry, w - 2, 50, "#eaf2ff")
            p.fill(x + 1, ry, 3, 50, BLUE)
        cx = x + 26
        if i < 2:
            p.circle(cx, ry + 25, 9, "#2e9e5b")
            p.path([(cx - 4, ry + 25), (cx - 1, ry + 28), (cx + 4.5, ry + 22)], "#ffffff", 1.8)
        elif i == 2:
            p.circle(cx, ry + 25, 9, BLUE)
            p.path([(cx - 2.5, ry + 21), (cx + 4, ry + 25), (cx - 2.5, ry + 29)], None, fill="#ffffff", close=True)
        elif i == 3:
            p.circle(cx, ry + 25, 8.5, line="#b4bac4", lw=1.5)
        else:
            p.glyph(0xE72E, cx, ry + 25, 14, "#b4bac4")
        p.text(x + 46, ry + 18, f"{i + 1}강. {title}", 13, BLUE if i == 2 else ink, "ko", i == 2, w - 60)
        state = "학습 완료" if i < 2 else "학습 중" if i == 2 else "학습 전" if i == 3 else "잠김"
        p.text(x + 46, ry + 36, f"{length} · {state}", 11.5, "#8a919c", w=w - 60)
        if n < rows - 1:
            p.hline(x + 46, ry + 49.5, w - 60, "#eef0f3")
    y += h + 10
    half = (w - 8) / 2
    p.box(x, y, half, 38, "#ffffff", "#cfd4dc", r=6)
    p.text(x + 6, y + 19, "‹ 이전 강의", 13, "#374151", "ko", False, half - 12, "c")
    p.box(x + half + 8, y + 19 - 19, half, 38, BLUE, r=6)
    p.text(x + half + 14, y + 19, "다음 강의 ›", 13, "#ffffff", "ko", True, half - 12, "c")
    y += 50
    if y + 150 <= bottom:
        y = _facts(v, x, y, w, "수료 조건", (("진도율", "80% 이상"), ("평가 점수", "60점 이상"), ("설문 참여", "필수"),
                                          ("학습 기한", f"{v.now.tm_year}년 12월 31일"))) + 12
    if y + 150 <= bottom:
        _facts(v, x, y, w, "올해 필수 교육", (("개인정보 보호", "수료"), ("직장 내 괴롭힘 예방", "수료"), ("산업안전보건", "수강 중"),
                                          ("장애인 인식 개선", "미수강")))


def _facts(v, x, y, w, title, rows):
    p = v.p
    h = 46 + len(rows) * 28 + 8
    _card(p, x, y, w, h)
    p.text(x + 16, y + 24, title, 14, "#1f2933", "ko", True, w - 32)
    p.hline(x + 16, y + 43, w - 32, "#eef0f3")
    for i, (a, b) in enumerate(rows):
        cy = y + 62 + i * 28
        used = p.text(x + 16, cy, a, 12.5, "#6b7280", w=w * .55)
        p.text(x + 24 + used, cy, b, 12.5, "#1f2933", w=w - 40 - used, align="r")
    return y + h


def _info(v, x, y, w, bottom):
    """영상 아래의 탭과 소개·자료·질문."""
    p = v.p
    if bottom - y < 40:
        return
    _card(p, x, y, w, bottom - y + 8)
    tx = x + 8
    for i, t in enumerate(("강의 소개", "학습 자료", "질문과 답변", "메모")):
        tw = p.width(t, 13.5, bold=i == 0) + 28
        if tx + tw > x + w:
            break
        p.text(tx + 14, y + 22, t, 13.5, BLUE if i == 0 else "#4b5563", "ko", i == 0)
        if i == 0:
            p.fill(tx + 8, y + 41, tw - 16, 3, BLUE)
        tx += tw
    p.hline(x + 1, y + 43, w - 2, "#e2e5ea")
    y += 62
    for line in wrap(p, ABOUT, w - 40, 13.5):
        if y + 12 > bottom:
            return
        p.text(x + 20, y, line, 13.5, "#374151")
        y += 23
    y += 14
    two = w >= 1000
    cw = (w - 56) / 2 if two else w - 40
    top = y

    def head(hx, hy, t):
        p.text(hx, hy, t, 14, "#1f2933", "ko", True, cw)

    if y + 56 > bottom:
        return
    head(x + 20, y + 8, "학습 자료")
    y += 26
    for name, size in FILES:
        if y + 36 > bottom:
            break
        p.box(x + 20, y, cw, 32, "#f8f9fb", "#e6e9ee", r=5)
        p.glyph(0xE8A5, x + 37, y + 16, 14, BLUE)
        right = x + 20 + cw - 12
        if cw >= 360:
            p.text(right - 62, y + 16, "내려받기", 12, BLUE, w=62, align="r")
            p.text(right - 140, y + 16, size, 12, "#8a919c", w=62, align="r")
            right -= 150
        p.text(x + 52, y + 16, name, 13, "#374151", w=right - x - 52)
        y += 38
    qx, y = (x + 36 + cw, top) if two else (x + 20, y + 16)
    if y + 56 > bottom:
        return
    head(qx, y + 8, "질문과 답변")
    y += 26
    i = 0
    while y + 46 <= bottom:
        q, who, state = QUESTIONS[i % len(QUESTIONS)]
        p.text(qx, y + 13, q, 13, "#374151", w=cw - (76 if cw >= 260 else 0))
        if cw >= 260:
            p.text(qx + cw - 66, y + 13, state, 12, "#2e9e5b" if state == "답변 완료" else "#b7791f", w=66, align="r")
        day = max(1, v.now.tm_mday - 1 - i)
        p.text(qx, y + 33, f"{who} · {v.now.tm_mon}월 {day}일", 11.5, "#8a919c", w=cw)
        p.hline(qx, y + 47, cw, "#eef0f3")
        y += 52
        i += 1


def _catalog(v, x, y, w, bottom):
    """아주 넓은 창의 남는 자리: 다른 과정 카드."""
    p = v.p
    p.text(x, y + 12, "함께 수강할 수 있는 과정", 16, "#111827", "ko", True, w)
    cols = max(1, int((w + 12) // 280))
    cw = (w - 12 * (cols - 1)) / cols
    top = cw * .42
    for i in range(cols * max(0, int((bottom - y - 34 + 12) // (top + 86)))):
        cx, cy = x + (i % cols) * (cw + 12), y + 34 + (i // cols) * (top + 86)
        title, kind, hours, colour = COURSES[i % len(COURSES)]
        _card(p, cx, cy, cw, top + 74)
        p.fill(cx + 1, cy + 1, cw - 2, top, colour)
        p.text(cx, cy + top / 2, kind, 20, "#ffffff", "ko", True, cw, "c")
        p.text(cx + 14, cy + top + 24, title, 14, "#1f2933", "ko", True, cw - 28)
        p.text(cx + 14, cy + top + 50, f"{hours} · {('신청 가능', '수강 중', '수료')[i * 2 % 3]}", 12, "#6b7280", w=cw - 28)


def _lecture_page(v, x0, y0, x1, y1):
    p, W, H = v.p, x1 - x0, y1 - y0
    p.fill(x0, y0, W, H, "#f4f6f9")
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, W, H))
    y = y0
    if H >= 260:
        p.fill(x0, y, W, 54, "#ffffff")
        p.hline(x0, y + 53, W, "#e2e5ea")
        p.box(x0 + 20, y + 14, 26, 26, BLUE, r=6)
        p.text(x0 + 20, y + 27, "교", 14, "#ffffff", "ko", True, 26, "c")
        used = p.text(x0 + 54, y + 27, "사내 교육원", 17, "#1f2933", "ko", True, W - 70)
        right = x1 - 20
        if W >= 480:
            tw = p.width("김민수 님", 13)
            p.text(right - tw, y + 27, "김민수 님", 13, "#374151")
            p.circle(right - tw - 20, y + 27, 13, "#dbe4f3")
            p.glyph(0xE77B, right - tw - 20, y + 27, 13, "#44618f")
            right -= tw + 50
            p.glyph(0xEA8F, right, y + 27, 15, "#4b5563")
            right -= 30
        x = x0 + 96 + used
        for i, t in enumerate(("내 강의실", "수강 신청", "자료실", "공지 사항")):
            tw = p.width(t, 14, bold=i == 0)
            if x + tw > right:
                break
            p.text(x, y + 27, t, 14, BLUE if i == 0 else "#374151", "ko", i == 0)
            x += tw + 32
        y += 54
    pad = 20 if W >= 700 else 10
    side = 340 if W >= 1100 else 280 if W >= 840 else 0
    extra = 300 if W >= 1800 else 0
    x = x0 + pad
    cw = W - 2 * pad - (side + 16 if side else 0) - (extra + 16 if extra else 0)
    more = 0
    if cw > 2000:
        cw, more = 1600, cw - 1616
    if extra:
        ey = y + 16
        ey = _facts(v, x, ey, extra, "나의 수강 현황", (("수강 중", "2과정"), ("수료", "7과정"), ("누적 학습", "31시간"),
                                                   ("이수 학점", "18점"))) + 12
        if ey + 290 <= y1:
            ey = _facts(v, x, ey, extra, "과정 안내", (("과정 구분", "법정 필수"), ("교육 시간", "6시간"), ("차시", "12강"),
                                                  ("담당", "총무팀 최유진 대리"), ("평가", "온라인 20문항"),
                                                  ("수료증", "수료 후 출력"), ("교육 대상", "전 직원"))) + 12
        rows = min(14, int((y1 - ey - 70) // 46))
        if rows > 0:
            notes = ("필수 교육 이수 안내", "수료증 출력 방법 변경", "모바일 수강 이용 안내", "학습 시스템 점검 예정",
                     "신규 과정 개설 안내", "설문 참여 요청", "상반기 교육 일정 공지")
            _card(p, x, ey, extra, 46 + rows * 46)
            p.text(x + 16, ey + 24, "공지 사항", 14, "#1f2933", "ko", True, extra - 32)
            for i in range(rows):
                ry = ey + 46 + i * 46
                p.hline(x + 16, ry, extra - 32, "#eef0f3")
                p.text(x + 16, ry + 16, notes[i % len(notes)], 12.5, "#374151", w=extra - 32)
                p.text(x + 16, ry + 33, f"{v.now.tm_year}-{12 - i // 3:02d}-{23 - i % 3 * 7:02d}", 11, "#8a919c", w=extra - 32)
        x += extra + 16
    y += 16
    if y1 - y >= 150 and cw >= 240:
        room = cw - 124 - min(220, cw * .28) if cw >= 560 else cw
        p.text(x, y + 12, v.name, 20 if cw >= 420 else 16, "#111827", "ko", True, room)
        if cw >= 560:
            p.text(x + cw - 100, y + 12, "진도율 42%", 13.5, BLUE, "ko", True, 100, "r")
            bw = min(220, cw * .28)
            p.box(x + cw - 112 - bw, y + 8, bw, 8, "#dde2ea", r=4)
            p.box(x + cw - 112 - bw, y + 8, bw * .42, 8, BLUE, r=4)
            y += 34
        else:
            p.box(x, y + 31, cw - 90, 8, "#dde2ea", r=4)
            p.box(x, y + 31, (cw - 90) * .42, 8, BLUE, r=4)
            p.text(x + cw - 84, y + 35, "진도율 42%", 12.5, BLUE, "ko", True, 84, "r")
            y += 50
    ph = min(cw * 9 / 16 + 46, max(150, (y1 - y) * (.7 if y1 - y >= 640 else .82)))
    ph = min(ph, y1 - y)
    if ph >= 90 and cw >= 100:
        _player(v, x, y, cw, ph)
        _info(v, x, y + ph + 14, cw, y1 - 14)
    if side:
        _lessons(v, x + cw + 16, y0 + (70 if H >= 260 else 16), side, y1 - 12)
    if more:
        _catalog(v, x + cw + side + 32, y0 + (70 if H >= 260 else 16), more, y1 - 12)
    p.q.restore()


def lecture(v):
    frame(v, v.name, ("edu.example.kr", f"/course/{v.now.tm_year}-safety/3"), _lecture_page, (.6, 0.0))


# ───────────────────────── 인터넷 끊김 ─────────────────────────

def _offline_page(v, x0, y0, x1, y1):
    p, W, H = v.p, x1 - x0, y1 - y0
    p.fill(x0, y0, W, H, "#ffffff")
    w = min(600, W - 48)
    if w < 40:
        return
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, W, H))
    x = x0 + (W - w) / 2
    y = y0 + max(12, min(H * .16, (H - 440) / 2))
    grey, ink = "#5f6368", "#202124"
    if H >= 320:
        p.path([(x + 2, y + 2), (x + 34, y + 2), (x + 48, y + 16), (x + 48, y + 60), (x + 2, y + 60)], grey, 2.5, close=True)
        p.path([(x + 34, y + 2), (x + 34, y + 16), (x + 48, y + 16)], grey, 2.5)
        for cx in (x + 15, x + 34):
            p.path([(cx - 3, y + 27), (cx + 3, y + 33)], grey, 2)
            p.path([(cx + 3, y + 27), (cx - 3, y + 33)], grey, 2)
        p.path([(x + 16, y + 48), (x + 20, y + 44), (x + 25, y + 42.5), (x + 30, y + 44), (x + 34, y + 48)], grey, 2)
        y += 92
    size = 24 if w >= 360 else 18
    for t in wrap(p, "인터넷에 연결되어 있지 않음", w, size, "ui", True):
        if y + size > y1:
            break
        p.text(x, y + size * .7, t, size, ink, "ui", True)
        y += size * 1.45
    y += 14
    if y + 20 <= y1:
        p.text(x, y + 10, "다음 방법을 시도해 보세요.", 15, grey, w=w)
        y += 36
    for i, t in enumerate(("네트워크 케이블, 모뎀, 라우터 확인", "Wi-Fi에 다시 연결", "Windows 네트워크 진단 프로그램 실행")):
        if y + 22 > y1:
            break
        p.circle(x + 20, y + 11, 2.5, grey)
        used = p.text(x + 36, y + 11, t, 15, "#1a0dab" if i == 2 else grey, w=w - 36)
        if i == 2:
            p.hline(x + 36, y + 21, used, "#1a0dab")
        y += 26
    y += 16
    if y + 16 <= y1:
        p.text(x, y + 8, "ERR_INTERNET_DISCONNECTED", 12, "#80868b", w=w)
        y += 56
    if y + 36 <= y1:
        both = w >= 200
        p.box(x, y, 96 if both else w, 36, "#1a73e8", r=18)
        p.text(x + 4, y + 18, "새로고침", 13.5, "#ffffff", "ko", True, (96 if both else w) - 8, "c")
        if both:
            p.box(x + w - 96, y, 96, 36, "#ffffff", "#dadce0", r=18)
            p.text(x + w - 92, y + 18, "세부정보", 13.5, "#1a73e8", "ko", True, 88, "c")
    p.q.restore()


def offline(v):
    frame(v, v.name or "사이트에 연결할 수 없음", ("www.example.kr", ""), _offline_page, None)


# ───────────────────────── 서버 모니터링 ─────────────────────────

PANEL, EDGE, GRID, FG, DIM = "#181b1f", "#2a2e35", "#262a31", "#d8dbe0", "#8b929c"
GREEN, YELLOW, BLUE2, ORANGE, PURPLE, RED = "#6cc08b", "#d9b54a", "#5c9bd6", "#e08b55", "#a582cc", "#d9646a"
COLOURS = (GREEN, BLUE2, YELLOW, PURPLE, ORANGE)
# (제목, 값, 단위, 색, 흔들림)
TILES = (("초당 요청 수", "1,284", "req/s", GREEN, .5), ("평균 응답 시간", "142", "ms", BLUE2, .4), ("오류율", "0.12", "%", YELLOW, .7),
         ("가동률", "99.98", "%", GREEN, .05), ("활성 사용자", "3,906", "명", PURPLE, .3), ("대기 작업", "27", "건", ORANGE, .8),
         ("캐시 적중률", "94.6", "%", GREEN, .15), ("DB 연결", "186", "/ 400", BLUE2, .35), ("디스크 사용", "61", "%", YELLOW, .05),
         ("처리 완료", "48,213", "건", GREEN, .2), ("재시도", "14", "건", ORANGE, .9), ("평균 CPU", "38", "%", BLUE2, .4))
# (제목, 모양, 범례, 최댓값, 단위)
CHARTS = (("요청 수 (서버별)", "line", ("web-01", "web-02", "web-03", "web-04"), 600, ""),
          ("응답 시간", "line", ("p50", "p95", "p99"), 500, "ms"), ("CPU 사용률", "area", ("web", "api", "db"), 100, "%"),
          ("메모리 사용량", "area", ("사용", "캐시"), 64, "GB"), ("네트워크", "area", ("in", "out"), 800, "Mb"),
          ("HTTP 상태 코드", "bar", ("2xx", "3xx", "4xx", "5xx"), 2000, ""), ("응답 시간 분포", "heat", (), 0, ""),
          ("오류 건수", "bar", ("timeout", "5xx"), 40, ""), ("DB 연결 수", "line", ("db-01", "db-02"), 400, ""),
          ("디스크 I/O", "area", ("read", "write"), 200, "MB"), ("대기열 길이", "line", ("작업", "알림"), 100, ""),
          ("캐시 적중률", "line", ("cache-01", "cache-02"), 100, "%"))
SERVERS = ("web-01", "web-02", "web-03", "web-04", "api-01", "api-02", "api-03", "db-01", "db-02", "batch-01", "cache-01",
           "cache-02")
LOGS = (("INFO", "api-01 요청 처리 완료 GET /v1/orders 200 (86ms)"), ("INFO", "batch-01 야간 집계 작업 상태 확인"),
        ("WARN", "web-03 응답 시간이 기준값을 초과했습니다 (p95 412ms)"), ("INFO", "db-01 백업 파일 검증 완료"),
        ("INFO", "web-02 상태 점검 정상"), ("ERROR", "api-02 외부 연동 요청 시간 초과, 재시도 1/3"),
        ("INFO", "api-02 재시도 성공 POST /v1/notify 202"), ("INFO", "cache-01 만료 항목 1,204건 정리"),
        ("WARN", "db-02 복제 지연 2.4초"), ("INFO", "db-02 복제 지연 해소"), ("INFO", "web-01 로그 파일 교체"),
        ("DEBUG", "api-03 연결 풀 크기 조정 40 → 48"))
HOURS = 6


def _noise(seed, i):
    a = math.sin(i * 12.9898 + seed * 78.233) * 43758.5453
    return a - math.floor(a)


def _wave(seed, n, shift, level, swing):
    """0~1 사이의 살아 있는 듯한 곡선 n 점."""
    out = []
    for i in range(shift, shift + n):
        a = math.sin(i * .071 + seed) * .5 + math.sin(i * .19 + seed * 2.3) * .3 + (_noise(seed, i) - .5) * .7
        out.append(min(.97, max(.02, level + a * swing)))
    return out


def _panel(p, x, y, w, h, title):
    p.box(x, y, w, h, PANEL, EDGE, r=3)
    p.text(x + 10, y + 15, title, 12.5, FG, "ko", True, w - 20)


def _chart(v, x, y, w, h, n):
    p = v.p
    title, kind, names, top, unit = CHARTS[n % len(CHARTS)]
    if n >= len(CHARTS):
        title += f" · {('백업 센터', '개발 환경', '검증 환경')[(n // len(CHARTS) - 1) % 3]}"
    _panel(p, x, y, w, h, title)
    px, py = x + 46, y + 32
    legend = bool(names) and h >= 130
    pw, ph = w - 58, h - 32 - (40 if legend else 24)
    if pw < 40 or ph < 24:
        return
    lines = 4 if ph >= 110 else 2
    peak = top or 500
    for i in range(lines + 1):
        gy = py + ph * i / lines
        p.hline(px, gy, pw, GRID)
        val = peak * (lines - i) / lines
        label = f"{val / 1000:g}k" if val >= 1000 else f"{val:g}"
        p.text(x + 4, gy, label + (unit if val else ""), 10.5, DIM, w=38, align="r")
    hours = HOURS if pw >= 330 else 3 if pw >= 170 else 1
    for i in range(hours + 1):
        gx = px + pw * i / hours
        p.vline(min(gx, px + pw - 1), py, ph, GRID)
        hour = 9 + i * HOURS // hours
        p.text(min(max(gx - 20, px - 6), px + pw - 34), py + ph + 10, f"{hour:02d}:00", 10.5, DIM, w=40, align="c")
    count = max(12, min(160, int(pw / 4)))
    if kind == "heat":
        cols, rows = max(6, int(pw / 14)), max(4, int(ph / 12))
        cw, rh = pw / cols, ph / rows
        shades = ("#1d2733", "#203a4f", "#265470", "#2f7390", "#4a9aa3", "#8fc19a", "#d9c96a")
        for c in range(cols):
            mid = .68 + .14 * math.sin((c + v.step) * .23) + (_noise(3, c + v.step) - .5) * .12
            for r in range(rows):
                near = 1 - abs((r + .5) / rows - mid) * 2.6
                val = near + (_noise(r + 11, c + v.step) - .5) * .35
                if val > .06:
                    p.fill(px + c * cw, py + r * rh, cw - 1, rh - 1, shades[min(6, int(val * 7))])
    elif kind == "bar":
        cols = max(6, int(pw / 11))
        bw = pw / cols
        share = (.62, .1, .07, .03) if len(names) == 4 else (.3, .2)
        data = [_wave(n * 7 + k, cols, v.step, .7, .3) for k in range(len(names))]
        for c in range(cols):
            base = py + ph
            for k in range(len(names)):
                bh = ph * data[k][c] * share[k]
                base -= bh
                p.fill(px + c * bw + 1, base, bw - 2, bh, (GREEN, BLUE2, YELLOW, RED)[k] if len(names) == 4 else (ORANGE, RED)[k])
    else:
        for k in range(len(names) - 1, -1, -1):
            if title.startswith("응답"):
                level, swing = (.24, .46, .68)[k], (.08, .14, .22)[k]
            elif kind == "area":
                level, swing = .62 - k * .2, .14
            else:
                level, swing = .66 - k * .13, .16
            data = _wave(n * 7 + k * 3 + 1, count, v.step, level, swing)
            pts = [(px + pw * i / (count - 1), py + ph * (1 - d)) for i, d in enumerate(data)]
            colour = COLOURS[k % len(COLOURS)]
            if kind == "area":
                p.path([(px, py + ph)] + pts + [(px + pw, py + ph)], None, fill="#30" + colour[1:], close=True)
            p.path(pts, colour, 1.2)
    if legend:
        lx = px
        for k, t in enumerate(names):
            tw = p.width(t, 11) + 30
            if lx + tw > x + w - 4:
                break
            colour = (GREEN, BLUE2, YELLOW, RED)[k] if kind == "bar" and len(names) == 4 else \
                (ORANGE, RED)[k] if kind == "bar" else COLOURS[k % len(COLOURS)]
            p.fill(lx, y + h - 13, 12, 3, colour)
            p.text(lx + 17, y + h - 12, t, 11, DIM)
            lx += tw


def _tile(v, x, y, w, h, i):
    p = v.p
    title, value, unit, colour, swing = TILES[i]
    _panel(p, x, y, w, h, title)
    if swing > .1:                                           # 값도 조금씩 흔들린다
        num = float(value.replace(",", ""))
        num *= 1 + (_noise(i, v.step) - .5) * swing * .12 if v.step else 1
        value = f"{num:,.{len(value.split('.')[1]) if '.' in value else 0}f}"
    used = p.text(x + 10, y + 46, value, 26, colour, "ui", True, w - 20)
    p.text(x + 14 + used, y + 50, unit, 12, DIM, w=w - 24 - used)
    if h >= 90 and w >= 70:
        count = max(8, int((w - 20) / 5))
        data = _wave(i * 5 + 2, count, v.step, .5, .15 + swing * .5)
        sy, sh = y + 66, h - 72
        pts = [(x + 10 + (w - 20) * k / (count - 1), sy + sh * (1 - d)) for k, d in enumerate(data)]
        p.path([(x + 10, sy + sh)] + pts + [(x + w - 10, sy + sh)], None, fill="#28" + colour[1:], close=True)
        p.path(pts, colour, 1.1)


def _table(v, x, y, w, h):
    p = v.p
    _panel(p, x, y, w, h, "서버 상태")
    y += 30
    cols = [("서버", 1.3), ("상태", 1.0), ("CPU", 1.5), ("메모리", 1.5), ("디스크", .8), ("가동 시간", 1.1)]
    keep = 6 if w >= 560 else 5 if w >= 460 else 4 if w >= 340 else 2
    cols = cols[:keep]
    unit = (w - 20) / sum(c[1] for c in cols)
    cx = x + 10
    for name, share in cols:
        p.text(cx, y + 11, name, 11.5, DIM, "ko", True, share * unit - 8)
        cx += share * unit
    p.hline(x + 1, y + 23, w - 2, EDGE)
    y += 24
    rows = int((h - 58) // 25)
    for i in range(max(0, rows)):
        kind = SERVERS[i % len(SERVERS)]
        name = kind if i < len(SERVERS) else f"{kind[:-3]}-{int(kind[-2:]) + 4 * (i // len(SERVERS)):02d}"
        cpu = int(18 + _noise(21, i) * 45 + (_noise(i + 30, v.step) - .5) * 8)
        mem = int(35 + _noise(22, i) * 38 + (_noise(i + 60, v.step) - .5) * 4)
        warn = i % len(SERVERS) == 2
        if warn:
            cpu, mem = cpu // 4 + 76, mem // 4 + 66
        cy = y + i * 25 + 12
        cx = x + 10
        for k, (_head, share) in enumerate(cols):
            cw = share * unit - 8
            if k == 0:
                p.text(cx, cy, name, 12, FG, w=cw)
            elif k == 1:
                p.circle(cx + 4, cy, 3.5, YELLOW if warn else GREEN)
                p.text(cx + 14, cy, "주의" if warn else "정상", 12, YELLOW if warn else FG, w=cw - 14)
            elif k in (2, 3):
                val = cpu if k == 2 else mem
                bar = cw - 36
                if bar >= 16:
                    p.fill(cx, cy - 3, bar, 6, "#2a2f36")
                    p.fill(cx, cy - 3, bar * val / 100, 6, YELLOW if val >= 75 else GREEN if k == 2 else BLUE2)
                    p.text(cx + bar + 4, cy, f"{val}%", 11.5, FG, w=32, align="r")
                else:
                    p.text(cx, cy, f"{val}%", 11.5, FG, w=cw)
            elif k == 4:
                p.text(cx, cy, f"{int(31 + _noise(23, i) * 40)}%", 12, FG, w=cw)
            else:
                p.text(cx, cy, f"{int(3 + _noise(24, i) * 140)}일 {int(_noise(25, i) * 23)}시간", 12, DIM, w=cw)
            cx += share * unit
        p.hline(x + 10, cy + 12, w - 20, "#22262c")


def _log(v, x, y, w, h):
    p = v.p
    _panel(p, x, y, w, h, "실시간 로그")
    rows = max(0, int((h - 36) // 19))
    for i in range(rows):
        k = v.step + rows - 1 - i                            # 위가 최신
        level, text = LOGS[k % len(LOGS)]
        t = 15 * 3600 - 420 + k * 5 - rows * 5 + int(_noise(5, k) * 4)
        cy = y + 36 + i * 19
        lx = x + 10
        if w >= 260:
            lx += p.text(lx, cy, f"{t // 3600:02d}:{t // 60 % 60:02d}:{t % 60:02d}", 11.5, DIM, "mono") + 10
        colour = {"WARN": YELLOW, "ERROR": RED, "INFO": GREEN}.get(level, DIM)
        p.text(lx, cy, level, 11.5, colour, "mono", w=min(38, x + w - lx - 8))
        p.text(lx + 46, cy, text, 11.5, "#c3c8cf", "mono", w=x + w - lx - 54)


def _dashboard_page(v, x0, y0, x1, y1):
    p, W, H = v.p, x1 - x0, y1 - y0
    p.fill(x0, y0, W, H, "#111217")
    p.q.save()
    p.q.setClipRect(p.rect(x0, y0, W, H))
    if W >= 700:
        p.fill(x0, y0, 50, H, PANEL)
        p.vline(x0 + 49, y0, H, EDGE)
        if H >= 50:
            p.box(x0 + 12, y0 + 12, 26, 26, ORANGE, r=7)
            p.path([(x0 + 17, y0 + 29), (x0 + 22, y0 + 22), (x0 + 27, y0 + 27), (x0 + 33, y0 + 19)], "#ffffff", 2)
        for i, code in enumerate((0xE721, 0xE80F, 0xE9D2, 0xEA8F, 0xE716, 0xE713)):
            cy = y0 + 76 + i * 44
            if cy + 14 > y1:
                break
            if i == 2:
                p.fill(x0, cy - 17, 3, 34, ORANGE)
            p.glyph(code, x0 + 25, cy, 17, FG if i == 2 else DIM)
        x0 += 50
        W -= 50
    x, w, y = x0 + 10, W - 20, y0
    if H >= 200:
        right = x + w
        if W >= 560:
            for code, t, bw in ((0xE72C, "5초", 78), (0xE823, "지난 6시간", 134)):
                right -= bw
                p.box(right, y + 10, bw, 30, PANEL, "#3a3f47", r=3)
                p.glyph(code, right + 16, y + 25, 13, FG)
                p.text(right + 32, y + 25, t, 12.5, FG, w=bw - 50)
                p.chevron(right + bw - 12, y + 25, DIM)
                right -= 8
        lx = x
        if W >= 460:
            lx += p.text(lx, y + 25, "운영 대시보드  /  ", 14, DIM, w=right - lx)
        p.text(lx, y + 25, v.name, 15, FG, "ko", True, right - lx - 10)
        y += 50
    else:
        y += 8
    gap = 8
    left = y1 - y - gap
    if left >= 200 and w >= 120:
        count = max(1, min(len(TILES), int(w // 190) if w >= 900 else int(w // 140)))
        tw = (w - gap * (count - 1)) / count
        for i in range(count):
            _tile(v, x + i * (tw + gap), y, tw, 104, i)
        y += 104 + gap
    left = y1 - y - gap
    if left < 60 or w < 80:
        p.q.restore()
        return
    bottom = min(420, max(230, left * .34)) if left >= 500 else 0
    area = left - (bottom + gap if bottom else 0)
    rows = max(1, int((area + gap) // 240))
    rh = (area - gap * (rows - 1)) / rows
    k = min(6, int(w // 420)) if w >= 1260 else 2 if w >= 640 else 1
    unit = (w + gap) / 12
    n = 0
    for r in range(rows):
        spans = {1: (12,), 2: ((7, 5), (6, 6))[r % 2], 3: ((6, 3, 3), (4, 4, 4))[min(r, 1)], 4: (3, 3, 3, 3),
                 5: (3, 3, 2, 2, 2), 6: (2,) * 6}[k]
        cx = x
        for span in spans:
            _chart(v, cx, y, span * unit - gap, rh, n)
            cx += span * unit
            n += 1
        y += rh + gap
    if bottom:
        if w >= 1900:
            _table(v, x, y, 5 * unit - gap, bottom)
            _log(v, x + 5 * unit, y, 4 * unit - gap, bottom)
            _chart(v, x + 9 * unit, y, 3 * unit - gap, bottom, n)
        elif w >= 860:
            _table(v, x, y, 7 * unit - gap, bottom)
            _log(v, x + 7 * unit, y, 5 * unit - gap, bottom)
        else:
            _table(v, x, y, w, bottom)
    p.q.restore()


def dashboard(v):
    frame(v, v.name, ("monitor.example.kr", "/d/overview"), _dashboard_page, None)


DRAW = {"lecture": lecture, "offline": offline, "dashboard": dashboard}
STEPS = {"lecture": lambda sec: min(int(sec // 5), (TOTAL - 30 - START) // 5), "dashboard": lambda sec: int(sec // 5)}
