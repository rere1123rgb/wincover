# -*- coding: utf-8 -*-
"""진단 정보: 문제를 알릴 때 붙여 넣을 글(이 PC, 바꾼 설정, 최근 기록).

어디에 붙여 넣을지 모르므로 창 제목, 프로그램 이름, 사용자 이름, 직접 적은 글은 넣지 않는다.
"""
import ctypes
import ctypes.wintypes as wt
import getpass
import os
import re
import sys

from . import config, win
from . import version as _version

LINES = 60              # 기록마다 끝에서 이만큼
_ROOT = r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|\\\\)"
_FILE = re.compile("(?<=\")%s[^\"\r\n<>|*?]*|%s[^'\"\r\n<>|*?]*" % (_ROOT, _ROOT))        # 큰따옴표로 묶인 경로에는 작은따옴표가 들어 있을 수 있다
_PROGRAM = re.compile(r"\[[^\[\]\r\n]*\.\w+\]", re.I)


def _user():
    try:
        return getpass.getuser()
    except Exception:
        return ""


def hide(text):
    """기록에서 누구의 PC인지 알 수 있는 것을 뺀다. 파일은 우리 것일 때만 이름을 남긴다."""
    def file(m):
        name = re.split(r"[\\/]", m.group())[-1]
        return "…\\" + name if name.lower().endswith((".py", ".pyd", ".dll")) else "…"
    text = _PROGRAM.sub("[…]", _FILE.sub(file, text))
    user = _user()
    return re.sub(r"(?<!\w)%s(?!\w)" % re.escape(user), "…", text, flags=re.I) if user else text


def _tail(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return hide("".join(f.readlines()[-LINES:]).strip())
    except OSError:
        return ""


class _Device(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("name", wt.WCHAR * 32), ("text", wt.WCHAR * 128), ("flags", wt.DWORD),
                ("id", wt.WCHAR * 128), ("key", wt.WCHAR * 128)]


def graphics():
    """그래픽 카드 이름들."""
    out, i = [], 0
    while True:
        d = _Device()
        d.cb = ctypes.sizeof(d)
        if not ctypes.windll.user32.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            return out
        i += 1
        if d.text and d.text not in out:
            out.append(d.text)


def settings(cfg):
    """처음 값과 다른 설정 "이름=값". 글이나 목록은 바꿨다는 것만."""
    out = []
    for key, first in config.DEFAULTS.items():
        v = cfg.get(key, first)
        if v == first or key == "salt":
            continue
        plain = isinstance(v, (bool, int, float)) or key in config.CHOICES or key.endswith("key")
        out.append("%s=%s" % (key, v if plain else "%d개" % len(v) if isinstance(v, (list, dict)) else "…"))
    return out


def text(cfg, screens, covers, gpu):
    """screens = [(너비, 높이, 배율)], covers = engine.snapshot_ex(), gpu = 하드웨어 가속을 쓰는지 한마디로."""
    v = sys.getwindowsversion()
    kinds = {}
    for c in covers:
        if not (c["special"] or c["lab"]):
            n = kinds.setdefault("닫힌 창" if c.get("closed") else "창" if c["kind"] == "window" else "모니터" if c["full_monitor"] else "영역", [0, 0])
            n[0] += 1
            n[1] += bool(c["enabled"])
    lines = ["창가리기 %s%s" % ("%s (%d)" % (_version.NAME, _version.BUILD) if _version.NAME else "개발용", " (관리자 권한)" if win.is_admin() else ""),
             "Windows %s (%d.%d.%d)" % (11 if v.build >= 22000 else v.major, v.major, v.minor, v.build),
             "그래픽: %s / 하드웨어 가속 %s" % (", ".join(graphics()) or "알 수 없음", gpu),
             "화면: " + ", ".join("%dx%d %d%%" % (w, h, round(s * 100)) for w, h, s in screens),
             "가릴 대상: " + (", ".join("%s %d개(켜짐 %d)" % (k, a, b) for k, (a, b) in kinds.items()) or "없음"),
             "바꾼 설정: " + (", ".join(settings(cfg)) or "없음")]
    for name, path in (("로그", config.LOG_PATH), ("업데이트 로그", os.path.join(config.UPDATE_DIR, "update.log")),
                       ("설치 로그", os.path.join(config.UPDATE_DIR, "install.log"))):
        t = _tail(path)
        if t:
            lines += ["", "[%s]" % name, t]
    return "\n".join(lines)
