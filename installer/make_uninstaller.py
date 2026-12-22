# -*- coding: utf-8 -*-
"""
生成卸载脚本。

为什么需要这个生成器：
  Windows 的 cmd.exe 按 OEM 代码页（简体中文为 GBK/936）逐字节解析 .bat 文件。
  如果 .bat 存成 UTF-8，中文字符的尾字节可能被当成 | & < > 等控制符，
  导致命令行被截断、中文被当成命令执行。
  所以批处理文件里的中文必须存成 GBK。本脚本以 UTF-8 保存内容源，
  输出时显式编码为 gbk。

自删除方案：
  cmd 在执行 .bat 期间会占用该文件，导致它所在的目录无法被删除。
  因此脚本先把自身复制到 %TEMP%，再从那里启动一个最小化的子进程去做删除，
  父进程随即退出释放文件句柄。

用法：
  python make_uninstaller.py
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent

BAT = r"""@echo off
setlocal
if /i "%~1"=="__do_delete" goto :do_delete

rem ============================================================
rem   Magic Trackpad 连接助手 - 卸载脚本
rem   安装目录 = 本脚本所在目录（不硬编码，可整体搬移）
rem ============================================================

set "DST=%~dp0"
if "%DST:~-1%"=="\" set "DST=%DST:~0,-1%"
set "LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Magic Trackpad Fixer.exe"
set "REGKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MagicTrackpadFixer"
set "DATA=%LOCALAPPDATA%\MagicTrackpadFixer"
rem 测试钩子：MTPF_TEST=1 时只操作 *_TEST 注册项，避免影响真实安装
if defined MTPF_TEST set "REGKEY=HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\MagicTrackpadFixer_TEST"

echo ==========================================
echo   卸载 Magic Trackpad 连接助手
echo ==========================================
echo.
echo   安装目录: %DST%
echo.

rem ---- 安全校验：确认这确实是安装目录，避免误删其他文件夹 ----
if not exist "%DST%\MagicTrackpadFixer.exe" (
    echo   [中止] 当前目录下找不到 MagicTrackpadFixer.exe
    echo          为安全起见，不执行任何删除。
    echo.
    echo   如需卸载，请从「设置 - 应用」中卸载。
    echo.
    pause
    exit /b 1
)

rem ---- 1/3 开始菜单 ----
if exist "%LNK%" (
    del /f /q "%LNK%" >nul 2>&1
    if exist "%LNK%" (
        echo   [1/3] 开始菜单项删除失败，可能正被占用
    ) else (
        echo   [1/3] 开始菜单项已移除
    )
) else (
    echo   [1/3] 开始菜单项不存在，跳过
)

rem ---- 2/3 注册表 ----
reg query "%REGKEY%" >nul 2>&1
if errorlevel 1 (
    echo   [2/3] 卸载注册项不存在，跳过
) else (
    reg delete "%REGKEY%" /f >nul 2>&1
    echo   [2/3] 卸载注册项已移除
)

rem ---- 3/3 程序文件 ----
rem 自身被 cmd 占用，复制到 TEMP 后由子进程删除
rem 注意：必须先 cd 出安装目录，否则子进程的工作目录仍在其中，
rem       rmdir 会清空内容却无法删除目录本身。
echo   [3/3] 正在移除程序文件夹...
set "SELF=%TEMP%\mtpf_uninstall_%RANDOM%.bat"
copy /y "%~f0" "%SELF%" >nul 2>&1
if not exist "%SELF%" (
    echo   [3/3] 失败：无法写入临时目录。
    echo         请手动删除: %DST%
    pause
    exit /b 1
)
cd /d "%TEMP%"
start "" /min cmd /c ""%SELF%" __do_delete "%DST%""

echo.
echo   完成，程序文件稍后自动消失。
echo.
echo   你的设置与日志保留在:
echo     %DATA%
echo   如需彻底重置，手动删除该文件夹即可。
echo.
pause
exit /b 0

rem ============================================================
rem   子进程：等待父进程释放句柄后删除安装目录
rem ============================================================
:do_delete
set "DST=%~2"
ping -n 2 127.0.0.1 >nul
if exist "%DST%\MagicTrackpadFixer.exe" rmdir /s /q "%DST%" >nul 2>&1
del /f /q "%~f0" >nul 2>&1
exit /b 0
"""


def main() -> None:
    out = HERE / "卸载.bat"
    text = BAT.replace("\r\n", "\n").replace("\n", "\r\n")
    out.write_bytes(text.encode("gbk"))
    print(f"written: {out}  ({out.stat().st_size} bytes, gbk)")
    # 自检：不允许出现三重引号，否则会破坏批处理引号配对
    assert '"""' not in text, "batch content must not contain triple quotes"


if __name__ == "__main__":
    main()
