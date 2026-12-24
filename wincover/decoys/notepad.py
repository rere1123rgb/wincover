# -*- coding: utf-8 -*-
"""메모장."""
import datetime

from .base import ICONS, caption_buttons, wrap


# ───────────────────────── 메모장 ─────────────────────────

TASKS = ("주간 회의 자료 취합 - 오전 중 완료", "비품 신청서 확인 후 결재 올리기", "프린터 2층 토너 교체 요청",
         "거래 명세서와 입고 수량 대조", "오후 3시 회의실 예약 확인", "월간 점검표 작성 (누락 항목 2건 보완)",
         "공용 폴더 정리: 지난 자료는 보관함으로 이동", "신규 서식 배포 안내문 초안", "교육 참석 명단 갱신",
         "견적서 3건 비교표 정리", "지난주 요청 사항 처리 현황 정리", "회의록 공유 및 후속 조치 담당 지정",
         "소모품 재고 확인 - A4 용지 5박스 남음", "보안 교육 이수 여부 점검", "분기 보고서 1차 검토 의견 반영",
         "파일 이름 규칙 정리해서 팀에 공유", "회의실 장비 점검 (화면 케이블 교체)", "다음 주 일정표 업데이트",
         "출장비 정산 서류 확인", "우편물 발송 목록 정리", "자산 관리 대장 최신화", "업무 매뉴얼 3장 수정",
         "방문 일정 확인 후 좌석 배치", "백업 상태 점검 및 기록")


def _notes(now):
    """오늘부터 거꾸로 평일마다 적은 업무 메모."""
    out = ["[업무 메모]", ""]
    day = datetime.date(now.tm_year, now.tm_mon, now.tm_mday)
    k = 0
    for i in range(40):
        while day.weekday() >= 5:
            day -= datetime.timedelta(days=1)
        out.append(f"■ {day.month}/{day.day} ({'월화수목금'[day.weekday()]})")
        for _ in range(5 - i % 2):
            out.append("  - " + TASKS[k % len(TASKS)])
            k += 7 if k % len(TASKS) != 17 else 8
        out.append("")
        day -= datetime.timedelta(days=1)
    return out


def notepad(v):
    p, W, H = v.p, v.W, v.H
    d = v.dark
    strip, bar, body, ink, sub, line = (("#202020", "#2c2c2c", "#272727", "#ffffff", "#c5c5c5", "#3a3a3a") if d else
                                        ("#e8e8e8", "#f9f9f9", "#f9f9f9", "#1a1a1a", "#5d5d5d", "#e5e5e5"))
    p.fill(0, 0, W, H, body)
    y = 0
    if v.caption:
        p.fill(0, 0, W, 40, strip)
        bw = caption_buttons(v, 32, ink)
        x = 46 if W >= 260 else 8
        if x > 8:
            p.icon("notepad", 16, 14, 16)
        tw = min(232, W - bw - x - (40 if W >= 320 else 4))
        if tw >= 40:
            p.q.save()
            p.q.setClipRect(p.rect(0, 0, W, 40))
            p.box(x, 8, tw, 40, bar, r=8)
            p.q.restore()
            close = tw >= 90
            p.text(x + 12, 24, v.name, 12, ink, w=tw - (44 if close else 18))
            if close:
                p.glyph(0xE8BB, x + tw - 20, 24, 9, ink)
            if W >= 320:
                p.glyph(0xE710, x + tw + 22, 24, 11, ink)
        y = 40
    status = H - 32 if H - y >= 130 else H
    if H - y >= 90:
        p.fill(0, y, W, 40, bar)
        x = 8
        for t in ("파일", "편집", "보기"):
            if x + 46 > W:
                break
            p.text(x, y + 20, t, 14, ink, w=46, align="c")
            x += 50
        if W >= 380:
            p.glyph(0xE713, W - 24, y + 20, 16, ink)
        if W >= 720:
            cx = max(x + 40, W / 2 - 150)
            p.text(cx - 8, y + 20, "H1", 13, ink)
            p.chevron(cx + 20, y + 20, sub)
            p.glyph(0xE8FD, cx + 52, y + 20, 15, ink)
            p.chevron(cx + 72, y + 20, sub)
            p.text(cx + 99, y + 20, "B", 15, ink, bold=True)
            p.text(cx + 131, y + 20, "I", 15, ink, italic=True)
            p.text(cx + 159, y + 20, "S", 15, ink)
            p.hline(cx + 156, y + 20, 14, ink)
            p.glyph(0xE71B, cx + 196, y + 20, 15, ink)
            p.box(cx + 220, y + 13, 14, 14, line=ink)
            p.hline(cx + 220, y + 20, 14, ink)
            p.vline(cx + 227, y + 13, 14, ink)
            p.chevron(cx + 246, y + 20, sub)
        y += 40
        p.hline(0, y - 1, W, line)
    # 본문
    lh, size = 19, 14.5
    bottom = status - 4
    cy, caret, place = y + 8, None, (1, 1)
    notes = _notes(v.now)
    for row, text in enumerate(notes):
        indent = text[:len(text) - len(text.lstrip(" "))]
        for k, part in enumerate(wrap(p, text.strip(), W - 34, size, "mono") if text else [""]):
            if cy + lh > bottom:
                break
            part = indent + part
            used = p.text(10, cy + lh / 2, part, size, ink, "mono") if part else 0
            if row <= 6 and k == 0:                          # 커서는 오늘 적은 마지막 줄 끝
                caret, place = (10 + used, cy), (row + 1, len(part) + 1)
            cy += lh
        else:
            continue
        break
    if caret:
        p.vline(caret[0] + 1, caret[1] + 1, 17, ink, max(1, int(p.s)))
    if status < H:
        p.fill(0, status, W, H - status, bar)
        p.hline(0, status, W, line)
        cy = status + 16
        chars = sum(len(t) + 1 for t in notes[:60])
        rx = W
        right = [("UTF-8", 120), ("Windows (CRLF)", 140), ("100%", 60)]
        need = 220 if W >= 520 else 0
        for t, w in right:
            if rx - w < max(need, 130):
                break
            rx -= w
            p.vline(rx, status + 7, 18, line)
            p.text(rx + 16, cy, t, 12, sub, w=w - 20)
        x = 24 if W >= 300 else 10
        for t, w in ((f"줄 {place[0]}, 열 {place[1]}", 100), (f"{chars:,}자", 76), ("일반 텍스트", 110)):
            tw = p.width(t, 12)
            if x + tw > rx - 12:
                break
            p.text(x, cy, t, 12, sub)
            x += max(w, tw + 24)
            if x + 40 < rx:
                p.vline(x - 12, status + 7, 18, line)


def _icon(p):
    p.box(4, 4, 24, 27, "#4cc2f1", r=3)
    p.box(4, 4, 24, 21, "#8fdcfa", r=3)
    for i in range(4):
        p.fill(9, 11 + i * 4.5, 14, 2, "#17698f")
    for i in range(4):
        p.fill(7.5 + i * 5, 1.5, 2.5, 6, "#3d4750")


ICONS["notepad"] = _icon
DRAW = {"notepad": notepad}
