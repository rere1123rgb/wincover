# -*- coding: utf-8 -*-
"""지금 방송·회의 중인지 알아내기.

방송 프로그램(OBS 등)은 켜져 있으면 방송 중으로 본다. 메신저·회의 프로그램·브라우저는 늘 켜 두는 것이라
마이크·카메라를 쓰거나 통화 소리가 이어지는 동안만 회의 중으로 본다.
- 마이크·카메라: Windows 가 작업 표시줄의 '마이크 사용 중' 표시에 쓰는 기록. 끝난 시각이 0 이면 쓰는 중이다.
- 통화 소리: 스피커로 소리를 내고 있는 프로그램 목록. 마이크가 없는 PC에서도 통화를 알아본다. 소리 내용은 읽지 않는다.
"""
import ctypes
import ctypes.wintypes as wt
import time
import uuid
import winreg

NAMES = {
    "obs64.exe": "OBS", "obs32.exe": "OBS", "prismlivestudio.exe": "프리즘", "streamlabs obs.exe": "Streamlabs",
    "xsplit.core.exe": "XSplit", "zoom.exe": "줌", "ms-teams.exe": "팀즈", "teams.exe": "팀즈", "webex.exe": "Webex",
    "discord.exe": "디스코드", "slack.exe": "슬랙", "chrome.exe": "크롬", "msedge.exe": "엣지", "whale.exe": "웨일",
    "firefox.exe": "파이어폭스", "kakaotalk.exe": "카카오톡", "skype.exe": "스카이프", "telegram.exe": "텔레그램",
    "line.exe": "라인", "brave.exe": "Brave", "opera.exe": "Opera", "vivaldi.exe": "Vivaldi",
}
DEFAULT = ["obs64.exe", "obs32.exe", "prismlivestudio.exe", "streamlabs obs.exe", "xsplit.core.exe",
           "zoom.exe", "ms-teams.exe", "teams.exe", "webex.exe", "discord.exe", "slack.exe",
           "chrome.exe", "msedge.exe", "whale.exe", "firefox.exe"]

# 늘 켜 두는 것들: 켜져 있다고 회의 중은 아니다
BROWSERS = {"chrome.exe", "msedge.exe", "whale.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
TALK = BROWSERS | {
    "zoom.exe", "ms-teams.exe", "teams.exe", "webex.exe", "ciscowebexstart.exe", "discord.exe", "discordptb.exe",
    "discordcanary.exe", "slack.exe", "kakaotalk.exe", "kakaowork.exe", "line.exe", "skype.exe", "telegram.exe",
    "whatsapp.exe", "whatsapp.root.exe", "signal.exe", "viber.exe", "wechat.exe", "weixin.exe", "qq.exe",
    "jandi.exe", "mattermost.exe", "element.exe", "guilded.exe", "ts3client_win64.exe", "teamspeak.exe", "mumble.exe"}
# 그 프로그램의 일부로 따로 도는 실행 파일. 앞의 것은 회의하는 동안에만 떠 있다.
ONLY_IN_MEETING = {"cpthost.exe": "zoom.exe"}
PARTS = dict(ONLY_IN_MEETING, **{"ms-teams_modulehost.exe": "ms-teams.exe", "ciscocollabhost.exe": "webex.exe",
                                 "atmgr.exe": "webex.exe", "webexmta.exe": "webex.exe"})
WEB_HOST = "msedgewebview2.exe"     # 여러 프로그램이 화면을 그릴 때 빌려 쓰는 것: 띄운 프로그램의 것으로 본다

SOUND_SEC = 6.0                     # 이보다 짧게 이어진 소리는 알림음으로 본다
SOUND_EVERY = 2.0                   # 소리는 이만큼에 한 번만 본다(다른 것보다 오래 걸린다)

_CONSENT = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
_DEVICES = ("microphone", "webcam", "graphicsCaptureProgrammatic", "graphicsCaptureWithoutBorder")


def is_talk(exe):
    """늘 켜 두는 메신저·회의 프로그램·브라우저인가(켜져 있는지가 아니라 통화 중인지를 본다)."""
    return exe in TALK


def name(exe):
    """화면에 보일 이름. 모르는 프로그램이면 빈 글."""
    return NAMES.get(exe, "")


def owners(apps, procs):
    """{프로세스 번호: 목록의 프로그램} — 메신저·회의 프로그램과 그 일부만. procs: [(실행 파일, 번호, 부모 번호)]"""
    talk = {a for a in apps if is_talk(a)}
    table = {pid: (exe, parent) for exe, pid, parent in procs}
    out = {}
    for pid, (exe, parent) in table.items():
        for _ in range(8):
            if exe != WEB_HOST or parent not in table:
                break
            exe, parent = table[parent]
        app = exe if exe in talk else PARTS.get(exe)
        if app in talk:
            out[pid] = app
    return out


def device_users():
    """{이름: 쓰기 시작한 시각} — 지금 마이크·카메라·화면 캡처를 쓰고 있다고 기록된 프로그램.
    이름은 경로의 \\ 를 # 로 바꾼 것(일반 프로그램) 또는 패키지 이름(스토어 앱). 모두 소문자."""
    out = {}
    for dev in _DEVICES:
        for sub in (dev, dev + r"\NonPackaged"):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _CONSENT + "\\" + sub) as k:
                    for i in range(winreg.QueryInfoKey(k)[0]):
                        who = winreg.EnumKey(k, i)
                        try:
                            with winreg.OpenKey(k, who) as e:
                                start = winreg.QueryValueEx(e, "LastUsedTimeStart")[0]
                                stop = winreg.QueryValueEx(e, "LastUsedTimeStop")[0]
                        except OSError:         # 쓴 적 없는 프로그램
                            continue
                        if isinstance(start, int) and start > 0 and stop == 0:
                            out[who.lower()] = max(start, out.get(who.lower(), 0))
            except OSError:
                continue
    return out


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wt.HANDLE
_k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_k32.CloseHandle.argtypes = [wt.HANDLE]
_k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]
_k32.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(ctypes.c_ulonglong)] * 4
try:
    _family = _k32.GetPackageFamilyName
    _family.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_uint32), wt.LPWSTR]
except AttributeError:
    _family = None


def process_keys(pid):
    """({기록에 적히는 이름들}, 켜진 시각). 볼 수 없는 프로세스면 (빈 집합, 0)."""
    h = _k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return set(), 0
    try:
        keys = set()
        buf, n = ctypes.create_unicode_buffer(1024), wt.DWORD(1024)
        if _k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            keys.add(buf.value.replace("\\", "#").lower())
        if _family:
            fam, m = ctypes.create_unicode_buffer(256), ctypes.c_uint32(256)
            if _family(h, ctypes.byref(m), fam) == 0:
                keys.add(fam.value.lower())
        t = [ctypes.c_ulonglong() for _ in range(4)]
        ok = _k32.GetProcessTimes(h, *[ctypes.byref(x) for x in t])
        return keys, t[0].value if ok else 0
    finally:
        _k32.CloseHandle(h)


# ------------------------------------------------- 소리를 내고 있는 프로그램(Core Audio)
class _GUID(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


def _guid(s):
    return _GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


_P, _PP = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)
_ENUMERATOR = _guid("BCDE0395-E52F-467C-8E3D-C4579291692E")
_I_ENUMERATOR = _guid("A95664D2-9614-4F35-A746-DE8DB63617E6")
_I_MANAGER = _guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")
_I_CONTROL2 = _guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")


def _call(p, index, *args, types=()):
    table = ctypes.cast(ctypes.cast(p, _PP)[0], _PP)
    r = ctypes.WINFUNCTYPE(ctypes.c_long, _P, *types)(table[index])(p, *args)
    if r < 0:
        raise OSError("audio 0x%08x" % (r & 0xFFFFFFFF))


def sounding_pids():
    """스피커로 소리를 내고 있는 프로세스 번호들. 소리 장치가 없거나 읽지 못하면 빈 집합."""
    out, held = set(), []

    def ask(p, index, *args, types=()):
        """인터페이스 하나를 돌려받는 호출. 다 쓰면 아래에서 한꺼번에 놓는다."""
        q = _P()
        _call(p, index, *args, ctypes.byref(q), types=tuple(types) + (_PP,))
        held.append(q)
        return q

    def number(p, index, kind):
        v = kind()
        _call(p, index, ctypes.byref(v), types=(ctypes.POINTER(kind),))
        return v.value

    try:
        en = _P()
        if ctypes.OleDLL("ole32").CoCreateInstance(ctypes.byref(_ENUMERATOR), None, 23,
                                                   ctypes.byref(_I_ENUMERATOR), ctypes.byref(en)) < 0:
            return out
        held.append(en)
        devices = ask(en, 3, 0, 1, types=(ctypes.c_int, wt.DWORD))              # 켜져 있는 스피커들
        for i in range(number(devices, 3, wt.UINT)):
            try:
                dev = ask(devices, 4, i, types=(wt.UINT,))
                manager = ask(dev, 3, ctypes.byref(_I_MANAGER), 23, None,
                              types=(ctypes.POINTER(_GUID), wt.DWORD, _P))
                sessions = ask(manager, 5)
                for j in range(number(sessions, 3, ctypes.c_int)):
                    s = ask(sessions, 4, j, types=(ctypes.c_int,))
                    if number(s, 3, ctypes.c_int) == 1:                         # 소리가 나가는 중
                        s2 = ask(s, 0, ctypes.byref(_I_CONTROL2), types=(ctypes.POINTER(_GUID),))
                        out.add(number(s2, 14, wt.DWORD))
            except OSError:         # 막 뽑힌 장치 등: 나머지는 계속 본다
                continue
    except OSError:
        pass
    finally:
        for p in reversed(held):
            if p:
                ctypes.WINFUNCTYPE(ctypes.c_ulong, _P)(ctypes.cast(ctypes.cast(p, _PP)[0], _PP)[2])(p)
    return out


class Watcher:
    """1초쯤마다 check() 를 부른다. 한 스레드에서만 쓰고, 끝나면 close()."""

    def __init__(self):
        self._sound = {}        # 프로그램 -> 소리가 이어지기 시작한 시각
        self._heard = -SOUND_EVERY
        try:
            self._com = ctypes.WinDLL("ole32").CoInitializeEx(None, 0) >= 0
        except OSError:
            self._com = False

    def close(self):
        if self._com:
            ctypes.WinDLL("ole32").CoUninitialize()
            self._com = False

    def check(self, apps, procs, now=None):
        """지금 방송·회의에 쓰이고 있는 프로그램(apps 중 하나)의 실행 파일 이름. 없으면 ''."""
        now = time.monotonic() if now is None else now
        running = {p[0] for p in procs}
        for a in sorted(apps):
            if a in running and not is_talk(a):
                return a
        owner = owners(apps, procs)
        if not owner:
            return ""
        for exe, pid, _ in procs:
            if exe in ONLY_IN_MEETING and pid in owner:
                return owner[pid]
        users = device_users()
        if users:
            for pid, app in owner.items():
                keys, born = process_keys(pid)
                # 켜지기 전에 쓰기 시작한 기록은 PC가 갑자기 꺼져서 남은 것이다
                if any(users.get(k, -1) >= born for k in keys):
                    return app
        callers = {p: a for p, a in owner.items() if a not in BROWSERS}         # 브라우저 소리는 보통 동영상이다
        if callers and now - self._heard >= SOUND_EVERY:
            self._heard = now
            self._sound = {callers[p]: self._sound.get(callers[p], now) for p in sounding_pids() if p in callers}
        for a, since in sorted(self._sound.items()):
            if now - since >= SOUND_SEC:
                return a
        return ""
