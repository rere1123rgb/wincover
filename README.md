# 창가리기 (WinCover)

고른 창만 흐리게, 모자이크로, 또는 단색으로 가려 주는 Windows 프로그램이에요. 가린 채로 그대로 조작할 수 있어요.

## 다운로드

1. [최신 릴리스](https://github.com/rere1123rgb/wincover/releases/latest)에서 `WinCover-app.zip`을 받아요.
2. 압축을 풀고 `WinCover` 폴더의 `WinCover.exe`를 실행해요.
3. "Windows의 PC 보호" 창이 뜨면 [추가 정보] → [실행]을 눌러요.

Windows 10(2004 이상)과 Windows 11에서 동작해요.

## 이런 게 편해요

- **창 고르기**: 미리보기를 보고 고르거나 화면에서 직접 클릭해요. 화면 일부나 모니터 전체도 가릴 수 있어요.
- **가림 효과**: 흐림, 모자이크, 단색, 이미지, 가까이서만 보이기, 위장 화면 중에서 골라요. 창마다 다르게 할 수도 있어요.
- **가릴 화면**: 내 화면과 공유 화면 모두, 내 화면만, 공유 화면만 중에서 골라요.
- **잠깐 보기**: 단축키를 누르는 동안이나 마우스 주변만 나에게 보여요. 공유 화면은 계속 가려져요.
- **자동 가리기**: 정해 둔 프로그램의 창이 뜨거나 방송·회의를 시작하면 바로 가려요.
- **단축키**: Ctrl+Alt+B로 모두 켜고 꺼요. 현재 창만 가리는 단축키도 정할 수 있어요.
- **프리셋**: 가릴 대상과 설정을 통째로 저장해 두고 한 번에 바꿔요.

> 화면을 공유할 때는 **전체 화면**을 공유하세요. 창이나 탭 하나만 골라 공유하면 가려지지 않아요.

최신 릴리스를 확인하는 것 말고는 인터넷에 아무것도 보내지 않아요.

## 라이선스

MIT. 함께 들어 있는 오픈 소스의 라이선스는 [licenses](licenses) 폴더에 있어요.

---

## English

WinCover covers chosen windows with a blur, mosaic, solid color or other effect that follows the window. You can keep using the window underneath. The UI is Korean only.

When sharing your screen, share the **entire screen**: covers do not appear if you share a single window or tab.

### Download
Get `WinCover-app.zip` from the [latest release](https://github.com/rere1123rgb/wincover/releases/latest), unzip it and run `WinCover.exe` in the `WinCover` folder. Windows 10 2004+ / Windows 11.

### Build
```
pip install -r requirements.txt pyinstaller
native\build.bat                                             # Visual Studio Build Tools
python wincover_main.pyw
powershell -ExecutionPolicy Bypass -File build_release.ps1   # PyInstaller build in dist\
```

### License
MIT. Licenses of the bundled components are in [licenses](licenses).
