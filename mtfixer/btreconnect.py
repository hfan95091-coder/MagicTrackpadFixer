"""定向重连：通过 Windows 蓝牙 API 只对目标设备启用 HID 服务。

相比重启蓝牙服务，这条路不会影响键盘、鼠标等其他蓝牙设备，
而且通常不需要管理员权限。
"""

from __future__ import annotations

import ctypes
import time
import uuid
from ctypes import wintypes

_bthprops = ctypes.WinDLL("bthprops.cpl", use_last_error=True)

ERROR_SUCCESS = 0
BLUETOOTH_SERVICE_ENABLE = 0x00000001
HID_SERVICE_GUID = "00001124-0000-1000-8000-00805F9B34FB"


class SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", wintypes.WORD),
        ("wMonth", wintypes.WORD),
        ("wDayOfWeek", wintypes.WORD),
        ("wDay", wintypes.WORD),
        ("wHour", wintypes.WORD),
        ("wMinute", wintypes.WORD),
        ("wSecond", wintypes.WORD),
        ("wMilliseconds", wintypes.WORD),
    ]


class BLUETOOTH_ADDRESS(ctypes.Union):
    _fields_ = [("ullLong", ctypes.c_ulonglong), ("rgBytes", ctypes.c_ubyte * 6)]


class BLUETOOTH_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("Address", BLUETOOTH_ADDRESS),
        ("ulClassofDevice", ctypes.c_ulong),
        ("fConnected", wintypes.BOOL),
        ("fRemembered", wintypes.BOOL),
        ("fAuthenticated", wintypes.BOOL),
        ("stLastSeen", SYSTEMTIME),
        ("stLastUsed", SYSTEMTIME),
        ("szName", wintypes.WCHAR * 248),
    ]


class BLUETOOTH_FIND_RADIO_PARAMS(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD)]


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(text: str) -> GUID:
    return GUID.from_buffer_copy(uuid.UUID(text).bytes_le)


_bthprops.BluetoothFindFirstRadio.argtypes = [
    ctypes.POINTER(BLUETOOTH_FIND_RADIO_PARAMS),
    ctypes.POINTER(wintypes.HANDLE),
]
_bthprops.BluetoothFindFirstRadio.restype = wintypes.HANDLE
_bthprops.BluetoothFindRadioClose.argtypes = [wintypes.HANDLE]
_bthprops.BluetoothFindRadioClose.restype = wintypes.BOOL
_bthprops.BluetoothGetDeviceInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(BLUETOOTH_DEVICE_INFO),
]
_bthprops.BluetoothGetDeviceInfo.restype = wintypes.DWORD
_bthprops.BluetoothSetServiceState.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(BLUETOOTH_DEVICE_INFO),
    ctypes.POINTER(GUID),
    wintypes.DWORD,
]
_bthprops.BluetoothSetServiceState.restype = wintypes.DWORD
_bthprops.BluetoothRemoveDevice.argtypes = [ctypes.POINTER(BLUETOOTH_ADDRESS)]
_bthprops.BluetoothRemoveDevice.restype = wintypes.DWORD


def mac_to_ulonglong(mac: str) -> int:
    return int(mac.replace(":", "").replace("-", ""), 16)


class _Radio:
    """蓝牙无线电句柄上下文管理器。"""

    def __init__(self) -> None:
        self.handle = wintypes.HANDLE()
        self.radio = wintypes.HANDLE()
        self._find = None

    def __enter__(self):
        params = BLUETOOTH_FIND_RADIO_PARAMS(ctypes.sizeof(BLUETOOTH_FIND_RADIO_PARAMS))
        self._find = _bthprops.BluetoothFindFirstRadio(
            ctypes.byref(params), ctypes.byref(self.radio)
        )
        if not self._find:
            raise OSError("未找到可用的蓝牙无线电")
        return self.radio

    def __exit__(self, *exc) -> None:
        if self._find:
            _bthprops.BluetoothFindRadioClose(self._find)
            self._find = None


def device_info(mac: str) -> BLUETOOTH_DEVICE_INFO | None:
    """读取已配对设备的蓝牙信息，未配对返回 None。"""
    try:
        with _Radio() as radio:
            info = BLUETOOTH_DEVICE_INFO()
            info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
            info.Address.ullLong = mac_to_ulonglong(mac)
            rc = _bthprops.BluetoothGetDeviceInfo(radio, ctypes.byref(info))
            if rc != ERROR_SUCCESS:
                return None
            return info
    except Exception:
        return None


def describe(mac: str) -> str:
    info = device_info(mac)
    if info is None:
        return "未配对或不可用"
    state = "已连接" if info.fConnected else "未连接"
    return f"{info.szName or '<无名>'}（{state}）"


def connect(mac: str, expected_keyword: str = "", force: bool = False) -> tuple[bool, str]:
    """对指定设备启用 HID 服务以触发连接。expected_keyword 用于校验设备身份。

    force=True 时，即使蓝牙链路已连接也会重新请求 HID 服务 —— 用于
    「链路已建立但 Windows 没有枚举出 HID 节点」这种假连接状态。
    """
    try:
        with _Radio() as radio:
            info = BLUETOOTH_DEVICE_INFO()
            info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
            info.Address.ullLong = mac_to_ulonglong(mac)
            rc = _bthprops.BluetoothGetDeviceInfo(radio, ctypes.byref(info))
            if rc != ERROR_SUCCESS:
                return False, f"读取设备信息失败（错误码 {rc}），该地址未配对"

            name = str(info.szName or "")
            if expected_keyword and name and expected_keyword.lower() not in name.lower():
                return False, f"设备名校验不通过（{name}），已放弃以免误连其他设备"

            if info.fConnected and not force:
                return True, f"{name or mac} 已处于连接状态"

            hid = _guid(HID_SERVICE_GUID)
            rc = _bthprops.BluetoothSetServiceState(
                radio, ctypes.byref(info), ctypes.byref(hid), BLUETOOTH_SERVICE_ENABLE
            )
            if rc != ERROR_SUCCESS:
                return False, f"启用 HID 服务失败（错误码 {rc}）"
            if info.fConnected:
                return True, f"已对 {name or mac} 重新请求 HID 服务（链路原已连接）"
            return True, f"已向 {name or mac} 发起连接请求"
    except OSError as exc:
        return False, str(exc)
    except Exception as exc:
        return False, f"调用蓝牙接口异常：{exc}"


def wait_connected(mac: str, timeout: float = 6.0, interval: float = 0.6) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        info = device_info(mac)
        if info is not None and info.fConnected:
            return True
        time.sleep(interval)
    return False


# ---------------------------------------------------------------- 清除本机配对
KEYS_PATH = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Keys"


def _hex(mac: str) -> str:
    return mac.replace(":", "").replace("-", "").upper()


def local_link_keys(mac: str) -> list[str]:
    """列出本机蓝牙栈里保存的、属于该设备的链路密钥注册表路径。

    BTHPORT\\Parameters\\Keys 的 ACL 只给 SYSTEM，非管理员读不到 ——
    这种情况抛 PermissionError，让调用方如实报告，而不是假装"没有残留"。
    """
    import winreg

    target = _hex(mac)
    found: list[str] = []
    root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEYS_PATH)
    try:
        index = 0
        while True:
            try:
                radio = winreg.EnumKey(root, index)
            except OSError:
                break
            index += 1
            path = f"{KEYS_PATH}\\{radio}"
            try:
                sub = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path)
            except PermissionError:
                raise
            except OSError:
                continue
            try:
                i = 0
                while True:
                    try:
                        dev = winreg.EnumKey(sub, i)
                    except OSError:
                        break
                    i += 1
                    if _hex(dev) == target:
                        found.append(f"{path}\\{dev}")
            finally:
                sub.Close()
    finally:
        root.Close()
    return found


def remove_local_pairing(mac: str) -> tuple[bool, str]:
    """清除本机对该设备的配对记录。

    做两件事：
    1. 调用 BluetoothRemoveDevice 让蓝牙栈忘掉设备；
    2. 删除 BTHPORT 里残留的链路密钥（这一步需要管理员）。

    注意：这只清 Windows 这一侧的记录，设备内部记住的上一台主机清不掉。
    """
    import winreg

    notes: list[str] = []

    addr = BLUETOOTH_ADDRESS()
    addr.ullLong = mac_to_ulonglong(mac)
    rc = _bthprops.BluetoothRemoveDevice(ctypes.byref(addr))
    if rc == ERROR_SUCCESS:
        notes.append("已从蓝牙设备列表移除")
    else:
        notes.append(f"BluetoothRemoveDevice 返回 {rc}")

    try:
        keys = local_link_keys(mac)
    except PermissionError:
        notes.append("链路密钥区受系统保护，未删除（需要管理员权限）")
        return rc == ERROR_SUCCESS, "；".join(notes)

    removed = 0
    failed: list[str] = []
    for path in keys:
        try:
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, path)
            removed += 1
        except PermissionError:
            failed.append(path)
        except OSError:
            failed.append(path)

    if keys:
        if removed:
            notes.append(f"已删除 {removed} 条链路密钥")
        if failed:
            notes.append(f"{len(failed)} 条密钥删除失败（需要管理员权限）")
    else:
        notes.append("本机没有该设备的链路密钥残留")

    ok = rc == ERROR_SUCCESS and not failed
    return ok, "；".join(notes)
