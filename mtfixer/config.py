"""配置管理：JSON 持久化，默认值深度合并，线程安全写入。"""

from __future__ import annotations

import copy
import json
import os
import sys
import threading
from pathlib import Path
from typing import Any

APP_NAME = "MagicTrackpadFixer"
APP_TITLE = "Magic Trackpad 连接助手"


def _base_dir() -> Path:
    """数据目录。

    源码运行时用项目目录；打包成 exe 后必须换地方 ——
    onefile 模式的 __file__ 指向临时解压目录，进程退出就被清空，
    配置和日志会莫名其妙丢失。
    """
    if getattr(sys, "frozen", False):
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME
        root.mkdir(parents=True, exist_ok=True)
        return root
    return Path(__file__).resolve().parent.parent


BASE_DIR = _base_dir()
CONFIG_PATH = BASE_DIR / "config.json"
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_CONFIG: dict[str, Any] = {
    "device": {
        "vid": "05AC",
        "bt_vid": "004C",
        "pid_whitelist": ["0265", "13A4", "030D", "0324"],
        "name_keywords": [
            "trackpad", "触控板", "妙控板",
            # 装了 Mac-Precision-Touchpad 之后节点会改名
            "apple precision touch", "multi-touch trackpad",
        ],
        "explicit_instance": "",
    },
    "monitor": {
        "enabled": True,
        "interval_sec": 8,
        "auto_reconnect": True,
        "max_attempts": 2,
        "cooldown_sec": 60,
        "popup_on_disconnect": True,
        "popup_on_success": True,
    },
    "ladder": {
        "targeted_connect": True,
        "restart_services": True,
        "reset_hid_node": True,
        "reset_radio": False,
        "radio_after_failures": 2,
        "radio_settle_sec": 3,
    },
    "pointer": {
        "speed": None,
        "accel_enabled": None,
        "accel_threshold1": None,
        "accel_threshold2": None,
        "accel_factor": None,
        "wheel_lines": None,
        "double_click_ms": None,
        "swap_buttons": None,
    },
    "ui": {
        "minimize_to_tray": True,
        "start_minimized": False,
        "window_geometry": "",
        "appearance": "auto",
        "last_pane": 0,
        "last_pane_key": "overview",
    },
    "startup": {
        "registered": False,
        "task_name": "MagicTrackpadFixer",
    },
}


def _deep_merge(base: dict, override: dict) -> dict:
    """把 override 合并进 base 的副本，嵌套字典递归合并。"""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if key in out and isinstance(out[key], dict) and isinstance(value, dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    def __init__(self, path: Path = CONFIG_PATH) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                self._data = copy.deepcopy(DEFAULT_CONFIG)
                self._flush_locked()
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("配置文件根节点不是对象")
                self._data = _deep_merge(DEFAULT_CONFIG, raw)
            except Exception:
                backup = self.path.with_suffix(".json.bak")
                try:
                    self.path.replace(backup)
                except OSError:
                    pass
                self._data = copy.deepcopy(DEFAULT_CONFIG)
                self._flush_locked()

    def _flush_locked(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            tmp.replace(self.path)
        except OSError:
            pass

    def save(self) -> None:
        with self._lock:
            self._flush_locked()

    def get(self, dotted: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in dotted.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return node

    def set(self, dotted: str, value: Any, save: bool = True) -> None:
        with self._lock:
            parts = dotted.split(".")
            node = self._data
            for part in parts[:-1]:
                if part not in node or not isinstance(node[part], dict):
                    node[part] = {}
                node = node[part]
            node[parts[-1]] = value
            if save:
                self._flush_locked()

    @property
    def data(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)
