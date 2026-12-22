"""系统指针设置：指针速度、加速度、滚轮行数、双击速度、左右键互换。

全部通过 user32 公开 API 实现，不涉及驱动，改完立即生效并持久化到注册表。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)

SPI_GETMOUSE = 0x0003
SPI_SETMOUSE = 0x0004
SPI_GETWHEELSCROLLLINES = 0x0068
SPI_SETWHEELSCROLLLINES = 0x0069
SPI_GETWHEELSCROLLCHARS = 0x006C
SPI_SETWHEELSCROLLCHARS = 0x006D
SPI_GETMOUSESPEED = 0x0070
SPI_SETMOUSESPEED = 0x0071

SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02
FLAGS = SPIF_UPDATEINIFILE | SPIF_SENDCHANGE

SM_SWAPBUTTON = 23

user32.SystemParametersInfoW.argtypes = [
    wintypes.UINT,
    wintypes.UINT,
    ctypes.c_void_p,
    wintypes.UINT,
]
user32.SystemParametersInfoW.restype = wintypes.BOOL
user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int


def _spi_get(action: int, ctype):
    value = ctype()
    ok = user32.SystemParametersInfoW(action, 0, ctypes.byref(value), 0)
    return value.value if ok else None


def get_mouse_speed() -> int | None:
    return _spi_get(SPI_GETMOUSESPEED, wintypes.UINT)


def set_mouse_speed(speed: int) -> bool:
    speed = max(1, min(20, int(speed)))
    user32.SystemParametersInfoW(SPI_SETMOUSESPEED, 0, ctypes.c_void_p(speed), FLAGS)
    if get_mouse_speed() == speed:
        return True
    user32.SystemParametersInfoW(SPI_SETMOUSESPEED, speed, None, FLAGS)
    return get_mouse_speed() == speed


def get_accel() -> tuple[int, int, int] | None:
    arr = (ctypes.c_int * 3)()
    ok = user32.SystemParametersInfoW(SPI_GETMOUSE, 0, ctypes.byref(arr), 0)
    return (arr[0], arr[1], arr[2]) if ok else None


def set_accel(threshold1: int, threshold2: int, factor: int) -> bool:
    arr = (ctypes.c_int * 3)(int(threshold1), int(threshold2), int(factor))
    ok = user32.SystemParametersInfoW(SPI_SETMOUSE, 0, ctypes.byref(arr), FLAGS)
    if not ok:
        return False
    current = get_accel()
    return current == (int(threshold1), int(threshold2), int(factor))


def set_accel_enabled(enabled: bool) -> bool:
    """关闭加速时三段值全 0，开启时用 Windows 默认 (6, 10, 1)。"""
    if enabled:
        return set_accel(6, 10, 1)
    return set_accel(0, 0, 0)


def get_wheel_lines() -> int | None:
    return _spi_get(SPI_GETWHEELSCROLLLINES, wintypes.UINT)


def set_wheel_lines(lines: int) -> bool:
    lines = max(1, min(100, int(lines)))
    ok = user32.SystemParametersInfoW(SPI_SETWHEELSCROLLLINES, lines, None, FLAGS)
    return bool(ok) and get_wheel_lines() == lines


def get_swap_buttons() -> bool:
    return bool(user32.GetSystemMetrics(SM_SWAPBUTTON))


def set_swap_buttons(swapped: bool) -> bool:
    if get_swap_buttons() == bool(swapped):
        return True
    user32.SwapMouseButton(wintypes.BOOL(1 if swapped else 0))
    return get_swap_buttons() == bool(swapped)


def get_double_click() -> int:
    return int(user32.GetDoubleClickTime())


def set_double_click(ms: int) -> bool:
    ms = max(200, min(900, int(ms)))
    user32.SetDoubleClickTime(wintypes.UINT(ms))
    return get_double_click() == ms


def snapshot() -> dict:
    accel = get_accel() or (0, 0, 0)
    return {
        "speed": get_mouse_speed(),
        "accel_threshold1": accel[0],
        "accel_threshold2": accel[1],
        "accel_factor": accel[2],
        "wheel_lines": get_wheel_lines(),
        "double_click_ms": get_double_click(),
        "swap_buttons": get_swap_buttons(),
    }


def apply(settings: dict) -> list[str]:
    """按 settings 应用设置，返回失败项说明。"""
    problems: list[str] = []

    if settings.get("speed") is not None:
        if not set_mouse_speed(settings["speed"]):
            problems.append("指针速度")

    t1 = settings.get("accel_threshold1")
    t2 = settings.get("accel_threshold2")
    factor = settings.get("accel_factor")
    if t1 is not None and t2 is not None and factor is not None:
        if not set_accel(t1, t2, factor):
            problems.append("指针加速")

    if settings.get("wheel_lines") is not None:
        if not set_wheel_lines(settings["wheel_lines"]):
            problems.append("滚轮行数")

    if settings.get("double_click_ms") is not None:
        if not set_double_click(settings["double_click_ms"]):
            problems.append("双击速度")

    if settings.get("swap_buttons") is not None:
        if not set_swap_buttons(settings["swap_buttons"]):
            problems.append("左右键互换")

    return problems
