"""探测触控板的 HID 能力：读取每个集合的用途页/用途，判断是否支持精确式触摸板（PTP）。"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mtfixer import devices
from mtfixer.config import Config

hid = ctypes.WinDLL("hid.dll")
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HIDP_STATUS_SUCCESS = 0x00110000
GENERIC_READ = 0x80000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3

HID_INTERFACE_GUID = "{4d1e55b2-f16f-11cf-88cb-001111000030}"

USAGE_PAGES = {0x01: "Generic Desktop", 0x0C: "Consumer", 0x0D: "Digitizer", 0xFF00: "Vendor 0xFF00", 0xFF01: "Vendor 0xFF01"}
GENERIC_USAGES = {0x02: "Mouse", 0x05: "Game Pad", 0x06: "Keyboard", 0x80: "System Control"}
DIGITIZER_USAGES = {0x04: "Touch Screen", 0x05: "Touch Pad", 0x0E: "Device Configuration"}


class HIDP_CAPS(ctypes.Structure):
    _fields_ = [
        ("Usage", wintypes.USHORT),
        ("UsagePage", wintypes.USHORT),
        ("InputReportByteLength", wintypes.USHORT),
        ("OutputReportByteLength", wintypes.USHORT),
        ("FeatureReportByteLength", wintypes.USHORT),
        ("Reserved", wintypes.USHORT * 17),
        ("NumberLinkCollectionNodes", wintypes.USHORT),
        ("NumberInputButtonCaps", wintypes.USHORT),
        ("NumberInputValueCaps", wintypes.USHORT),
        ("NumberInputDataIndices", wintypes.USHORT),
        ("NumberOutputButtonCaps", wintypes.USHORT),
        ("NumberOutputValueCaps", wintypes.USHORT),
        ("NumberOutputDataIndices", wintypes.USHORT),
        ("NumberFeatureButtonCaps", wintypes.USHORT),
        ("NumberFeatureValueCaps", wintypes.USHORT),
        ("NumberFeatureDataIndices", wintypes.USHORT),
    ]


kernel32.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel32.CreateFileW.restype = wintypes.HANDLE
hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
hid.HidD_GetPreparsedData.restype = wintypes.BOOL
hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
hid.HidP_GetCaps.restype = wintypes.LONG
hid.HidD_GetProductString.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]


def interface_path(instance_id: str) -> str:
    body = instance_id.replace("\\", "#")
    return f"\\\\?\\{body}#{HID_INTERFACE_GUID}"


def probe(path: str):
    handle = kernel32.CreateFileW(
        path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE, None, OPEN_EXISTING, 0, None
    )
    if handle == wintypes.HANDLE(-1).value:
        return None
    try:
        preparsed = ctypes.c_void_p()
        if not hid.HidD_GetPreparsedData(handle, ctypes.byref(preparsed)):
            return None
        try:
            caps = HIDP_CAPS()
            if hid.HidP_GetCaps(preparsed, ctypes.byref(caps)) != HIDP_STATUS_SUCCESS:
                return None
            return caps
        finally:
            hid.HidD_FreePreparsedData(preparsed)
    finally:
        kernel32.CloseHandle(handle)


def main() -> None:
    cfg = Config()
    nodes = devices._apple_trackpad_nodes(cfg)
    if not nodes:
        print("当前没有在线的 Apple 触控板节点")
        return

    print(f"在线节点 {len(nodes)} 个\n")
    ptp = False
    for node in nodes:
        path = interface_path(node.instance_id)
        caps = probe(path)
        print(f"[{node.status}] {node.instance_id}")
        print(f"    名称: {node.name}")
        if caps is None:
            print("    HID 探测: 打开失败（可能是子集合或无读取权限）")
            continue
        page = USAGE_PAGES.get(caps.UsagePage, hex(caps.UsagePage))
        if caps.UsagePage == 0x01:
            usage = GENERIC_USAGES.get(caps.Usage, hex(caps.Usage))
        elif caps.UsagePage == 0x0D:
            usage = DIGITIZER_USAGES.get(caps.Usage, hex(caps.Usage))
        else:
            usage = hex(caps.Usage)
        print(f"    UsagePage={hex(caps.UsagePage)} ({page})  Usage={usage}")
        print(f"    输入报文 {caps.InputReportByteLength} 字节, 按钮 {caps.NumberInputButtonCaps}, 值 {caps.NumberInputValueCaps}")
        if caps.UsagePage == 0x0D and caps.Usage == 0x05:
            ptp = True
            print("    >>> 这是 Touch Pad 顶层集合，具备精确式触摸板（PTP）条件")
        print()

    print("=" * 60)
    if ptp:
        print("结论：设备声明了 Digitizer/Touch Pad 集合，Windows 原生手势有可能可用。")
    else:
        print("结论：未发现 Digitizer/Touch Pad 顶层集合，Windows 原生手势不可用，")
        print("      设备只能作为普通指点设备（移动 + 单指点击）。")


if __name__ == "__main__":
    main()
