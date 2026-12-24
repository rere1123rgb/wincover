# -*- coding: utf-8 -*-
"""웹에서 받기(Windows 의 WinHTTP). 암호화·인증서·프록시는 Windows 가 맡으므로 Windows 업데이트로 함께 고쳐진다."""
import ctypes
import ctypes.wintypes as wt
import threading
import urllib.parse

AGENT = "WinCover-updater"
SECURE_FAILURE = 12175          # 인증서나 암호화 방식이 맞지 않는다

AUTOMATIC_PROXY = 4             # Windows 의 프록시 설정을 따른다
FLAG_SECURE = 0x00800000
QUERY_LENGTH, QUERY_STATUS, QUERY_NUMBER = 5, 19, 0x20000000
OPTION_URL = 34

_lock = threading.Lock()
_api = None
_session = None         # 하나로 끝까지 쓴다(열 때마다 핸들이 하나씩 남는다)


class NetError(OSError):
    """code = WinHTTP 의 오류 번호."""

    def __init__(self, code):
        super().__init__("WinHTTP %d" % code)
        self.code = code


def _need(ok):
    if not ok:
        raise NetError(ctypes.get_last_error())
    return ok


def _load():
    global _api, _session
    if _api is None:
        w = ctypes.WinDLL("winhttp", use_last_error=True)
        H, S, D, P = ctypes.c_void_p, wt.LPCWSTR, wt.DWORD, ctypes.c_void_p
        for name, res, args in (
                ("Open", H, (S, D, S, S, D)), ("Connect", H, (H, S, wt.WORD, D)),
                ("OpenRequest", H, (H, S, S, S, S, P, D)), ("SetTimeouts", wt.BOOL, (H,) + (ctypes.c_int,) * 4),
                ("SendRequest", wt.BOOL, (H, S, D, P, D, D, ctypes.c_size_t)), ("ReceiveResponse", wt.BOOL, (H, P)),
                ("QueryHeaders", wt.BOOL, (H, D, S, P, P, P)), ("QueryOption", wt.BOOL, (H, D, P, P)),
                ("ReadData", wt.BOOL, (H, P, D, P)), ("CloseHandle", wt.BOOL, (H,))):
            f = getattr(w, "WinHttp" + name)
            f.restype, f.argtypes = res, args
        _session = _need(w.WinHttpOpen(AGENT, AUTOMATIC_PROXY, None, None, 0))
        _api = w
    return _api


class Response:
    """열어 둔 응답: status, url(넘겨진 뒤의 주소), left(남은 바이트, 모르면 None)."""

    def __init__(self, url, timeout, start=0):
        with _lock:
            self._w, self._handles = _load(), []
        try:
            self._send(urllib.parse.urlsplit(url), int(timeout * 1000), start)
            self.status, self.left, self.url = self._number(QUERY_STATUS), self._number(QUERY_LENGTH), self._address()
        except BaseException:
            self.close()
            raise

    def _keep(self, handle):
        self._handles.append(_need(handle))
        return handle

    def _send(self, u, ms, start):
        w, safe = self._w, u.scheme == "https"
        server = self._keep(w.WinHttpConnect(_session, u.hostname, u.port or (443 if safe else 80), 0))
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        self._req = self._keep(w.WinHttpOpenRequest(server, "GET", path, None, None, None, FLAG_SECURE if safe else 0))
        _need(w.WinHttpSetTimeouts(self._req, ms, ms, ms, ms))
        more = "Range: bytes=%d-" % start if start else None
        _need(w.WinHttpSendRequest(self._req, more, len(more or ""), None, 0, 0, 0))
        _need(w.WinHttpReceiveResponse(self._req, None))

    def _number(self, what):
        v, n = wt.DWORD(), wt.DWORD(4)
        ok = self._w.WinHttpQueryHeaders(self._req, what | QUERY_NUMBER, None, ctypes.byref(v), ctypes.byref(n), None)
        return v.value if ok else None

    def _address(self):
        b = ctypes.create_unicode_buffer(4096)
        n = wt.DWORD(ctypes.sizeof(b))
        _need(self._w.WinHttpQueryOption(self._req, OPTION_URL, b, ctypes.byref(n)))
        return b.value

    def read(self, size):
        """b"" 이면 다 받았거나(left 가 0) 끊긴 것이다."""
        b, n = ctypes.create_string_buffer(size), wt.DWORD()
        _need(self._w.WinHttpReadData(self._req, b, size, ctypes.byref(n)))
        if self.left is not None:
            self.left -= n.value
        return b.raw[:n.value]

    def close(self):
        while self._handles:
            self._w.WinHttpCloseHandle(self._handles.pop())

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
