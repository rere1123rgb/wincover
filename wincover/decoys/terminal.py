# -*- coding: utf-8 -*-
"""터미널, 영화 속 해커 화면, 1990년대 도스 파일 관리자."""
import datetime
import math
import time

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QImage, QPainter

from . import realfonts as rf
from .base import ICONS, caption_buttons, font_of


def _hash(*n):
    """같은 입력에 늘 같은 0 이상의 정수."""
    h = 2166136261
    for a in n:
        h = ((h ^ (a & 0xffffffff)) * 16777619) & 0xffffffff
        h ^= h >> 13
    return h


def _wide(c):
    return "\u1100" <= c <= "\u11ff" or "\u3000" <= c <= "\u9fff" or "\uac00" <= c <= "\ud7a3" or "\uff01" <= c <= "\uff60"


def _cells(p, x, cy, s, size, color, cw, room, bold=False, wide=1.06):
    """고정폭 칸에 맞춰 쓴다(한글은 두 칸). room 칸을 넘으면 … 로 자른다. 쓴 칸 수를 돌려준다."""
    if room <= 0:
        return 0
    if len(s) + sum(map(_wide, s)) > room:
        n = used = 0
        while used + 1 + _wide(s[n]) <= room - 1:
            used += 1 + _wide(s[n])
            n += 1
        s = s[:n] + "…"
    col = start = 0
    for i, c in enumerate(s + "\0"):
        if c == "\0" or _wide(c):
            if i > start:
                part = s[start:i]
                if part.strip():
                    p.text(x + col * cw, cy, part, size, color, "mono", bold)
                col += i - start
            if c != "\0":
                p.text(x + col * cw, cy, c, size * wide, color, "mono", bold, cw * 2, "c")
                col += 2
            start = i + 1
    return col


# ───────────────────────── 터미널 ─────────────────────────

BG, FG, DIM = "#0c0c0c", "#cccccc", "#767676"
GREEN, CYAN, YELLOW, RED, WHITE, BLUE = "#16c60c", "#61d6d6", "#e5c07b", "#e74856", "#f2f2f2", "#5f9bff"
ROOT = "C:\\work\\report-batch"
AUTHORS = ("김민수", "이서연", "박지훈", "최유진", "정하늘")
JOBS = ("전표 자료 처리", "거래 내역 대사", "월 마감 집계", "첨부 파일 검증", "부서별 합계 갱신", "보고서 서식 변환")
WARNS = ("응답 지연 2.4초, 다시 시도합니다 (1/3)", "빈 적요 항목 3건을 기본값으로 채웠습니다",
         "중복 전표 번호 1건을 건너뜁니다", "임시 폴더 사용량 82%, 오래된 파일을 정리합니다", "환산 단위가 다른 행 2건을 확인하세요")


def _prompt(cmd, path=ROOT):
    head, _, rest = cmd.partition(" ")
    return [("PS ", GREEN), (path, CYAN), ("> ", WHITE), (head, "#f9f1a5"), (" " + rest if rest else "", FG)]


def _head(day, start):
    """일괄 작업이 시작되기 전까지의 화면. start = 작업의 첫 줄이 나온 때(time.time() 초)."""
    iso = day.isoformat()
    out = [[("Windows PowerShell", FG)], [("", FG)], _prompt("git status"),
           [("On branch ", FG), ("main", CYAN)], [("Your branch is up to date with 'origin/main'.", FG)],
           [("Changes not staged for commit:", FG)],
           [("        modified:   src/ledger/summary.py", RED)], [("        modified:   config/batch.yaml", RED)],
           [("", FG)], _prompt("git log --oneline -6")]
    commits = (("9f3c2a1", "월 마감 집계에 부서 코드 추가"), ("41be07d", "첨부 파일 검증 시 빈 파일 제외"),
               ("c8a95e4", "합계 반올림 방식 통일"), ("7d02f19", "보고서 서식 2차 검토 반영"),
               ("e5614bb", "실행 로그에 처리 건수 표시"), ("2aa9c73", "설정 파일 경로를 상대 경로로 변경"))
    for i, (h, msg) in enumerate(commits):
        refs = [(" (HEAD -> main, origin/main)", CYAN)] if not i else []
        out.append([(h, YELLOW)] + refs + [(" " + msg, FG), (f"  - {AUTHORS[i * 2 % 5]}", DIM)])
    out += [[("", FG)], _prompt(".\\build.ps1 -Configuration Release")]
    for i, (t, sec) in enumerate((("의존성 확인", "0.8"), ("설정 파일 검사", "0.3"), ("원본 컴파일 (128개)", "6.4"),
                                  ("자원 파일 복사", "1.1"), ("패키지 묶기", "3.7"), ("서명 및 검증", "0.9")), 1):
        out.append([(f"[{i}/6] ", CYAN), (t + " " + "." * (26 - len(t) - sum(map(_wide, t))) + " ", FG),
                    ("완료", GREEN), (f"  {sec}초", DIM)])
    out += [[("      [", FG), ("█" * 32, GREEN), ("] 100%  report-batch-2.8.1.zip (14.2 MB)", FG)],
            [("빌드 성공", GREEN), ("  경고 0, 오류 0, 걸린 시간 00:00:13", FG)], [("", FG)],
            _prompt("python -m pytest tests -q")]
    total = 0
    for name, n in (("test_loader.py", 24), ("test_ledger.py", 41), ("test_summary.py", 33), ("test_export.py", 18),
                    ("test_calendar.py", 12)):
        total += n
        out.append([(f"tests/{name:<20}", FG), ("." * n, GREEN), (" " * (44 - n) + f"{n:>3} 통과", GREEN)])
    out += [[(f"{total} 통과", GREEN), (", 0 실패, 1 건너뜀 (4.82초)", FG)], [("", FG)],
            _prompt(f"python run_batch.py --date {iso} --full"),
            [(f"{_clock(start - 4)}작업 시작: 기준일 {iso}, 대상 9,600건, 작업자 4", WHITE)],
            [(f"{_clock(start - 1)}설정 파일 config/batch.yaml 을 읽었습니다", FG)]]
    return out


def _clock(sec):
    return time.strftime("[%H:%M:%S] ", time.localtime(sec))


def _job(i, start):
    """일괄 작업의 i 번째 줄(i<0 은 앞서 돌린 작업)."""
    t = _clock(start + i * 9 // 4 if i >= 0 else start - 236 + i * 2)
    if i < 0:
        return [(t, DIM), (f"보관 파일 정리 {(-i * 17) % 1000 + 1:04}.dat ({_hash(i) % 900 + 40} KB) … ", FG), ("완료", GREEN)]
    block, pos = divmod(i, 25)
    done = (block * 24 + min(pos + 1, 24)) * 37
    part, total = done % 9600, f"{9600:,}"
    if pos == 24:
        return [(t, DIM), (f"── 중간 요약: 누적 {done:,}건, 정상 {done - block * 3 - 2:,}, 보류 {block * 3 + 2}, "
                           f"평균 {380 + _hash(i) % 90}건/초 ──", CYAN)]
    if _hash(i, 7) % 13 == 0:
        return [(t, DIM), ("경고: " + WARNS[_hash(i) % len(WARNS)], YELLOW)]
    return [(t, DIM), (f"{JOBS[block % len(JOBS)]} {part:,} / {total} 건 … ", FG), ("완료", GREEN),
            (f"   묶음 {done // 37:04}  {_hash(i) % 70 / 100 + .21:.2f}초  검증값 {_hash(i, 3):08x}", DIM)]


def _service(i, sec):
    """오른쪽 칸의 서버 기록."""
    t = _clock(sec)
    path = ("/api/reports", "/api/ledger/summary", "/api/files/upload", "/api/approvals", "/api/schedule",
            "/health", "/api/users/me", "/api/export/xlsx")[_hash(i, 1) % 8]
    ms = 12 + _hash(i, 2) % 240
    ip = f"192.0.2.{_hash(i, 3) % 200 + 10}"
    if i % 19 == 7:
        return [(t, DIM), ("WARN ", YELLOW), (f"느린 응답 {path} {ms * 9}ms", YELLOW)]
    if i % 31 == 11:
        return [(t, DIM), ("INFO ", CYAN), ("예약 작업 '일일 백업' 을 마쳤습니다", WHITE)]
    method = "POST" if "upload" in path or "export" in path else "GET "
    return [(t, DIM), ("INFO ", CYAN), (f"{method} {path:<20} ", FG), ("200", GREEN), (f"  {ms:>4}ms  {ip}", DIM)]


def _commit(i, today):
    """지난 커밋 기록(위가 최근)."""
    day = today - datetime.timedelta(days=i // 2 + 1)
    msg = ("합계 검산 로직 정리", "보고서 머리글 서식 수정", "누락된 부서 코드 처리", "실행 로그 형식 통일",
           "설정 예시 파일 갱신", "첨부 파일 이름 규칙 반영", "느린 조회 구간 개선", "시험 자료 추가")[_hash(i, 4) % 8]
    return [(f"{_hash(i, 8) & 0xfffffff:07x} ", YELLOW), (f"{day.isoformat()} ", CYAN), (f"{AUTHORS[_hash(i, 9) % 5]} ", GREEN),
            (msg, FG)]


def _copy(i, sec):
    """자료 복사 기록."""
    name = ("월간보고", "거래명세", "회의자료", "점검표", "결재문서", "교육자료")[_hash(i, 5) % 6]
    ext = ("xlsx", "docx", "pdf", "hwpx")[_hash(i, 6) % 4]
    return [(_clock(sec), DIM), ("복사 ", CYAN), (f"{name}_{_hash(i) % 900 + 100}.{ext} ", FG),
            (f"({_hash(i, 2) % 4000 + 12:,} KB) ", DIM), ("완료", GREEN)]


STEP = 3            # 터미널 장면 하나의 길이(초)


def _session(v, x, y, w, h, line, last, cursor_row):
    """x,y,w,h 칸에 line(i) 를 last 까지 아래에 붙여 그린다."""
    p = v.p
    size, lh = 14, 19
    cw = p.width("0" * 20, size, "mono") / 20
    cols, rows = int((w - 16) / cw), int((h - 8) / lh)
    if cols < 1 or rows < 1:
        return
    shown = min(rows, last + 2000)
    top = y + h - 4 - shown * lh
    for r in range(shown):
        cy = top + r * lh + lh / 2
        col = 0
        for text, color in line(last - (shown - 1 - r)):
            col += _cells(p, x + 8 + col * cw, cy, text, size, color, cw, cols - col)
            if col >= cols:
                break
        if cursor_row and r == shown - 1 and col < cols:
            p.fill(x + 8 + col * cw, cy - 8, cw, 16, "#cccccc")


def terminal(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, BG)
    y = 0
    if v.caption:
        y = min(40, H)
        p.fill(0, 0, W, y, "#2b2b2b")
        bw = caption_buttons(v, 40, "#ffffff")
        room = W - bw - 8
        tw = min(240, room - (70 if room >= 200 else 0))
        p.q.save()
        p.q.setClipRect(p.rect(0, 0, max(0, W - bw), y))
        if tw >= 40:
            p.box(8, 8, tw, 40, BG, r=8)
            x = 20
            if tw >= 90:
                p.icon("terminal", x, 16, 16)
                x += 24
            close = tw >= 130
            p.text(x, 24, v.name, 12, "#ffffff", w=tw - x + 8 - (34 if close else 6))
            if close:
                p.glyph(0xE8BB, tw - 10, 24, 9, "#cccccc")
            x = 8 + tw
            if room - x >= 240:
                p.icon("terminal", x + 14, 16, 16)
                p.text(x + 38, 24, "빌드 서버", 12, "#b4b4b4", w=130)
                p.glyph(0xE8BB, x + 188, 24, 9, "#9a9a9a")
                p.vline(x + 208, 16, 16, "#555555")
                x += 208
            if room - x >= 62:
                p.glyph(0xE710, x + 20, 24, 11, "#dddddd")
                p.chevron(x + 48, 24, "#dddddd")
        p.q.restore()
    born = v.start(STEP)
    jobs = 19 + v.step + (v.step + 1) // 3              # 장면(3초)마다 한두 줄
    start = born + -19 * 9 // 4                         # 처음부터 있는 19줄은 뜨기 전에 나온 것
    today = datetime.date.fromtimestamp(born)
    head = _head(today, start)
    n = len(head)
    last = n + jobs

    def main(i):
        if i == last + 1:
            return []
        return head[i] if 0 <= i < n else _job(i - n if i >= n else i, start)

    count = 4 if W >= 4200 else 3 if W >= 2800 else 2 if W >= 1400 else 1
    if count == 1:
        _session(v, 0, y, W, H - y, main, last, True)
        return
    back = max(int((H - y - 8) / 19) - 1, 30)
    extra = v.step * 2 // 3
    panes = [(main, last, True)]
    for cmd, path, line, end in (("Get-Content .\\logs\\service.log -Wait -Tail 200", "C:\\work\\portal", _service, back + extra),
                                 ("git log --date=short --pretty=format:\"%h %ad %an %s\"", ROOT, lambda i, _sec: _commit(i, today), back),
                                 (".\\sync.ps1 -Target D:\\backup -Watch", "C:\\work\\share", _copy, back + extra))[:count - 1]:
        first = _prompt(cmd, path)
        cursor = line in (_service, _copy)              # 실행이 끝난 git log 에는 커서가 없다
        panes.append((lambda i, first=first, line=line, end=end: first if i == 0 else line(i, born + (i - back) * 9 // 2), end, cursor))
    x = 0
    for k, (line, end, cursor) in enumerate(panes):
        wide = int(W * (1.2 if k == 0 else 1) / (count + .2))
        if k == count - 1:
            wide = W - x
        if k:
            p.vline(x, y, H - y, "#3d3d3d")
        _session(v, x + 1, y, wide - 1, H - y, line, end, cursor)
        x += wide


def _terminal_step(sec):
    return int(sec // STEP)


def _icon(p):
    p.box(2, 4, 28, 24, "#2f3440", r=4)
    p.box(2, 4, 28, 6, "#5b6272", r=3)
    p.path([(7, 14), (13, 18.5), (7, 23)], "#ffffff", 2.6)
    p.fill(16, 22, 9, 2.6, "#7fe0a0")


# ───────────────────────── 해커 화면 ─────────────────────────

HG, HD, HC, HA = "#39ff6a", "#1c9440", "#4de8ff", "#ffc247"
RAIN = ("アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン"
        "가나다라마바사아자차카타파하0123456789012345")
STEPS_LOG = (("방화벽 우회 중", HG, True), ("암호 해독 중", HG, True), ("ACCESS GRANTED", HC, False),
             ("커피 보충 필요", HA, False), ("위성 링크 동기화", HG, True), ("키보드를 아주 빠르게 두드리는 중", HG, False),
             ("REROUTING THROUGH 7 PROXIES", HG, False), ("가상의 메인프레임에 인사하는 중", HG, False),
             ("3D 화면 회전시키는 중", HG, True), ("FIREWALL: 'please' accepted", HC, False),
             ("선글라스 착용 확인", HG, False), ("경고: 누군가 뒤에 있는 것 같음", HA, False),
             ("진행 막대를 더 멋지게 만드는 중", HG, True), ("DOWNLOADING MORE RAM", HG, True),
             ("양자 햄스터 가동", HG, False), ("ENCRYPTION LAYER 5 BYPASSED", HC, False),
             ("점심 메뉴 데이터베이스 접속", HG, True), ("ENHANCE... ENHANCE...", HG, False))
# 대륙의 대략적인 외곽선(경도, 위도)
LANDS = (
    ((-168, 66), (-140, 70), (-95, 72), (-80, 62), (-55, 52), (-66, 44), (-76, 35), (-81, 25), (-97, 26), (-97, 18),
     (-83, 9), (-105, 20), (-115, 30), (-124, 40), (-135, 57), (-160, 55)),
    ((-80, 8), (-60, 10), (-35, -6), (-39, -15), (-48, -26), (-58, -38), (-68, -55), (-75, -45), (-70, -18), (-81, -5)),
    ((-52, 60), (-42, 60), (-20, 70), (-25, 82), (-60, 80), (-55, 70)),
    ((-10, 36), (-9, 43), (-1, 46), (-5, 50), (8, 54), (5, 60), (18, 70), (40, 68), (70, 73), (105, 77), (140, 72), (180, 68),
     (178, 62), (163, 60), (156, 51), (140, 54), (135, 44), (129, 35), (122, 39), (122, 30), (108, 21), (109, 11), (100, 13),
     (103, 2), (98, 8), (90, 22), (80, 8), (73, 19), (66, 25), (57, 25), (50, 30), (59, 22), (44, 12), (35, 28), (36, 36),
     (27, 37), (23, 38), (13, 45), (16, 38), (8, 44), (3, 43), (-5, 36)),
    ((-17, 15), (-10, 30), (-5, 36), (10, 37), (32, 31), (43, 12), (51, 12), (40, -3), (40, -16), (33, -26), (20, -35),
     (12, -18), (9, 3), (-8, 4)),
    ((113, -22), (131, -12), (137, -17), (142, -11), (153, -27), (147, -38), (132, -32), (115, -34)),
    ((-6, 50), (1, 51), (-2, 58), (-6, 58)), ((130, 31), (141, 36), (145, 44), (140, 42), (132, 34)),
    ((44, -16), (50, -15), (47, -25), (43, -23)), ((96, 5), (106, -6), (102, -5)), ((110, 1), (117, 6), (118, -3), (111, -3)),
    ((132, -2), (150, -10), (141, -9)), ((167, -45), (175, -37), (178, -38), (172, -44)))
NODES = ((-122, 38), (-74, 41), (-46, -23), (0, 51), (31, 30), (77, 28), (127, 37), (151, -34), (37, 56))
_land = []
BLOCK = {"A": "01110 10001 10001 11111 10001 10001 10001", "D": "11110 10001 10001 10001 10001 10001 11110",
         "E": "11111 10000 10000 11110 10000 10000 11111", "I": "11111 00100 00100 00100 00100 00100 11111",
         "M": "10001 11011 10101 10101 10001 10001 10001", "O": "01110 10001 10001 10001 10001 10001 01110",
         "R": "11110 10001 10001 11110 10100 10010 10001", "S": "01111 10000 10000 01110 00001 00001 11110",
         "T": "11111 00100 00100 00100 00100 00100 00100", "V": "10001 10001 10001 10001 10001 01010 00100",
         "Y": "10001 10001 01010 00100 00100 00100 00100", "0": "01110 10011 10101 10101 11001 10001 01110",
         "1": "00100 01100 00100 00100 00100 00100 01110", "2": "01110 10001 00001 00110 01000 10000 11111",
         "3": "11110 00001 00001 01110 00001 00001 11110", "4": "00010 00110 01010 10010 11111 00010 00010",
         "5": "11111 10000 11110 00001 00001 10001 01110", "6": "00110 01000 10000 11110 10001 10001 01110",
         "7": "11111 00001 00010 00100 01000 01000 01000", "8": "01110 10001 10001 01110 10001 10001 01110",
         "9": "01110 10001 10001 01111 00001 00010 01100", ":": "0 0 1 0 1 0 0", " ": "000 000 000 000 000 000 000"}


def _inside(x, y, poly):
    hit = False
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (y - ay) / (by - ay) * (bx - ax):
            hit = not hit
    return hit


def _dots():
    """육지 점의 (경도, 위도). 처음 한 번만 계산한다."""
    if not _land:
        _land.extend([(lon, lat) for lat in range(78, -57, -3) for lon in range(-177, 180, 3)
                      if any(_inside(lon, lat, poly) for poly in LANDS)])
    return _land


def _block_width(t):
    return sum(len(BLOCK[c].split()[0]) + 1 for c in t) - 1


def _block(p, x, y, t, u, color, glow):
    """5×7 점 글꼴로 크게 쓴다."""
    cells = []
    for c in t:
        rows = BLOCK[c].split()
        cells += [(x + i * u, y + j * u) for j, r in enumerate(rows) for i, b in enumerate(r) if b == "1"]
        x += (len(rows[0]) + 1) * u
    for a, b in cells:
        p.fill(a - u * .3, b - u * .3, u * 1.6, u * 1.6, glow)
    for a, b in cells:
        p.fill(a, b, u * .86, u * .86, color)


def _rain(v):
    p, W, H = v.p, v.W, v.H
    pitch = max(20.0, math.sqrt(W * H / 5200))
    size = pitch * .72
    f = font_of("ko", p.px(size))[0]
    p.q.setFont(f)
    cols, rows = int(W / pitch) + 1, int(H / pitch) + 1
    shades = [QColor(c) for c in ("#a8ffc4", "#2fbf58", "#23964a", "#1a7338", "#125428", "#0d3d1e", "#092a15")]
    batches = [[] for _ in shades]
    for c in range(cols):
        length = 8 + _hash(c, 1) % 18
        cycle = rows + length + _hash(c, 2) % 12
        for k in range(2):
            head = (_hash(c, 3) + k * cycle // 2 + v.step * (2 + _hash(c, 4) % 4)) % cycle
            for i in range(length):
                r = head - i
                if 0 <= r < rows:
                    batches[0 if i == 0 else 1 + i * 6 // length].append((c, r))
    for color, cells in zip(shades, batches):
        p.q.setPen(color)
        for c, r in cells:
            p.q.drawText(QPointF(p.px(c * pitch + 3), p.px(r * pitch + size)), RAIN[_hash(c, r) % len(RAIN)])


def _mono(p, x, cy, t, w, size=13, c=HG, bold=False):
    cw = p.width("0" * 20, size, "mono") / 20
    return _cells(p, x, cy, t, size, c, cw, int(w / cw), bold) * cw


def _bar(p, x, y, w, frac, color, h=10):
    n = max(1, int(w / 9))
    step = w / n
    for i in range(n):
        p.fill(x + i * step, y, max(1, step - 2), h, color if i < round(n * frac) else "#10351c")


def _hex(v, x, y, w, h):
    p, lh = v.p, 17
    cw = p.width("0" * 20, 13, "mono") / 20
    n = max(4, min(32, int((w / cw - 11) / 4)))
    for r in range(int(h / lh)):
        i = r + v.step * 3
        data = [_hash(i, j) % 256 for j in range(n)]
        line = f"{0x4F00 + i * n:08X}  " + " ".join(f"{b:02X}" for b in data) + "  " + \
            "".join(chr(b) if 33 <= b < 127 else "." for b in data)
        hot = _hash(i, 99) % 9 == 0
        _mono(p, x, y + r * lh + lh / 2, line, w, 13, HG if hot else HD)


def _log(v, x, y, w, h):
    p, lh = v.p, 19
    rows = int(h / lh)
    for r in range(rows):
        i = v.step * 2 + r + 60 - rows
        text, color, pct = STEPS_LOG[(i * 5 + i // len(STEPS_LOG)) % len(STEPS_LOG)]
        if pct:
            text += f" ... {100 if r < rows - 3 else 31 + _hash(i) % 60}%"
        elif color == HG:
            text += " ... OK"
        if i % 7 == 3:
            text = f"node 198.51.100.{_hash(i) % 250 + 1} 응답함 ({_hash(i, 2) % 90 + 4}ms)"
            color = HD
        used = _mono(p, x, y + r * lh + lh / 2, "> " + text, w, 13, color, color != HG and color != HD)
        if r == rows - 1 and used + 12 < w:
            p.fill(x + used + 4, y + r * lh + 3, 8, 14, HG)


def _bars(v, x, y, w, h):
    p, lh = v.p, 36
    names = ("MAINFRAME SYNC", "암호 해독", "방화벽 우회", "커피 잔량", "위성 업링크", "DECOY PACKETS", "서버실 조명 깜빡이기",
             "키보드 온도", "FLUX CAPACITOR", "긴장감", "배경음악 버퍼", "영화적 효과")
    cols = max(1, int(w / 420))
    cwid = (w - (cols - 1) * 24) / cols
    for i in range(min(len(names), max(0, int(h / lh)) * cols)):
        bx, by = x + i % cols * (cwid + 24), y + i // cols * lh
        pct = (_hash(i) % 100 + v.step * (3 + i % 5 * 2)) % 101
        color = HA if names[i] == "커피 잔량" else HC if i % 4 == 0 else HG
        if names[i] == "커피 잔량":
            pct = max(3, 40 - v.step * 2 % 38)
        p.text(bx, by + 10, names[i], 12, color, "mono", w=cwid - 50)
        p.text(bx + cwid - 46, by + 10, f"{pct:>3}%", 12, color, "mono", w=46, align="r")
        _bar(p, bx, by + 20, cwid, pct / 100, color, 9)


def _map(v, x, y, w, h):
    p = v.p
    mw = min(w, h * 2.4)
    mh = mw / 2.4
    ox, oy = x + (w - mw) / 2, y + (h - mh) / 2

    def pos(lon, lat):
        return ox + (lon + 180) / 360 * mw, oy + (80 - lat) / 140 * mh

    for k in range(1, 12):
        p.vline(ox + mw * k / 12, oy, mh, "#0b2a16")
    for k in range(1, 6):
        p.hline(ox, oy + mh * k / 6, mw, "#0b2a16")
    d = max(1.4, mw / 190)
    scan = (v.step * 37 + 100) % 360 - 180
    dim, lit = QColor("#1f9c46"), QColor("#8dffad")
    for lon, lat in _dots():
        a, b = pos(lon, lat)
        p.q.fillRect(p.rect(a - d / 2, b - d / 2, d, d), lit if 0 <= scan - lon < 18 else dim)
    p.vline(pos(scan, 0)[0], oy, mh, HG)
    for k in range(5):
        i = _hash(v.step // 2, k) % len(NODES)
        j = (i + 1 + _hash(k, v.step // 2 + 5) % (len(NODES) - 1)) % len(NODES)
        ax, ay = pos(*NODES[i])
        bx, by = pos(*NODES[j])
        lift = min(mh * .35, abs(bx - ax) * .3 + 12, min(ay, by) - y)
        pts = []
        for s in range(25):
            t = s / 24
            pts.append((ax + (bx - ax) * t, ay + (by - ay) * t - math.sin(math.pi * t) * lift))
        color = (HC, HA, HC, HG, HC)[k]
        p.path(pts, color, 1.3)
        m = pts[(v.step * 5 + k * 7) % 25]
        p.circle(m[0], m[1], 3, "#ffffff")
    for i, node in enumerate(NODES):
        a, b = pos(*node)
        p.circle(a, b, 3, HA)
        p.circle(a, b, 7, line=HA)
        if mw >= 620:
            p.text(a + 10, b + 9, f"NODE-{i + 1:02}", 11, HC, "mono")
    if h - mh >= 44:
        _mono(p, x, y + h - 9, f"추적 경로 5개 · 가상 노드 {len(NODES)}곳 · 지연 {40 + v.step * 7 % 55}ms", w, 12, HD)


def _radar(v, x, y, w, h):
    p = v.p
    listw = 150 if w - h >= 150 else 0
    r = min(w - listw, h) / 2 - 4
    if r < 24:
        return
    cx, cy = x + (w - listw) / 2, y + h / 2
    p.circle(cx, cy, r, "#04180b")
    angle = v.step * .9
    for k in range(24):
        a = angle - k * .045
        p.path([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a)), (cx + r * math.cos(a - .05), cy + r * math.sin(a - .05))],
               None, fill=f"#{int(110 * (1 - k / 24)):02x}39ff6a", close=True)
    for k in range(1, 5):
        p.circle(cx, cy, r * k / 4, line=HD)
    p.hline(cx - r, cy, r * 2, "#155c2b")
    p.vline(cx, cy - r, r * 2, "#155c2b")
    p.path([(cx, cy), (cx + r * math.cos(angle), cy + r * math.sin(angle))], HG, 1.8)
    for k in range(7):
        a, d = _hash(k, 11) % 628 / 100 + v.step * .03 * (k % 3), r * (.2 + _hash(k, 12) % 72 / 100)
        bx, by = cx + d * math.cos(a), cy + d * math.sin(a)
        color = HA if k == 2 else HG
        p.circle(bx, by, 3, color)
        p.circle(bx, by, 6, line=color)
    if listw:
        for i, name in enumerate(("고양이", "택배 기사", "팀장님?", "프린터", "자판기", "점심 메뉴", "금요일")):
            ry = y + 14 + i * 20
            if ry + 10 > y + h:
                break
            _mono(p, x + w - listw + 8, ry, f"T{i + 1} {name}", listw - 8, 12, HA if i == 2 else HG)


def _count(v, x, y, w, h):
    p = v.p
    left = 14 * 60 + 37 - v.step * 3 % 870
    t = f"00:{left // 60:02}:{left % 60:02}"
    u = min(w / _block_width(t), (h - 44) / 7)
    if u < 1.5:
        _mono(p, x, y + h / 2, "T-" + t, w, 14, HA, True)
        return
    top = y + (h - 7 * u - 30) / 2
    _block(p, x + (w - _block_width(t) * u) / 2, top, t, u, HA, "#30ffc247")
    p.text(x, top + 7 * u + 18, "커피 머신 점거까지", 13, HA, "ko", True, w, "c")


def _wave(v, x, y, w, h):
    p = v.p
    for k in range(1, 4):
        p.hline(x, y + h * k / 4, w, "#0b2a16")
    for n, color, amp in ((0, HG, .36), (1, HC, .22), (2, HA, .12)):
        pts = []
        for i in range(int(w / 6) + 1):
            t = i * 6
            a = math.sin(t / (23 + n * 9) + v.step * 1.3 + n) * math.sin(t / 97 + n * 2 + v.step)
            pts.append((x + min(t, w), y + h / 2 + h * amp * a + (_hash(i + v.step * 5, n) % 9 - 4) * .7))
        if len(pts) > 1:
            p.path(pts, color, 1.2)


def _procs(v, x, y, w, h):
    p, lh = v.p, 18
    names = ("matrix_painter", "coffee_daemon", "dramatic_beep", "green_text_gen", "progress_faker", "hoodie_service",
             "keyboard_clack", "zoom_enhance", "trace_animator", "snack_monitor", "cursor_blinker", "plot_twist")
    _mono(p, x, y + lh / 2, f"{'PID':<6}{'이름':<14}{'CPU':>6}  상태", w, 12, HC, True)
    for r in range(1, int(h / lh)):
        i = r - 1
        cpu = (_hash(i, v.step) % 620) / 10
        state = ("실행", "실행", "대기", "멋짐")[_hash(i, 5) % 4]
        _mono(p, x, y + r * lh + lh / 2, f"{1337 + i * 71:<6}{names[i % len(names)]:<16}{cpu:>5.1f}%  {state}", w, 12,
              HA if cpu > 55 else HG)


def _pane(v, x, y, w, h, title, body):
    p = v.p
    if w < 80 or h < 60:
        return
    p.box(x, y, w, h, "#e0010a05", HD)
    p.fill(x + 1, y + 1, w - 2, 21, "#0c3219")
    p.text(x + 8, y + 12, title, 12, "#b8ffcb", "mono", True, w - 60 if w >= 150 else w - 12)
    if w >= 150:
        for i, c in enumerate((HD, HD, HG)):
            p.fill(x + w - 40 + i * 11, y + 8, 7, 7, c)
    for cx, cy, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
        p.path([(cx + dx * 10, cy), (cx, cy), (cx, cy + dy * 10)], HG, 2)
    p.q.save()
    p.q.setClipRect(p.rect(x + 2, y + 23, w - 4, h - 25))
    body(v, x + 10, y + 28, w - 20, h - 36)
    p.q.restore()


HEX = ("HEX DUMP :: 0x4F00", _hex)
LOG = ("작전 로그 :: mission.log", _log)
MAP = ("GLOBAL TRACE :: 세계 지도", _map)
BARS = ("진행 상황 :: PROGRESS", _bars)
RADAR = ("SCOPE :: 주변 탐지", _radar)
COUNT = ("COUNTDOWN", _count)
WAVE = ("SIGNAL :: 파형 분석", _wave)
PROCS = ("PROCESS :: 가짜 작업 목록", _procs)


def _columns(W):
    """폭에 따른 세로 단: (폭 비율, ((칸, 높이 비율), …))."""
    a = (1.0, ((HEX, 1), (LOG, 1.15)))
    b = (1.55, ((MAP, 1.55), (BARS, 1)))
    c = (.95, ((RADAR, 1.3), (COUNT, .75), (PROCS, 1)))
    d = (1.0, ((WAVE, .8), (PROCS, 1), (HEX, 1)))
    e = (1.0, ((LOG, 1.2), (WAVE, .8), (BARS, 1)))
    if W >= 3200:
        return (d, a, b, c, e)
    if W >= 2400:
        return (a, b, c, e)
    if W >= 1100:
        return (a, b, c)
    if W >= 680:
        return (a, (1.3, ((MAP, 1), (RADAR, 1), (BARS, .9))))
    return ((1, ((MAP, .8), (LOG, 1.2), (BARS, .8), (HEX, 1))),)


def hacker(v):
    p, W, H = v.p, v.W, v.H
    p.fill(0, 0, W, H, "#010502")
    if W < 8 or H < 8:
        return
    _rain(v)
    title = "SYSTEM OVERRIDE"
    y = 0
    u = min((W - 60) / _block_width(title), H * .1 / 7, 14)
    if u >= 2:
        tw, th = _block_width(title) * u, 7 * u
        y = max(10, u * 2)
        p.fill((W - tw) / 2 - 20, y - 8, tw + 40, th + 16, "#d8000000")
        _block(p, (W - tw) / 2, y, title, u, HG, "#2a39ff6a")
        side = (W - tw) / 2 - 44
        if side >= 190:
            for i, (l, r) in enumerate((("● 접속 상태: 매우 수상함", "위협 수준: 커피"), ("● 위장 신분: 평범한 사원", "연출 모드 ON"))):
                cy = y + th / 2 - 11 + i * 22
                for bx, t in ((10, l), (W - 22 - p.width(r, 13, "ko"), r)):
                    p.fill(bx, cy - 10, p.width(t, 13, "ko") + 12, 20, "#d8000000")
                p.text(16, cy, l, 13, HA if i else HG, "ko", w=side)
                p.text(W - 16 - side, cy, r, 13, HG if i else HA, "ko", w=side, align="r")
        y += th + max(12, u * 2)
    foot = 24 if H >= 240 else 0
    gap = 10 if W >= 600 else 6
    m = gap if W >= 600 else 4
    y = max(y, m)
    area = H - y - foot - m
    cols = _columns(W)
    total = sum(c[0] for c in cols)
    free = W - 2 * m - gap * (len(cols) - 1)
    x = m
    for weight, panes in cols:
        cw = free * weight / total
        panes = panes[:max(1, int(area // 130))]
        parts = sum(h for _pane_, h in panes)
        py = y
        for (name, body), share in panes:
            ph = (area - gap * (len(panes) - 1)) * share / parts
            _pane(v, x, py, cw, ph, name, body)
            py += ph + gap
        x += cw + gap
    if foot:
        p.fill(0, H - foot, W, foot, "#0c3219")
        x = 12
        for t, c in (("ROOT@MOVIE-SET", HG), (f"SESSION #{0x7A3F + v.step:X}", HC), ("패킷 " + f"{48213 + v.step * 977:,}", HG),
                     ("암호화: 아주 강함 (기분상)", HG), ("경고 0", HG), ("팝콘을 준비해 주세요", HA)):
            tw = p.width(t, 12, "mono")
            if x + tw > W - 12:
                break
            p.text(x, H - foot / 2, t, 12, c, "mono")
            x += tw + 36


def _hacker_step(sec):
    return int(sec // 3)


# ───────────────────────── 도스 ─────────────────────────

NAVY, DCYAN, DGREY, DWHITE, DYELLOW, DBLACK = "#0000a8", "#00a8a8", "#a8a8a8", "#ffffff", "#ffff55", "#000000"
LCYAN = "#55ffff"
ROOT_DIRS = ("DOS", "HWP", "GAME", "UTIL", "WINDOWS", "WORK", "DATA", "TELE", "VACCINE", "BACKUP")
ROOT_FILES = (("AUTOEXEC.BAT", 512), ("CONFIG.SYS", 384), ("COMMAND.COM", 54645), ("IO.SYS", 40774), ("MSDOS.SYS", 38138),
              ("HIMEM.SYS", 29136), ("MENU.BAT", 1205), ("MOUSE.COM", 56408), ("CONFIG.BAK", 362), ("AUTOEXEC.OLD", 488),
              ("README.TXT", 8231), ("PATH.BAT", 146), ("HAN.COM", 27190), ("SCAN.LOG", 3072), ("WINA20.386", 9349),
              ("EMM386.EXE", 120926), ("SMARTDRV.EXE", 45145), ("MEMO.TXT", 1834))
WORK_DIRS = ("MUNSEO", "JARYO", "OLD")
WORK_FILES = (("BOGOSEO.HWP", 48128), ("JANGBU.WK1", 26880), ("HOEUI.HWP", 15872), ("GYEHOEK.HWP", 33280),
              ("MYEONGDAN.DBF", 91204), ("GEUBYEO.WK1", 18432), ("GONGMUN1.HWP", 9216), ("GONGMUN2.HWP", 9728),
              ("YESAN95.WK1", 42496), ("JAEGO.DBF", 133572), ("ANNAE.TXT", 2310), ("SEOSIK.HWP", 12288),
              ("BACKUP.BAT", 214), ("JUSOROK.DBF", 57344), ("ILJI.HWP", 21504), ("PYOJI.PCX", 38912),
              ("CHULJANG.HWP", 11264), ("BIPUM.WK1", 7680), ("HOEBI.WK1", 6144), ("TONGGYE.PRG", 4521))
MENU = ("왼쪽", "파일", "명령", "선택사항", "오른쪽")
KEYS = ("도움말", "메뉴", "보기", "편집", "복사", "이동", "새디렉터리", "삭제", "풀다운", "끝")


class _Grid:
    """도스의 글자 화면: 80열, 글자 8×16 점(한글 16×16). 작은 그림에 그린 뒤 창에 꽉 차게 키운다.
    fill·text 는 칸 좌표, line·dot 은 점 좌표."""

    cw, ch = 8, 16

    def __init__(self, v):
        d = v.p.q.device()
        self.out = v.p.q
        self.w, self.h = d.width(), d.height()
        cell = max(14, v.H / 50, min(v.H / 25, v.W / 40))
        cols = int(v.W / (cell / 2))
        if v.W <= v.H * 2.5:            # 아주 납작한 창만 80열보다 넓게
            cols = min(cols, 80)
        self.cols = max(1, min(cols, self.w // self.cw))
        self.rows = max(1, min(int(v.H / cell), self.h // self.ch))
        self.im = QImage(self.cols * self.cw, self.rows * self.ch, QImage.Format_RGB32)
        self.im.fill(QColor(DBLACK))
        self.q = QPainter(self.im)
        self.q.setFont(rf.bitmap_font(self.ch, mono=True))

    def show(self):
        self.q.end()
        rf.enlarge(self.out, self.im, 0, 0, self.w, self.h)

    def dot(self, x, y, w, h, color):
        self.q.fillRect(int(x), int(y), int(w), int(h), QColor(color))

    def fill(self, c, r, n, color, rows=1):
        self.dot(c * self.cw, r * self.ch, n * self.cw, rows * self.ch, color)

    def text(self, c, r, s, color, room=None):
        room = self.cols - c if room is None else min(room, self.cols - c)
        self.q.setPen(QColor(color))
        col = 0
        for ch in s:
            n = 1 + _wide(ch)
            if col + n > room:
                break
            if ch != " ":
                self.q.drawText((c + col) * self.cw, r * self.ch + 13, ch)
            col += n
        return col

    def x(self, c):
        return c * self.cw + self.cw // 2

    def y(self, r):
        return r * self.ch + self.ch // 2

    def line(self, a, b, color):
        """가로 또는 세로로 한 점 굵기."""
        (x0, y0), (x1, y1) = sorted((a, b))
        self.dot(x0, y0, int(x1) - int(x0) + 1, int(y1) - int(y0) + 1, color)

    def frame(self, c, r, w, h, color):
        """이중선 테두리."""
        x0, x1, y0, y1 = self.x(c), self.x(c + w - 1), self.y(r), self.y(r + h - 1)
        for d in (-2, 2):
            corners = ((x0 + d, y0 + d), (x1 - d, y0 + d), (x1 - d, y1 - d), (x0 + d, y1 - d))
            for a, b in zip(corners, corners[1:] + corners[:1]):
                self.line(a, b, color)


def _listing(dirs, files, count):
    """(이름, 크기, 날짜, 시각) 목록. 모자라면 지난 자료 파일을 만들어 채운다."""
    out = [(d, None) for d in dirs] + list(files)
    k = 0
    while len(out) < count:
        k += 1
        out.append((f"{('JARYO', 'BOGO', 'MEMO', 'HOEGYE')[k % 4]}{k:03}.{('HWP', 'TXT', 'WK1', 'DBF')[k * 3 % 4]}",
                    1024 + _hash(k) % 60000))
    rows = []
    for name, size in out:
        h = _hash(*map(ord, name))
        date = f"{1994 + h % 3}-{h // 3 % 12 + 1:02}-{h // 37 % 28 + 1:02}"
        rows.append((name, size, date, f"{8 + h // 11 % 11:02}:{h // 101 % 60:02}"))
    return rows


def _panel(g, c, w, h, path, rows, parent, selected):
    """c 열부터 너비 w, 1행부터 높이 h 인 파일 창."""
    g.fill(c, 1, w, NAVY, h)
    g.frame(c, 1, w, h, LCYAN)
    title = f" {path} "
    tc = c + max(1, (w - len(title)) // 2)
    g.fill(tc, 1, min(len(title), w - 2), DCYAN if selected is not None else NAVY)
    g.text(tc, 1, title, DBLACK if selected is not None else LCYAN, w - 2)
    inner = w - 2
    short = inner < 40                      # 80열에서는 연도를 두 자리로
    cols = [("크기", 9), ("날짜", 8 if short else 10), ("시각", 5)]
    while cols and inner - sum(n + 1 for _, n in cols) < 13:
        cols.pop()
    namew = inner - sum(n + 1 for _, n in cols)
    starts, at = [], c + 1 + namew
    for _, n in cols:
        starts.append(at + 1)
        at += n + 1
    info = h >= 9
    listh = h - 3 - (3 if info else 0)
    if listh < 1:
        return
    g.text(c + 1 + max(0, (namew - 4) // 2), 2, "이름", DYELLOW, namew)
    for (label, n), s in zip(cols, starts):
        g.text(s + (n - 4) // 2, 2, label, DYELLOW, n)
        g.line((g.x(s - 1), g.y(1) + g.ch * .2), (g.x(s - 1), g.y(2 + listh) + g.ch * .5), DCYAN)
    items = ([("..", None, "1994-03-02", "09:00")] if parent else []) + rows
    for i, (name, size, date, tm) in enumerate(items[:listh]):
        r = 3 + i
        on = i == selected
        if on:
            g.fill(c + 1, r, inner, DCYAN)
        folder = size is None
        color = DBLACK if on else DWHITE if folder else DYELLOW if name.endswith((".BAT", ".COM", ".EXE", ".SYS")) else LCYAN
        base, _, ext = name.partition(".") if name != ".." else (name, "", "")
        if namew >= 13:
            g.text(c + 1, r, base, color, 8)
            g.text(c + 10, r, ext, color, 3)
        else:
            g.text(c + 1, r, name, color, namew)
        values = {"크기": "<DIR>" if folder else f"{size:,}", "날짜": date[2:] if short else date, "시각": tm}
        for (label, n), s in zip(cols, starts):
            g.text(s + n - len(values[label]), r, values[label], color, n)
        if on:
            for s in starts:
                g.line((g.x(s - 1), r * g.ch), (g.x(s - 1), (r + 1) * g.ch), DBLACK)
    if not info:
        return
    sep = 3 + listh
    g.line((g.x(c), g.y(sep)), (g.x(c + w - 1), g.y(sep)), LCYAN)
    pick = items[min(selected if selected is not None else 0, len(items) - 1)]
    size = "<DIR>" if pick[1] is None else f"{pick[1]:,}"
    g.text(c + 2, sep + 1, f"{pick[0]}  {size}  {pick[2]}", DWHITE, w - 4)
    files = [r for r in rows if r[1] is not None]
    g.text(c + 2, sep + 2, f"파일 {len(files)}개 {sum(r[1] for r in files):,} 바이트", DYELLOW, w - 4)


def dos(v):
    g = _Grid(v)
    _screen(g)
    g.show()


def _screen(g):
    cols, rows = g.cols, g.rows
    if cols < 4 or rows < 2:
        g.text(0, 0, "C:\\>_", DGREY)
        return
    bars = rows >= 6
    body = rows - (3 if bars else 1)
    if bars:
        g.fill(0, 0, cols, DCYAN)
        clock = "1996-10-21  15:24" if cols >= 60 else "15:24"
        at = 2
        for t in MENU:
            n = len(t) * 2
            if at + n > cols - len(clock) - 3:
                break
            g.text(at, 0, t, DBLACK)
            at += n + 4
        g.text(cols - len(clock) - 1, 0, clock, DBLACK)
    top = 0 if bars else -1
    if top == 0 and body >= 4 and cols >= 20:
        two = cols >= 56
        left = cols // 2 if two else 0
        count = body - 6 - 1
        if two:
            _panel(g, 0, left, body, "C:\\", _listing(ROOT_DIRS, ROOT_FILES, count), False, None)
        work = _listing(WORK_DIRS, WORK_FILES, count)
        sel = max(0, min(len(WORK_DIRS) + 1, body - 7))
        _panel(g, left, cols - left, body, "C:\\WORK", work, True, sel)
    elif not bars:
        for r, t in enumerate(("C:\\>CD WORK", "C:\\WORK>DIR /W", "BOGOSEO.HWP  JANGBU.WK1")[:rows - 1]):
            g.text(0, r, t, DGREY)
    r = rows - 2 if bars else rows - 1
    g.fill(0, r, cols, DBLACK)
    used = g.text(0, r, "C:\\WORK>", DGREY)
    g.fill(used, r, 1, DBLACK)
    g.dot(used * g.cw, r * g.ch + 13, g.cw, 2, DWHITE)
    if not bars:
        return
    _keys(g, rows - 1)


def _keys(g, r):
    """기능 키 줄. 다 들어가면 이름 길이에 맞춰 나누고, 아니면 고르게 나눠 자른다."""
    cols = g.cols
    n = max(1, min(10, cols // 6))
    need = [len(str(i + 1)) + len(KEYS[i]) * 2 + 1 for i in range(n)]
    spare = cols - sum(need)
    widths = [w + spare // n + (i < spare % n) for i, w in enumerate(need)] if spare >= 0 else \
        [(i + 1) * cols // n - i * cols // n for i in range(n)]
    at = 0
    for i, w in enumerate(widths):
        num, room = str(i + 1), w - len(str(i + 1)) - (i < n - 1)
        g.text(at, r, num, DWHITE, w)
        g.fill(at + len(num), r, room, DCYAN)
        g.text(at + len(num), r, KEYS[i], DBLACK, room)
        at += w


ICONS["terminal"] = _icon
DRAW = {"terminal": terminal, "hacker": hacker, "dos": dos}
STEPS = {"terminal": _terminal_step, "hacker": _hacker_step}
