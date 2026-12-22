"""应用日志：内存环形缓冲 + 文件轮转，供界面实时显示。"""

from __future__ import annotations

import logging
import threading
from collections import deque
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path


class AppLog:
    def __init__(self, path: Path, capacity: int = 800) -> None:
        self.path = path
        self._buf: deque[tuple[int, datetime, str, str]] = deque(maxlen=capacity)
        self._seq = 0
        self._lock = threading.Lock()

        path.parent.mkdir(parents=True, exist_ok=True)
        self._logger = logging.getLogger("mtfixer")
        self._logger.setLevel(logging.DEBUG)
        self._logger.propagate = False
        if not self._logger.handlers:
            handler = RotatingFileHandler(
                path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
            )
            self._logger.addHandler(handler)

    def _write(self, level: str, message: str) -> None:
        with self._lock:
            self._seq += 1
            self._buf.append((self._seq, datetime.now(), level, message))
        try:
            getattr(self._logger, level.lower(), self._logger.info)(message)
        except Exception:
            pass

    def info(self, message: str) -> None:
        self._write("INFO", message)

    def ok(self, message: str) -> None:
        self._write("OK", message)

    def warn(self, message: str) -> None:
        self._write("WARN", message)

    def error(self, message: str) -> None:
        self._write("ERROR", message)

    def entries(self) -> list[tuple[int, datetime, str, str]]:
        with self._lock:
            return list(self._buf)

    def last_seq(self) -> int:
        with self._lock:
            return self._seq

    def entries_since(self, seq: int) -> list[tuple[int, datetime, str, str]]:
        with self._lock:
            return [item for item in self._buf if item[0] > seq]
