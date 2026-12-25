# -*- coding: utf-8 -*-
"""업무 메신저·화상 회의·AI 채팅."""
import bisect
import datetime
import math
import random

from PySide6.QtCore import QBuffer, QIODevice, QRect, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QTransform

from . import base
from .base import ICONS, Pen, caption_buttons, done_day, workday, wrap
from .browser import frame


def _today(now):
    return datetime.date(now.tm_year, now.tm_mon, now.tm_mday)


def _workdays(now):
    """TALK 이 다 오간 마지막 평일부터 거꾸로."""
    day = done_day(now, "messenger")
    while True:
        yield day
        day = workday(day - datetime.timedelta(days=1))


def _clip(p, x, y, w, h):
    p.q.save()
    p.q.setClipRect(p.rect(x, y, w, h))


def _avatar(p, cx, cy, r, name, color):
    p.circle(cx, cy, r, color)
    p.text(cx - r, cy, name[-2:], r * .72, "#ffffff", "ko", True, r * 2, "c")


# ───────────────────────── 업무 메신저 ─────────────────────────

ACCENT = "#5b5fc7"
ME = "나"
PEOPLE = {"김민수": ("과장", "#c2571a"), "이서연": ("대리", "#0f7b6c"), "박지훈": ("주임", "#2f6fb5"), "최유진": ("사원", "#a4466f"),
          "정하늘": ("팀장", "#6b56a8"), "한도윤": ("대리", "#5c7a29"), "윤지아": ("주임", "#b3403a"), "오현석": ("차장", "#3d6673"),
          "강예린": ("사원", "#8a6116")}
RAIL = (("채팅", 0xE8BD), ("팀", 0xE716), ("일정", 0xE787), ("통화", 0xE717), ("파일", 0xE8A5))
# (이름, 마지막 글, 안 읽은 수, 묶음 대화방)
PINNED = (("", "네, 오늘 안으로 올리겠습니다.", 0, True), ("정하늘 팀장", "확인했습니다. 수고하셨어요.", 0, False),
          ("전사 공지", "[공지] 서버 점검 안내 (금요일 저녁)", 2, True))
RECENT = (("이서연 대리", "양식은 공용 폴더에 올려 두었어요", 1, False), ("시설·비품 요청", "3층 회의실 의자 2개 교체 완료", 0, True),
          ("김민수 과장", "회의실 예약은 제가 해 둘게요", 0, False), ("월간 보고 준비", "박지훈: 수치 다시 맞춰 보겠습니다", 4, True),
          ("박지훈 주임", "넵 감사합니다!", 0, False), ("전산 문의", "프린터 드라이버 재설치 후 정상입니다", 0, True),
          ("최유진 사원", "출장비 양식 문의드려도 될까요?", 1, False), ("점심 주문방", "오늘은 12시에 내려가겠습니다", 0, True),
          ("한도윤 대리", "파일 잘 받았습니다", 0, False), ("신규 서식 검토", "2쪽 표 제목만 수정하면 될 것 같아요", 0, True),
          ("윤지아 주임", "교육 참석 명단 보내 드렸습니다", 0, False), ("오현석 차장", "내일 오전에 다시 이야기합시다", 0, False),
          ("당직 안내", "이번 주 당직표 확인 부탁드립니다", 0, True), ("강예린 사원", "우편물 1건 도착해 있습니다", 0, False),
          ("재고 관리", "A4 용지 입고 예정일 확인했습니다", 0, True), ("분기 자료 취합", "마감은 다음 주 화요일입니다", 0, True))
# (보낸 사람, 시각, 글, 덧붙임)
TALK = (
    ("정하늘", "오전 9:02", "좋은 아침입니다. 이번 주 자료 취합은 내일 오전까지 부탁드려요.", ("react", ("👍", 5))),
    ("김민수", "오전 9:05", "네, 저희 파트는 오늘 오후에 먼저 올리겠습니다.", None),
    ("이서연", "오전 9:17", "취합 양식이 지난번과 달라진 부분이 있을까요?", None),
    ("이서연", "오전 9:17", "비고란에 무엇을 적어야 하는지 헷갈려서요.", None),
    (ME, "오전 9:21", "비고란에는 지연 사유만 간단히 적어 주시면 됩니다.", ("quote", "이서연 대리", "취합 양식이 지난번과 달라진…")),
    ("이서연", "오전 9:22", "이해했습니다. 감사합니다!", None),
    ("박지훈", "오전 10:40", "[공지] 이번 주 금요일 19시부터 21시까지 공용 서버 점검이 있습니다. 작업 중인 파일은 미리 저장해 주세요.",
     ("react", ("✅", 7), ("👀", 2))),
    ("최유진", "오전 11:08", "3층 소회의실은 내일 2시에 비어 있나요?", None),
    ("김민수", "오전 11:12", "확인해 보니 3시까지 예약이 있네요. 2층 회의실로 잡아 두겠습니다.", ("react", ("👍", 2))),
    (ME, "오후 1:34", "취합용 양식 최신본 공유드립니다. 시트 이름은 바꾸지 말아 주세요.", ("file", "주간업무_취합양식.xlsx", "48 KB")),
    ("한도윤", "오후 1:50", "확인했습니다. 두 번째 시트에 합계 수식도 잘 들어가 있네요.", None),
    ("윤지아", "오후 2:15", "교육 참석 명단은 오늘 중으로 인사 담당자에게 전달하면 될까요?", None),
    ("정하늘", "오후 2:19", "네, 전달하시고 이 방에도 한 번 남겨 주세요.", None),
    ("윤지아", "오후 2:48", "전달 완료했습니다. 총 12명입니다.", ("file", "교육참석명단.xlsx", "22 KB")),
    ("오현석", "오후 3:01", "비품 신청은 이번 주까지만 받습니다. 필요한 분은 목록에 추가해 주세요.", None),
    (ME, "오후 3:06", "모니터 받침대 1개 추가해 두었습니다.", None),
    ("김민수", "오후 3:12", "네, 오늘 안으로 올리겠습니다.", ("read", 9)),
)
EARLIER = (
    ("김민수", "오전 9:10", "지난 회의록 공유드립니다. 담당자 확인 부탁드려요.", ("file", "회의록.docx", "31 KB")),
    ("최유진", "오전 9:24", "확인했습니다. 2번 항목은 제가 맡겠습니다.", None),
    ("이서연", "오전 10:02", "거래 명세서 원본은 어느 폴더에 보관하면 될까요?", None),
    (ME, "오전 10:11", "공용 폴더의 올해 자료 아래 월별로 넣어 주세요.", None),
    ("박지훈", "오전 11:30", "2층 프린터 토너 교체했습니다.", ("react", ("🙏", 4))),
    ("정하늘", "오후 1:15", "다음 주 일정표 초안 검토 후 의견 주세요.", None),
    ("한도윤", "오후 2:40", "수요일 오후는 점검 일정과 겹쳐서 목요일로 옮기면 좋겠습니다.", None),
    ("정하늘", "오후 2:44", "그렇게 합시다.", None),
    ("윤지아", "오후 4:05", "신규 서식 안내문 초안 올려 두었습니다.", None),
    ("오현석", "오후 5:20", "모두 수고 많으셨습니다.", ("react", ("👏", 3))),
)
SHARED = (("주간업무_취합양식.xlsx", "#1d7a46"), ("교육참석명단.xlsx", "#1d7a46"), ("회의록.docx", "#2b5fab"),
          ("서버점검_안내.pdf", "#c0392b"), ("비품신청_목록.xlsx", "#1d7a46"), ("업무분장표.hwpx", "#1788a8"),
          ("좌석배치도.pdf", "#c0392b"), ("월간보고_초안.pptx", "#c4501b"), ("당직표.xlsx", "#1d7a46"), ("인수인계서.docx", "#2b5fab"))
TODOS = (("주간 자료 취합", "내일", False), ("회의실 예약 확인", "오늘", True), ("교육 명단 전달", "오늘", True),
         ("비품 신청 마감", "금요일", False), ("점검 전 파일 저장 안내", "금요일", False), ("당직표 갱신", "다음 주", False))


def _messages(now, cw, p):
    """아래(새 글)에서 위로: (종류, 높이, 내용)을 하나씩."""
    maxw = max(60.0, min(540.0, cw * .66))
    for d, day in enumerate(_workdays(now)):
        msgs = TALK if d == 0 else EARLIER[(d % 3):] + EARLIER[:(d % 3)] if d % 2 == 0 else EARLIER
        for i in range(len(msgs) - 1, -1, -1):
            who, when, text, extra = msgs[i]
            first = i == 0 or msgs[i - 1][0] != who
            lines = wrap(p, text, maxw - 28, 13.5)
            bw = max(p.width(t, 13.5) for t in lines) + 28
            if extra and extra[0] == "file":
                bw = max(bw, min(280.0, maxw))
            elif extra and extra[0] == "quote":
                bw = max(bw, min(maxw, p.width(extra[2], 12) + 52))
            h = len(lines) * 21 + 16
            h += {"file": 58, "quote": 46}.get(extra[0], 0) if extra else 0
            total = h + (22 if first else 0) + (10 if first else 3)
            if extra and extra[0] == "react":
                total += 27
            elif extra and extra[0] == "read":
                total += 20
            yield "msg", total, (who, when, lines, extra, first, bw, h)
        label = f"{day.month}월 {day.day}일 ({'월화수목금'[day.weekday()]})"
        yield "day", 40, ("오늘  ·  " if day == _today(now) else "") + label


def _message(p, x, y, cw, m):
    who, when, lines, extra, first, bw, h = m
    mine = who == ME
    y += 10 if first else 3
    if mine:
        bx = x + cw - bw
        if first:
            p.text(bx - 4, y + 9, when, 11.5, "#7a7a80", w=bw + 4, align="r")
            y += 22
    else:
        bx = x + 44
        role, color = PEOPLE[who]
        if first:
            _avatar(p, x + 16, y + 18, 16, who, color)
            used = p.text(bx, y + 9, f"{who} {role}", 12, "#3d3d45", bold=True, w=cw - 44)
            p.text(bx + used + 8, y + 9, when, 11.5, "#8a8a90", w=cw - 52 - used)
            y += 22
    p.box(bx, y, bw, h, "#e8e9fa" if mine else "#ffffff", None if mine else "#e4e4e8", r=8)
    ty = y + 8
    if extra and extra[0] == "quote":
        p.box(bx + 10, ty, bw - 20, 40, "#f6f6fc" if mine else "#f4f4f6", r=4)
        p.fill(bx + 10, ty, 3, 40, ACCENT)
        p.text(bx + 20, ty + 12, extra[1], 11.5, ACCENT, bold=True, w=bw - 36)
        p.text(bx + 20, ty + 29, extra[2], 12, "#66666e", w=bw - 36)
        ty += 46
    for t in lines:
        p.text(bx + 14, ty + 10.5, t, 13.5, "#202024", w=bw - 18)
        ty += 21
    if extra and extra[0] == "file":
        name, size = extra[1], extra[2]
        p.box(bx + 10, ty + 6, bw - 20, 46, "#ffffff", "#d9d9df", r=6)
        p.box(bx + 20, ty + 14, 24, 30, "#1d7a46", r=3)
        p.text(bx + 20, ty + 29, "X", 13, "#ffffff", bold=True, w=24, align="c")
        p.text(bx + 52, ty + 21, name, 12.5, "#202024", bold=True, w=bw - 100)
        p.text(bx + 52, ty + 38, size + " · 스프레드시트", 11.5, "#77777f", w=bw - 100)
        if bw >= 160:
            p.glyph(0xE896, bx + bw - 28, ty + 29, 14, "#55555e")
    y += h
    if extra and extra[0] == "react":
        rx = bx
        for face, n in extra[1:]:
            if rx + 44 > x + cw:
                break
            p.box(rx, y + 4, 44, 22, "#ffffff", "#dcdce2", r=11)
            p.text(rx + 8, y + 15, face, 12, "#202024")
            p.text(rx + 29, y + 15, str(n), 11.5, "#44444c")
            rx += 50
    elif extra and extra[0] == "read":
        p.text(bx if not mine else x, y + 12, f"읽음 {extra[1]}", 11.5, "#8a8a90", w=bw if not mine else cw,
               align="l" if not mine else "r")


def _rail(p, y, H):
    p.fill(0, y, 64, H - y, "#ebebf0")
    p.vline(63, y, H - y, "#dcdce2")
    cy = y + 8
    for i, (label, code) in enumerate(RAIL):
        if cy + 56 > H:
            break
        c = ACCENT if i == 0 else "#56565e"
        if i == 0:
            p.fill(0, cy + 8, 3, 40, ACCENT)
        p.glyph(code, 32, cy + 20, 20, c)
        p.text(0, cy + 43, label, 11, c, bold=i == 0, w=64, align="c")
        if i == 0:
            p.circle(45, cy + 10, 8, "#cc3b3b")
            p.text(37, cy + 10, "7", 10.5, "#ffffff", bold=True, w=16, align="c")
        cy += 60
    if H - cy >= 100:
        p.glyph(0xE713, 32, H - 70, 19, "#56565e")
        _avatar(p, 32, H - 28, 15, "담당", "#4a4f8c")
        p.circle(43, H - 17, 5, "#2e9e4f", "#ebebf0", 2)


def _room_time(i, days, today):
    """i 번째 대화방의 마지막 글이 온 때. 오늘 온 것만 시각으로."""
    day = days[0 if i < 7 else 1 if i < 11 else min(len(days) - 1, (i - 11) // 2 + 2)]
    if day == today:
        return ("오후 3:12", "오후 2:58", "오후 2:31", "오후 1:47", "오후 1:05", "오전 11:26", "오전 10:14")[i]
    return "어제" if (today - day).days == 1 else f"{day.month}월 {day.day}일"


def _rooms(v, x, y, w, H):
    p = v.p
    p.fill(x, y, w, H - y, "#f7f7f9")
    _clip(p, x, y, w, H - y)
    if H - y >= 110:
        p.text(x + 16, y + 28, "채팅", 17, "#1c1c22", bold=True)
        p.glyph(0xE70F, x + w - 26, y + 28, 15, "#44444c")
        p.glyph(0xE71C, x + w - 60, y + 28, 15, "#44444c")
        p.box(x + 12, y + 52, w - 24, 32, "#ffffff", "#dcdce2", r=6)
        p.glyph(0xE721, x + 28, y + 68, 13, "#77777f")
        p.text(x + 44, y + 68, "이름, 대화방 검색", 12.5, "#8a8a90", w=w - 60)
        y += 94
    days, gen = [], _workdays(v.now)
    for _ in range(60):
        days.append(next(gen))
    i = 0
    for title, rooms in (("고정됨", PINNED), ("최근", None)):
        if y >= H:
            break
        p.text(x + 16, y + 13, title, 11.5, "#77777f", bold=True)
        y += 28
        k = 0
        while y < H and (rooms is None or k < len(rooms)):
            name, last, unread, group = (rooms or RECENT)[k % len(rooms or RECENT)]
            name = name or v.name
            if rooms is None and k >= len(RECENT):
                unread = 0
            sel = i == 0
            if sel:
                p.box(x + 6, y, w - 12, 62, "#e4e4f6", r=6)
                p.fill(x + 6, y + 14, 3, 34, ACCENT)
            color = ("#4a6fa5", "#6b56a8", "#3d7a68", "#9a5b33")[(k + i) % 4]
            if group:
                p.circle(x + 36, y + 31, 19, color)
                p.glyph(0xE716, x + 36, y + 31, 18, "#ffffff")
            else:
                _avatar(p, x + 36, y + 31, 19, name.split(" ")[0], PEOPLE.get(name.split(" ")[0], ("", color))[1])
                p.circle(x + 49, y + 44, 5.5, "#2e9e4f" if k % 3 else "#d99a1b", "#f7f7f9", 2)
            when = _room_time(i, days, _today(v.now))
            tw = p.width(when, 11)
            p.text(x + w - 14 - tw, y + 21, when, 11, "#85858d")
            p.text(x + 64, y + 21, name, 13, "#1c1c22", bold=bool(unread) or sel, w=w - 86 - tw)
            p.text(x + 64, y + 42, last, 12, "#33333b" if unread else "#72727a", w=w - 78 - (26 if unread else 0))
            if unread:
                p.box(x + w - 34, y + 33, 20, 18, "#cc3b3b", r=9)
                p.text(x + w - 34, y + 42, str(unread), 10.5, "#ffffff", bold=True, w=20, align="c")
            y += 64
            k += 1
            i += 1
        y += 6
    p.q.restore()
    p.vline(x + w - 1, 0 if not v.caption else 40, H, "#dcdce2")


def _info(v, x, y, w, H):
    p = v.p
    p.fill(x, y, w, H - y, "#fbfbfc")
    p.vline(x, y, H - y, "#dcdce2")
    _clip(p, x, y, w, H - y)

    def head(y, title, extra):
        p.text(x + 18, y + 24, title, 13, "#1c1c22", bold=True)
        p.text(x + w - 110, y + 24, extra, 11.5, ACCENT, w=92, align="r")
        return y + 46

    tall = H - y >= 900
    y = head(y, "공유 파일", "모두 보기")
    for name, color in SHARED[:len(SHARED) if H - y >= 1100 else 6 if tall else 3]:
        p.box(x + 18, y, 22, 26, color, r=3)
        p.fill(x + 23, y + 9, 12, 2, "#ffffff")
        p.fill(x + 23, y + 15, 9, 2, "#ffffff")
        p.text(x + 50, y + 13, name, 12.5, "#2a2a30", w=w - 66)
        y += 36
    p.hline(x + 14, y + 6, w - 28, "#e6e6ea")
    y = head(y + 8, "멤버 12명", "+ 초대")
    members = [(n, r, c) for n, (r, c) in PEOPLE.items()]
    members += [(n, r, "#66707a") for n, r in (("서준호", "주임"), ("임수빈", "대리"), ("문태경", "사원"))]
    for k, (name, role, color) in enumerate(members[:12 if tall else 6]):
        _avatar(p, x + 32, y + 15, 14, name, color)
        p.circle(x + 42, y + 25, 4.5, ("#2e9e4f", "#2e9e4f", "#d99a1b", "#2e9e4f", "#c0392b", "#9a9aa0")[k % 6], "#fbfbfc", 1.6)
        p.text(x + 54, y + 15, f"{name} {role}", 12.5, "#2a2a30", w=w - 70)
        y += 36
    p.hline(x + 14, y + 6, w - 28, "#e6e6ea")
    y = head(y + 8, "할 일", "+ 추가")
    for title, due, done in TODOS:
        p.box(x + 18, y + 6, 15, 15, ACCENT if done else "#ffffff", None if done else "#8a8a92", r=3)
        if done:
            p.path([(x + 21, y + 13.5), (x + 24.5, y + 17), (x + 30, y + 10)], "#ffffff", 1.6)
        p.text(x + 42, y + 13.5, title, 12.5, "#8a8a90" if done else "#2a2a30", w=w - 112)
        p.text(x + w - 68, y + 13.5, due, 11.5, "#8a8a90", w=50, align="r")
        y += 32
    p.q.restore()


def messenger(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#fcfcfd")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 40, "#ebebf0")
        bw = caption_buttons(v, 40, "#1c1c22")
        if W - bw >= 34:
            p.icon("messenger", 14, 11, 18)
        p.text(40, 20, "업무 메신저", 12.5, "#2a2a30", w=W - bw - 48)
        p.hline(0, 39, W, "#dcdce2")
        y = 40
    if H - y < 40:
        return
    rail = 64 if W >= 560 and H - y >= 120 else 0
    rooms = (min(340, max(300, W * .16)) if W >= 940 else 240) if W >= 660 else 0
    info = min(340, max(280, W * .15)) if W >= 1240 and H - y >= 300 else 0
    if rail:
        _rail(p, y, H)
    if rooms:
        _rooms(v, rail, y, rooms, H)
    x, w = rail + rooms, W - rail - rooms - info
    if info:
        _info(v, W - info, y, info, H)
    top = y
    if H - y >= 150:
        p.fill(x, y, w, 56, "#ffffff")
        p.hline(x, y + 55, w, "#e2e2e7")
        tx = x + 16
        if w >= 300:
            p.circle(x + 32, y + 28, 17, "#4a6fa5")
            p.glyph(0xE716, x + 32, y + 28, 16, "#ffffff")
            tx = x + 60
        rx = x + w - 28
        if w >= 420:
            for code in (0xE712, 0xE721, 0xE714, 0xE717):
                p.glyph(code, rx, y + 28, 16, "#44444c")
                rx -= 40
        room = rx - tx + 12
        p.text(tx, y + 19, v.name, 15, "#1c1c22", bold=True, w=room)
        p.text(tx, y + 39, "멤버 12명  ·  이번 주 자료 취합: 내일 오전까지", 11.5, "#77777f", w=room)
        top = y + 56
    pad = 24 if w >= 500 else 10
    cw = min(1180, w - 2 * pad)
    cx = x + (w - cw) / 2
    # 입력 칸
    bottom = H
    if H - top >= 190 and cw >= 120:
        bottom = H - 112
        p.box(cx, bottom + 8, cw, 88, "#ffffff", "#d4d4da", r=8)
        p.text(cx + 14, bottom + 32, "메시지를 입력하세요", 13.5, "#8a8a90", w=cw - 28)
        ix = cx + 22
        for code in (0xE8D2, 0xE723, 0xE76E, 0xE91B, 0xE787):
            if ix > cx + cw - 60:
                break
            p.glyph(code, ix, bottom + 72, 15, "#55555e")
            ix += 36
        p.glyph(0xE724, cx + cw - 24, bottom + 72, 17, ACCENT)
    elif H - top >= 90 and cw >= 60:
        bottom = H - 50
        p.box(cx, bottom + 6, cw, 36, "#ffffff", "#d4d4da", r=8)
        p.text(cx + 12, bottom + 24, "메시지를 입력하세요", 13, "#8a8a90", w=cw - 48)
        p.glyph(0xE724, cx + cw - 20, bottom + 24, 15, ACCENT)
    if cw < 90 or bottom - top < 30:
        return
    _clip(p, x, top, w, bottom - top)
    cy = bottom - 6
    for kind, h, data in _messages(v.now, cw, p):
        if cy <= top:
            break
        cy -= h
        if kind == "msg":
            _message(p, cx, cy, cw, data)
        else:
            tw = p.width(data, 11.5) + 24
            if tw + 40 < cw:
                p.hline(cx, cy + 22, (cw - tw) / 2, "#e2e2e7")
                p.hline(cx + (cw + tw) / 2, cy + 22, (cw - tw) / 2, "#e2e2e7")
            p.text(cx, cy + 22, data, 11.5, "#6c6c74", bold=True, w=cw, align="c")
    p.q.restore()


def _messenger_icon(p):
    p.box(1, 1, 30, 30, "#5b5fc7", r=7)
    p.box(5, 7, 17, 12, "#ffffff", r=4)
    p.path([(8, 17), (8, 23), (14, 18)], None, fill="#ffffff", close=True)
    p.box(13, 14, 14, 11, "#c5c8fb", "#5b5fc7", r=4, lw=1.5)
    p.path([(24, 23), (24, 28), (19, 24)], None, fill="#c5c8fb", close=True)


# ───────────────────────── 화상 회의 ─────────────────────────

# (이름, 마이크 켬, 카메라 켬, 대신 그릴 때의 배경, 원 색)
GUESTS = (("정하늘 팀장", True, True, "#3a4250", "#6b56a8"), ("김민수 과장", True, False, "#2b3038", "#c2571a"),
          ("이서연 대리", True, True, "#46403b", "#0f7b6c"), ("박지훈 주임", False, False, "#27313a", "#2f6fb5"),
          ("최유진 사원", False, True, "#3b4744", "#a4466f"), ("나", False, False, "#30303a", "#4a6fa5"),
          ("한도윤 대리", True, True, "#413a47", "#5c7a29"), ("3층 회의실", True, True, "#2e2f36", "#b3403a"),
          ("오현석 차장", True, True, "#35434f", "#3d6673"), ("강예린 사원", False, False, "#332f2c", "#8a6116"),
          ("서준호 주임", False, True, "#3f4a3c", "#596780"), ("임수빈 대리", False, False, "#2c333b", "#87527a"))
# 카메라를 켠 사람: GUESTS 번호 -> (사진 이름, 듣는 모습의 수, 말하는 모습의 수, 영상의 너비)
CAMERAS = {0: ("meet1", 3, 2, 480), 2: ("meet2", 3, 2, 420), 4: ("meet3", 3, 2, 360), 6: ("meet4", 3, 2, 440), 7: ("room", 2, 1, 560),
           8: ("meet5", 3, 2, 400), 10: ("meet6", 3, 2, 320)}
NORMAL, SOFT, BROKEN, FROZEN = range(4)     # 영상의 상태: 보통, 흐려짐, 깨짐, 멈춤
TROUBLES = (((SOFT, 7),), ((BROKEN, 3), (SOFT, 4)), ((FROZEN, 8), (SOFT, 3)), ((SOFT, 2), (BROKEN, 2), (FROZEN, 5), (SOFT, 3)))
SPAN, MINE, MINE_LONG = 230, 430, 7         # 한 사람의 영상이 한 번 나빠지는 간격, 내 연결이 나빠지는 간격과 그 길이(초)
# 화면이 뜨기 전의 채팅: (몇 초 전, 이름, 글)
MEET_CHAT = ((1210, "김민수 과장", "화면 잘 보입니다."), (1020, "이서연 대리", "자료는 채팅방에도 올려 두겠습니다."),
             (750, "박지훈 주임", "서버 점검은 금요일 19시 시작입니다."), (540, "최유진 사원", "회의록은 제가 작성하겠습니다."),
             (330, "한도윤 대리", "3번 안건 수치는 어제 기준인가요?"), (265, "정하늘 팀장", "네, 어제 마감 기준입니다."),
             (95, "강예린 사원", "교육 일정은 다음 주 수요일로 확정됐습니다."))
NEW_CHAT = (("오현석 차장", "2번 자료 최신본으로 보고 계신 거죠?"), ("이서연 대리", "네, 오늘 오전에 올린 파일입니다."),
            ("박지훈 주임", "저는 소리 잘 들립니다."), ("강예린 사원", "참석 명단은 회의 후에 공유드리겠습니다."),
            ("김민수 과장", "일정표도 같이 확인 부탁드립니다."), ("최유진 사원", "방금 말씀하신 내용 회의록에 반영했습니다."),
            ("한도윤 대리", "3쪽 표는 제가 수정해 두겠습니다."), ("임수빈 대리", "예산 항목은 따로 정리해서 드리겠습니다."),
            ("강예린 사원", "교육 신청은 금요일까지 받겠습니다."), ("서준호 주임", "현장 점검 결과는 내일 올리겠습니다."),
            ("이서연 대리", "링크 다시 보내 드립니다."), ("정하늘 팀장", "좋습니다. 그렇게 진행합시다."),
            ("박지훈 주임", "담당자는 제가 확인해 보겠습니다."), ("오현석 차장", "거래처 회신은 아직 없나요?"),
            ("김민수 과장", "오전에 받았고 정리해서 공유하겠습니다."), ("최유진 사원", "다음 회의실 예약해 두었습니다."))


def _talk_plan():
    """말하는 차례: (시작 초, 사람) 들과 한 바퀴의 길이. 길게 말하는 사이에 가끔 다른 사람이 짧게 대답한다."""
    rnd, plan, t, who = random.Random(11), [], 0, 0
    mics = [i for i, g in enumerate(GUESTS) if g[1]]

    def say(i, lo, hi):
        nonlocal t
        plan.append((t, i))
        t += rnd.randint(lo, hi)
    while t < 1800:
        say(who, 5, 20)
        if rnd.random() < .4:
            say(rnd.choice([i for i in mics if i != who]), 1, 2)
            if rnd.random() < .6:
                say(who, 5, 12)
        rest = [i for i in mics if i != who]
        who = rnd.choices(rest, [3 if i == 0 else 1 for i in rest])[0]
    return [a for a, _i in plan], [i for _a, i in plan], t


def _chat_plan():
    """새 채팅이 뜨는 초(한 바퀴 안)와 한 바퀴의 길이."""
    rnd, at, t = random.Random(5), [], 0
    for _ in NEW_CHAT:
        t += rnd.randint(40, 90)
        at.append(t)
    return at, t


TALK_AT, TALK_WHO, TALK_LOOP = _talk_plan()
CHAT_AT, CHAT_LOOP = _chat_plan()


def _speaker(sec, n=9):
    """sec 초에 말하는 사람. 화면의 n 명 가운데 마이크를 켠 사람."""
    i = TALK_WHO[bisect.bisect_right(TALK_AT, sec % TALK_LOOP) - 1]
    mics = [j for j in range(n) if GUESTS[j][1]]
    return i if i in mics else mics[i % len(mics)]


def _noise(a, b):
    return (a * 7919 + b * 104729 + a * a * 31) % 9973


def _meet_messages(sec):
    """새것부터 (몇 초 전, 이름, 글)."""
    k = sec // CHAT_LOOP * len(NEW_CHAT) + bisect.bisect_right(CHAT_AT, sec % CHAT_LOOP)
    for j in range(k - 1, -1, -1):
        loop, i = divmod(j, len(NEW_CHAT))
        yield (sec - loop * CHAT_LOOP - CHAT_AT[i],) + NEW_CHAT[i]
    for ago, name, text in reversed(MEET_CHAT):
        yield sec + ago, name, text


# ---- 웹캠 영상
def _mine(sec):
    """내 인터넷 연결이 나빠진 동안인가. 그때는 모두의 영상이 흐려진다."""
    return sec % MINE >= MINE - 40 and sec % MINE < MINE - 40 + MINE_LONG


def _signal(i, sec):
    """그 사람 영상의 (상태, 그 상태가 시작된 초). 사람마다 다른 때에 드물게 나빠진다."""
    turn, t = divmod(sec + 97 * i, SPAN)
    t -= 20 + _noise(i + 3, turn) % (SPAN - 45)
    for state, long in TROUBLES[_noise(turn + 11, i) % len(TROUBLES)]:
        if 0 <= t < long:
            return state, sec - t
        t -= long
    return (SOFT if _mine(sec) else NORMAL), sec


def _squeezed(im, quality):
    """세게 압축했다 편 그림: 네모난 칸이 보이는 낮은 화질이 된다."""
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    im.save(buf, "JPG", quality)
    return QImage.fromData(buf.data(), "JPG").convertToFormat(QImage.Format_RGB32)


def _grain(im, seed):
    """어두운 방의 웹캠처럼 지글거리게."""
    w, h = 160, 90
    dots = QImage(random.Random(seed).randbytes(w * h), w, h, w, QImage.Format_Grayscale8).copy()
    q = QPainter(im)
    q.setOpacity(.032)
    q.drawImage(im.rect(), dots)
    q.end()


def _torn(im, seed):
    """데이터가 빠진 영상: 어느 줄부터 아래가 칸째로 밀리거나 흘러내린다."""
    rnd, b = random.Random(seed), 16
    cols, rows = im.width() // b + 1, im.height() // b + 1
    top, out = rnd.randint(rows // 4, rows * 2 // 3), im.copy()
    q = QPainter(out)
    for y in range(top, rows):
        if rnd.random() < .6:
            x, n = rnd.randrange(cols), rnd.randint(3, cols)
            q.drawImage(x * b, y * b, im, x * b + rnd.randint(-5, 5) * 8, max(0, y * b - rnd.choice((0, b, 2 * b))), n * b, b)
    for _ in range(rnd.randint(2, 5)):
        x, n = rnd.randrange(cols), rnd.randint(1, 4)
        q.drawImage(QRect(x * b, top * b, n * b, (rows - top) * b), im, QRect(x * b, top * b - 1, n * b, 1))
    for _ in range(rnd.randint(3, 7)):
        x, y = rnd.randrange(cols), rnd.randrange(rows // 3, rows)
        c = im.pixelColor(min(im.width() - 1, x * b), min(im.height() - 1, y * b))
        q.fillRect(x * b, y * b, b * rnd.choice((1, 1, 2)), b, QColor(c.red() * 3 // 4, min(255, c.green() + 8), c.blue() * 4 // 5))
    q.end()
    return out


_shots = {}


def _shot(i, sec, speaking):
    """그 사람의 그때 화면(작은 그림). 사진이 없으면 None."""
    name, calm, talk, wide = CAMERAS[i]
    state, since = _signal(i, sec)
    at = since if state == FROZEN else sec
    k = calm + _noise(at, i) % talk if speaking and _noise(at, 5) % 5 else _noise(at // (4 + i % 3), i) % calm
    key = name, k, state, at if state == BROKEN else at % 3
    if key not in _shots:
        im = base.photo("%s_%d" % (name, k))
        if im is None:
            return None
        im = im.scaledToWidth(wide // 3 if state == SOFT else wide, Qt.SmoothTransformation)
        _grain(im, at % 3)
        im = _squeezed(im, 24 if state == SOFT else 48)
        if state == BROKEN:
            im = _squeezed(_torn(im, at + i), 30)
        if len(_shots) > 90:
            _shots.clear()
        _shots[key] = im
    return _shots[key]


def _camera(p, x, y, w, h, i, sec, speaking):
    """웹캠 화면을 칸에 꽉 차게. 사진이 없으면 False."""
    im, rc = _shot(i, sec, speaking) if i in CAMERAS else None, p.rect(x, y, w, h)
    if im is None or rc.isEmpty():
        return False
    k = max(rc.width() / im.width(), rc.height() / im.height())
    brush = QBrush(im)
    brush.setTransform(QTransform(k, 0, 0, k, rc.center().x() - im.width() * k / 2, rc.top() - (im.height() * k - rc.height()) * .3))
    p.q.setPen(Qt.NoPen)
    p.q.setBrush(brush)
    p.q.drawRoundedRect(rc, 8 * p.s, 8 * p.s)
    return True


def _person(p, x, y, w, h, i):
    """카메라에 비친 사람. 작게 그려서 늘리면 화질 낮은 영상처럼 흐려진다."""
    im = QImage(72, max(1, round(72 * h / w)), QImage.Format_ARGB32_Premultiplied)
    im.fill(0)
    q = QPainter(im)
    q.setRenderHint(QPainter.Antialiasing)
    _figure(Pen(q, 72 / w), 0, 0, w, h, i)
    q.end()
    p.q.drawImage(p.rect(x, y, w, h), im)


def _figure(p, x, y, w, h, i):
    """머리와 어깨. 배경에는 흐린 가구 모양."""
    skin, cloth, hair = (("#b99a86", "#56657a", "#332c2a"), ("#c4a793", "#6b625a", "#2b2523"), ("#ad917f", "#4f6963", "#3b302a"),
                         ("#bfa08a", "#625872", "#252122"))[i % 4]
    if i % 2:
        p.box(x + w * .07, y + h * .14, w * .19, h * .5, "#12ffffff", r=4)
        for k in (1, 2):
            p.fill(x + w * .07, y + h * (.14 + .5 * k / 3), w * .19, max(1, h * .012), "#20000000")
    else:
        p.box(x + w * .71, y + h * .12, w * .21, h * .3, "#14ffffff", r=4)
    cx = x + w * (.5, .47, .52, .54)[i % 4]
    p.box(cx - h * .37, y + h * .66, h * .74, h * .6, cloth, r=h * .27)
    if i % 4 == 2:                                          # 긴 머리
        p.box(cx - h * .19, y + h * .25, h * .38, h * .47, hair, r=h * .11)
    p.box(cx - h * .065, y + h * .55, h * .13, h * .14, skin, r=h * .05)
    p.path([(cx - h * .065, y + h * .66), (cx, y + h * .73), (cx + h * .065, y + h * .66)], None, fill=skin, close=True)
    p.box(cx - h * .14, y + h * .27, h * .28, h * .36, skin, r=h * .135)
    _clip(p, cx - h * .2, y, h * .4, h * .37)
    p.box(cx - h * .156, y + h * .235, h * .312, h * .3, hair, r=h * .15)
    p.q.restore()


def _slash(p, cx, cy, c="#ff7a70"):
    p.path([(cx - 6, cy - 7), (cx + 7, cy + 6)], c, 1.4)


def _tile(p, x, y, w, h, i, speaking, sec, blip, react):
    name, mic, camera, bg, color = GUESTS[i]
    _clip(p, x, y, w, h)
    state, since = _signal(i, sec) if camera else (NORMAL, sec)
    if not (camera and _camera(p, x, y, w, h, i, sec, speaking)):
        p.box(x, y, w, h, bg if camera else "#2a2b31", r=8)
        if camera:
            _person(p, x, y, w, h, i)
        else:
            r = min(w, h) * .22
            _avatar(p, x + w / 2, y + h / 2 - (6 if h < 160 else 0), r, name.split(" ")[0], color)
    if h >= 46 and w >= 70:
        weak = 18 if state != NORMAL else 0
        tw = min(w - 12, p.width(name, 12) + 34 + weak)
        p.box(x + 6, y + h - 28, tw, 22, "#a8101012", r=4)
        for n in range(3 if weak else 0):       # 약한 신호
            p.fill(x + tw - 12 + n * 4, y + h - 13 - n * 3, 3, 3 + n * 3, "#ff8a4c" if not n else "#66ffffff")
        p.glyph(0xE720 if mic else 0xEC54, x + 18, y + h - 17, 12, "#ff7a70" if not mic else
                "#6bd36b" if speaking or blip else "#ffffff")
        p.text(x + 28, y + h - 17, name, 12, "#ffffff", w=tw - 30 - weak)
    if state == FROZEN and sec - since >= 3 and w >= 120 and h >= 70:
        p.box(x, y, w, h, "#8c101014", r=8)
        p.text(x, y + h / 2, "다시 연결하는 중…", 12.5, "#e8e8ee", w=w, align="c")
    if react and w >= 90 and h >= 70:
        p.box(x + 8, y + 8, 40, 30, "#c0101012", r=15)
        p.text(x + 8, y + 23, "👍", 16, "#ffd34d", "emoji", w=40, align="c")
    p.q.restore()
    if speaking:
        p.box(x, y, w, h, line="#6bd36b", r=8, lw=3)
        if w >= 90 and h >= 60:
            p.box(x + w - 36, y + 8, 28, 22, "#b0101012", r=4)
            for k in range(3):
                bh = 4 + _noise(sec, k) % (13 if k == 1 else 9)
                p.fill(x + w - 30 + k * 6, y + 19 - bh / 2, 4, bh, "#6bd36b")


def _grid(v, x, y, w, h):
    p = v.p
    if w < 4 or h < 4:
        return 9
    gap = 8 if w >= 500 else 4
    n = 12 if w >= 2000 and h >= 700 else 9
    total = n
    while True:
        tw, cols = max((min((w - gap * (c - 1)) / c, (h - gap * (math.ceil(n / c) - 1)) / math.ceil(n / c) * 16 / 9), c)
                       for c in range(1, n + 1))
        if tw >= 210 or n == 1:
            break
        n -= 1
    th = tw * 9 / 16
    if n == 1:                                              # 하나뿐이면 자리를 다 쓴다
        tw, th = w, h
    rows = math.ceil(n / cols)
    top = y + (h - rows * th - (rows - 1) * gap) / 2
    sec = v.step
    speaker = _speaker(sec, n)
    # 가끔 누가 '좋아요'를 누른다
    liked = (sec // 47 * 5 + 2) % n if 20 <= sec % 47 < 25 else -1
    for i in range(n):
        r, c = divmod(i, cols)
        inrow = min(cols, n - r * cols)
        left = x + (w - inrow * tw - (inrow - 1) * gap) / 2
        _tile(p, left + c * (tw + gap), top + r * (th + gap), tw, th, i, i == speaker, sec,
              GUESTS[i][1] and _noise(sec, i + 3) % 19 == 0, i == liked)
    if _mine(sec) and w >= 330 and h >= 120:
        text = "내 인터넷 연결이 불안정합니다."
        bw = p.width(text, 12.5) + 52
        p.box(x + (w - bw) / 2, y + 10, bw, 32, "#f0303038", "#55555f", r=6)
        p.glyph(0xE7BA, x + (w - bw) / 2 + 20, y + 26, 14, "#ffc24a")
        p.text(x + (w - bw) / 2 + 36, y + 26, text, 12.5, "#ffffff")
    return total


def _side(v, x, y, w, bottom, total):
    p = v.p
    p.fill(x, y, w, bottom - y, "#222228")
    p.vline(x, y, bottom - y, "#38383f")
    _clip(p, x, y, w, bottom - y)
    p.text(x + 16, y + 24, f"참가자 ({total})", 13, "#ffffff", bold=True)
    p.glyph(0xE8BB, x + w - 22, y + 24, 9, "#b8b8c0")
    y += 46
    h = bottom - y + 46
    shown = total if h >= 800 else 6 if h >= 520 else 3
    speaker = _speaker(v.step, total)
    for i, (name, mic, camera, _bg, color) in enumerate(GUESTS[:shown]):
        _avatar(p, x + 29, y + 16, 13, name.split(" ")[0], color)
        p.text(x + 50, y + 16, name + (" (호스트)" if i == 0 else " (본인)" if name == ME else ""), 12.5, "#e8e8ee", w=w - 130)
        p.glyph(0xE720 if mic else 0xEC54, x + w - 56, y + 16, 13,
                "#ff7a70" if not mic else "#6bd36b" if i == speaker else "#c8c8d0")
        p.glyph(0xE714, x + w - 26, y + 16, 13, "#c8c8d0" if camera else "#ff7a70")
        if not camera:
            _slash(p, x + w - 26, y + 16)
        y += 34
    y += 8
    p.hline(x, y, w, "#38383f")
    p.text(x + 16, y + 24, "회의 채팅", 13, "#ffffff", bold=True)
    y += 44
    end = bottom - 58
    if end - y >= 40:
        maxw = w - 32
        _clip(p, x, y, w, end - y)
        cy = end - 4
        clock = datetime.datetime.fromtimestamp(v.start(1) + v.step)
        for ago, name, text in _meet_messages(v.step):
            lines = wrap(p, text, maxw - 20, 12.5)
            bh = len(lines) * 19 + 12
            cy -= bh + 30
            sent = clock - datetime.timedelta(seconds=ago)
            when = f"{'오후' if sent.hour >= 12 else '오전'} {sent.hour % 12 or 12}:{sent.minute:02d}"
            p.text(x + 16, cy + 12, f"{name}  {when}", 11.5, "#a4a4ae", w=maxw)
            p.box(x + 16, cy + 22, max(p.width(t, 12.5) for t in lines) + 20, bh, "#33333b", r=6)
            for j, t in enumerate(lines):
                p.text(x + 26, cy + 38 + j * 19, t, 12.5, "#f0f0f4", w=maxw - 16)
            if cy <= y:
                break
        p.q.restore()
        p.box(x + 14, bottom - 50, w - 28, 36, "#2b2b32", "#4a4a53", r=6)
        p.text(x + 26, bottom - 32, "메시지 보내기", 12.5, "#94949e", w=w - 80)
        p.glyph(0xE724, x + w - 34, bottom - 32, 14, "#8fb4ff")
    p.q.restore()


def _controls(v, y, total):
    p, W = v.p, v.W
    p.fill(0, y, W, 72, "#141417")
    p.hline(0, y, W, "#303036")
    leave = 92 if W >= 560 else 60 if W >= 200 else 0
    if leave:
        p.box(W - leave - 14, y + 18, leave, 36, "#d83b3b", r=8)
        p.text(W - leave - 14, y + 36, "나가기", 13, "#ffffff", bold=True, w=leave, align="c")
    buttons = [("음소거 해제", 0xEC54), ("비디오 시작", 0xE714), (f"참가자 {total}", 0xE716), ("채팅", 0xE8BD),
               ("화면 공유", 0xE72D), ("반응", 0xE76E), ("더 보기", 0xE712)]
    room = W - (leave + 28 if leave else 8) - 8
    bw = 84
    while buttons and len(buttons) * bw > room:
        buttons.pop(-2 if len(buttons) > 1 else 0)
    x = max(8, min((W - len(buttons) * bw) / 2, 8 + room - len(buttons) * bw))
    for label, code in buttons:
        off = label in ("음소거 해제", "비디오 시작")          # 내 마이크와 카메라는 꺼져 있다
        p.glyph(code, x + bw / 2, y + 27, 19, "#ff7a70" if off else "#6bd36b" if label == "화면 공유" else "#f0f0f4")
        if label == "비디오 시작":
            p.path([(x + bw / 2 - 9, y + 18), (x + bw / 2 + 10, y + 37)], "#ff7a70", 1.6)
        p.text(x, y + 52, label, 11.5, "#d0d0d8", w=bw, align="c")
        x += bw


def meeting(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#18181b")
    y = 0
    if v.caption:
        p.fill(0, 0, W, 34, "#101013")
        bw = caption_buttons(v, 34, "#e8e8ee")
        if W - bw >= 30:
            p.icon("meeting", 12, 9, 16)
        p.text(36, 17, "화상 회의", 12, "#d8d8e0", w=W - bw - 40)
        y = 34
    if H - y >= 150:
        p.fill(0, y, W, 44, "#1f1f24")
        p.hline(0, y + 43, W, "#303036")
        cy = y + 22
        p.glyph(0xEA18, 22, cy, 16, "#5fd068")
        sec = 24 * 60 + 12 + v.step
        clock = f"{sec // 3600:02d}:{sec // 60 % 60:02d}:{sec % 60:02d}"
        rx = W - 16
        if W >= 640:
            p.text(rx - 30, cy, "보기", 12, "#d8d8e0")
            p.glyph(0xF0E2, rx - 46, cy, 14, "#d8d8e0")
            rx -= 76
        if W >= 300:
            cw = p.width(clock, 12.5)
            used = p.text(40, cy, "주간 업무 회의", 14, "#ffffff", bold=True, w=rx - 40 - cw - 16)
            tx = 40 + used + 14
            p.text(tx, cy, clock, 12.5, "#b8b8c2", w=rx - tx)
            tx += cw + 18
            if W >= 640:
                p.box(tx, cy - 11, 72, 22, "#3a2224", r=11)
                p.circle(tx + 14, cy, 4.5, "#ff5a52")
                p.text(tx + 24, cy, "녹화 중", 11.5, "#ffb4ae")
        else:
            p.text(40, cy, "주간 업무 회의", 13, "#ffffff", bold=True, w=W - 48)
        y += 44
    bottom = H - 72 if H - y >= 150 else H
    side = 320 if W >= 1180 and bottom - y >= 360 else 0
    pad = 12 if W >= 500 else 4
    total = _grid(v, pad, y + pad, W - side - 2 * pad, bottom - y - 2 * pad)
    if side:
        _side(v, W - side, y, side, bottom, total)
    if bottom < H:
        _controls(v, bottom, total)


def _meeting_icon(p):
    p.box(1, 1, 30, 30, "#2474e5", r=7)
    p.box(6, 10, 14, 12, "#ffffff", r=2.5)
    p.path([(21, 14), (27, 10), (27, 22), (21, 18)], None, fill="#ffffff", close=True)


# ───────────────────────── AI 채팅 ─────────────────────────

HISTORY = (("오늘", ("월간 업무 보고서 목차", "회의 안내 메일 다듬기", "엑셀 날짜 함수 사용법")),
           ("지난 7일", ("비품 신청서 양식 만들기", "회의록 요약 정리", "교육 안내문 초안", "표 인쇄 설정 방법", "공용 폴더 정리 기준",
                      "업무 인수인계서 항목")),
           ("지난 30일", ("당직표 자동 배치 수식", "거래 명세서 대조 방법", "회의실 예약 규칙 안내", "분기 일정표 구성", "파일 이름 규칙 제안",
                       "점검 결과 보고 문구", "중복 값 찾는 방법", "자산 관리 대장 열 구성", "협조 요청 메일 예시", "출장 정산 체크 목록",
                       "안전 교육 공지 문장", "문서 보존 기간 표 만들기", "설문 문항 정리", "업무 분장표 서식")))
QUESTION = "월간 업무 보고서 목차를 짜 줘. 비품 구매랑 시스템 점검 내용이 들어가야 해."
# (종류, 내용): p 문단, h 번호 제목, b 글머리표, t 표의 한 줄
ANSWER = (
    ("p", "네, 팀장 보고용으로 바로 쓸 수 있게 한 달의 흐름이 보이는 순서로 구성해 보았습니다."),
    ("h", "1. 이번 달 요약"),
    ("b", "주요 처리 업무 3~5건을 한 줄씩 정리"),
    ("b", "지난달 계획 대비 진행률과 지연 항목"),
    ("h", "2. 주요 업무 추진 현황"),
    ("b", "업무별 담당자, 진행 상태, 완료 예정일"),
    ("b", "협조가 필요한 사항은 따로 표시"),
    ("h", "3. 비품 구매 내역"),
    ("b", "품목별 수량과 금액, 구매 사유"),
    ("b", "예산 대비 사용액과 남은 금액"),
    ("h", "4. 시스템 점검 결과"),
    ("b", "점검 일시와 대상 (서버, 네트워크, 업무용 PC)"),
    ("b", "발견한 문제와 조치 내용, 남은 과제"),
    ("h", "5. 다음 달 계획"),
    ("b", "예정 업무와 일정, 필요한 지원 사항"),
    ("p", "3번과 4번은 표로 넣으면 한눈에 보기 좋습니다. 예를 들면 다음과 같습니다."),
    ("t", ("구분", "내용", "상태")),
    ("t", ("비품 구매", "복합기 토너, A4 용지", "완료")),
    ("t", ("서버 점검", "정기 점검 및 백업 확인", "완료")),
    ("t", ("PC 점검", "보안 업데이트 적용", "진행 중")),
    ("p", "분량은 2쪽 안팎을 권장합니다. 원하시면 각 항목에 들어갈 예시 문장까지 채워 드릴까요?"),
)
EXCHANGES = (
    ("회의 안내 메일 제목을 간단하게 지어 줘.",
     (("p", "다음 중에서 골라 쓰시면 됩니다."), ("b", "[안내] 주간 업무 회의 일정"), ("b", "[요청] 회의 자료 사전 제출"),
      ("b", "[변경] 회의 장소 안내 (2층 회의실)"))),
    ("엑셀에서 날짜로 요일을 표시하려면?",
     (("p", "날짜가 A2에 있다면 =TEXT(A2,\"aaa\") 를 입력하면 월, 화처럼 표시됩니다. 값은 그대로 두고 모양만 바꾸려면 셀 서식에서 "
            "사용자 지정 형식 aaa 를 지정하세요."),)),
    ("회의록에 꼭 들어가야 하는 항목 알려 줘.",
     (("p", "일시와 장소, 참석자, 안건, 결정 사항, 담당자와 기한을 적으면 충분합니다. 논의 과정은 결정에 영향을 준 내용만 짧게 남기세요."),)),
)
AI_GREEN = "#2f7d6d"


def _answer_rows(p, blocks, w):
    """답을 화면의 줄 단위로: (높이, 종류, 내용)."""
    rows = []
    for kind, val in blocks:
        if kind == "h":
            rows.append((38, "h", val))
        elif kind == "t":
            head = not rows or rows[-1][1] not in ("t", "th")
            rows.append((32, "th" if head else "t", val))
        else:
            if rows and rows[-1][1] in ("t", "th"):
                rows.append((12, "gap", ""))
            indent = 22 if kind == "b" else 0
            for i, t in enumerate(wrap(p, val, w - indent, 14)):
                rows.append((26, "b" if kind == "b" and i == 0 else "bc" if kind == "b" else "p", t))
            if kind == "p":
                rows.append((8, "gap", ""))
    return rows


def _draw_row(p, x, y, w, h, kind, val):
    ink = "#1f2328"
    if kind == "h":
        p.text(x, y + 23, val, 15.5, ink, bold=True, w=w)
    elif kind in ("b", "bc"):
        if kind == "b":
            p.circle(x + 9, y + 13, 2.3, "#44484e")
        p.text(x + 22, y + 13, val, 14, ink, w=w - 22)
    elif kind == "p":
        p.text(x, y + 13, val, 14, ink, w=w)
    elif kind in ("t", "th"):
        tw = min(w, 560)
        cols = (tw * .22, tw * .56, tw * .22)
        if kind == "th":
            p.fill(x, y, tw, h, "#f3f4f6")
            p.hline(x, y, tw, "#d8dade")
        cx = x
        for cell, cw in zip(val, cols):
            p.text(cx + 10, y + 16, cell, 13, ink, bold=kind == "th", w=cw - 14)
            p.vline(cx, y, h, "#d8dade")
            cx += cw
        p.vline(cx, y, h, "#d8dade")
        p.hline(x, y + h - 1, tw, "#d8dade")


def _question(p, x, w, text):
    lines = wrap(p, text, min(520, w * .8) - 32, 14)
    bw = max(p.width(t, 14) for t in lines) + 32
    h = len(lines) * 24 + 20

    def draw(y):
        p.box(x + w - bw, y, bw, h, "#f0f1f4", r=18)
        for i, t in enumerate(lines):
            p.text(x + w - bw + 16, y + 22 + i * 24, t, 14, "#1f2328", w=bw - 24)
    return h + 24, draw


def _reply(p, x, w, rows, mark, done, cursor):
    """답 하나: 왼쪽 표식, 줄들, 다 썼으면 단추들."""
    off = 42 if mark else 0
    total = sum(r[0] for r in rows) + (44 if done else 12)

    def draw(y):
        if mark:
            p.circle(x + 14, y + 13, 14, AI_GREEN)
            p.glyph(0xE945, x + 14, y + 13, 13, "#ffffff")
        for h, kind, val in rows:
            _draw_row(p, x + off, y, w - off, h, kind, val)
            y += h
        if cursor:
            p.circle(x + off + 6, y + 4, 5, "#1f2328")
        if done:
            for i, code in enumerate((0xE8C8, 0xE8E1, 0xE8E0, 0xE72C)):
                if off + i * 34 + 24 <= w:
                    p.glyph(code, x + off + 8 + i * 34, y + 14, 14, "#6b7078")
    return total + 12, draw


def _ai_history(v, x, y, w, bottom):
    p = v.p
    p.fill(x, y, w, bottom - y, "#f7f7f8")
    _clip(p, x, y, w, bottom - y)
    p.box(x + 12, y + 14, w - 24, 38, "#ffffff", "#dcdee2", r=8)
    p.glyph(0xE710, x + 32, y + 33, 12, "#1f2328")
    p.text(x + 48, y + 33, "새 채팅", 13, "#1f2328", bold=True, w=w - 64)
    cy = y + 66
    limit = bottom - 56 if bottom - y >= 260 else bottom
    k = 0
    for title, items in HISTORY:
        if cy + 56 > limit:
            break
        p.text(x + 20, cy + 16, title, 11.5, "#7a7f87", bold=True)
        cy += 30
        for t in items:
            if cy + 34 > limit:
                break
            if k == 0:
                p.box(x + 8, cy, w - 16, 34, "#e6e8ec", r=8)
            p.text(x + 20, cy + 17, t, 13, "#2a2e34", w=w - 40)
            cy += 36
            k += 1
        cy += 8
    if limit < bottom:
        p.hline(x + 12, bottom - 52, w - 24, "#e2e4e8")
        _avatar(p, x + 30, bottom - 26, 13, "담당", "#4a6fa5")
        p.text(x + 52, bottom - 26, "내 계정", 13, "#2a2e34", w=w - 90)
        p.glyph(0xE713, x + w - 26, bottom - 26, 15, "#55595f")
    p.q.restore()
    p.vline(x + w - 1, y, bottom - y, "#e5e7eb")


def _ai_page(v, x0, y0, x1, y1):
    p = v.p
    W, H = x1 - x0, y1 - y0
    p.fill(x0, y0, W, H, "#ffffff")
    _clip(p, x0, y0, W, H)
    side = 260 if W >= 860 else 0
    if side:
        _ai_history(v, x0, y0, side, y1)
    x, w = x0 + side, W - side
    top = y0
    if H >= 220:
        used = p.text(x + 20, y0 + 25, "AI 도우미", 15, "#1f2328", bold=True, w=w - 40)
        p.chevron(x + 20 + used + 12, y0 + 26, "#6b7078", 3.5)
        if w >= 360:
            p.box(x + w - 96, y0 + 11, 76, 29, "#ffffff", "#dcdee2", r=8)
            p.text(x + w - 96, y0 + 25.5, "공유", 12.5, "#1f2328", w=76, align="c")
        top = y0 + 50
    pad = 24 if w >= 500 else 10
    cw = min(780, w - 2 * pad)
    cx = x + (w - cw) / 2
    done = v.step >= 25
    bottom = y1
    if H >= 200 and cw >= 100:
        note = H >= 300
        bottom = y1 - (104 if note else 72)
        p.box(cx, bottom + 10, cw, 56, "#ffffff", "#cfd2d8", r=28)
        p.glyph(0xE723, cx + 28, bottom + 38, 16, "#55595f")
        p.text(cx + 52, bottom + 38, "무엇이든 물어보세요", 14, "#8b9098", w=cw - 104)
        p.circle(cx + cw - 28, bottom + 38, 18, "#1f2328")
        if done:
            p.glyph(0xE74A, cx + cw - 28, bottom + 38, 14, "#ffffff")
        else:
            p.fill(cx + cw - 33, bottom + 33, 10, 10, "#ffffff")
        if note:
            p.text(cx, bottom + 85, "AI는 실수할 수 있어요. 중요한 내용은 확인하세요.", 11.5, "#8b9098", w=cw, align="c")
    if cw >= 90 and bottom - top >= 30:
        _clip(p, x, top, w, bottom - top)
        mark = cw >= 360
        width = cw - (42 if mark else 0)
        rows = _answer_rows(p, ANSWER, width)
        start = min(4, len(rows))
        shown = start + math.ceil((len(rows) - start) * min(v.step, 25) / 25)
        blocks = [_question(p, cx, cw, QUESTION), _reply(p, cx, cw, rows[:shown], mark, done, not done)]
        total = sum(h for h, _d in blocks)
        k = len(EXCHANGES) * 4
        while total < bottom - top - 20 or len(blocks) < 4:       # 위쪽의 지난 문답
            q, a = EXCHANGES[k % len(EXCHANGES)]
            k += 1
            pair = [_question(p, cx, cw, q), _reply(p, cx, cw, _answer_rows(p, a, width), mark, True, False)]
            blocks[:0] = pair
            total += sum(h for h, _d in pair)
        cy = bottom - total
        for h, draw in blocks:
            if cy + h > top and cy < bottom:
                draw(cy)
            cy += h
        p.q.restore()
    p.q.restore()


def ai(v):
    frame(v, "AI 도우미", ("assistant.example.kr", "/chat"), _ai_page, (.3, 1.0))


ICONS["messenger"] = _messenger_icon
ICONS["meeting"] = _meeting_icon
DRAW = {"messenger": messenger, "meeting": meeting, "ai": ai}
STEPS = {"meeting": lambda sec: int(sec), "ai": lambda sec: min(25, int(sec // 3))}
