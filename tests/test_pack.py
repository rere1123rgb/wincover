# -*- coding: utf-8 -*-
"""배포본처럼 그림을 한 파일로 묶어도 똑같이 나오는지 본다."""
import os
import subprocess
import sys
import tempfile
import unittest

import sandbox  # noqa: F401

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import pack_assets  # noqa: E402

SHOW = """
import hashlib, os, sys
if sys.argv[1]:
    sys._MEIPASS = sys.argv[1]
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication, QCheckBox
app = QApplication([])
from wincover import decoys, ownicons, pack, theme, widgets
from wincover.decoys import base
assert pack.packed(pack.path("")) == bool(sys.argv[1])
def say(name, im):
    assert not im.isNull(), name
    im = im.convertToFormat(im.Format.Format_ARGB32)
    print(name, im.width(), im.height(), hashlib.sha1(bytes(im.constBits())).hexdigest())
theme.setup(app, False)
box = QCheckBox("x"); box.setChecked(True); box.resize(60, 30)
say("check", box.grab().toImage())
for on in (True, False):
    say("icon", ownicons.make_icon(on).pixmap(48, 48).toImage())
for name in sys.argv[2].split():
    say(name, base.photo(name))
g = widgets.Gallery(widgets.decoy_groups())
for i in range(len(g.tabs)):
    g.show_group(i)
assert not g._files
for kind in decoys.LABELS:
    say(kind, QPixmap(widgets.decoy_picture(kind)).toImage())
    print(kind, hashlib.sha1(widgets._cover_picture(widgets.decoy_picture(kind)).tobytes()).hexdigest())
"""


class PackTest(unittest.TestCase):
    def test_same_pictures(self):
        with tempfile.TemporaryDirectory(prefix="묶음 ") as d:
            names = pack_assets.pack(os.path.join(d, "assets.rcc"))
            self.assertGreater(len(names), 70)
            photos = " ".join(os.path.basename(n)[:-4] for n in names if n.startswith("photos/"))
            env = dict(os.environ, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8", QT_QPA_PLATFORM="offscreen")
            loose, packed = (subprocess.run([sys.executable, "-c", SHOW, m, photos], cwd=ROOT, env=env, capture_output=True, encoding="utf-8")
                             for m in ("", d))
            self.assertEqual((loose.returncode, packed.returncode), (0, 0), loose.stderr + packed.stderr)
            self.assertGreater(len(loose.stdout.splitlines()), 100)
            self.assertEqual(loose.stdout, packed.stdout)


if __name__ == "__main__":
    unittest.main()
