# -*- coding: utf-8 -*-
"""창가리기 자신의 이름과 아이콘을 지우거나 바꾸기(설정 own_name, own_name_text, own_icon, own_icon_file).

밖에 보이는 것만 바꾼다: 창 제목과 아이콘, 작업 표시줄, 트레이, 시작 메뉴의 바로 가기. 창을 만드는 쪽은 늘 하던 대로
setWindowTitle 만 부르면 된다. 창이 뜨기 직전에 여기서 밖에 보이는 제목(QWindow)을 고치고, QWidget.windowTitle 은 본래 제목 그대로 둔다.
"""
import functools
import hashlib
import json
import os
import re

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon, QPlatformSurfaceEvent, QWindow
from PySide6.QtWidgets import QApplication, QWidget

from . import APP_NAME, config, iconart, iconset, ownicons, shell
from .win import set_taskbar

KEYS = ("own_name", "own_name_text", "own_icon", "own_icon_file")
FOLDER = os.path.join(config.DATA_DIR, "own")
SPARE = "window"            # 복사해 둔 아이콘이 없어졌을 때. 본래 아이콘을 보이면 바꾼 보람이 없다
# 어느 프로그램에나 있을 법한 제목. 그 밖의 창에는 이름만 보인다(새로 만드는 창도 저절로 그렇게 된다)
PLAIN = re.compile("(설정|프리셋)( .*)?|간단 설정|업데이트|종료|삭제|이름 바꾸기|목록에서 빼기|실행 중인 프로그램|색 선택|글자 색|실험실")

_cfg = config.DEFAULTS
_filter = _later = _told = None       # _told = 작업 표시줄에 알려 준 이름(적는 동안에는 바꾸지 않는다)
_saved = set()


def _get(key):
    return _cfg.get(key, config.DEFAULTS[key])


# ------------------------------------------------------------------ 지금의 이름과 아이콘
def hidden():
    """이름을 지웠거나 바꿨는가."""
    return _get("own_name") != "off"


def suggested():
    """바꿀 이름을 적지 않으면 쓰는 이름: 고른 아이콘에 어울리는 이름."""
    return iconset.name(_get("own_icon"))


def name():
    """밖에 보이는 이름. 지웠으면 빈 글."""
    mode = _get("own_name")
    if mode == "off":
        return APP_NAME
    return "" if mode == "clear" else " ".join(_get("own_name_text").split()) or suggested()


def label():
    """이름이 꼭 있어야 하는 곳(시작 메뉴, 작업 표시줄 단추의 메뉴)에 쓸 이름."""
    return name() or suggested() or "프로그램"


def _copy():
    f = _get("own_icon_file")
    return os.path.join(FOLDER, f) if f else ""


def _kept(kind):
    return os.path.join(FOLDER, kind + ".ico")


def _images(kind, path):
    if kind == "file":
        ims = ownicons.load(path) if path else []
    else:                               # 앱의 아이콘은 읽는 데 오래 걸려서 저장해 둔 것을 먼저 쓴다
        ims = ownicons.is_app(kind) and ownicons.load(_kept(kind)) or ownicons.pictures(kind)
    return ims or ownicons.pictures(SPARE)


@functools.lru_cache(32)
def _icon(kind, path, on):
    if kind in iconart.COLORS:
        return ownicons.make_icon(on is not False, kind)
    if kind == "none" and on is not None:
        return ownicons.to_icon([ownicons.dot(n, on) for n in ownicons.SIZES])
    ims = _images(kind, path)
    return ownicons.to_icon([ownicons.faded(im) for im in ims] if on is False else ims)


def icon(kind=""):
    """창과 작업 표시줄에 보이는 아이콘(kind 를 주면 그 아이콘)."""
    kind = kind or _get("own_icon")
    return _icon(kind, _copy() if kind == "file" else "", None)


def tray_icon(on):
    """트레이 아이콘. 가리는 중이 아니면 색을 뺀다. 아이콘을 없앴을 때는 누를 곳이 있도록 점만 남긴다."""
    kind = _get("own_icon")
    return _icon(kind, _copy() if kind == "file" else "", bool(on))


def look():
    """직접 그리는 곳(알림, 설정의 미리보기)에 쓸 (이름, 아이콘). 이름을 지웠으면 빈 글, 아이콘을 없앴으면 빈 QIcon."""
    return name(), QIcon() if _get("own_icon") == "none" else icon()


def title(text):
    """창 제목 text 대신 보일 것. 이름은 Qt 가 뒤에 붙인다(applicationDisplayName. 지웠으면 빈칸 하나)."""
    if not text or not hidden():
        return text
    if not PLAIN.fullmatch(text):
        return name() or " "
    return text if name() else text + " "           # 표시 이름으로 끝나는 제목에는 아무것도 붙지 않는다


def counted(covered, hid):
    """'1개 가리는 중, 2개 숨기는 중'. 없는 쪽은 뺀다."""
    return ", ".join(["%d개 가리는 중" % covered] * bool(covered) + ["%d개 숨기는 중" % hid] * bool(hid))


def tooltip(covered, hid, on, more="", where=""):
    """where = 지금 목록의 이름. 트레이 도움말(가리는 것과 숨기는 것의 수). 이름을 감추면 수만 붙인다."""
    n = covered + hid
    if not hidden():
        return "%s - %s%s%s" % (APP_NAME, where and "[%s] " % where, counted(covered, hid) or ("켜짐" if on else "꺼짐"), more)
    return " · ".join(x for x in (name(), str(n) if n else "") if x)


# ------------------------------------------------------------------ 아이콘 파일
def _save(path, data):
    try:
        os.makedirs(FOLDER, exist_ok=True)
        with open(path + ".tmp", "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)
        return True
    except OSError as e:
        config.log("own icon: %s" % type(e).__name__)
        return False


def take(path):
    """고른 파일의 아이콘을 복사해 두고 그 이름을 돌려준다(원래 파일은 없어져도 된다). 아이콘이 없으면 빈 글."""
    ims = ownicons.read(path)
    if not ims:
        return ""
    data = ownicons.ico(ims)
    f = hashlib.sha1(data).hexdigest()[:12] + ".ico"
    _icon.cache_clear()
    return f if _save(os.path.join(FOLDER, f), data) else ""


def icon_of(value):
    """아이콘 이름표, 또는 복사해 둔 파일의 이름으로 QIcon."""
    return QIcon(os.path.join(FOLDER, value)) if value.endswith(".ico") else icon(value)


def icon_path(value):
    """그 아이콘이 든 .ico 파일. 만들지 못하면 빈 글."""
    if value.endswith(".ico"):
        return os.path.join(FOLDER, value)
    path = _kept(value)
    return path if os.path.isfile(path) or _save(path, ownicons.ico(_images(value, ""))) else ""


def icon_file():
    """지금 아이콘이 든 .ico(작업 표시줄과 시작 메뉴용). 본래 아이콘이면 빈 글."""
    kind = _get("own_icon")
    if kind == "app":
        return ""
    if kind == "file" and os.path.isfile(_copy()):
        return _copy()
    if ownicons.is_app(kind) and os.path.isfile(_kept(kind)):
        return _kept(kind)
    if kind == "file" or not ownicons.pictures(kind):
        kind = SPARE
    path = _kept(kind)
    if path not in _saved and _save(path, ownicons.ico(_images(kind, ""))):
        _saved.add(path)
    return path if path in _saved else ""


# ------------------------------------------------------------------ 창에 입히기
def _taskbar(win, on):
    """작업 표시줄에서 창 여러 개가 묶인 단추와 단추의 메뉴에는 창이 아니라 프로그램의 아이콘과 이름이 나온다. 그것도 맞춘다."""
    spec = []
    if on:
        exe, args, _ = shell.target()
        told = _told or label()
        spec = [shell.taskbar_id(told, icon_file()), ('"%s" %s' % (exe, args)).strip(), (icon_file() or shell.icon_path(exe)) + ",0", told]
    if spec != (win.property("wcTaskbar") or []) and QGuiApplication.platformName() == "windows":
        win.setProperty("wcTaskbar", spec)
        try:
            set_taskbar(int(win.winId()), *spec)
        except OSError as e:
            config.log("taskbar: %s" % e.winerror)


def dress(w, again=False):
    """창 하나에 지금 이름과 아이콘을 입힌다. again = 표시 이름이 바뀌어 같은 제목이라도 다시 적어야 한다."""
    win = w.windowHandle()
    if win is None:             # 뜰 때 다시 온다
        return
    t = title(w.windowTitle())
    if again or win.title() != t:
        win.setTitle(t)
    if w.windowType() not in (Qt.Popup, Qt.ToolTip) and win.icon().cacheKey() != icon().cacheKey():
        win.setIcon(icon())
    if w.parentWidget() is None and w.windowType() in (Qt.Window, Qt.Dialog):
        _taskbar(win, hidden() or _get("own_icon") != "app")


class _Windows(QObject):
    WHEN = (QEvent.Show, QEvent.WindowTitleChange, QEvent.WindowIconChange)

    def eventFilter(self, o, ev):
        t = ev.type()
        if t in self.WHEN:
            if isinstance(o, QWidget) and o.isWindow():
                dress(o)
        elif t == QEvent.PlatformSurface and isinstance(o, QWindow) and \
                ev.surfaceEventType() == QPlatformSurfaceEvent.SurfaceAboutToBeDestroyed:
            _taskbar(o, False)          # 창을 없애기 전에 비워야 한다(안 그러면 Windows 에 남는다)
        return False


def apply():
    """지금 설정을 떠 있는 창과 앞으로 뜰 창 모두에 입힌다."""
    app = QApplication.instance()
    app.setApplicationDisplayName(name() or " ")        # 빈 글이면 Qt 가 applicationName 을 대신 쓴다
    if app.windowIcon().cacheKey() != icon().cacheKey():
        app.setWindowIcon(icon())
    for w in app.topLevelWidgets():
        dress(w, True)
    if _later is not None:
        _later.start()


def setup(cfg):
    """창을 띄우기 전에. 그 뒤로 KEYS 의 값을 바꾸면 apply 를 부른다."""
    global _cfg, _filter
    _cfg = cfg
    if _filter is None:
        _filter = _Windows()
        QApplication.instance().installEventFilter(_filter)
    apply()


def _settle():
    """이름을 다 적었다: 작업 표시줄과 시작 메뉴에도 그 이름으로."""
    global _told
    _told = label()
    for w in QApplication.topLevelWidgets():
        dress(w)
    shell.show_as(label(), icon_file())


def follow_start_menu():
    """시작 메뉴의 바로 가기도 따라가게 한다. 사용자의 시작 메뉴를 고치므로 진짜로 켰을 때만 부른다."""
    global _later, _told
    _told = label()
    _later = QTimer(singleShot=True, interval=1000)     # 이름을 적는 동안에는 기다린다
    _later.timeout.connect(_settle)
    shell.show_as(label(), icon_file(), now=False)
    try:
        used = json.dumps({k: v for k, v in _cfg.items() if k not in KEYS})
        for f in os.listdir(FOLDER):        # 전에 골랐던 아이콘
            if os.path.join(FOLDER, f) not in (_copy(), icon_file()) and f not in used:
                os.remove(os.path.join(FOLDER, f))
    except OSError:
        pass
