# -*- coding: utf-8 -*-
"""설정·로그 위치와 읽기/쓰기.

설정과 로그는 %LOCALAPPDATA%\\WinCover 에 둔다. 설치 폴더(프로그램 파일)는 업데이트 때
통째로 덮어쓰이므로 거기에 사용자 파일을 두지 않는다.
"""
import copy
import json
import os
import re
import shutil
import sys
import time

from . import APP_ID, iconset, recall

DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA")
                        or os.path.join(os.path.expanduser("~"), "AppData", "Local"), APP_ID)
CFG_PATH = os.path.join(DATA_DIR, "settings.json")
LOG_PATH = os.path.join(DATA_DIR, "wincover.log")
UPDATE_DIR = os.path.join(DATA_DIR, "update")

LOG_MAX = 512 * 1024


def _situation(**more):
    """상황 하나에 맞춘 설정. 다른 상황에서 넘어와도 섞이지 않게, 어느 하나라도 바꾸는 것은 모두 적는다."""
    return dict({"capture_blur": True, "capture_only_all": False, "opacity": 100, "gray": False, "dim": 0, "two_tone": False,
                 "spot_mouse": False, "reveal_when_active": False, "reveal_typing": False, "share_auto": False,
                 "notify_cover": False, "idle_cover_sec": 0, "lock_cover": False, "title_mask": "off"}, **more)


# 처음부터 들어 있는 프리셋(고치거나 지울 수 있다). 여기에 없는 설정과 가릴 대상은 그대로 둔다
START_PRESETS = {
    "화면 공유·방송": _situation(cover_mode="solid", capture_only_all=True, share_auto=True, notify_cover=True,
                           notify_only_sharing=True, title_mask="clear"),
    "옆에 사람이 있을 때": _situation(cover_mode="near", strength=60, gray=True, dim=30, spot_mouse=True, idle_cover_sec=180,
                              title_mask="clear"),
    "업무 화면으로 위장": _situation(cover_mode="decoy", decoy_image="excel", decoy_exe="", decoy_title="", decoy_name="",
                             reveal_when_active=True, title_mask="custom", title_text="매출 현황.xlsx - Excel"),
    "자리를 자주 비울 때": _situation(cover_mode="blur", strength=55, reveal_when_active=True, idle_cover_sec=60,
                              lock_cover=True),
}

DEFAULTS = {
    "strength": 40,          # 흐림 세기 0~100
    "gray": False,
    "click_through": True,
    "capture_blur": True,       # 캡처·화면 공유에도 흐림 유지(대상 창을 직접 받아 그림)
    "cover_titlebar": True,     # 창 맨 위 제목 줄도 가림
    "cover_mode": "blur",       # blur(흐림) / mosaic(모자이크) / solid(단색) / near(가까이서만 보이기) / hide(창 숨기기)
    "color": "#505a64",         # 단색 가림막 색
    "opacity": 100,             # 가림막 불투명도 5~100
    "image": "",                # 이미지 가림막 파일
    "image_fit": "cover",       # cover(꽉 채움) / contain(다 보이게) / stretch / tile
    "text_font": "",            # 가림막 글 글꼴 이름(빈칸 = 맑은 고딕)
    "text_size": 0,             # 가림막 글 크기(96 DPI 기준 px, 0 = 자동)
    "text_color": "#ffffff",    # 가림막 글 색
    "text_shadow": True,        # 글 그림자
    "text_underline": False,    # 글 밑줄
    "text_align": "center",     # left / center / right
    "cover_text": "",           # 단색·이미지 가림막 가운데 글(기본 없음)
    "spot_mouse": False,        # 마우스 주변은 덜 가리기
    "spot_caret": True,         # 그때 글자를 입력하는 곳 주변도
    "spot_radius": 70,          # 그 범위(96 DPI 기준 픽셀)
    "spot_strength": 55,        # 그 자리를 얼마나 덜 가릴지(10~100, 100 = 원본 그대로)
    "spot_shape": "circle",     # circle(원) / band(가로 띠)
    "panels": [],               # 가릴 대상 목록의 영역·창·모니터 전체. 다시 켜면 이어서 가린다
    "windows": [],              # (제목은 개인 정보일 수 있어 알아볼 수 없는 표시로만 적는다: recall)
    "monitors": [],
    "salt": "",                 # 그 표시에 섞는 값. 이 PC에서 처음 켤 때 정한다
    "title_keywords": [],       # 창 제목에 이 글이 있으면 자동으로 가림(대소문자 무시)
    "share_border": False,      # 가리개가 켜져 있으면 화면 가장자리에 테두리(캡처엔 안 찍힘)
    "panic_hotkey": "Ctrl+Alt+Shift+B",      # 보스 키(화면 가리기)
    "vanish_hotkey": "Ctrl+Alt+Shift+H",     # 보스 키(창 숨기기)
    "vanish_active": False,     # 〃 지금 쓰는 창도 함께
    "vanish_mute": False,       # 〃 PC 전체의 소리도 끄기
    "hide_mute": True,          # 숨긴 창(효과, 눈 버튼, 보스 키)의 프로그램 소리 끄기
    "hide_tray": True,          # 〃 트레이 아이콘 숨기기
    "hide_notify": True,        # 〃 알림 숨기기(그동안 Windows 알림은 모두)
    "float_button": False,      # 플로팅 버튼
    "float_do": "vanish",       # 그것이 하는 일(mouse_do 와 같음)
    "float_at": [],             # 그 자리 [모니터 이름, 가로 0~1, 세로 0~1]. 빈칸 = 처음 자리
    "float_look": "circle",     # 그 모양: circle(원) / dot(작은 점) / ring(링) / bar(막대) / icon(아이콘) / file(고른 파일)
    "float_icon": "memo",       # 아이콘일 때: iconset.KINDS
    "float_file": "",           # 고른 파일의 그림을 복사해 둔 것의 이름(own_icon_file 과 같은 폴더)
    "float_clear": 60,          # 투명도 0~90(마우스를 올리면 또렷해진다)
    "mouse_button": "",         # 단축키처럼 쓸 마우스 버튼: back(뒤로) / forward(앞으로)
    "mouse_do": "vanish",       # 그 버튼이 하는 일: vanish(창 숨기기) / panic(화면 가리기)
    "password": "",             # 창을 열 때와 끝낼 때 묻는 비밀번호. 알아볼 수 없게 바꾼 것만 적는다(lock). 빈칸 = 안 씀
    "boss_style": {"cover_mode": "decoy", "decoy_image": "update"},     # 보스 키를 누르면 띄울 화면
    "boss_monitors": {},        # 따로 정한 모니터 {고유 이름: 화면(boss_style 과 같은 모양) / "black" / "off"(가리지 않기)}
    "boss_mute": True,          # 보스 키를 누르면 소리도 끄기
    "cover_mute": False,        # 가리는 동안 PC 전체의 소리도 끄기
    "close_quits": False,       # 창가리기 창을 닫으면 종료(끄면 트레이에 남는다)
    "as_admin": False,          # 켤 때마다 관리자 권한으로 다시 켠다
    "boss_click": False,        # 보스 키 화면을 클릭하면 아래 창이 눌린다
    "boss_button": True,        # 보스 키 화면에 [가림 풀기] 버튼이 나온다. 끄면 단축키로만 닫는다
    "region_size": [1200, 600],  # 크기를 입력해서 추가할 때 마지막으로 쓴 가로·세로
    "lists": [{"id": 1, "name": "기본", "hotkey": ""}],     # 목록 탭들. 지금 쓰는 것의 내용은 panels·windows·monitors 에, 나머지의 것은 여기에
    "list_now": 1,              # 지금 쓰는 목록
    "next_list_hotkey": "",     # 다음 목록으로(기본 없음)
    "window_hotkey": "",        # 지금 쓰는(맨 앞) 창을 가리는 단축키(기본 없음)
    "decoy_exe": "",            # 위장 화면으로 보여 줄 다른 프로그램(실행 파일 이름)
    "decoy_title": "",          # 그 프로그램의 창 중 제목에 이 글이 든 창
    "decoy_image": "",          # 기본 위장 화면의 이름(decoys.KINDS)이나 그림 파일(있으면 프로그램보다 먼저)
    "decoy_name": "",           # 기본 위장 화면의 제목 줄에 보일 이름
    "dim": 0,                   # 어둡게 0~100(옆·뒤에서 덜 보이게)
    "idle_cover_sec": 0,        # 이만큼 입력이 없으면 가림(0 = 안 씀)
    "idle_mode": "solid",       # 그때: solid(가리는 중인 것을 단색으로) / all(목록에 있는 것을 모두 켜기)
    "lock_cover": False,        # 화면이 잠기면(Win+L, 절전) 잠금을 푼 뒤에도 가려 둔다([가림 풀기]로 직접 풂)
    "lock_mode": "solid",       # 그때: solid(화면 전체를 단색으로) / all(목록에 있는 것을 모두 켜기)
    "mode_strength": {},        # 효과마다 마지막에 쓴 강도 {cover_mode: 0~100}. 효과를 바꿨다 돌아오면 그 강도로
    "recent_images": [],        # 이미지 효과에서 고른 그림 파일. 최근 것부터(지금 쓰는 것도 든다)
    "keep_images": True,        # 그것을 기억하기
    "presets": START_PRESETS,
    "preset_set": 1,            # START_PRESETS 를 넣어 준 적이 있는가(지운 것을 다시 넣지 않게)
    "hide_bar": True,           # 창 숨기기: 작업 표시줄과 Alt+Tab 에서도
    "two_tone": False,          # 저대비(색을 빼고 비슷한 밝기의 어두운 회색으로)
    "reveal_key": "",           # 누르고 있는 동안만 보이기 키(없음)
    "reveal_typing": False,     # 글자 치는 동안 그 창만 보이기
    "reveal_typing_sec": 1.2,   # 치기를 멈추고 다시 가리기까지(초)
    "fade": True,               # 가리고 풀 때 서서히(갑자기 바뀌면 곁눈에 잘 띄어서)
    "title_mask": "off",        # 가린 창 제목: off / clear(지우기) / custom(바꾸기)
    "title_text": "",
    "icon_mask": "",            # 가린 창 아이콘: 빈칸(그대로) / iconset.KINDS(none = 지우기) / 고른 파일을 복사해 둔 것의 이름
    "preview_mask": True,       # 가린 창의 내용이 작업 표시줄과 Alt+Tab 미리보기에 안 나오게
    "lab": {},                  # 실험실에서 조절한 값(labfx.DEFAULTS)
    "confirm_remove": True,     # 목록에서 뺄 때·가림판을 없앨 때 확인 창을 띄움
    "hide_own_windows": True,   # 창가리기 창들을 캡처·화면 공유에 안 보이게(SetWindowDisplayAffinity)
    "notices": False,           # 창가리기가 한 일을 화면 귀퉁이에 잠깐 알리기(캡처에는 안 찍힘)
    "monitor_cover_warned": False,  # 모니터 전체 가리기 안내를 이미 보여 줌
    "capture_only_all": False,  # 공유 화면에서만 가리기(내 화면엔 그대로). 켜면 capture_blur 보다 앞선다
    "pick_own_windows": False,  # '창가리기' 프로그램 창도 가릴 대상으로 고를 수 있게
    "own_name": "off",          # 제목 표시줄·작업 표시줄·트레이에 보일 우리 이름: off(그대로) / clear(지우기) / custom(바꾸기)
    "own_name_text": "",
    "own_icon": "app",          # 우리 아이콘: app(그대로) / iconset.KINDS / file(고른 파일)
    "own_icon_file": "",        # 고른 파일의 아이콘을 복사해 둔 것의 이름(DATA_DIR 의 own 폴더)
    "use_gpu": True,            # GPU로 그리기(못 쓰는 PC는 자동으로 CPU)
    "first_run_done": False,    # 처음 켤 때 간단 설정을 마쳤거나 건너뛰었는가
    "usage": "",                # 처음 고른 사용 목적: share(화면 공유·캡처) / near(옆사람) / both / ""
    "remote_view": False,       # 원격 접속 화면에도 이 PC와 똑같이 보이게(도우미 표시를 캡처에서 빼지 않음)
    "share_auto": False,        # 방송·회의가 시작되면 가릴 대상을 모두 켜고, 끝나면 그때 켠 것을 끄기
    "share_apps": [],           # 비어 있으면 기본 목록(meeting.DEFAULT)
    "notify_cover": False,      # 알림이 뜨는 화면 귀퉁이 가리기
    "notify_only_sharing": False,  # 방송·회의 중에만 알림 자리 가리기
    "reveal_when_active": False,  # 사용 중에는 보기: 가린 창을 쓰는 동안 보이기(창마다 따로 정할 수도 있다)
    "hotkey": "Ctrl+Alt+Shift+Space",       # 전체 켜기/끄기 단축키("" = 안 씀). 다른 프로그램이 쓸 만하지 않은 것으로
    "auto_apps": [],            # 이 앱의 창은 뜨면 자동으로 가림(실행 파일 이름, 소문자)
    "update_no_popup": False,   # 켤 때 업데이트 알림 띄우지 않기
    "update_auto": False,       # 자동으로 업데이트하기
    "update_skip": 0,           # [다음에]를 누른 버전(그 버전은 다시 묻지 않음)
    "tray_hint_shown": False,
    "ui_scale": 100,            # 창가리기 창들의 글자·크기 비율(%)
}

# 화면에서 고를 수 있는 범위. 파일을 손으로 고쳤거나 다른 PC에서 가져온 값도 여기에 맞춘다.
LIMITS = {"strength": (0, 100), "opacity": (5, 100), "dim": (0, 90), "text_size": (0, 200),
          "spot_radius": (30, 200), "spot_strength": (10, 100), "idle_cover_sec": (0, 3600), "float_clear": (0, 90),
          "reveal_typing_sec": (0.3, 10.0), "ui_scale": (50, 300)}
CHOICES = {"cover_mode": ("blur", "mosaic", "solid", "image", "near", "decoy", "hide"),
           "image_fit": ("cover", "contain", "stretch", "tile"), "text_align": ("left", "center", "right"),
           "title_mask": ("off", "clear", "custom"), "spot_shape": ("circle", "band"),
           "own_name": ("off", "clear", "custom"), "mouse_button": ("", "back", "forward"), "float_do": ("vanish", "panic"), "mouse_do": ("vanish", "panic"),
           "float_look": ("circle", "dot", "ring", "bar", "icon", "file"), "float_icon": tuple(k for k in iconset.KINDS if k != "none"),
           "own_icon": iconset.KINDS + ("file",),
           "usage": ("", "share", "near", "both"), "idle_mode": ("solid", "all"), "lock_mode": ("solid", "all")}
STRENGTH_MODES = ("blur", "mosaic", "near")      # 강도가 있는 효과
RECENT_IMAGES = 4           # 지금 쓰는 그림까지 이만큼 기억한다
# 가림 효과 하나를 이루는 값. 개별 설정은 이것을 통째로 따로 가진다
STYLE_KEYS = ("cover_mode", "strength", "gray", "color", "opacity", "image", "image_fit",
              "cover_text", "text_font", "text_size", "text_color", "text_shadow", "text_underline",
              "text_align",
              "decoy_exe", "dim", "two_tone", "decoy_title", "decoy_image", "decoy_name", "hide_bar")
LOCAL_KEYS = ("as_admin", "lists", "list_now", "first_run_done", "tray_hint_shown", "monitor_cover_warned", "update_skip", "windows", "monitors", "recent_images",
              "boss_monitors", "preset_set", "float_at", "float_look", "float_file", "password", "own_name", "own_name_text", "own_icon", "own_icon_file",
              "ui_scale", "salt")   # 이 PC에서만 뜻이 있는 값
PANELS_MAX = 100
LISTS_MAX, LIST_NAME_MAX = 30, 40
REGION_MIN, REGION_MAX = 24, 20000      # 영역 한 변의 길이(픽셀)
IMPORT_MAX = 8 * 1024 * 1024

# 프리셋에 담는 설정(가릴 대상 목록은 따로 "targets" 로 담는다. "panels" 는 옛 프리셋의 영역)
PRESET_KEYS = ("cover_mode", "strength", "gray", "color", "opacity", "image", "image_fit",
               "cover_text", "text_font", "text_size", "text_color", "text_shadow", "text_underline", "text_align", "decoy_exe", "decoy_title", "decoy_image", "decoy_name", "dim", "two_tone", "hide_bar", "spot_mouse", "spot_caret", "spot_radius", "spot_strength", "spot_shape", "capture_blur",
               "cover_titlebar", "click_through", "reveal_when_active", "auto_apps",
               "title_keywords", "share_border", "notify_cover", "notify_only_sharing",
               "share_auto", "share_apps", "idle_cover_sec", "idle_mode", "lock_cover", "lock_mode", "reveal_typing", "reveal_typing_sec", "fade",
               "title_mask", "title_text", "icon_mask", "preview_mask", "boss_style", "boss_monitors", "boss_mute", "boss_click", "boss_button", "vanish_active", "vanish_mute", "hide_mute", "hide_tray", "hide_notify", "cover_mute", "panels")
BOSS_KEYS = ("cover_mode", "color", "image", "decoy_exe", "decoy_title", "decoy_image", "decoy_name")


def make_preset(cfg):
    return {k: cfg[k] for k in PRESET_KEYS if k in cfg}


def asset_path(rel):
    """함께 배포하는 파일의 절대 경로. 묶음 실행(frozen)이면 sys._MEIPASS 먼저, 아니면 프로젝트 루트."""
    rel = rel.replace("/", os.sep)
    bases = []
    mp = getattr(sys, "_MEIPASS", None)
    if mp:
        bases.append(mp)
    bases.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    for b in bases:
        p = os.path.join(b, rel)
        if os.path.exists(p):
            return os.path.abspath(p)
    return os.path.abspath(os.path.join(bases[-1], rel))


def _ensure_dir():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        pass


def log(msg):
    _ensure_dir()
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > LOG_MAX:
            os.replace(LOG_PATH, LOG_PATH + ".1")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


damaged = False         # 설정 파일을 읽지 못해 기본값으로 시작했는가(화면에서 알린다)
_held = False           # 다른 프로그램이 붙들고 있어서 못 읽은 설정 파일이 그대로 있는가(따로 남기기 전에는 덮어쓰지 않는다)
_unsaved = None         # 저장하지 못한 까닭(같은 까닭은 한 번만 기록에 남긴다)


def _keep_damaged():
    """읽지 못한 설정 파일은 덮어쓰기 전에 따로 남긴다(프리셋을 손으로라도 건질 수 있게)."""
    global damaged
    damaged = True
    log("settings file is damaged, kept as settings.json.bad")
    try:
        shutil.copyfile(CFG_PATH, CFG_PATH + ".bad")
    except OSError:
        pass


def _style_ok(st):
    """가림막 하나에 따로 정한 모양."""
    return fit_all(st) or None if isinstance(st, dict) else None


def _title_ok(v):
    """창 하나에 따로 정한 '작업 표시줄 제목'(mode 가 빈칸이면 설정을 따름)과 아이콘(icon 이 없으면 따름). 둘 다 없으면 None."""
    if not isinstance(v, dict):
        return None
    mode, icon = v.get("mode") if v.get("mode") in CHOICES["title_mask"] else "", v.get("icon")
    icon = {"icon": icon} if isinstance(icon, str) and _icon_ok(icon) else {}
    return dict({"mode": mode, "text": str(v.get("text") or "")[:100]}, **icon) if mode or icon else None


def _icon_ok(v):
    return v == "" or v in iconset.KINDS or bool(re.fullmatch(r"[0-9a-f]{12}\.ico", v))


def _row_ok(p):
    """목록에 있던 것 하나의 공통 부분."""
    p = dict(p, style=_style_ok(p.get("style")), at=_num(p.get("at")) or 0)
    if "own_title" in p:
        p["own_title"] = _title_ok(p["own_title"])
    for k in ("enabled", "named", "was", "out", "closed"):
        if k in p:
            p[k] = p[k] is True
    for k in ("locked", "in_use", "spot"):          # 없으면 설정을 따른다
        if not isinstance(p.get(k), bool):
            p.pop(k, None)
    if p.get("boss") is not False:                  # 없으면 보스 키로 함께 숨긴다
        p.pop("boss", None)
    if p.get("hid") is not True:
        p.pop("hid", None)
    if not isinstance(p.get("label"), str):
        p["label"] = None
    return p


def _panel_ok(p):
    """영역 하나. 자리를 알 수 없으면 None."""
    if not (isinstance(p, dict) and isinstance(p.get("rect"), list) and len(p["rect"]) == 4):
        return None
    rect = [_num(v) for v in p["rect"]]
    if any(v is None or abs(v) > 100000 for v in rect) or min(rect[2:]) <= 0:
        return None
    return dict(_row_ok(p), rect=rect)


def _monitor_ok(p):
    """모니터 전체 하나."""
    p = _panel_ok(p)
    return p and dict(p, **{k: str(p.get(k) or "") for k in ("monitor_id", "monitor_dev")})


def _window_ok(p):
    """창 하나. 같은 창인지 알아볼 값(열려 있던 것은 who, 닫힌 것은 trace)이 없으면 None."""
    if not isinstance(p, dict):
        return None
    trace, who = recall.fit(p.get("trace")), p.get("who")
    who = who if isinstance(who, list) and len(who) == 3 else None
    if not (trace if p.get("closed") is True else who and _num(p.get("id"))):
        return None
    p = dict(_row_ok(p), who=who, id=_num(p.get("id")) or 0)
    if "trace" in p:
        p["trace"] = trace
    if "auto" in p:             # 없으면 이것을 적지 않던 버전의 것(engine 의 restore)
        why = p["auto"]
        ok = isinstance(why, list) and len(why) == 2 and why[0] in ("auto_apps", "title_keywords") and isinstance(why[1], str)
        p["auto"] = why if ok else None
    return p


_ROWS = {"panels": _panel_ok, "windows": _window_ok, "monitors": _monitor_ok}


def _targets_ok(rows):
    return [dict(t, style=_style_ok(t.get("style")), **{"own_title": _title_ok(t["own_title"])} if "own_title" in t else {})
            for t in rows if isinstance(t, dict)]


def _lists_ok(v):
    """목록 탭들. targets = 예전 프리셋에서 옮긴 것(창을 제목으로 찾는다. 처음 쓸 때 보통 모양이 된다)."""
    out = {}
    for p in v[:LISTS_MAX]:
        i = _num(p.get("id")) if isinstance(p, dict) else None
        if not i or i < 1 or i in out:
            continue
        hk = p.get("hotkey")
        out[i] = {"id": i, "name": str(p.get("name") or "").strip()[:LIST_NAME_MAX] or "목록 %d" % i, "hotkey": hk if isinstance(hk, str) else ""}
        for k, ok in _ROWS.items():
            if isinstance(p.get(k), list):
                out[i][k] = [r for r in map(ok, p[k][:PANELS_MAX]) if r]
        if isinstance(p.get("targets"), list):
            out[i]["targets"] = _targets_ok(p["targets"])
    return list(out.values())


def split_lists(presets):
    """프리셋에 담긴 가릴 대상을 떼어 낸다: [{"name": 프리셋 이름, "targets": [...]}]. 프리셋에는 설정만 담는다."""
    out = []
    for name, p in list(presets.items()):
        rows, panels = p.pop("targets", None), p.pop("panels", None)
        rows = rows if rows is not None else [dict(x, kind="panel", enabled=True) for x in panels or ()]
        if rows:
            out.append({"name": name[:LIST_NAME_MAX], "targets": rows})
            if not p:
                del presets[name]
    return out


def with_lists(lists, more):
    """lists 뒤에 more 를 새 번호로 붙인 것. 이름이 같으면 번호를 붙인다."""
    out = list(lists)
    for p in more:
        names, name, n = {x["name"] for x in out}, p["name"], 2
        while name in names:
            name, n = "%s (%d)" % (p["name"], n), n + 1
        out.append(dict({"hotkey": ""}, **p, id=max((x["id"] for x in out), default=0) + 1) | {"name": name})
    return out[:LISTS_MAX]


def _preset_ok(p):
    """프리셋에서 종류가 맞지 않는 값만 뺀다(하나가 잘못돼도 목록을 그리다 멈추지 않게)."""
    out = {k: v for k, v in p.items() if k not in DEFAULTS and k != "targets"}
    out.update(fit_all(p, [k for k in DEFAULTS if k != "presets"]))
    if isinstance(p.get("targets"), list):
        out["targets"] = _targets_ok(p["targets"])
    return out


def fit(key, v):
    """설정 값 하나를 종류와 범위에 맞춘다. 쓸 수 없는 값이면 _BAD."""
    v = _coerce(v, DEFAULTS[key])
    if v is _BAD or key in CHOICES and v not in CHOICES[key]:
        return _BAD
    if key in LIMITS:
        lo, hi = LIMITS[key]
        return max(lo, min(hi, v))
    if key in ("auto_apps", "share_apps"):
        return sorted({str(a).lower() for a in v if a})
    if key == "decoy_image" and "decoys" in v:     # 옛 설정에는 기본 위장 화면도 그림 파일의 경로로 적혀 있다
        from . import decoys
        return decoys.kind_of(v) or v
    if key == "mode_strength":
        return {m: max(0, min(100, _num(n))) for m, n in v.items() if m in STRENGTH_MODES and _num(n) is not None}
    if key == "recent_images":
        return list(dict.fromkeys(p for p in v if isinstance(p, str) and p))[:RECENT_IMAGES]
    if key == "float_at":
        ok = len(v) == 3 and isinstance(v[0], str) and all(isinstance(x, (int, float)) and 0 <= x <= 1 for x in v[1:])
        return v if ok else []
    if key == "region_size":
        n = [_num(x) or 0 for x in v]
        return n if len(n) == 2 and all(REGION_MIN <= x <= REGION_MAX for x in n) else _BAD
    if key == "title_keywords":
        return [str(k).strip() for k in v if str(k).strip()]
    if key in _ROWS:
        return [p for p in map(_ROWS[key], v[:PANELS_MAX]) if p]
    if key == "lists":
        return _lists_ok(v) or _BAD
    if key == "presets":            # {이름: {키: 값}} 만
        return {str(n): _preset_ok(p) for n, p in v.items() if isinstance(p, dict)}
    if key == "boss_style":
        st = fit_all(v, BOSS_KEYS)
        return st if st.get("cover_mode") in ("decoy", "solid", "image") else _BAD
    if key == "boss_monitors":
        out = {str(k): x if x in ("black", "off") else fit("boss_style", x) for k, x in v.items()}
        return {k: x for k, x in out.items() if x is not _BAD}
    if key == "salt":
        return v if re.fullmatch("([0-9a-f]{2}){8,32}", v) else ""
    if key == "icon_mask":
        return v if _icon_ok(v) else ""
    if key == "own_name_text":
        return "".join(c for c in v if c.isprintable())[:60]
    if key in ("own_icon_file", "float_file"):      # 경로는 받지 않는다: 우리 폴더에 있는 것만
        return v if re.fullmatch(r"[0-9a-f]{12}\.ico", v) else ""
    if key == "lab":                # 값은 글·숫자·참/거짓·빈 값만(모르는 이름은 labfx.values 가 거른다)
        return {str(k): x for k, x in v.items() if x is None or isinstance(x, (bool, int, float, str))}
    return v


def fit_all(raw, keys=DEFAULTS):
    """raw 에서 쓸 수 있는 값만 골라 새 dict 로."""
    out = {}
    for k in keys:
        was = "press_do" if k in ("float_do", "mouse_do") and k not in raw else k       # 예전에는 둘이 하나였다
        if was in raw:
            v = fit(k, raw[was])
            if v is not _BAD:
                out[k] = v
    return out


def _renew(cfg, raw):
    """예전 버전이 저장한 것(raw)을 지금의 뜻에 맞춘다."""
    if "mouse_do" not in raw:           # '방송·회의 중에만'은 자동 가리기를 켰을 때만 듣는 설정이었다
        key = "notify_only_sharing"
        cfg[key] = cfg["share_auto"] and raw.get(key) is not False
        for p in cfg["presets"].values():
            if not p.get("share_auto", True) and key in p:
                p[key] = False
    rows = [(r, cfg) for k in _ROWS for r in cfg[k]]
    more = [(r, cfg) for x in cfg["lists"] for k in (*_ROWS, "targets") for r in x.get(k) or ()]
    for name, p in cfg["presets"].items():
        p.pop("idle_after_lock", None)
        new = START_PRESETS.get(name)
        if new and p == {k: v for k, v in new.items() if k != "lock_cover"}:        # 고치지 않은 기본 프리셋
            p["lock_cover"] = new["lock_cover"]
        rows += [(t, p) for t in p.get("targets") or ()]
    for row, common in rows:            # 개별 설정은 공통 효과와 다른 값만 적혀 있었다
        if row.get("style"):
            row["style"] = dict({k: common.get(k, cfg[k]) for k in STYLE_KEYS}, **row["style"])
    if "close_quits" not in raw:        # '가려도 클릭 가능'은 설정과 같아도 늘 적혀 있었다: 다른 것만 따로 정한 것으로 본다
        for row, common in rows + more:
            if row.get("locked", True) == common.get("click_through", cfg["click_through"]):
                row.pop("locked", None)


def _read():
    """설정 파일의 글. 없으면 None. 백신이나 백업 프로그램이 잠깐 붙들고 있을 수 있어 3초까지 다시 해 본다."""
    for i in range(30):
        try:
            with open(CFG_PATH, encoding="utf-8-sig") as f:
                return f.read()
        except FileNotFoundError:
            return None
        except OSError:
            if i == 29:
                raise
            time.sleep(0.1)


def load():
    global _held
    cfg = copy.deepcopy(DEFAULTS)
    raw = None
    try:
        text = _read()
        raw = None if text is None else json.loads(text)
        if text is not None and not isinstance(raw, dict):
            _keep_damaged()
    except OSError:
        _held = True
        _keep_damaged()
    except ValueError:
        _keep_damaged()
    if isinstance(raw, dict):
        cfg.update(fit_all(raw))
        if "preset_set" not in raw:
            cfg["presets"] = {**{n: p for n, p in copy.deepcopy(START_PRESETS).items() if n not in cfg["presets"]}, **cfg["presets"]}
        _renew(cfg, raw)
        cfg["lists"] = with_lists(cfg["lists"], split_lists(cfg["presets"]))
        if cfg["list_now"] not in {x["id"] for x in cfg["lists"]}:
            cfg["list_now"] = cfg["lists"][0]["id"]
    return cfg


_BAD = object()


def _num(v):
    """정수로 받아들일 수 있는 숫자면 int, 아니면 None(참/거짓은 제외)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float) and v == v and abs(v) < 1e9:
        return int(round(v))
    return None


def _coerce(v, default):
    """설정 값 하나를 기본값의 종류에 맞춘다. 맞지 않으면 _BAD. 정수·실수는 서로 받아 준다."""
    if isinstance(default, bool):
        return v if isinstance(v, bool) else _BAD
    if isinstance(default, int):
        n = _num(v)
        return _BAD if n is None else n
    if isinstance(default, float):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return _BAD
        return float(v)
    return v if isinstance(v, type(default)) else _BAD


def save(cfg):
    """설정을 파일에. 저장했으면 True."""
    global _held, _unsaved
    _ensure_dir()
    tmp = CFG_PATH + ".tmp"
    text = json.dumps({k: cfg[k] for k in DEFAULTS if k in cfg}, ensure_ascii=False, indent=1)
    try:
        if _held:
            if os.path.exists(CFG_PATH):
                shutil.copyfile(CFG_PATH, CFG_PATH + ".bad")
            _held = False
        with open(tmp, "w", encoding="utf-8", errors="backslashreplace") as f:      # 창 제목이 그림 글자의 중간에서 잘려 있기도 하다
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CFG_PATH)
        _unsaved = None
        return True
    except OSError as e:
        if _unsaved != repr(e):
            _unsaved = repr(e)
            log("settings not saved: %s %s" % (type(e).__name__, e.winerror if hasattr(e, "winerror") else ""))
        return False


# ------------------------------------------------- 파일로 내보내기·가져오기
def export_settings(cfg, path):
    """설정(프리셋 포함)을 파일 하나로. 쓰지 못하면 OSError."""
    data = {"app": APP_ID, "here": recall.here(cfg.get("salt", "")), "settings": {k: cfg[k] for k in DEFAULTS if k in cfg and k not in LOCAL_KEYS}}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    with open(path, "w", encoding="utf-8", errors="backslashreplace") as f:
        f.write(text)


def _drop_network_images(v):
    """남에게 받은 파일일 수 있다. 네트워크 위치(\\\\서버)의 그림은 여는 것만으로 이 PC의 로그인 정보가 그쪽에 전해질 수 있어 뺀다."""
    if isinstance(v, dict):
        for k in v:
            if k in ("image", "decoy_image") and str(v[k]).replace("/", "\\").startswith("\\\\"):
                v[k] = ""
            else:
                _drop_network_images(v[k])
    elif isinstance(v, list):
        for x in v:
            _drop_network_images(x)


def _drop_strange_windows(presets):
    """닫힌 채 프리셋에 담긴 창은 담은 PC에서만 알아볼 수 있다. 다른 PC에서 온 것은 목록에 넣어도 다시 가려지지 않으니 뺀다."""
    for p in presets.values():
        if isinstance(p.get("targets"), list):
            p["targets"] = [t for t in p["targets"] if t.get("title") or not t.get("trace")]


def import_settings(path, salt=""):
    """내보낸 파일(또는 settings.json)에서 쓸 수 있는 값만 담은 dict. salt = 이 PC의 것.
    못 읽으면 OSError, 창가리기 설정이 아니면 ValueError."""
    if os.path.getsize(path) > IMPORT_MAX:
        raise ValueError("too big")
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    try:
        raw = json.loads(text)
        here = isinstance(raw, dict) and (raw.get("here") or recall.here(fit_all(raw, ["salt"]).get("salt", "")))
        if isinstance(raw, dict) and raw.get("app") == APP_ID:
            raw = raw.get("settings")
        if not isinstance(raw, dict) or sum(k in DEFAULTS for k in raw) < 5:
            raise ValueError("not our settings")
        out = fit_all(raw, [k for k in DEFAULTS if k not in LOCAL_KEYS])
        _drop_network_images(out)
        if here != recall.here(salt):
            _drop_strange_windows(out.get("presets", {}))
        new = dict(copy.deepcopy(DEFAULTS), **out)
        _renew(new, raw)
        if "notify_only_sharing" in raw or "share_auto" in raw:
            out["notify_only_sharing"] = new["notify_only_sharing"]
    except RecursionError:          # 일부러 깊게 겹쳐 만든 파일
        raise ValueError("too deep")
    return out

