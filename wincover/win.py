# -*- coding: utf-8 -*-
"""여러 곳에서 쓰는 작은 Windows 물음."""
import ctypes
import ctypes.wintypes as wt
import uuid

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_user32.GetWindowDisplayAffinity.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def window_affinity(hwnd):
    """이 창이 캡처에 어떻게 나오는가: 0 = 그대로, 0x1 = 까맣게, 0x11 = 아예 빠짐, None = 모름."""
    v = wt.DWORD(0)
    if _user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(v)):
        return v.value
    return None


def is_admin():
    """지금 관리자 권한으로 실행 중인가."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ------------------------------------------------------------------ Windows 셸(COM)
def _guid(text):
    return (ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le)


class _Com:
    """COM 개체 하나. call(번호, 인자 종류들, 인자들): 그 번호의 함수를 부른다. 안 되면 OSError."""

    def __init__(self, p):
        self.p, self.table = p, ctypes.cast(p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

    def call(self, no, types=(), *args):
        ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(self.table[no])(self.p, *args)

    def other(self, iid):
        p = ctypes.c_void_p()
        self.call(0, (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)), _guid(iid), ctypes.byref(p))
        return _Com(p)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(self.table[2])(self.p)      # Release


# ---- 작업 표시줄이 창이나 바로 가기에서 보는 값(속성 저장소)
class _Key(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("no", wt.DWORD)]


class _Value(ctypes.Structure):         # PROPVARIANT. 비우기 = VT_EMPTY, 글 = VT_LPWSTR
    _fields_ = [("type", wt.WORD), ("_", wt.WORD * 3), ("text", wt.LPCWSTR), ("__", ctypes.c_void_p)]


_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"     # IPropertyStore


def _put(store, *values):
    for no, text in values:             # AppUserModel 의 값들. 5 = 묶는 단위(ID)
        store.call(6, (ctypes.POINTER(_Key), ctypes.POINTER(_Value)),
                   _Key(_guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), no), _Value(type=31 if text else 0, text=text or None))
    store.call(7)           # Commit


def set_taskbar(hwnd, app_id="", command="", icon="", name=""):
    """작업 표시줄이 이 창을 어느 프로그램으로 볼지: 묶는 단위, 고정했을 때 켤 명령, 아이콘(파일,번호), 이름.
    모두 비우면 실행 파일을 따른다."""
    p = ctypes.c_void_p()
    ctypes.windll.shell32.SHGetPropertyStoreForWindow(wt.HWND(hwnd), _guid(_STORE), ctypes.byref(p))
    if not p:
        return False
    with _Com(p) as store:
        _put(store, (5, app_id), (3, icon), (2, command), (4, name))
    return True


def taskbar_unit(hwnd):
    """이 창에 따로 정해 둔 묶는 단위. 없으면 빈 글."""
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    p, v = ctypes.c_void_p(), _Value()
    ctypes.windll.shell32.SHGetPropertyStoreForWindow(wt.HWND(hwnd), _guid(_STORE), ctypes.byref(p))
    if not p:
        return ""
    with _Com(p) as store:
        store.call(5, (ctypes.POINTER(_Key), ctypes.POINTER(_Value)), _Key(_guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"), 5), ctypes.byref(v))
        text = v.text if v.type == 31 else ""
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(v))
    return text or ""


# ---- 바로 가기(.lnk)
def _shell_link():
    ole, p = ctypes.windll.ole32, ctypes.c_void_p()
    ole.CoInitializeEx(None, 2)         # 화면 스레드에서는 이미 되어 있다. 다른 스레드에서도 쓸 수 있게
    ole.CoCreateInstance(_guid("00021401-0000-0000-C000-000000000046"), None, 1,
                         _guid("000214F9-0000-0000-C000-000000000046"), ctypes.byref(p))
    if not p:
        raise OSError("no shell link")
    return _Com(p)


_FILE = "0000010B-0000-0000-C000-000000000046"      # IPersistFile


def write_shortcut(path, target, args="", folder="", icon="", text="", app_id=""):
    """바로 가기를 만든다. icon = 아이콘이 든 파일(빈칸이면 target 의 것), app_id = 창과 같은 '묶는 단위'. 못 만들면 OSError."""
    with _shell_link() as k:
        for no, v in ((20, target), (11, args), (9, folder), (7, text)):
            k.call(no, (wt.LPCWSTR,), v)
        k.call(17, (wt.LPCWSTR, ctypes.c_int), icon or target, 0)
        with k.other(_STORE) as store:
            _put(store, (5, app_id))
        with k.other(_FILE) as f:
            f.call(6, (wt.LPCWSTR, wt.BOOL), path, True)


def read_shortcut(path):
    """바로 가기의 (가리키는 파일, 인자, 아이콘 파일). 못 읽으면 OSError."""
    with _shell_link() as k:
        with k.other(_FILE) as f:
            f.call(5, (wt.LPCWSTR, wt.DWORD), path, 0)
        a, b, c = (ctypes.create_unicode_buffer(1024) for _ in range(3))
        k.call(3, (wt.LPWSTR, ctypes.c_int, ctypes.c_void_p, wt.DWORD), a, 1024, None, 0)
        k.call(10, (wt.LPWSTR, ctypes.c_int), b, 1024)
        k.call(16, (wt.LPWSTR, ctypes.c_int, ctypes.c_void_p), c, 1024, ctypes.byref(ctypes.c_int()))
        return a.value, b.value, c.value


# ---- 설치된 앱의 아이콘
class _Bitmap(ctypes.Structure):        # BITMAPINFOHEADER
    _fields_ = [("size", wt.DWORD), ("w", wt.LONG), ("h", wt.LONG), ("planes", wt.WORD), ("bits", wt.WORD), ("_", wt.DWORD * 6)]


def app_picture(name, n):
    """시작 메뉴에 보이는 앱(AppUserModelID)의 아이콘: n×n 화소의 BGRA(색에 투명도를 곱하지 않은 것). 없으면 None."""
    gdi, p, h = ctypes.windll.gdi32, ctypes.c_void_p(), wt.HBITMAP()
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    try:
        ctypes.windll.shell32.SHCreateItemFromParsingName("shell:AppsFolder\\" + name, None,
                                                          _guid("BCC18B79-BA16-442F-80C4-8A59C30C463B"), ctypes.byref(p))
        if not p:
            return None
        with _Com(p) as item:           # IShellItemImageFactory.GetImage, 4 = 아이콘만
            item.call(3, (wt.SIZE, ctypes.c_int, ctypes.POINTER(wt.HBITMAP)), wt.SIZE(n, n), 4, ctypes.byref(h))
    except OSError:
        return None
    gdi.CreateCompatibleDC.restype = wt.HDC
    dc, out = wt.HDC(gdi.CreateCompatibleDC(None)), ctypes.create_string_buffer(n * n * 4)
    info = _Bitmap(ctypes.sizeof(_Bitmap), n, -n, 1, 32)        # 높이가 음수면 위에서부터
    ok = gdi.GetDIBits(dc, h, 0, n, out, ctypes.byref(info), 0) == n
    gdi.DeleteDC(dc)
    gdi.DeleteObject(h)
    return out.raw if ok else None
