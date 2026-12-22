"""设备发现：检测 Apple 触控板在线状态、蓝牙配对记录、适配器节点。"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass, field
from enum import Enum

try:
    import pythoncom
    from win32com.client import dynamic as win32dynamic
except ImportError:  # pragma: no cover
    pythoncom = None
    win32dynamic = None

_BTHPORT_DEVICES = r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices"

# 蓝牙实例 ID 里的厂商号有两种写法：
#   USB   : VID_05AC            -> 直接用
#   BT    : VID&0001004C        -> 前 4 位是「SIG 分配」标志，后 4 位 004C 才是厂商号
_BT_VID_RE = re.compile(r"VID&([0-9A-Fa-f]{8})")
_USB_VID_RE = re.compile(r"VID_([0-9A-Fa-f]{4})")
_PID_RE = re.compile(r"PID[_&]([0-9A-Fa-f]{4})")


class DeviceState(Enum):
    CONNECTED = "connected"
    PAIRED_OFFLINE = "paired_offline"
    UNPAIRED = "unpaired"
    UNKNOWN = "unknown"


@dataclass
class TrackpadNode:
    instance_id: str
    name: str
    status: str
    error_code: int
    transport: str
    vid: str
    pid: str
    service: str = ""

    @property
    def is_healthy(self) -> bool:
        return self.status.upper() == "OK" and self.error_code == 0


@dataclass
class TrackpadStatus:
    state: DeviceState = DeviceState.UNKNOWN
    nodes: list[TrackpadNode] = field(default_factory=list)
    paired_mac: str = ""
    paired_name: str = ""
    radio_id: str = ""
    message: str = ""

    @property
    def online(self) -> bool:
        return self.state is DeviceState.CONNECTED

    @property
    def transport(self) -> str:
        has_usb = any(node.transport == "usb" for node in self.nodes)
        has_bt = any(node.transport == "bluetooth" for node in self.nodes)
        if has_usb and has_bt:
            return "有线+蓝牙"
        if has_bt:
            return "蓝牙"
        return "有线"

    @property
    def has_ptp(self) -> bool:
        """是否声明了精确式触摸板集合 —— 决定有没有滚动和多指。"""
        for node in self.nodes:
            name = node.name.lower()
            if ("触摸板" in node.name or "touch pad" in name or "touchpad" in name
                    or "precision touch" in name):
                return True
        return False

    def primary_node(self) -> TrackpadNode | None:
        if not self.nodes:
            return None
        for node in self.nodes:
            low = node.name.lower()
            if "触摸板" in node.name or "touchpad" in low or "touch pad" in low:
                return node
        for node in self.nodes:
            if "COL02" in node.instance_id.upper():
                return node
        return self.nodes[0]


class _WmiSession:
    """线程内复用的 WMI 连接。"""

    def __init__(self) -> None:
        self._local = threading.local()

    def service(self):
        if win32dynamic is None:
            raise RuntimeError("pywin32 未安装")
        svc = getattr(self._local, "svc", None)
        if svc is None:
            pythoncom.CoInitialize()
            locator = win32dynamic.Dispatch("WbemScripting.SWbemLocator")
            svc = locator.ConnectServer(".", "root\\cimv2")
            self._local.svc = svc
        return svc

    def query(self, wql: str) -> list:
        try:
            return list(self.service().ExecQuery(wql))
        except Exception:
            self._local.svc = None
            try:
                return list(self.service().ExecQuery(wql))
            except Exception:
                return []


_wmi = _WmiSession()


def parse_vid_pid(device_id: str) -> tuple[str, str]:
    """解析 VID/PID，兼容 USB 与蓝牙两种实例 ID 形式。"""
    text = device_id or ""
    vid = ""
    match = _BT_VID_RE.search(text)
    if match:
        vid = match.group(1)[4:].upper()
    else:
        match = _USB_VID_RE.search(text)
        if match:
            vid = match.group(1).upper()
    pid_match = _PID_RE.search(text)
    return vid, (pid_match.group(1).upper() if pid_match else "")


def _transport_of(device_id: str) -> str:
    upper = device_id.upper()
    # 蓝牙 HID 子节点的形式是 HID\{00001124-...}_VID&0001004C_PID&0265&COL01\...
    if "00001124" in upper or "DEV_VID&" in upper or upper.startswith("BTHENUM") or "BTHLE" in upper:
        return "bluetooth"
    if upper.startswith("USB\\") or upper.startswith("HID\\VID_"):
        return "usb"
    return "unknown"


def _apple_trackpad_nodes(cfg) -> list[TrackpadNode]:
    usb_vid = str(cfg.get("device.vid", "05AC")).upper()
    bt_vid = str(cfg.get("device.bt_vid", "004C")).upper()
    pids = {str(p).upper() for p in cfg.get("device.pid_whitelist", [])}
    keywords = [str(k).lower() for k in cfg.get("device.name_keywords", [])]
    explicit = str(cfg.get("device.explicit_instance", "") or "").strip()

    # 蓝牙实例 ID 里没有 USB 的 05AC，所以不能只按 VID 检索，还要按 PID 兜一遍
    likes = [f"DeviceID LIKE '%{usb_vid}%'"]
    for pid in pids:
        likes.append(f"DeviceID LIKE '%PID&{pid}%'")
        likes.append(f"DeviceID LIKE '%PID_{pid}%'")
    rows = _wmi.query(
        "SELECT DeviceID, Name, Status, ConfigManagerErrorCode, Service "
        f"FROM Win32_PnPEntity WHERE {' OR '.join(likes)}"
    )

    nodes: list[TrackpadNode] = []
    for row in rows:
        try:
            device_id = str(row.DeviceID or "")
        except Exception:
            continue
        if not device_id:
            continue
        if explicit:
            if explicit.lower() not in device_id.lower():
                continue
        else:
            dev_vid, dev_pid = parse_vid_pid(device_id)
            if dev_vid not in (usb_vid, bt_vid):
                continue
            name = str(getattr(row, "Name", "") or "")
            pid_ok = dev_pid in pids
            name_ok = any(k in name.lower() for k in keywords)
            if not pid_ok and not name_ok:
                continue
        try:
            error_code = int(getattr(row, "ConfigManagerErrorCode", 0) or 0)
        except Exception:
            error_code = 0
        nodes.append(
            TrackpadNode(
                instance_id=device_id,
                name=str(getattr(row, "Name", "") or ""),
                status=str(getattr(row, "Status", "") or ""),
                error_code=error_code,
                transport=_transport_of(device_id),
                vid=parse_vid_pid(device_id)[0],
                pid=parse_vid_pid(device_id)[1],
                service=str(getattr(row, "Service", "") or ""),
            )
        )
    return nodes


def list_paired_bluetooth() -> dict[str, str]:
    """返回 {MAC: 名称}，读取失败（无权限）时返回空字典。"""
    try:
        import winreg
    except ImportError:  # pragma: no cover
        return {}
    result: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _BTHPORT_DEVICES) as root:
            index = 0
            while True:
                try:
                    sub_name = winreg.EnumKey(root, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(root, sub_name) as sub:
                        raw, _ = winreg.QueryValueEx(sub, "Name")
                    if isinstance(raw, bytes):
                        name = raw.decode("utf-8", "ignore").strip("\x00").strip()
                    else:
                        name = str(raw).strip()
                except OSError:
                    name = ""
                pretty = ":".join(
                    sub_name[i : i + 2] for i in range(0, len(sub_name), 2)
                ).upper()
                result[pretty] = name
    except PermissionError:
        return {}
    except OSError:
        return {}
    return result


def _match_paired(cfg, paired: dict[str, str]) -> tuple[str, str]:
    keywords = [str(k).lower() for k in cfg.get("device.name_keywords", [])]
    for mac, name in paired.items():
        low = name.lower()
        if "trackpad" in low or any(k in low for k in keywords):
            return mac, name
    return "", ""


def find_radio_instance() -> str:
    rows = _wmi.query(
        "SELECT DeviceID, Name, Service FROM Win32_PnPEntity WHERE Service='BTHUSB'"
    )
    for row in rows:
        device_id = str(getattr(row, "DeviceID", "") or "")
        if device_id:
            return device_id
    rows = _wmi.query(
        "SELECT DeviceID, Name FROM Win32_PnPEntity "
        "WHERE Name LIKE '%Bluetooth Adapter%' OR Name LIKE '%蓝牙适配器%'"
    )
    for row in rows:
        device_id = str(getattr(row, "DeviceID", "") or "")
        if device_id:
            return device_id
    return ""


def get_status(cfg) -> TrackpadStatus:
    try:
        nodes = _apple_trackpad_nodes(cfg)
    except Exception as exc:
        return TrackpadStatus(state=DeviceState.UNKNOWN, message=f"设备枚举失败：{exc}")

    paired = list_paired_bluetooth()
    paired_mac, paired_name = _match_paired(cfg, paired)
    radio_id = ""

    healthy = [n for n in nodes if n.is_healthy]
    if healthy:
        return TrackpadStatus(
            state=DeviceState.CONNECTED,
            nodes=healthy,
            paired_mac=paired_mac,
            paired_name=paired_name,
            radio_id=radio_id,
            message=f"已连接（{_transport_of(healthy[0].instance_id)}）",
        )

    if nodes:
        return TrackpadStatus(
            state=DeviceState.PAIRED_OFFLINE,
            nodes=nodes,
            paired_mac=paired_mac,
            paired_name=paired_name,
            radio_id=radio_id,
            message="设备存在但未就绪",
        )

    if paired_mac:
        return TrackpadStatus(
            state=DeviceState.PAIRED_OFFLINE,
            paired_mac=paired_mac,
            paired_name=paired_name,
            radio_id=radio_id,
            message=f"已配对但未连接：{paired_name or paired_mac}",
        )

    if not paired and pythoncom is not None:
        return TrackpadStatus(
            state=DeviceState.UNPAIRED,
            message="未检测到配对记录（读取注册表可能需要管理员权限）",
        )

    return TrackpadStatus(state=DeviceState.UNPAIRED, message="尚未配对")
