"""分级重连引擎：由轻到重逐步尝试恢复蓝牙链路。"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from . import btreconnect, devices, winapi
from .devices import DeviceState

ProgressFn = Callable[[str], None]


@dataclass
class StepResult:
    key: str
    label: str
    ok: bool
    detail: str
    elapsed: float = 0.0
    skipped: bool = False


class ReconnectEngine:
    def __init__(self, cfg, log) -> None:
        self.cfg = cfg
        self.log = log

    # ------------------------------------------------------------------ 基础
    def _status(self):
        return devices.get_status(self.cfg)

    def _connected(self) -> bool:
        try:
            return self._status().online
        except Exception:
            return False

    def _wait_connected(self, timeout: float, interval: float = 0.8) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._connected():
                return True
            time.sleep(interval)
        return False

    def _emit(self, progress: ProgressFn | None, message: str, level: str = "info") -> None:
        getattr(self.log, level, self.log.info)(message)
        if progress:
            try:
                progress(message)
            except Exception:
                pass

    # ------------------------------------------------------------------ 步骤
    def _step_targeted(self, emit, status) -> StepResult:
        """定向重连：只向触控板发起连接，不影响其他蓝牙设备，通常无需管理员。"""
        start = time.monotonic()
        mac = status.paired_mac
        if not mac:
            emit("未找到已配对的触控板，跳过定向重连", "warn")
            return StepResult(
                "targeted", "定向重连", False, "没有已配对的设备地址", 0.0, skipped=True
            )

        info = btreconnect.device_info(mac)
        if info is None:
            emit(f"设备 {mac} 不在经典蓝牙范围内（可能是 BLE 配对），跳过定向重连", "warn")
            return StepResult(
                "targeted", "定向重连", False,
                "该设备不是经典蓝牙（BR/EDR）配对，无法定向连接", 0.0, skipped=True,
            )

        name = str(info.szName or "")
        expected = status.paired_name or ""
        if expected and name and expected.lower() not in name.lower() and name.lower() not in expected.lower():
            emit(f"设备名校验不通过（读到 {name}，期望 {expected}），已放弃以免误连", "warn")
            return StepResult(
                "targeted", "定向重连", False, f"设备名校验不通过：{name}", time.monotonic() - start
            )

        emit(f"步骤 0：向 {name or mac} 发起定向连接（不影响键盘等其他设备）")
        ok, detail = btreconnect.connect(mac, force=True)
        elapsed = time.monotonic() - start
        if ok:
            emit(detail, "ok")
            return StepResult("targeted", "定向重连", True, detail, elapsed)
        emit(detail, "warn")
        return StepResult("targeted", "定向重连", False, detail, elapsed)

    def _step_services(self, emit) -> StepResult:
        start = time.monotonic()
        emit("步骤 1/3：重启蓝牙服务（bthserv、BTAGService）")
        script = r"""
$svcs = @('bthserv','BTAGService')
$bad = @()
foreach ($s in $svcs) {
  try { Restart-Service -Name $s -Force -ErrorAction Stop }
  catch { $bad += ($s + ' -> ' + $_.Exception.Message) }
}
if ($bad.Count -gt 0) { Write-Output ('FAIL:' + ($bad -join ' ; ')) } else { Write-Output 'OK' }
"""
        code, out, err = winapi.run_ps(script, timeout=60)
        elapsed = time.monotonic() - start
        if code == 0 and out.startswith("OK"):
            emit("蓝牙服务已重启", "ok")
            return StepResult("services", "重启蓝牙服务", True, "bthserv / BTAGService 已重启", elapsed)
        detail = out or err or f"返回码 {code}"
        emit(f"蓝牙服务重启失败：{detail}", "warn")
        return StepResult("services", "重启蓝牙服务", False, detail, elapsed)

    def _step_hid(self, emit) -> StepResult:
        start = time.monotonic()
        status = self._status()
        node = status.primary_node()
        if node is None:
            emit("步骤 2/3：设备不在系统中，跳过节点复位", "warn")
            return StepResult(
                "hid", "复位设备节点", False, "设备当前不在系统中，无节点可复位", 0.0, skipped=True
            )
        emit(f"步骤 2/3：复位设备节点 {node.instance_id}")
        script = (
            f"$id = {winapi.ps_quote(node.instance_id)}\n"
            "Disable-PnpDevice -InstanceId $id -Confirm:$false -ErrorAction Stop\n"
            "Start-Sleep -Milliseconds 900\n"
            "Enable-PnpDevice -InstanceId $id -Confirm:$false -ErrorAction Stop\n"
            "Write-Output 'OK'\n"
        )
        code, out, err = winapi.run_ps(script, timeout=40)
        elapsed = time.monotonic() - start
        if code == 0 and "OK" in out:
            emit("设备节点已复位", "ok")
            return StepResult("hid", "复位设备节点", True, node.instance_id, elapsed)
        detail = err or out or f"返回码 {code}"
        emit(f"设备节点复位失败：{detail}", "warn")
        return StepResult("hid", "复位设备节点", False, detail, elapsed)

    def _step_radio(self, emit) -> StepResult:
        start = time.monotonic()
        radio = devices.find_radio_instance()
        if not radio:
            emit("步骤 3/3：未找到蓝牙适配器，跳过", "warn")
            return StepResult(
                "radio", "复位蓝牙适配器", False, "未找到蓝牙适配器节点", 0.0, skipped=True
            )
        settle = int(self.cfg.get("ladder.radio_settle_sec", 3))
        emit(f"步骤 3/3：复位蓝牙适配器（断开约 {settle} 秒，期间所有蓝牙设备会中断）", "warn")
        script = (
            f"$id = {winapi.ps_quote(radio)}\n"
            "Disable-PnpDevice -InstanceId $id -Confirm:$false -ErrorAction Stop\n"
            f"Start-Sleep -Seconds {settle}\n"
            "Enable-PnpDevice -InstanceId $id -Confirm:$false -ErrorAction Stop\n"
            "Write-Output 'OK'\n"
        )
        code, out, err = winapi.run_ps(script, timeout=60)
        elapsed = time.monotonic() - start
        if code == 0 and "OK" in out:
            emit("蓝牙适配器已复位", "ok")
            return StepResult("radio", "复位蓝牙适配器", True, radio, elapsed)
        detail = err or out or f"返回码 {code}"
        emit(f"适配器复位失败：{detail}", "error")
        return StepResult("radio", "复位蓝牙适配器", False, detail, elapsed)

    def _step_manual(self, emit) -> StepResult:
        status = self._status()
        if status.state is DeviceState.UNPAIRED:
            detail = (
                "尚未配对：拔掉数据线（有线时蓝牙不广播），确认它没连在另一台设备上，"
                "然后在「配对」页扫描，或打开「设置 > 蓝牙和其他设备 > 添加设备」。"
            )
        else:
            detail = (
                "请依次尝试：① 让原设备释放它（关闭那台的蓝牙，或让它休眠）；"
                "② 拔掉数据线再插上（可重置链路）；"
                "③ 若仍无效，在「配对」页清除本机配对记录后重新配对。"
            )
        emit(f"自动修复未成功，需要手动介入：{detail}", "warn")
        return StepResult("manual", "手动介入", False, detail, 0.0)

    # ------------------------------------------------------------------ 接管
    def takeover(
        self,
        timeout: float = 180.0,
        interval: float = 3.0,
        progress: ProgressFn | None = None,
        should_stop=None,
    ) -> tuple[bool, str]:
        """守候式接管：持续尝试，直到设备释放出来并连上。

        针对「触控板还连在另一台设备上，不解除就抢不过来」的情况：
        用户只要在等待期间物理断电或插拔一次，程序会在窗口期内自动连上，
        不需要再点任何按钮，也不需要重新配对。
        """
        emit = lambda msg, level="info": self._emit(progress, msg, level)  # noqa: E731

        status = self._status()
        if status.online:
            emit("设备已在线，无需接管", "ok")
            return True, "设备已在线"

        mac = status.paired_mac
        if not mac:
            emit("这台电脑上没有该触控板的配对记录，需要先配对一次", "error")
            return False, "尚未配对"

        deadline = time.monotonic() + timeout
        attempt = 0
        while time.monotonic() < deadline:
            if should_stop and should_stop():
                emit("已取消等待接管", "warn")
                return False, "已取消"

            attempt += 1
            ok, detail = btreconnect.connect(mac, force=True)
            emit(f"第 {attempt} 次尝试：{detail}")

            if self._wait_connected(2.5):
                emit("接管成功，触控板已连接", "ok")
                return True, "接管成功"

            remaining = int(deadline - time.monotonic())
            if remaining <= 0:
                break
            emit(f"尚未连上，剩余 {remaining} 秒。请让原设备释放它（关闭那台的蓝牙或让它休眠），或拔掉数据线让它重新广播")

            waited = 0.0
            while waited < interval:
                if should_stop and should_stop():
                    emit("已取消等待接管", "warn")
                    return False, "已取消"
                time.sleep(0.25)
                waited += 0.25

        emit(f"等待 {int(timeout)} 秒仍未连上", "error")
        return False, "等待超时"

    # ------------------------------------------------------------------ 主流程
    def run(
        self,
        progress: ProgressFn | None = None,
        force_radio: bool = False,
        attempts_so_far: int = 0,
    ) -> list[StepResult]:
        emit = lambda msg, level="info": self._emit(progress, msg, level)  # noqa: E731
        results: list[StepResult] = []

        status = self._status()
        if status.online:
            emit("触控板已在线，无需重连", "ok")
            return results

        emit(f"开始重连，当前状态：{status.message}")

        # 步骤 0：定向重连，不影响其他蓝牙设备，通常无需管理员
        if self.cfg.get("ladder.targeted_connect", True):
            results.append(self._step_targeted(emit, status))
            if self._wait_connected(8):
                emit("触控板已恢复连接", "ok")
                return results

        # 后续步骤需要管理员权限
        if not winapi.is_admin():
            emit("后续修复步骤需要管理员权限，请以管理员身份运行本程序", "error")
            results.append(
                StepResult("admin", "管理员权限", False, "定向重连未成功，后续步骤需要管理员权限")
            )
            return results

        if self.cfg.get("ladder.restart_services", True):
            results.append(self._step_services(emit))
            if self._wait_connected(8):
                emit("触控板已恢复连接", "ok")
                return results

        if self.cfg.get("ladder.reset_hid_node", True):
            results.append(self._step_hid(emit))
            if self._wait_connected(6):
                emit("触控板已恢复连接", "ok")
                return results

        want_radio = force_radio or bool(self.cfg.get("ladder.reset_radio", False)) or (
            attempts_so_far >= int(self.cfg.get("ladder.radio_after_failures", 2))
        )
        if want_radio:
            results.append(self._step_radio(emit))
            if self._wait_connected(15):
                emit("触控板已恢复连接", "ok")
                return results

        results.append(self._step_manual(emit))
        return results
