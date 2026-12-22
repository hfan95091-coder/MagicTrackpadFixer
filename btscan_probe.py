"""决定性核查：插着 USB 数据线时，触控板能否被蓝牙扫描发现。

用 Windows 经典蓝牙的 BluetoothFindFirstDevice 发起真实 inquiry（约 10 秒），
返回周边所有可发现设备及其 已配对 / 已连接 状态。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from mtfixer.btreconnect import (
    BLUETOOTH_DEVICE_INFO,
    BLUETOOTH_FIND_RADIO_PARAMS,
    _Radio,
    _bthprops,
)

_bthprops = ctypes.WinDLL("bthprops.cpl", use_last_error=True)


class BLUETOOTH_DEVICE_SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("fReturnAuthenticated", wintypes.BOOL),
        ("fReturnRemembered", wintypes.BOOL),
        ("fReturnUnknown", wintypes.BOOL),
        ("fReturnConnected", wintypes.BOOL),
        ("fIssueInquiry", wintypes.BOOL),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", wintypes.HANDLE),
    ]


_bthprops.BluetoothFindFirstDevice.argtypes = [
    ctypes.POINTER(BLUETOOTH_DEVICE_SEARCH_PARAMS),
    ctypes.POINTER(BLUETOOTH_DEVICE_INFO),
]
_bthprops.BluetoothFindFirstDevice.restype = wintypes.HANDLE
_bthprops.BluetoothFindNextDevice.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(BLUETOOTH_DEVICE_INFO),
]
_bthprops.BluetoothFindNextDevice.restype = wintypes.BOOL
_bthprops.BluetoothFindDeviceClose.argtypes = [wintypes.HANDLE]
_bthprops.BluetoothFindDeviceClose.restype = wintypes.BOOL


def mac_str(info: BLUETOOTH_DEVICE_INFO) -> str:
    b = info.Address.rgBytes
    return ":".join(f"{b[i]:02X}" for i in range(5, -1, -1))


def scan(timeout_mult: int = 8):
    print("struct size =", ctypes.sizeof(BLUETOOTH_DEVICE_SEARCH_PARAMS))
    with _Radio() as radio:
        params = BLUETOOTH_DEVICE_SEARCH_PARAMS()
        params.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_SEARCH_PARAMS)
        params.fReturnAuthenticated = True
        params.fReturnRemembered = True
        params.fReturnUnknown = True
        params.fReturnConnected = True
        params.fIssueInquiry = True
        params.cTimeoutMultiplier = timeout_mult
        params.hRadio = radio

        info = BLUETOOTH_DEVICE_INFO()
        info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)

        print(f"开始扫描，约 {timeout_mult * 1.28:.0f} 秒…")
        handle = _bthprops.BluetoothFindFirstDevice(ctypes.byref(params), ctypes.byref(info))
        if not handle:
            print("扫描失败，错误码", ctypes.get_last_error())
            return

        rows = []
        try:
            while True:
                rows.append(
                    (
                        mac_str(info),
                        str(info.szName or ""),
                        bool(info.fAuthenticated),
                        bool(info.fRemembered),
                        bool(info.fConnected),
                    )
                )
                info = BLUETOOTH_DEVICE_INFO()
                info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
                if not _bthprops.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                    break
        finally:
            _bthprops.BluetoothFindDeviceClose(handle)

    print(f"\n共发现 {len(rows)} 个设备：")
    print(f"{'MAC':<18}{'已配对':<8}{'已连接':<8}名称")
    for mac, name, auth, rem, conn in sorted(rows, key=lambda r: (not r[2], r[1])):
        print(f"{mac:<18}{'是' if (auth or rem) else '否':<8}{'是' if conn else '否':<8}{name or '<无名>'}")

    apple = [r for r in rows if r[1].lower().startswith(("magic", "妙控", "trackpad"))]
    print("\nApple 触控板候选：", apple or "未发现")


if __name__ == "__main__":
    scan()
