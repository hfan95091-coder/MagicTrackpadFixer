"""系统托盘图标：状态着色 + 右键菜单。

托盘图标和主图标共用同一个剪影：宽高比 1.36 的圆角板 + 两个触点。
区别只在着色 —— 托盘不做渐变，直接用状态色填充，因为 16px 的托盘图标上
渐变看不出来，而「绿/黄/红/灰」这层信息必须一眼可读。
两个触点做成挖空（透明），这样在浅色和深色任务栏上都不会糊掉。
"""

from __future__ import annotations

import threading

try:
    import pystray
    from PIL import Image, ImageDraw

    HAS_TRAY = True
except Exception:  # pragma: no cover
    pystray = None
    HAS_TRAY = False

STATE_COLORS = {
    "online": (34, 160, 74),
    "offline": (214, 152, 12),
    "error": (214, 56, 48),
    "unknown": (128, 132, 138),
}


def _make_image(color: tuple[int, int, int], size: int = 64):
    """状态色填充的触控板剪影，触点为挖空。"""
    S = size * 4
    # 0.66 是宽度约束下的上限：tw = th*1.36 不能超过画布，再大就裁边了。
    th = int(S * 0.66)
    tw = int(th * 1.36)
    tx, ty = (S - tw) // 2, (S - th) // 2
    rad = max(2, int(th * 0.16))

    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle([tx, ty, tx + tw, ty + th], radius=rad, fill=255)
    r = th * 0.10
    cy = ty + th * 0.62
    for cx in (tx + tw * 0.36, tx + tw * 0.64):
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=0)

    img = Image.new("RGBA", (S, S), color + (255,))
    img.putalpha(m)
    return img.resize((size, size), Image.LANCZOS)


class TrayController:
    def __init__(self, on_open, on_reconnect, on_quit, log) -> None:
        self.on_open = on_open
        self.on_reconnect = on_reconnect
        self.on_quit = on_quit
        self.log = log
        self._icon = None
        self._thread: threading.Thread | None = None
        self._state = "unknown"
        self._text = "状态未知"

    @property
    def available(self) -> bool:
        return HAS_TRAY

    def start(self) -> None:
        if not HAS_TRAY:
            self.log.warn("pystray 不可用，托盘图标已禁用")
            return
        menu = pystray.Menu(
            pystray.MenuItem("打开主界面", lambda: self.on_open(), default=True),
            pystray.MenuItem("立即重连", lambda: self.on_reconnect()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(lambda item: self._text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda: self.on_quit()),
        )
        self._icon = pystray.Icon(
            "mtfixer", _make_image(STATE_COLORS["unknown"]), "Magic Trackpad 连接助手", menu
        )
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._icon.run()
        except Exception as exc:  # pragma: no cover
            self.log.warn(f"托盘图标运行失败：{exc}")

    def set_state(self, state: str, text: str) -> None:
        self._state = state
        self._text = text
        if not self._icon:
            return
        try:
            self._icon.icon = _make_image(STATE_COLORS.get(state, STATE_COLORS["unknown"]))
            self._icon.title = f"Magic Trackpad 连接助手 — {text}"
            self._icon.update_menu()
        except Exception:
            pass

    def stop(self) -> None:
        if self._icon:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
