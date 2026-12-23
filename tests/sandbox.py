# -*- coding: utf-8 -*-
"""테스트가 쓰는 사람의 진짜 설정과 기록을 건드리지 않게, wincover 를 부르기 전에 설정 폴더를 임시 폴더로 바꾼다."""
import atexit
import os
import shutil
import sys
import tempfile

_dir = tempfile.mkdtemp(prefix="wincover-test-")
atexit.register(shutil.rmtree, _dir, True)
os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = _dir       # APPDATA 에는 시작 메뉴가 있다
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wincover import config         # noqa: E402

if not config.DATA_DIR.startswith(_dir):
    raise RuntimeError("wincover 를 sandbox 보다 먼저 부르면 안 된다")
