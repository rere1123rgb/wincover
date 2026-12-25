# -*- coding: utf-8 -*-
"""닫힌 창이 다시 열렸을 때 알아보기.

어느 프로그램의 어떤 제목이었는지로 알아본다. 제목은 개인 정보일 수 있어서, 이 PC에만 있는 값(salt)을 섞어 되돌릴 수 없게
바꾼 표시로만 지닌다. 제목이 자주 바뀌는 창(브라우저, 메신저, 재생기 등)은 제목이 달라도 프로그램이 같으면 PROGRAM 으로 알려 준다."""
import hashlib
import os
import re

LAST, TITLE, PROGRAM = 3, 2, 1      # 알아본 까닭(클수록 확실하다): 마지막 제목 / 그 전의 제목 / 프로그램만
MANY = 5                            # 제목이 이만큼 있었으면 자주 바뀌는 창
BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe", "arc.exe", "librewolf.exe",
            "waterfox.exe", "iexplore.exe"}
# 창 하나에서 보는 것이 바뀔 때마다 제목도 바뀌는 프로그램
FLOWS = {"discord.exe", "discordptb.exe", "discordcanary.exe", "slack.exe", "ms-teams.exe", "teams.exe", "telegram.exe", "signal.exe", "whatsapp.exe",
         "whatsapp.root.exe", "mattermost.exe", "notion.exe", "obsidian.exe", "onenote.exe", "outlook.exe", "olk.exe", "thunderbird.exe", "spotify.exe",
         "code.exe", "cursor.exe", "devenv.exe", "idea64.exe", "pycharm64.exe", "potplayermini64.exe", "potplayermini.exe", "gom.exe", "kmplayer64.exe",
         "vlc.exe"}
# 문서나 대화마다 창이 따로인 프로그램: 제목이 다르면 다른 창이다
DOCS = {"excel.exe", "winword.exe", "powerpnt.exe", "hwp.exe", "hword.exe", "hcell.exe", "hshow.exe", "hpdf.exe", "wordpad.exe", "mspaint.exe",
        "acrobat.exe", "acrord32.exe", "foxitpdfreader.exe", "alpdf.exe", "sumatrapdf.exe", "kakaotalk.exe", "line.exe"}
NEW_TABS = {"새 탭", "새 시크릿 탭", "새 inprivate 탭", "새 사생활 보호 탭", "시작", "시작 페이지", "new tab", "new incognito tab",
            "new inprivate tab", "new private tab", "start page", "speed dial", "about:blank"}     # 어느 창이든 처음에는 이렇다

_HIDDEN = re.compile("[\u200b-\u200f\u2060\ufeff]")
_FRONT = re.compile(r"^(?:[(\[]\d+\+?[)\]]|[*●•])\s*(?=\S)")        # 안 읽은 수, 저장하지 않았다는 표시
_PAGES = re.compile(r" 외 페이지 \d+개| and \d+ more pages?")
_PARTS = re.compile(r"\s[-–—|]\s")
_MARK = re.compile("[0-9a-f]{16}")


def flows(exe):
    """창 하나에서 보는 것이 바뀔 때마다 제목도 바뀌는 프로그램인가."""
    return exe in BROWSERS or exe in FLOWS


def plain(title):
    """제목에서 그때그때 붙었다 떨어지는 것을 뺀다."""
    t, was = " ".join(_HIDDEN.sub("", title).split()), None
    while t != was:
        t, was = _FRONT.sub("", t), t
    return re.sub(r"\s\*$", "", _PAGES.sub("", t))


class Trace:
    """가린 창 하나의 자취."""

    def __init__(self, salt, state=None, path=""):
        d = state or {}
        self.salt = bytes.fromhex(salt)
        self.path = path or d.get("path", "")       # 실행 파일
        self.first = d.get("first", "")             # 처음 가렸을 때의 제목
        self.marks = list(d.get("marks", ()))       # 서로 다른 제목들. 마지막에 본 것이 맨 뒤
        self.tail = d.get("tail")                   # 제목의 끝부분(대개 프로그램 이름). "" = 그것도 바뀐다

    def state(self):
        return {"path": self.path, "first": self.first, "marks": list(self.marks), "tail": self.tail}

    @property
    def exe(self):
        return os.path.basename(self.path).lower()

    @property
    def many(self):
        """제목이 자주 바뀌는 창인가."""
        return flows(self.exe) or len(self.marks) >= MANY

    def _mark(self, text):
        return hashlib.blake2b(("%s\n%s" % (self.exe, text)).encode("utf-8", "surrogatepass"), key=self.salt, digest_size=8).hexdigest()

    def see(self, title):
        """지금의 제목을 적어 둔다. 달라졌으면 True."""
        title = plain(title)
        m = self._mark(title)
        if not title or self.marks and self.marks[-1] == m:
            return False
        end = self._mark(_PARTS.split(title)[-1])
        self.tail = end if self.tail in (None, end) else ""
        self.first = self.first or m
        self.marks = ([x for x in self.marks if x != m] + [m])[-MANY:]
        return True

    def fits(self, exes, title):
        """프로그램이 exes(소문자 파일 이름들)이고 제목이 title 인 창이 이 창인가: LAST / TITLE / PROGRAM / 0(아니다)."""
        title = plain(title)
        if not title or not self.marks or self.exe not in exes:
            return 0
        m, parts = self._mark(title), _PARTS.split(title)
        if m in (self.first, *(self.marks[-2:] if self.many else self.marks)) and not (
                self.exe in BROWSERS and parts[0].lower() in NEW_TABS):
            return LAST if m == self.marks[-1] else TITLE
        return PROGRAM if self.many and self.tail in ("", self._mark(parts[-1])) else 0


def here(salt):
    """이 PC의 표시인지 견줄 값. 이것으로는 salt 를 알 수 없다."""
    return hashlib.blake2b(b"here", key=bytes.fromhex(salt), digest_size=8).hexdigest() if salt else ""


def fit(d):
    """저장해 둔 자취를 읽을 때. 쓸 수 없으면 None."""
    if not isinstance(d, dict) or not isinstance(d.get("path"), str) or not isinstance(d.get("marks"), list):
        return None
    marks = [m for m in d["marks"] if isinstance(m, str) and _MARK.fullmatch(m)][-MANY:]
    if not marks or not os.path.basename(d["path"]):
        return None
    first, tail = ((v if isinstance(v, str) and _MARK.fullmatch(v) else "") for v in (d.get("first"), d.get("tail")))
    return {"path": d["path"], "first": first or marks[0], "marks": marks, "tail": tail}
