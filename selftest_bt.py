"""只读验证：蓝牙结构体布局与已配对设备信息读取。"""

from __future__ import annotations

import ctypes
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mtfixer import btreconnect, devices


def main() -> None:
    print("BLUETOOTH_DEVICE_INFO 大小 =", ctypes.sizeof(btreconnect.BLUETOOTH_DEVICE_INFO), "(期望 560)")
    print("BLUETOOTH_ADDRESS 大小    =", ctypes.sizeof(btreconnect.BLUETOOTH_ADDRESS), "(期望 8)")
    print()

    paired = devices.list_paired_bluetooth()
    if not paired:
        print("无配对记录")
        return

    for mac, name in sorted(paired.items(), key=lambda kv: kv[1]):
        info = btreconnect.device_info(mac)
        if info is None:
            print(f"{mac}  {name:<22} -> 读取失败（未配对或结构体不匹配）")
            continue
        flags = f"connected={bool(info.fConnected)} remembered={bool(info.fRemembered)} auth={bool(info.fAuthenticated)}"
        print(f"{mac}  {name:<22} -> szName='{info.szName}'  {flags}")
        print(f"{'':16}  ullLong=0x{info.Address.ullLong:012X}  mac解析=0x{btreconnect.mac_to_ulonglong(mac):012X}")


if __name__ == "__main__":
    main()
