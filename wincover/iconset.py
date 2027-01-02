# -*- coding: utf-8 -*-
"""창가리기 아이콘 대신 쓸 수 있는 아이콘의 목록: 종류마다 대표 하나와 비슷한 것들.

한 줄 = (이름표, 보이는 이름, 창 이름으로 권할 말, 그림). 그림이 빈 글이면 icondraw 가 그리고, "파일,번호"는 Windows 에 든
아이콘, "app:이름"은 설치된 앱의 아이콘이다. Windows 의 것은 이 PC 에 있을 때만 고를 수 있다.
"""


def _row(key, label, name=None, source=""):
    return key, label, label if name is None else name, source


def _app(name):
    return "app:" + name


def _image(n):
    return "imageres.dll,-%d" % n


FAMILIES = (
    ("app", "창가리기", (
        _row("app", "파랑", ""), _row("app_sky", "하늘", ""), _row("app_teal", "청록", ""), _row("app_green", "초록", ""),
        _row("app_yellow", "노랑", ""), _row("app_orange", "주황", ""), _row("app_red", "빨강", ""), _row("app_pink", "분홍", ""),
        _row("app_purple", "보라", ""), _row("app_navy", "남색", ""), _row("app_black", "검정", ""), _row("app_white", "흰색", ""))),
    ("memo", "메모", (
        _row("memo", "메모"),
        _row("memo_new", "메모장", source=_app("Microsoft.WindowsNotepad_8wekyb3d8bbwe!App")),
        _row("memo_old", "예전 메모장", "메모장", "notepad.exe,0"),
        _row("memo_sticky", "스티커 메모", source=_app("Microsoft.MicrosoftStickyNotes_8wekyb3d8bbwe!App")),
        _row("memo_yellow", "노란 메모지", "메모"), _row("memo_pink", "분홍 메모지", "메모"), _row("memo_green", "초록 메모지", "메모"),
        _row("memo_blue", "파란 메모지", "메모"), _row("memo_mac", "Mac 메모", "메모"), _row("memo_spiral", "노트", "메모"),
        _row("memo_clip", "클립보드", "메모"), _row("memo_pencil", "종이와 연필", "메모", _image(5306)))),
    ("doc", "문서", (
        _row("doc", "문서"), _row("doc_word", "워드", "Word"), _row("doc_excel", "엑셀", "Excel"),
        _row("doc_ppt", "파워포인트", "PowerPoint"), _row("doc_hwp", "한글"), _row("doc_pdf", "PDF"),
        _row("doc_code", "코드"), _row("doc_text", "텍스트 문서", "문서", _image(102)), _row("doc_blank", "빈 문서", "문서", _image(2)),
        _row("doc_photo", "사진", source=_app("Microsoft.Windows.Photos_8wekyb3d8bbwe!App")))),
    ("folder", "폴더", (
        _row("folder", "폴더"), _row("folder_win11", "Windows 11 폴더", "폴더"), _row("folder_win10", "Windows 10 폴더", "폴더"),
        _row("folder_win7", "Windows 7 폴더", "폴더"), _row("folder_mac", "Mac 폴더", "폴더"), _row("folder_linux", "Linux 폴더", "폴더"),
        _row("folder_explorer", "파일 탐색기", source="explorer.exe,0"), _row("folder_explorer10", "Windows 10 파일 탐색기", "파일 탐색기"),
        _row("folder_zip", "압축 폴더", source=_image(174)), _row("folder_docs", "문서 폴더", "문서", _image(112)),
        _row("folder_photos", "사진 폴더", "사진", _image(113)), _row("folder_down", "다운로드 폴더", "다운로드", _image(184)),
        _row("folder_music", "음악 폴더", "음악", _image(108)), _row("folder_video", "동영상 폴더", "동영상", _image(189)),
        _row("folder_desk", "바탕 화면 폴더", "바탕 화면", _image(183)))),
    ("calc", "계산기", (
        _row("calc", "계산기"), _row("calc_new", "Windows 계산기", "계산기", _app("Microsoft.WindowsCalculator_8wekyb3d8bbwe!App")),
        _row("calc_old", "Windows 10 계산기", "계산기", "calc.exe,0"), _row("calc_mac", "Mac 계산기", "계산기"),
        _row("calc_white", "흰 계산기", "계산기"), _row("calc_blue", "파란 계산기", "계산기"), _row("calc_pink", "분홍 계산기", "계산기"),
        _row("calc_signs", "사칙 연산", "계산기"))),
    ("calendar", "달력", (
        _row("calendar", "달력"),
        _row("calendar_new", "Windows 달력", "달력",
             _app("microsoft.windowscommunicationsapps_8wekyb3d8bbwe!microsoft.windowslive.calendar")),
        _row("calendar_mac", "Mac 달력", "달력"), _row("calendar_red", "빨간 달력", "달력"), _row("calendar_blue", "파란 달력", "달력"),
        _row("calendar_green", "초록 달력", "달력"), _row("calendar_purple", "보라 달력", "달력"), _row("calendar_desk", "탁상 달력", "달력"),
        _row("calendar_time", "날짜 및 시간", source="timedate.cpl,0"),
        _row("calendar_clock", "시계", source=_app("Microsoft.WindowsAlarms_8wekyb3d8bbwe!App")),
        _row("calendar_todo", "할 일", source=_app("Microsoft.Todos_8wekyb3d8bbwe!App")))),
    ("gear", "설정", (
        _row("gear", "설정"),
        _row("gear_new", "Windows 11 설정", "설정",
             _app("windows.immersivecontrolpanel_cw5n1h2txyewy!microsoft.windows.immersivecontrolpanel")),
        _row("gear_win10", "Windows 10 설정", "설정"), _row("gear_mac", "Mac 설정", "설정"), _row("gear_gray", "회색 톱니바퀴", "설정"),
        _row("gear_slide", "슬라이더", "설정"), _row("gear_panel", "제어판", source="control.exe,0"),
        _row("gear_tools", "컴퓨터 관리", source="mycomput.dll,0"), _row("gear_service", "서비스", source="filemgmt.dll,0"),
        _row("gear_system", "시스템 속성", source="sysdm.cpl,0"), _row("gear_net", "네트워크 연결", source="netshell.dll,0"),
        _row("gear_sound", "소리", source="mmsys.cpl,0"), _row("gear_mouse", "마우스 속성", source="main.cpl,0"),
        _row("gear_wall", "방화벽", source="FirewallControlPanel.dll,0"))),
    ("window", "프로그램", (
        _row("window", "빈 창", ""), _row("win_exe", "기본 프로그램", "", _image(15)), _row("win_cmd", "명령 프롬프트", source="cmd.exe,0"),
        _row("win_shell", "PowerShell", "Windows PowerShell", r"WindowsPowerShell\v1.0\powershell.exe,0"),
        _row("win_term", "터미널", source=_app("Microsoft.WindowsTerminal_8wekyb3d8bbwe!App")), _row("win_mac", "Mac 터미널", "터미널"),
        _row("win_linux", "Linux", source="wsl.exe,0"), _row("win_bat", "배치 파일", source=_image(68)),
        _row("win_task", "작업 관리자", source="Taskmgr.exe,0"), _row("win_reg", "레지스트리 편집기", source="regedit.exe,0"),
        _row("win_remote", "원격 데스크톱 연결", source="mstsc.exe,0"), _row("win_setup", "설치 프로그램", "설치", "msiexec.exe,0"),
        _row("win_event", "이벤트 뷰어", source="eventvwr.exe,0"), _row("win_console", "관리 콘솔", source="mmc.exe,0"),
        _row("win_perf", "성능 모니터", source="perfmon.exe,0"), _row("win_info", "시스템 정보", source="msinfo32.exe,0"),
        _row("win_drive", "드라이브 최적화", source="dfrgui.exe,0"), _row("win_clean", "디스크 정리", source="cleanmgr.exe,0"),
        _row("win_plan", "작업 스케줄러", source="miguiresource.dll,1"),
        _row("win_paint", "그림판", source=_app("Microsoft.Paint_8wekyb3d8bbwe!App")),
        _row("win_snip", "캡처 도구", source=_app("Microsoft.ScreenSketch_8wekyb3d8bbwe!App")),
        _row("win_pc", "내 PC", source=_image(109)), _row("win_bin", "휴지통", source=_image(55)), _row("win_print", "프린터", source=_image(53)))),
    ("none", "없음", (_row("none", "없음", ""),)),
)

FAMILY = {row[0]: key for key, _label, rows in FAMILIES for row in rows}       # 이름표 -> 대표의 이름표
ROWS = {row[0]: row for _key, _label, rows in FAMILIES for row in rows}
KINDS = tuple(ROWS)


def label(kind):
    return ROWS[kind][1]


def name(kind):
    """이 아이콘에 어울리는 창 이름. 없으면 빈 글."""
    return ROWS[kind][2] if kind in ROWS else ""


def source(kind):
    """Windows 에서 가져오는 아이콘이면 그 자리, 직접 그리는 것이면 빈 글."""
    return ROWS[kind][3] if kind in ROWS else ""
