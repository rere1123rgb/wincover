@echo off
chcp 65001 >nul
rem Builds the capture-only helpers (64/32-bit). Needs Visual Studio Build Tools.
rem Output: out\wcaff64.dll out\wcinject64.exe out\wcaff32.dll out\wcinject32.exe out\wcgpu64.dll
setlocal
set "VSDEV=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat"
cd /d "%~dp0"
if not exist out mkdir out
call "%VSDEV%" x64 >nul 2>nul || exit /b 1
cl /nologo /O2 /LD /utf-8 /MT wcaff.c user32.lib /Fe:out\wcaff64.dll /Fo:out\wcaff64.obj || exit /b 1
cl /nologo /O2 /utf-8 /MT wcinject.c user32.lib advapi32.lib /Fe:out\wcinject64.exe /Fo:out\wcinject64.obj /link /SUBSYSTEM:WINDOWS /ENTRY:wmainCRTStartup || exit /b 1
rem GPU path (64-bit only): Windows.Graphics.Capture + D3D11 + DirectComposition
cl /nologo /O2 /LD /utf-8 /MT /EHsc /std:c++17 /permissive- /DUNICODE /D_UNICODE wcgpu.cpp /Fe:out\wcgpu64.dll /Fo:out\wcgpu64.obj || exit /b 1
call "%VSDEV%" x64_x86 >nul 2>nul || exit /b 1
cl /nologo /O2 /LD /utf-8 /MT wcaff.c user32.lib /Fe:out\wcaff32.dll /Fo:out\wcaff32.obj || exit /b 1
cl /nologo /O2 /utf-8 /MT wcinject.c user32.lib advapi32.lib /Fe:out\wcinject32.exe /Fo:out\wcinject32.obj /link /SUBSYSTEM:WINDOWS /ENTRY:wmainCRTStartup || exit /b 1
del /q out\*.obj out\*.exp out\*.lib 2>nul
echo ok
