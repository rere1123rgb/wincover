# -*- coding: utf-8 -*-
"""메일함과 일정표(같은 사무용 묶음 프로그램)."""
import datetime

from .base import ICONS, caption_buttons, scrollbar, wrap


# ───────────────────────── 공통 ─────────────────────────

BLUE, BLUE_DARK, INK, GREY, LIGHT, LINE, PANE, SEL = (
    "#0f6cbd", "#0c5699", "#242424", "#616161", "#8a8a8a", "#e3e3e3", "#f5f5f5", "#cfe4f8")
DAYS = "월화수목금토일"
RAIL = (("mail", 0xE715), ("calendar", 0xE787), ("people", 0xE716), ("tasks", 0xE9D5))
PEOPLE_COLOURS = ("#8764b8", "#038387", "#c239b3", "#ca5010", "#498205", "#0078d4", "#8e562e", "#5c6bc0", "#a4262c", "#57811b")


def _day(now):
    return datetime.date(now.tm_year, now.tm_mon, now.tm_mday)


def _md(d):
    return f"{d.month}월 {d.day}일 ({DAYS[d.weekday()]})"


def _button(p, x, cy, label, code=None, primary=False, h=32):
    """도구 단추 하나. 너비를 돌려준다."""
    w = p.width(label, 12.5) + (42 if code else 24)
    if primary:
        p.box(x, cy - h / 2, w, h, BLUE, r=4)
    c = "#ffffff" if primary else INK
    if code:
        p.glyph(code, x + 18, cy, 15, c if primary else BLUE)
        p.text(x + 32, cy, label, 12.5, c)
    else:
        p.text(x + 12, cy, label, 12.5, c)
    return w


def _check(p, x, cy, colour, on=True):
    p.box(x, cy - 7, 14, 14, colour if on else "#ffffff", colour, r=3, lw=1.4)
    if on:
        p.path([(x + 3, cy), (x + 6, cy + 3), (x + 11, cy - 3)], "#ffffff", 1.5)


def _frame(v, kind, search, below=0):
    """제목 줄과 왼쪽 아이콘 띠. 내용 영역 (x, y)를 돌려준다."""
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, PANE)
    y = 0
    if v.caption:
        p.fill(0, 0, W, 48, BLUE)
        right = W - caption_buttons(v, 48, "#ffffff")
        if W >= 560:
            p.circle(right - 24, 24, 13, "#cfe4f8")
            p.text(right - 37, 24, "지훈", 10.5, BLUE_DARK, "ko", True, 26, "c")
            right -= 48
            p.glyph(0xE713, right - 14, 24, 15, "#ffffff")
            p.glyph(0xEA8F, right - 50, 24, 15, "#ffffff")
            right -= 72
        x = 8
        if right - x >= 40:
            p.glyph(dict(RAIL)[kind], x + 16, 24, 18, "#ffffff")
            x += 40
        sw = min(480, W * .36)
        sx = (W - sw) / 2
        if W >= 760:
            sx = min(max(sx, x + min(p.width(v.name, 13, bold=True), 240) + 20), right - sw - 8)
        if W >= 620 and sx - x >= 60 and sx + sw <= right:
            p.text(x, 24, v.name, 13, "#ffffff", bold=True, w=sx - x - 16)
            p.box(sx, 9, sw, 30, "#ffffff", r=5)
            p.glyph(0xE721, sx + 18, 24, 13, BLUE)
            p.text(sx + 34, 24, search, 12.5, GREY, w=sw - 44)
        else:
            p.text(x, 24, v.name, 13, "#ffffff", bold=True, w=right - x - 8)
        y = 48
    x = 0
    if W >= 520 and H - y >= 80:
        x = 48
        p.fill(0, y, 48, H - y, "#ebebeb")
        p.vline(47, y, H - y, LINE)
        for i, (name, code) in enumerate(RAIL):
            cy = y + 28 + i * 48
            if cy + 20 > H:
                break
            on = name == kind
            if on:
                p.box(6, cy - 18, 36, 36, "#ffffff", r=5)
                p.box(1, cy - 10, 3, 20, BLUE, r=1.5)
            p.glyph(code, 24, cy, 19, BLUE if on else GREY)
        if H - y >= 320:
            p.glyph(0xE710, 24, H - below - 28, 17, GREY)
    return x, y


# ───────────────────────── 메일 ─────────────────────────

COMMANDS = (("삭제", 0xE74D), ("보관", 0xE7B8), ("이동", 0xE8DE), None, ("회신", 0xE97A), ("전체 회신", 0xE8C2), ("전달", 0xE89C),
            None, ("읽음/읽지 않음", 0xE8C3), ("플래그", 0xE7C1), ("규칙", 0xE71C))
FOLDERS = (("즐겨찾기", None, "", 0), ("받은 편지함", 0xE715, "12", 1), ("보낸 편지함", 0xE724, "", 1), ("임시 보관함", 0xE70F, "3", 1),
           ("jihoon@corp.example.kr", None, "", 0), ("받은 편지함", 0xE715, "12", 1), ("임시 보관함", 0xE70F, "3", 1),
           ("보낸 편지함", 0xE724, "", 1), ("지운 편지함", 0xE74D, "", 1), ("정크 메일", 0xE7BA, "2", 1), ("보관", 0xE7B8, "", 1),
           ("프로젝트", 0xE8B7, "4", 1), ("업무 시스템 개선", 0xE8B7, "1", 2), ("사무환경 정비", 0xE8B7, "", 2),
           ("총무", 0xE8B7, "", 1), ("비품·자산", 0xE8B7, "", 2), ("시설 점검", 0xE8B7, "", 2), ("회의록", 0xE8B7, "", 1),
           ("거래처", 0xE8B7, "2", 1), ("견적서", 0xE8B7, "", 2), ("계약 서류", 0xE8B7, "", 2), ("교육", 0xE8B7, "", 1),
           ("인사·급여", 0xE8B7, "", 1), ("공지 사항", 0xE8B7, "", 1), ("지난 연도 자료", 0xE8B7, "", 1), ("참고 자료", 0xE8B7, "", 1),
           ("검색 폴더", 0xE721, "", 1))
# (보낸 사람, 제목, 미리 보기, 첨부)
MAILS = (
    ("김민수 과장", "[요청] 주간 업무 보고 취합 안내", "안녕하세요. 이번 주 업무 보고를 금요일 오전까지 보내 주시기 바랍니다.", True),
    ("이서연 대리", "{달}월 비품 신청 내역 확인 부탁드립니다", "팀별로 접수된 비품 신청 내역을 정리하여 공유드립니다. 확인 후 회신", True),
    ("총무팀", "[안내] 사무실 소방 시설 정기 점검 일정", "다음 주 중 전 층 소방 시설 점검이 예정되어 있어 안내드립니다.", False),
    ("박지훈 팀장", "RE: 업무 시스템 개선 일정 검토", "일정은 제안해 주신 대로 진행하시죠. 다만 2단계 시험 기간은 한 주 정도", False),
    ("최유진 주임", "회의실 예약 시스템 사용 방법 공유", "새 예약 화면 사용 방법을 간단히 정리했습니다. 참고 부탁드립니다.", True),
    ("정하늘 사원", "교육 참석 명단 회신드립니다", "요청하신 하반기 직무 교육 참석 명단을 첨부와 같이 회신드립니다.", True),
    ("경영관리팀", "분기 예산 집행 현황 제출 요청", "부서별 예산 집행 현황을 첨부 서식에 작성하여 제출해 주시기 바랍니다.", True),
    ("한지원 과장", "거래처 견적서 3건 비교 검토", "업체별 견적 조건을 표로 정리했습니다. 납기와 유지 보수 항목을 함께", True),
    ("오현석 대리", "공용 폴더 정리 관련 협조 요청", "용량 확보를 위해 3년이 지난 자료는 보관 폴더로 이동해 주세요.", False),
    ("인사팀", "[공지] 연차 사용 계획서 제출 안내", "연차 사용 계획서를 기한 내에 제출해 주시기 바랍니다.", True),
    ("윤서준 주임", "프린터 토너 교체 및 재고 현황", "2층 복합기 토너를 교체했습니다. 남은 재고는 흑백 2개입니다.", False),
    ("강다은 사원", "월간 점검표 누락 항목 보완본", "지적해 주신 누락 항목 두 건을 보완하여 다시 보내드립니다.", True),
    ("임도현 차장", "회의록 공유 - 사무환경 정비 2차 회의", "어제 회의 내용을 정리했습니다. 담당자별 후속 조치를 확인해 주세요.", True),
    ("신예진 대리", "RE: 납품 일정 변경 문의", "업체에 확인한 결과 다음 주 화요일 오전 납품이 가능하다고 합니다.", False),
    ("운영지원팀", "보안 교육 이수 여부 확인 요청", "아직 이수하지 않으신 분은 이번 달 안에 이수해 주시기 바랍니다.", False),
    ("송민재 과장", "출장비 정산 서류 보완 요청", "영수증 1건이 누락되어 있습니다. 확인 후 추가 첨부 부탁드립니다.", False),
    ("김민수 과장", "FW: 업무 매뉴얼 개정안 의견 수렴", "3장과 5장이 크게 바뀌었습니다. 의견 있으시면 이번 주까지 주세요.", True),
    ("조은별 주임", "방문객 좌석 배치안 확인 부탁드립니다", "오후 방문 일정에 맞춰 좌석 배치안을 두 가지로 준비했습니다.", True),
    ("이서연 대리", "명함 신청 접수 마감 안내", "이번 차수 명함 신청은 오늘 오후 5시에 마감합니다.", False),
    ("총무팀", "[안내] 주차 구역 재배정 및 등록 갱신", "주차 구역 재배정에 따라 차량 등록 갱신이 필요합니다.", True),
    ("배성민 사원", "자산 관리 대장 최신화 결과", "실물 확인 결과를 반영해 대장을 갱신했습니다. 차이 3건은 별도 표기", True),
    ("박지훈 팀장", "다음 주 팀 일정 조정", "수요일 주간 회의를 오전 10시에서 오후 2시로 옮기겠습니다.", False),
    ("최유진 주임", "소모품 구매 품의 결재 요청", "A4 용지 외 6개 품목 구매 품의를 올렸습니다. 결재 부탁드립니다.", True),
    ("한지원 과장", "RE: 유지 보수 계약 갱신 검토", "기존 조건과 동일하게 갱신하되 점검 주기만 분기 1회로 조정하면", False),
    ("정하늘 사원", "우편물 발송 목록 정리본", "이번 주 발송분 목록입니다. 등기 4건은 내일 오전에 접수하겠습니다.", True),
    ("재무팀", "법인 비용 처리 마감일 안내", "월말 마감에 따라 비용 처리 요청은 28일까지 등록해 주시기 바랍니다.", False),
    ("오현석 대리", "네트워크 장비 교체 작업 사전 안내", "토요일 오전 9시부터 2시간 동안 사내망 접속이 원활하지 않을 수", False),
    ("윤서준 주임", "RE: 파일 이름 규칙 정리안", "날짜_부서_문서명 형식으로 통일하는 방안에 동의합니다.", False),
    ("강다은 사원", "간담회 참석 인원 확인 요청", "장소 예약을 위해 참석 여부를 내일까지 알려 주시기 바랍니다.", False),
    ("임도현 차장", "업무 처리 현황 1차 검토 의견", "전반적으로 잘 정리되었습니다. 표 2의 기준일만 통일해 주세요.", True),
    ("신예진 대리", "신규 서식 배포 안내문 초안", "배포 전에 문구를 한 번 확인해 주시면 감사하겠습니다.", True),
    ("인사팀", "[안내] 건강한 근무 환경 만들기 캠페인", "점심시간 소등과 정시 퇴근의 날 운영에 협조 부탁드립니다.", False),
    ("송민재 과장", "창고 재고 실사 일정 공유", "이번 실사는 2인 1조로 진행합니다. 조 편성표를 확인해 주세요.", True),
    ("조은별 주임", "회의실 화면 케이블 교체 완료", "대회의실과 소회의실 A의 케이블을 모두 교체하였습니다.", False),
    ("배성민 사원", "업무용 모니터 추가 신청 건", "신규 인원 좌석에 모니터 1대 추가가 필요하여 신청드립니다.", False),
    ("운영지원팀", "백업 상태 점검 결과 보고", "전체 작업이 정상 완료되었습니다. 상세 기록은 첨부를 참고하세요.", True),
    ("김민수 과장", "RE: 협력 업체 방문 일정 확인", "14시에 방문 예정입니다. 1층에서 맞이해 주시면 됩니다.", False),
    ("경영관리팀", "다음 분기 사업 계획 작성 지침", "작성 지침과 서식을 보내드립니다. 부서 초안은 다음 달 8일까지", True),
    ("이서연 대리", "사무용품 및 업무 수첩 배부", "각 팀 대표 한 분씩 3층 창고 앞에서 수령해 주시기 바랍니다.", False),
    ("총무팀", "정수기 필터 교체 및 탕비실 정리", "내일 오전 필터 교체 기사님이 방문합니다.", False),
    ("최유진 주임", "전화 응대 안내 문구 변경", "휴일 근무 안내 문구를 반영했습니다. 확인 부탁드립니다.", False),
    ("박지훈 팀장", "보고 자료 표지 양식 통일", "앞으로 외부 공유 자료는 첨부한 표지 양식을 사용해 주세요.", True),
    ("정하늘 사원", "교육 만족도 설문 결과 정리", "응답 42건을 정리했습니다. 실습 시간 확대 의견이 가장 많았습니다.", True),
    ("재무팀", "세금 계산서 수취 확인 요청", "지난달 거래 중 2건의 계산서가 확인되지 않아 문의드립니다.", False),
    ("한지원 과장", "계약 서류 원본 회수 안내", "날인이 끝난 계약서 원본은 총무팀 보관함에 넣어 주세요.", False),
)
TODAY_TIMES = ("오전 10:42", "오전 10:24", "오전 9:58", "오전 9:31", "오전 9:07", "오전 8:46", "오전 8:30", "오전 8:12")
LATE_TIMES = ("오후 5:48", "오후 4:55", "오후 4:10", "오후 3:26", "오후 2:40", "오후 1:17", "오전 11:35", "오전 10:02", "오전 9:14")
OPEN = 1        # 읽고 있는 메일
ATTACHED = "{달}월_비품_신청_내역.xlsx"
BODY = (
    "안녕하세요, 총무팀 이서연 대리입니다.",
    "{달}월 팀별 비품 신청 내역을 아래와 같이 정리하여 공유드립니다. 신청 수량과 품목을 확인하시고, 수정이 필요한 부분이 있으면 "
    "이번 주 금요일 오후 3시까지 회신해 주시기 바랍니다. 기한 이후에 접수되는 건은 다음 달 신청분으로 처리됩니다.",
    "[표]",
    "재고가 남아 있는 품목(클리어 파일, 접착 메모지 등)은 창고 보유분을 먼저 지급해 드릴 예정입니다. 필요하신 분은 "
    "총무팀으로 말씀해 주세요. 상세 품목별 내역은 첨부 파일의 두 번째 시트에 정리해 두었습니다.",
    "아울러 노후 사무 기기 교체 희망 건도 함께 접수하고 있으니, 해당 사항이 있는 팀은 비고란에 적어 주시면 검토하겠습니다.",
    "바쁘시겠지만 확인 부탁드립니다. 감사합니다.",
)
TABLE = (("팀", "신청 품목", "건수", "금액(원)"), ("운영지원팀", "복사용지, 토너 외", "14", "486,500"), ("경영관리팀", "결재판, 파일 외", "9", "172,300"),
         ("인사팀", "서류 봉투, 라벨 외", "7", "98,700"), ("재무팀", "문서 보관 상자 외", "11", "215,400"), ("합계", "", "41", "972,900"))
OLD_BODIES = (
    "확인했습니다. 팀 내 신청분을 취합하여 첨부 서식으로 보내드리겠습니다. 복사용지는 지난달보다 두 상자 더 필요합니다.",
    "팀별 비품 신청을 이번 주까지 접수합니다. 서식에 품목, 수량, 사용 목적을 적어 회신해 주시기 바랍니다.",
    "지난달 신청분은 모두 지급 완료되었습니다. 누락된 품목이 있으면 총무팀으로 알려 주세요.",
    "창고 재고를 확인해 보니 파일류는 여유가 있습니다. 구매 전에 보유분을 먼저 사용하는 것이 좋겠습니다.",
    "네, 말씀하신 대로 반영하겠습니다. 수정본은 내일 오전 중에 다시 공유드리겠습니다.",
)
OLD_FROM = ("박지훈 팀장", "이서연 대리", "총무팀", "김민수 과장", "최유진 주임")


def _initials(p, cx, cy, name, r=16):
    who = name.split()[0]
    short = who[-2:] if len(name.split()) > 1 else who[:2]
    p.circle(cx, cy, r, PEOPLE_COLOURS[sum(map(ord, who)) % len(PEOPLE_COLOURS)])
    p.text(cx - r, cy, short, r * .7, "#ffffff", "ko", True, r * 2, "c")


def _messages(today, n):
    """[(묶음 이름) 또는 (번호, 시각)] n 줄. 주말에는 메일이 적다."""
    rows, k, day = [], 0, today
    monday = today - datetime.timedelta(days=today.weekday())
    group = None
    while len(rows) < n:
        ago = (today - day).days
        name = ("오늘" if ago == 0 else "어제" if ago == 1 else "이번 주" if day >= monday else
                "지난 주" if day >= monday - datetime.timedelta(days=7) else "이전")
        count = (1 if day.weekday() >= 5 else (7 if ago == 0 else 6 if ago == 1 else 4 + day.day % 3))
        if day.weekday() >= 5 and ago == 0:
            count = 2
        if name != group:
            group = name
            rows.append(name)
        for i in range(count):
            when = (TODAY_TIMES[i] if ago == 0 else LATE_TIMES[(i + (0 if ago == 1 else day.day % 3)) % len(LATE_TIMES)]
                    if ago == 1 else f"{day.month}/{day.day} ({DAYS[day.weekday()]})")
            rows.append((k, when))
            k += 1
        day -= datetime.timedelta(days=1)
    return rows


def _commands(v, x, y, w):
    p = v.p
    p.box(x, y, w, 44, "#ffffff", r=6)
    cy, cx, end = y + 22, x + 8, x + w - 8
    if w >= 110:
        cx += _button(p, cx, cy, "새 메일", 0xE70F, True) + 10
    for item in COMMANDS:
        if item is None:
            if cx + 40 < end:
                p.vline(cx + 3, cy - 12, 24, LINE)
                cx += 10
            continue
        bw = p.width(item[0], 12.5) + 42
        if cx + bw > end - 30:
            if cx + 30 <= end:
                p.glyph(0xE712, cx + 15, cy, 15, GREY)
            break
        cx += _button(p, cx, cy, *item) + 2


def _folders(v, x, y, w, h):
    p = v.p
    cy = y + 16
    for i, (name, code, count, level) in enumerate(FOLDERS):
        if cy + 14 > y + h:
            break
        if code is None:
            p.chevron(x + 14, cy, GREY)
            p.text(x + 26, cy, name, 12, INK, bold=True, w=w - 34)
        else:
            on = i == 1 or i == 5
            if on:
                p.box(x + 6, cy - 14, w - 12, 28, SEL, r=4)
            indent = x + 26 + (level - 1) * 16
            p.glyph(code, indent + 8, cy, 14, BLUE if on else GREY)
            cw = p.width(count, 11.5, bold=True) if count else 0
            p.text(indent + 24, cy, name, 12.5, INK, bold=on, w=x + w - indent - 38 - cw)
            if count:
                p.text(x + w - 16 - cw, cy, count, 11.5, BLUE, bold=True)
        cy += 30


def _list(v, x, y, w, h, opened):
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    if h < 44 or w < 60:
        return
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    tx = x + 12
    used = p.text(tx, y + 22, "중요", 14, INK, bold=True, w=w - 20)
    p.box(tx, y + 36, used, 3, BLUE, r=1.5)
    if w >= 150:
        p.text(tx + used + 20, y + 22, "기타", 14, GREY)
    if w >= 240:
        p.glyph(0xE71C, x + w - 22, y + 22, 14, GREY)
        p.glyph(0xE8CB, x + w - 54, y + 22, 14, GREY)
    p.hline(x, y + 39, w, LINE)
    cy, bottom = y + 40, y + h
    bar = 8 if w >= 240 else 0
    rows = _messages(_day(v.now), int(h / 62) + 3)
    avatar = w >= 260
    for row in rows:
        if cy >= bottom:
            break
        if isinstance(row, str):
            p.fill(x, cy, w - bar, 28, "#fafafa")
            p.chevron(x + 14, cy + 14, GREY)
            p.text(x + 26, cy + 14, row, 12, INK, bold=True, w=w - 36)
            p.hline(x, cy + 27, w - bar, LINE)
            cy += 28
            continue
        k, when = row
        who, subject, preview, clip = MAILS[k % len(MAILS)]
        subject = _month(v, subject)
        unread = k in (0, 2, 3, 6, 9, 14, 17) or k % 13 == 11
        sel = opened and k == OPEN
        if sel:
            p.fill(x, cy, w - bar, 68, SEL)
        if unread:
            p.fill(x, cy, 3, 68, BLUE)
        lx = x + 12
        if avatar:
            _initials(p, x + 28, cy + 22, who)
            lx = x + 52
        room = x + w - bar - 10 - lx
        tw = p.width(when, 11.5)
        p.text(lx, cy + 15, who, 13.5, INK, bold=unread, w=room - (26 if clip else 6))
        if clip and room > 80:
            p.glyph(0xE723, lx + room - 8, cy + 15, 12, GREY)
        sw = room - tw - 10 if room > tw + 60 else room
        p.text(lx, cy + 35, subject, 12.5, BLUE_DARK if unread else INK, bold=unread, w=sw)
        if sw < room:
            p.text(lx + room - tw, cy + 35, when, 11.5, BLUE if unread else GREY, bold=unread)
        p.text(lx, cy + 54, preview, 12, GREY, w=room)
        p.hline(x, cy + 67, w - bar, "#ececec")
        cy += 68
    p.q.restore()
    if bar:
        scrollbar(p, x + w - 8, y + 40, h - 44, .12, 0, "#ffffff", "#c4c4c4", 8, False)


def _file_chip(p, x, y, w, name, size, colour, letter):
    p.box(x, y, w, 46, "#ffffff", "#d6d6d6", r=4)
    p.box(x + 10, y + 9, 24, 28, colour, r=3)
    p.text(x + 10, y + 23, letter, 13, "#ffffff", bold=True, w=24, align="c")
    p.text(x + 42, y + 15, name, 12, INK, w=w - 64)
    p.text(x + 42, y + 32, size, 11, GREY, w=w - 64)
    p.chevron(x + w - 12, y + 23, GREY)


def _table(p, x, y, w, bottom):
    """본문 속 표. 그린 높이를 돌려준다."""
    cols = (.22, .42, .13, .23)
    cy = y
    for i, row in enumerate(TABLE):
        if cy + 27 > bottom:
            break
        head, total = i == 0, i == len(TABLE) - 1
        p.fill(x, cy, w, 27, "#deebf7" if head else "#f3f3f3" if total else "#ffffff")
        cx = x
        for k, t in enumerate(row):
            cw = w * cols[k]
            align = "c" if head else "r" if k >= 2 else "l"
            p.text(cx + 8, cy + 13.5, t, 12.5, INK, "ko", head or total, cw - 16, align)
            p.vline(cx, cy, 27, "#b4b4b4")
            cx += cw
        p.vline(x + w, cy, 27, "#b4b4b4")
        p.hline(x, cy, w, "#b4b4b4")
        cy += 27
    if cy > y:
        p.hline(x, cy, w, "#b4b4b4")
    return cy - y


def _paragraph(p, x, y, w, t, bottom, c=INK):
    for line in wrap(p, t, w, 13.5, "ko"):
        if y + 22 > bottom:
            return bottom
        p.text(x, y + 11, line, 13.5, c, "ko", w=w)
        y += 22
    return y


def _month(v, t):
    return t.replace("{달}", str(v.now.tm_mon))


def _reading(v, x, y, w, h):
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    if w < 80 or h < 60:
        return
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    pad = 24 if w >= 480 else 12
    lx, room, bottom = x + pad, w - pad * 2 - 8, y + h - 8
    subject = _month(v, MAILS[OPEN][1])
    cy = y + 14
    for line in wrap(p, subject, room, 19, bold=True)[:2]:
        p.text(lx, cy + 13, line, 19, INK, bold=True, w=room)
        cy += 27
    cy += 10
    today = _day(v.now)
    stamp = f"{today:%Y-%m-%d} ({DAYS[today.weekday()]}) {TODAY_TIMES[OPEN]}"
    _initials(p, lx + 20, cy + 22, MAILS[OPEN][0], 20)
    tx = lx + 50
    tw = room - 50
    icons = 120 if w >= 520 else 0
    p.text(tx, cy + 8, "이서연 대리 <seoyeon@corp.example.kr>", 13.5, INK, bold=True, w=tw - icons)
    for i, code in enumerate((0xE97A, 0xE8C2, 0xE89C, 0xE712) if icons else ()):
        p.glyph(code, x + w - pad - 100 + i * 30, cy + 10, 15, BLUE)
    p.text(tx, cy + 29, "받는 사람:  전 직원", 12, GREY, w=tw)
    p.text(tx, cy + 47, "참조:  박지훈 팀장; 김민수 과장", 12, GREY, w=tw - (p.width(stamp, 12) + 16 if w >= 520 else 0))
    if w >= 520:
        p.text(x + w - pad - p.width(stamp, 12), cy + 47, stamp, 12, GREY)
    cy += 66
    cw = min(260, room)
    cx = lx
    for name, size, colour, letter in ((_month(v, ATTACHED), "48 KB", "#107c41", "X"), ("비품_신청_안내.docx", "26 KB",
                                       "#185abd", "W")):
        if cx + cw > lx + room:
            cx, cy = lx, cy + 52
        if cy + 46 > bottom:
            break
        _file_chip(p, cx, cy, cw, name, size, colour, letter)
        cx += cw + 8
    cy += 58
    p.hline(lx, cy, room, LINE)
    cy += 16
    body = min(room, 760)
    for part in BODY:
        if cy >= bottom:
            break
        part = _month(v, part)
        if part == "[표]":
            cy += _table(p, lx, cy, min(body, 620), bottom) + 16
        else:
            cy = _paragraph(p, lx, cy, body, part, bottom) + 14
    # 서명
    if cy + 70 <= bottom:
        p.hline(lx, cy + 4, 180, "#bdbdbd")
        p.text(lx, cy + 24, "이서연  |  대리", 13, INK, "ko", True, body)
        p.text(lx, cy + 46, "운영지원본부 총무팀", 12.5, GREY, "ko", w=body)
        p.text(lx, cy + 66, "자산·비품 관리 담당", 12.5, GREY, "ko", w=body)
        cy += 92
    if cy + 34 <= bottom:
        bx = lx
        for label, code in (("회신", 0xE97A), ("전체 회신", 0xE8C2), ("전달", 0xE89C)):
            bw = p.width(label, 12.5) + 42
            if bx + bw > lx + room:
                break
            p.box(bx, cy, bw, 32, line="#c7c7c7", r=4)
            _button(p, bx, cy + 16, label, code)
            bx += bw + 8
        cy += 58
    # 지난 대화
    for i in range(int(h / 90) + 1):
        if cy + 60 > bottom:
            break
        who = OLD_FROM[i % len(OLD_FROM)]
        d = today - datetime.timedelta(days=i + 1 + i // 3 * 2)
        p.hline(lx, cy, room, LINE)
        _initials(p, lx + 14, cy + 24, who, 14)
        p.text(lx + 38, cy + 16, who, 13, INK, bold=True, w=room - 38)
        p.text(lx + 38, cy + 34, f"{_md(d)} {LATE_TIMES[i % len(LATE_TIMES)]}", 11.5, GREY, w=room - 38)
        cy = _paragraph(p, lx + 38, cy + 48, body - 38, OLD_BODIES[i % len(OLD_BODIES)], bottom, "#424242") + 16
    p.q.restore()


SHEET = (("번호", 56), ("팀", 110), ("품목", 170), ("규격", 120), ("수량", 64), ("단가", 90), ("금액", 100), ("신청자", 90), ("비고", 220))
GOODS = (("복사용지 A4", "80g 2500매", 24500), ("토너 카트리지", "흑백 표준", 68000), ("결재판", "A4", 4200), ("클리어 파일", "20매입", 3500),
         ("볼펜 흑색", "12자루", 6000), ("접착 메모지", "76×76", 5400), ("서류 봉투", "100매", 8900), ("라벨 용지", "24칸 100매", 12800),
         ("문서 보관 상자", "대", 6700), ("보드 마커", "흑·적·청", 3900), ("무선 마우스", "저소음", 18900), ("멀티탭", "6구 3m", 16500),
         ("제본 표지", "100매", 11200))
APPLICANTS = ("김민수", "이서연", "박지훈", "최유진", "정하늘", "한지원", "오현석", "윤서준", "강다은", "임도현", "신예진")
NOTES = ("", "", "재고 우선 지급", "", "", "월초 필요", "", "교체 요청", "")


def _preview(v, x, y, w, h):
    """아주 넓은 창: 첨부 파일 미리 보기."""
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    p.box(x + 16, y + 10, 22, 26, "#107c41", r=3)
    p.text(x + 16, y + 23, "X", 12, "#ffffff", bold=True, w=22, align="c")
    p.text(x + 48, y + 23, _month(v, ATTACHED) + "  -  미리 보기", 13, INK, bold=True, w=w - 260)
    bx = x + w - 200
    bx += _button(p, bx, y + 23, "다운로드", 0xE896) + 8
    _button(p, bx, y + 23, "닫기", 0xE8BB)
    p.hline(x, y + 45, w, LINE)
    tx, ty, tw, bottom = x + 16, y + 58, w - 32, y + h - 44
    scale = tw / sum(c for _, c in SHEET)
    for r in range(int((bottom - ty) / 26)):
        cy = ty + r * 26
        item, spec, price = GOODS[r * 5 % len(GOODS)]
        qty = 1 + (r * 7 + 3) % 12
        row = ([t for t, _ in SHEET] if r == 0 else
               [str(r), TABLE[1 + (r - 1) % 4][0], item, spec, str(qty), f"{price:,}", f"{price * qty:,}",
                APPLICANTS[r * 3 % len(APPLICANTS)], NOTES[r % len(NOTES)]])
        if r == 0:
            p.fill(tx, cy, tw, 26, "#deebf7")
        cx = tx
        for k, t in enumerate(row):
            cw = SHEET[k][1] * scale
            align = "c" if r == 0 or k == 0 else "r" if k in (4, 5, 6) else "l"
            p.text(cx + 8, cy + 13, t, 12.5, INK, "ko", r == 0, cw - 16, align)
            p.vline(cx, cy, 26, "#d0d0d0")
            cx += cw
        p.vline(tx + tw, cy, 26, "#d0d0d0")
        p.hline(tx, cy, tw, "#d0d0d0")
        p.hline(tx, cy + 26, tw, "#d0d0d0")
    p.hline(x, y + h - 34, w, LINE)
    tx = x + 16
    for i, name in enumerate(("신청 요약", "품목별 내역", "재고 현황")):
        used = p.text(tx, y + h - 17, name, 12, INK if i == 1 else GREY, bold=i == 1)
        if i == 1:
            p.box(tx, y + h - 6, used, 3, "#107c41", r=1.5)
        tx += used + 28
    p.q.restore()


def _side(v, x, y, w, h):
    """넓은 창의 오른쪽 칸: 작은 달력, 오늘 일정, 할 일."""
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    today = _day(v.now)
    cy = y + 10 + _mini_month(v, x + 12, y + 10, w - 24) + 12
    p.hline(x, cy, w, LINE)
    cy += 20
    p.text(x + 16, cy, f"오늘 · {_md(today)}", 13, INK, bold=True, w=w - 32)
    cy += 22
    for start, end, title, place, cat in _day_events(today, 5):
        if cy + 40 > y + h:
            break
        p.box(x + 16, cy, 3, 36, CATS[cat][0], r=1.5)
        p.text(x + 28, cy + 10, title, 12.5, INK, w=w - 40)
        p.text(x + 28, cy + 28, f"{start} - {end}  {place}", 11.5, GREY, w=w - 40)
        cy += 46
    cy += 10
    if cy + 60 <= y + h:
        p.hline(x, cy, w, LINE)
        p.text(x + 16, cy + 20, "할 일", 13, INK, bold=True)
        cy += 44
        i = 0
        while cy + 14 <= y + h:
            done = i % 5 == 3
            p.circle(x + 23, cy, 7, BLUE if done else None, BLUE if done else LIGHT)
            if done:
                p.path([(x + 20, cy), (x + 22, cy + 2.5), (x + 26, cy - 2.5)], "#ffffff", 1.3)
            p.text(x + 38, cy, TASKS[i % len(TASKS)], 12.5, LIGHT if done else INK, w=w - 50)
            cy += 30
            i += 1
            if i >= len(TASKS):
                break
    p.q.restore()


TASKS = ("주간 업무 보고 작성", "비품 신청 내역 회신", "회의실 예약 확인", "월간 점검표 결재 올리기", "견적 비교표 정리",
         "교육 참석 명단 갱신", "자산 대장 최신화", "우편물 발송 접수", "공용 폴더 정리", "출장비 정산 서류 제출",
         "회의록 공유", "토너 재고 확인", "업무 매뉴얼 의견 회신", "연차 계획서 제출", "보안 교육 이수", "방문 좌석 배치",
         "계약서 원본 보관", "서식 배포 안내", "백업 결과 확인", "예산 집행 현황 입력")


def mail(v):
    p, W, H = v.p, v.W, v.H
    low = 26 if H - (48 if v.caption else 0) >= 200 else 0
    x0, y0 = _frame(v, "mail", "메일, 사람, 파일 검색", low)
    status = H - low
    y, g = y0, 6 if W >= 600 else 0
    if status - y >= 150:
        _commands(v, x0 + g, y + g, W - x0 - g * 2)
        y += 44 + g
    y += g
    h = status - y - g
    x, right = x0, W - g
    if W >= 960 and h > 80:
        fw = 224
        _folders(v, x, y, fw, h)
        x += fw
    else:
        x += g
    if W >= 1760 and h >= 300:
        sw = min(360, W * .14 + 40)
        _side(v, right - sw, y, sw, h)
        right -= sw + 8
    avail = right - x
    if avail >= 640:
        lw = min(520, max(300, avail * .32))
        if h > 20:
            _list(v, x, y, lw, h, True)
            rw = avail - lw - 8
            if rw >= 2000 and h >= 300:
                pw = min(rw - 1000, 1600)
                rw -= pw + 8
                _preview(v, x + lw + 8 + rw + 8, y, pw, h)
            _reading(v, x + lw + 8, y, rw, h)
    elif h > 20 and avail > 0:
        _list(v, x, y, avail, h, False)
    if status < H:
        p.fill(0, status, W, H - status, "#ffffff")
        p.hline(0, status, W, LINE)
        cy = status + 13
        used = p.text(x0 + 12, cy, "항목: 1,284", 11.5, GREY, w=W - x0 - 16)
        lx = x0 + 12 + used + 24
        if lx + 90 < W:
            lx += p.text(lx, cy, "읽지 않음: 12", 11.5, GREY) + 24
        rw = p.width("연결됨", 11.5)
        rx = W - rw - 14
        if rx - 20 > lx:
            p.circle(rx - 10, cy, 3.5, "#107c10")
            p.text(rx, cy, "연결됨", 11.5, GREY)
            t = "모든 폴더가 최신 상태입니다."
            tx = rx - 40 - p.width(t, 11.5)
            if tx > lx:
                p.text(tx, cy, t, 11.5, GREY)


# ───────────────────────── 일정표 ─────────────────────────

CATS = (("#0f6cbd", "#d8e9f8"), ("#107c41", "#d9efe2"), ("#8764b8", "#eae3f4"), ("#c25a00", "#fbe8d6"), ("#038387", "#d5eeef"),
        ("#b4262c", "#f8dddf"))
# (시작, 끝, 제목, 장소, 색)
EVENTS = (("09:00", "09:30", "일일 업무 점검", "3층 회의실", 0), ("09:30", "10:30", "부서장 회의", "대회의실", 2),
          ("10:00", "11:00", "비품 입고 확인", "창고", 1), ("10:30", "11:30", "예산 검토 회의", "소회의실 A", 0),
          ("11:00", "12:00", "신규 서식 설명회", "대회의실", 4), ("11:30", "12:00", "견적서 검토", "자리", 0),
          ("13:00", "14:00", "직무 교육", "교육장", 3), ("13:30", "14:30", "시스템 개선 회의", "소회의실 B", 4),
          ("14:00", "15:00", "업체 미팅", "1층 접견실", 3), ("15:00", "16:00", "프로젝트 점검", "3층 회의실", 1),
          ("15:30", "16:00", "회의록 정리", "자리", 0), ("16:00", "17:00", "팀 면담", "소회의실 A", 2),
          ("16:30", "17:30", "자산 실사", "별관", 1), ("17:00", "17:30", "결재 서류 마감", "자리", 5))
HOLIDAYS = {(1, 1): "신정", (3, 1): "삼일절", (5, 5): "어린이날", (6, 6): "현충일", (8, 15): "광복절", (10, 3): "개천절",
            (10, 9): "한글날", (12, 25): "성탄절"}
SPANS = (("김민수 휴가", 3), ("정기 점검", 1), ("이서연 교육", 4), ("박지훈 출장", 0), ("재고 실사", 1), ("최유진 휴가", 3),
         ("보안 점검 주간", 5), ("정하늘 연차", 3))
CALENDARS = (("내 일정", (("일정", 0), ("할 일 마감", 5), ("개인 메모", 4))), ("팀 일정", (("운영지원팀", 1), ("경영관리팀", 2), ("프로젝트", 4))),
             ("회의실", (("대회의실", 2), ("소회의실 A", 0), ("소회의실 B", 4), ("3층 회의실", 1))), ("휴가", (("팀 휴가", 3), ("교육·출장", 5))))


def _day_events(d, limit):
    """날짜에서 만든 그날의 일정(시각 순). 주말·공휴일에는 거의 없다."""
    n = d.toordinal()
    h = (n * 2654435761 >> 7) & 0xffff
    if d.weekday() >= 5 or (d.month, d.day) in HOLIDAYS:
        return [("10:00", "12:00", "당직 근무", "사무실", 4)] if h % 9 == 0 else []
    out = []
    if d.weekday() == 0:
        out.append(("10:00", "11:00", "주간 회의", "대회의실", 0))
    elif d.weekday() == 4:
        out.append(("17:00", "17:30", "주간 보고 마감", "자리", 5))
    if d.day == 10:
        out.append(("09:00", "10:00", "월례 회의", "대회의실", 2))
    count = min(limit, 2 + h % 3 + (h >> 5) % 2 + (limit - 6 if limit > 7 else 0))
    k = h % len(EVENTS)
    while len(out) < count:
        ev = EVENTS[k % len(EVENTS)]
        if all(ev[0] != e[0] for e in out):
            out.append(ev)
        k += 5
        if k > 200:
            break
    return sorted(out)


def _week_span(start):
    """start(일요일)로 시작하는 주의 여러 날 일정: (첫 요일, 끝 요일, 제목, 색)."""
    w = start.toordinal() // 7
    if w % 5 == 2:
        return None
    title, cat = SPANS[w * 3 % len(SPANS)]
    a = 1 + w * 7 % 3
    b = min(5, a + 1 + w % 3)
    while a <= b and ((start + datetime.timedelta(days=a)).month, (start + datetime.timedelta(days=a)).day) in HOLIDAYS:
        a += 1
    while b >= a and ((start + datetime.timedelta(days=b)).month, (start + datetime.timedelta(days=b)).day) in HOLIDAYS:
        b -= 1
    return (a, b, title, cat) if a <= b else None


def _weeks(today):
    first = today.replace(day=1)
    start = first - datetime.timedelta(days=(first.weekday() + 1) % 7)
    nxt = (first + datetime.timedelta(days=32)).replace(day=1)
    return start, ((nxt - start).days + 6) // 7


def _day_colour(col, holiday, outside):
    if outside:
        return "#d69a9a" if col == 0 or holiday else "#9ab0d6" if col == 6 else "#a6a6a6"
    return "#c42b1c" if col == 0 or holiday else "#1f5fbf" if col == 6 else INK


def _mini_month(v, x, y, w):
    """작은 달력. 높이를 돌려준다."""
    p = v.p
    today = _day(v.now)
    start, weeks = _weeks(today)
    cw, rh = w / 7, 24
    p.text(x + 4, y + 12, f"{today.year}년 {today.month}월", 13, INK, bold=True, w=w - 60)
    p.chevron(x + w - 34, y + 12, GREY, way="left")
    p.chevron(x + w - 10, y + 12, GREY, way="right")
    for i, t in enumerate("일월화수목금토"):
        p.text(x + i * cw, y + 36, t, 11.5, _day_colour(i, False, False), w=cw, align="c")
    for k in range(weeks * 7):
        d = start + datetime.timedelta(days=k)
        cx, cy = x + (k % 7 + .5) * cw, y + 60 + k // 7 * rh
        on = d == today
        if on:
            p.circle(cx, cy, 11, BLUE)
        c = "#ffffff" if on else _day_colour(k % 7, (d.month, d.day) in HOLIDAYS, d.month != today.month)
        p.text(cx - cw / 2, cy, str(d.day), 11.5, c, bold=on, w=cw, align="c")
    return 48 + weeks * rh


def _calendar_list(v, x, y, w, h):
    p = v.p
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    cy = y + 8 + _mini_month(v, x + 10, y + 8, w - 20) + 8
    p.hline(x + 12, cy, w - 24, "#d4d4d4")
    cy += 6
    p.glyph(0xE710, x + 22, cy + 18, 13, BLUE)
    p.text(x + 38, cy + 18, "일정 추가", 12.5, BLUE, w=w - 48)
    cy += 38
    for group, items in CALENDARS:
        if cy + 30 > y + h:
            break
        p.chevron(x + 18, cy + 14, GREY)
        p.text(x + 30, cy + 14, group, 12.5, INK, bold=True, w=w - 40)
        cy += 30
        for i, (name, cat) in enumerate(items):
            if cy + 26 > y + h:
                break
            _check(p, x + 30, cy + 13, CATS[cat][0], name not in ("개인 메모", "3층 회의실"))
            p.text(x + 52, cy + 13, name, 12.5, INK, w=w - 62)
            cy += 27
        cy += 8
    p.q.restore()


def _toolbar(v, x, y, w):
    p = v.p
    today = _day(v.now)
    p.box(x, y, w, 44, "#ffffff", r=6)
    cy, cx, end = y + 22, x + 8, x + w - 8
    if w >= 440:
        cx += _button(p, cx, cy, "새 이벤트", 0xE710, True) + 12
    if w >= 320:
        p.box(cx, cy - 15, 48, 30, line="#c7c7c7", r=4)
        p.text(cx, cy, "오늘", 12.5, INK, w=48, align="c")
        cx += 60
        p.chevron(cx + 8, cy, INK, 4, "left")
        p.chevron(cx + 36, cy, INK, 4, "right")
        cx += 56
    cx += p.text(cx, cy, f"{today.year}년 {today.month}월", 17, INK, bold=True, w=end - cx) + 16
    views = (("일", 0xE8BF), ("근무 주", 0xE8C0), ("주", 0xE8C0), ("월", 0xE787))
    widths = [p.width(t, 12.5) + 42 for t, _ in views]
    rx = end
    if rx - sum(widths) - 6 >= cx:
        rx -= sum(widths) + 6
        vx = rx
        for (t, code), bw in zip(views, widths):
            if t == "월":
                p.box(vx, cy - 15, bw, 30, SEL, r=4)
            _button(p, vx, cy, t, code)
            vx += bw + 2
    elif rx - 70 >= cx:
        rx -= 70
        p.box(rx, cy - 15, 68, 30, SEL, r=4)
        p.text(rx + 14, cy, "월", 12.5, INK)
        p.chevron(rx + 50, cy, INK)
    for label, code in (("인쇄", 0xE749), ("공유", 0xE72D), ("필터", 0xE71C)):
        bw = p.width(label, 12.5) + 42
        if rx - bw - 8 < cx + 40:
            break
        rx -= bw + 2
        _button(p, rx, cy, label, code)


def _bar(p, x, cy, w, t, cat, strong=False):
    p.box(x, cy - 9, w, 18, CATS[cat][0] if strong else CATS[cat][1], r=3)
    if not strong:
        p.fill(x, cy - 9, 3, 18, CATS[cat][0])
    pad = 7 if w > 70 else 4
    p.text(x + pad, cy, t, 11.5 if w > 70 else 10.5, "#ffffff" if strong else INK, w=w - pad - 2)


def _grid(v, x, y, w, h):
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    if w < 70 or h < 60:
        return
    today = _day(v.now)
    start, weeks = _weeks(today)
    cw, head = w / 7, 30
    if (h - head) / weeks < 20:                             # 아주 낮으면 이번 주부터 들어가는 만큼
        this = (today - start).days // 7
        n = max(1, min(weeks, int((h - head) / 20)))
        start += datetime.timedelta(days=7 * min(this, weeks - n))
        weeks = n
    rh = (h - head) / weeks
    for i in range(7):
        name = "일월화수목금토"[i] + ("요일" if cw >= 90 else "")
        p.text(x + i * cw + (8 if cw >= 90 else 0), y + 15, name, 12, _day_colour(i, False, False),
               w=cw - (16 if cw >= 90 else 0),
               align="l" if cw >= 90 else "c")
    p.hline(x, y + head - 1, w, "#cfcfcf")
    num_h = 24 if rh >= 44 else rh
    slots = max(0, int((rh - num_h - 2) / 20))
    for r in range(weeks):
        top = y + head + r * rh
        sunday = start + datetime.timedelta(days=r * 7)
        span = _week_span(sunday)
        for i in range(7):
            d = sunday + datetime.timedelta(days=i)
            cx = x + i * cw
            holiday = HOLIDAYS.get((d.month, d.day))
            outside = d.month != today.month
            if outside:
                p.fill(cx, top, cw, rh, "#f7f7f7")
            if i:
                p.vline(cx, top, rh, LINE)
            label = f"{d.month}월 1일" if d.day == 1 and cw >= 70 else str(d.day)
            colour = _day_colour(i, holiday, outside)
            ny = top + num_h / 2 + 1
            if d == today:
                size = min(11, num_h / 2 - 1, cw / 2 - 2)
                if size >= 6:
                    p.circle(cx + 16 if cw >= 40 else cx + cw / 2, ny, size, BLUE)
                    p.text((cx + 16 if cw >= 40 else cx + cw / 2) - 14, ny, str(d.day), 12, "#ffffff", bold=True, w=28, align="c")
            elif num_h >= 16:
                p.text(cx + (8 if d.day > 9 or label != str(d.day) else 12), ny, label, 12, colour, w=cw - 10)
            hx = 20 + max(18, p.width(label, 12))
            if holiday and cw >= 100 and num_h >= 16:
                p.text(cx + hx, ny, holiday, 11.5, colour, w=cw - hx - 6)
            if not slots:
                events = _day_events(d, 3)
                if events and cw >= 120 and rh >= 20:           # 날짜 옆에 첫 일정
                    bx = max(34, 16 + p.width(label, 12))
                    _bar(p, cx + bx, ny, cw - bx - 4, f"{events[0][0]} {events[0][2]}", events[0][4])
                continue
            base = top + num_h + 10
            used = 0
            covered = span and span[0] <= i <= span[1]
            if covered:
                used = 1
            events = _day_events(d, max(3, min(slots, 9)))
            free = slots - used
            show = len(events) if len(events) <= free else free - 1 if free > 1 else free
            for k in range(show):
                s, _, title, place, cat = events[k]
                text = f"{s} {title}" if cw >= 96 else title
                if cw >= 230:
                    text += f"  · {place}"
                _bar(p, cx + 3, base + used * 20, cw - 6, text, cat)
                used += 1
            if show < len(events) and used < slots:
                more = len(events) - show
                p.text(cx + 8, base + used * 20, f"+{more}개 더 보기" if cw >= 80 else f"+{more}", 11, BLUE, bold=True, w=cw - 10)
        # 여러 날 일정은 칸을 가로질러
        if span and slots:
            a, b, title, cat = span
            _bar(p, x + a * cw + 3, top + num_h + 10, (b - a + 1) * cw - 6, title, cat, True)
        if r < weeks - 1:
            p.hline(x, top + rh, w, LINE)


def _agenda(v, x, y, w, h):
    p = v.p
    p.box(x, y, w, h, "#ffffff", r=6)
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))
    today = _day(v.now)
    cy, bottom = y + 12, y + h - 6
    for i in range(int(h / 80) + 3):
        d = today + datetime.timedelta(days=i)
        events = _day_events(d, 6)
        holiday = HOLIDAYS.get((d.month, d.day))
        if i and not events and not holiday:
            continue
        if cy + 56 > bottom:
            break
        lead = "오늘 · " if i == 0 else "내일 · " if i == 1 else ""
        p.text(x + 16, cy + 10, lead + _md(d), 13, BLUE if i == 0 else INK, bold=True, w=w - 32)
        cy += 30
        if holiday:
            p.box(x + 14, cy, w - 28, 24, CATS[5][1], r=3)
            p.text(x + 24, cy + 12, holiday, 12, INK, w=w - 48)
            cy += 30
        elif not events:
            p.text(x + 16, cy + 10, "예정된 일정이 없습니다.", 12, GREY, w=w - 32)
            cy += 30
        for s, e, title, place, cat in events:
            if cy + 44 > bottom:
                break
            p.text(x + 16, cy + 11, s, 12, INK)
            p.text(x + 16, cy + 29, e, 11.5, LIGHT)
            p.box(x + 62, cy + 3, 3, 36, CATS[cat][0], r=1.5)
            p.text(x + 74, cy + 11, title, 13, INK, w=w - 88)
            p.text(x + 74, cy + 29, place, 11.5, GREY, w=w - 88)
            cy += 48
        cy += 4
        p.hline(x + 14, cy, w - 28, LINE)
        cy += 8
    p.q.restore()


def calendar(v):
    W, H = v.W, v.H
    x0, y0 = _frame(v, "calendar", "일정 검색")
    y, g = y0, 6 if W >= 600 else 0
    if H - y >= 150:
        _toolbar(v, x0 + g, y + g, W - x0 - g * 2)
        y += 44 + g
    y += g
    h = H - y - g
    x, right = x0 + g, W - g
    if h <= 20:
        return
    if W >= 980 and h >= 260:
        _calendar_list(v, x0, y, 228, h)
        x = x0 + 228
    if W >= 1500 and h >= 200:
        aw = min(380, W * .13 + 80)
        _agenda(v, right - aw, y, aw, h)
        right -= aw + 8
    _grid(v, x, y, right - x, h)


# ───────────────────────── 아이콘 ─────────────────────────

def _mail_icon(p):
    p.box(1, 1, 30, 30, BLUE, r=6)
    p.box(6, 9, 20, 15, "#ffffff", r=2)
    p.path([(7, 11), (16, 18), (25, 11)], BLUE, 1.8)


def _calendar_icon(p):
    p.box(3, 4, 26, 26, "#ffffff", BLUE, r=4, lw=2)
    p.box(3, 4, 26, 9, BLUE, r=3)
    for dx in (9, 21):
        p.box(dx, 1, 3, 7, BLUE_DARK, r=1.5)
    for r in range(3):
        for c in range(3):
            p.fill(8 + c * 6, 15.5 + r * 4.5, 3.6, 3, "#c42b1c" if (r, c) == (1, 2) else "#4a6785")


ICONS["mail"] = _mail_icon
ICONS["calendar"] = _calendar_icon
DRAW = {"mail": mail, "calendar": calendar}
