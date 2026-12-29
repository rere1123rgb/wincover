# -*- coding: utf-8 -*-
"""그림과 아이콘. 배포본에서는 assets.rcc 한 파일에 묶여 있고(tools/pack_assets.py), 소스로 켜면 assets 폴더에서 읽는다."""
import functools
import os
import sys

from PySide6.QtCore import QFile, QIODevice, QResource

PACK = "assets.rcc"


@functools.lru_cache(None)
def _root():
    mp = getattr(sys, "_MEIPASS", None)
    if mp and QResource.registerResource(os.path.join(mp, PACK)):
        return ":/assets"
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets").replace("\\", "/")


def path(rel):
    """assets 아래 그림의 주소. 묶음 안의 것(":/")은 Qt 만 열 수 있다."""
    return "%s/%s" % (_root(), rel)


def packed(p):
    return p.startswith(":/")


def read(rel):
    """파일의 내용. 없으면 OSError."""
    f = QFile(path(rel))
    if not f.open(QIODevice.ReadOnly):
        raise FileNotFoundError(rel)
    return f.readAll().data()
