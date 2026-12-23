# -*- coding: utf-8 -*-
"""assets/wincover.ico 를 만든다(그림은 wincover/iconart.py)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from wincover import iconart  # noqa: E402

SIZES = [16, 20, 24, 32, 48, 64, 128, 256]

if __name__ == "__main__":
    out = os.path.join(ROOT, "assets", "wincover.ico")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    iconart.draw(256).save(out, format="ICO", sizes=[(s, s) for s in SIZES],
                           append_images=[iconart.draw(s) for s in SIZES if s != 256])
    print("saved", out)
