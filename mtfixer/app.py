"""主界面与运行时逻辑。

布局沿用 macOS 系统设置的形态：左侧导航栏 + 右侧卡片式内容，
深浅两套配色，跟随系统或在「高级设置」里手动指定。
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
import winreg
from tkinter import messagebox

from . import (APP_VERSION, artwork, btreconnect, btscan, devices, icons,
               pointer, raster, uikit, winapi)
from .config import APP_TITLE, LOG_DIR, Config
from .devices import DeviceState
from .logbook import AppLog
from .reconnect import ReconnectEngine
from .tray import TrayController

FONT = uikit.FONT

STATE_STYLE = {
    DeviceState.CONNECTED: ("online", "已连接", "#22A04A"),
    DeviceState.PAIRED_OFFLINE: ("offline", "已配对 · 未连接", "#D6980C"),
    DeviceState.UNPAIRED: ("error", "未配对", "#D63830"),
    DeviceState.UNKNOWN: ("unknown", "检测中", "#8E8E93"),
}

TINTS_LIGHT = {
    "online": ("#E7F8EC", "#1E7B3C"),
    "offline": ("#FFF4E0", "#8A5A00"),
    "error": ("#FFEBEA", "#B3261E"),
    "unknown": ("#EFEFF4", "#6B6B70"),
}

TINTS_DARK = {
    "online": ("#17351F", "#4ADE80"),
    "offline": ("#3A2C10", "#FFB84D"),
    "error": ("#3A1A18", "#FF8A80"),
    "unknown": ("#2C2C2E", "#98989D"),
}

NAV = [
    ("overview", "概览", "home"),
    ("gestures", "手势与操作", "tap"),
    ("pointer", "指针与滚动", "cursor"),
    ("device", "设备管理", "trackpad"),
    ("advanced", "高级设置", "sliders"),
]

PAGE_META = {
    "overview": ("概览", "管理你的 Magic Trackpad，查看连接状态与快捷操作。"),
    "gestures": ("手势与操作", "触控板支持的手势，以及每一项由谁在处理。"),
    "pointer": ("指针与滚动", "调整 Windows 侧的指针与滚轮参数，改完立即生效。"),
    "device": ("设备管理", "配对、扫描、重连与驱动绑定状态。"),
    "advanced": ("高级设置", "后台监控、开机自启、外观与日志。"),
    "help": ("帮助与支持", "遇到问题时的处理顺序。"),
    "about": ("关于", "版本与运行环境。"),
}

# 手势清单：(图标, 名称, 说明)
GESTURES = [
    ("tap", "单指轻点", "轻点表面即可点按，代替物理按压"),
    ("tap2", "双指轻点", "辅助点按（右键菜单）"),
    ("arrow_ud", "双指滚动", "上下或左右滚动内容"),
    ("pinch", "双指捏合", "放大或缩小"),
    ("rotate", "双指旋转", "旋转照片或文稿"),
    ("arrow_up", "三指上滑", "调度中心"),
    ("arrow_down", "三指下滑", "显示桌面"),
    ("arrow_lr", "三指左右滑动", "切换全屏 App"),
    ("dot3", "三指拖移", "移动窗口"),
]

# 手势示例轮播：(触点数量, 运动方向, 标题, 说明)
PREVIEWS = [
    (2, None, "双指滚动", "两指在表面滑动，内容随之滚动。"),
    (2, (0.0, 1.0), "双指轻点", "两指同时轻点，弹出右键菜单。"),
    (3, (0.0, -1.0), "三指上滑", "打开调度中心，查看所有窗口与桌面。"),
    (1, None, "单指轻点", "单指轻点代替物理按压，可配置为轻点即点按。"),
]


def load_palette(cfg: Config | None = None) -> dict:
    """按配置或系统主题选择配色。"""
    mode = str(cfg.get("ui.appearance", "auto") or "auto") if cfg else "auto"
    if mode == "light":
        return uikit.LIGHT
    if mode == "dark":
        return uikit.DARK
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            dark = winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        dark = False
    return uikit.DARK if dark else uikit.LIGHT


class _Dots(tk.Canvas):
    """轮播指示点。"""

    def __init__(self, parent, palette, count: int, index: int = 0, bg_key="card"):
        self.p = palette
        self.count = count
        self.index = index
        super().__init__(parent, width=count * 14, height=12, bg=palette[bg_key],
                         highlightthickness=0, bd=0)
        self._paint()

    def _paint(self):
        self.delete("all")
        for i in range(self.count):
            color = self.p["accent"] if i == self.index else self.p["track"]
            raster.circle(self, 2 + i * 14, 4, 5, color)

    def select(self, index: int):
        self.index = index % self.count
        self._paint()


class TrackpadApp:
    def __init__(self, cfg: Config, log: AppLog, enable_tray: bool = True) -> None:
        self.cfg = cfg
        self.log = log
        self.p = load_palette(cfg)
        self.tints = TINTS_DARK if self.p.get("dark") else TINTS_LIGHT
        self.engine = ReconnectEngine(cfg, log)
        self._enable_tray = enable_tray

        self.events: queue.Queue = queue.Queue()
        self.status = None
        self._stop = threading.Event()
        self._busy = False
        self._last_attempt = 0.0
        self._auto_fail = 0
        self._episode = False
        self._popup: tk.Toplevel | None = None
        self._tray: TrayController | None = None
        self._log_seq = 0
        self._takeover_stop = threading.Event()
        self._takeover_running = False
        self._page_key = "overview"
        self._preview_index = 0

        self.root = tk.Tk()
        self.root.title(f"{APP_TITLE} v{APP_VERSION}")
        self.root.configure(bg=self.p["sidebar"])
        self._apply_window_icon()
        self.root.geometry(self.cfg.get("ui.window_geometry") or "1060x760")
        self.root.minsize(920, 640)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_shell()
        self._bind_shortcuts()
        self._capture_pointer_defaults()
        self._start_monitor()
        self._start_tray()
        self.root.after(60, self._apply_titlebar)

        if self.cfg.get("ui.start_minimized", False) and self._tray and self._tray.available:
            self.root.withdraw()

        self.root.after(150, self._pump)

    # ------------------------------------------------------------------ 基础
    def _apply_window_icon(self) -> None:
        """标题栏与任务栏图标。

        打包版的 exe 里已经有图标资源，Windows 会用它；但源码运行时 Tk 会给
        默认的羽毛图标，所以这里显式塞一份 —— 多尺寸 iconphoto 让 Windows
        按 DPI 自己挑，比只给一张大图清晰。
        """
        try:
            photos = [artwork.app_icon(self.root, s) for s in (64, 32, 16)]
            self.root.iconphoto(True, *photos)
            self._icon_photos = photos  # 保持引用，否则 PhotoImage 会被回收
        except Exception:
            pass

    def _label(self, parent, text="", size=10, bold=False, color=None,
               bg_key="card", **kw):
        p = self.p
        return tk.Label(
            parent, text=text, font=(FONT, size, "bold" if bold else "normal"),
            fg=color or p["fg"], bg=p[bg_key], anchor="w", justify="left", **kw
        )

    def _val(self, key: str, fallback):
        value = self.cfg.get(key)
        return fallback if value is None else value

    @staticmethod
    def _int(text, fallback: int) -> int:
        try:
            return int(float(str(text).strip()))
        except (TypeError, ValueError):
            return fallback

    def _apply_titlebar(self) -> None:
        """让系统标题栏跟随配色，避免浅色内容配一条深色标题栏。"""
        try:
            hwnd = self.root.winfo_id()
            parent = winapi.GetParent(hwnd) or hwnd
            winapi.apply_titlebar_theme(parent, self.p.get("dark", False),
                                        self.p["sidebar"], self.p["fg"])
        except Exception:
            pass

    # ------------------------------------------------------------------ 骨架
    def _build_shell(self) -> None:
        p = self.p
        self.shell = tk.Frame(self.root, bg=p["sidebar"])
        self.shell.pack(fill="both", expand=True)

        self.sidebar = uikit.Sidebar(
            self.shell, p, NAV, self._nav_to, width=212,
            brand_title="妙控板", brand_sub="Magic Trackpad 管理",
            search_factory=lambda parent: uikit.SearchField(
                parent, p, "搜索设置…", command=self._on_search, width=188),
        )
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.draw_brand(self._draw_brand)
        self.sidebar.add_tail("help", "帮助与支持", "help")
        self.sidebar.add_tail("about", "关于", "info")

        self.main = tk.Frame(self.shell, bg=p["content"])
        self.main.pack(side="left", fill="both", expand=True)
        self._build_header()

        self.page_host = uikit.ScrollHost(self.main, p)
        self.page_host.pack(fill="both", expand=True, padx=(22, 14), pady=(0, 12))
        self.pages: dict[str, tk.Frame] = {}
        for key, builder in (
            ("overview", self._page_overview),
            ("gestures", self._page_gestures),
            ("pointer", self._page_pointer),
            ("device", self._page_device),
            ("advanced", self._page_advanced),
            ("help", self._page_help),
            ("about", self._page_about),
        ):
            frame = tk.Frame(self.page_host.inner, bg=p["content"])
            builder(frame)
            self.pages[key] = frame

        self._show_page(self._page_key, notify=False)
        self._render_status(self.status) if self.status is not None else None
        self._cycle_preview(0, notify=False)

    def _draw_app_icon(self, canvas: tk.Canvas, size: int) -> None:
        """应用图标：与 assets/app.ico 同一份画法，保证界面内外一致。"""
        canvas.delete("all")
        photo = artwork.app_icon(canvas, size)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.image = photo

    def _draw_brand(self, canvas: tk.Canvas) -> None:
        self._draw_app_icon(canvas, 30)

    def _build_header(self) -> None:
        p = self.p
        self.header = tk.Frame(self.main, bg=p["content"])
        self.header.pack(fill="x", padx=(22, 16), pady=(16, 10))

        left = tk.Frame(self.header, bg=p["content"])
        left.pack(side="left", fill="x", expand=True)
        self.lbl_title = self._label(left, "概览", size=17, bold=True, bg_key="content")
        self.lbl_title.pack(anchor="w")
        self.lbl_subtitle = self._label(left, PAGE_META["overview"][1], size=9,
                                        color=p["sub"], bg_key="content")
        self.lbl_subtitle.pack(anchor="w", pady=(2, 0))

        right = tk.Frame(self.header, bg=p["content"])
        right.pack(side="right")

        self.pill = tk.Canvas(right, width=118, height=26, bg=p["content"],
                              highlightthickness=0)
        self.pill.pack(side="left", padx=(0, 8))
        self._pill_key = ""
        self._pill_text = ""

        self.btn_refresh = uikit.IconButton(
            right, "refresh", self._refresh_now, p, bg_key="content", tip="刷新状态")
        self.btn_refresh.pack(side="left")
        self.btn_help = uikit.IconButton(
            right, "help", lambda: self._nav_to("help"), p, bg_key="content", tip="帮助与支持")
        self.btn_help.pack(side="left", padx=(2, 0))

    def _paint_pill(self, key: str, text: str) -> None:
        if (key, text) == (self._pill_key, self._pill_text):
            return
        self._pill_key, self._pill_text = key, text
        tint_bg, tint_fg = self.tints.get(key, self.tints["unknown"])
        self.pill.delete("all")
        raster.rect(self.pill, 0, 0, 118, 26, 13, tint_bg)
        raster.circle(self.pill, 11, 10, 6, tint_fg)
        self.pill.create_text(24, 13, anchor="w", text=text, font=(FONT, 9), fill=tint_fg)

    # ------------------------------------------------------------------ 导航
    def _nav_to(self, key: str) -> None:
        self._show_page(key)

    def _on_search(self, text: str) -> None:
        if getattr(self, "sidebar", None) is not None:
            self.sidebar.filter(text)

    def _show_page(self, key: str, notify: bool = True) -> None:
        if key not in self.pages:
            return
        self._page_key = key
        for name, frame in self.pages.items():
            if name == key:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()
        self.sidebar.select(key)
        title, subtitle = PAGE_META.get(key, ("", ""))
        self.lbl_title.configure(text=title)
        self.lbl_subtitle.configure(text=subtitle)
        self.page_host.reset_scroll()
        if notify:
            self.cfg.set("ui.last_pane_key", key)
            try:
                index = [k for k, _, _ in NAV].index(key)
            except ValueError:
                index = 0
            self.cfg.set("ui.last_pane", index)

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-r>", lambda _e: self._do_reconnect(manual=True))
        self.root.bind("<Control-t>", lambda _e: self._start_takeover())
        self.root.bind("<Control-q>", lambda _e: self._quit())
        self.root.bind("<F5>", lambda _e: self._refresh_now())
        self.root.bind("<MouseWheel>", lambda e: self.page_host.on_wheel(e))
        for i, (key, _, _) in enumerate(NAV):
            self.root.bind(f"<Control-Key-{i + 1}>", lambda _e, k=key: self._nav_to(k))

    # ------------------------------------------------------------------ 布局助手
    def _columns(self, parent, weights=(3, 2), gap=16):
        """两列布局，按权重固定比例。

        注意不能只靠 grid 的 weight：列宽取「最小宽度」和「子控件请求宽度」的较大值，
        而 tk.Canvas / tk.Text 的默认请求宽度分别是 378px 和 80 字符，
        会把两列顶成一样宽。所以这里显式算出 minsize，同时让容器控件不主导宽度。
        """
        p = self.p
        wrap = tk.Frame(parent, bg=p["content"])
        wrap.pack(fill="x")
        left = tk.Frame(wrap, bg=p["content"])
        right = tk.Frame(wrap, bg=p["content"])
        left.grid(row=0, column=0, sticky="new", padx=(0, gap // 2))
        right.grid(row=0, column=1, sticky="new", padx=(gap // 2, 0))

        total = float(weights[0] + weights[1])

        def on_resize(event):
            usable = max(event.width - gap, 120)
            wrap.columnconfigure(0, minsize=int(usable * weights[0] / total))
            wrap.columnconfigure(1, minsize=int(usable * weights[1] / total))

        wrap.bind("<Configure>", on_resize)
        return left, right

    def _section(self, parent, title: str, note: str = "") -> None:
        self._label(parent, title, size=11, bold=True).pack(anchor="w")
        if note:
            self._label(parent, note, size=8, color=self.p["sub"]).pack(
                anchor="w", pady=(2, 0))

    def _switch_row(self, parent, label, key, default=True, subtitle="", icon=""):
        holder = {}

        def trailing(box):
            tg = uikit.Toggle(box, bool(self._val(key, default)),
                              lambda v: self.cfg.set(key, v), self.p, bg_key="card")
            tg.pack(side="right")
            holder["w"] = tg

        uikit.SettingRow(parent, self.p, label, subtitle, icon=icon,
                         bg_key="card", trailing=trailing).pack(fill="x")
        return holder.get("w")

    def _number_row(self, parent, label, key, low, high, default, suffix="", icon=""):
        holder = {}

        def trailing(box):
            st = uikit.Stepper(box, int(self._val(key, default)), low, high,
                               lambda v: self.cfg.set(key, v), self.p, suffix=suffix)
            st.pack(side="right")
            holder["w"] = st

        uikit.SettingRow(parent, self.p, label, "", icon=icon,
                         bg_key="card", trailing=trailing).pack(fill="x")
        return holder.get("w")

    def _slider_block(self, parent, title, low, high, value, step=1, suffix="",
                      ticks=None, command=None):
        p = self.p
        box = tk.Frame(parent, bg=p["card"])
        box.pack(fill="x", pady=(12, 0))
        head = tk.Frame(box, bg=p["card"])
        head.pack(fill="x")
        self._label(head, title, size=10).pack(side="left")
        val = self._label(head, f"{int(round(value))}{suffix}", size=9, color=p["sub"])
        val.pack(side="right")

        sld = uikit.Slider(box, low, high, value, p, bg_key="card", step=step)
        sld.pack(fill="x", pady=(3, 0))

        def on_change(v):
            val.configure(text=f"{int(round(v))}{suffix}")
            if command:
                command(v)

        sld.command = on_change
        if ticks:
            row = tk.Frame(box, bg=p["card"])
            row.pack(fill="x")
            for i, text in enumerate(ticks):
                lbl = tk.Label(row, text=text, font=(FONT, 8), fg=p["tick"], bg=p["card"])
                if i == 0:
                    lbl.pack(side="left")
                elif i == len(ticks) - 1:
                    lbl.pack(side="right")
                else:
                    lbl.pack(side="left", expand=True)
        return sld, val

    def _hairline(self, parent, pad=(0, 8)):
        sep = tk.Frame(parent, bg=self.p["sep"], height=1)
        sep.pack(fill="x", pady=pad)
        return sep

    # ------------------------------------------------------------------ 概览
    def _page_overview(self, frame) -> None:
        p = self.p
        left, right = self._columns(frame, weights=(3, 2))

        # ---------------- 设备卡
        hero = uikit.Card(left, p, pad=(18, 16))
        hero.pack(fill="x")
        body = hero.body

        top = tk.Frame(body, bg=p["card"])
        top.pack(fill="x")

        art = tk.Canvas(top, width=152, height=104, bg=p["card"], highlightthickness=0)
        art.pack(side="left")
        self._hero_art = art
        self._hero_art_key = None

        info = tk.Frame(top, bg=p["card"])
        info.pack(side="left", fill="both", expand=True, padx=(14, 0))
        self._hero_info = info

        self.lbl_headline = self._label(info, "Magic Trackpad", size=13, bold=True)
        self.lbl_headline.pack(anchor="w")
        self.lbl_model = self._label(info, "Apple Magic Trackpad", size=8, color=p["sub"])
        self.lbl_model.pack(anchor="w", pady=(1, 0))

        state_row = tk.Frame(info, bg=p["card"])
        state_row.pack(anchor="w", pady=(7, 0))
        self.dot = tk.Canvas(state_row, width=10, height=10, bg=p["card"],
                             highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 6))
        self._dot_color = ""
        self.lbl_state = self._label(state_row, "正在检测…", size=9)
        self.lbl_state.pack(side="left")
        self.lbl_badge = uikit.Badge(state_row, p, bg_key="card", size=8, height=18)
        self.lbl_badge.pack(side="left", padx=(8, 0))

        self.row_mac = uikit.InfoRow(info, p, "地址", "—", label_width=42, mono=True)
        self.row_mac.pack(fill="x", pady=(8, 0))
        self.row_driver = uikit.InfoRow(info, p, "驱动", "—", label_width=42)
        self.row_driver.pack(fill="x", pady=(2, 0))
        self.row_ptp = uikit.InfoRow(info, p, "精确式", "—", label_width=42)
        self.row_ptp.pack(fill="x", pady=(2, 0))

        info.bind("<Configure>", self._fit_headline)

        self.lbl_detail = self._label(body, "", size=8, color=p["sub"], wraplength=400)
        self.lbl_detail.pack(anchor="w", pady=(10, 0))

        self.lbl_bt_note = self._label(
            body,
            "蓝牙模式下设备只声明普通鼠标集合（驱动 mouhid），Windows 收不到滚动和多指数据。"
            "插回数据线，或安装 Mac-Precision-Touchpad 签名驱动后即可恢复。",
            size=8, color=p["orange"], wraplength=400,
        )

        self._hairline(body, pad=(0, 10))

        actions = tk.Frame(body, bg=p["card"])
        actions.pack(fill="x")
        tiles = (
            ("refresh", "立即重连", lambda: self._do_reconnect(manual=True)),
            ("power", "等待接管", self._start_takeover),
            ("bluetooth", "蓝牙设置", self._open_bt_settings),
            ("sparkle", "触控板设置", self._open_touchpad_settings),
        )
        self.btn_reconnect = None
        for i, (icon, text, cmd) in enumerate(tiles):
            tile = uikit.ActionTile(actions, p, icon, text, cmd)
            tile.pack(side="left", padx=(0 if i == 0 else 4, 0))
            if i == 0:
                self.btn_reconnect = tile

        self.takeover_bar = tk.Frame(body, bg=p["card"])
        self.lbl_takeover = self._label(self.takeover_bar, "", size=8)
        self.lbl_takeover.pack(side="left", fill="x", expand=True)
        self.btn_takeover_cancel = uikit.PillButton(
            self.takeover_bar, "取消", self._stop_takeover, p, kind="secondary",
            size=8, height=26, min_width=58, bg_key="card")
        self.btn_takeover_cancel.pack(side="right")

        # ---------------- 指针与触控
        pc = uikit.Card(right, p, pad=(18, 16))
        pc.pack(fill="x")
        pbody = pc.body
        self._section(pbody, "指针与触控")
        self.sld_speed, _ = self._slider_block(
            pbody, "跟踪速度", 1, 20,
            int(self._val("pointer.speed", pointer.get_mouse_speed() or 10)),
            ticks=("较慢", "默认", "较快"),
        )
        self.sld_wheel, _ = self._slider_block(
            pbody, "滚轮每格行数", 1, 20,
            int(self._val("pointer.wheel_lines", pointer.get_wheel_lines() or 3)),
            ticks=("少", "默认", "多"),
        )
        link = self._label(pbody, "更多指针设置 →", size=8, color=p["accent_text"])
        link.pack(anchor="w", pady=(10, 0))
        link.configure(cursor="hand2")
        link.bind("<Button-1>", lambda _e: self._nav_to("pointer"))

        # ---------------- 手势清单
        gc = uikit.Card(left, p, pad=(18, 14))
        gc.pack(fill="x", pady=(16, 0))
        gbody = gc.body
        head = tk.Frame(gbody, bg=p["card"])
        head.pack(fill="x", pady=(0, 4))
        self._label(head, "手势与操作", size=11, bold=True).pack(side="left")
        more = self._label(head, "查看全部", size=8, color=p["accent_text"])
        more.pack(side="right")
        more.configure(cursor="hand2")
        more.bind("<Button-1>", lambda _e: self._nav_to("gestures"))

        self._gesture_badges = []
        for i, (icon, title, sub) in enumerate(GESTURES[:5]):
            if i:
                self._hairline(gbody, pad=(0, 0))
            self._gesture_row(gbody, icon, title, sub)

        # ---------------- 手势示例
        vc = uikit.Card(right, p, pad=(18, 14))
        vc.pack(fill="x", pady=(16, 0))
        vbody = vc.body
        self._section(vbody, "手势示例")
        self.preview = tk.Canvas(vbody, height=146, width=1, bg=p["card"],
                                 highlightthickness=0)
        self.preview.pack(fill="x", pady=(8, 0))
        self._preview_key = None
        # 首次构建时画布宽度还是 1，必须等布局定下来再按真实宽度重画
        self.preview.bind("<Configure>", lambda _e: self._paint_preview())

        self.lbl_preview_title = self._label(vbody, "", size=11, bold=True)
        self.lbl_preview_title.pack(anchor="w", pady=(10, 0))
        self.lbl_preview_sub = self._label(vbody, "", size=8, color=p["sub"],
                                           wraplength=244)
        self.lbl_preview_sub.pack(anchor="w", pady=(2, 0))

        nav_row = tk.Frame(vbody, bg=p["card"])
        nav_row.pack(fill="x", pady=(10, 0))
        uikit.IconButton(nav_row, "chevron_left", lambda: self._cycle_preview(-1),
                         p, size=26, icon_size=14).pack(side="left")
        self.dots = _Dots(nav_row, p, len(PREVIEWS))
        self.dots.pack(side="left", expand=True)
        uikit.IconButton(nav_row, "chevron", lambda: self._cycle_preview(1),
                         p, size=26, icon_size=14).pack(side="right")

        # ---------------- 使用提示
        tc = uikit.Card(right, p, pad=(18, 14))
        tc.pack(fill="x", pady=(16, 0))
        tbody = tc.body
        self._section(tbody, "使用提示")
        for line in (
            "「设置 → 蓝牙和其他设备 → 触控板」里有更细的手势开关。",
            "蓝牙模式下若没有滚动，装好 Mac-Precision-Touchpad 驱动即可恢复。",
            "「设备管理」里可以清除本机配对记录，解决显示已配对却连不上的问题。",
        ):
            row = tk.Frame(tbody, bg=p["card"])
            row.pack(fill="x", pady=(6, 0))
            dot = tk.Canvas(row, width=10, height=10, bg=p["card"], highlightthickness=0)
            dot.pack(side="left", padx=(0, 6), pady=(4, 0))
            raster.circle(dot, 2, 2, 5, p["accent"])
            tk.Label(row, text=line, font=(FONT, 8), fg=p["sub"], bg=p["card"],
                     anchor="w", justify="left", wraplength=244).pack(
                side="left", fill="x", expand=True)

    def _gesture_row(self, parent, icon, title, sub):
        """手势行：图标 + 名称/说明 + 可用状态。"""
        p = self.p
        row = tk.Frame(parent, bg=p["card"])
        row.pack(fill="x", pady=7)
        box = tk.Canvas(row, width=26, height=26, bg=p["card"], highlightthickness=0)
        box.pack(side="left", padx=(0, 9))
        box.create_image(13, 13, image=icons.glyph(box, icon, 16, p["accent_text"]))
        text = tk.Frame(row, bg=p["card"])
        text.pack(side="left", fill="x", expand=True)
        self._label(text, title, size=9).pack(anchor="w")
        self._label(text, sub, size=8, color=p["sub"]).pack(anchor="w")
        badge = uikit.Badge(row, p, bg_key="card", size=8, height=18)
        badge.set("检测中", p["track"], p["sub"])
        badge.pack(side="right")
        self._gesture_badges.append(badge)
        return badge

    def _fit_headline(self, _event=None) -> None:
        """设备名过长时省略，避免撑破卡片或被硬裁。"""
        raw = getattr(self, "_headline_raw", "") or "Magic Trackpad"
        info = getattr(self, "_hero_info", None)
        if info is None:
            return
        avail = info.winfo_width() - 6
        if avail <= 20:
            # 布局还没算完，先放全文，等 <Configure> 再截
            self.lbl_headline.configure(text=raw)
            return
        self.lbl_headline.configure(text=uikit.ellipsize(raw, 13, avail, bold=True))

    def _cycle_preview(self, delta: int, notify: bool = True) -> None:
        self._preview_index = (self._preview_index + delta) % len(PREVIEWS)
        dots, motion, title, sub = PREVIEWS[self._preview_index]
        self.lbl_preview_title.configure(text=title)
        self.lbl_preview_sub.configure(text=sub)
        self.dots.select(self._preview_index)
        self._paint_preview()

    def _paint_preview(self) -> None:
        canvas = self.preview
        width = max(canvas.winfo_width(), 240)
        height = 146
        dots, motion, _, _ = PREVIEWS[self._preview_index]
        key = (width, height, dots, motion, self.p.get("dark", False))
        if key == self._preview_key:
            return
        self._preview_key = key
        canvas.delete("all")
        photo = artwork.gesture_preview(canvas, width, height,
                                        self.p.get("dark", False), dots, motion)
        canvas.create_image(0, 0, image=photo, anchor="nw")
        canvas.image = photo

    # ------------------------------------------------------------------ 手势页
    def _page_gestures(self, frame) -> None:
        p = self.p
        left, right = self._columns(frame, weights=(3, 2))

        card = uikit.Card(left, p, pad=(18, 14))
        card.pack(fill="x")
        body = card.body
        self._section(body, "手势清单",
                      "这些手势由触控板固件与 Windows 触控板驱动处理，本工具不拦截它们。")
        self._all_gesture_badges = []
        for i, (icon, title, sub) in enumerate(GESTURES):
            if i:
                self._hairline(body, pad=(0, 0))
            row = tk.Frame(body, bg=p["card"])
            row.pack(fill="x", pady=8)
            box = tk.Canvas(row, width=26, height=26, bg=p["card"], highlightthickness=0)
            box.pack(side="left", padx=(0, 9))
            box.create_image(13, 13, image=icons.glyph(box, icon, 16, p["accent_text"]))
            text = tk.Frame(row, bg=p["card"])
            text.pack(side="left", fill="x", expand=True)
            self._label(text, title, size=9).pack(anchor="w")
            self._label(text, sub, size=8, color=p["sub"]).pack(anchor="w")
            badge = uikit.Badge(row, p, bg_key="card", size=8, height=18)
            badge.set("检测中", p["track"], p["sub"])
            badge.pack(side="right")
            self._all_gesture_badges.append(badge)

        rc = uikit.Card(right, p, pad=(18, 16))
        rc.pack(fill="x")
        rbody = rc.body
        self._section(rbody, "由谁处理")
        for title, text in (
            ("触控板固件", "决定触点如何被采样，以及压力感应是否可用。"),
            ("Windows 触控板驱动", "把触点翻译成滚动、缩放、三指手势。装了 "
                                   "Mac-Precision-Touchpad 后由它接管。"),
            ("本工具", "只负责把连接修好，不参与手势处理，也不会拦截输入。"),
        ):
            box = tk.Frame(rbody, bg=p["card"])
            box.pack(fill="x", pady=(10, 0))
            self._label(box, title, size=9, bold=True).pack(anchor="w")
            tk.Label(box, text=text, font=(FONT, 8), fg=p["sub"], bg=p["card"],
                     anchor="w", justify="left", wraplength=244).pack(
                anchor="w", fill="x", pady=(1, 0))

        self._hairline(rbody, pad=(12, 10))
        uikit.PillButton(rbody, "打开 Windows 触控板设置", self._open_touchpad_settings,
                         p, size=9, height=30, bg_key="card").pack(anchor="w")

    # ------------------------------------------------------------------ 指针页
    def _page_pointer(self, frame) -> None:
        p = self.p
        left, right = self._columns(frame, weights=(3, 2))

        card = uikit.Card(left, p, pad=(18, 16))
        card.pack(fill="x")
        body = card.body
        self._section(body, "指针", "这些是 Windows 侧的参数，点「应用」后立即生效。")

        self.sld_speed2, _ = self._slider_block(
            body, "指针速度", 1, 20,
            int(self._val("pointer.speed", pointer.get_mouse_speed() or 10)),
            ticks=("较慢", "默认", "较快"),
        )
        self.sld_dclick, _ = self._slider_block(
            body, "双击间隔", 200, 900,
            int(self._val("pointer.double_click_ms", pointer.get_double_click() or 500)),
            step=50, suffix=" ms",
        )
        self._hairline(body, pad=(14, 6))
        self.tg_accel = self._switch_row(
            body, "提高指针精确度", "pointer.accel_enabled",
            (pointer.get_accel() or (0, 0, 0))[2] != 0,
            subtitle="关闭后指针按 1:1 移动，更适合精细操作",
            icon="cursor",
        )
        self.tg_swap = self._switch_row(
            body, "左右键互换", "pointer.swap_buttons", pointer.get_swap_buttons(),
            subtitle="左手使用时的常见设置", icon="arrow_lr",
        )

        rc = uikit.Card(right, p, pad=(18, 16))
        rc.pack(fill="x")
        rbody = rc.body
        self._section(rbody, "滚动")
        self.sld_wheel2, _ = self._slider_block(
            rbody, "滚轮每格行数", 1, 20,
            int(self._val("pointer.wheel_lines", pointer.get_wheel_lines() or 3)),
            ticks=("少", "默认", "多"),
        )
        self._label(
            rbody,
            "滚动方向（自然滚动）由触控板驱动决定，Windows 用户态改不了；"
            "需要反转请到「设置 → 蓝牙和其他设备 → 触控板」。",
            size=8, color=p["sub"], wraplength=244,
        ).pack(anchor="w", pady=(12, 0))

        self._hairline(rbody, pad=(12, 10))
        btns = tk.Frame(rbody, bg=p["card"])
        btns.pack(fill="x")
        uikit.PillButton(btns, "应用", self._apply_pointer, p, kind="primary",
                         size=9, height=30, bg_key="card").pack(side="left")
        uikit.PillButton(btns, "恢复默认", self._restore_pointer, p, size=9,
                         height=30, bg_key="card").pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------------ 设备页
    def _page_device(self, frame) -> None:
        p = self.p
        left, right = self._columns(frame, weights=(3, 2))

        card = uikit.Card(left, p, pad=(18, 16))
        card.pack(fill="x")
        body = card.body
        self._section(body, "设备详情")
        self.row_dev_name = uikit.InfoRow(body, p, "名称", "—")
        self.row_dev_name.pack(fill="x", pady=(10, 0))
        self.row_dev_state = uikit.InfoRow(body, p, "状态", "—")
        self.row_dev_state.pack(fill="x", pady=(4, 0))
        self.row_dev_transport = uikit.InfoRow(body, p, "传输", "—")
        self.row_dev_transport.pack(fill="x", pady=(4, 0))
        self.row_dev_mac = uikit.InfoRow(body, p, "配对地址", "—", mono=True)
        self.row_dev_mac.pack(fill="x", pady=(4, 0))
        self.row_dev_driver = uikit.InfoRow(body, p, "驱动", "—")
        self.row_dev_driver.pack(fill="x", pady=(4, 0))
        self.row_dev_nodes = uikit.InfoRow(body, p, "设备节点", "—")
        self.row_dev_nodes.pack(fill="x", pady=(4, 0))
        self.lbl_pair_mac = self._label(body, "", size=8, color=p["sub"], wraplength=400)
        self.lbl_pair_mac.pack(anchor="w", pady=(10, 0))

        # ---------------- 扫描与配对
        sc = uikit.Card(left, p, pad=(18, 16))
        sc.pack(fill="x", pady=(16, 0))
        sbody = sc.body
        self._section(sbody, "扫描与配对",
                      "插着数据线时触控板不广播蓝牙，扫描前请先拔线。")
        btns = tk.Frame(sbody, bg=p["card"])
        btns.pack(anchor="w", pady=(10, 8))
        self.btn_scan = uikit.PillButton(btns, "扫描周边设备", self._do_scan, p,
                                         size=9, height=30, bg_key="card")
        self.btn_scan.pack(side="left")
        uikit.PillButton(btns, "打开添加设备", self._open_bt_settings, p, size=9,
                         height=30, bg_key="card").pack(side="left", padx=(8, 0))
        self.btn_unpair = uikit.PillButton(btns, "清除本机配对记录", self._do_unpair, p,
                                           kind="danger", size=9, height=30, bg_key="card")
        self.btn_unpair.pack(side="left", padx=(8, 0))

        self.txt_scan = tk.Text(
            sbody, height=7, width=1, wrap="none", font=("Consolas", 9), bd=0,
            bg=p["card_alt"], fg=p["fg"], relief="flat", highlightthickness=0,
            padx=10, pady=8,
        )
        self.txt_scan.pack(fill="x")
        self.txt_scan.tag_configure("HIT", foreground=p["accent_text"])
        self.txt_scan.configure(state="disabled")
        self._scan_placeholder("尚未扫描")

        # ---------------- 重连阶梯
        lc = uikit.Card(right, p, pad=(18, 16))
        lc.pack(fill="x")
        lbody = lc.body
        self._section(lbody, "重连阶梯", "按顺序尝试，成功即停止。")
        for key, label in (
            ("ladder.targeted_connect", "⓪ 定向连接已配对设备"),
            ("ladder.restart_services", "① 重启蓝牙服务"),
            ("ladder.reset_hid_node", "② 复位触控板设备节点"),
            ("ladder.reset_radio", "③ 复位蓝牙适配器"),
        ):
            self._switch_row(lbody, label, key, key != "ladder.reset_radio")
        self._hairline(lbody, pad=(12, 8))
        self.stp_radio_after = self._number_row(
            lbody, "第 ③ 步触发阈值", "ladder.radio_after_failures", 1, 10, 2, " 次")
        self.stp_settle = self._number_row(
            lbody, "复位后等待", "ladder.radio_settle_sec", 1, 15, 3, " 秒")
        self._label(
            lbody, "第 ③ 步会短暂断开所有蓝牙设备（键盘、耳机）。",
            size=8, color=p["orange"], wraplength=244,
        ).pack(anchor="w", pady=(8, 0))

    # ------------------------------------------------------------------ 高级
    def _page_advanced(self, frame) -> None:
        p = self.p
        left, right = self._columns(frame, weights=(3, 2))

        mc = uikit.Card(left, p, pad=(18, 16))
        mc.pack(fill="x")
        mbody = mc.body
        self._section(mbody, "断连检测")
        self._switch_row(mbody, "启用后台监控", "monitor.enabled",
                         subtitle="定时检查触控板是否在线")
        self._switch_row(mbody, "检测到断开后自动重连", "monitor.auto_reconnect")
        self._switch_row(mbody, "断开时弹出提示", "monitor.popup_on_disconnect")
        self._switch_row(mbody, "重连成功后提示", "monitor.popup_on_success")
        self._hairline(mbody, pad=(12, 8))
        self.stp_interval = self._number_row(
            mbody, "检测间隔", "monitor.interval_sec", 3, 120, 8, " 秒")
        self.stp_attempts = self._number_row(
            mbody, "连续自动重试上限", "monitor.max_attempts", 0, 10, 2, " 次")
        self.stp_cooldown = self._number_row(
            mbody, "两次自动重连最小间隔", "monitor.cooldown_sec", 10, 600, 60, " 秒")

        ac = uikit.Card(left, p, pad=(18, 16))
        ac.pack(fill="x", pady=(16, 0))
        abody = ac.body
        self._section(abody, "开机自启",
                      "通过计划任务以最高权限启动，开机后无需手动提权。")
        row = tk.Frame(abody, bg=p["card"])
        row.pack(anchor="w", pady=(10, 0))
        uikit.PillButton(row, "注册开机自启", lambda: self._toggle_autostart(True), p,
                         size=9, height=30, bg_key="card").pack(side="left")
        uikit.PillButton(row, "取消自启", lambda: self._toggle_autostart(False), p,
                         size=9, height=30, bg_key="card").pack(side="left", padx=(8, 0))

        # ---------------- 外观
        vc = uikit.Card(right, p, pad=(18, 16))
        vc.pack(fill="x")
        vbody = vc.body
        self._section(vbody, "外观")
        self._label(vbody, "配色", size=9).pack(anchor="w", pady=(10, 6))
        modes = ["跟随系统", "浅色", "深色"]
        current = {"auto": 0, "light": 1, "dark": 2}.get(
            str(self.cfg.get("ui.appearance", "auto") or "auto"), 0)
        self.seg_appearance = uikit.Segmented(
            vbody, modes, self._set_appearance, p, index=current,
            height=28, size=9, bg_key="card", equal=True, min_seg=70,
        )
        self.seg_appearance.pack(anchor="w")
        self._label(
            vbody, "「跟随系统」会读取 Windows 的应用主题设置。",
            size=8, color=p["sub"], wraplength=244,
        ).pack(anchor="w", pady=(8, 0))

        # ---------------- 日志
        lc = uikit.Card(right, p, pad=(18, 16))
        lc.pack(fill="x", pady=(16, 0))
        lbody = lc.body
        self._section(lbody, "运行日志")
        self.txt_log = tk.Text(
            lbody, height=12, width=1, wrap="word", font=("Consolas", 8), bd=0,
            bg=p["card_alt"], fg=p["fg"], relief="flat", highlightthickness=0,
            insertbackground=p["fg"], padx=9, pady=7,
        )
        self.txt_log.pack(fill="x", pady=(8, 0))
        self.txt_log.tag_configure("OK", foreground=self.p["green"])
        self.txt_log.tag_configure("WARN", foreground=self.p["orange"])
        self.txt_log.tag_configure("ERROR", foreground=self.p["red"])
        self.txt_log.configure(state="disabled")

        btns = tk.Frame(lbody, bg=p["card"])
        btns.pack(fill="x", pady=(10, 0))
        uikit.IconButton(btns, "folder", lambda: os.startfile(str(LOG_DIR)),
                         p, size=28, icon_size=15).pack(side="left")
        uikit.PillButton(btns, "清空显示", self._clear_log, p, size=8, height=26,
                         bg_key="card").pack(side="left", padx=(6, 0))

        for seq, ts, level, msg in self.log.entries():
            self._append_log(level, msg, ts)
            self._log_seq = seq

    # ------------------------------------------------------------------ 帮助
    def _page_help(self, frame) -> None:
        p = self.p
        card = uikit.Card(frame, p, pad=(20, 18))
        card.pack(fill="x")
        body = card.body
        self._section(body, "连不上时按这个顺序试")
        for i, (title, text) in enumerate((
            ("1　先确认它没连着别的设备",
             "触控板同一时间只能服务一台主机。如果它还挂在 Mac 或 iPad 上，"
             "先在那台设备上断开，或者让它休眠。"),
            ("2　拔掉数据线",
             "插着线时触控板不广播蓝牙，扫描不到，也不会接受新的蓝牙连接。"
             "要无线连接必须先拔线。"),
            ("3　点「立即重连」",
             "针对已配对设备发起定向连接，不影响其他蓝牙设备，也不需要管理员权限。"),
            ("4　点「等待接管」",
             "如果原设备迟迟不释放它，用这个：它会持续尝试 3 分钟，"
             "在你关掉那台设备蓝牙的瞬间自动连上。"),
            ("5　清除本机配对记录再重配",
             "Windows 侧残留的链路密钥会导致「显示已配对却连不上」。"
             "在「设备管理」里清除后，重新添加设备即可。"),
        )):
            if i:
                self._hairline(body, pad=(0, 2))
            self._label(body, title, size=10, bold=True).pack(anchor="w", pady=(10, 0))
            tk.Label(body, text=text, font=(FONT, 9), fg=p["sub"], bg=p["card"],
                     anchor="w", justify="left", wraplength=760).pack(
                anchor="w", fill="x", pady=(3, 2))

        card2 = uikit.Card(frame, p, pad=(20, 18))
        card2.pack(fill="x", pady=(16, 0))
        b2 = card2.body
        self._section(b2, "有些事这个工具做不到")
        for line in (
            "让触控板忘掉上一台主机 —— 那发生在触控板固件里，Windows 侧没有命令入口。"
            "只能在原设备上取消配对。",
            "修改点按力度、手势映射 —— 属于驱动与固件，本工具不介入。",
            "读取电量与序列号 —— Windows 用户态没有可靠的公开来源，所以界面上不显示。",
        ):
            row = tk.Frame(b2, bg=p["card"])
            row.pack(fill="x", pady=(8, 0))
            box = tk.Canvas(row, width=16, height=16, bg=p["card"], highlightthickness=0)
            box.pack(side="left", padx=(0, 8), pady=(2, 0))
            box.create_image(8, 8, image=icons.glyph(box, "warning", 14, p["orange"]))
            tk.Label(row, text=line, font=(FONT, 9), fg=p["sub"], bg=p["card"],
                     anchor="w", justify="left", wraplength=720).pack(
                side="left", fill="x", expand=True)

    # ------------------------------------------------------------------ 关于
    def _page_about(self, frame) -> None:
        p = self.p
        card = uikit.Card(frame, p, pad=(20, 18))
        card.pack(fill="x")
        body = card.body

        head = tk.Frame(body, bg=p["card"])
        head.pack(fill="x")
        art = tk.Canvas(head, width=60, height=60, bg=p["card"], highlightthickness=0)
        art.pack(side="left")
        self._draw_app_icon(art, 60)
        text = tk.Frame(head, bg=p["card"])
        text.pack(side="left", padx=(14, 0))
        self._label(text, APP_TITLE, size=13, bold=True).pack(anchor="w")
        self._label(text, f"版本 {APP_VERSION}", size=9, color=p["sub"]).pack(anchor="w")
        frozen = bool(getattr(sys, "frozen", False))
        self._label(text, "单文件打包" if frozen else "源码运行 · 开发版",
                    size=8, color=p["sub"]).pack(anchor="w")

        self._hairline(body, pad=(16, 10))
        self.row_about_path = uikit.InfoRow(body, p, "数据目录", str(LOG_DIR.parent), mono=True)
        self.row_about_path.pack(fill="x", pady=(4, 0))
        self.row_about_log = uikit.InfoRow(body, p, "日志", str(LOG_DIR / "app.log"), mono=True)
        self.row_about_log.pack(fill="x", pady=(4, 0))
        self.row_about_py = uikit.InfoRow(body, p, "运行环境", "", mono=False)
        self.row_about_py.pack(fill="x", pady=(4, 0))
        self.row_about_py.set(
            f"{'打包版' if frozen else '源码运行'} · Tk "
            f"{self.root.tk.call('info', 'patchlevel')} · "
            f"{'管理员' if winapi.is_admin() else '普通权限'}"
        )

        self._hairline(body, pad=(14, 10))
        btns = tk.Frame(body, bg=p["card"])
        btns.pack(anchor="w")
        uikit.PillButton(btns, "打开数据目录", lambda: os.startfile(str(LOG_DIR.parent)),
                         p, size=9, height=30, bg_key="card").pack(side="left")
        if not winapi.is_admin():
            uikit.PillButton(btns, "以管理员重启", self._relaunch_admin, p, kind="primary",
                             size=9, height=30, bg_key="card").pack(side="left", padx=(8, 0))

    # ------------------------------------------------------------------ 外观
    def _set_appearance(self, index: int) -> None:
        mode = ("auto", "light", "dark")[index]
        self.cfg.set("ui.appearance", mode)
        new_palette = load_palette(self.cfg)
        if new_palette is self.p:
            return
        self.p = new_palette
        self.tints = TINTS_DARK if self.p.get("dark") else TINTS_LIGHT
        self._rebuild()

    def _rebuild(self) -> None:
        """整套界面按新配色重建。

        tkinter 没有主题机制，逐控件改色比重建更容易漏，所以直接重建。
        状态数据在 self.status 里，重建后立刻回填。
        """
        geometry = None
        try:
            geometry = self.root.geometry()
        except tk.TclError:
            pass

        for child in self.root.winfo_children():
            child.destroy()

        self.root.configure(bg=self.p["sidebar"])
        self._pill_key = ""
        self._pill_text = ""
        self._hero_art_key = None
        self._preview_key = None
        self._dot_color = ""

        self._build_shell()
        self._apply_titlebar()
        if self.status is not None:
            self._render_status(self.status)
        if geometry:
            try:
                self.root.geometry(geometry)
            except tk.TclError:
                pass

    # ------------------------------------------------------------------ 状态
    def _render_status(self, status) -> None:
        p = self.p
        key, headline, vivid = STATE_STYLE.get(
            status.state, STATE_STYLE[DeviceState.UNKNOWN])
        tint_bg, tint_fg = self.tints.get(key, self.tints["unknown"])

        self._paint_pill(key, headline)

        if vivid != self._dot_color:
            self._dot_color = vivid
            self.dot.delete("all")
            raster.circle(self.dot, 2, 2, 6, vivid)
        self.lbl_state.configure(text=headline, fg=tint_fg)

        if status.nodes:
            self.lbl_badge.set(status.transport, tint_bg, tint_fg)
            if not self.lbl_badge.winfo_ismapped():
                self.lbl_badge.pack(side="left", padx=(8, 0))
        else:
            self.lbl_badge.pack_forget()

        name = status.paired_name or "Magic Trackpad"
        self._headline_raw = name
        self._fit_headline()
        self.lbl_model.configure(
            text=f"Apple Magic Trackpad · {status.transport}" if status.nodes
            else "Apple Magic Trackpad")

        # 产品图：在线时用亮一点的版本，离线时也照常显示（不伪造断开状态）
        dark = p.get("dark", False)
        art_key = (dark, status.online)
        if art_key != self._hero_art_key:
            self._hero_art_key = art_key
            self._hero_art.delete("all")
            photo = artwork.trackpad(self._hero_art, 150, 102, dark)
            self._hero_art.create_image(1, 1, image=photo, anchor="nw")
            self._hero_art.image = photo

        # 蓝牙模式下补一句说明
        if status.online and status.transport == "蓝牙" and not status.has_ptp:
            if not self.lbl_bt_note.winfo_ismapped():
                self.lbl_bt_note.pack(anchor="w", pady=(6, 0))
        else:
            self.lbl_bt_note.pack_forget()

        node = status.primary_node()
        self.row_mac.set(status.paired_mac or "—")
        self.row_driver.set((node.service or node.name) if node else "—")
        self.row_ptp.set("是" if status.has_ptp else "否",
                         p["fg"] if status.has_ptp else p["orange"])

        # 底部补充说明：在线且健康时不重复显示节点名（上面「驱动」已经写了）
        parts = []
        if status.state is not DeviceState.CONNECTED:
            if node:
                parts.append(node.name or node.instance_id)
            if status.message:
                parts.append(status.message)
        self.lbl_detail.configure(text="　·　".join(parts) if parts else "")
        if parts:
            if not self.lbl_detail.winfo_ismapped():
                self.lbl_detail.pack(anchor="w", pady=(10, 0))
        else:
            self.lbl_detail.pack_forget()

        # 手势可用性：取决于是否声明了精确式触摸板集合
        available = status.has_ptp and status.online
        label = "可用" if available else ("需要驱动" if status.online else "未连接")
        fill = tint_bg if available else p["track"]
        fg = tint_fg if available else p["sub"]
        for badge in getattr(self, "_gesture_badges", []) + getattr(
                self, "_all_gesture_badges", []):
            badge.set(label, fill, fg)

        # 设备页
        for attr, value in (
            ("row_dev_name", name),
            ("row_dev_state", headline),
            ("row_dev_transport", status.transport if status.nodes else "—"),
            ("row_dev_mac", status.paired_mac or "—"),
            ("row_dev_driver", (node.service or node.name) if node else "—"),
            ("row_dev_nodes", f"{len(status.nodes)} 个"),
        ):
            row = getattr(self, attr, None)
            if row is not None:
                row.set(value)

        if getattr(self, "lbl_pair_mac", None) is not None:
            if status.paired_mac:
                self.lbl_pair_mac.configure(
                    text=f"配对名：{status.paired_name or '未命名'}")
            else:
                self.lbl_pair_mac.configure(text="本机没有该触控板的配对记录")

        if self._tray:
            self._tray.set_state(key, headline)

    # ------------------------------------------------------------------ 监控
    def _start_monitor(self) -> None:
        threading.Thread(target=self._monitor_loop, name="monitor", daemon=True).start()

    def _monitor_loop(self) -> None:
        while not self._stop.is_set():
            if self.cfg.get("monitor.enabled", True):
                self._poll_once()
            interval = max(3, self._int(self.cfg.get("monitor.interval_sec", 8), 8))
            self._stop.wait(interval)

    def _start_tray(self) -> None:
        if not self._enable_tray:
            return
        self._tray = TrayController(
            on_open=lambda: self.events.put(("tray_open", None)),
            on_reconnect=lambda: self.events.put(("tray_reconnect", None)),
            on_quit=lambda: self.events.put(("quit", None)),
            log=self.log,
        )
        self._tray.start()

    def _pump(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "status":
                    self._on_status(payload)
                elif kind == "log":
                    self.log.info(str(payload))
                elif kind == "reconnect_start":
                    self._set_busy(True)
                elif kind == "reconnect_done":
                    self._set_busy(False)
                    self._on_reconnect_done(bool(payload))
                elif kind == "takeover_status":
                    self.lbl_takeover.configure(text=str(payload))
                elif kind == "takeover_done":
                    self._on_takeover_done(payload)
                elif kind == "scan":
                    self._fill_scan(payload)
                elif kind == "scan_error":
                    self._scanning = False
                    self.btn_scan.set_enabled(True)
                    self.btn_scan.set_text("扫描周边设备")
                    self._scan_placeholder(f"扫描失败：{payload}")
                    self.log.error(f"蓝牙扫描失败：{payload}")
                elif kind == "unpair":
                    ok, detail = payload
                    (self.log.ok if ok else self.log.warn)(f"清除配对记录：{detail}")
                    self._refresh_now()
                elif kind == "tray_open":
                    self._show_window()
                elif kind == "tray_reconnect":
                    self._do_reconnect(manual=True)
                elif kind == "quit":
                    self._quit()
                    return
        except queue.Empty:
            pass

        for seq, ts, level, msg in self.log.entries_since(self._log_seq):
            self._append_log(level, msg, ts)
            self._log_seq = seq

        self.root.after(180, self._pump)

    def _on_status(self, status) -> None:
        prev = self.status
        self.status = status
        self._render_status(status)

        if status.online:
            if self._episode:
                self._episode = False
                self._auto_fail = 0
            self._close_popup()
            return

        if prev is not None and prev.online:
            self.log.warn("检测到触控板断开")
        self._handle_offline()

    def _handle_offline(self) -> None:
        if self._episode or self._takeover_running:
            return
        self._episode = True

        if self.status is not None and self.status.state is DeviceState.UNPAIRED:
            self.log.warn("触控板尚未与这台电脑配对")
            if self.cfg.get("monitor.popup_on_disconnect", True):
                self._show_popup(
                    "触控板尚未配对",
                    "拔掉数据线，让触控板进入可发现状态，再用「蓝牙设置」添加设备。"
                    "配对成功后本工具会自动接管重连。",
                    show_reconnect=False,
                )
            return

        if not self.cfg.get("monitor.auto_reconnect", True):
            if self.cfg.get("monitor.popup_on_disconnect", True):
                self._show_popup("触控板已断开", "点「立即重连」或「等待接管」恢复连接。")
            return

        max_attempts = self._int(self.cfg.get("monitor.max_attempts", 2), 2)
        if self._auto_fail >= max_attempts:
            if self.cfg.get("monitor.popup_on_disconnect", True):
                self._show_popup(
                    "自动重连已停止",
                    f"连续失败 {self._auto_fail} 次。若触控板还连着别的设备，"
                    "请用「等待接管」：它会一直守着，等你断电或插拔的瞬间自动连上。",
                )
            return

        cooldown = self._int(self.cfg.get("monitor.cooldown_sec", 60), 60)
        if time.time() - self._last_attempt < cooldown:
            return
        self._do_reconnect(manual=False)

    # ------------------------------------------------------------------ 重连
    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        tile = getattr(self, "btn_reconnect", None)
        if tile is not None:
            tile.configure(cursor="arrow" if busy else "hand2")

    def _do_reconnect(self, manual: bool = False) -> None:
        if self._busy:
            if manual:
                self.log.info("正在重连，请稍候")
            return

        self._last_attempt = time.time()
        self._set_busy(True)
        attempts = self._auto_fail

        def worker() -> None:
            ok = False
            try:
                results = self.engine.run(
                    progress=lambda msg: self.events.put(("log", msg)),
                    attempts_so_far=attempts,
                )
                ok = any(r.ok for r in results) or devices.get_status(self.cfg).online
            except Exception as exc:
                self.events.put(("log", f"重连过程异常：{exc}"))
            finally:
                self.events.put(("reconnect_done", ok))

        threading.Thread(target=worker, name="reconnect", daemon=True).start()

    def _on_reconnect_done(self, ok: bool) -> None:
        if ok:
            self._auto_fail = 0
            self._episode = False
            self._close_popup()
            self.log.ok("重连成功")
            if self.cfg.get("monitor.popup_on_success", True):
                self._show_popup("已重新连接", "触控板已恢复工作。", success=True)
            return

        self._auto_fail += 1
        self.log.error("本次重连未能恢复连接")
        if self.cfg.get("monitor.popup_on_disconnect", True):
            need_admin = not winapi.is_admin()
            message = (
                "定向重连没成功，继续修复需要管理员权限。"
                if need_admin
                else "若触控板还连着别的设备，用「等待接管」守着它，断电瞬间会自动连上。"
            )
            self._show_popup("重连失败", message, show_elevate=need_admin)

    # ------------------------------------------------------------------ 接管
    def _start_takeover(self) -> None:
        if self._takeover_running:
            return
        status = self.status
        if status is None:
            self.log.info("正在读取状态，请稍候")
            return
        if status.online:
            self._show_popup("已经连上了", "触控板当前在线，不需要接管。", success=True)
            return
        if not status.paired_mac:
            self._show_popup(
                "需要先配对一次",
                "这台电脑上没有该触控板的配对记录。请拔掉数据线，"
                "在「蓝牙设置」里添加一次；之后所有断连都能自动接管。",
                show_reconnect=False,
            )
            return

        self._takeover_running = True
        self._takeover_stop.clear()
        self.takeover_bar.pack(fill="x", pady=(10, 0))
        self.lbl_takeover.configure(text="正在等待触控板释放…")
        self.log.info("开始守候式接管")

        def worker() -> None:
            ok, detail = self.engine.takeover(
                timeout=180,
                interval=3,
                progress=lambda msg: self.events.put(("takeover_status", msg)),
                should_stop=self._takeover_stop.is_set,
            )
            self.events.put(("takeover_done", (ok, detail)))

        threading.Thread(target=worker, name="takeover", daemon=True).start()

    def _stop_takeover(self) -> None:
        self._takeover_stop.set()
        self.lbl_takeover.configure(text="正在取消…")

    def _on_takeover_done(self, payload) -> None:
        ok, detail = payload
        self._takeover_running = False
        self.takeover_bar.pack_forget()
        if ok:
            self._episode = False
            self._auto_fail = 0
            self.log.ok("接管成功")
            self._show_popup("已接管触控板", "连接已建立，可以开始使用了。", success=True)
        else:
            self.log.warn(f"接管未成功：{detail}")
            if detail != "已取消":
                self._show_popup(
                    "接管未成功",
                    "请确认触控板已关机再开机，且没有停留在另一台设备的连接状态。"
                    "也可以插一下数据线再拔掉，然后重试。",
                )

    # ------------------------------------------------------------------ 扫描
    def _scan_placeholder(self, text: str) -> None:
        if getattr(self, "txt_scan", None) is None:
            return
        self.txt_scan.configure(state="normal")
        self.txt_scan.delete("1.0", "end")
        self.txt_scan.insert("end", text + "\n")
        self.txt_scan.configure(state="disabled")

    def _do_scan(self) -> None:
        if getattr(self, "_scanning", False):
            return
        self._scanning = True
        self.btn_scan.set_enabled(False)
        self.btn_scan.set_text("扫描中…")
        self._scan_placeholder("正在扫描，约 10 秒…")

        def work():
            try:
                found = btscan.scan(timeout_mult=8)
                self.events.put(("scan", found))
            except Exception as exc:
                self.events.put(("scan_error", str(exc)))

        threading.Thread(target=work, daemon=True).start()

    def _fill_scan(self, found) -> None:
        self._scanning = False
        self.btn_scan.set_enabled(True)
        self.btn_scan.set_text("扫描周边设备")
        self.txt_scan.configure(state="normal")
        self.txt_scan.delete("1.0", "end")
        if not found:
            self.txt_scan.insert("end", "没有发现任何设备。请确认蓝牙已开启，且触控板已拔线。\n")
        else:
            self.txt_scan.insert("end", f"发现 {len(found)} 个设备\n\n")
            for dev in sorted(found, key=lambda d: (not btscan.looks_apple(d), d.name)):
                tag = "HIT" if btscan.looks_apple(dev) else ""
                self.txt_scan.insert("end", f"{dev.mac}   {dev.label}\n", tag)
        self.txt_scan.configure(state="disabled")
        hits = [d for d in found if btscan.looks_apple(d)]
        if hits:
            self.log.ok(f"扫描到疑似 Apple 设备：{hits[0].label}")
        else:
            self.log.info(f"扫描完成，发现 {len(found)} 个设备，未见 Apple 触控板")

    def _do_unpair(self) -> None:
        status = self.status
        mac = status.paired_mac if status else ""
        if not mac:
            messagebox.showinfo(
                "没有配对记录",
                "本机没有这台触控板的蓝牙配对记录，无需清除。\n\n"
                "要让它出现在蓝牙列表里，请拔掉数据线，然后在「设备管理」里扫描。",
                parent=self.root,
            )
            return
        if not messagebox.askyesno(
            "清除本机配对记录",
            f"将删除本机对 {mac} 的配对记录和链路密钥。\n\n"
            "清除后需要重新配对才能用蓝牙连接。确定继续？",
            parent=self.root,
        ):
            return

        def work():
            try:
                ok, detail = btreconnect.remove_local_pairing(mac)
                self.events.put(("unpair", (ok, detail)))
            except Exception as exc:
                self.events.put(("unpair", (False, str(exc))))

        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------------ 弹窗
    def _show_popup(self, title: str, message: str, success: bool = False,
                    show_reconnect: bool = True, show_elevate: bool = False) -> None:
        if self._popup is not None:
            try:
                if self._popup.winfo_exists():
                    self._popup.destroy()
            except tk.TclError:
                pass
            self._popup = None

        p = self.p
        top = tk.Toplevel(self.root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=p["card"])
        self._popup = top

        accent = p["green"] if success else p["orange"]
        shell = tk.Frame(top, bg=p["card"], highlightthickness=1,
                         highlightbackground=p["border"])
        shell.pack(fill="both", expand=True)
        tk.Frame(shell, bg=accent, height=3).pack(fill="x")

        body = tk.Frame(shell, bg=p["card"])
        body.pack(fill="both", expand=True, padx=18, pady=14)

        self._label(body, title, size=12, bold=True).pack(anchor="w")
        tk.Label(body, text=message, font=(FONT, 9), fg=p["sub"], bg=p["card"],
                 anchor="w", justify="left", wraplength=320).pack(anchor="w", pady=(6, 12))

        btns = tk.Frame(body, bg=p["card"])
        btns.pack(fill="x")

        def do_reconnect():
            self._close_popup()
            self._do_reconnect(manual=True)

        if show_reconnect:
            uikit.PillButton(btns, "立即重连", do_reconnect, p, kind="primary",
                             size=9, height=30, bg_key="card").pack(side="left")
        if show_elevate:
            uikit.PillButton(btns, "以管理员重启", self._relaunch_admin, p,
                             size=9, height=30, bg_key="card").pack(side="left", padx=(6, 0))
        if show_reconnect or show_elevate:
            uikit.PillButton(btns, "蓝牙设置", self._open_bt_settings, p,
                             size=9, height=30, bg_key="card").pack(side="left", padx=(6, 0))
        else:
            uikit.PillButton(btns, "打开蓝牙设置", self._open_bt_settings, p,
                             kind="primary", size=9, height=30,
                             bg_key="card").pack(side="left")
        uikit.PillButton(btns, "关闭", self._close_popup, p, kind="ghost",
                         size=9, height=30, bg_key="card").pack(side="right")

        top.update_idletasks()
        width, height = max(380, top.winfo_reqwidth()), top.winfo_reqheight()
        screen_w, screen_h = top.winfo_screenwidth(), top.winfo_screenheight()
        top.geometry(f"{width}x{height}+{screen_w - width - 24}+{screen_h - height - 64}")
        top.after(25000, self._close_popup)

    def _close_popup(self) -> None:
        if self._popup is None:
            return
        try:
            self._popup.destroy()
        except tk.TclError:
            pass
        self._popup = None

    # ------------------------------------------------------------------ 指针
    def _apply_pointer(self) -> None:
        accel_on = self.tg_accel.value
        values = {
            "speed": int(round(self.sld_speed2.get())),
            "accel_threshold1": 6 if accel_on else 0,
            "accel_threshold2": 10 if accel_on else 0,
            "accel_factor": 1 if accel_on else 0,
            "wheel_lines": int(round(self.sld_wheel2.get())),
            "double_click_ms": int(round(self.sld_dclick.get())),
            "swap_buttons": bool(self.tg_swap.value),
        }
        problems = pointer.apply(values)
        for key, value in values.items():
            self.cfg.set("pointer." + key, value, save=False)
        self.cfg.set("pointer.accel_enabled", accel_on, save=False)
        self.cfg.save()

        if problems:
            self.log.warn("部分设置未生效：" + "、".join(problems))
        else:
            self.log.ok("指针设置已应用")
            # 概览页的两个滑块保持同步
            for attr, key in (("sld_speed", "speed"), ("sld_wheel", "wheel_lines")):
                widget = getattr(self, attr, None)
                if widget is not None:
                    widget.set(values[key])

    def _restore_pointer(self) -> None:
        defaults = self.cfg.get("pointer.defaults") or {}
        if not defaults:
            return
        problems = pointer.apply(defaults)
        self.sld_speed2.set(defaults.get("speed") or 10)
        self.tg_accel.set(bool(defaults.get("accel_factor")))
        self.sld_wheel2.set(defaults.get("wheel_lines") or 3)
        self.sld_dclick.set(defaults.get("double_click_ms") or 500)
        self.tg_swap.set(bool(defaults.get("swap_buttons")))
        if problems:
            self.log.warn("恢复默认时部分失败：" + "、".join(problems))
        else:
            self.log.ok("已恢复默认指针设置")

    # ------------------------------------------------------------------ 其他
    def _capture_pointer_defaults(self) -> None:
        if not self.cfg.get("pointer.defaults"):
            self.cfg.set("pointer.defaults", pointer.snapshot())

    def _open_bt_settings(self) -> None:
        try:
            os.startfile("ms-settings:bluetooth")
        except OSError:
            self.log.warn("无法打开系统蓝牙设置")

    def _open_touchpad_settings(self) -> None:
        try:
            os.startfile("ms-settings:devices-touchpad")
        except OSError:
            pass

    def _refresh_now(self) -> None:
        threading.Thread(target=self._poll_once, daemon=True).start()

    def _poll_once(self) -> None:
        try:
            self.events.put(("status", devices.get_status(self.cfg)))
        except Exception as exc:
            self.events.put(("log", f"状态检测异常：{exc}"))

    def _append_log(self, level: str, message: str, ts=None) -> None:
        widget = getattr(self, "txt_log", None)
        if widget is None:
            return
        stamp = ts.strftime("%H:%M:%S") if hasattr(ts, "strftime") else time.strftime("%H:%M:%S")
        widget.configure(state="normal")
        widget.insert("end", f"[{stamp}] {message}\n",
                      level if level in ("OK", "WARN", "ERROR") else "")
        widget.see("end")
        widget.configure(state="disabled")

    def _clear_log(self) -> None:
        widget = getattr(self, "txt_log", None)
        if widget is None:
            return
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.configure(state="disabled")

    def _toggle_autostart(self, enable: bool) -> None:
        if enable and not winapi.is_admin():
            self.log.warn("注册高权限开机自启需要先以管理员身份运行")
            return
        task = str(self.cfg.get("startup.task_name", "MagicTrackpadFixer"))
        if enable:
            exe, params = winapi.current_exe_command()
            script = (
                f"$a = New-ScheduledTaskAction -Execute {winapi.ps_quote(exe)} "
                f"-Argument {winapi.ps_quote(params)}\n"
                "$t = New-ScheduledTaskTrigger -AtLogOn\n"
                "$p = New-ScheduledTaskPrincipal -UserId \"$env:USERDOMAIN\\$env:USERNAME\" "
                "-LogonType Interactive -RunLevel Highest\n"
                f"Register-ScheduledTask -TaskName {winapi.ps_quote(task)} "
                "-Action $a -Trigger $t -Principal $p -Force | Out-Null\n"
                "Write-Output 'OK'\n"
            )
        else:
            script = (
                f"Unregister-ScheduledTask -TaskName {winapi.ps_quote(task)} "
                "-Confirm:$false -ErrorAction Stop\nWrite-Output 'OK'\n"
            )
        code, out, err = winapi.run_ps(script, timeout=60)
        if code == 0 and "OK" in out:
            self.cfg.set("startup.registered", enable)
            self.log.ok("已注册开机自启" if enable else "已取消开机自启")
        else:
            self.log.error(f"计划任务操作失败：{err or out}")

    def _relaunch_admin(self) -> None:
        if winapi.is_admin():
            self.log.info("当前已是管理员权限")
            return
        if winapi.relaunch_as_admin():
            self._quit()
        else:
            self.log.warn("提权被取消或失败")

    def _show_window(self) -> None:
        try:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            pass

    def _on_close(self) -> None:
        if self.cfg.get("ui.minimize_to_tray", True) and self._tray and self._tray.available:
            self.root.withdraw()
            return
        self._quit()

    def _quit(self) -> None:
        self._stop.set()
        self._takeover_stop.set()
        try:
            self.cfg.set("ui.window_geometry", self.root.geometry())
        except Exception:
            pass
        if self._tray:
            self._tray.stop()
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.mainloop()


def _parse_action(argv: list[str]) -> str:
    """解析命令行动作：--reconnect / --takeover。"""
    for arg in argv[1:]:
        low = arg.lower()
        if low in ("--reconnect", "-r", "reconnect"):
            return "reconnect"
        if low in ("--takeover", "-t", "takeover"):
            return "takeover"
    return ""


def _smoke_report(app) -> None:
    """无交互自检：泵事件循环一小会儿，把关键状态写到文件并退出。

    打包成 exe 后没有控制台，所以结果必须落盘才能验证。
    """
    import json as _json

    deadline = time.time() + 2.5
    while time.time() < deadline:
        app.root.update()
        time.sleep(0.05)

    info = {
        "frozen": bool(getattr(sys, "frozen", False)),
        "base_dir": str(LOG_DIR.parent),
        "tk_patchlevel": str(app.root.tk.call("info", "patchlevel")),
        "headline": app.lbl_headline.cget("text"),
        "detail": app.lbl_detail.cget("text"),
        "badge": app.lbl_badge.text,
        "state": app.lbl_state.cget("text"),
        "driver": app.row_driver.lbl.cget("text"),
        "ptp": app.row_ptp.lbl.cget("text"),
        "pages": len(app.pages),
        "page": app._page_key,
        "theme": "dark" if app.p.get("dark") else "light",
        "speed": app.sld_speed.get(),
        "wheel": app.sld_wheel.get(),
        "accel": app.tg_accel.value,
        "admin": winapi.is_admin(),
    }
    out = LOG_DIR / "smoke.json"
    out.write_text(_json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(_json.dumps(info, ensure_ascii=False))
    try:
        app._quit()
    except Exception:
        pass


def main() -> None:
    cfg = Config()
    log = AppLog(LOG_DIR / "app.log")
    smoke = "--smoke" in sys.argv[1:]
    action = _parse_action(sys.argv)
    log.info(
        f"启动 {APP_TITLE} v{APP_VERSION}，管理员={winapi.is_admin()}"
        + (f"，动作={action}" if action else "")
        + ("，自检" if smoke else "")
    )
    app = TrackpadApp(cfg, log, enable_tray=not smoke)
    if smoke:
        _smoke_report(app)
        return
    if action == "reconnect":
        app.root.after(1000, lambda: app._do_reconnect(manual=True))
    elif action == "takeover":
        app.root.after(1000, app._start_takeover)
    app.run()
