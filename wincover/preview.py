# -*- coding: utf-8 -*-
"""공유 화면 미리보기: 캡처·녹화·화면 공유 프로그램이 보게 될 화면을 작게 보여 준다.

화면 DC 에서 GDI 로 읽으면 '캡처에서 제외' 표시를 한 창은 빠지고, 캡처 프로그램이 보는 것과
같은 모습이 된다. 이 창 자신은 SetWindowDisplayAffinity 로 캡처에서 빼서 스스로 찍히지 않는다.
"""
import ctypes
import time
from ctypes import wintypes as wt

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QComboBox, QSizePolicy, QVBoxLayout, QWidget

from . import config
from .controls import label
from .theme import px

WDA_EXCLUDEFROMCAPTURE = 0x11
SRCCOPY, CAPTUREBLT, HALFTONE = 0x00CC0020, 0x40000000, 4
INTERVAL_MS = 200
MAX_W = 1920

_user32 = ctypes.windll.user32
_gdi32 = ctypes.windll.gdi32
_user32.GetDC.restype = wt.HDC
_user32.GetDC.argtypes = [wt.HWND]
_user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
_user32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
_gdi32.CreateCompatibleDC.restype = wt.HDC
_gdi32.CreateCompatibleDC.argtypes = [wt.HDC]
_gdi32.CreateDIBSection.restype = wt.HBITMAP
_gdi32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
_gdi32.SelectObject.restype = wt.HGDIOBJ
_gdi32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
_gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [wt.HDC]
_gdi32.SetStretchBltMode.argtypes = [wt.HDC, ctypes.c_int]
_gdi32.SetBrushOrgEx.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
_gdi32.StretchBlt.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              wt.DWORD]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                ("biClrImportant", wt.DWORD)]


def grab_screen(rect, out_w, out_h):
    """화면의 rect=(x, y, w, h)(물리 픽셀)를 out_w x out_h 로 줄여 읽는다. 실패하면 None.
    CAPTUREBLT 를 켜야 레이어드 창(우리 가림막)도 담긴다."""
    x, y, w, h = [int(v) for v in rect]
    out_w, out_h = max(1, int(out_w)), max(1, int(out_h))
    if w <= 0 or h <= 0:
        return None
    sdc = _user32.GetDC(None)
    if not sdc:
        return None
    mdc = hbm = old = None
    try:
        mdc = _gdi32.CreateCompatibleDC(sdc)
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth, bmi.biHeight = out_w, -out_h       # 위에서 아래로
        bmi.biPlanes, bmi.biBitCount = 1, 32
        bits = ctypes.c_void_p()
        hbm = _gdi32.CreateDIBSection(sdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
        if not mdc or not hbm or not bits.value:
            return None
        old = _gdi32.SelectObject(mdc, hbm)
        _gdi32.SetStretchBltMode(mdc, HALFTONE)
        _gdi32.SetBrushOrgEx(mdc, 0, 0, None)
        if not _gdi32.StretchBlt(mdc, 0, 0, out_w, out_h, sdc, x, y, w, h, SRCCOPY | CAPTUREBLT):
            return None
        data = ctypes.string_at(bits.value, out_w * out_h * 4)
        return QImage(data, out_w, out_h, out_w * 4, QImage.Format_RGB32).copy()
    finally:
        if old:
            _gdi32.SelectObject(mdc, old)
        if hbm:
            _gdi32.DeleteObject(hbm)
        if mdc:
            _gdi32.DeleteDC(mdc)
        _user32.ReleaseDC(None, sdc)


def exclude_from_capture(widget, exclude=True):
    """이 창이 캡처·녹화·공유 화면에 나오지 않게 한다(exclude=False 면 되돌림). 되면 True."""
    try:
        return bool(_user32.SetWindowDisplayAffinity(int(widget.winId()),
                                                     WDA_EXCLUDEFROMCAPTURE if exclude else 0))
    except Exception:
        return False


def window_rect_phys(widget):
    r = wt.RECT()
    try:
        if _user32.GetWindowRect(int(widget.winId()), ctypes.byref(r)):
            return r.left, r.top, r.right - r.left, r.bottom - r.top
    except Exception:
        pass
    return None


class _Canvas(QWidget):
    def __init__(self):
        super().__init__()
        self.img = None
        self.msg = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(px(160), px(90))

    def set_image(self, img, msg=""):
        self.img, self.msg = img, msg
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), px(9), px(9))
        p.fillPath(path, QColor(24, 24, 28))
        p.setClipPath(path)
        if self.img is not None and not self.img.isNull():
            dpr = self.devicePixelRatioF()
            sz = self.img.size() / dpr
            box = QRect(0, 0, int(sz.width()), int(sz.height()))
            box.moveCenter(self.rect().center())
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(box, self.img)
        elif self.msg:
            p.setPen(QColor(200, 200, 205))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.msg)


class PreviewWindow(QWidget):
    """monitors: () -> [(번호, (x,y,w,h), 주 모니터?)],  grab: (rect, w, h) -> QImage|None"""

    def __init__(self, monitors, grab=grab_screen, parent=None, remote=lambda: False):
        super().__init__(parent)
        self._monitors, self._grab = monitors, grab
        self._looked = 0.0          # 모니터 목록을 마지막으로 본 때
        self._remote = remote        # 원격 접속으로 쓰는 중이면 이 창도 원격 화면에 보여야 한다
        self._list = []
        self.setWindowTitle("공유 화면 미리보기")
        self.setAttribute(Qt.WA_DeleteOnClose, False)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(px(12), px(12), px(12), px(10))
        lay.setSpacing(px(8))
        self.combo = QComboBox()
        self.combo.setAccessibleName("모니터")
        self.combo.setFocusPolicy(Qt.TabFocus)
        self.combo.currentIndexChanged.connect(lambda _i: self._tick())
        lay.addWidget(self.combo)
        self.canvas = _Canvas()
        lay.addWidget(self.canvas, 1)
        self.note = label("", "note", wrap=True)
        lay.addWidget(self.note)
        self.setMinimumSize(px(320), px(250))
        self.timer = QTimer(self, interval=INTERVAL_MS)
        self.timer.timeout.connect(self._tick)
        self.excluded = False
        self._remote_was = False

    def fit_to(self, avail):
        """처음 크기·위치: 작업 영역의 일부, 오른쪽 아래."""
        w = max(self.minimumWidth(), int(avail.width() * 0.3))
        h = max(self.minimumHeight(), int(w * 0.62) + self.fontMetrics().height() * 4)
        self.resize(min(w, avail.width()), min(h, avail.height()))
        self.move(avail.right() - self.width() - 12, avail.bottom() - self.height() - 12)
        self._avail = avail
        QTimer.singleShot(0, self._keep_inside)    # 제목 줄·테두리 크기는 보인 뒤에야 알 수 있다

    def _keep_inside(self):
        """제목 줄·테두리까지 포함한 바깥 크기가 작업 영역 안에 다 들어오게 옮기고, 넘치면 줄인다."""
        avail = getattr(self, "_avail", None)
        if avail is None or not self.isVisible():
            return
        fr = self.frameGeometry()
        extra_w = fr.width() - self.width()
        extra_h = fr.height() - self.height()
        if fr.width() > avail.width() or fr.height() > avail.height():
            self.resize(min(self.width(), avail.width() - extra_w),
                        min(self.height(), avail.height() - extra_h))
            fr = self.frameGeometry()
        x = min(max(fr.left(), avail.left()), avail.right() - fr.width() + 1)
        y = min(max(fr.top(), avail.top()), avail.bottom() - fr.height() + 1)
        if (x, y) != (fr.left(), fr.top()):
            self.move(x, y)

    # ---- 모니터 목록
    def _check_monitors(self):
        """띄워 둔 사이에 모니터나 해상도가 바뀌었으면 목록을 새로 읽는다."""
        if time.monotonic() - self._looked > 1:
            self._looked = time.monotonic()
            if list(self._monitors()) != self._list:
                self._reload_monitors()

    def _reload_monitors(self):
        try:
            self._list = list(self._monitors())
        except Exception:
            self._list = []
        cur = self.combo.currentData()
        self.combo.blockSignals(True)
        self.combo.clear()
        for no, rect, prim in self._list:
            self.combo.addItem("모니터 %d%s  (%d x %d)" % (no, " (주)" if prim else "",
                                                          rect[2], rect[3]), no)
        i = self.combo.findData(cur)
        self.combo.setCurrentIndex(i if i >= 0 else 0)
        self.combo.blockSignals(False)
        self.combo.setVisible(len(self._list) > 1)

    def _current_rect(self):
        no = self.combo.currentData()
        for n, rect, _p in self._list:
            if n == no:
                return rect
        return self._list[0][1] if self._list else None

    # ---- 그리기
    def _tick(self):
        if not self.isVisible() or self.isMinimized():
            return
        if bool(self._remote()) != self._remote_was:    # 띄워 둔 사이에 원격 접속이 시작·종료됨
            self._apply_remote()
        self._check_monitors()
        rect = self._current_rect()
        if not rect or rect[2] <= 0 or rect[3] <= 0:
            self.canvas.set_image(None, "모니터를 찾지 못했어요")
            return
        dpr = self.canvas.devicePixelRatioF()
        cw, ch = self.canvas.width() * dpr, self.canvas.height() * dpr
        k = min(cw / rect[2], ch / rect[3], MAX_W / rect[2])
        ow, oh = max(1, int(rect[2] * k)), max(1, int(rect[3] * k))
        try:
            img = self._grab(rect, ow, oh)
        except Exception as e:
            config.log("preview grab error: %r" % (e,))
            img = None
        if img is not None and not self.excluded:
            # 원격 접속용: 이 창이 캡처에 보이므로, 미리보기 속 이 창 자리는 회색으로 덮는다
            # (안 그러면 미리보기 안에 미리보기가 끝없이 겹쳐 보인다)
            me = window_rect_phys(self)
            if me:
                sx, sy = img.width() / rect[2], img.height() / rect[3]
                p = QPainter(img)
                p.fillRect(QRect(int((me[0] - rect[0]) * sx), int((me[1] - rect[1]) * sy),
                                 int(me[2] * sx) + 1, int(me[3] * sy) + 1), QColor(70, 70, 76))
                p.end()
        if img is not None:
            img.setDevicePixelRatio(dpr)
        self.canvas.set_image(img, "" if img is not None else "화면을 읽지 못했어요")

    def _run(self, on):
        if on and self.isVisible() and not self.isMinimized():
            self._tick()
            self.timer.start()
        else:
            self.timer.stop()

    def _apply_remote(self):
        """원격으로 보는 중이면 이 창도 캡처에 넣는다(안 그러면 원격 화면에서 이 창이 안 보인다)."""
        remote = self._remote_was = bool(self._remote())
        ok = exclude_from_capture(self, not remote)     # 창이 다시 만들어져도 매번 건다
        self.excluded = ok and not remote
        self.note.setText("캡처·녹화·화면 공유에서 상대방에게 보이는 모습이에요.\n" +
                          ("원격으로 접속 중이라 이 미리보기 창(회색 부분)도 함께 공유돼요." if remote else "이 미리보기 창은 공유되지 않아요."))

    def showEvent(self, ev):
        super().showEvent(ev)
        self._apply_remote()
        self._reload_monitors()
        self._run(True)

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self.timer.stop()

    def changeEvent(self, ev):
        super().changeEvent(ev)
        if ev.type() == ev.Type.WindowStateChange:
            self._run(True) if not self.isMinimized() else self.timer.stop()

    def closeEvent(self, ev):
        self.timer.stop()
        super().closeEvent(ev)
