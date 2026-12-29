# -*- coding: utf-8 -*-
"""assets 폴더를 Qt 리소스 파일 하나로 묶는다.   python tools/pack_assets.py OUT.rcc"""
import os
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

import PySide6

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")


def pack(out):
    names = sorted(os.path.relpath(os.path.join(d, f), ASSETS).replace("\\", "/") for d, _, files in os.walk(ASSETS) for f in files)
    lines = ['<file alias="%s">%s</file>' % (escape(n), escape(os.path.join(ASSETS, n).replace("\\", "/"))) for n in names]
    with tempfile.TemporaryDirectory() as tmp:
        qrc = os.path.join(tmp, "assets.qrc")
        with open(qrc, "w", encoding="utf-8") as f:
            f.write('<RCC><qresource prefix="/assets">%s</qresource></RCC>' % "".join(lines))
        subprocess.run([os.path.join(os.path.dirname(PySide6.__file__), "rcc.exe"), "--binary", qrc, "-o", os.path.abspath(out)],
                       check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return names


if __name__ == "__main__":
    print("packed %d files" % len(pack(sys.argv[1])))
