# 창가리기 (WinCover)

고른 창이나 화면 일부를 흐림, 모자이크, 단색 등으로 가려 주는 Windows 프로그램이에요. 가린 채로 그대로 조작할 수 있어요.

화면을 공유할 때는 **전체 화면**을 공유하세요. 창이나 탭 하나만 골라 공유하면 가려지지 않아요.

## 다운로드

1. [최신 릴리스](https://github.com/rere1123rgb/wincover/releases/latest)에서 `WinCover-날짜.zip`을 받아 압축을 풀어요.
2. `WinCover` 폴더의 `WinCover.exe`를 실행해요. "Windows의 PC 보호" 창이 뜨면 [추가 정보] → [실행]을 눌러요.

Windows 10(2004 이상)과 Windows 11에서 동작해요. ‘스마트 앱 컨트롤’이 켜진 Windows 11에서는 실행이 막힐 수 있어요.

## 빌드

```
pip install -r requirements.txt pyinstaller
native\build.bat                                             # Visual Studio Build Tools
powershell -ExecutionPolicy Bypass -File build_release.ps1   # dist\
```

빌드하지 않고 실행하려면 `python wincover_main.pyw`

## 라이선스

MIT. 함께 들어 있는 오픈 소스의 라이선스는 [licenses](licenses) 폴더에 있어요.

## English

WinCover hides chosen windows or parts of the screen behind a blur, mosaic, solid color and more, while you keep using what is underneath. The UI is Korean only.

Download `WinCover-<date>.zip` from the [latest release](https://github.com/rere1123rgb/wincover/releases/latest), unzip it and run `WinCover.exe`. When sharing your screen, share the **entire screen**: covers do not appear if you share a single window or tab.
