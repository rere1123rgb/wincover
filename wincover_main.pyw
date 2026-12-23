# -*- coding: utf-8 -*-
import sys

try:
    from wincover.app import main
    code = main()
except Exception:
    import traceback
    code = 1
    try:
        from wincover import config
        config.log("start failed\n" + traceback.format_exc())
    finally:
        if not any(a.startswith(("--install", "--updated")) for a in sys.argv):     # 설치하는 중이면 쓰던 버전으로 되돌아간다
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, "창가리기를 시작하지 못했어요.\n프로그램을 다시 내려받아 압축을 풀고 실행해 보세요.", "창가리기", 0x10)
sys.exit(code)
