"""Windows 底层封装：提权检测、管理员重启、PowerShell 调用。"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys

CREATE_NO_WINDOW = 0x08000000

_PS_PREFIX = (
    "$ErrorActionPreference='Stop';"
    "$ProgressPreference='SilentlyContinue';"
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "$OutputEncoding=[Text.Encoding]::UTF8;"
)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def current_exe_command() -> tuple[str, str]:
    """返回 (可执行文件, 参数串)，用于提权重启。"""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    script = os.path.abspath(sys.argv[0])
    return sys.executable, f'"{script}"'


def relaunch_as_admin(extra_args: str = "") -> bool:
    """以管理员身份重新启动自身。成功返回 True。"""
    exe, params = current_exe_command()
    if extra_args:
        params = f"{params} {extra_args}".strip()
    try:
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return rc > 32
    except Exception:
        return False


def run_ps(script: str, timeout: int = 45) -> tuple[int, str, str]:
    """执行 PowerShell 片段，返回 (返回码, 标准输出, 标准错误)。"""
    full = _PS_PREFIX + script
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                full,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        return proc.returncode, (proc.stdout or "").strip(), (proc.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return -1, "", f"命令执行超时（{timeout}s）"
    except FileNotFoundError:
        return -2, "", "找不到 powershell.exe"
    except Exception as exc:  # pragma: no cover
        return -3, "", str(exc)


def ps_quote(text: str) -> str:
    """把字符串安全地嵌入 PowerShell 单引号字面量。"""
    return "'" + str(text).replace("'", "''") + "'"


# --------------------------------------------------------------------- 标题栏
def GetParent(hwnd: int) -> int:
    """取顶层窗口句柄。Tk 的 winfo_id() 给的是内部子窗口，需要往上找一层。"""
    try:
        return int(ctypes.windll.user32.GetParent(hwnd))
    except Exception:
        return 0


def _colorref(hex_color: str) -> int:
    """#RRGGBB -> Windows COLORREF (0x00BBGGRR)。"""
    c = hex_color.lstrip("#")
    r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    return (b << 16) | (g << 8) | r


def apply_titlebar_theme(hwnd: int, dark: bool, caption: str, text: str) -> bool:
    """让系统标题栏跟随应用配色。

    Windows 11 才有 DWMWA_CAPTION_COLOR / TEXT_COLOR（34/35/36），
    Windows 10 只认 DWMWA_USE_IMMERSIVE_DARK_MODE（20，旧版本是 19）。
    两处都试一遍，失败就算了 —— 这纯粹是观感优化，不该影响功能。
    """
    if not hwnd:
        return False
    try:
        dwm = ctypes.windll.dwmapi
    except Exception:
        return False

    ok = False
    # 深色模式标志
    flag = ctypes.c_int(1 if dark else 0)
    for attr in (20, 19):
        try:
            if dwm.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(flag), ctypes.sizeof(flag)
            ) == 0:
                ok = True
                break
        except Exception:
            continue

    # 标题栏与文字颜色（仅 Win11）
    for attr, color in ((35, caption), (36, text)):
        try:
            value = ctypes.c_int(_colorref(color))
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
        except Exception:
            pass
    return ok
