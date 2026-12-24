# -*- coding: utf-8 -*-
"""온라인 교육의 강의 영상: 구간·자막 시간표와 16:9 화면.

화면 안의 좌표는 너비 960 을 기준으로 하고 영상 크기에 맞춰 함께 커지고 작아진다.
"""
from .base import wrap

NAVY, BLUE, AMBER, INK, SUB, LINE = "#14355c", "#1d5fd1", "#f2a81d", "#1c2733", "#66717f", "#dfe4ea"
GREEN, RED = "#2e8b57", "#c9453b"
TEACHER = ("강사 윤서진", "안전보건교육센터")
POSES = 5                       # 강사 사진의 수: teacher_0(말을 멈춘 모습), teacher_1 …(말하는 모습)

# (이름, 사진 위 판서인가, 자막). '+' 로 시작하는 자막에서 항목이 하나 더 나타나고, '!' 에서 정답이 나온다.
SECTIONS = (
    ("학습 목표", True, (
        "안녕하세요. 안전보건교육센터 강사 윤서진입니다.",
        "이번 시간은 3강, 작업장 위험성 평가입니다.",
        "먼저 이번 강의의 학습 목표부터 살펴보겠습니다.",
        "+첫째, 위험성 평가가 왜 필요한지 이해합니다.",
        "법으로 정해진 사업주의 의무이기도 하지만,",
        "우리 모두의 안전을 지키는 가장 기본적인 활동입니다.",
        "+둘째, 작업장의 유해·위험 요인을 스스로 찾아봅니다.",
        "매일 지나치는 곳에도 위험은 숨어 있습니다.",
        "+셋째, 위험의 크기를 판단하는 방법을 익히고",
        "+마지막으로 알맞은 개선 대책을 세워 보겠습니다.",
        "그럼 지금부터 하나씩 시작해 보겠습니다.")),
    ("위험성 평가의 4단계", True, (
        "위험성 평가는 크게 네 단계로 진행됩니다.",
        "+첫 번째는 유해·위험 요인을 파악하는 단계입니다.",
        "현장을 직접 돌아보고 작업자의 이야기를 듣습니다.",
        "아차 사고 사례도 좋은 자료가 됩니다.",
        "+두 번째는 위험성을 결정하는 단계입니다.",
        "사고가 얼마나 자주, 얼마나 크게 날 수 있는지 봅니다.",
        "+세 번째는 감소 대책을 세워서 실행하는 단계입니다.",
        "위험성이 높은 것부터 먼저 개선해야 합니다.",
        "+네 번째는 결과를 기록하고 공유하는 단계입니다.",
        "평가 결과는 작업자 모두가 알 수 있어야 하고",
        "관련 기록은 3년 동안 보존해야 합니다.",
        "한 번으로 끝나는 것이 아니라 계속 반복됩니다.")),
    ("유해·위험 요인의 종류", True, (
        "그렇다면 어떤 것들이 위험 요인이 될까요?",
        "+먼저 기계적 요인입니다. 끼임이나 베임이 대표적이죠.",
        "회전하는 부분에는 반드시 덮개가 있어야 합니다.",
        "+다음은 전기적 요인입니다.",
        "젖은 손으로 콘센트를 만지는 것도 위험합니다.",
        "+화학적 요인에는 유기 용제와 분진, 가스가 있습니다.",
        "환기가 잘 되는지 꼭 확인하시기 바랍니다.",
        "+소음이나 고온 같은 물리적 요인도 빼놓을 수 없고요.",
        "+사무실에서도 반복 작업은 근골격계에 부담을 줍니다.",
        "여러분의 자리에는 어떤 요인이 있는지 떠올려 보세요.")),
    ("현장에서 위험 요인 찾기", False, (
        "이번에는 실제 현장 사진을 함께 보겠습니다.",
        "안전 관리자 두 명이 비계를 점검하고 있습니다.",
        "+먼저 비계의 연결부가 단단히 조여졌는지 봅니다.",
        "느슨하거나 흔들리는 곳이 있으면 바로 알려야 합니다.",
        "+다음으로 안전모입니다. 턱끈까지 매야 합니다.",
        "턱끈이 풀려 있으면 충격을 막아 주지 못합니다.",
        "+그리고 눈에 잘 띄는 반사 조끼를 착용합니다.",
        "어두운 곳일수록 서로를 알아볼 수 있어야 합니다.",
        "+마지막으로 낙하물 방지망에 찢어진 곳이 없는지 살핍니다.",
        "이렇게 사진 한 장에서도 여러 항목을 찾을 수 있습니다.")),
    ("위험성 추정: 빈도 × 강도", False, (
        "위험 요인을 찾았다면 이제 크기를 판단합니다.",
        "가장 널리 쓰는 방법이 빈도와 강도를 곱하는 것입니다.",
        "빈도는 사고가 일어날 가능성을 말하고",
        "강도는 사고가 났을 때 피해의 크기를 말합니다.",
        "+곱한 값이 4 이하이면 낮은 수준으로 봅니다.",
        "+5에서 9까지는 계획을 세워 개선합니다.",
        "+10에서 15까지는 빠른 개선이 필요합니다.",
        "+16 이상이면 즉시 작업을 멈추어야 합니다.",
        "+예를 들어 빈도 3, 강도 4라면 값은 12가 됩니다.",
        "표에서 보시는 것처럼 높음에 해당하지요.",
        "기준은 사업장 사정에 맞게 정할 수 있습니다.")),
    ("개선 대책의 우선순위", True, (
        "개선 대책에는 정해진 우선순위가 있습니다.",
        "+가장 먼저 위험 요인 자체를 없애거나 바꿉니다.",
        "독성이 낮은 세척제로 바꾸는 것이 좋은 예입니다.",
        "+그것이 어렵다면 공학적 대책을 적용합니다.",
        "방호 덮개나 국소 배기 장치가 여기에 해당합니다.",
        "+그다음은 작업 절차와 교육 같은 관리적 대책이고",
        "+개인 보호구는 가장 마지막 수단입니다.",
        "보호구만 지급하고 끝내서는 안 된다는 뜻입니다.",
        "위에 있는 대책일수록 효과가 크고 오래갑니다.",
        "순서를 꼭 기억해 두시기 바랍니다.")),
    ("작업 전 안전 점검", False, (
        "작업을 시작하기 전에 점검하는 습관도 중요합니다.",
        "사진 속 작업자를 기준으로 하나씩 확인해 볼까요?",
        "+안전모는 턱끈까지 바르게 착용하고 있습니다.",
        "+보안경과 장갑도 잘 갖추었네요.",
        "+소매와 옷깃도 말려들지 않게 단정합니다.",
        "+하지만 회전부의 방호문이 열려 있습니다.",
        "+‘점검 중’ 표지도 보이지 않습니다.",
        "다른 사람이 기계를 켜면 끼임 사고로 이어질 수 있습니다.",
        "이런 항목은 바로 평가표에 기록해 주세요.",
        "그리고 담당자와 기한을 정해 개선해야 합니다.")),
    ("확인 문제", True, (
        "지금까지 배운 내용을 문제로 확인해 보겠습니다.",
        "화면의 문제를 잘 읽어 주세요.",
        "+감소 대책 중 가장 먼저 검토할 것은 무엇일까요?",
        "+1번 개인 보호구 지급, 2번 경고 표지 부착,",
        "+3번 유해 요인의 제거와 대체,",
        "+4번 정기 안전 교육 실시입니다.",
        "잠시 생각해 보시기 바랍니다.",
        "앞에서 살펴본 우선순위를 떠올려 보세요.",
        "!정답은 3번, 유해 요인의 제거와 대체입니다.",
        "위험의 원인을 없애는 것이 가장 확실한 방법입니다.",
        "틀리신 분은 앞 내용을 다시 한번 확인해 주세요.",
        "수고하셨습니다. 이상으로 3강을 마치겠습니다.")),
)


def _timeline():
    """구간마다 (시작 초, 길이, [(시작, 자막, 보이는 항목 수, 정답인가)])."""
    out, at = [], 0
    for _title, _board, lines in SECTIONS:
        cues, t, shown, answer = [], 0, 0, False
        for line in lines:
            shown += line[0] == "+"
            answer = answer or line[0] == "!"
            text = line.lstrip("+!")
            cues.append((t, text, shown, answer))
            t += max(4, min(6, round(len(text) / 5.5) + 1))
        out.append((at, t, cues))
        at += t
    return out


TIMELINE = _timeline()
TOTAL = sum(n for _a, n, _c in TIMELINE)


def mmss(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def at(t):
    """영상 t 초의 (구간 번호, 구간 안의 초, 자막, 보이는 항목 수, 정답인가, 정답까지 남은 초)."""
    t %= TOTAL
    i = next(i for i, (a, n, _c) in enumerate(TIMELINE) if t < a + n)
    start, _n, cues = TIMELINE[i]
    e = t - start
    _s, text, shown, answer = [c for c in cues if c[0] <= e][-1]
    reveal = next((c[0] for c in cues if c[3]), None)
    return i, e, text, shown, answer, None if reveal is None or answer else reveal - e


class Stage:
    """영상 칸: 너비 960 기준 좌표를 p 의 좌표로 옮겨 그린다."""

    def __init__(self, p, x, y, w):
        self.p, self.x0, self.y0, self.w = p, x, y, w
        self.k = w / 960
        self.fine = w >= 520            # 잔글씨까지 보일 크기인가

    def at(self, x, y):
        return self.x0 + x * self.k, self.y0 + y * self.k

    def box(self, x, y, w, h, fill=None, line=None, r=0, lw=1.0):
        k = self.k
        self.p.box(*self.at(x, y), w * k, h * k, fill, line, r * k, lw * k)

    def circle(self, x, y, r, fill=None, line=None, lw=1.0):
        self.p.circle(*self.at(x, y), r * self.k, fill, line, lw * self.k)

    def path(self, pts, c, w=2.0, fill=None, close=False):
        self.p.path([self.at(*a) for a in pts], c, w * self.k, fill, close)

    def text(self, x, y, t, size, c=INK, bold=False, w=None, align="l"):
        k = self.k
        return self.p.text(*self.at(x, y), t, size * k, c, "ko", bold, None if w is None else w * k, align) / k

    def width(self, t, size, bold=False):
        return self.p.width(t, size * self.k, "ko", bold) / self.k

    def photo(self, name, x, y, w, h, at=(.5, .5)):
        return self.p.photo(name, *self.at(x, y), w * self.k, h * self.k, at)

    def clip(self, x, y, w, h):
        self.p.q.save()
        self.p.q.setClipRect(self.p.rect(*self.at(x, y), w * self.k, h * self.k))

    def end(self):
        self.p.q.restore()


def _number(s, x, y, n, fill, r=14, size=16):
    s.circle(x, y, r, fill)
    s.text(x - r, y, str(n), size, "#ffffff", True, r * 2, "c")


def _check(s, x, y, c="#ffffff", k=1.0, w=3.0):
    s.path([(x - 7 * k, y), (x - 2 * k, y + 5 * k), (x + 8 * k, y - 6 * k)], c, w * k)


def _board(s, title, part):
    """사진의 빈 벽 위에 얹는 판."""
    s.box(28, 60, 486, 410, "#f5ffffff", r=10)
    s.box(52, 80, 42, 5, AMBER)
    if s.fine:
        s.text(52, 103, part, 13, BLUE, True, 200)
    s.text(52, 133, title, 29, NAVY, True, 440)
    s.box(52, 164, 440, 1.5, LINE)


def _objectives(s, e, shown, answer, left):
    _board(s, "학습 목표", "PART 1")
    rows = (("위험성 평가의 필요성 이해", "산업안전보건법 제36조에 따른 의무"), ("유해·위험 요인 파악", "현장 점검, 작업자 의견, 아차 사고"),
            ("위험성 추정과 결정", "빈도 × 강도에 의한 판단"), ("개선 대책 수립", "우선순위에 따른 감소 대책"))
    for i, (a, b) in enumerate(rows[:shown]):
        y = 205 + i * 68
        s.box(52, y - 27, 440, 58, "#f1f5fb", r=8)
        _number(s, 80, y + 2, i + 1, BLUE, 15, 16)
        s.text(108, y - 9 if s.fine else y + 2, a, 20, INK, True, 374)
        if s.fine:
            s.text(108, y + 16, b, 14, SUB, False, 374)


def _four_steps(s, e, shown, answer, left):
    _board(s, "위험성 평가의 4단계", "PART 2")
    rows = (("유해·위험 요인 파악", "순회 점검 · 설문 · 아차 사고"), ("위험성 결정", "빈도 × 강도, 허용 가능 여부 판단"),
            ("감소 대책 수립·실행", "위험성이 높은 것부터 개선"), ("기록 및 공유", "평가 결과 게시 · 3년 보존"))
    for i, (a, b) in enumerate(rows):
        y = 208 + i * 68
        on = i == shown - 1
        if i < 3:
            s.box(79, y + 18, 2, 34, "#c3d0e0")
        s.box(52, y - 28, 440, 56, NAVY if on else "#f1f5fb", r=8)
        _number(s, 80, y, i + 1, AMBER if on else BLUE if i < shown - 1 else "#9fb0c4", 16, 17)
        s.text(110, y - 10 if s.fine else y, a, 20, "#ffffff" if on else INK, True, 370)
        if s.fine:
            s.text(110, y + 15, b, 14, "#c8d6ea" if on else SUB, False, 370)


def _factors(s, e, shown, answer, left):
    _board(s, "유해·위험 요인의 종류", "PART 3")
    rows = (("기계적", "끼임점, 회전부, 날카로운 면", "끼임·베임"), ("전기적", "누전, 충전부 노출, 정전기", "감전·화재"),
            ("화학적", "유기 용제, 분진, 유해 가스", "중독·질식"), ("물리적", "소음, 진동, 고온·저온", "난청·온열"),
            ("작업 특성", "중량물 취급, 반복 동작", "근골격계"))
    s.box(52, 182, 440, 36, NAVY)
    for x, w, t in ((52, 96, "구분"), (148, 236, "주요 유해·위험 요인"), (384, 108, "재해 유형")):
        s.text(x, 200, t, 15, "#ffffff", True, w, "c")
    for i, (a, b, c) in enumerate(rows):
        y = 218 + i * 47
        new = i == shown - 1
        s.box(52, y, 440, 47, "#fff4d9" if new else "#ffffff")
        s.box(52, y, 96, 47, "#fbe7b5" if new else "#eef3fa")
        s.box(52, y + 46, 440, 1, LINE)
        if i < shown:
            s.text(52, y + 23, a, 16, NAVY, True, 96, "c")
            s.text(160, y + 23, b, 15.5, INK, False, 222)
            s.text(384, y + 23, c, 15, SUB, False, 108, "c")


def _measures(s, e, shown, answer, left):
    _board(s, "개선 대책의 우선순위", "PART 6")
    rows = (("제거·대체", "위험 작업 폐지, 안전한 물질로 변경", "#14355c"), ("공학적 대책", "방호 덮개, 인터록, 국소 배기", "#1f5a99"),
            ("관리적 대책", "작업 절차서, 교육, 표지 부착", "#3f7fc4"), ("개인 보호구", "안전모, 보안경, 방진 마스크", "#7da5d3"))
    s.path([(64, 190), (64, 424)], "#9fb0c4", 5)
    s.path([(54, 420), (64, 436), (74, 420)], None, fill="#9fb0c4", close=True)
    for i, (a, b, c) in enumerate(rows[:shown]):
        x, y = 88 + i * 24, 180 + i * 70
        s.box(x, y, 492 - x, 62, c, r=6)
        _number(s, x + 26, y + 31, i + 1, "#33ffffff", 15, 16)
        s.text(x + 52, y + (21 if s.fine else 31), a, 20, "#ffffff", True, 430 - x)
        if s.fine:
            s.text(x + 52, y + 45, b, 13.5, "#e3ecf7", False, 430 - x)
    if s.fine:
        s.text(40, 452, "효과 큼 → 작음", 11, SUB, False, 120)


def _quiz(s, e, shown, answer, left):
    _board(s, "확인 문제", "QUIZ")
    if shown:
        s.text(52, 192, "위험성 감소 대책 중 가장 먼저", 19, INK, True, 370)
        s.text(52, 220, "검토해야 하는 것은?", 19, INK, True, 370)
    for i, t in enumerate(("개인 보호구 지급", "경고 표지 부착", "유해·위험 요인의 제거·대체", "정기 안전 교육 실시")[:max(0, shown - 1) + (shown > 1)]):
        y = 244 + i * 48
        right = answer and i == 2
        s.box(52, y, 440, 40, "#e5f4ec" if right else "#ffffff", GREEN if right else "#cbd3de", 7, 2 if right else 1)
        _number(s, 76, y + 20, i + 1, GREEN if right else "#8495ab", 12, 14)
        s.text(98, y + 20, t, 17, "#8a94a3" if answer and not right else INK, right, 340)
        if right:
            _check(s, 466, y + 20, GREEN, 1.2, 3)
    if answer:
        s.box(52, 436, 62, 24, GREEN, r=4)
        s.text(52, 448, "정답 ③", 14, "#ffffff", True, 62, "c")
        s.text(124, 448, "원인을 없애는 대책이 가장 우선입니다.", 14, INK, False, 368)
    elif shown >= 4 and left is not None and left <= 10:
        s.circle(462, 205, 27, "#ffffff", AMBER, 5)
        s.text(435, 205, str(left), 23, NAVY, True, 54, "c")


BOARDS = {0: _objectives, 1: _four_steps, 2: _factors, 5: _measures, 7: _quiz}


def _site_photo(s, name, x, y, w):
    h = w * 2 / 3
    if not s.photo(name, x, y, w, h):
        s.box(x, y, w, h, "#d5dae1")
        s.text(x, y + h / 2, "현장 사진", 18, SUB, False, w, "c")


def _site_marks(s, e, shown, answer, left):
    x, y, w = 28, 62, 610
    _site_photo(s, "site1", x, y, w)
    marks = (((.465, .385), "비계 연결부 점검", "조임·흔들림 확인"), ((.275, .27), "안전모 착용", "턱끈까지 단단히 체결"),
             ((.27, .72), "반사 조끼 착용", "서로 잘 보이도록"), ((.585, .62), "낙하물 방지망", "찢어짐·풀림 확인"))
    for i, ((fx, fy), a, b) in enumerate(marks[:shown]):
        mx, my = x + fx * w, y + fy * w * 2 / 3
        s.circle(mx, my, 24 if i == shown - 1 else 19, line=AMBER, lw=3.5)
        _number(s, mx + 17, my - 17, i + 1, RED, 13, 15)
        cy = 80 + i * 60
        _number(s, 672, cy, i + 1, RED, 13, 15)
        s.text(694, cy - 9 if s.fine else cy, a, 17, INK, True, 240)
        if s.fine:
            s.text(694, cy + 15, b, 13.5, SUB, False, 240)
            s.box(660, cy + 31, 272, 1, LINE)


def _site_list(s, e, shown, answer, left):
    _site_photo(s, "site2", 28, 62, 580)
    rows = (("안전모·턱끈 착용", True), ("보안경·장갑 착용", True), ("작업복 소매 단정", True),
            ("회전부 방호문 닫힘", False), ("‘점검 중’ 표지 부착", False))
    s.box(626, 62, 306, 270, "#f5f7fa", LINE, 8)
    s.text(644, 86, "작업 전 점검표", 18, NAVY, True, 272)
    s.box(644, 108, 272, 1.5, "#c8d0da")
    for i, (t, good) in enumerate(rows):
        y = 134 + i * 43
        done = i < shown
        s.box(644, y - 11, 22, 22, (GREEN if good else RED) if done else "#ffffff", None if done else "#aeb8c5", 4, 1.5)
        if done and good:
            _check(s, 655, y)
        elif done:
            s.box(653.5, y - 7, 3.5, 9, "#ffffff")
            s.box(653.5, y + 5, 3.5, 3.5, "#ffffff")
        s.text(676, y, t, 16, INK if done else "#8a94a3", done and not good, 188)
        if done and s.fine:
            s.text(864, y, "양호" if good else "미흡", 13.5, GREEN if good else RED, True, 52, "r")


def _matrix(s, e, shown, answer, left):
    x0, y0, cw, ch = 112, 98, 92, 60
    s.text(x0, 68, "강도 (피해의 크기) →", 15, NAVY, True, cw * 5, "c")
    if s.fine:
        s.text(26, 68, "빈도 ↓", 15, NAVY, True, 80)
    for i, t in enumerate(("아주 낮음", "낮음", "보통", "높음", "아주 높음")):
        s.text(x0 + i * cw, 88, f"{i + 1}  {t}" if s.fine else str(i + 1), 12.5, SUB, False, cw, "c")
        s.text(30, y0 + (4 - i) * ch + 30, f"{i + 1}  {t}" if s.fine else str(i + 1), 12.5, SUB, False, 80, "c")
    bands = ((4, "#a9d8a8", "낮음", "1 ~ 4", "현 상태 유지·교육"), (9, "#f7e08a", "보통", "5 ~ 9", "개선 계획 수립"),
             (15, "#f5ae66", "높음", "10 ~ 15", "신속하게 개선"), (25, "#e5736a", "매우 높음", "16 ~ 25", "즉시 작업 중지"))
    for row in range(5):
        for col in range(5):
            v = (5 - row) * (col + 1)
            n = next(n for n, b in enumerate(bands) if v <= b[0])
            x, y = x0 + col * cw, y0 + row * ch
            s.box(x + 1.5, y + 1.5, cw - 3, ch - 3, bands[n][1] if n < shown else "#e9edf2", r=4)
            s.text(x, y + 30, str(v), 20, INK, True, cw, "c")
    if shown >= 5:
        x, y = x0 + 3 * cw, y0 + 2 * ch              # 빈도 3 × 강도 4
        s.box(x, y, cw, ch, line=NAVY, r=5, lw=5)
    for n, (_top, colour, name, span, act) in enumerate(bands[:shown]):
        y = 100 + n * 56
        s.box(596, y, 14, 46, colour, r=3)
        s.text(620, y + (12 if s.fine else 23), f"{name}  ({span})", 16, INK, True, 164 if y > 270 else 310)
        if s.fine:
            s.text(620, y + 35, act, 14, SUB, False, 164 if y > 270 else 310)
    if shown >= 5:
        s.box(112, 414, 460, 44, "#eef3fa", "#c5d3e6", 6)
        s.text(112, 436, "예)  빈도 3 × 강도 4 = 12  →  높음", 18, NAVY, True, 460, "c")


SLIDES = {3: _site_marks, 4: _matrix, 6: _site_list}


FACE = .735                     # 강사 사진에서 얼굴의 가로 자리


def _pose(t):
    """영상 t 초의 강사 사진. 말하는 동안 몇 초마다 몸짓이 바뀐다."""
    k = (t // 3 * 5 + t // 11) % (POSES * 2 - 1)
    return "teacher_%d" % ((k + 1) // 2)


def _lecturer_inset(s, t, x, y, w, h):
    """강사 사진의 얼굴과 상반신만 잘라 작은 화면에."""
    sw = .34
    sh = sw * h / w * 16 / 9                # 사진에서 잘라 낼 비율
    fw, fh = w / sw, h / sh
    s.clip(x, y, w, h)
    ok = s.photo(_pose(t), x - (FACE - sw / 2) * fw, y, fw, fh)
    s.end()
    if ok:
        s.box(x, y, w, h, line="#aeb8c5", lw=1.5)


def _header(s, title, i, board):
    s.box(0, 0, 960, 42, "#e614355c" if board else NAVY)
    s.box(0, 42, 960, 3, AMBER)
    used = s.text(20, 21, "산업안전보건 교육", 15, "#b9cbe3", False, 200)
    s.box(32 + used, 12, 1.5, 18, "#5c7aa3")
    s.text(46 + used, 21, "03  작업장 위험성 평가", 17, "#ffffff", True, 330)
    if s.fine:
        s.text(600, 21, f"{title}   {i + 1} / {len(SECTIONS)}" if not board else f"{i + 1} / {len(SECTIONS)}",
               14, "#d5e0f0", False, 340, "r")


def _subtitle(s, text):
    lines = wrap(s.p, text, 700 * s.k, 21 * s.k, "ko")[:2]
    w = max(s.width(t, 21) for t in lines) + 30
    h = len(lines) * 29 + 10
    y = 528 - h
    s.box(480 - w / 2, y, w, h, "#c4000000", r=4)
    for n, t in enumerate(lines):
        s.text(0, y + 19.5 + n * 29, t, 21, "#ffffff", False, 960, "c")


def video(p, x, y, w, t):
    """영상 t 초의 화면을 (x, y)에 너비 w(u), 16:9 로 그린다."""
    i, e, sub, shown, answer, left = at(t)
    title, board, _lines = SECTIONS[i]
    s = Stage(p, x, y, w)
    s.clip(0, 0, 960, 540)
    if board:
        s.box(0, 0, 960, 540, "#a9b8bf")
        s.photo(_pose(t), 0, 32, 960, 540)      # 머리가 위쪽 띠에 가리지 않게 조금 내린다
    else:
        s.box(0, 0, 960, 540, "#ffffff")
    if w >= 240:
        (BOARDS if board else SLIDES)[i](s, e, shown, answer, left)
        _header(s, title, i, board)
        if not board:
            _lecturer_inset(s, t, 792, 338, 140, 132)
        elif e < 9 and s.fine:              # 새 구간을 시작할 때의 강사 이름
            s.box(690, 404, 244, 62, "#eb14355c", r=4)
            s.box(690, 404, 6, 62, AMBER)
            s.text(712, 424, TEACHER[0], 20, "#ffffff", True, 214)
            s.text(712, 450, TEACHER[1], 13.5, "#c5d5ec", False, 214)
        if w >= 300:
            _subtitle(s, sub)
    else:
        s.box(0, 0, 960, 64, NAVY)
        s.box(0, 64, 960, 6, AMBER)
        if not board:
            s.box(60, 130, 600, 320, "#dbe3ee")
    s.end()
