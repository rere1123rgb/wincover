@echo off
chcp 65001 >nul
rem Builds the GPU path (64-bit): Windows.Graphics.Capture + D3D11 + DirectComposition. Needs Visual Studio Build Tools.
rem Output: out\wcgpu64.dll
setlocal
set "VSDEV=C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat"
cd /d "%~dp0"
if not exist out mkdir out
call "%VSDEV%" x64 >nul 2>nul || exit /b 1
cl /nologo /O2 /LD /utf-8 /MT /EHsc /std:c++17 /permissive- /DUNICODE /D_UNICODE wcgpu.cpp /Fe:out\wcgpu64.dll /Fo:out\wcgpu64.obj || exit /b 1
del /q out\*.obj out\*.exp out\*.lib 2>nul
echo ok
