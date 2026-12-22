"""自检脚本：验证设备检测、蓝牙配对读取、提权状态。"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mtfixer import devices, pointer, winapi
from mtfixer.config import Config
from mtfixer.logbook import AppLog
from mtfixer.reconnect import ReconnectEngine
from mtfixer.config import LOG_DIR


def main() -> None:
    print("=" * 60)
    print("管理员权限:", winapi.is_admin())
    cfg = Config()
    print("配置文件:", cfg.path)
    print("=" * 60)

    print("\n[1] 已配对蓝牙设备")
    paired = devices.list_paired_bluetooth()
    if not paired:
        print("  读取为空（可能无权限）")
    for mac, name in sorted(paired.items(), key=lambda kv: kv[1]):
        print(f"  {mac}  {name}")

    print("\n[2] 蓝牙适配器节点")
    radio = devices.find_radio_instance()
    print("  ", radio or "未找到")

    print("\n[3] Apple 触控板节点（当前在线）")
    nodes = devices._apple_trackpad_nodes(cfg)
    if not nodes:
        print("  无在线节点")
    for node in nodes:
        print(f"  [{node.status}] {node.transport:<9} {node.instance_id}")
        print(f"      name={node.name}  vid={node.vid} pid={node.pid} err={node.error_code}")

    print("\n[4] 综合状态")
    status = devices.get_status(cfg)
    print("  state   =", status.state.name)
    print("  message =", status.message)
    print("  paired  =", status.paired_mac, status.paired_name)
    print("  transport=", status.transport if status.nodes else "-")
    primary = status.primary_node()
    if primary:
        print("  primary =", primary.instance_id)

    print("\n[5] 当前系统指针设置")
    for key, value in pointer.snapshot().items():
        print(f"  {key:<18} = {value}")

    print("\n[6] 重连引擎干跑（非管理员应给出权限提示）")
    log = AppLog(LOG_DIR / "selftest.log")
    engine = ReconnectEngine(cfg, log)
    for result in engine.run():
        print(f"  [{result.key}] ok={result.ok} skipped={result.skipped} :: {result.detail}")


if __name__ == "__main__":
    main()
