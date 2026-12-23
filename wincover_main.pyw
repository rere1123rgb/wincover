# -*- coding: utf-8 -*-
import sys

try:
    from wincover.app import main
    code = main()
except Exception:
    import traceback
    code, name = 1, "창가리기"
    try:
        from wincover import config
        config.log("start failed\n" + traceback.format_exc())
        if config.load()["own_name"] != "off":      # 이름을 지웠거나 바꿨다
            name = ""
    finally:
        if not any(a.startswith(("--install", "--updated")) for a in sys.argv):     # 설치하는 중이면 쓰던 버전으로 되돌아간다
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, "%s 시작하지 못했어요.\n다시 내려받아 압축을 풀고 실행해 보세요." % (name + "를" if name else "프로그램을"),
                name or None, 0x10)
sys.exit(code)
