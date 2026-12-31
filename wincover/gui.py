# -*- coding: utf-8 -*-
"""창가리기 화면(Qt): 핵심 동작(Core), 메인 창, 트레이, 업데이트 창. 설정 창은 settings_window.py.

상태의 단일 출처는 cfg(설정 dict)와 engine.snapshot() 이다.
무엇이 바뀌든 Core.changed 신호가 나가고, 메인 창과 트레이가 각자 refresh() 로 다시 그린다.
엔진 스레드의 on_change 는 queued 신호로 GUI 스레드에 넘긴다.
"""
import copy
import ctypes
import json
import os
import re
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext

from PySide6.QtCore import QEvent, QFileInfo, QObject, QPoint, QRect, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QCursor, QDesktopServices, QGuiApplication, QIcon, QImage, QKeySequence, QLinearGradient, QPainter,
                           QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QDialog, QFileIconProvider, QFrame, QGridLayout, QHBoxLayout,
                               QKeySequenceEdit, QLabel, QLayout, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QMessageBox, QProgressBar, QScrollArea, QSizePolicy, QStyle, QSystemTrayIcon,
                               QToolButton, QVBoxLayout, QWidget)

from . import APP_NAME, config, decoys, disguise, engine as eng, iconset, installer, labfx, lists, lock, meeting, ownicons, recall, shell, theme, uninstall
from . import version as _version
from .controls import (ClearEdit, ElidedLabel, FitScroll, HelpDot, OnScreen, Switch, ToastBar, broken, button, icon_button, label,
                       plain_tip, repolish, run, screen_at_cursor, set_checked, set_quietly, show_if)
from .engine import is_monitor, is_region
from .lab import LabWindow
from .notice import Notice, quiet
from .preview import PreviewWindow
from .scale import ScaleBox, Scaler, keep_inside, outside
from .theme import px
from .updater import UpdateCancelled, UpdateError, Updater
from .widgets import (CLICK_NOTE, FITS, MODES, STYLE_KEYS, EffectBar, EffectTile, RegionDialog, StyleDialog, any_hwnd,
                      boss_screen, form_line, normalize_exe, program_name)

# 프리셋에 담긴 것을 보여 줄 때: 고른 가림 효과에서 쓰지 않는 값은 뺀다
ONLY_FOR = {"strength": ("blur", "mosaic", "near"), "gray": ("blur", "mosaic", "near"), "dim": ("blur", "mosaic", "near"),
            "two_tone": ("blur", "mosaic", "near"), "color": ("solid",), "image": ("image",), "image_fit": ("image",),
            "hide_bar": ("hide",), "decoy_exe": ("decoy",), "decoy_title": ("decoy",), "decoy_image": ("decoy",), "decoy_name": ("decoy",)}
HOTKEY_KEYS = ("hotkey", "window_hotkey", "vanish_hotkey", "panic_hotkey", "reveal_key", "next_list_hotkey")
HOTKEY_COMMON = {"Ctrl+" + c for c in "ACFNOPSTVWXYZ"} | {"Alt+F4"}   # 전역 단축키로 잡으면 PC 전체에서 못 쓰게 된다
HOTKEY_LABELS = {"hotkey": "가리기 켜기/끄기", "window_hotkey": "현재 창 가리기",
                 "vanish_hotkey": "보스 키: 창 숨기기", "panic_hotkey": "보스 키: 화면 가리기",
                 "reveal_key": "키를 누르는 동안 보기", "next_list_hotkey": "다음 목록으로"}
BOSS_HELP = ("급할 때 단축키 한 번으로 목록에 있는 창을 숨기거나, 모니터 화면을 Windows 업데이트 화면이나 업무 화면으로 바꿔요.\n"
             "단축키를 다시 누르면 원래대로 돌아와요.")
IDLE_MODES = {"solid": "가리는 중인 곳을 단색으로", "all": "설정해 둔 가리기 모두 켜기"}
LOCK_MODES = {"solid": "화면 전체를 단색으로", "all": "설정해 둔 가리기 모두 켜기"}
PRESET_LABELS = {
    "cover_mode": "가림 효과", "strength": "강도", "gray": "흑백", "color": "색",
    "opacity": "투명도", "image": "이미지", "image_fit": "이미지 맞춤",
    "cover_text": "문구", "text_font": "글꼴", "text_size": "글자 크기",
    "text_color": "글자 색", "text_shadow": "글자 그림자", "text_underline": "글자 밑줄", "text_align": "문구 맞춤",
    "dim": "밝기", "two_tone": "저대비", "hide_bar": "작업 표시줄과 Alt+Tab에서도 숨기기", "decoy_exe": "위장 화면 프로그램",
    "decoy_title": "위장 화면 프로그램의 창", "decoy_image": "위장 화면", "decoy_name": "위장 화면 창 이름", "spot_mouse": "마우스 주변만 보기",
    "spot_caret": "글자 입력하는 곳도 보기", "spot_radius": "마우스 주변 범위", "spot_strength": "마우스 주변 선명도", "spot_shape": "마우스 주변 모양",
    "cover_titlebar": "제목 표시줄도 가리기", "click_through": "가려도 클릭 가능", "reveal_when_active": "사용 중에는 보기",
    "auto_apps": "항상 가릴 프로그램", "title_keywords": "항상 가릴 창 제목",
    "share_border": "가린 곳에 테두리 표시", "notify_cover": "Windows 알림 가리기",
    "notify_only_sharing": "알림은 방송·회의 중에만 가리기", "share_auto": "방송·회의 중 자동 가리기",
    "share_apps": "방송·회의 프로그램",
    "idle_cover_sec": "자리 비움 시 가리기", "idle_mode": "자리 비움 때 가리는 방법",
    "lock_cover": "화면 잠금 후에도 가려 두기", "lock_mode": "화면 잠금 후 가리는 방법",
    "reveal_typing": "입력 중에는 보기", "reveal_typing_sec": "입력을 멈춘 뒤 다시 가리기까지",
    "fade": "페이드 효과", "title_mask": "작업 표시줄 제목", "icon_mask": "작업 표시줄 아이콘", "preview_mask": "작업 표시줄 미리보기 가리기",
    "title_text": "바꿀 제목", "boss_style": "보스 키 화면", "boss_monitors": "보스 키: 모니터별 화면",
    "cover_mute": "가릴 때 소리도 끄기", "boss_mute": "보스 키(화면 가리기): PC 소리 끄기", "boss_click": "보스 키: 가려도 클릭 가능",
    "boss_button": "보스 키: 가림 풀기 버튼",
    "vanish_active": "보스 키(창 숨기기): 지금 쓰고 있는 창도 같이 숨기기", "vanish_mute": "보스 키(창 숨기기): PC 소리 끄기",
    "close_quits": "창을 닫으면 종료하기",
    "hide_mute": "숨긴 프로그램 소리 끄기", "hide_tray": "숨긴 프로그램 트레이 아이콘 숨기기", "hide_notify": "숨긴 프로그램 알림 숨기기",
}
VALUE_NAMES = {     # 화면에 보이는 말로
    "image_fit": dict(FITS), "text_align": {"left": "왼쪽", "center": "가운데", "right": "오른쪽"},
    "spot_shape": {"circle": "원", "band": "가로줄"},
    "title_mask": {"off": "그대로", "clear": "지우기", "custom": "바꾸기"},
    "idle_mode": IDLE_MODES, "lock_mode": LOCK_MODES,
}
MODE_NAMES = {k: t for k, t in MODES}


def josa(word, pair):
    """받침에 맞는 조사(pair: "을를"·"이가"·"은는"). 읽는 법을 알 수 없으면 '을(를)'처럼 둘 다 적는다."""
    w = re.sub(r"\s*\([^()]*\)\s*$", "", word).rstrip(" '\"’”)]}.…!?") or word
    c = w[-1:]
    if "가" <= c <= "힣":
        has = (ord(c) - 0xAC00) % 28 != 0
    elif c and c in "0123456789":
        has = c in "013678"             # 영 일 삼 육 칠 팔
    else:
        return "%s(%s)" % (pair[0], pair[1])
    return pair[0] if has else pair[1]


def _pv(key, v):
    """프리셋 값을 사람이 읽는 글로."""
    if key == "cover_mode":
        return MODE_NAMES.get(v, str(v))
    if key == "dim":                     # 화면에는 밝기(= 100 - dim)로 보인다
        try:
            return str(100 - int(v))
        except (TypeError, ValueError):
            return str(v)
    if isinstance(v, bool):
        return "켬" if v else "끔"
    if key in VALUE_NAMES:
        return VALUE_NAMES[key].get(v, str(v))
    if key == "opacity":
        return str(100 - int(v))
    if key == "text_size":
        return "%d px" % v if v else "자동"
    if key == "idle_cover_sec":
        return ("%d분" % round(v / 60) if v >= 60 else "%d초" % v) if v else "끔"
    if key == "reveal_typing_sec":
        return "%.1f초" % v
    if key == "panels":
        return "%d개" % len(v)
    if key == "share_apps":
        return ", ".join(dict.fromkeys(meeting.name(x) or app_label_short(x) for x in v)) or "기본값"
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v) if v else "없음"
    if key == "boss_style":
        return boss_screen(v)[1]
    if key == "boss_monitors":
        names = ["검은 화면" if x == "black" else "가리지 않기" if x == "off" else boss_screen(x)[1] for x in v.values()]
        return ", ".join("%s %d개" % (x, names.count(x)) for x in dict.fromkeys(names)) or "모두 같은 화면"
    if isinstance(v, dict):
        return "(여러 값)"
    if key in ("image", "decoy_image"):
        return key == "decoy_image" and decoys.LABELS.get(decoys.kind_of(v)) or os.path.basename(v) or "없음"
    if key == "icon_mask":
        return {"": "그대로", "none": "지우기"}.get(v) or (iconset.label(v) if v in iconset.KINDS else "선택한 파일")
    if key == "text_font":
        return v or "맑은 고딕"
    if key in ("color", "cover_text", "decoy_exe", "decoy_title", "decoy_name", "title_text", "text_color"):
        return str(v) or "없음"
    return str(v)


def monitor_key(t):
    return t.get("monitor_id") or t.get("monitor_dev")


MERGED = ("presets", "auto_apps", "title_keywords", "share_apps", "boss_monitors", "lab")      # 여러 개를 담는 설정


def merge_back(old, new, now):
    """old 에서 new 로 바뀐 목록이나 사전을 되돌린다. 하나씩 견줘서, 그 뒤에 더하거나 빼거나 고친 것은 그대로 둔다."""
    if not isinstance(old, dict):
        return list(merge_back(*map(dict.fromkeys, (old, new, now))))
    out = {}
    for k in (*old, *now):
        src = old if (k in now, now.get(k)) == (k in new, new.get(k)) else now
        if k in src:
            out[k] = src[k]
    return out


def preset_targets(raw):
    """프리셋에 담긴 가릴 대상을 짧게: ['창 2개', '영역 1개']. 담지 않은 프리셋이면 빈 목록."""
    tg = raw.get("targets")
    if not isinstance(tg, list):
        return ["영역 %d개" % len(raw["panels"])] if raw.get("panels") else []
    n = {k: sum(1 for t in tg if isinstance(t, dict) and t.get("kind") == k) for k in ("window", "panel", "monitor")}
    return ["창 %d개" % n["window"], "영역 %d개" % n["panel"]] + (["모니터 전체 %d개" % n["monitor"]] if n["monitor"] else [])


def preset_summary(raw):
    """프리셋 안에 든 것을 짧게: '단색 · 창 2개 · 영역 1개'."""
    parts = [MODE_NAMES.get(raw["cover_mode"], raw["cover_mode"])] if raw.get("cover_mode") else []
    parts += preset_targets(raw)
    n = len(raw.get("auto_apps") or ()) + len(raw.get("title_keywords") or ())
    if n:
        parts.append("항상 가리기 %d개" % n)
    for k in ("share_auto", "reveal_when_active", "reveal_typing", "spot_mouse", "idle_cover_sec"):
        if raw.get(k):
            parts.append(PRESET_LABELS[k])
    return " · ".join(parts) or "(비어 있음)"


def preset_lines(raw):
    """프리셋에 담긴 것 [(이름, 값)]. 처음 상태와 같은 설정은 뺀다."""
    mode, out = raw.get("cover_mode"), []
    for k in config.PRESET_KEYS:
        if k not in raw or k in ("panels", "lab") or mode and mode not in ONLY_FOR.get(k, (mode,)):
            continue
        if k == "capture_blur":
            only = raw.get("capture_only_all") is True
            out.append(("가릴 화면", SCOPE_NAMES["share" if only else "both" if raw[k] else "mine"]))
        elif k in ("cover_mode", "strength") or raw[k] != config.DEFAULTS[k]:
            if not (k == "title_text" and raw.get("title_mask") != "custom" or k.startswith("text_") and not raw.get("cover_text")):
                out.append((PRESET_LABELS.get(k, k), _pv(k, raw[k])))
    out += [(HOTKEY_LABELS[k], raw[k]) for k in HOTKEY_KEYS if isinstance(raw.get(k), str) and raw[k]]
    return out + [("가릴 대상", ", ".join(preset_targets(raw)) or "바꾸지 않아요")]


LIST_ROWS = ("panel", "panels"), ("window", "windows"), ("monitor", "monitors")       # (목록 한 줄의 종류, 설정 파일에서의 이름)
HOTKEY_ATTR = {"hotkey": "hotkey_ok", "window_hotkey": "window_hotkey_ok", "panic_hotkey": "panic_hotkey_ok", "vanish_hotkey": "vanish_hotkey_ok", "next_list_hotkey": "next_list_hotkey_ok",
               "reveal_key": "reveal_key_ok"}   # 엔진이 폴링하므로 등록 실패가 없다(None)
HINT_PICK = "가릴 창을 클릭하세요 (취소: Esc)"
HINT_REGION = "가릴 영역을 끌어서 지정하세요 (취소: Esc)"
UNDO_MAX = 20                   # 되돌리기 기록 개수

CAPTURE_WARN = "이 창은 흐림·모자이크를 쓸 수 없어서 회색으로 가려요."
CAPTURE_WARN_ADMIN = "관리자 권한으로 실행한 프로그램이라 흐림·모자이크 대신 회색으로 가려요."
SPOT_WARN = "이 창은 ‘마우스 주변만 보기’를 쓸 수 없어요."
SPOT_WARN_ADMIN = "관리자 권한으로 실행한 프로그램이라 ‘마우스 주변만 보기’를 쓸 수 없어요."
BAR_WARN_ADMIN = "관리자 권한으로 실행한 프로그램이라 작업 표시줄에 제목과 미리보기가 그대로 보여요."
HIDE_WARN = "이 창은 숨길 수 없어서 흐림으로 가려요."
HIDE_WARN_ADMIN = "관리자 권한으로 실행한 프로그램이라 숨기지 못하고 회색으로 가려요."
CLOSED_OUT = "다시 열어도 가리지 않아요."
UPDATE_CHECK_MS = 12 * 3600 * 1000

_user32 = ctypes.windll.user32
_user32.GetAsyncKeyState.restype = ctypes.c_short
VK_LBUTTON, VK_ESCAPE = 0x01, 0x1B

make_icon = ownicons.make_icon


def build_label(build):
    s = str(int(build)) if build else ""
    if len(s) < 12:
        return "개발용"
    return "버전 %s.%s.%s" % (s[:4], s[4:6], s[6:8]) + (" (%s:%s)" % (s[8:10], s[10:12]) if s[8:12].strip("0") else "")


# ------------------------------------------------------------------ 우리 창을 캡처에서 숨기기
WDA_EXCLUDEFROMCAPTURE = 0x11


def _set_affinity(w, on):
    try:
        if isinstance(w, PreviewWindow) or getattr(w, "own_affinity", False):      # 스스로 정하는 창
            return
        w.setProperty("unseen", bool(on))
        _user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(w.winId())),
                                         WDA_EXCLUDEFROMCAPTURE if on else 0)
    except Exception:
        pass


class HideOwnFilter(QObject):
    """창이 새로 뜰 때마다 설정(hide_own_windows)에 따라 캡처 제외를 건다."""

    def __init__(self, on):
        super().__init__()
        self.on = on

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Show and isinstance(obj, QWidget) and obj.isWindow():
            on = self.on()
            if on or obj.property("unseen"):        # 숨어 있는 사이에 설정이 꺼졌으면 푼다
                _set_affinity(obj, on)
        return False


# ------------------------------------------------------------------ 핵심(상태·동작)
# 설정 파일이 아니라 Windows 에 있는 켬/끔: (이름, 켜져 있는가, 끄기, 켜기)
SHELL_SWITCHES = (("autostart", lambda: shell.autostart_enabled(), lambda: shell.set_autostart(False), lambda: shell.set_autostart(True)),
                  ("start_menu", lambda: shell.start_menu_registered(), lambda: shell.unregister_start_menu(),
                   lambda: shell.register_start_menu()))


class Core(QObject):
    changed = Signal()                  # 화면에 보이는 상태가 바뀜
    picking = Signal(bool)              # 클릭해서 고르기 시작/끝
    pick_label = Signal(str)            # 고르는 동안 커서 밑 창 이름
    notify = Signal(str)                # 알림 글
    notify_undo = Signal(str)           # 되돌릴 수 있는 일의 알림 글
    notify_once = Signal(str)           # 꼭 한 번은 알려야 하는 글('창가리기 알림'을 꺼 두었어도)
    checked = Signal(object, str)       # (CheckResult, 'manual'|'startup'|'timer')
    popup_update = Signal(object)       # 켤 때 알림 창을 띄우라는 신호
    dl_progress = Signal(int, int)
    update_waits = Signal(bool)         # 보스 키가 풀리기를 기다린다 / 이어서 설치한다
    update_error = Signal(str)          # 받기·설치 실패(빈 글이면 취소)
    lists_changed = Signal()            # 목록 탭의 수·이름·차례·단축키나 지금 쓰는 목록이 바뀌었다
    vanished = Signal(object, bool)     # 보스 키로 창을 숨겼다(None = 숨길 창이 없다), 설정에서 해 본 것인가
    region_active = Signal(bool)        # 화면에서 영역을 고르는 중(우리 창은 비켜 준다)
    presets_changed = Signal()
    undo_changed = Signal()             # 되돌릴 수 있는 일이 늘거나 줄었음
    removed = Signal(str)               # 대상을 뺐을 때 알림 글(되돌리기 막대용)
    shield_clicked = Signal(str)        # 고르는 중 화면 클릭: "left"(고르기) / "right"(취소)
    toast = Signal(str)                 # 되돌린 결과 글
    _ev = Signal(str, object)           # 엔진 스레드의 이벤트 -> GUI 스레드
    _engine_evt = Signal()
    _hotkey_evt = Signal(bool)
    _dl_done = Signal(object)
    _inst_ready = Signal(object)

    def __init__(self, cfg, engine, updater=None):
        super().__init__()
        self.cfg = cfg
        self.engine = engine
        self.updater = updater or Updater()
        self.quitting = False
        self.manifest = None
        self.update_busy = self.update_failed = False
        self.auto_pending = False
        self._cancel = False
        self._auto_run = self._agreed = False
        self._zip = None                 # 받아 둔 새 버전
        self._boss_t = QTimer(self, interval=500)       # 보스 키가 풀리면 설치를 이어서 한다
        self._boss_t.timeout.connect(self._go_on)
        self._pick_timer = None
        self._engine_evt.connect(self._on_engine)
        engine.on_change = self._engine_evt.emit        # 엔진 스레드 -> queued
        self._ev.connect(self._on_event)
        engine.on_event = lambda name, data: self._ev.emit(name, data)
        self._region_on = False
        self._region_guard = QTimer(self, singleShot=True, interval=180000)
        self._region_guard.timeout.connect(lambda: self._region_end())
        self._hotkey_evt.connect(lambda _on: self.changed.emit())
        engine.on_hotkey = self._hotkey_evt.emit        # 단축키로 켜고 껐을 때(엔진 스레드)
        self._exe_cache = {}
        self._icon_cache = {}
        self._icon_provider = None
        self.instance_release = None     # 관리자로 다시 시작할 때: 하나만 실행 잠금을 놓는 함수
        self.instance_restore = None
        self._covers = None              # 마지막으로 본 가릴 대상 목록(저장할 것이 있는지 견주려고)
        self._list_goal = self._list_next = self._list_drop = None     # 바꾸는 중인 목록, 그 다음에 바꿀 목록, 바꾼 뒤에 지울 목록
        self._hk_saved = {}              # 입력 중에 잠깐 비워 둔 단축키의 원래 값 {cfg 키: 값}
        self._pick_last = None
        self.undo_stack = []             # 되돌릴 수 있는 일(최대 UNDO_MAX개)
        self.confirm_parent = None       # 확인 창의 부모(주 창)
        self._confirming = False
        self.pick_added = False
        self._dl_done.connect(self._on_dl_done)
        self._inst_ready.connect(self._on_inst_ready)
        self.checked.connect(self.on_checked)
        self._saved = True               # 마지막으로 저장한 것이 되었는가
        self._save_t = QTimer(self, singleShot=True, interval=500)
        self._save_t.timeout.connect(self._flush)
        self._hl_next = None
        self._hl_wait = QTimer(self, singleShot=True, interval=120)
        self._hl_wait.timeout.connect(lambda: self.engine.post("highlight", self._hl_next))
        self._redraw_t = QTimer(self, interval=50)
        self._redraw_t.timeout.connect(self._redraw_tick)
        self._redraw_dirty = False
        self._again_t = QTimer(self, singleShot=True, interval=60000)
        self._again_t.timeout.connect(self._auto_again)
        self._periodic = QTimer(self, interval=UPDATE_CHECK_MS)
        self._periodic.timeout.connect(lambda: self.check_async("timer"))
        self._pick_hint = None
        self._hid = self.hides_own()
        self._hide_filter = HideOwnFilter(self.hides_own)
        self.removing = None        # 제거하는 중: 설정도 지우는가
        QApplication.instance().installEventFilter(self._hide_filter)
        disguise.setup(self.cfg)

    # ---- 읽기
    def snapshot(self):
        return self.engine.snapshot()

    def targets(self):
        """[{id, kind, label, enabled, capture_ok, locked, rect, style, special, closed}]"""
        rows = self.engine.snapshot_ex()
        for t in rows:
            if t.get("closed") and not t["label"]:      # 제목은 저장하지 않으니 다시 켠 뒤에는 모른다
                t["label"] = program_name(t["trace"]["path"])
        return rows

    def target(self, tid, uid=None):
        """목록의 한 줄. uid 를 주면 그 창이 닫히거나 다시 열려 번호가 바뀌었어도 찾는다."""
        rows = self.targets()
        return next((t for t in rows if t["id"] == tid), None) or next((t for t in rows if uid and t.get("uid") == uid), None)

    def counts(self):
        """(가리는 중인 곳, 숨기는 중인 창). 알림 자리·보스 키처럼 저절로 생긴 것과 닫힌 창은 세지 않는다."""
        own = [t for t in self.targets() if not t.get("special") and not t.get("closed")]
        hid = [t for t in own if self.gone(t)]
        return sum(bool(t["enabled"]) for t in own if t not in hid), len(hid)

    def active_count(self):
        return sum(self.counts())

    @property
    def sharing(self):
        return bool(getattr(self.engine, "sharing", False))

    def gpu_usable(self):
        """GPU로 그릴 수 있는 PC인가(아직 모르면 그렇다고 본다)."""
        e = self.engine
        return getattr(e, "gpu_available", True) or not e.ready.is_set()

    def sharing_name(self):
        """방송·회의 중으로 본 까닭이 된 프로그램 이름."""
        exe = getattr(self.engine, "sharing_app", "")
        return meeting.name(exe) or app_label_short(exe)

    def remote_now(self):
        """원격으로 이 화면을 보는 중인가(엔진이 알아낸 것 + 설정에서 직접 켠 것)."""
        return bool(self.cfg.get("remote_view") or getattr(self.engine, "remote_on", False))

    def peek_private(self):
        """[잠깐 보기]로 연 내용이 나에게만 보이는가(공유 화면은 계속 가려지는가)."""
        return self.scope() == "both" and not self.remote_now()

    # ---- 엔진
    def _on_event(self, name, data):
        if name == "remove_request":
            self.request_remove(data, self.confirm_parent)
        elif name == "shield_click":
            self.shield_clicked.emit(data)
            if self._pick_timer:
                if data == "left":
                    self._pick_commit()
                else:
                    self._end_pick()
        elif name == "adjusted":        # 영역의 위치·크기 조절을 끝냄
            tid, rect = data
            t = self.target(tid)
            if t:
                self._push_edit(t, {"rect": rect}, "‘%s’ 위치·크기 조절" % self._name_of(t))
        elif name == "region_done":
            self._region_end()
            if data:
                self.notify.emit("영역을 가렸어요")
        elif name == "sharing":
            on, _exe, n = data
            if n:
                self.notify.emit("방송·회의가 시작돼서 모두 가렸어요" if on else "방송·회의가 끝나서 가림을 풀었어요")
            self.changed.emit()
        elif name == "window_hotkey":
            if data is None:
                self.notify.emit("이 창은 가릴 수 없어요")
            elif data == "on" and self.scope() == "share":      # 내 화면에는 달라지는 게 없으니 알려 준다
                self.notify.emit("이 창을 공유 화면에서만 가려요")
            elif data == "on" and self.cfg["reveal_when_active"] and self.cfg["cover_mode"] != "hide":       # 새로 가린 창은 설정을 따른다
                self.notify.emit("이 창을 가렸어요. 다른 창으로 옮겨 갈 때까지 나에게만 보여요" if self.peek_private() else
                                 "다른 창으로 옮겨 가면 이 창이 가려져요")
            self.changed.emit()
        elif name == "unlocked":
            self.notify.emit("모니터 가림을 풀었어요")
            self.changed.emit()
        elif name == "list":
            self._list_switched(*data)
        elif name == "list_hotkey":
            ids = [p["id"] for p in self.cfg["lists"]]
            to = ids[(ids.index(self.list_shown()) + 1) % len(ids)] if data is None else data
            if to in ids and self.switch_list(to):
                self.notify.emit("‘%s’ 목록으로 바꿨어요" % self.list_name(to))
        elif name == "vanish":
            self.vanished.emit(*data)
            self.changed.emit()
        elif name == "panic":           # 알림을 띄우면 위장한 보람이 없다
            self.changed.emit()

    def _region_end(self):
        self._region_guard.stop()
        if self._region_on:
            self._region_on = False
            self.region_active.emit(False)

    def _on_engine(self):
        now = self.engine.covers_state()
        if now is not None and now != self._covers:     # 가릴 대상 목록이 바뀌었으면 저장(갑자기 꺼져도 이어서 가리게)
            self._covers = now
            self._save_soon()
        if self._hid != self.hides_own():               # 원격 접속이 시작되거나 끝났다
            self.apply_hide_own()
        self.changed.emit()
        if self.auto_pending and not self._covering():
            self.try_auto_install()

    def _modal(self):
        """확인 창이나 파일 고르는 창이 떠 있어 저절로 업데이트할 때가 아닌가. 그러면 조금 뒤에 다시 해 본다."""
        on = QApplication.activeModalWidget() is not None
        if on:
            self._again_t.start()
        return on

    def _auto_again(self):
        if self.auto_pending and not self._covering():
            self.try_auto_install()

    def _covering(self):
        """무엇이든 가리고 있는가(보스 키, 자리 비움·잠금 포함). 그동안 저절로 업데이트하면 가림이 풀린다."""
        return bool(self.active_count() or self.boss_on())

    def boss_on(self):
        """보스 키를 눌렀거나 자리를 비웠는가. 다시 켜져도 이어지지 않으므로 그동안 끝내면 그대로 드러난다."""
        return bool(self.engine.panic or self.engine.vanished or self.engine.away)

    def toggle_all(self):
        self.engine.post("all", not self.engine.any_on())

    def add_window(self, hwnd, label):
        self.engine.post("add", hwnd, label)

    def aim(self, tid, hwnd, name=""):
        """목록의 항목 하나가 가릴 창을 바꾼다. 이름과 설정은 그대로."""
        t = self.target(tid)
        if t is None or t["kind"] != "window" or hwnd == t["id"]:
            return
        name = name or self._name_of(t)
        e = {"type": "change", "text": "‘%s’ 창 바꾸기" % name, "aim": t["uid"]}
        for cmd in (("note", e, "before"), ("aim", tid, hwnd), ("note", e, "after")):
            self.engine.post(*cmd)
        self._push_undo(e)
        self.removed.emit("‘%s’ 항목의 창을 바꿨어요" % name)

    def enable(self, hwnd, on):
        self.engine.post("enable", hwnd, bool(on))
        t = None if on else self.target(hwnd)
        if t is not None and t.get("hid") and self.hidden(t):       # '창 숨기기' 효과인 창을 껐는데 그대로 숨어 있지 않게
            self.engine.post("hide", hwnd, False)

    # ---- 빼기(확인) · 되돌리기
    def _name_of(self, t):
        return eng.strip_exe_suffix(t["label"])

    def _undo_text(self, t):
        return "‘%s’ %s" % (self._name_of(t), "빼기" if t["kind"] == "window" else "삭제")

    def _ask_remove(self, t, parent):
        """확인 창. [빼기]/[삭제]를 눌렀으면 True. '다시 묻지 않기'를 켜면 이후 묻지 않는다."""
        name, is_win = self._name_of(t), t["kind"] == "window"
        q = "‘%s’%s " % (name, josa(name, "을를"))
        ok, never = ask(parent, "목록에서 빼기" if is_win else "삭제",
                        q + ("목록에서 뺄까요?" if is_win else "삭제할까요?"),
                        "" if not is_win else CLOSED_OUT if t.get("closed") else "창은 닫히지 않고 가림만 풀려요.", "빼기" if is_win else "삭제",
                        "다시 묻지 않기", danger=not is_win)
        if ok and never:
            self.set_value("confirm_remove", False)
        return ok

    def request_remove(self, tid, parent=None):
        """확인을 거쳐 뺀다(목록의 [빼기]·[삭제], 가림판 오른쪽 클릭 [삭제]). 취소하면 아무 일도 없다."""
        t = self.target(tid)
        if t is None or t.get("special") or self._confirming:
            return False
        if self.cfg.get("confirm_remove", True):
            self._confirming = True
            try:
                if not self._ask_remove(t, parent):
                    return False
            finally:
                self._confirming = False
        now = self.target(tid, t.get("uid"))        # 묻는 사이에 창이 닫히거나 다시 열리면 번호가 바뀐다
        return self.remove(now["id"]) if now else False

    def remove(self, tid):
        """확인 없이 바로 뺀다. 되돌릴 수 있게 기록을 남긴다."""
        t = self.target(tid)
        if t is not None and not t.get("special"):
            self._push_undo({"type": "one", "text": self._undo_text(t), "before": [t], "after": []})
            name = self._name_of(t)
            self.removed.emit("‘%s’%s %s" % (name, josa(name, "을를"), "목록에서 뺐어요" if t["kind"] == "window"
                                             else "삭제했어요"))
        self.engine.post("remove", tid)
        return True

    def _push_undo(self, e):
        self.undo_stack.append(e)
        del self.undo_stack[:-UNDO_MAX]
        self.undo_changed.emit()

    @contextmanager
    def _undoable(self, text):
        """그 사이에 바뀌는 설정과 목록을 되돌리기 하나로 남긴다. 목록은 엔진이 제 차례에 적는다(여기서 보면 방금 보낸 명령이 아직 빠져 있다)."""
        e, cfg = {"type": "change", "text": text}, copy.deepcopy(self.cfg)
        self.engine.post("note", e, "before")
        try:
            yield
        finally:
            self.engine.post("note", e, "after")
            e["cfg"] = {k: (v, copy.deepcopy(self.cfg[k])) for k, v in cfg.items() if self.cfg[k] != v}
            self._push_undo(e)

    def _push_edit(self, t, old, text):
        """목록에 있는 것 하나를 바꾼 것을 되돌리기 기록으로. old = 바꾸기 전의 값들."""
        e = {"type": "one", "text": text}
        self.engine.post("note", e, "after", t["uid"], copy.deepcopy(old))
        self._push_undo(e)

    def push_edit_undo(self, t, old, name):
        """대상 설정 창에서 [확인]한 것을 되돌리기 기록으로."""
        self._push_edit(t, old, "‘%s’ 변경" % name)

    def put_back(self, tid, old):
        """목록에 있는 것 하나에서 old 에 든 값만 되돌린다."""
        self.engine.post("set_up", tid, copy.deepcopy(old))

    def can_undo(self):
        return bool(self.undo_stack)

    def last_step(self):
        """되돌릴 차례인 일. 없으면 None."""
        return self.undo_stack[-1] if self.undo_stack else None

    def undo_text(self):
        return self.undo_stack[-1]["text"] if self.undo_stack else ""

    def bring_back(self):
        """켤 때: 지난번 목록을 그 차례대로 되살린다. 그사이 닫힌 창은 닫힌 채로 남는다."""
        rows = [dict(r, kind=k) for k, key in LIST_ROWS for r in self.cfg[key]]
        for r in sorted(rows, key=lambda r: r.get("at", 0)):
            self.engine.post("restore", copy.deepcopy(r))
        self.engine.post("ready")

    def undo(self):
        """가장 최근 일을 되돌린다. 되돌렸으면 True."""
        if not self.undo_stack:
            return False
        e = self.undo_stack.pop()
        self.undo_changed.emit()
        ok, msg = True, "되돌렸어요: " + e["text"]
        if e["type"] == "preset_del":
            d = [(n, p) for n, p in self.cfg["presets"].items()]
            name = next(iter(set(self._with_presets({e["name"]: e["data"]})) - {n for n, _p in d}), None)
            if name:                    # (같은 이름으로 같은 것을 다시 저장해 두었으면 할 일이 없다)
                d.insert(min(e["at"], len(d)), (name, e["data"]))
                self.cfg["presets"] = dict(d)
            self._flush()
            self.presets_changed.emit()
        elif e["type"] == "preset_put":
            if self.cfg["presets"].get(e["name"]) == e["new"]:
                self.cfg["presets"][e["name"]] = e["old"]
            else:                       # 그사이 이름을 바꿨거나, 지웠거나, 그 이름으로 또 저장했다
                self.cfg["presets"] = self._with_presets({e["name"]: e["old"]})
            self._flush()
            self.presets_changed.emit()
        elif e["type"] == "list_del":
            self._list_back(e)
        elif e["type"] == "preset_add":
            self.cfg["presets"] = {n: p for n, p in self.cfg["presets"].items() if e["data"].get(n) != p}
            self._flush()
            self.presets_changed.emit()
        else:
            closed = [r for r in e.get("before", ()) if r["kind"] == "window" and not eng.window_open(r) and not self.engine.keeps(r)]
            left = {r["uid"] for r in e.get("after", ())}
            lost = sum(r["uid"] not in left for r in closed)
            if e["type"] == "one" and closed:
                ok, msg = False, "그 창이 닫혀서 되돌릴 수 없어요"
            elif lost:
                msg += " (닫힌 창 %d개는 되돌리지 못했어요)" % lost
            self._cfg_back(e.get("cfg", {}))
            self.engine.post("undo", e)
            for key, _on, _off, back in SHELL_SWITCHES:
                if e.get(key):
                    back()
            if e.get("cfg"):
                self._settings_changed()
        self.toast.emit(msg)
        self.changed.emit()
        return ok

    # ---- 설정을 통째로 바꾸기(초기화·가져오기)
    def _settings_changed(self):
        """설정이 한꺼번에 바뀐 뒤 엔진과 우리 창에 모두 알린다."""
        eng.INCLUDE_OWN = bool(self.cfg["pick_own_windows"])
        for op in ("restyle", "redraw", "hotkey"):
            self.engine.post(op)
        self.engine.post("list_is", self.cfg["list_now"])
        self._flush()
        self.apply_hide_own()
        self.apply_disguise()
        self.presets_changed.emit()
        self.lists_changed.emit()
        self.changed.emit()

    def _cfg_back(self, changed):
        """{키: (바꾸기 전, 바꾼 뒤)} 를 되돌린다. 여러 개를 담는 것은 그 일로 바뀐 것만."""
        for k, (old, new) in changed.items():
            if k == "share_apps":       # 빈 목록 = 기본 목록
                self.set_share_apps(merge_back(*(v or eng.SHARE_APPS_DEFAULT for v in (old, new, self.cfg[k]))))
            else:
                self.cfg[k] = copy.deepcopy(config.fit(k, merge_back(old, new, self.cfg[k])) if k in MERGED else old)

    def _replace_settings(self, new, text, clear=False):
        """new 의 값으로 바꾼다. 되돌리기 한 번으로 모두 돌아온다. clear = 가릴 대상 목록도 비운다."""
        with self._undoable(text):
            self.cfg.update(copy.deepcopy(new))
            for k in self._hk_saved:            # 입력칸에 있는 동안 비워 둔 단축키: 나올 때 옛 값이 되살아나지 않게
                self._hk_saved[k] = self._hk(k)
                self._hk_put(k, "")
            if clear or "panels" in new:
                self.engine.post("swap", [dict(p, kind="panel") for p in copy.deepcopy(new.get("panels", []))], not clear)
            self._settings_changed()

    def reset_settings(self, parent=None):
        """처음 상태로 되돌린다(물어보고). 했으면 True."""
        n = len(self._own_targets())
        info = "가림 효과, 자동 가리기, 단축키 등 모든 설정이 처음 상태로 돌아가요."
        if n:
            info += "\n목록에 있는 %d개도 빠지고 가림이 모두 풀려요." % n
        also = [("창가리기 창의 이름과 아이콘도 처음 상태로", True, disguise.KEYS), ("효과 프리셋도 처음 상태로", False, ("presets",)),
                ("다른 목록도 모두 삭제", False, ("lists", "list_now"))]
        also = [x for x in also if any(self.cfg[k] != config.DEFAULTS[k] for k in x[2])]        # 바꾼 적이 있는 것만 묻는다
        ok, wipe = ask(parent, "설정 초기화", "모든 설정을 초기화할까요?",
                       info + "\n프로그램을 종료하기 전까지는 되돌릴 수 있어요.", "초기화",
                       [x[:2] for x in also], QMessageBox.Warning, danger=True)
        if not ok:
            return False
        keep = {"first_run_done", "salt", "password"}.union(*(keys for (_t, _on, keys), on in zip(also, wipe) if not on))
        self._replace_settings({k: v for k, v in config.DEFAULTS.items() if k not in keep}, "설정 초기화", clear=True)
        for key, on, off, _back in SHELL_SWITCHES:
            if on():
                off()
                self.undo_stack[-1][key] = True
        self.removed.emit("설정을 초기화했어요")
        return True

    def export_settings(self, path):
        """설정을 파일로 저장한다. 못 하면 False."""
        try:
            config.export_settings(self._cfg_to_save(), path)
            return True
        except OSError as e:
            config.log("export error: %s" % type(e).__name__)
            return False

    def _with_presets(self, more):
        """지금 있는 프리셋에 more 를 더한 것. 이름이 같고 내용이 다르면 번호를 붙여 둘 다 남긴다."""
        out = dict(self.cfg["presets"])
        for name, p in more.items():
            n, i = name, 2
            while n in out and out[n] != p:
                n, i = "%s (%d)" % (name, i), i + 1
            out[n] = p
        return out

    def import_settings(self, path, parent=None):
        """내보낸 파일의 설정으로 바꾼다(물어보고). 했으면 True."""
        try:
            new = config.import_settings(path, self.cfg["salt"])
        except (OSError, ValueError) as e:
            tell(parent, "이 파일에는 가져올 설정이 없어요." if isinstance(e, ValueError) else "파일을 읽지 못했어요.",
                 icon=QMessageBox.Warning)
            return False
        for k in HOTKEY_KEYS:           # 손으로 고친 파일이면 복사·저장 같은 단축키를 막아 버릴 수 있다
            if new.get(k) in HOTKEY_COMMON:
                new[k] = ""
        now, scope = self.scope(), self._scope_of(new)
        old_n = sum(map(is_region, self._own_targets()))
        lists = config.split_lists(new.get("presets", {}))          # 예전 파일: 프리셋에 가릴 대상이 들어 있다
        presets = self._with_presets(new.pop("presets", {}))
        lines = ["지금 설정이 파일에 저장된 설정으로 모두 바뀌어요."]
        if scope != now:
            lines.append("가릴 화면: %s → %s" % (SCOPE_NAMES[now], SCOPE_NAMES[scope]))
        if "panels" in new and (old_n or new["panels"]):
            lines.append("영역: %d개 → %d개" % (old_n, len(new["panels"])))
        if len(presets) > len(self.cfg["presets"]):
            lines.append("효과 프리셋이 %d개 추가돼요." % (len(presets) - len(self.cfg["presets"])))
        if lists:
            lines.append("목록이 %d개 추가돼요." % len(lists))
        if self.cfg["boss_button"] and not new.get("boss_button", True) and new.get("panic_hotkey"):
            lines.append("보스 키 화면에 [가림 풀기] 버튼이 나오지 않아요. 단축키(%s)로만 닫아요." % new["panic_hotkey"])
        ok, _ = ask(parent, "설정 가져오기", "이 파일의 설정을 가져올까요?", "\n".join("· " + x for x in lines), "가져오기")
        if not ok or scope == "share" != now and not confirm_capture_only(parent, self):
            return False
        self._replace_settings(dict(new, presets=presets, lists=config.with_lists(self.cfg["lists"], lists)), "설정 가져오기")
        gone = [k for k in ("image", "decoy_image")
                if self.cfg[k] and not (k == "decoy_image" and decoys.kind_of(self.cfg[k]) or os.path.isfile(self.cfg[k]))]
        self.removed.emit("설정을 가져왔어요" + (". 이미지 파일이 없어서 다시 선택해야 해요" if gone else ""))
        return True

    def _scope_of(self, d):
        """설정 d 를 적용한 뒤의 '가릴 화면'."""
        if d.get("capture_only_all", self.cfg["capture_only_all"]):
            return "share"
        return "both" if d.get("capture_blur", self.cfg["capture_blur"]) else "mine"

    # ---- 가림판·영역·모니터
    def add_sized(self, w, h, no=None):
        """크기를 숫자로 정한 영역을 추가한다(no = 모니터 번호). 바로 옮길 수 있게 조절이 켜진 채로 나온다."""
        self.set_value("region_size", [int(w), int(h)])
        self.engine.post("add_sized", int(w), int(h), no)

    def start_region(self):
        """우리 창을 숨긴 뒤 화면에서 끌어서 영역을 고르게 한다."""
        if self._region_on:
            return
        self._region_on = True
        self.region_active.emit(True)
        self._region_guard.start()
        QTimer.singleShot(200, lambda: self.engine.post("select_region")
                          if self._region_on else None)

    def add_monitor(self, no):
        self.engine.post("add_monitor", int(no))

    def monitors(self):
        try:
            return eng.list_monitors()
        except Exception:
            return []

    def monitor_keys(self):
        """{모니터 번호: 고유 이름(모르면 화면 장치 이름)}. cfg["boss_monitors"] 의 이름표."""
        ids = eng.monitor_ids()
        devs = {n: eng.monitor_device_at(r) for n, r, _p in self.monitors()}
        return {n: (ids.get(d) or [d or ""])[0] for n, d in devs.items()}

    def monitor_here(self, w=None):
        """그 창이 있는 모니터의 번호. 창이 없으면 마우스가 있는 모니터. 모르면 None."""
        try:
            r = eng.monitor_rect_of(int(w.winId()) if w is not None else 0)
            return next((n for n, q, _p in self.monitors() if tuple(q) == r), None)
        except Exception:
            return None

    def click_through(self, t):
        """이 항목에 '가려도 클릭 가능'이 켜져 있는가."""
        own = t.get("locked")
        return bool(self.cfg["click_through"] if own is None else own)

    def set_lock(self, tid, on):
        """이 항목만의 '가려도 클릭 가능'. on = None 이면 설정을 따른다."""
        self.engine.post("lock", tid, None if on is None else bool(on))

    def set_adjust(self, tid, on):
        """영역의 위치·크기 조절을 켜고 끈다."""
        self.engine.post("adjust", tid, bool(on))

    def set_rect(self, tid, rect):
        self.engine.post("rect", tid, [int(v) for v in rect])

    def scope(self):
        """어디에서 가리는가: both(내 화면+공유 화면) / mine(내 화면만) / share(공유 화면만)."""
        return self._scope_of(self.cfg)

    def set_scope(self, scope):
        self.set_value("capture_blur", scope != "mine")
        self.set_value("capture_only_all", scope == "share")

    def relaunch(self, admin=False, hidden=False):
        """다시 시작(admin = 관리자 권한으로). 사용자가 UAC 를 거절하면 False(지금 것은 그대로 쓴다).
        hidden = 창을 띄우지 않고 트레이로만."""
        self._flush()
        # 새 것은 지금 것이 완전히 끝난 뒤에 시작한다(설정 파일·단축키를 서로 다투지 않게)
        args = ["--restore", "--wait-pid", str(os.getpid())] + (["--tray"] if hidden else [])
        params = subprocess.list2cmdline(
            ([] if getattr(sys, "frozen", False) else [os.path.abspath(sys.argv[0])]) + args)
        if self.instance_release:
            self.instance_release()
        try:
            rc = ctypes.windll.shell32.ShellExecuteW(None, "runas" if admin else "open", sys.executable,
                                                     params, None, 1)
        except Exception:
            rc = 0
        if rc <= 32:
            if self.instance_restore:
                self.instance_restore()
            return False
        self.quit()
        return True

    def in_use(self, t):
        """이 창에 '사용 중에는 보기'가 켜져 있는가."""
        own = t.get("in_use")
        return bool(self.cfg["reveal_when_active"] if own is None else own)

    def hidden(self, t):
        """'창 숨기기'로 가리는 항목인가(영역과 모니터는 숨길 창이 없어 흐림으로 가린다)."""
        return self._hides(t) and t["kind"] == "window" and t.get("hide_ok", True)

    def _hides(self, t):
        return ((t.get("style") or {}).get("cover_mode") or self.cfg["cover_mode"]) == "hide"

    def set_in_use(self, tid, on):
        """이 창만 바꾼다. 고른 값은 설정을 바꿔도 그대로다. on = None 이면 설정을 따른다."""
        self.engine.post("in_use", tid, None if on is None else bool(on))

    def set_spot(self, tid, on):
        """이 항목만의 '마우스 주변만 보기'. on = None 이면 설정을 따른다."""
        self.engine.post("spot", tid, None if on is None else bool(on))

    def boss_hid(self, t):
        """보스 키로 숨겨 둔 창인가."""
        return bool(self.engine.vanished) and t["kind"] == "window" and not t.get("special") and t.get("boss", True)

    def gone(self, t):
        """지금 숨어 있는 창인가: 눈 단추, 보스 키, 켜 둔 '창 숨기기' 효과."""
        return t["kind"] == "window" and not t.get("closed") and bool(
            t.get("hid") or self.boss_hid(t) or t["enabled"] and self.hidden(t))

    def set_gone(self, tid, on):
        """목록의 눈 단추. 효과가 '창 숨기기'인 창은 켜고 끄는 것이 곧 숨기고 보이는 것이라 스위치와 함께 바뀐다.
        다른 효과인 창은 켜고 끈 것과 효과를 그대로 두고 숨기기만 한다."""
        t = self.target(tid)
        if t is None:
            return
        if self.hidden(t):
            self.enable(tid, on)
        elif on:
            self.engine.post("hide", tid, True)
        if not on and t.get("hid"):
            self.engine.post("hide", tid, False)

    def set_boss(self, tid, on):
        """보스 키로 창을 숨길 때 이 창도 숨길 것인가."""
        self.engine.post("boss", tid, bool(on))

    def set_own_title(self, tid, mode, text="", icon=None):
        """창 하나의 '작업 표시줄 제목'과 아이콘. mode = "", icon = None 이면 설정을 따른다."""
        own = dict({"mode": mode, "text": text}, **{} if icon is None else {"icon": icon})
        self.engine.post("own_title", tid, own if mode or icon is not None else None)

    def set_target_style(self, tid, d):
        self.engine.post("style", tid, dict(d) if d else None)

    # ---- 공유 프로그램 목록
    def share_apps(self):
        return list(self.cfg["share_apps"] or eng.SHARE_APPS_DEFAULT)

    def share_apps_is_default(self):
        return not self.cfg["share_apps"]

    def set_share_apps(self, names):
        """빈 목록 = 기본 목록."""
        out = sorted({normalize_exe(n) for n in names if normalize_exe(n)})
        if out == sorted(eng.SHARE_APPS_DEFAULT):
            out = []
        self.cfg["share_apps"] = out
        self._save_soon()
        self.changed.emit()

    def highlight(self, hwnd):
        """진짜 창에 테두리(화면 캡처에는 안 보임). None 이면 끔."""
        self._hl_next = hwnd
        if hwnd:
            self._hl_wait.start()           # 목록 위를 빠르게 지나갈 때는 깜빡이지 않게
        else:
            self._hl_wait.stop()
            self.engine.post("highlight", None)

    def add_windows(self, items, auto):
        """items: [(hwnd, label, 이미 가리는 중?, exe 이름)]"""
        for hwnd, name, covered, _exe in items:
            if covered and self.target(hwnd):       # 고르는 사이에 목록에서 뺐을 수 있다
                self.enable(hwnd, True)
            else:
                self.add_window(hwnd, name)
        if auto:
            self.add_auto_apps([x[3] for x in items])

    # ---- 창 정보(아이콘·앱 이름)
    def exe_of(self, hwnd, fresh=False):
        """(exe 전체 경로, 소문자 파일 이름). 한 번 읽은 건 기억해 둔다."""
        if fresh or hwnd not in self._exe_cache:
            try:
                self._exe_cache[hwnd] = eng.window_exe(hwnd)
            except Exception:
                self._exe_cache[hwnd] = ("", "")
        return self._exe_cache[hwnd]

    def icon_for(self, path):
        if path not in self._icon_cache:
            ic = QIcon()
            if path:
                try:
                    if self._icon_provider is None:
                        self._icon_provider = QFileIconProvider()
                    ic = self._icon_provider.icon(QFileInfo(path))
                except Exception:
                    ic = QIcon()
            if ic.isNull():
                ic = QApplication.style().standardIcon(QStyle.SP_ComputerIcon)
            self._icon_cache[path] = ic
        return self._icon_cache[path]

    # ---- 자동으로 가리는 앱
    def add_auto_apps(self, names):
        cur = set(self.cfg["auto_apps"])
        new = cur | {str(n).lower() for n in names if n}
        if new != cur:
            self.cfg["auto_apps"] = sorted(new)
            config.save(self._cfg_to_save())
            self.changed.emit()

    def take_out(self, key, values, name):
        """설정 목록(항상 가릴 프로그램·창 제목, 방송·회의 프로그램)에서 뺀다. 되돌릴 수 있다."""
        if key == "share_apps" and not set(self.share_apps()) - set(values):       # 빈 목록은 기본 목록이라는 뜻이다
            self.toast.emit("프로그램이 하나는 있어야 해요. 쓰지 않으려면 ‘방송·회의 중 자동 가리기’를 끄세요")
            return
        with self._undoable("‘%s’ 빼기" % name):
            if key == "share_apps":
                self.set_share_apps([a for a in self.share_apps() if a not in values])
            else:
                self.cfg[key] = [a for a in self.cfg[key] if a not in values]
                self._flush()
                self.engine.post("rule_gone", key, list(values))        # 그 때문에 가린 창도 함께 푼다
                self.changed.emit()
        self.removed.emit("‘%s’%s 목록에서 뺐어요" % (name, josa(name, "을를")))

    def auto_why(self, tid, exe):
        """저절로 가려지는 창이면 그 까닭."""
        if exe in self.cfg["auto_apps"]:
            return "항상 가릴 프로그램이에요"
        words = [w.lower() for w in self.cfg["title_keywords"] if w]
        title = self.engine.title_of(tid).lower() if words else ""
        return "항상 가릴 창 제목이에요" if any(w in title for w in words) else ""

    # ---- 설정
    def _save_soon(self):
        self._save_t.start()

    def _cfg_to_save(self):
        c, now = dict(self.cfg), self.cfg["list_now"]
        for rows in (self.engine.covers_state(), self._covers):         # 가릴 대상 목록은 늘 지금 것으로(다른 목록으로 바꾸는 중이면 마지막으로 본 것)
            if rows and rows.get("list", now) == now:
                c.update(rows)
                break
        c["lists"] = [dict(p, hotkey=self.hotkey_value("list:%d" % p["id"])) for p in self.cfg["lists"]]    # 단축키 입력 중에는 잠깐 비워 둔 값이라 원래 값을 저장
        c.update({k: v for k, v in self._hk_saved.items() if k in c})
        return c

    def _flush(self):
        saved = config.save(self._cfg_to_save()) is not False
        if self._saved and not saved:
            self.notify_once.emit("설정을 저장하지 못했어요. 디스크에 빈 공간이 있는지 확인해 주세요")
        self._saved = saved

    def set_value(self, key, value):
        """가림 효과 설정(STYLE_KEYS)·마우스 주변(spot_*)·그 밖의 값. 엔진이 읽는 값은 저장만 한다."""
        if self.cfg.get(key) == value:
            return
        if key == "cover_mode":
            self.cfg["strength"] = self.strength_of(value, self.cfg)
        elif key == "image":
            self.remember_image(value, self.cfg["image"])
        self.cfg[key] = value
        if key in STYLE_KEYS or key in ("spot_mouse", "spot_radius", "spot_strength", "spot_shape", "title_mask", "title_text", "icon_mask"):
            self._request_redraw()
        elif key in ("click_through", "capture_blur", "capture_only_all", "cover_titlebar", "reveal_when_active",
                     "remote_view", "use_gpu"):
            self.engine.post("restyle")
        elif key == "mouse_button":
            self.engine.post("hotkey")
        elif key == "hide_own_windows":
            self.apply_hide_own()
        elif key in disguise.KEYS:
            self.apply_disguise()
        self._save_soon()
        self.changed.emit()

    def set_values(self, values):
        """여러 값을 적힌 그대로 한꺼번에(효과를 바꿀 때 강도가 따라 바뀌는 것 없이)."""
        self.cfg.update(values)
        self._request_redraw()
        self._save_soon()
        self.changed.emit()

    # ---- 전에 쓰던 값
    def strength_of(self, mode, style):
        """효과를 mode 로 바꿀 때 쓸 강도: 그 효과에서 마지막에 쓴 것. 지금 효과의 강도는 기억해 둔다. style = 바꾸기 전의 모양."""
        now = style["cover_mode"]
        if now in config.STRENGTH_MODES:
            self.cfg["mode_strength"] = dict(self.cfg["mode_strength"], **{now: style["strength"]})
        return self.cfg["mode_strength"].get(mode, style["strength"])

    def remember_image(self, *paths):
        """이미지 효과에서 고른 그림을 최근 것 맨 앞에."""
        if self.cfg["keep_images"]:
            self.cfg["recent_images"] = config.fit("recent_images", [*paths, *self.cfg["recent_images"]])

    def forget_image(self, path):
        self.cfg["recent_images"] = [p for p in self.cfg["recent_images"] if p != path]
        self._save_soon()
        self.changed.emit()

    def hides_own(self):
        """우리 창을 캡처·화면 공유에서 뺄 것인가. 원격 화면도 캡처라서, 원격 접속 중에는 빼면 다룰 수가 없다."""
        return bool(self.cfg.get("hide_own_windows")) and not self.remote_now()

    def apply_hide_own(self):
        self._hid = self.hides_own()
        for w in QApplication.topLevelWidgets():
            if w.isVisible():
                _set_affinity(w, self._hid)

    def apply_disguise(self):
        """우리 창·트레이·엔진 창의 이름과 아이콘을 설정대로(트레이는 changed 를 받고 바꾼다)."""
        disguise.apply()
        self.engine.post("own_name")

    def set_lab(self, key, value):
        """실험실 창에서 조절한 값(cfg["lab"][key])."""
        lab = labfx.values(self.cfg.get("lab"))
        if lab[key] == value:
            return
        self.cfg["lab"] = dict(lab, **{key: value})
        self._request_redraw()
        self._save_soon()
        self.changed.emit()

    def set_hotkey(self, text, key="hotkey"):
        if key in self._hk_saved:
            self._hk_saved[key] = text
            self._save_soon()       # 입력 중에는 cfg 가 비어 있어, 지우기가 아래에서 '같음'으로 걸러진다
        if text == self._hk(key):
            return
        self._hk_put(key, text)
        self.engine.post("hotkey")
        self._save_soon()
        self.changed.emit()

    def hotkey_value(self, key="hotkey"):
        return self._hk_saved[key] if key in self._hk_saved else self._hk(key)

    # 단축키의 이름표: 설정 키, 또는 "list:번호"(그 목록으로 바꾸는 단축키)
    def _hk(self, key):
        return self._list(key).get("hotkey", "") if key.startswith("list:") else self.cfg[key]

    def _hk_put(self, key, text):
        if key.startswith("list:"):
            self._list(key)["hotkey"] = text
            self.lists_changed.emit()
        else:
            self.cfg[key] = text

    def hotkey_label(self, key):
        return "목록 ‘%s’" % self._list(key).get("name", "") if key.startswith("list:") else HOTKEY_LABELS[key]

    def hotkey_problem(self, text, key):
        """이 단축키를 쓰면 안 되는 까닭(괜찮으면 빈 글)."""
        if text is None:
            return "Ctrl·Alt·Win 키와 함께 누르거나 F1~F12 키를 쓰세요."
        for k in HOTKEY_KEYS + tuple("list:%d" % p["id"] for p in self.cfg["lists"]):
            if text and k != key and self.hotkey_value(k) == text:
                return ("%s에 이미 쓰고 있는 단축키예요." if k.startswith("list:") else "‘%s’에 이미 쓰고 있는 단축키예요.") % self.hotkey_label(k)
        if text in HOTKEY_COMMON:
            return "복사·저장처럼 다른 프로그램에서 자주 쓰는 단축키는 쓸 수 없어요."
        return ""

    def hotkey_ok(self, key="hotkey"):
        """False = 등록하지 못함(다른 프로그램이 쓰는 중). None = 아직 모름·안 씀."""
        if key.startswith("list:"):
            return self.engine.list_hotkeys.get(int(key[5:]))
        return getattr(self.engine, HOTKEY_ATTR[key], None)

    def hotkey_suspend(self, on, key="hotkey"):
        """단축키를 고르는 동안은 등록을 잠깐 풀어, 누른 키가 바로 켜기/끄기로 먹히지 않게 한다."""
        if on and key not in self._hk_saved:
            self._hk_saved[key] = self._hk(key)
            self._hk_put(key, "")
            self.engine.post("hotkey")
        elif not on and key in self._hk_saved:
            self._hk_put(key, self._hk_saved.pop(key))
            self.engine.post("hotkey")
            self.changed.emit()

    # ---- 창 제목 키워드
    def add_keyword(self, text):
        t = str(text).strip()
        if not t or t.lower() in [k.lower() for k in self.cfg["title_keywords"]]:
            return False
        self.cfg["title_keywords"] = self.cfg["title_keywords"] + [t]
        self._save_soon()
        self.changed.emit()
        return True

    # ---- 목록 탭
    # 지금 쓰는 목록의 내용은 엔진에 있고(cfg 의 panels·windows·monitors 로 저장), 나머지 목록의 내용은 cfg["lists"] 에 있다.
    # 엔진이 목록을 바꾼 뒤 쓰던 목록의 마지막 모습을 돌려주면(_list_switched) 그때 자리를 맞바꾼다.
    def lists(self):
        return self.cfg["lists"]

    def _list(self, n):
        n = int(n[5:]) if isinstance(n, str) else n
        return next((p for p in self.cfg["lists"] if p["id"] == n), {})

    def list_name(self, n):
        return self._list(n).get("name", "")

    def list_shown(self):
        """지금 쓰는 목록의 번호. 바꾸는 중이면 바꿀 목록."""
        return self._list_next or self._list_goal or self.cfg["list_now"]

    def free_name(self):
        names, i = {p["name"] for p in self.cfg["lists"]}, len(self.cfg["lists"]) + 1
        while "목록 %d" % i in names:
            i += 1
        return "목록 %d" % i

    def switch_list(self, n):
        """다른 목록으로 바꾼다. 바꾸기 시작했으면 True."""
        p = self._list(n)
        if not p or n == self.list_shown():
            return False
        if self._list_goal is not None:         # 앞의 것을 아직 바꾸는 중이다
            self._list_next = n if n != self._list_goal else None
            self.lists_changed.emit()
            return True
        if "targets" in p:                      # 예전 프리셋에서 옮긴 것: 창을 제목으로 찾는다
            rows = self._rows_of(p["targets"])[0]
        else:
            rows = [dict(r, kind=k) for k, key in LIST_ROWS for r in p.get(key, ())]
            rows.sort(key=lambda r: r.get("at", 0))
        self._list_goal = n
        self.engine.post("list", copy.deepcopy(rows), n)
        self.lists_changed.emit()
        return True

    def _list_switched(self, old, to):
        self._list_goal, then, drop = None, self._list_next, self._list_drop
        self._list_next = self._list_drop = None
        if old is None:                         # 켜는 중이라 바꾸지 못했다
            self.lists_changed.emit()
            return
        was, now = self._list(self.cfg["list_now"]), self._list(to)
        was.update({key: old[key] for _k, key in LIST_ROWS})
        for key in ("targets", *(key for _k, key in LIST_ROWS)):
            now.pop(key, None)
        self.cfg["list_now"] = to
        self._covers = self.engine.covers_state()
        kept = [e for e in self.undo_stack if e["type"].startswith(("preset_", "list_"))]       # 다른 목록에서 한 일은 여기서 되돌릴 수 없다
        if len(kept) != len(self.undo_stack):
            self.undo_stack[:] = kept
            self.undo_changed.emit()
        if drop is not None:
            self._drop_list(drop)
        self._save_soon()
        self.lists_changed.emit()
        self.changed.emit()
        if then is not None:
            self.switch_list(then)

    def add_list(self, name, hotkey="", copied=False, of=None):
        """새 목록을 지금 것(of = 그 목록) 바로 뒤에 만들고 그리로 바꾼다. copied = 내용을 복사한다."""
        name, lists = str(name).strip(), self.cfg["lists"]
        if not name or len(lists) >= config.LISTS_MAX or self._list_goal is not None:
            return False
        src = of or self.cfg["list_now"]
        new = {"id": max(p["id"] for p in lists) + 1, "name": name[:config.LIST_NAME_MAX], "hotkey": hotkey}
        if copied:
            rows = (self.engine.covers_state() or {}) if src == self.cfg["list_now"] else self._list(src)
            new.update(copy.deepcopy({k: rows[k] for k in ("targets", *(key for _k, key in LIST_ROWS)) if k in rows}))
        at = [p["id"] for p in lists].index(src) + 1
        self.cfg["lists"] = lists[:at] + [new] + lists[at:]
        self.engine.post("hotkey")
        self._save_soon()
        self.lists_changed.emit()
        return self.switch_list(new["id"])

    def copy_list(self, n):
        names, name, i = {p["name"] for p in self.cfg["lists"]}, self.list_name(n), 2
        while "%s (%d)" % (name, i) in names:
            i += 1
        return self.add_list("%s (%d)" % (name, i), "", True, n)

    def edit_list(self, n, name, hotkey):
        p, name = self._list(n), str(name).strip()
        if not p or not name:
            return False
        p["name"] = name[:config.LIST_NAME_MAX]
        self.set_hotkey(hotkey, "list:%d" % n)
        self._save_soon()
        self.lists_changed.emit()
        self.changed.emit()
        return True

    def move_lists(self, ids):
        by = {p["id"]: p for p in self.cfg["lists"]}
        if sorted(ids) == sorted(by) and list(ids) != list(by):
            self.cfg["lists"] = [by[i] for i in ids]
            self._save_soon()
            self.lists_changed.emit()

    def list_size(self, n):
        """목록에 든 것의 수."""
        if n == self.cfg["list_now"]:
            return len(self._own_targets())
        p = self._list(n)
        return len(p["targets"]) if "targets" in p else sum(not r.get("out") for _k, key in LIST_ROWS for r in p.get(key, ()))

    def delete_list(self, n):
        """목록을 지운다. 쓰던 목록이면 옆의 목록으로 바꾼 뒤에. 하나는 남긴다."""
        ids = [p["id"] for p in self.cfg["lists"]]
        if n not in ids or len(ids) < 2 or self._list_goal is not None:
            return False
        if n == self.cfg["list_now"]:
            i = ids.index(n)
            self._list_drop = n                 # 바꾸기가 끝나면 지운다
            self.switch_list(ids[i + 1] if i + 1 < len(ids) else ids[i - 1])
        else:
            self._drop_list(n)
        return True

    def _drop_list(self, n):
        lists = self.cfg["lists"]
        at = [p["id"] for p in lists].index(n)
        p = lists[at]
        self.cfg["lists"] = lists[:at] + lists[at + 1:]
        self.engine.post("hotkey")
        self._push_undo({"type": "list_del", "text": "목록 ‘%s’ 삭제" % p["name"], "at": at, "data": copy.deepcopy(p)})
        self._save_soon()
        self.lists_changed.emit()
        self.removed.emit("‘%s’ 목록을 삭제했어요" % p["name"])

    def _list_back(self, e):
        p, lists = copy.deepcopy(e["data"]), self.cfg["lists"]
        if self.hotkey_problem(p["hotkey"], "list:%d" % p["id"]):          # 그사이 다른 데에 쓴 단축키
            p["hotkey"] = ""
        if p["id"] in {x["id"] for x in lists}:
            p["id"] = max(x["id"] for x in lists) + 1
        at = min(e["at"], len(lists))
        self.cfg["lists"] = lists[:at] + [p] + lists[at:]
        self.engine.post("hotkey")
        self._flush()
        self.lists_changed.emit()

    # ---- 프리셋
    def preset_names(self):
        return list(self.cfg["presets"])        # 사용자가 끌어서 정한 순서(저장 순서)

    def reorder_presets(self, names):
        d = self.cfg["presets"]
        if sorted(names) != sorted(d) or list(d) == list(names):
            return False
        self.cfg["presets"] = {n: d[n] for n in names}
        self._save_soon()
        return True

    def _full_targets(self, raw):
        tg = raw.get("targets")
        return [t for t in tg if isinstance(t, dict)] if isinstance(tg, list) else None

    def _preset_scope(self, name):
        """프리셋을 적용한 뒤의 '가릴 화면'. 담겨 있지 않으면(옛 프리셋) 지금 그대로."""
        raw = self.preset_data(name) or {}
        if raw.get("capture_only_all") is True:
            return "share"
        if "capture_only_all" not in raw and self.scope() == "share" or not isinstance(raw.get("capture_blur"), bool):
            return self.scope()
        return "both" if raw["capture_blur"] else "mine"

    def preset_diff(self, name, back=False):
        """프리셋을 적용하면 바뀌는 것만 사람이 읽는 줄로. 없으면 빈 목록.
        back = 거꾸로: 지금 설정으로 덮어쓰면 프리셋에서 바뀌는 것."""
        raw = self.preset_data(name)
        if raw is None:
            return []
        data = self._clean_preset(raw)
        lines = []

        def say(what, now, new):
            lines.append("%s: %s → %s" % ((what, new, now) if back else (what, now, new)))
        for k, v in data.items():
            if k == "panels":
                if self._full_targets(raw) is None:
                    cur = [t for t in self._own_targets() if is_region(t)]
                    if cur or v:
                        say("영역", "%d개" % len(cur), "%d개" % len(v))
                continue
            old = self.cfg.get(k)
            if old != v and k != "capture_blur":        # 아래에 '가릴 화면'으로 적는다
                say(PRESET_LABELS.get(k, k), _pv(k, old), _pv(k, v))
        now, new = self.scope(), self._preset_scope(name)
        if now != new:
            say("가릴 화면", SCOPE_NAMES[now], SCOPE_NAMES[new])
        for k in HOTKEY_KEYS:
            v = raw.get(k)
            if isinstance(v, str) and v != self.hotkey_value(k):
                say(HOTKEY_LABELS[k] + " 단축키", self.hotkey_value(k) or "없음", v or "없음")
        tg = self._full_targets(raw)
        if tg is not None:
            cur = self._preset_targets()
            if self._targets_key(self._with_titles(cur, tg)) != self._targets_key(self._with_titles(tg, cur)):
                if len(cur) != len(tg):
                    say("가릴 대상", "%d개" % len(cur), "%d개" % len(tg))
                else:
                    lines.append("가릴 대상: %s %d개로 바뀜" % ("지금 목록의" if back else "프리셋에 저장된", len(tg)))
        return lines

    def _with_titles(self, tg, other):
        """견줄 수 있게: 자취만 아는 닫힌 창에, other 에 적힌 같은 창의 제목을 적는다."""
        out = []
        for t in tg:
            trace = self._preset_trace(t)
            title = trace and next((o["title"] for o in other if o.get("title") and trace.fits({o.get("exe")}, str(o["title"])) > recall.PROGRAM), None)
            out.append(dict(t, title=title) if title else t)
        return out

    @staticmethod
    def _targets_key(tg):
        """대상 목록을 순서와 상관없이 비교하기 위한 값."""
        out = []
        for t in tg:
            skip = ("capture_only", "many", *(("trace",) if t.get("title") else ()))        # capture_only = 옛 판의 값
            d = {k: v for k, v in t.items() if v is not None and v != {} and k not in skip}
            if t.get("kind") == "monitor":      # 해상도나 번호만 바뀐 것은 같은 모니터다
                d = {k: v for k, v in d.items() if k not in ("rect", "monitor_dev")} | {"monitor_id": monitor_key(t)}
                if not t.get("named"):
                    d.pop("label", None)
            d.pop("fixed", None)
            d["enabled"] = bool(d.get("enabled", True))
            out.append(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str))
        return sorted(out)

    def _own_targets(self):
        """사용자가 가린 것(창·영역·모니터 전체). 알림 자리·보스 키처럼 저절로 생긴 것은 뺀다."""
        return [t for t in self.targets() if not t.get("special")]

    def has_targets(self):
        return bool(self._own_targets())

    def choose_preset(self, name, parent=None):
        """고른 프리셋을 바로 적용한다(되돌릴 수 있다). 내 화면에서 가림이 풀리는 '공유 화면만'으로 바뀔 때는 먼저 묻는다."""
        if not self.preset_diff(name):
            tell(parent, "지금 설정과 같아서 바뀌는 게 없어요.")
            return False
        if self._preset_scope(name) == "share" != self.scope() and not confirm_capture_only(parent, self):
            return False
        raw, too = self.preset_data(name), ()
        own = [t for t in self._own_targets() if t.get("style")]
        if own and self._full_targets(raw) is None and "panels" not in raw:     # 가릴 대상을 담지 않은 프리셋
            dlg = TargetApplyDialog(self, own, parent)
            run(dlg)
            too = dlg.chosen
        with self._undoable("효과 프리셋 ‘%s’ 적용" % name):
            self.apply_preset(name)
            for tid in too:
                self.set_target_style(tid, None)
        n = sum(t.get("enabled", True) for t in self.last_preset_missing)
        self.removed.emit("‘%s’%s 적용했어요%s" % (name, josa(name, "을를"), " (닫힌 창 %d개는 열면 가려져요)" % n if n else ""))
        return True

    def save_preset(self, name, targets=True):
        """지금 설정을 이름 붙여 저장한다(같은 이름이 있으면 덮어쓴다). targets = 가릴 대상도 담는가. 달라진 것이 있으면 True."""
        name = str(name).strip()
        if not name:
            return False
        new, old = self.snapshot_preset(targets), self.cfg["presets"].get(name)
        if old is not None and old != new:
            self._push_undo({"type": "preset_put", "text": "효과 프리셋 ‘%s’ 덮어쓰기" % name, "name": name, "old": old, "new": copy.deepcopy(new)})
        self.cfg["presets"][name] = new
        self._save_soon()
        self.presets_changed.emit()
        return old != new

    def lost_presets(self):
        """지우거나 고쳐서 지금은 없는 기본 프리셋."""
        return {n: p for n, p in config.START_PRESETS.items() if p not in self.cfg["presets"].values()}

    def restore_presets(self):
        """없어진 기본 프리셋을 다시 넣는다. 지금 있는 것은 그대로 둔다."""
        was = set(self.cfg["presets"])
        self.cfg["presets"] = self._with_presets(copy.deepcopy(self.lost_presets()))
        added = {n: p for n, p in self.cfg["presets"].items() if n not in was}
        if added:
            self._push_undo({"type": "preset_add", "text": "기본 효과 프리셋 다시 추가", "data": copy.deepcopy(added)})
            self._save_soon()
            self.presets_changed.emit()
            self.removed.emit("기본 효과 프리셋을 다시 추가했어요")

    def snapshot_preset(self, targets=True):
        """지금 상태를 통째로: 설정 + 단축키 + 가릴 대상(창은 프로그램·제목, 영역은 위치, 모니터 전체) 목록."""
        d = copy.deepcopy(config.make_preset(self.cfg))
        d.pop("panels", None)
        for k in HOTKEY_KEYS + ("capture_only_all",):
            if k in self.cfg:
                d[k] = self.cfg[k]
        if targets:
            d["targets"] = self._preset_targets()
        return d

    def _preset_targets(self):
        """지금 가림막을 프리셋에 담는 모양으로(창은 프로그램·제목, 영역은 위치, 모니터는 고유 이름).
        프리셋이 없는 창 대신 가린 창은, 고친 것이 없으면 담지 않는다: 원래 창이 닫힌 창으로 남아 있다."""
        def look(t):
            return bool(t["enabled"]), t.get("locked"), t.get("style") or None, t.get("in_use"), t.get("spot"), t.get("boss", True), t.get("own_title") or None
        tg = []
        stood = {t["stand"]: look(t) for t in self._own_targets() if t.get("closed") and t.get("stand")}
        for t in self._own_targets():
            if t["id"] in stood and not t.get("named") and look(t) == stood[t["id"]]:
                continue
            if t["kind"] == "window":
                if t.get("closed"):         # 제목은 모르고 자취만 안다
                    exe, title = os.path.basename(t["trace"]["path"]).lower(), ""
                else:
                    try:
                        exe = eng.window_exe(t["id"])[1]
                        title = self.engine.title_of(t["id"]).strip()
                    except Exception:
                        continue
                if not exe:
                    continue
                tg.append({"kind": "window", "exe": exe, "title": title})
                if t.get("closed"):
                    tg[-1]["trace"] = dict(t["trace"], path=exe)
                elif not recall.flows(exe) and self._flows(t):
                    tg[-1]["many"] = True
                if t.get("in_use") is not None:
                    tg[-1]["in_use"] = bool(t["in_use"])
                if not t.get("boss", True):
                    tg[-1]["boss"] = False
                if t.get("own_title"):
                    tg[-1]["own_title"] = dict(t["own_title"])
                if t.get("named"):
                    tg[-1].update(named=True, label=t["label"])
            elif is_monitor(t):
                tg.append({"kind": "monitor", "rect": [int(x) for x in t["rect"]], "label": t.get("label"), "named": bool(t.get("named")),
                           "monitor_id": t.get("monitor_id") or "", "monitor_dev": t.get("monitor_dev")})
            elif t.get("rect"):
                tg.append({"kind": "panel", "rect": [int(x) for x in t["rect"]], "label": t.get("label")})
            else:
                continue
            if t.get("spot") is not None:
                tg[-1]["spot"] = bool(t["spot"])
            if t.get("locked") is not None and not is_monitor(t):
                tg[-1]["locked"] = bool(t["locked"])
            tg[-1].update(style=copy.deepcopy(t.get("style")) or None, enabled=bool(t["enabled"]) and not t.get("by_share"))
        return tg

    def rename_preset(self, old, new):
        new = str(new).strip()
        if old not in self.cfg["presets"] or not new:
            return False
        if new != old and new in self.cfg["presets"]:
            return False
        d = self.cfg["presets"]
        self.cfg["presets"] = {(new if k == old else k): v for k, v in d.items()}
        self._save_soon()
        self.presets_changed.emit()
        return True

    def delete_preset(self, name):
        d = self.cfg["presets"]
        if name in d:
            self._push_undo({"type": "preset_del", "text": "효과 프리셋 ‘%s’ 삭제" % name, "name": name,
                             "at": list(d).index(name), "data": d.pop(name)})
            self._save_soon()
            self.presets_changed.emit()
            self.removed.emit("효과 프리셋 ‘%s’%s 삭제했어요" % (name, josa(name, "을를")))

    def preset_data(self, name):
        return self.cfg["presets"].get(name)

    @staticmethod
    def _clean_preset(raw):
        """저장 파일을 손으로 고쳤거나 옛 판의 값이어도 안전한 값만 남긴다."""
        return copy.deepcopy(config.fit_all(raw, config.PRESET_KEYS))

    def _match_windows(self, targets):
        """프리셋에 담긴 창들을 떠 있는 창에서 찾는다: ({창: 담긴 설정}, [닫힌 창으로 둘 설정]).
        같은 프로그램에서 제목이 같은 것 > 제목이 들어간 것 > 가리는 동안 그 제목이었던 것. 닫힌 채 담긴 창은 여기까지만.
        제목으로 못 찾으면 제목만 바뀐 같은 창일 수도, 다른 창일 수도 있다. 지금 가리고 있거나 달리 고를 창이 없을 때만 그 창을 가리고,
        제목이 저절로 바뀌는 프로그램이 아니면 담긴 창도 닫힌 창으로 남긴다. 문서마다 창이 따로인 프로그램은 대신 가리지 않는다."""
        want = [t for t in targets if t.get("kind") == "window" and t.get("exe")]
        found, wins = {}, []
        mine = {t["id"]: t for t in self._own_targets() if t["kind"] == "window" and not t.get("closed")}   # 제목을 지워 둔 창은 list_windows 에 안 나온다
        for h in dict.fromkeys([*mine, *(h for h, _l in eng.list_windows())]):
            try:
                wins.append((h, eng.window_exe(h)[1], self.engine.title_of(h).strip()))
            except Exception:
                continue

        def take(t, h):
            found[h] = t
            want.remove(t)

        def was(h, exe, title):
            seen = self._preset_trace(mine.get(h) or {})
            return seen is not None and seen.fits({exe}, title) > recall.PROGRAM
        same = lambda h, exe, a, b: recall.plain(a) == recall.plain(b)                              # noqa: E731
        for fits in (same, lambda h, exe, a, b: exe not in recall.DOCS and a.lower() in b.lower(), lambda h, exe, a, b: was(h, exe, a)):
            for t in want[:]:
                trace, name = self._preset_trace(t), str(t.get("title") or "")
                h = next((h for h, exe, title in wins if h not in found and exe == t["exe"]
                          and (trace.fits({exe}, title) > recall.PROGRAM if trace else name and fits(h, exe, name, title))), None)
                if h is not None:
                    take(t, h)
        too = []
        for t in [t for t in want if not self._preset_trace(t) and t["exe"] not in recall.DOCS]:
            left = [h for h, exe, _title in wins if exe == t["exe"] and h not in found]
            rest = sum(w["exe"] == t["exe"] and not self._preset_trace(w) for w in want)
            h = next((h for h in left if h in mine), left[0] if left and len(left) <= rest else None)
            if h is not None:
                take(t, h)
                if t.get("title") and not (recall.flows(t["exe"]) or t.get("many") or h in mine and self._flows(mine[h])):
                    too.append(dict(t, stand=h))
        return found, want + too

    def _flows(self, t):
        """제목이 자주 바뀌는 창인가(t = 목록의 한 줄)."""
        trace = self._preset_trace(t)
        return trace is not None and trace.many

    def _preset_trace(self, t):
        """닫힌 채 프리셋에 담긴 창의 자취. 열려 있을 때 담았으면 None."""
        d = recall.fit(t.get("trace"))
        return d and recall.Trace(self.cfg["salt"], d)

    def _closed_row(self, t):
        """프리셋에 담긴 창이 지금 없으면 닫힌 창으로 목록에 넣는다."""
        trace, title = self._preset_trace(t) or recall.Trace(self.cfg["salt"], path=str(t["exe"])), str(t.get("title") or "")
        trace.see(title)
        return dict(t, id=0, closed=True, stand=t.get("stand", 0), trace=trace.state(), label=t.get("label") if t.get("named") else title)

    def _rows_of(self, targets):
        """제목으로 적어 둔 가릴 대상을 엔진이 받는 모양으로: (모두, 그 가운데 지금 열려 있지 않은 창들)."""
        wins, missing = self._match_windows(targets)
        missing = [self._closed_row(t) for t in missing]
        rows = [t for t in targets if isinstance(t.get("rect"), list) and len(t["rect"]) == 4 and all(isinstance(x, int) for x in t["rect"])]
        return [t for k in ("panel", "monitor") for t in rows if t.get("kind") == k] + [dict(t, id=h) for h, t in wins.items()] + missing, missing

    def apply_preset(self, name):
        raw = self.preset_data(name)
        if raw is None:
            return False
        data = self._clean_preset(raw)
        panels = data.pop("panels", None)
        full = self._full_targets(raw)
        for k in HOTKEY_KEYS:
            if isinstance(raw.get(k), str):
                data[k] = raw[k]
        scope = self._preset_scope(name)
        data.update(capture_blur=scope != "mine", capture_only_all=scope == "share")
        self.cfg.update(data)
        self.last_preset_missing = []       # 지금 열려 있지 않은 창들
        if full is not None:
            rows, self.last_preset_missing = self._rows_of(full)
            self.engine.post("swap", copy.deepcopy(rows))
        elif panels is not None:        # 옛 프리셋: 영역만 바꾼다(창과 모니터 전체는 그대로)
            self.engine.post("swap", [dict(p, kind="panel", enabled=True) for p in panels], True)
        if full is None and data.keys() & {"auto_apps", "title_keywords"}:      # 프리셋의 '항상 가릴' 창은 꺼 두었던 것도 켠다
            for t in self._own_targets():
                if t["kind"] == "window" and not t.get("closed") and self.auto_why(t["id"], self.exe_of(t["id"])[1]):
                    self.enable(t["id"], True)
        self.engine.post("restyle")
        self.engine.post("redraw")
        self.engine.post("hotkey")
        config.save(self._cfg_to_save())
        self.changed.emit()
        return True

    def _request_redraw(self):
        if self._redraw_t.isActive():
            self._redraw_dirty = True
        else:
            self.engine.post("redraw")
            self._redraw_t.start()

    def _redraw_tick(self):
        if self._redraw_dirty:
            self._redraw_dirty = False
            self.engine.post("redraw")
        else:
            self._redraw_t.stop()

    def set_option(self, key, on):
        on = bool(on)
        self.set_value(key, on)
        if key == "pick_own_windows":
            eng.INCLUDE_OWN = on
        elif key == "keep_images" and not on:
            self.cfg["recent_images"] = []
            self.changed.emit()
        if key == "update_auto" and on:
            self.try_auto_install()
        elif key == "update_auto":
            self.auto_pending = False

    # ---- 간단 설정(마법사)
    def apply_wizard(self, changes, usage):
        """간단 설정 결과를 적용한다. 엔진에 다시 그리기·단축키를 알리고 저장한다."""
        again = self.cfg["first_run_done"]
        with self._undoable("간단 설정") if again else nullcontext():
            for k, v in changes.items():
                if k == "scope":
                    if v != self.scope():
                        self.set_scope(v)
                elif k == "panic_hotkey":
                    self.set_hotkey(v, "panic_hotkey")
                elif isinstance(v, bool):
                    self.set_option(k, v)
                else:
                    self.set_value(k, v)
            self.set_value("usage", usage)
            self.set_value("first_run_done", True)
            self.engine.post("restyle")
            self.engine.post("redraw")
            self.engine.post("hotkey")
            self._flush()
        self.changed.emit()
        if again:
            self.removed.emit("설정을 바꿨어요")

    def wizard_replaces(self):
        """간단 설정이 바꾸는 것 가운데 이미 바꿔 둔 것이 있는가."""
        from .wizard import KEYS
        return any(self.cfg.get(k) != config.DEFAULTS[k] for k in KEYS)

    def skip_wizard(self):
        """간단 설정을 건너뜀: 다음부터 처음 화면을 띄우지 않을 뿐 다른 설정은 그대로."""
        self.set_value("first_run_done", True)
        self._flush()

    # ---- 화면에서 직접 클릭해서 고르기
    def start_pick(self, then=None):
        """then(창, 이름) = 고른 창으로 할 일. 없으면 목록에 넣는다."""
        if self._pick_timer:
            return
        self._pick_then = then
        self._pick_left = bool(_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        self._pick_esc = bool(_user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
        self._pick_t0 = 0
        self._pick_last = None
        self.pick_added = False
        self._pick_timer = QTimer(self, interval=30)
        self._pick_timer.timeout.connect(self._pick_tick)
        self._pick_timer.start()
        self.engine.post("shield", True, any_hwnd())    # 고르는 클릭이 아래 프로그램에 가지 않게
        self.picking.emit(True)

    def _end_pick(self):
        if self._pick_timer:
            self._pick_timer.stop()
            self._pick_timer.deleteLater()
            self._pick_timer = None
            self.engine.post("shield", False)
            self.highlight(None)
            self._pick_last = None
            self.pick_label.emit("")
            self.picking.emit(False)

    def _pick_tick(self):
        self._pick_t0 += 30
        if self._pick_t0 > 15000:
            self._end_pick()
            return
        left = bool(_user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
        esc = bool(_user32.GetAsyncKeyState(VK_ESCAPE) & 0x8000)
        h = eng.window_at_cursor()           # 우리 창은 엔진이 알아서 걸러 준다(None)
        if h != self._pick_last:
            self._pick_last = h
            self.highlight(h)
        self.pick_label.emit(eng.window_label(h) if h else "")
        if esc and not self._pick_esc:
            self._end_pick()
            return
        if left and not self._pick_left:
            self._pick_commit()
            return
        self._pick_left, self._pick_esc = left, esc

    def _pick_commit(self):
        """지금 커서 밑 창을 고른다. 고를 창이 없는 곳(바탕 화면 등)을 눌러도 고르기는 끝낸다."""
        if not self._pick_timer:
            return
        h = eng.window_at_cursor()
        self.pick_added = bool(h)       # _end_pick 이 곧바로 창에 알리므로 먼저 정한다
        self._end_pick()
        if h:
            (self._pick_then or self.add_window)(h, eng.window_label(h))
        else:
            self.notify.emit("가릴 수 있는 창이 없는 곳이에요")

    # ---- 업데이트
    def start_background_checks(self):
        QTimer.singleShot(4000, lambda: self.check_async("startup"))
        self._periodic.start()

    def check_async(self, mode):
        def work():
            try:
                if mode == "startup":
                    self.updater.clean_up()
                res = self.updater.check()
            except Exception as e:      # 확인은 어떤 경우에도 앱을 죽이면 안 된다
                config.log("update check error: %r" % (e,))
                from .updater import CheckResult
                res = CheckResult("failed")
            self.checked.emit(res, mode)
        threading.Thread(target=work, daemon=True, name="wincover-check").start()

    def on_checked(self, res, mode):
        """GUI 스레드에서 부른다."""
        if res.kind == "available":
            self.manifest = res.manifest
        elif res.kind == "none":
            self.manifest = None
        self.changed.emit()
        if mode == "manual" or res.kind != "available":
            return
        if self.cfg["update_auto"]:
            self.try_auto_install()
        elif mode == "startup" and not self.cfg["update_no_popup"] \
                and self.cfg["update_skip"] != res.manifest.version:
            self.popup_update.emit(res)

    def update_available(self):
        return self.manifest is not None

    def try_auto_install(self):
        if not self.manifest or self.update_busy or not self.cfg["update_auto"] \
                or self.cfg["update_skip"] == self.manifest.version:
            return
        if self._covering() or self._modal():
            self.auto_pending = True        # 다 꺼지거나 닫히면 다시 시도
            return
        self.auto_pending = False
        self.notify.emit("새 버전으로 업데이트할게요")
        self.start_download(auto=True)

    def start_download(self, auto=False):
        if not self.manifest or self.update_busy:
            return
        self.update_busy = True
        self._cancel = False
        self._auto_run = auto
        self._agreed = not auto and self.boss_on()      # 보스 키가 풀려도 된다고 했다
        pkg = self.manifest.app

        def work():
            try:
                path = self.updater.download(
                    pkg, on_progress=lambda n: self.dl_progress.emit(int(n), int(pkg.size)),
                    cancelled=lambda: self._cancel)
                self._dl_done.emit(path)
            except Exception as e:
                self._dl_done.emit(e)
        threading.Thread(target=work, daemon=True, name="wincover-download").start()

    def cancel_download(self):
        self._cancel = True

    def _go_on(self):
        if self._cancel or not self.boss_on():
            self._boss_t.stop()
            self._on_dl_done(self._zip)

    def _waits(self):
        """[지금 업데이트]를 누른 뒤에 보스 키를 눌렀는가. 풀릴 때까지 기다렸다가 이어서 한다."""
        return not (self._auto_run or self._agreed or self._cancel) and self.boss_on()

    def _on_dl_done(self, result):
        if isinstance(result, str):
            self._zip = result
            if self._waits():
                self._boss_t.start()
                self.update_waits.emit(True)
                return
            self.update_waits.emit(False)
        if self._update_stops(result):
            return

        def work():
            try:
                self._inst_ready.emit(self.updater.launch_installer(result))
            except Exception as e:
                self._inst_ready.emit(e)
        threading.Thread(target=work, daemon=True, name="wincover-install").start()

    def _on_inst_ready(self, result):
        """새 버전이 파일을 다 갖다 놓고 이 앱이 끝나기를 기다린다."""
        if not isinstance(result, Exception) and self._waits():
            def undo():
                try:
                    installer.call_off(result, sys.executable)
                except Exception as e:
                    config.log("call off error: %r" % (e,))
                self._dl_done.emit(self._zip)
            threading.Thread(target=undo, daemon=True, name="wincover-call-off").start()
            return
        stops = self._update_stops(result)
        if stops and not isinstance(result, Exception):
            threading.Thread(target=installer.call_off, args=(result, sys.executable), daemon=True, name="wincover-call-off").start()
            return
        # 설치가 안 되거나 새 버전이 안 켜져 되돌아오면 켤 때마다 다시 하지 않게 적어 둔다([업데이트] 단추로는 언제든 된다)
        if self.manifest and (self._auto_run or not stops):
            self.cfg["update_skip"] = self.manifest.version
        self._flush()
        if not stops:
            w = self.confirm_parent
            installer.keep_window(w is not None and w.isVisible() and not w.isMinimized())
            _user32.AllowSetForegroundWindow(-1)        # 새로 켜진 것이 창을 앞에 띄울 수 있게
            self.quit()

    def _update_stops(self, result):
        """업데이트를 더 하지 않을 때인가."""
        self.update_busy = isinstance(result, str)
        self.update_failed = isinstance(result, Exception)      # 가리는 중이라 미룬 것이 아니다
        if isinstance(result, Exception):
            if not isinstance(result, UpdateCancelled):
                config.log("update error: %r" % (result,))
            self.update_error.emit(str(result) if isinstance(result, UpdateError) else
                                   "" if isinstance(result, UpdateCancelled) else "업데이트하지 못했어요")
            return True
        if self._cancel:                # 설치하는 사이에 창을 닫았다
            self.update_busy = False
            self.update_error.emit("")
            return True
        if self._auto_run and (self._covering() or self._modal()):      # 받는 사이에 켰다: 꺼지면 다시 한다
            self.update_busy, self.auto_pending = False, True
            self.update_error.emit("")
            return True
        return False

    # ---- 비밀번호
    def let_in(self, info=""):
        """우리 창을 보거나 숨긴 것을 되돌려도 되는가. 창이 이미 열려 있으면 묻지 않는다."""
        w = self.confirm_parent
        if not self.cfg["password"] or w is not None and w.isVisible() and not w.isMinimized():
            return True
        return lock.ask(self.cfg["password"], info=info)

    def set_password(self, on, parent=None):
        """비밀번호를 새로 정하거나(on) 없앤다. 있던 것은 먼저 묻는다. 했으면 True."""
        old = self.cfg["password"]
        if old and not lock.ask(old, parent, "비밀번호 바꾸기" if on else "비밀번호 끄기", "지금 비밀번호를 입력하세요."):
            return False
        new = lock.choose(parent) if on else ""
        if on and not new:
            return False
        self.set_value("password", new)
        return True

    def ask_quit(self, parent=None):
        """[종료]를 눌렀을 때. 가리는 중이면 모두 풀리므로 먼저 묻는다."""
        n = self.active_count()
        if self._confirming:
            return
        if self.cfg["password"]:
            info = ("가리거나 숨긴 %d개가" if self.counts()[1] else "가리고 있는 %d개가") % n + " 모두 풀려요. 다시 켜면 이어서 가려요." if n else ""
            if lock.ask(self.cfg["password"], parent, "종료", info, "종료", danger=True):
                self.quit()
            return
        if n:
            self._confirming = True
            try:
                if not ask(parent, "종료", "종료할까요?" if disguise.hidden() else "%s를 종료할까요?" % APP_NAME,
                           ("가리거나 숨긴 %d개가" if self.counts()[1] else "가리고 있는 %d개가") % n + " 모두 풀려요. 다시 켜면 이어서 가려요.", "종료", danger=True)[0]:
                    return
            finally:
                self._confirming = False
        self.quit()

    def ask_uninstall(self, parent=None):
        """[창가리기 제거]. 파일은 끝난 뒤에 지워진다."""
        if self._confirming or self.cfg["password"] and not lock.ask(self.cfg["password"], parent, "창가리기 제거", "비밀번호를 입력하세요."):
            return
        ok, wipe = ask(parent, "창가리기 제거", "창가리기를 제거할까요?",
                       ("가린 것이 모두 풀려요.\n" if self.active_count() else "") + "프로그램 파일, 자동 실행과 시작 메뉴 등록이 지워져요.\n되돌릴 수 없어요.",
                       "제거", "설정도 지우기", QMessageBox.Warning, danger=True)
        if not ok:
            return
        if not uninstall.begin():
            tell(parent, "제거하지 못했어요.", "권한을 묻는 창이 뜨면 [예]를 눌러 주세요.", QMessageBox.Warning)
            return
        self.removing = wipe
        self.quit()

    def quit(self):
        self.quitting = True
        QApplication.quit()


class _Checks(QCheckBox):
    """체크 상자 여러 개를 담은 것. QMessageBox 가 체크 상자를 하나만 받아서 그 하나인 척한다."""

    def __init__(self, boxes):
        super().__init__()
        self.setFocusPolicy(Qt.NoFocus)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(px(8))
        for b in boxes:
            col.addWidget(b)

    def sizeHint(self):
        return self.layout().sizeHint()

    minimumSizeHint = sizeHint

    def hitButton(self, _pos):
        return False

    def paintEvent(self, _ev):
        pass


def ask(parent, title, text, info, yes, check="", icon=QMessageBox.Question, danger=False, careful=False, checked=False):
    """[yes]와 [취소]를 묻는다. (yes 를 눌렀는가, 체크 상자를 켰는가)를 돌려준다.
    check 가 [(글, 켜 둘지)] 이면 체크 상자 여러 개이고, 그 차례대로 켰는가의 목록을 돌려준다.
    danger = 빨간 단추(지우기·초기화). danger 나 careful 이면 엔터를 쳐도 취소."""
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.PlainText)         # 창 제목에 <img> 같은 것이 있어도 적힌 그대로
    box.setText(text)
    box.setInformativeText(info)
    ok = box.addButton(yes, QMessageBox.AcceptRole)
    ok.setObjectName("danger" if danger else "primary")
    cancel = box.addButton("취소", QMessageBox.RejectRole)
    box.setDefaultButton(cancel if danger or careful else ok)
    box.setEscapeButton(cancel)
    many = not isinstance(check, str)
    cbs = []
    for t, on in check if many else [(check, checked)] if check else ():
        cbs.append(QCheckBox(t))
        cbs[-1].setChecked(on)
    held = _Checks(cbs) if len(cbs) > 1 else cbs[0] if cbs else None        # 창이 떠 있는 동안 붙들고 있어야 한다
    if held:
        box.setCheckBox(held)
    _widen(box)
    box.setWindowFlag(Qt.WindowStaysOnTopHint, True)        # 가림막 위에도 보이게
    box.exec()
    on = [cb.isChecked() for cb in cbs]
    return box.clickedButton() is ok, on if many else any(on)


def _widen(box):
    """글이 좁은 칸에서 여러 줄로 꺾이지 않게 넓히고, 아주 길면(긴 이름) 줄을 나눈다."""
    most, w = min(px(410), screen_at_cursor().availableGeometry().width() - px(90)), px(230)
    raw = box.__dict__.setdefault("raw", (box.text(), box.informativeText()))      # 다시 부를 때 나눈 줄을 또 나누지 않게
    for name, text, put in (("qt_msgbox_label", raw[0], box.setText), ("qt_msgbox_informativelabel", raw[1], box.setInformativeText)):
        q = box.findChild(QLabel, name)
        if q is None or not text:
            continue
        q.ensurePolished()                              # 제목은 굵은 글자라 상자의 글꼴로 재면 모자란다
        fm = q.fontMetrics()
        if q.textFormat() != Qt.RichText:
            put(broken(text, fm, most))
        w = max([w] + [fm.horizontalAdvance(t) + px(10) for t in q.text().split("\n")])
    box.setStyleSheet("QLabel#qt_msgbox_label, QLabel#qt_msgbox_informativelabel { min-width: %dpx; }" % min(w, most + px(10)))
    box.widen = _widen          # 화면 비율이 바뀌면 다시 부른다(scale.Scaler)


def tell(parent, text, info="", icon=QMessageBox.Information):
    """[확인]만 있는 알림 창."""
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(APP_NAME)
    box.setTextFormat(Qt.PlainText)
    box.setText(text)
    box.setInformativeText(info)
    box.addButton("확인", QMessageBox.AcceptRole).setObjectName("primary")
    _widen(box)
    box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    box.exec()


def ask_text(parent, title, name, text="", yes="확인", check=None):
    """글 한 줄을 입력받는다. 취소하면 빈 글. check = 아래에 둘 체크 상자(켜짐·꺼짐은 부른 쪽에서 본다)."""
    d = QDialog(parent)
    d.setWindowTitle(title)
    lay = QVBoxLayout(d)
    lay.setContentsMargins(px(20), px(18), px(20), px(16))
    lay.setSpacing(px(8))
    lay.addWidget(QLabel(name))
    edit = QLineEdit(text)
    edit.setMaxLength(60)
    edit.setMinimumWidth(px(300))
    edit.selectAll()
    lay.addWidget(edit)
    if check is not None:
        lay.addSpacing(px(2))
        lay.addWidget(check)
    lay.addSpacing(px(6))
    row = QHBoxLayout()
    row.addStretch(1)
    ok = button(yes, "primary", on_click=d.accept)
    ok.setDefault(True)
    row.addWidget(ok)
    row.addWidget(button("취소", on_click=d.reject))
    lay.addLayout(row)
    edit.textChanged.connect(lambda t: ok.setEnabled(bool(t.strip())))
    ok.setEnabled(bool(text.strip()))
    return edit.text().strip() if run(d) else ""


def app_label_short(exe):
    return exe[:-4] if exe.lower().endswith(".exe") else exe


def fill_presets(menu, core, parent):
    """메뉴에 프리셋들을 넣는다. 지금 설정과 같은 것에는 표시가 붙는다."""
    for n in core.preset_names():
        a = menu.addAction(n.replace("&", "&&"))
        a.setCheckable(True)
        a.setChecked(not core.preset_diff(n))
        a.triggered.connect(lambda _=False, n=n: core.choose_preset(n, parent))


class TargetApplyDialog(QDialog):
    """가릴 대상을 담지 않은 프리셋을 적용할 때, 따로 정한 효과를 쓰는 대상도 함께 바꿀지 고르는 창."""

    def __init__(self, core, targets, parent=None):
        super().__init__(parent)
        self.core, self.chosen = core, []
        self.setWindowTitle(APP_NAME)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(10))
        lay.addWidget(label("개별 설정을 쓰는 대상이 있어요. 함께 바꿀 것을 선택하세요.", wrap=True))
        self.lst = QListWidget()
        for t in targets:
            it = QListWidgetItem(eng.strip_exe_suffix(str(t["label"])))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked)
            it.setData(Qt.UserRole, t["id"])
            self.lst.addItem(it)
        lay.addWidget(self.lst, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = button("바꾸기", "primary", on_click=self._ok)
        ok.setDefault(True)
        row.addWidget(ok)
        row.addWidget(button("그대로 두기", on_click=self.reject))
        lay.addLayout(row)
        self.setMinimumSize(px(380), px(260))

    def _ok(self):
        items = [self.lst.item(i) for i in range(self.lst.count())]
        self.chosen = [it.data(Qt.UserRole) for it in items if it.checkState() == Qt.Checked]
        self.accept()


# ------------------------------------------------------------------ 업데이트 창
class UpdateDialog(QDialog):
    RESTARTS = "설치가 끝나면 프로그램이 다시 시작돼요.\n그 몇 초 동안은 가림이 풀려요."

    def __init__(self, core, parent=None, result=None):
        super().__init__(parent)
        self.core = core
        self.setWindowTitle("업데이트")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self._mode = ""
        self._res = result
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(20), px(18), px(20), px(16))
        lay.setSpacing(px(10))
        self.title = label("", "h1", wrap=True)
        self.body = label("", wrap=True)
        self.body.setTextFormat(Qt.PlainText)
        self.body.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.btn1 = button("", "primary")
        self.btn2 = button("")
        self.btn_page = button("직접 내려받기", "link", tip="브라우저에서 배포 페이지를 열어요", on_click=lambda: QDesktopServices.openUrl(QUrl(core.updater.page())))
        self.btn_page.hide()
        row = QHBoxLayout()
        row.addWidget(self.btn_page)
        row.addStretch(1)
        row.addWidget(self.btn1)
        row.addWidget(self.btn2)
        for w in (self.title, self.body, self.bar):
            lay.addWidget(w)
        lay.addSpacing(px(4))
        lay.addStretch(1)
        lay.addLayout(row)
        self.setMinimumWidth(px(400))
        self.resize(px(640), 0)
        core.checked.connect(self._on_checked)
        core.dl_progress.connect(self._on_progress)
        core.update_error.connect(self._on_error)
        core.update_waits.connect(self._on_waits)
        if result is None:
            self.begin_check()
        else:
            self.show_result(result)

    def _buttons(self, a, b, fa=None, fb=None, page=False):
        self.btn_page.setVisible(page and bool(self.core.updater.page()))
        for btn, text, fn in ((self.btn1, a, fa), (self.btn2, b, fb)):
            if getattr(btn, "_wired", False):
                btn.clicked.disconnect()
                btn._wired = False
            btn.setVisible(bool(text))
            if text:
                btn.setText(text)
                btn.clicked.connect(fn or self.close)
                btn._wired = True
        self.btn1.setDefault(True)
        self._fit()

    def _fit(self):
        """내용이 길어지면 늘리기만 한다(확인 중 → 결과 → 받는 중에 창이 커졌다 작아졌다 하지 않게)."""
        self.layout().activate()
        self.resize(self.size().expandedTo(self.sizeHint()).expandedTo(QSize(0, px(150))))
        keep_inside(self)

    def rescaled(self):
        self.resize(self.width(), 0)
        self._fit()

    def begin_check(self):
        self._mode = "checking"
        self.title.setText("새 버전 확인 중…")
        self.body.setText("")
        self.body.setVisible(False)
        self.bar.setVisible(True)
        self.bar.setRange(0, 0)
        self._buttons("닫기", "")
        self.core.check_async("manual")

    def _on_checked(self, res, mode):
        if mode == "manual" and self._mode == "checking":
            self.show_result(res)

    def show_result(self, res):
        self._res = res
        self._mode = "result"
        self.bar.setVisible(False)
        self.body.setVisible(True)
        if res.kind == "available":
            m = res.manifest
            self.title.setText("새 버전이 있어요")
            lines = [m.date] if m.date else []
            lines.append(m.note)
            lines += ["· " + i for i in m.items]
            self.body.setText("\n".join(x for x in lines if x))
            self._buttons("지금 업데이트", "나중에", self.start_update, self.later)
        elif res.kind == "none":
            self.title.setText("최신 버전이에요")
            self.body.setText(build_label(_version.BUILD))
            self._buttons("닫기", "")
        elif res.kind == "disabled":
            self.title.setText("이 버전은 업데이트를 확인하지 않아요")
            self.body.setText("개발용으로 실행 중이에요.")
            self._buttons("닫기", "")
        else:
            self.title.setText("새 버전을 확인하지 못했어요")
            self.body.setText(res.reason or "인터넷 연결을 확인해 주세요.")
            self._buttons("다시 확인", "닫기", self.begin_check, self.close)

    def later(self):
        m = self._res.manifest if self._res else None
        if m:
            self.core.cfg["update_skip"] = m.version
            self.core._save_soon()
        self.close()

    def start_update(self):
        text = "업데이트하면 지금 가리거나 숨긴 것이 풀려요." if self.core.boss_on() else \
            "업데이트하는 몇 초 동안은 가림이 풀려요." if self.core.active_count() else ""
        if text and not ask(self, "업데이트", "지금 업데이트할까요?", text, "업데이트")[0]:
            return
        self.core.manifest = self._res.manifest
        self._mode = "downloading"
        self.title.setText("새 버전 받는 중…")
        self.body.setText(self.RESTARTS)
        self.bar.setVisible(True)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self._buttons("취소", "", self.core.cancel_download)
        self.core.start_download()

    def _on_progress(self, n, total):
        if self._mode == "downloading" and total > 0:
            self.bar.setRange(0, total if n < total else 0)
            self.bar.setValue(min(n, total))
            if n >= total:
                self.title.setText("설치하는 중…")
                self._buttons("", "")

    def _on_waits(self, on):
        if self._mode == "downloading":
            self.title.setText("잠시 멈췄어요" if on else "설치하는 중…")
            self.body.setText("보스 키나 자리 비움 가림이 풀리면 이어서 설치해요." if on else self.RESTARTS)
            self._buttons("취소" if on else "", "", self.core.cancel_download)

    def _on_error(self, msg):
        if self._mode != "downloading":
            return
        if not msg:                      # 취소
            if self._res:
                self.show_result(self._res)
            return
        self.show_failure("업데이트하지 못했어요", msg, self.core.update_failed)

    def show_failure(self, title, why, page=True):
        self._mode = "result"
        self.bar.setVisible(False)
        self.title.setText(title)
        self.body.setText(why)
        self.body.setVisible(bool(why))
        self._buttons("다시 확인", "닫기", self.begin_check, self.close, page)

    def closeEvent(self, ev):
        if self._mode == "downloading":
            self.core.cancel_download()
        super().closeEvent(ev)


def app_name(exe):
    return exe[:-4] if exe.endswith(".exe") else exe


def icon_pixmap(icon, size, dpr):
    """한 변이 size(논리 크기)인 그림. 작은 아이콘은 늘려서 크기를 맞춘다."""
    n = max(1, round(size * dpr))
    pm = icon.pixmap(QSize(n, n), 1.0)      # 배율을 적지 않으면 Qt 가 배율을 한 번 더 곱해 잘려 보인다
    if not pm.isNull() and max(pm.width(), pm.height()) != n:
        pm = pm.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(dpr)
    return pm


def faint(pm):
    """흐리게 한 그림."""
    out = QPixmap(pm.size())
    out.setDevicePixelRatio(pm.devicePixelRatio())
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setOpacity(0.45)
    p.drawPixmap(0, 0, pm)
    p.end()
    return out


def pil_to_qimage(im):
    im = im.convert("RGB")
    w, h = im.size
    return QImage(im.tobytes(), w, h, w * 3, QImage.Format_RGB888).copy()


# ------------------------------------------------------------------ 단축키 입력칸
_HK_KEYS = {Qt.Key_Space: "Space", Qt.Key_Pause: "Pause", Qt.Key_ScrollLock: "ScrollLock",
            Qt.Key_Insert: "Insert", Qt.Key_Home: "Home", Qt.Key_End: "End",
            Qt.Key_PageUp: "PageUp", Qt.Key_PageDown: "PageDown", Qt.Key_QuoteLeft: "`",
            Qt.Key_Minus: "-", Qt.Key_Equal: "=", Qt.Key_BracketLeft: "[",
            Qt.Key_BracketRight: "]", Qt.Key_Semicolon: ";", Qt.Key_Apostrophe: "'",
            Qt.Key_Comma: ",", Qt.Key_Period: ".", Qt.Key_Slash: "/", Qt.Key_Backslash: "\\"}
_SHIFTED = dict(zip("!@#$%^&*()_+{}|:\"<>?~", "1234567890-=[]\\;',./`"))        # Shift 와 함께 누르면 Qt 는 윗글자로 알려 준다


def qt_to_hotkey(seq):
    """QKeySequence -> 'Ctrl+Alt+B'. 조합키(Ctrl/Alt/Win)가 없고 F1~F24 도 아니면 None."""
    if seq.isEmpty():
        return None
    kc = seq[0]
    mods, key = kc.keyboardModifiers(), kc.key()
    parts = []
    for flag, name in ((Qt.ControlModifier, "Ctrl"), (Qt.AltModifier, "Alt"),
                       (Qt.ShiftModifier, "Shift"), (Qt.MetaModifier, "Win")):
        if mods & flag:
            parts.append(name)
    k = int(key.value) if hasattr(key, "value") else int(key)
    if mods & Qt.ShiftModifier and k < 128 and chr(k) in _SHIFTED:
        k = ord(_SHIFTED[chr(k)])
        key = Qt.Key(k)
    is_f = int(Qt.Key_F1.value) <= k <= int(Qt.Key_F24.value)
    if is_f:
        name = "F%d" % (k - int(Qt.Key_F1.value) + 1)
    elif int(Qt.Key_A.value) <= k <= int(Qt.Key_Z.value) or int(Qt.Key_0.value) <= k <= int(Qt.Key_9.value):
        name = chr(k)
    elif key in _HK_KEYS:
        name = _HK_KEYS[key]
    else:
        return None
    if not is_f and not any(p in parts for p in ("Ctrl", "Alt", "Win")):
        return None
    return "+".join(parts + [name])


def hotkey_to_qt(text):
    return QKeySequence(text.replace("Win", "Meta")) if text else QKeySequence()


class HotkeyEdit(QKeySequenceEdit):
    """단축키 입력칸. 비어 있으면 '눌러서 설정', 고르는 중이면 '키를 누르세요'.
    Qt 가 때때로 기본 안내("단축키를 누르십시오")로 되돌리므로 그때마다 다시 건다."""

    def __init__(self):
        super().__init__()
        self.setMaximumSequenceLength(1)
        self._line = self.findChild(QLineEdit)
        self._line.textChanged.connect(lambda _t: QTimer.singleShot(0, self, self._hint))
        self._hint()

    def _hint(self):
        want = "키를 누르세요" if self.focused() else "눌러서 설정"
        if self._line.placeholderText() != want:
            self._line.setPlaceholderText(want)

    def focused(self, w=None):
        w = w or QApplication.focusWidget()
        return w is not None and (w is self or self.isAncestorOf(w))

    def event(self, ev):
        r = super().event(ev)
        if ev.type() in (QEvent.FocusIn, QEvent.FocusOut, QEvent.Show, QEvent.KeyRelease, QEvent.LanguageChange):
            self._hint()
            QTimer.singleShot(0, self, self._hint)
        return r

    def set_hotkey(self, text):
        """신호 없이 넣는다."""
        want = hotkey_to_qt(text)
        if self.keySequence() != want:
            set_quietly(self, self.setKeySequence, want)
        self._hint()


# ------------------------------------------------------------------ 줄 바꿈되는 배치(이름표용)
class FlowLayout(QLayout):
    def __init__(self, parent=None, hspace=6, vspace=6):
        """hspace, vspace = 화면 비율 100% 때의 간격."""
        super().__init__(parent)
        self._items = []
        self._h, self._v = hspace, vspace

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return self._do(QRect(0, 0, w, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        s = QSize()
        for it in self._items:
            s = s.expandedTo(it.minimumSize())
        m = self.contentsMargins()
        return s + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h, gap = r.x(), r.y(), 0, px(self._h)
        for it in self._items:
            if it.isEmpty():            # 숨긴 것
                continue
            sz = it.sizeHint()
            if x + sz.width() > r.right() + 1 and line_h > 0:
                x = r.x()
                y += line_h + px(self._v)
                line_h = 0
            if not test:
                it.setGeometry(QRect(QPoint(x, y), sz))
            x += sz.width() + gap
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y() + m.bottom()


# ------------------------------------------------------------------ 창 카드(고르기 창)
class PickCard(QFrame):
    clicked = Signal(bool)      # 눌렀다(Shift 를 누른 채인가)
    activated = Signal()        # 더블클릭

    def __init__(self, core, hwnd, label_, title, app, path, exe, covered, on=False):
        """covered = 이미 목록에 있다, on = 지금 가리는 중이다."""
        super().__init__()
        self.core, self.hwnd, self.label = core, hwnd, label_
        self.title, self.app, self.exe, self.covered, self.on = title, app, exe, covered, on
        self.selected = False
        self._img = None
        self._pressed = False
        self._skip = False
        self.setObjectName("card")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(plain_tip(title + "\n" + app))
        self.m = px(8)
        self.path = path
        lay = QVBoxLayout(self)
        lay.setContentsMargins(self.m, self.m, self.m, self.m)
        lay.setSpacing(px(5))
        self.thumb = QLabel("")
        self.thumb.setObjectName("thumb")
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setWordWrap(True)
        self.thumb.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.thumb)
        self.badge = label("가리는 중" if on else "목록에 있음", "badge")
        self.badge.setParent(self.thumb)
        self.badge.move(self.m, self.m)
        self.badge.setVisible(covered)
        cs = px(24)
        self.check = QLabel("", self.thumb)
        self.check.setObjectName("check")
        self.check.setAlignment(Qt.AlignCenter)
        self.check.setFixedSize(cs, cs)
        row = QHBoxLayout()
        row.setSpacing(px(7))
        ic = self.ic = QLabel()
        ic.setFixedSize(px(20), px(20))
        self._draw_icon()
        name = ElidedLabel(title)
        name.setToolTip("")
        row.addWidget(ic)
        row.addWidget(name, 1)
        lay.addLayout(row)
        for w in (ic, name):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)

    def _draw_icon(self):
        self.ic.setPixmap(icon_pixmap(self.core.icon_for(self.path), px(20), self.devicePixelRatioF()))

    def rescaled(self):
        self.m = px(8)
        self.badge.move(self.m, self.m)
        self._draw_icon()
        self.set_selected(self.selected)

    def set_width(self, cw):
        self.setFixedWidth(cw)
        iw = cw - 2 * self.m - 4
        self.thumb.setFixedSize(iw, int(iw * 0.6))
        self.badge.adjustSize()
        self.check.move(iw - self.check.width() - self.m, self.m)
        self._apply_pix()

    def set_image(self, img):
        self._img = img
        if img is None:
            self.thumb.setText("미리보기 없음")
        self._apply_pix()

    def _apply_pix(self):
        if self._img is None or self._img.isNull():
            return
        dpr = self.devicePixelRatioF()
        sz = self.thumb.size()
        pm = QPixmap.fromImage(self._img.scaled(
            QSize(int(sz.width() * dpr), int(sz.height() * dpr)),
            Qt.KeepAspectRatio, Qt.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        self.thumb.setPixmap(pm)

    def set_selected(self, on):
        self.selected = bool(on)
        self.setProperty("sel", self.selected)
        self.check.setProperty("on", self.selected)
        self.check.setPixmap(theme.pixmap("check", px(14), "on_accent", self.devicePixelRatioF()) if on else QPixmap())
        repolish(self)
        repolish(self.check)

    # ---- 마우스·키보드
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._pressed = True
            self._skip = False
        super().mousePressEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self._pressed and not self._skip \
                and self.rect().contains(ev.position().toPoint()):
            self.clicked.emit(bool(ev.modifiers() & Qt.ShiftModifier))
        self._pressed = False

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._skip = True
            self.set_selected(True)
            self.activated.emit()

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit(bool(ev.modifiers() & Qt.ShiftModifier))
        else:
            super().keyPressEvent(ev)

    # ---- 진짜 창에 테두리
    def enterEvent(self, ev):
        self.core.highlight(self.hwnd)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        self.core.highlight(None)
        super().leaveEvent(ev)

    def focusInEvent(self, ev):
        self.core.highlight(self.hwnd)
        super().focusInEvent(ev)

    def focusOutEvent(self, ev):
        self.core.highlight(None)
        super().focusOutEvent(ev)


# ------------------------------------------------------------------ 가릴 창 선택
class PickerDialog(QDialog):
    pick_screen = Signal()          # [화면에서 직접 선택]
    _thumb = Signal(int, object)

    def __init__(self, core, parent, one=None, then=None):
        """one = 가릴 창을 바꿀 항목(목록의 한 줄). 그러면 하나만 고르고, 고른 것을 then(창, 이름)에 넘긴다."""
        super().__init__(parent)
        self.core, self.one, self.then = core, one, then
        self.setWindowTitle("‘%s’ 창 바꾸기" % core._name_of(one) if one else "가릴 창 선택")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.card_min = px(214)
        self.gap = px(10)
        self.cards = {}
        self._thumbs = {}
        self._closed = False
        self._last = 0                  # Shift 없이 마지막으로 누른 창
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="wincover-thumb")
        self._thumb.connect(self._on_thumb)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(16), px(16), px(16), px(14))
        lay.setSpacing(px(10))
        top = QHBoxLayout()
        top.setSpacing(px(8))
        self.search = ClearEdit(icon="search")
        self.search.setPlaceholderText("창 제목이나 프로그램 이름 검색")
        self.search.textChanged.connect(self._reflow)
        self.btn_screen = button("화면에서 직접 선택", icon="click", on_click=self._pick_on_screen,
                                 tip="화면에 보이는 창을 클릭해서 선택해요")
        self.btn_reload = icon_button("refresh", "새로고침", self.reload)
        top.addWidget(self.search, 1)
        top.addWidget(self.btn_screen)
        top.addWidget(self.btn_reload)
        lay.addLayout(top)
        line = QHBoxLayout()
        line.setSpacing(px(6))
        self.btn_all = button("전체 선택", tip="Shift를 누른 채 클릭하면 그 사이의 창이 모두 선택돼요", on_click=lambda: self.select_all(True))
        self.btn_none = button("전체 해제", on_click=lambda: self.select_all(False))
        line.addWidget(self.btn_all)
        line.addWidget(self.btn_none)
        self.about = label("", "note")
        line.addWidget(self.about)
        line.addStretch(1)
        lay.addLayout(line)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.host = QWidget()
        self.grid = QGridLayout(self.host)
        self.grid.setContentsMargins(0, 0, 0, self.gap)
        self.grid.setSpacing(self.gap)
        self.grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.host)
        self.scroll.installEventFilter(self)
        lay.addWidget(self.scroll, 1)
        self.none = label("", "note", wrap=True)
        self.none.setAlignment(Qt.AlignCenter)
        self.none.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        lay.addWidget(self.none, 1)

        bot = QHBoxLayout()
        bot.setSpacing(px(8))
        self.cb_auto = QCheckBox("선택한 프로그램은 앞으로 항상 가리기")
        self.ok = button("가리기", "primary", on_click=self.confirm)
        self.ok.setDefault(True)
        self.ok.setEnabled(False)
        bot.addWidget(self.cb_auto)
        bot.addStretch(1)
        bot.addWidget(self.ok)
        bot.addWidget(button("취소", on_click=self.reject))
        lay.addLayout(bot)
        for w in (self.btn_all, self.btn_none, self.cb_auto):
            w.setVisible(one is None)
        self.about.setVisible(one is not None)

        self._fit_to_screen(parent)
        self.reload()
        self.search.setFocus()

    # ---- 크기: 화면의 사용 가능 영역에 맞춘다
    def rescaled(self):
        av = self.screen().availableGeometry()
        self.setMinimumSize(min(px(500), int(av.width() * 0.92)), min(px(380), int(av.height() * 0.88)))
        self.card_min, self.gap = px(214), px(10)
        self._reflow()

    def _fit_to_screen(self, parent):
        c = parent.frameGeometry().center() if parent is not None and parent.isVisible() \
            else QCursor.pos()
        scr = QGuiApplication.screenAt(c) or QGuiApplication.primaryScreen()
        av = scr.availableGeometry()
        maxw, maxh = int(av.width() * 0.92), int(av.height() * 0.88)
        w = min(maxw, max(px(740), min(int(av.width() * 0.6), px(1180))))
        h = min(maxh, max(px(540), min(int(av.height() * 0.72), px(860))))
        self.setMinimumSize(min(px(500), maxw), min(px(380), maxh))
        self.resize(w, h)
        self.move(av.center().x() - w // 2, av.center().y() - h // 2)

    def eventFilter(self, obj, ev):
        if obj is self.scroll and ev.type() == QEvent.Resize:
            self._reflow()
        return super().eventFilter(obj, ev)

    # ---- 목록
    def reload(self):
        keep = {h for h, c in self.cards.items() if c.selected}
        for c in self.cards.values():
            c.hide()
            c.deleteLater()
        self.cards = {}
        self.core.highlight(None)
        covered = {s[0]: s[2] for s in self.core.snapshot()}
        try:
            wins = eng.list_windows()
        except Exception:
            wins = []
        dpr = self.devicePixelRatioF()
        mw = int(px(400) * dpr)
        for hwnd, name in wins:
            if self.one and hwnd == self.one["id"]:
                continue
            try:
                title = self.core.engine.title_of(hwnd).strip() or "(제목 없음)"
            except Exception:
                title = eng.strip_exe_suffix(name)
            path, exe = self.core.exe_of(hwnd, True)
            card = PickCard(self.core, hwnd, name, title,
                            app_name(exe) or "알 수 없는 프로그램", path, exe, hwnd in covered, covered.get(hwnd, False))
            card.set_selected(hwnd in keep)
            card.clicked.connect(lambda shift, c=card: self._click(c, shift))
            card.activated.connect(lambda c=card: self._double(c))
            self.cards[hwnd] = card
            if hwnd in self._thumbs:
                card.set_image(self._thumbs[hwnd])
            else:
                self._request_thumb(hwnd, mw, int(mw * 0.7))
        self._reflow()

    def _request_thumb(self, hwnd, mw, mh):
        def job():
            if self._closed:
                return
            img = None
            try:
                im = eng.window_thumbnail(hwnd, mw, mh)
                img = pil_to_qimage(im) if im is not None else None
            except Exception:
                img = None
            try:
                self._thumb.emit(hwnd, img)
            except RuntimeError:        # 그 사이 창이 닫힘
                pass
        try:
            self._pool.submit(job)
        except RuntimeError:
            pass

    def _on_thumb(self, hwnd, img):
        self._thumbs[hwnd] = img
        c = self.cards.get(hwnd)
        if c is not None:
            c.set_image(img)

    def _matches(self, c):
        q = self.search.text().strip().lower()
        return not q or q in c.title.lower() or q in c.app.lower()

    def _shown(self):
        return [c for c in self.cards.values() if self._matches(c)]

    def _reflow(self, *_):
        vis = self._shown()
        for c in self.cards.values():
            if c not in vis:
                c.hide()
        while self.grid.count():
            self.grid.takeAt(0)
        avail = self.scroll.width() - px(16)                # 스크롤 막대 자리
        n = max(1, (avail + self.gap) // (self.card_min + self.gap))
        cw = max(self.card_min // 2, (avail - (n - 1) * self.gap) // n)
        for i, c in enumerate(vis):
            c.set_width(cw)
            self.grid.addWidget(c, i // n, i % n)
            c.show()
        self.grid.setRowStretch(len(vis) // n + 1, 1)
        has = bool(vis)
        self.scroll.setVisible(has)
        self.none.setVisible(not has)
        if not has:
            self.none.setText("열려 있는 창이 없어요." if not self.cards else "검색 결과가 없어요.")
        self._sel_changed()

    # ---- 선택
    def _click(self, card, shift):
        """Shift 를 누른 채면 지난번에 누른 창부터 여기까지 그 창과 같은 상태로(이미 가리는 중인 것은 건너뛴다)."""
        if self.one:
            return self._only(card, not card.selected)
        cards, first = self._shown(), self.cards.get(self._last)
        if shift and first in cards and first is not card:
            i, j = sorted((cards.index(first), cards.index(card)))
            for c in cards[i:j + 1]:
                if c is card or not c.on:
                    c.set_selected(first.selected)
        else:
            card.set_selected(not card.selected)
            self._last = card.hwnd
        self._sel_changed()

    def _only(self, card, on=True):
        for c in self.cards.values():
            if c.selected != (on and c is card):
                c.set_selected(on and c is card)
        self._sel_changed()

    def _double(self, card):
        if self.one:
            self._only(card)
        QTimer.singleShot(0, self.confirm)

    def select_all(self, on):
        """보이는 창을 모두 선택하거나, 선택한 것을 모두 푼다(검색에 걸러져 안 보이는 것까지)."""
        for c in self._shown() if on else self.cards.values():
            if not (on and c.on):
                c.set_selected(on)
        self._sel_changed()

    def keyPressEvent(self, ev):
        if ev.matches(QKeySequence.SelectAll) and not self.one:
            self.select_all(True)
        else:
            super().keyPressEvent(ev)

    def _sel_changed(self):
        n = sum(1 for c in self.cards.values() if c.selected)
        self.btn_all.setEnabled(any(not (c.selected or c.on) for c in self._shown()))
        self.btn_none.setEnabled(n > 0)
        self.ok.setEnabled(n > 0)
        if self.one:
            self.ok.setText("선택")
            self.about.setText("이미 목록에 있는 창이에요. 선택하면 그 항목은 이 항목으로 합쳐져요." if any(c.selected and c.covered for c in self.cards.values())
                               else "이름과 설정은 그대로 두고 가릴 창만 바꿔요.")
            return
        self.ok.setText("%d개 가리기" % n if n else "가리기")

    def confirm(self):
        items = [(c.hwnd, c.label, c.covered, c.exe) for c in self.cards.values() if c.selected]
        if not items:
            return
        if self.one:
            self.then(*items[0][:2])
            return self.accept()
        self.core.add_windows(items, self.cb_auto.isChecked())
        self.accept()

    def _pick_on_screen(self):
        self.reject()                   # 먼저 닫는다: 고르는 동안 우리 창을 모두 숨겼다 다시 보인다
        self.pick_screen.emit()

    def done(self, r):
        self._closed = True
        self.core.highlight(None)
        self._pool.shutdown(wait=False, cancel_futures=True)
        super().done(r)


def confirm_monitor_cover(parent, core, question="모니터 전체를 가릴까요?", yes="가리기", boss=None, has_button=True):
    """모니터 전체 가리기 안내. 이미 본 적이 있으면(다시 묻지 않기) 바로 True.
    boss = 보스 키라면 그 단축키(없으면 ""), has_button = [가림 풀기]가 나오는가."""
    if core.cfg.get("monitor_cover_warned"):
        return True
    hk = core.hotkey_value() if boss is None else boss
    how = "풀 때는 마우스를 화면 오른쪽 아래로 옮겨 [가림 풀기]를 누르세요." + (" 단축키(%s)로도 풀 수 있어요." % hk if hk else "") \
        if has_button or not hk else "풀 때는 단축키(%s)를 한 번 더 누르세요." % hk
    ok, never = ask(parent, "모니터 전체 가리기" if boss is None else "보스 키", question,
                    "작업 표시줄과 이 창까지 모두 가려져요.\n" + how, yes, "다시 묻지 않기", QMessageBox.Warning)
    if ok and never:
        core.set_value("monitor_cover_warned", True)
    return ok


FULL_SCREEN = "화면을 공유할 때는 ‘전체 화면’을 고르세요. 창이나 탭 하나만 공유하면 가려지지 않아요."
# 가릴 화면: (값, 이름, 설명 = 누구에게 안 보이는가)
SCOPES = (
    ("both", "모두", "옆에 있는 사람에게도, 화면 공유나 녹화를 보는 사람에게도 안 보여요.\n" + FULL_SCREEN),
    ("mine", "내 화면만", "옆에 있는 사람에게만 안 보이게 할 때 골라요.\n화면 공유, 녹화, 캡처에는 내용이 그대로 나와요."),
    ("share", "공유 화면만", "나는 평소처럼 보면서 쓰고, 화면 공유나 녹화를 보는 사람에게만 가려요. 회의나 방송을 할 때 골라요.\n" + FULL_SCREEN),
)
SCOPE_NAMES = {"both": "내 화면·공유 화면 모두", "mine": "내 화면만", "share": "공유 화면만"}


def confirm_capture_only(parent, core):
    """'공유 화면만'을 고르기 전 안내. 내 화면에서는 가려지지 않는다."""
    return ask(
        parent, "공유 화면만 가리기", "공유 화면만 가릴까요?",
        "· 내 모니터에는 원래 내용이 그대로 보여요.\n"
        "· 원격으로 접속해서 보는 화면은 가려져요.%s"
        % (" (지금 원격으로 접속 중이에요)" if core.remote_now() else ""),
        "공유 화면만 가리기", icon=QMessageBox.Warning, careful=True)[0]


# ------------------------------------------------------------------ 화면에서 고르는 동안 커서 옆 안내
class PickHint(QLabel):
    def __init__(self):
        super().__init__()
        self.setObjectName("pickhint")
        self.setWindowFlags(Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def follow(self, extra, base=None):
        text = (base or HINT_PICK) + ("\n" + extra if extra else "")
        self.setText(text)
        self.adjustSize()
        pos = QCursor.pos()
        scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        av = scr.availableGeometry()
        x, y = pos.x() + 20, pos.y() + 24
        if x + self.width() > av.right():
            x = pos.x() - self.width() - 12
        if y + self.height() > av.bottom():
            y = pos.y() - self.height() - 12
        self.move(x, y)
        if not self.isVisible():
            self.show()


# ------------------------------------------------------------------ 맨 위 상태 칸
class Hero(QFrame):
    """가리는 중이면 파란 바탕, 아니면 흰 바탕. 큰 스위치로 모두 켜고 끈다."""

    def __init__(self, on_toggle, on_scope):
        super().__init__()
        self.setObjectName("hero")
        self._on = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(76), px(14), px(18), px(14))
        lay.setSpacing(px(12))
        left = QVBoxLayout()
        left.setSpacing(px(1))
        line = QHBoxLayout()
        line.setSpacing(px(8))
        line.addSpacing(0)
        line.addStrut(px(28))
        self.title = label("", "herotitle")
        self.badge = label("방송·회의 중", "badge")
        line.addWidget(self.title)
        line.addWidget(self.badge)
        line.addStretch(1)
        self.scope = button("", "herosub", tip="가릴 화면 바꾸기", on_click=on_scope)
        self.scope.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        left.addLayout(line)
        left.addWidget(self.scope)
        lay.addLayout(left, 1)
        self.key = label("", "keycap")
        self.key.setToolTip("가리기 켜기/끄기 단축키")
        lay.addWidget(self.key)
        self.switch = Switch(name="가리기 켜기/끄기", inverse=True)
        self.switch.clicked.connect(lambda _=False: on_toggle())
        lay.addWidget(self.switch)
        self.setMinimumHeight(px(78))

    def set_state(self, n, hid, on, has, scope, hotkey, sharing):
        """n, hid = 가리는 것과 숨기는 것의 수. 닫힌 창뿐이면 켜져 있어도 0이다."""
        on = on and has
        set_checked(self.switch, on)
        self.switch.setEnabled(has)
        self.title.setText(disguise.counted(n, hid) or ("켜짐" if on else "꺼짐"))
        if self.title.property("two") != bool(n and hid):       # 둘 다 적으면 작은 글씨로
            self.title.setProperty("two", bool(n and hid))
            repolish(self.title)
        self.scope.setText(SCOPE_NAMES[scope] + "  ›")
        self.key.setText(hotkey if has else "")
        self.badge.setVisible(sharing)
        self.fit_width(self.width())
        if on != self._on:
            self._on = on
            self.setProperty("on", on)
            repolish(self, deep=True)
            self.update()

    def minimumSizeHint(self):
        """단축키 표시는 자리가 없으면 빠지므로 셈하지 않는다."""
        s = super().minimumSizeHint()
        return s if self.key.isHidden() else s - QSize(self.key.sizeHint().width() + self.layout().spacing(), 0)

    def fit_width(self, width):
        """단축키 표시는 자리가 남을 때만."""
        m, gap = self.layout().contentsMargins(), self.layout().spacing()
        need = m.left() + self.title.sizeHint().width() + gap + self.key.sizeHint().width() + gap \
            + self.switch.sizeHint().width() + m.right()
        if not self.badge.isHidden():
            need += px(8) + self.badge.sizeHint().width()
        self.key.setVisible(bool(self.key.text()) and need <= width)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fit_width(self.width())

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self._on:
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0, theme.c("hero1"))
            g.setColorAt(1, theme.c("hero2"))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
        else:
            p.setPen(theme.c("line"))
            p.setBrush(theme.c("surface"))
        p.drawRoundedRect(r, px(13), px(13))
        d, n = px(44), px(26)
        c = QRectF(px(18), (self.height() - d) / 2, d, d)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 44) if self._on else theme.c("hover"))
        p.drawEllipse(c)
        theme.paint_icon(p, "hidden" if self._on else "eye",
                         QRectF(c.center().x() - n / 2, c.center().y() - n / 2, n, n),
                         theme.c("on_accent" if self._on else "muted"))


class EmptyArea(QAbstractButton):
    """목록이 비었을 때의 빈자리. 아무 데나 누르면 된다."""

    def __init__(self, text):
        super().__init__()
        self.setText(text)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAttribute(Qt.WA_Hover)

    def sizeHint(self):
        return QSize(px(300), px(180))

    def minimumSizeHint(self):
        return QSize(px(200), px(76))

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hot = self.underMouse() or self.hasFocus()
        pen = QPen(theme.c("accent" if hot else "edge_hover"), 1.2, Qt.CustomDashLine)
        pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(theme.c("soft" if self.isDown() else "surface"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), px(12), px(12))
        d, gap, line = px(46), px(12), px(22)
        big = self.height() >= d + gap + line + px(24)
        y = (self.height() - (d + gap + line if big else line)) / 2
        if big:
            r = QRectF((self.width() - d) / 2, y, d, d)
            n = px(20)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.c("soft"))
            p.drawEllipse(r)
            theme.paint_icon(p, "add", QRectF(r.center().x() - n / 2, r.center().y() - n / 2, n, n),
                             theme.c("accent_text"))
            y += d + gap
        f = self.font()
        f.setPixelSize(px(15))
        f.setBold(True)
        p.setFont(f)
        p.setPen(theme.c("text"))
        p.drawText(QRectF(0, y, self.width(), line), Qt.AlignCenter, self.text())


# ------------------------------------------------------------------ 목록의 한 줄
def icon_tile(name, size, dpr):
    """옅은 파란 네모 안의 아이콘(가림판·모니터용)."""
    n = max(1, int(round(size * dpr)))
    pm = QPixmap(n, n)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(theme.c("soft"))
    p.drawRoundedRect(QRectF(0, 0, n, n), n * 0.24, n * 0.24)
    k = n * 0.56
    theme.paint_icon(p, name, QRectF((n - k) / 2, (n - k) / 2, k, k), theme.c("accent_text"))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def _pill(text, tip):
    b = button(text, "pill", tip=tip)
    b.setCheckable(True)
    return b


class LinkTag(QLabel):
    """누르면 on_click 을 부르는 표시. 옆에 같은 일을 하는 단추가 있어 키보드로는 가지 않는다."""

    def __init__(self, on_click):
        super().__init__()
        self.setObjectName("tag")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.setAttribute(Qt.WA_Hover)
        self.setCursor(Qt.PointingHandCursor)
        self._go = on_click

    def mousePressEvent(self, ev):
        ev.accept()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton and self.rect().contains(ev.position().toPoint()):
            self._go()


class NameLine(QWidget):
    """이름과 그 옆의 표시 둘(자동, 개별 설정). 좁으면 이름을 줄이고, 그래도 모자라면 개별 설정 표시를 짧은 말로 바꾼다.
    자리를 직접 정한다: 배치에 맡기면 글이 바뀔 때마다 너비를 다시 셈해서 끝없이 되풀이될 수 있다."""
    LEAST = 70          # 이름을 이보다 줄이기 전에 표시를 줄인다

    def __init__(self, name, auto, own):
        super().__init__()
        self.name, self.auto, self.own, self.words = name, auto, own, ("",)      # words = 긴 말부터
        for w in (name, auto, own):
            w.setParent(self)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def refresh(self):
        """이름이나 표시가 바뀐 뒤에."""
        self.updateGeometry()
        self._place()

    def _own_width(self, word):
        return self.own.sizeHint().width() + self.own.fontMetrics().horizontalAdvance(word) \
            - self.own.fontMetrics().horizontalAdvance(self.own.text())

    def _tags(self, word):
        """표시들이 앞의 틈까지 차지하는 너비."""
        return (0 if self.auto.isHidden() else px(6) + self.auto.sizeHint().width()) \
            + (0 if self.own.isHidden() else px(6) + self._own_width(word))

    def _height(self):
        return max(w.sizeHint().height() for w in (self.name, self.auto, self.own) if w is self.name or not w.isHidden())

    def sizeHint(self):
        return QSize(self.name.sizeHint().width() + self._tags(self.words[0]), self._height())

    def minimumSizeHint(self):
        return QSize(self.name.minimumSizeHint().width() + self._tags(self.words[-1]), self._height())

    def _place(self):
        full = self.name.sizeHint().width()
        word = next((w for w in self.words if min(full, px(self.LEAST)) + self._tags(w) <= self.width()), self.words[-1])
        x, h = max(0, min(full, self.width() - self._tags(word))), self.height()
        self.name.setGeometry(0, 0, x, h)
        for w, width in ((self.auto, self.auto.sizeHint().width()), (self.own, self._own_width(word))):
            if not w.isHidden():
                x, tall = x + px(6), w.sizeHint().height()
                w.setGeometry(x, (h - tall) // 2, width, tall)
                x += width
        self.own.setText(word)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._place()


class TargetRow(QFrame):
    """창 하나 또는 가림판·영역·모니터 하나."""

    def __init__(self, core, t, owner):
        super().__init__()
        self.setObjectName("row")
        self.setMinimumHeight(px(56))           # 안내 글이 있고 없고에 따라 줄 높이가 들쭉날쭉하지 않게
        self.core, self.tid, self.owner = core, t["id"], owner
        self.is_window = t["kind"] == "window"
        self.closed = bool(t.get("closed"))     # 닫혀서 목록에만 남은 창
        self.path = t["trace"]["path"] if self.closed else ""
        self.special = t.get("special")
        self.hovered = False
        self.exe = ""
        name = t["label"] or ""
        self.monitor = bool(t.get("full_monitor")) and not self.special
        full = name
        if self.is_window:
            name = eng.strip_exe_suffix(name)
        elif self.special == "notify":
            name = full = "Windows 알림 자리"
        elif self.special == "panic":
            m = re.search(r"(\d+)\s*$", name)
            name = full = "보스 키" + (" · 모니터 " + m.group(1) if m else "")
        elif self.monitor and re.fullmatch(r"모니터 \d+", name):
            name = full = name + " 전체"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(12), px(8), px(12), px(8))
        lay.setSpacing(px(11))
        self.ic = QLabel()
        self.ic.setFixedSize(px(30), px(30))
        self._draw_icon()
        lay.addWidget(self.ic)
        mid = QVBoxLayout()
        mid.setSpacing(px(4))
        lay.addLayout(mid, 1)
        self.name = ElidedLabel(name, "name", grow=False)
        self.name.setToolTip(plain_tip(full))
        self.tag_auto = label("자동", "tag")
        self.tag_auto.setProperty("kind", "on")
        self.tag_own = LinkTag(lambda: owner.open_style(self.tid))
        self.tag_own.setProperty("kind", "own")
        self.tag_own.setToolTip("메인 화면에서 가림 효과를 바꿔도 이 항목은 바뀌지 않아요. 누르면 설정이 열려요")
        self.line = NameLine(self.name, self.tag_auto, self.tag_own)
        mid.addWidget(self.line)

        self.btn_lock = self.btn_adjust = self.btn_use = self.hint = None
        self.region = not (self.special or self.monitor or self.is_window)
        if not self.special and not self.monitor and not self.closed:
            pills = self.pills = QWidget()
            flow = FlowLayout(pills, 6, 4)                  # 좁으면 두 줄로
            flow.setContentsMargins(0, 0, 0, 0)
            self.btn_lock = _pill("가려도 클릭 가능", CLICK_NOTE)
            self.btn_lock.clicked.connect(lambda v: core.set_lock(self.tid, v))
            flow.addWidget(self.btn_lock)
            if self.is_window:
                self.btn_use = _pill("사용 중에는 보기", "창을 쓰는 동안 보이고, 다른 창으로 옮겨 가면 다시 가려요")
                self.btn_use.clicked.connect(lambda v: core.set_in_use(self.tid, v))
                flow.addWidget(self.btn_use)
            else:
                self.btn_adjust = _pill("위치·크기 조절", "켜 둔 동안 영역을 끌어서 옮기고 크기를 바꿀 수 있어요")
                self.btn_adjust.clicked.connect(lambda v: core.set_adjust(self.tid, v))
                flow.addWidget(self.btn_adjust)
            mid.addWidget(pills)
        if self.region or self.special or self.monitor or self.closed:
            self.hint = ElidedLabel("", "note")
            mid.addWidget(self.hint)
        self.warn = self.btn_admin = None
        if self.is_window:
            self.warn = label("", "warn", wrap=True)
            self.warn.hide()
            mid.addWidget(self.warn)
            self.btn_admin = button("관리자 권한으로 다시 시작", on_click=owner.relaunch_admin)
            self.btn_admin.hide()
            mid.addWidget(self.btn_admin, 0, Qt.AlignLeft)

        btns = QHBoxLayout()
        btns.setSpacing(0)
        self.btn_style = button("설정", "flat", on_click=lambda: owner.open_style(self.tid))
        self.btn_remove = button("빼기" if self.is_window else "삭제", "flat",
                                 tip="" if not self.is_window else "목록에서 빼요. " + (CLOSED_OUT[:-1] if self.closed else "창은 닫히지 않아요"),
                                 on_click=lambda: core.request_remove(self.tid, self.window()))
        self.btn_aim = None
        if self.closed:
            self.btn_aim = button("다시 지정", "flat", tip="이름과 설정은 그대로 두고 가릴 창만 다시 골라요", on_click=lambda: owner.pick_for(self.tid))
            btns.addWidget(self.btn_aim)
        btns.addWidget(self.btn_style)
        btns.addWidget(self.btn_remove)
        lay.addLayout(btns)
        self.cb = Switch(small=True, name="%s 가리기" % name)
        self.cb.toggled.connect(lambda v: core.enable(self.tid, v))
        lay.addWidget(self.cb)
        self.btn_eye = None
        if self.is_window and not self.closed and not self.special:
            self.btn_eye = icon_button("eye", "", lambda: core.set_gone(self.tid, not self._gone))
            btns.insertWidget(0, self.btn_eye)
        self._gone = self._eye = None   # 숨어 있는가, 눈 단추가 보여 주는 것(〃, 보스 키 때문인가)
        self.btn_style.setVisible(self.special != "panic")      # 보스 키는 단축키로만 다룬다
        self.btn_remove.setVisible(not self.special)
        self.cb.setVisible(not self.special)
        self.update_state(t)

    def _draw_icon(self):
        dpr = self.devicePixelRatioF()
        if self.is_window:
            path, self.exe = (self.path, "") if self.closed else self.core.exe_of(self.tid)
            pm = icon_pixmap(self.core.icon_for(path), px(30), dpr)
            self.ic.setPixmap(faint(pm) if self.closed else pm)
        else:
            self.ic.setPixmap(icon_tile("bell" if self.special == "notify" else "monitor"
                                        if self.special or self.monitor else "crop", px(30), dpr))
        self._drawn = dpr

    rescaled = recolored = _draw_icon

    def update_state(self, t):
        if self._drawn != self.devicePixelRatioF():
            self._draw_icon()
        if self.warn is not None:
            admin = bool(t.get("admin"))
            if not t.get("hide_ok", True):
                text = HIDE_WARN_ADMIN if admin else HIDE_WARN
            elif not t["capture_ok"]:
                text = CAPTURE_WARN_ADMIN if admin else CAPTURE_WARN
            elif not t.get("spot_ok", True):
                text = SPOT_WARN_ADMIN if admin else SPOT_WARN
            elif admin and not t.get("bar_ok", True):
                text = BAR_WARN_ADMIN
            else:
                text = ""
            if text != self.warn.text():
                self.warn.setText(text)
            self.warn.setVisible(bool(text))
            self.btn_admin.setVisible(bool(text and admin))
        set_checked(self.cb, t["enabled"])
        now = self.core.gone(t), self.core.boss_hid(t)
        if self.btn_eye is not None and self._eye != now:
            self._eye, self._gone = now, now[0]
            theme.set_icon(self.btn_eye, "hidden" if now[0] else "eye", "accent_text" if now[0] else "muted")
            self.btn_eye.setEnabled(not now[1])
            self.btn_eye.setToolTip("보스 키로 숨겨 두었어요" if now[1] else "창 다시 보기" if now[0] else "창 숨기기")
            self.btn_eye.setAccessibleName(self.btn_eye.toolTip())
        why = self.core.auto_why(self.tid, self.exe) if self.is_window and not self.closed else ""
        self.tag_auto.setVisible(bool(why))
        self.tag_auto.setToolTip(why)
        own = t.get("style") if not self.special else None
        self.tag_own.setVisible(bool(own))
        if own:
            mode = MODE_NAMES[own.get("cover_mode") or self.core.cfg["cover_mode"]]
            self.line.words = ("개별 설정 적용 중 · " + mode, "개별 설정 적용 중", "개별 설정")
        self.line.refresh()
        off = not t["enabled"] and not t.get("hid")
        if bool(self.name.property("off")) != (off or self.closed):
            self.name.setProperty("off", off or self.closed)
            repolish(self.name)
        if self.btn_lock is not None:
            set_checked(self.btn_lock, self.core.click_through(t))
        if self.btn_adjust is not None:
            set_checked(self.btn_adjust, t.get("adjust"))
        if self.btn_use is not None:
            set_checked(self.btn_use, self.core.in_use(t))
            for b in (self.btn_lock, self.btn_use):         # '공유 화면만'이거나 숨긴 창이면 고를 것이 없다
                b.setVisible(self.core.scope() != "share" and not self.core.hidden(t))
            self.pills.setVisible(not self.btn_use.isHidden())
        if self.hint is not None:
            text = (("닫힌 창" if off else "닫힌 창 · 다시 열면 가려요") if self.closed else
                    "한 번 더 누르면 풀려요" if self.special == "panic" else
                    "설정의 자동 가리기에서 끌 수 있어요" if self.special else "" if off else
                    ("이 영역이 있던 모니터가 지금은 연결되어 있지 않아요" if t.get("away") else
                     "영역은 숨길 수 없어서 흐림으로 가려요" if self.core._hides(t) else "") if self.region else
                    "지금은 연결되어 있지 않아요" if t.get("away") else
                    "모니터 전체는 숨길 수 없어서 흐림으로 가려요" if self.core._hides(t) else
                    "화면 오른쪽 아래의 [가림 풀기]로도 풀 수 있어요")
            self.hint.setFullText(text)
            self.hint.setVisible(bool(text))

    def mouseDoubleClickEvent(self, ev):
        if self.special != "panic":
            self.owner.open_style(self.tid)

    def enterEvent(self, ev):
        if self.is_window and not self.closed:
            self.hovered = True
            self.core.highlight(self.tid)
        super().enterEvent(ev)

    def leaveEvent(self, ev):
        if self.hovered:
            self.hovered = False
            self.core.highlight(None)
        super().leaveEvent(ev)


# ------------------------------------------------------------------ 메인 창
class MainWindow(QWidget, OnScreen):
    """상태(켜기/끄기) · 가릴 대상 목록 · 가림 효과. 그 밖의 설정은 설정 창(settings_window)에 있다."""

    def __init__(self, core, tray_ref=None):
        super().__init__()
        self.core = core
        self.cfg = core.cfg
        self.tray = tray_ref
        self._sig = None
        self._compact = False
        self._rows = {}
        self._update_dlg = self._picker = self._preview = self._lab = None
        self._settings = self._effect_dlg = self._preset_dlg = self._wizard = None
        self._style_dlgs = {}
        self._gone_ours = []            # 보스 키로 창을 숨기는 동안 숨겨 둔 우리 창들
        self._hidden = []               # 화면에서 고르는 동안 숨겨 둔 우리 창들
        self._front = self              # 마지막으로 쓴 우리 창(알림을 띄울 곳)
        self.setWindowTitle(APP_NAME)
        self.scaler = Scaler(core, self)
        root = self._root = QVBoxLayout(self)
        root.setContentsMargins(px(16), px(14), px(16), px(12))
        root.setSpacing(px(12))

        self.tabs = lists.ListTabs(core)
        self.tabs.adding.connect(lambda: lists.ListDialog.add(core, self))
        self.tabs.editing.connect(lambda n: lists.ListDialog.edit(core, n, self))
        self.tabs.copying.connect(core.copy_list)
        self.tabs.deleting.connect(self.delete_list)
        core.lists_changed.connect(self.tabs.refresh)
        self.btn_bell = icon_button("bell_off", "", lambda: self._set_notices(not self.cfg["notices"]))
        self._bell = None
        top = QHBoxLayout()
        top.setSpacing(px(4))
        top.addWidget(self.tabs, 1)
        top.addWidget(self.btn_bell, 0, Qt.AlignVCenter)
        root.addLayout(top)
        self.hero = Hero(core.toggle_all, lambda: self.show_settings("general", "scope"))
        root.addWidget(self.hero)
        self.lock_box = QFrame()
        self.lock_box.setObjectName("notice")
        ll = QHBoxLayout(self.lock_box)
        ll.setContentsMargins(px(14), px(8), px(8), px(8))
        ll.setSpacing(px(6))
        ll.addWidget(QLabel("화면이 잠겼던 적이 있어서 가려 두었어요"), 1)
        ll.addWidget(button("가림 풀기", on_click=lambda: core.engine.post("release_lock")))
        self.lock_box.hide()
        root.addWidget(self.lock_box)
        self.vanish_box = QFrame()
        self.vanish_box.setObjectName("notice")
        vl = QHBoxLayout(self.vanish_box)
        vl.setContentsMargins(px(14), px(8), px(8), px(8))
        vl.setSpacing(px(6))
        vl.addWidget(QLabel("보스 키로 창을 숨겨 두었어요"), 1)
        vl.addWidget(button("다시 보기", on_click=lambda: core.engine.post("vanish")))
        self.vanish_box.hide()
        root.addWidget(self.vanish_box)
        self._build_toolbar(root)
        self._build_list(root)
        self._build_effect(root)
        self._build_footer(root)

        self.toast = ToastBar(self, core.undo, self._toast_area)
        core.confirm_parent = self
        core.removed.connect(self._on_removed)
        core.toast.connect(self._on_toast)
        core.undo_changed.connect(self._refresh_undo)
        QShortcut(QKeySequence.Undo, self, activated=core.undo)
        core.changed.connect(self.refresh)
        core.picking.connect(self._on_picking)
        core.pick_label.connect(self._on_pick_label)
        core.popup_update.connect(self._popup_update)
        core.region_active.connect(self._on_region)
        core.vanished.connect(self._on_vanish)

        self._tip = PickHint()
        self._region_tip = PickHint()
        self._region_tip_t = QTimer(self, interval=30)
        self._region_tip_t.timeout.connect(lambda: self._region_tip.follow("", HINT_REGION))

        self._refresh_undo()
        self.refresh()
        self._set_least(screen_at_cursor())
        self.fit_to(px(560), px(680))

    def _toast_area(self):
        """알림을 띄울 자리: 목록의 아래쪽. 효과와 단추들을 가리지 않는다."""
        w = self.empty if self.empty.isVisibleTo(self) else self.scroll
        return QRect(w.mapTo(self, QPoint(0, 0)), w.size())

    def _set_least(self, screen):
        av = screen.availableGeometry()
        self.setMinimumSize(min(px(490), int(av.width() * 0.9)), min(px(470), int(av.height() * 0.85)))

    def rescaled(self):
        self._set_least(self.screen())
        self.fit_width(self.width())
        self._fit_height()
        if self.toast.isVisible():
            self.toast.place()

    # ---- 만들기
    def _build_toolbar(self, root):
        self.more_menu = QMenu(self)
        self.more_menu.setToolTipsVisible(True)
        self.more_menu.aboutToShow.connect(self._fill_more_menu)
        self.bar = QWidget()
        lay = QHBoxLayout(self.bar)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(px(8))
        self.btn_add = button("창 추가", "primary", "add", on_click=self.open_picker, icon_color="on_accent")
        self.btn_more = QToolButton()
        self.btn_more.setObjectName("sec")
        self.btn_more.setText("영역 추가")
        self.btn_more.setCursor(Qt.PointingHandCursor)
        self.btn_more.setPopupMode(QToolButton.InstantPopup)
        self.btn_more.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        theme.set_icon(self.btn_more, "add", gap=5)
        self.btn_more.setMenu(self.more_menu)
        self.btn_preview = button(self.PREVIEW, tip=self.PREVIEW_TIP, on_click=self.open_preview)
        theme.set_icon(self.btn_preview, "preview", size=20, gap=6)
        self.btn_preview.setAccessibleName(self.PREVIEW)
        self.btn_preview.tip = self.PREVIEW_TIP
        self.btn_undo = icon_button("undo", "되돌리기", self.core.undo)
        lay.addWidget(self.btn_add)
        lay.addWidget(self.btn_more)
        lay.addStretch(1)
        lay.addWidget(self.btn_preview)
        lay.addWidget(self.btn_undo)
        root.addWidget(self.bar)

    PREVIEW = "공유 화면 미리보기"
    PREVIEW_TIP = "화면 공유나 녹화에 어떻게 보이는지 확인해요."

    def _build_list(self, root):
        self.empty = EmptyArea("클릭해서 가릴 창을 추가하세요")
        self.empty.clicked.connect(lambda _=False: self.open_picker())
        root.addWidget(self.empty, 1)
        self.rows_host = QWidget()
        self.rows = QVBoxLayout(self.rows_host)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(px(7))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(self.rows_host)
        self.scroll.setMinimumHeight(px(76))
        root.addWidget(self.scroll, 1)

    def _build_effect(self, root):
        card = QFrame()
        card.setObjectName("box")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(1, 1, 1, 1)
        inner = QWidget()
        self.effect_box = FitScroll(inner, 84)
        cl.addWidget(self.effect_box)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(px(15), px(9), px(15), px(11))
        lay.setSpacing(px(8))
        head = QHBoxLayout()
        head.addWidget(label("가림 효과", "h2"))
        head.addStretch(1)
        self.preset_menu = QMenu(self)
        self.preset_menu.aboutToShow.connect(self._fill_preset_menu)
        self.btn_preset = button("효과 프리셋 ▾", "link", tip="효과와 설정을 저장해 두고 한 번에 바꿔요")
        self.btn_preset.setMenu(self.preset_menu)
        head.addWidget(self.btn_preset)
        head.addSpacing(px(14))
        head.addWidget(button("효과 설정", "link", on_click=self.open_effect))
        lay.addLayout(head)
        self.effect = EffectBar()
        self.effect.edited.connect(self.core.set_value)
        self.effect.recent.removed.connect(self.core.forget_image)
        lay.addWidget(self.effect)
        self.own_note = ElidedLabel("", "warn")
        lay.addWidget(self.own_note)
        self.peek_pills = {}
        for key, text, tip in (("reveal_when_active", "사용 중", "창을 쓰는 동안 보여요"),
                               ("reveal_typing", "입력 중", "글자를 입력하는 동안 보여요"),
                               ("spot_mouse", "마우스 주변", "마우스 주변만 보여요")):
            b = self.peek_pills[key] = _pill(text, tip)
            b.clicked.connect(lambda v, k=key: self.core.set_option(k, v))
        self.peek = form_line("잠깐 보기", 0, *self.peek_pills.values(), stretch=True)
        self.peek.layout().addWidget(button("보기 설정", "link", on_click=lambda: self.show_settings("peek")))
        lay.addWidget(self.peek)
        root.addWidget(card)

    def _build_footer(self, root):
        self.foot = QWidget()               # 창 전체가 스크롤될 때도 늘 보인다(scale.Scroller)
        bot = QHBoxLayout(self.foot)
        bot.setContentsMargins(0, 0, 0, 0)
        bot.setSpacing(px(8))
        self.btn_settings = button("설정", icon="settings", on_click=self.show_settings)
        self.btn_upd = button("업데이트", "upd", tip="새 버전이 있어요", on_click=lambda: self.open_update(None))
        self.btn_quit = button("종료", icon="power", on_click=lambda: self.core.ask_quit(self),
                               tip="창만 닫으면 작업 표시줄 오른쪽 트레이(시계 옆)에서 계속 실행돼요")
        bot.addWidget(self.btn_settings)
        self.btn_boss = button("보스 키", icon="work", tip=BOSS_HELP, on_click=lambda: self.show_settings("boss"))
        bot.addWidget(self.btn_boss)
        self.help_boss = HelpDot(BOSS_HELP)
        bot.addWidget(self.help_boss)
        self.scale = ScaleBox(self.scaler)
        self.setFocusPolicy(Qt.ClickFocus)      # 빈 곳을 누르면 숫자 칸에서 나와, 친 비율이 적용된다
        bot.addStretch(1)
        bot.addWidget(self.btn_upd)
        bot.addWidget(self.scale)
        bot.addWidget(self.btn_quit)
        root.addWidget(self.foot)
        for b in (self.btn_boss, self.btn_quit, self.btn_settings):     # 글자를 접어도 이름이 남게
            b.setAccessibleName(b.text())
            b.tip = b.toolTip()

    # ---- 메뉴
    def _fill_more_menu(self):
        m = self.more_menu
        for old in m.findChildren(QMenu):       # clear() 는 하위 메뉴 객체를 지우지 않는다
            old.deleteLater()
        m.clear()
        m.addAction("마우스로 영역 지정").triggered.connect(lambda _=False: self.core.start_region())
        m.addAction("크기를 입력해서 추가…").triggered.connect(lambda _=False: self.add_sized())
        mons = self.core.monitors()
        if len(mons) > 1:
            sub = m.addMenu("모니터 전체")
            for no, r, prim in mons:
                sub.addAction("모니터 %d%s  (%d x %d)" % (no, " (주)" if prim else "", r[2], r[3])
                              ).triggered.connect(lambda _=False, n=no: self._add_monitor(n))
        elif mons:
            m.addAction("모니터 전체").triggered.connect(lambda _=False: self._add_monitor(mons[0][0]))

    def add_sized(self):
        """영역의 크기를 물어서 추가한다."""
        d = RegionDialog(self.core, self)
        if run(d):
            self.core.add_sized(*d.values())

    def _add_monitor(self, no):
        if confirm_monitor_cover(self, self.core):
            self.core.add_monitor(no)

    def _fill_preset_menu(self):
        m = self.preset_menu
        m.clear()
        fill_presets(m, self.core, self)
        m.addSeparator()
        m.addAction("지금 설정을 효과 프리셋으로 저장…").triggered.connect(lambda _=False: self.save_preset())
        m.addAction("효과 프리셋 관리…").triggered.connect(lambda _=False: self.open_presets())

    def delete_list(self, n):
        """목록 탭을 지운다(물어보고)."""
        core = self.core
        size, name = core.list_size(n), core.list_name(n)
        now = n == self.cfg["list_now"]
        info = "\n".join(x for x in ("이 목록에 있는 %d개도 함께 지워져요." % size if size else "", "지금 쓰는 목록이라 옆의 목록으로 바뀌어요." if now else "") if x)
        if ask(self, "목록 삭제", "‘%s’ 목록을 삭제할까요?" % name, info, "삭제", danger=True)[0]:
            core.delete_list(n)

    def save_preset(self, parent=None):
        """이름을 물어 지금 설정을 효과 프리셋으로 저장한다. 저장했으면 그 이름."""
        parent = parent or self
        name = ask_text(parent, "효과 프리셋 저장", "효과 프리셋 이름", yes="저장")
        if not name:
            return ""
        if name in self.cfg["presets"] and not ask(parent, "효과 프리셋 저장", "같은 이름의 효과 프리셋이 있어요. 덮어쓸까요?", "",
                                                   "덮어쓰기", careful=True)[0]:
            return ""
        over = name in self.cfg["presets"]
        changed = self.core.save_preset(name, False)
        (self.core.removed if over and changed else self.core.toast).emit("효과 프리셋 ‘%s’%s 저장했어요" % (name, josa(name, "을를")))
        return name

    # ---- 알림 막대 · 되돌리기
    def event(self, ev):
        if ev.type() == QEvent.WindowActivate:
            self._front = self
        return super().event(ev)

    def front_toast(self):
        """알림을 띄울 막대: 마지막으로 쓴 우리 창의 것. 보이는 창이 없으면 None."""
        for w in (self._front, self, self._settings):
            if w is not None and w.isVisible() and not w.isMinimized():
                return w.toast
        return None

    def _on_removed(self, text):
        bar = self.front_toast()
        if bar:
            bar.show_text(text, True, self.core.last_step())
        else:
            self.core.notify_undo.emit(text)

    def _on_toast(self, text):
        bar = self.front_toast()
        if bar:
            bar.show_text(text)
        else:
            self.core.notify.emit(text)

    def _set_notices(self, on):
        self.core.set_option("notices", on)
        self.core.toast.emit("창가리기 알림을 켰어요" if on else "창가리기 알림을 껐어요")

    def _refresh_bell(self):
        on = bool(self.cfg["notices"])
        if on != self._bell:
            self._bell = on
            theme.set_icon(self.btn_bell, "bell" if on else "bell_off", "muted")
            self.btn_bell.setToolTip("창가리기 알림 켜짐" if on else "창가리기 알림 꺼짐")
            self.btn_bell.setAccessibleName(self.btn_bell.toolTip())

    def _refresh_undo(self):
        on = self.core.can_undo()
        self.btn_undo.setEnabled(on)
        self.btn_undo.setToolTip(plain_tip("되돌리기: %s  (Ctrl+Z)" % self.core.undo_text()) if on else "되돌리기")
        self.toast.undo_changed(self.core.last_step())

    # ---- 그리기
    def refresh(self):
        core = self.core
        self._refresh_bell()
        targets = [t for t in core.targets() if t.get("special") != "lab"]   # 실험실 가림판은 목록에 안 보인다
        own = [t for t in targets if not t.get("special")]     # 켜기/끄기가 실제로 다루는 것만
        self.hero.set_state(*core.counts(), core.engine.any_on(), bool(own), core.scope(), core.hotkey_value(), core.sharing)
        self.hero.badge.setToolTip(core.sharing_name())
        self.vanish_box.setVisible(core.engine.vanished)
        self.lock_box.setVisible(getattr(core.engine, "_lock_hold", None) is not None)

        sig = tuple((t["id"], t["kind"], t["label"], t["special"], t["capture_ok"]) for t in targets)
        if sig != self._sig:
            self._sig = sig
            if any(r.hovered for r in self._rows.values()):
                core.highlight(None)
            while self.rows.count():
                it = self.rows.takeAt(0)
                if it.widget():
                    it.widget().deleteLater()
            self._rows = {}
            for t in targets:
                r = self._rows[t["id"]] = TargetRow(core, t, self)
                self.rows.addWidget(r)
            self.rows.addStretch(1)
        for t in targets:
            r = self._rows.get(t["id"])
            if r:
                r.update_state(t)
        self.empty.setVisible(not targets)
        self.scroll.setVisible(bool(targets))

        self.effect.set_values({k: self.cfg.get(k, "") for k in STYLE_KEYS})
        self.effect.set_recent(self.cfg["recent_images"])
        n = sum(bool(t.get("style")) for t in own)
        self.own_note.setFullText("‘개별 설정 적용 중’인 %d개는 여기서 바꿔도 바뀌지 않아요." % n if n else "")
        show_if(self.own_note, n)
        share, hides = core.scope() == "share", self.cfg["cover_mode"] == "hide"
        keep = self.peek.sizePolicy()
        keep.setRetainSizeWhenHidden(hides and not share)       # 효과를 고를 때 화면이 움직이지 않게
        self.peek.setSizePolicy(keep)
        self.peek.setVisible(not share and not hides)           # 나에게 늘 그대로 보이거나, 숨긴 창이라 쓸 일이 없다
        for key, b in self.peek_pills.items():
            set_checked(b, self.cfg[key])
        self.btn_upd.setVisible(core.update_available())
        self.fit_width(self.width())
        self._fit_height()

    def fit_width(self, width):
        """좁으면 [공유 화면 미리보기], [종료], [설정], [보스 키]를 아이콘만 남기고, 그래도 모자라면 비율의 −, +를 뺀다.
        그림만으로 무엇인지 알기 어려운 [보스 키]와 그 도움말은 끝까지 남긴다."""
        room = width - px(32)
        inner = room - outside(self).width()
        wide = lambda *ws: [w.sizeHint().width() for w in ws if not w.isHidden()]           # noqa: E731
        self.hero.fit_width(inner)
        self._fold((self.btn_preview,), wide(self.btn_add, self.btn_more, self.btn_undo), inner)
        others = wide(self.btn_upd) + [self.scale.full_width()]
        dot = self.help_boss.sizeHint().width() + px(8)
        order = self.btn_quit, self.btn_settings, self.btn_boss
        self._fold(order, others, room - dot)
        dotted = bool(self.btn_boss.text())
        self.scale.set_short(not dotted and self._fold(order, others, room))
        self.help_boss.setVisible(dotted)

    @staticmethod
    def _fold(buttons, others, room):
        """한 줄이 room 보다 길면 buttons 차례로 아이콘만 남긴다. 그래도 넘치면 True. others = 같은 줄의 다른 것들의 너비."""
        saves = {b: b.fontMetrics().horizontalAdvance(b.accessibleName()) + px(6) + 2 * (px(14) - px(7)) for b in buttons}
        icons = sum(px(b.property("wcIcon")[2]) + 4 + 2 * px(7) + 2 for b in buttons)      # 4 = Qt 가 아이콘 옆에 두는 틈
        need = sum(others) + sum(saves.values()) + icons + px(8) * (len(others) + len(buttons) - 1)
        for b in buttons:
            name, tip, short = b.accessibleName(), getattr(b, "tip", ""), need > room
            need -= saves[b] if short else 0
            if bool(b.text()) == short:
                icon, color, size, _gap = b.property("wcIcon")
                b.setText("" if short else name)
                b.setToolTip("\n".join(x for x in (name, tip) if x) if short else tip)
                b.setProperty("short", short)
                repolish(b)
                theme.set_icon(b, icon, color, size, 0 if short else 6)
        return need > room

    def scrolls(self, on):
        """창 전체가 스크롤되면(scale.Scroller) 효과 상자까지 따로 스크롤하지 않게 다 편다."""
        if on != self.effect_box.whole:
            self.effect_box.whole = on
            self.effect_box.updateGeometry()
            self._root.invalidate()

    def _fit_height(self):
        """창이 낮으면 효과 그림을 접어서 목록이 보일 자리를 남긴다."""
        lay = self._root
        for x in (self.effect.layout(), self.effect_box.widget().layout(), lay):    # 안쪽에서 바뀐 것이 바깥에 닿게
            x.activate()
        need = lay.minimumSize().height() + self.effect_box.hidden_height()
        if self._compact:
            need += px(EffectTile.TALL) - px(EffectTile.SHORT)
        on = need > self.height() - outside(self).height()
        if on != self._compact:
            self._compact = on
            self.effect.set_compact(on)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.fit_width(self.width())
        self._fit_height()
        if self.toast.isVisible():
            QTimer.singleShot(0, self.toast.place)      # 단추 줄이 새 자리로 간 뒤에

    # ---- 다른 창 열기
    def _open(self, attr, make):
        """창 하나를 연다. 이미 열려 있으면 앞으로 가져온다."""
        w = getattr(self, attr)
        try:
            if w is None:
                w = make()
                setattr(self, attr, w)
                if w.testAttribute(Qt.WA_DeleteOnClose):
                    w.destroyed.connect(lambda *_, n=id(w): setattr(self, attr, None) if id(getattr(self, attr)) == n else None)   # 그새 또 연 것은 둔다
            if w.isMinimized():
                w.showNormal()
            w.show()
            w.raise_()
            w.activateWindow()
        except RuntimeError:                # 닫히는 중이던 창
            setattr(self, attr, None)
            return self._open(attr, make)
        return w

    def _owner(self):
        """새로 여는 창의 부모: 쓰고 있던 우리 창."""
        return self._front if self._front is not None and self._front.isVisible() else self

    def show_settings(self, page="", mark=""):
        def make():
            from .settings_window import SettingsWindow
            return SettingsWindow(self.core, self)
        w = self._open("_settings", make)
        w.ensure_on_screen()
        if page:
            w.show_page(page, mark)
        return w

    def open_effect(self):
        return self._open("_effect_dlg", lambda: StyleDialog(self.core, None, self))

    def open_presets(self):
        def make():
            from .settings_window import PresetDialog
            return PresetDialog(self.core, self)
        return self._open("_preset_dlg", make)

    def _drop_picker(self):
        if self._picker is not None:
            try:
                self._picker.close()
            except RuntimeError:
                pass
            self._picker = None

    def open_picker(self):
        if not self.isVisible():
            self.show_and_raise()
        if self._picker is not None and self._picker.one:       # 항목 하나의 창을 바꾸려던 것
            self._drop_picker()

        def make():
            d = PickerDialog(self.core, self)
            d.pick_screen.connect(self.core.start_pick)
            return d
        return self._open("_picker", make)

    def pick_for(self, tid, then=None):
        """목록의 항목 하나가 가릴 창을 다시 고른다. then 이 없으면 고른 대로 바로 바꾼다."""
        t = self.core.target(tid)
        if t is None:
            return
        self._drop_picker()
        then = then or (lambda h, _label: self.core.aim((self.core.target(tid, t["uid"]) or t)["id"], h))

        def make():
            d = PickerDialog(self.core, self._owner(), t, then)
            d.pick_screen.connect(lambda: self.core.start_pick(then))
            return d
        self._open("_picker", make)

    def open_style(self, tid):
        key = (self.core.target(tid) or {}).get("uid")
        d = self._style_dlgs.get(key)
        if d is None:
            d = self._style_dlgs[key] = StyleDialog(self.core, tid, self)
            d.pick_window.connect(self.pick_for)
            d.destroyed.connect(lambda *_: self._style_dlgs.pop(key, None))
        try:
            d.show()
            d.raise_()
            d.activateWindow()
        except RuntimeError:
            self._style_dlgs.pop(key, None)

    def _popup_update(self, result):
        """켤 때의 새 버전 알림. 간단 설정이나 창 고르기처럼 하던 일이 있으면 끝난 뒤에 띄운다."""
        if self._wizard is not None or self._hidden or QApplication.activeModalWidget() is not None \
                or (self._picker is not None and self._picker.isVisible()) or self.core.engine.panic or self.core.engine.vanished:
            QTimer.singleShot(1000, lambda: self._popup_update(result))
        elif self.core.update_available() and not self.core.update_busy:
            self.open_update(result)

    def open_update(self, result):
        return self._open("_update_dlg", lambda: UpdateDialog(self.core, self._owner(), result))

    def tell_update_failed(self, why):
        """설치하다가 쓰던 버전으로 되돌아왔다."""
        from .updater import CheckResult
        self.open_update(CheckResult("failed")).show_failure("업데이트하지 못해 이전 버전으로 되돌렸어요", why)

    def open_preview(self):
        def make():
            w = PreviewWindow(self.core.monitors, remote=self.core.remote_now)
            w.fit_to(screen_at_cursor().availableGeometry())
            return w
        return self._open("_preview", make)

    def open_lab(self):
        def make():
            w = LabWindow(self.core)
            w.fit_to(px(560), px(540), self._owner())
            return w
        return self._open("_lab", make)

    def open_wizard(self, first_run=False):
        from .wizard import Wizard
        if self._wizard is not None:
            try:
                self._wizard.raise_()
                self._wizard.activateWindow()
                return self._wizard
            except RuntimeError:
                pass
        if not self.isVisible() and not first_run:
            self.show_and_raise()
        if not first_run and self.core.wizard_replaces() and not ask(
                self._owner(), "간단 설정", "지금 해 둔 설정이 바뀌어요.",
                "간단 설정을 마치면 가림 효과, 자동 가리기, 보스 키가 새로 고른 값으로 바뀌어요.", "계속", careful=True)[0]:
            return None
        w = Wizard(self.core, self if self.isVisible() else None, first_run=first_run)
        self._wizard = w

        def done(r):
            self._wizard = None
            if r and w.open_picker:
                self.open_picker()
        w.finished.connect(done)
        w.open()
        w.raise_()
        w.activateWindow()
        return w

    def relaunch_admin(self):
        if not self.core.relaunch(admin=True):
            tell(self._owner(), "관리자 권한으로 다시 시작하지 못했어요.")

    # ---- 화면에서 고르는 동안 우리 창은 모두 잠깐 숨긴다
    def _hide_ours(self):
        self._hidden = [w for w in QApplication.topLevelWidgets()
                        if w.isVisible() and w.windowType() in (Qt.Window, Qt.Dialog) and not isinstance(w, PickHint)]
        self._back_to = self._front
        for w in self._hidden:
            w.hide()

    def _show_ours(self):
        hidden, self._hidden = self._hidden, []
        for w in hidden:
            try:
                w.show()
            except RuntimeError:
                pass
        if self._back_to in hidden:
            self._back_to.show_and_raise()

    def _on_vanish(self, on, trying):
        """보스 키로 창을 숨기면 우리 창도 비켜 준다. 되돌릴 때는 쓰던 창을 가로채지 않게 뒤에서 나타난다."""
        if on is None:
            if trying:
                self.core.toast.emit("숨길 창이 없어요. 먼저 창을 추가하세요")
        elif on and not trying:
            private = bool(self.cfg["password"])
            while QApplication.activeModalWidget() is not None:     # 묻던 것은 취소한 것으로 친다
                w = QApplication.activeModalWidget()
                w.close()
                if QApplication.activeModalWidget() is w:
                    break
            self._hide_ours()
            self._gone_ours, self._hidden = [] if private else self._hidden, []
        elif not on:
            for w in self._gone_ours:
                try:
                    w.setAttribute(Qt.WA_ShowWithoutActivating, True)
                    w.show()
                    w.setAttribute(Qt.WA_ShowWithoutActivating, False)
                except RuntimeError:
                    pass
            self._gone_ours = []

    def show_and_raise(self):
        if self.core.let_in():
            super().show_and_raise()

    def changeEvent(self, ev):
        """비밀번호를 쓰면 최소화해 둔 창을 아무나 다시 열 수 없게 트레이로 보낸다."""
        super().changeEvent(ev)
        if ev.type() == QEvent.WindowStateChange and self.isMinimized() and self.cfg["password"]:
            QTimer.singleShot(0, self, lambda: (self.close(), self.setWindowState(self.windowState() & ~Qt.WindowMinimized)))

    def _on_picking(self, on):
        if on:
            self._hide_ours()
            return
        self._tip.hide()
        self._show_ours()               # 취소해도 고르기 창을 다시 띄우지 않는다

    def _on_pick_label(self, text):
        if self.core._pick_timer is not None:
            self._tip.follow(text)

    def _on_region(self, on):
        if on:
            if self.core._region_on:        # 실험실의 색 찾기도 창만 숨기려고 이 신호를 쓴다
                self._region_tip_t.start()
            self._hide_ours()
            return
        self._region_tip_t.stop()
        self._region_tip.hide()
        self._show_ours()

    # ---- 닫기 = 트레이로
    def closeEvent(self, ev):
        if self.core.quitting:
            for w in (self._preview, self._lab, self._settings):
                if w is not None:
                    w.close()
            ev.accept()
            return
        ev.ignore()
        if self.cfg["close_quits"] and not (self.cfg["password"] and self.isMinimized()):
            QTimer.singleShot(0, self, lambda: self.core.ask_quit(self))
            return
        for d in [self._picker, self._lab, self._settings, self._effect_dlg, self._preset_dlg] \
                + list(self._style_dlgs.values()):
            if d is not None:
                try:
                    d.close()
                except RuntimeError:
                    pass
        self.hide()
        if not self.cfg["tray_hint_shown"]:
            self.cfg["tray_hint_shown"] = True
            self.core._save_soon()
            self.core.notify_once.emit("작업 표시줄 오른쪽 트레이(시계 옆)에서 계속 실행 중이에요. 아이콘을 누르면 다시 열려요")


# ------------------------------------------------------------------ 트레이
class Tray(QObject):
    def __init__(self, core, window):
        super().__init__()
        self.core = core
        self.window = window
        self.tray = QSystemTrayIcon(disguise.tray_icon(False))
        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.rebuild)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._activated)
        self._notice = None
        core.changed.connect(self.refresh)
        core.notify.connect(self.say)
        core.notify_undo.connect(lambda text: self.message(text, self._gated(core.undo)))
        core.notify_once.connect(lambda text: self.message(text, always=True))
        core.undo_changed.connect(self._undo_changed)
        self.refresh()
        self.tray.show()

    def say(self, text):
        """우리 창을 보고 있으면 창 안에, 아니면 화면 귀퉁이에."""
        bar = self.window.front_toast()
        if bar is not None and bar.window().isActiveWindow():
            bar.show_text(text)
        else:
            self.message(text)

    def message(self, text, on_undo=None, always=False):
        """화면 귀퉁이의 알림. always = '창가리기 알림'을 꺼 두었어도."""
        if not (always or self.core.cfg["notices"]) or self.core.engine.panic or self.core.engine.vanished or quiet():      # 위장한 보람이 없게 된다
            return
        if self._notice is not None:
            self._notice.close()
        n = self._notice = Notice(text, disguise.look()[1], self.window.show_and_raise, on_undo)
        n.step = self.core.last_step()
        n.destroyed.connect(lambda _=None, n=n: setattr(self, "_notice", None) if self._notice is n else None)
        n.pop(not self.core.remote_now(), any(is_monitor(t) and t["enabled"] for t in self.core.targets()))

    def _undo_changed(self):
        """[되돌리기]가 있는 알림은 거기 적힌 일을 되돌릴 차례일 때만 남긴다."""
        n = self._notice
        if n is not None and n.undo and n.step is not self.core.last_step():
            n.close()

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):    # 켜고 끄는 것은 메뉴에서(실수로 풀리지 않게)
            self.window.show_and_raise()

    def refresh(self):
        on = self.core.engine.any_on()
        self.tray.setIcon(disguise.tray_icon(on))
        self.tray.setToolTip(disguise.tooltip(*self.core.counts(), on, " (방송·회의 중)" if self.core.sharing else "",
                                              self.core.list_name(self.core.list_shown()) if len(self.core.lists()) > 1 else ""))

    def _gated(self, do):
        """가린 것이 드러날 수 있는 일은 비밀번호를 묻고 한다."""
        return lambda *_: do() if self.core.let_in() else None

    def rebuild(self):
        core, m = self.core, self.menu
        private = core.cfg["password"] and not self.window.isVisible()
        for old in m.findChildren(QMenu):       # clear() 는 하위 메뉴 객체를 지우지 않는다
            old.deleteLater()
        m.clear()
        a = m.addAction("열기" if disguise.hidden() else "%s 열기" % APP_NAME)
        f = a.font()
        f.setBold(True)
        a.setFont(f)
        a.triggered.connect(self.window.show_and_raise)
        hk = core.hotkey_value()
        m.addAction(("가리기 끄기" if core.engine.any_on() else "가리기 켜기") + ("\t" + hk if hk else "")
                    ).triggered.connect(self._gated(core.toggle_all) if core.engine.any_on() else core.toggle_all)
        if core.engine.vanished:
            m.addAction("숨긴 창 다시 보기").triggered.connect(self._gated(lambda: core.engine.post("vanish")))
        if getattr(core.engine, "_lock_hold", None) is not None:
            m.addAction("화면 잠금 후 가림 풀기").triggered.connect(
                self._gated(lambda: core.engine.post("release_lock")))
        if private:                     # 목록 이름과 프리셋은 창을 열어야 볼 수 있다
            m.addSeparator()
            m.addAction("종료").triggered.connect(lambda: core.ask_quit())
            return
        lists.fill_menu(m, core)
        pm = m.addMenu("효과 프리셋")
        fill_presets(pm, core, self.window)
        if not pm.isEmpty():
            pm.addSeparator()
        pm.addAction("효과 프리셋 관리…").triggered.connect(lambda _=False: self.window.open_presets())
        if core.can_undo():
            m.addAction("되돌리기: " + core.undo_text().replace("&", "&&")).triggered.connect(core.undo)
        m.addSeparator()
        m.addAction(theme.icon("preview"), MainWindow.PREVIEW).triggered.connect(self.window.open_preview)
        m.addAction(theme.icon("settings"), "설정").triggered.connect(lambda: self.window.show_settings())
        if core.update_available():
            m.addAction(theme.icon("update", "accent_text"), "새 버전 업데이트").triggered.connect(
                lambda: self.window.open_update(None))
        m.addSeparator()
        m.addAction("종료").triggered.connect(
            lambda: core.ask_quit(self.window if self.window.isVisible() else None))
