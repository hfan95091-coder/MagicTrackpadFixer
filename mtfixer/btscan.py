"""蓝牙设备扫描（经典蓝牙 inquiry）。

用途：在触控板未配对时，找出它当前的蓝牙地址，再交给配对流程。

实测要点
--------
触控板插着 USB 线时**不会**通过蓝牙广播 —— 此时扫描只能看到其他设备。
必须先拔掉数据线，它才会重新进入可发现状态。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass

from .btreconnect import (
    BLUETOOTH_DEVICE_INFO,
    _bthprops,
    _Radio,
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


@dataclass
class Found:
    mac: str
    name: str
    paired: bool
    connected: bool

    @property
    def label(self) -> str:
        tags = []
        if self.paired:
            tags.append("已配对")
        if self.connected:
            tags.append("已连接")
        suffix = f"  ·{'/'.join(tags)}" if tags else ""
        return f"{self.name or '<无名设备>'}{suffix}"


def _mac(info: BLUETOOTH_DEVICE_INFO) -> str:
    b = info.Address.rgBytes
    return ":".join(f"{b[i]:02X}" for i in range(5, -1, -1))


def scan(timeout_mult: int = 8) -> list[Found]:
    """发起一次 inquiry，返回周边设备。timeout_mult 每单位约 1.28 秒。"""
    results: list[Found] = []
    with _Radio() as radio:
        params = BLUETOOTH_DEVICE_SEARCH_PARAMS()
        params.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_SEARCH_PARAMS)
        params.fReturnAuthenticated = True
        params.fReturnRemembered = True
        params.fReturnUnknown = True
        params.fReturnConnected = True
        params.fIssueInquiry = True
        params.cTimeoutMultiplier = max(1, min(int(timeout_mult), 48))
        params.hRadio = radio

        info = BLUETOOTH_DEVICE_INFO()
        info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
        handle = _bthprops.BluetoothFindFirstDevice(
            ctypes.byref(params), ctypes.byref(info)
        )
        if not handle:
            return results
        try:
            while True:
                results.append(
                    Found(
                        mac=_mac(info),
                        name=str(info.szName or ""),
                        paired=bool(info.fAuthenticated or info.fRemembered),
                        connected=bool(info.fConnected),
                    )
                )
                info = BLUETOOTH_DEVICE_INFO()
                info.dwSize = ctypes.sizeof(BLUETOOTH_DEVICE_INFO)
                if not _bthprops.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                    break
        finally:
            _bthprops.BluetoothFindDeviceClose(handle)
    return results


APPLE_HINTS = ("magic trackpad", "妙控板", "trackpad", "apple")


def looks_apple(device: Found) -> bool:
    return any(h in device.name.lower() for h in APPLE_HINTS)
