# -*- coding: utf-8 -*-
"""위장 화면: 평범한 사무용 프로그램 창이나 Windows 화면을 필요한 크기 그대로 그린다(잘라 붙이지 않는다)."""
import datetime
import threading
import time
import traceback
from collections import OrderedDict

from PySide6.QtGui import QColor, QImage, QPainter

from . import browser, code, dino, documents, mail, notepad, office, screens, study, talk, terminal, tools, work
from . import taskbar as bars
from .base import NEW_WINDOWS, SWITCH, Pen, Win, done_day

GROUPS = (      # 고를 때의 묶음: (이름, ((이름표, 보이는 이름), …))
    ("문서", (("excel", "엑셀"), ("word", "워드"), ("powerpoint", "파워포인트"), ("hwp", "한글"), ("pdf", "PDF 문서"), ("notepad", "메모장"))),
    ("업무", (("mail", "메일함"), ("calendar", "일정표"), ("messenger", "업무 메신저"), ("meeting", "화상 회의"), ("approval", "전자결재"),
             ("erp", "ERP"), ("explorer", "파일 탐색기"), ("lecture", "온라인 교육"))),
    ("컴퓨터", (("browser", "인터넷"), ("ai", "AI 채팅"), ("vscode", "코드 편집기"), ("terminal", "터미널"), ("dashboard", "서버 모니터링"),
              ("taskmgr", "작업 관리자"), ("cad", "도면"), ("install", "프로그램 설치"))),
    ("전체 화면", (("update", "Windows 업데이트"), ("bluescreen", "블루스크린"), ("chkdsk", "디스크 검사"), ("boot", "부팅 화면"),
               ("lock", "잠금 화면"), ("nosignal", "신호 없음"))),
    ("재미", (("hacker", "해커 화면"), ("dos", "도스 화면"), ("colorbar", "화면 조정"), ("broken", "깨진 화면"), ("offline", "인터넷 끊김"),
            ("dino", "인터넷 끊김 2"))))
KINDS = tuple(k for _name, kinds in GROUPS for k in kinds)
LABELS = dict(KINDS)
DEFAULT = "excel"
OLD_FILES = {"excel.png": "excel", "word.png": "word", "notepad.png": "notepad", "chrome.png": "browser", "vscode.png": "vscode"}
DEFAULT_NAMES = {"excel": "매출 현황", "word": "업무 추진 보고서", "powerpoint": "업무 추진 계획", "notepad": "업무 메모",
                 "browser": "스프레드시트 정리 방법", "vscode": "sales_report", "hwp": "회의 결과 보고", "pdf": "업무 처리 지침",
                 "mail": "받은 편지함", "calendar": "업무 일정", "messenger": "운영지원팀", "approval": "전자결재",
                 "explorer": "업무 자료", "lecture": "산업안전보건 교육", "terminal": "Windows PowerShell",
                 "dashboard": "서비스 현황", "install": "업무 관리 프로그램"}
EXT = {"excel": ".xlsx", "word": ".docx", "powerpoint": ".pptx", "notepad": ".txt", "vscode": ".py", "hwp": ".hwpx", "pdf": ".pdf"}

FULL = tuple(k for k, _name in GROUPS[3][1]) + ("hacker", "dos", "colorbar", "broken")     # 창이 아니라 모니터 전체로 보이는 화면
NO_POINTER = tuple(k for k in FULL if k != "lock")      # 마우스 포인터가 보이면 어색한 것
DARK = ("vscode", "terminal", "cad", "meeting")         # 늘 어두운 창
BACKS = dict(dict.fromkeys(FULL, "#000000"), update=screens.UPDATE_BACK, bluescreen="#0078d7", lock="#3d5a94", dos="#0000a8",
             **dict.fromkeys(DARK, "#1f1f1f"))          # 다 그릴 때까지 잠깐 보이는 바탕색(나머지는 흰색)
RINGS, ring_rect, paint_ring = screens.RINGS, screens.ring_rect, screens.paint_ring
DRAW, STEPS = {}, {}
for _m in (office, documents, notepad, mail, talk, work, study, browser, code, terminal, tools, screens, dino):
    DRAW.update(_m.DRAW)
    STEPS.update(getattr(_m, "STEPS", {}))


def kind_of(value):
    """설정에 적힌 위장 화면이 기본 위장 화면이면 그 이름(KINDS), 그림 파일이면 "". 옛 설정에는 그림 파일의 경로로 적혀 있다."""
    if value in LABELS:
        return value
    path = str(value or "").replace("/", "\\").lower()
    return OLD_FILES.get(path.rsplit("\\", 1)[-1], "") if "\\assets\\decoys\\" in path else ""


MOVING = (*RINGS, "dino")          # 일부가 부드럽게 움직이는 화면


def _bar(h, s, taskbar):
    """작업 표시줄의 높이(물리 px)."""
    return min(h, int(round((48 if NEW_WINDOWS else 40) * s))) if taskbar else 0


def moving_rect(kind, w, h, scale=1.0, caption=True, taskbar=False):
    """draw() 가 그린 그림에서 계속 움직이는 부분(물리 픽셀). 인자는 draw() 와 같다."""
    if kind in RINGS:
        return ring_rect(kind, w, h, scale)
    w, h, s = max(1, int(w)), max(1, int(h)), max(.5, float(scale))
    return dino.layout(w, h - _bar(h, s, taskbar), s, caption)[0]


def paint_moving(kind, q, w, h, scale, sec, caption=True, taskbar=False):
    """moving_rect() 안만 바탕까지 다시 그린다."""
    if kind in RINGS:
        return paint_ring(kind, q, w, h, scale, sec)
    w, h, s = max(1, int(w)), max(1, int(h)), max(.5, float(scale))
    dino.paint_strip(q, *dino.layout(w, h - _bar(h, s, taskbar), s, caption), sec)


def step(kind, sec):
    """그 화면이 뜬 지 sec 초일 때의 장면 번호. 이 값이 바뀔 때마다 다시 그린다. 움직이지 않는 화면은 늘 0."""
    return STEPS[kind](sec) if kind in STEPS else 0


def phase(kind, now):
    """시계가 없는 kind 화면이 시각에 따라 달라지면 바뀌는 값: 보이는 날이 오늘에서 며칠 전인가(0 이하).
    시각과 상관없는 화면은 늘 0."""
    if kind not in SWITCH:
        return 0
    return (done_day(now, kind) - datetime.date(now.tm_year, now.tm_mon, now.tm_mday)).days


def draw(kind, w, h, scale=1.0, name="", caption=True, taskbar=False, dark=False, now=None, step=0, sec=1.0,
         born=None):
    """kind 화면을 w×h 물리 픽셀로 그린다(Format_RGB32).

    scale=DPI/96, name=문서 이름, caption=False 면 제목 줄 없이(진짜 제목 줄이 위에 남는 경우),
    taskbar=True 면 모니터 전체(최대화 창 + 작업 표시줄), now=시계에 보일 time.struct_time, step=장면 번호(step()).
    모니터 전체로 보이는 화면(FULL)에는 창 모양과 작업 표시줄이 없다. sec 는 움직이는 부분(MOVING)의 시각.
    born=이 화면이 처음 뜬(장면 0 이 시작한) time.time(). 화면에 이미 있는 줄의 시각은 이것으로 정한다.
    """
    kind = kind if kind in LABELS else DEFAULT
    w, h, s, now = max(1, int(w)), max(1, int(h)), max(.5, float(scale)), now or time.localtime()
    full = kind in FULL
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor("#ffffff"))
    q = QPainter(img)
    q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    p = Pen(q, s)
    bar = _bar(h, s, taskbar and not full)
    name = " ".join((name or "").split())[:200] or DEFAULT_NAMES.get(kind, "")
    ext = EXT.get(kind, "")
    if ext and not name.lower().endswith(ext):
        name += ext
    q.save()
    q.setClipRect(0, 0, w, h - bar)
    DRAW[kind](Win(p, w / s, (h - bar) / s, name, caption and not full, taskbar, dark, now, step, sec, born))
    q.restore()
    if full:
        pass
    elif not taskbar:                                        # 창 테두리 1픽셀
        edge = QColor("#3f3f3f" if kind in DARK or dark and kind in ("notepad", "browser") else "#a9a9a9")
        q.fillRect(0, 0, 1, h, edge)
        q.fillRect(w - 1, 0, 1, h, edge)
        q.fillRect(0, h - 1, w, 1, edge)
        if caption:
            q.fillRect(0, 0, w, 1, edge)
    elif NEW_WINDOWS:
        bars.taskbar(p, w / s, (h - bar) / s, kind, dark, now)
    else:
        bars.taskbar10(p, w / s, (h - bar) / s, kind, now)
    q.end()
    return img


class Painter:
    """위장 화면을 따로 도는 스레드에서 그린다. 그리는 데 수십 ms 걸려서, 가림막을 옮기는 스레드에서 그리면 그동안
    가림막이 늦게 따라간다."""
    KEEP = 48 * 1024 * 1024         # 그려 둔 그림을 이만큼까지만 들고 있는다(바이트). 지금 쓰는 것은 넘쳐도 버리지 않는다

    def __init__(self, done, log=print):
        self._done, self._log = done, log       # done(누구) = 부탁한 그림을 다 그렸다
        self._want = OrderedDict()              # 누구 -> (그림 이름, 그리는 함수). 가장 나중에 부탁한 것만
        self._got = OrderedDict()               # 그림 이름 -> QImage
        self._using = {}                        # 누구 -> 지금 쓰는 그림 이름
        self._last = {}                         # 누구 -> 마지막으로 다 그린 (그림 이름, QImage)
        self._cv = threading.Condition()
        self._thread = None

    def warm(self):
        """작은 그림을 하나 그려서 글꼴을 미리 읽어 둔다."""
        self.get(None, "warm", lambda: draw(DEFAULT, 400, 300))

    def get(self, who, key, make):
        """그려 둔 그림. 없으면 그려 달라고 해 두고 None."""
        with self._cv:
            if who is not None:
                self._using[who] = key
            im = self._got.get(key)
            if im is not None:
                self._got.move_to_end(key)
                self._want.pop(who, None)
            elif self._want.get(who, (None,))[0] != key:
                self._want[who] = (key, make)
                if self._thread is None:
                    self._thread = threading.Thread(target=self._run, name="wincover-decoy", daemon=True)
                    self._thread.start()
                self._cv.notify()
            return im

    def last(self, who, same):
        """마지막으로 다 그린 그림. 이름이 same 으로 시작하지 않으면(다른 화면이나 크기) None."""
        with self._cv:
            key, im = self._last.get(who, ((), None))
            return im if key[:len(same)] == same else None

    def forget(self, who):
        """이제 위장 화면을 쓰지 않는다."""
        with self._cv:
            self._want.pop(who, None)
            self._last.pop(who, None)
            if self._using.pop(who, None):
                self._trim()

    def _trim(self):
        using, size = set(self._using.values()), sum(i.sizeInBytes() for i in self._got.values())
        for k in [k for k in self._got if k not in using]:
            if size <= self.KEEP:
                break
            size -= self._got.pop(k).sizeInBytes()

    def _run(self):
        while True:
            with self._cv:
                while not self._want:
                    self._cv.wait()
                who, (key, make) = next(iter(self._want.items()))
            try:
                im = make()
            except Exception:
                self._log("decoy error\n" + traceback.format_exc())
                im = None
            with self._cv:
                asked = who in self._want
                if asked and self._want[who][0] == key:
                    del self._want[who]
                if asked and im is not None:
                    self._last[who] = key, im
                if im is not None:
                    self._got[key] = im
                    self._trim()
            if im is not None:
                self._done(who)
