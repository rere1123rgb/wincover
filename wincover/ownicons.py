# -*- coding: utf-8 -*-
"""창가리기 아이콘과, 그 대신 쓸 아이콘(목록은 iconset): 직접 그린 것, Windows 에 든 것, 사용자가 고른 파일의 것.

그림은 QImage 로 주고받는다.
"""
import ctypes
import ctypes.wintypes as wt
import functools
import os
import struct
import threading

from PySide6.QtCore import QBuffer, QByteArray, QFileInfo, QIODevice, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QImageReader, QPainter, QPixmap

from PIL import Image

from . import iconart, icondraw, iconset, win
from .config import asset_path
from .icondraw import dot  # noqa: F401

SIZES = (16, 20, 24, 32, 40, 48, 64, 256)
FILE_TYPES = "*.exe *.dll *.lnk *.ico *.png *.jpg *.jpeg *.bmp *.webp"


def faded(im):
    """트레이에서 '꺼짐': 색을 빼고 옅은 회색 쪽으로(밝은 작업 표시줄에서도 어두운 곳에서도 보이게)."""
    im = im.convertToFormat(QImage.Format_ARGB32)
    gray = im.convertToFormat(QImage.Format_Grayscale8).convertToFormat(QImage.Format_ARGB32)
    gray.setAlphaChannel(im.convertToFormat(QImage.Format_Alpha8))
    out = QImage(im.size(), QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setOpacity(.72)
    p.drawImage(0, 0, gray)
    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    p.fillRect(out.rect(), QColor(150, 156, 166, 150))
    p.end()
    return out


# ------------------------------------------------------------------ QIcon 으로
def to_icon(images):
    ic = QIcon()
    for im in images:
        ic.addPixmap(QPixmap.fromImage(im))
    return ic


@functools.lru_cache(None)
def make_icon(on, kind="app"):
    """창가리기 아이콘. 켜짐=파랑(또는 고른 색), 꺼짐=회색. 여러 크기를 한 QIcon 에 담는다."""
    if on and kind != "app":
        return to_icon([icondraw.draw(kind, n) for n in SIZES])
    sizes = (16, 20, 24, 32, 48, 64, 128, 256)
    try:
        with Image.open(asset_path("assets/" + ("wincover.ico" if on else "wincover_off.ico"))) as f:       # iconart 로 그려 둔 것
            ims = [f.ico.getimage((n, n)).convert("RGBA") for n in sizes]
    except OSError:
        ims = [iconart.draw(n, on) for n in sizes]          # 그리는 데는 0.2초가 걸린다
    return to_icon([QImage(im.tobytes("raw", "BGRA"), *im.size, im.width * 4, QImage.Format_ARGB32).copy() for im in ims])


# ------------------------------------------------------------------ 파일에서
_SHGFI_ICONLOCATION = 0x1000


class _FileInfo(ctypes.Structure):
    _fields_ = [("hIcon", wt.HICON), ("iIcon", ctypes.c_int), ("attrs", wt.DWORD), ("name", wt.WCHAR * 260), ("type", wt.WCHAR * 80)]


def _sources(path):
    """아이콘이 들어 있을 (파일, 번호)들. 바로 가기는 따로 정한 아이콘이 먼저고, 없으면 가리키는 프로그램의 것."""
    if not path.lower().endswith(".lnk"):
        return [(path, 0)]
    info, shell = _FileInfo(), ctypes.windll.shell32
    shell.SHGetFileInfoW.argtypes = [wt.LPCWSTR, wt.DWORD, ctypes.c_void_p, wt.UINT, wt.UINT]
    shell.SHGetFileInfoW.restype = ctypes.c_size_t
    shell.SHGetFileInfoW(path, 0, ctypes.byref(info), ctypes.sizeof(info), _SHGFI_ICONLOCATION)
    return [s for s in ((os.path.expandvars(info.name), info.iIcon), (QFileInfo(path).symLinkTarget(), 0)) if s[0]]


def _extract(path, index, n):
    """실행 파일·아이콘 파일에 든 아이콘을 n 화소로."""
    user = ctypes.windll.user32
    user.PrivateExtractIconsW.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.POINTER(wt.HICON),
                                          ctypes.POINTER(wt.UINT), wt.UINT, wt.UINT]
    user.DestroyIcon.argtypes = [wt.HICON]
    h, i = wt.HICON(), wt.UINT()
    if user.PrivateExtractIconsW(path, index, n, n, ctypes.byref(h), ctypes.byref(i), 1, 0) != 1 or not h.value:
        return None
    im = QImage.fromHICON(h.value)
    user.DestroyIcon(h)
    return None if im.isNull() else im


def _picture(path):
    """그림 파일. 정사각형이 아니면 투명한 바탕 가운데에 놓는다."""
    rd = QImageReader(path)
    rd.setAutoTransform(True)
    size = rd.size()
    if size.isValid() and max(size.width(), size.height()) > 512:
        rd.setScaledSize(size.scaled(512, 512, Qt.KeepAspectRatio))
    im = rd.read()
    if im.isNull():
        return None
    n = max(im.width(), im.height())
    out = QImage(n, n, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.drawImage((n - im.width()) // 2, (n - im.height()) // 2, im)
    p.end()
    return out


# ------------------------------------------------------------------ Windows 에 든 아이콘
_shown = {}         # (이름표, 화소) -> 그림. 앱의 아이콘은 읽는 데 오래 걸려서 담아 둔다


def _from_windows(kind, n):
    src = iconset.source(kind)
    if src.startswith("app:"):
        raw = win.app_picture(src[4:], n)
        return QImage(raw, n, n, n * 4, QImage.Format_ARGB32).copy() if raw else None
    name, index = src.rsplit(",", 1)
    root = os.environ.get("SystemRoot", r"C:\Windows")
    path = next((p for p in (os.path.join(root, "System32", name), os.path.join(root, name)) if os.path.isfile(p)), "")
    return _extract(path, int(index), n) if path else None


def picture(kind, n):
    """목록에 있는 아이콘을 n 화소로. 이 PC 에 없는 것이면 None."""
    if not iconset.source(kind):
        return icondraw.draw(kind, n)
    if (kind, n) not in _shown:
        _shown[kind, n] = _from_windows(kind, n)
    return _shown[kind, n]


def pictures(kind):
    """모든 크기. 이 PC 에 없는 것이면 빈 목록."""
    first = picture(kind, SIZES[0])
    return [first] + [picture(kind, n) for n in SIZES[1:]] if first is not None else []


def is_app(kind):
    return iconset.source(kind).startswith("app:")


def warm(n):
    """앱의 아이콘을 다른 스레드에서 미리 읽어 둔다."""
    kinds = [k for k in iconset.KINDS if is_app(k) and (k, n) not in _shown]
    if kinds:
        threading.Thread(target=lambda: [picture(k, n) for k in kinds], name="wincover-icons", daemon=True).start()


# ------------------------------------------------------------------ 고른 파일과 저장
def read(path):
    """고른 파일의 아이콘을 크기마다 하나씩. 아이콘이 없거나 읽지 못하면 빈 목록."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".exe", ".dll", ".lnk", ".ico"):
        for src in _sources(path):
            ims = [im for im in (_extract(*src, n) for n in SIZES) if im is not None]
            if ims:
                return ims
    im = _picture(path) if ext not in (".exe", ".dll", ".lnk") else None
    return [im.scaled(n, n, Qt.KeepAspectRatio, Qt.SmoothTransformation) for n in SIZES] if im is not None else []


def ico(images):
    """여러 크기의 그림을 .ico 한 파일로 묶은 내용(bytes)."""
    blobs = []
    for im in images:
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        im.save(buf, "PNG")
        blobs.append(data.data())
    head, at = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for im, b in zip(images, blobs):
        head += struct.pack("<BBBBHHII", im.width() % 256, im.height() % 256, 0, 0, 1, 32, len(b), at)
        at += len(b)
    return head + b"".join(blobs)


def load(path):
    """저장해 둔 .ico 의 그림들. 없거나 깨졌으면 빈 목록."""
    ic = QIcon(path)
    return [ic.pixmap(s, 1.0).toImage() for s in sorted(ic.availableSizes(), key=QSize.width)]
