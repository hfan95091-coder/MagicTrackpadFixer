"""Apple HIG 风格的 tkinter 控件库。

tkinter 原生没有圆角、没有 iOS 开关、没有侧边栏，这里用 Canvas 全部自绘。
圆角一律走 raster.py 的单多边形 + BOX 降采样，避免拼装画法的接缝断点。
图标一律走 icons.py 的几何字形，避免 Unicode 符号在不同字体下的粗细漂移。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import icons, raster

FONT = "Microsoft YaHei UI"

# 调色板按 macOS 设置面板取色：
# sidebar 比 content 略暗/略亮，卡片浮在最上层，选中项用系统蓝填充。
LIGHT = {
    "dark": False,
    "bg": "#F6F6F9",
    "content": "#F6F6F9",
    "sidebar": "#EDEDF2",
    "card": "#FFFFFF",
    "card_alt": "#F4F4F7",
    "field": "#FFFFFF",
    "fg": "#1D1D1F",
    "sub": "#86868B",
    "sep": "#E4E4EA",
    "border": "#DCDCE3",
    "accent": "#0A7CFF",
    "accent_hi": "#0069E0",
    "accent_text": "#0A6FDB",
    "accent_soft": "#E7F1FF",
    "nav_fg": "#3C3C43",
    "nav_hover": "#E1E1E8",
    "nav_sel": "#0A7CFF",
    "nav_sel_fg": "#FFFFFF",
    "track": "#E6E6EB",
    "seg_bg": "#E9E9EE",
    "seg_on": "#FFFFFF",
    "green": "#2AA84A",
    "orange": "#E08A00",
    "red": "#D93A30",
    "gray": "#8E8E93",
    "knob": "#FFFFFF",
    "tick": "#A9A9B0",
    "shadow": "#000000",
}

DARK = {
    "dark": True,
    "bg": "#232325",
    "content": "#232325",
    "sidebar": "#1B1B1D",
    "card": "#2C2C2E",
    "card_alt": "#252527",
    "field": "#3A3A3C",
    "fg": "#F2F2F7",
    "sub": "#98989D",
    "sep": "#38383A",
    "border": "#3A3A3C",
    "accent": "#0A84FF",
    "accent_hi": "#409CFF",
    "accent_text": "#4CA2FF",
    "accent_soft": "#12304F",
    "nav_fg": "#D4D4D9",
    "nav_hover": "#2A2A2C",
    "nav_sel": "#0A84FF",
    "nav_sel_fg": "#FFFFFF",
    "track": "#3A3A3C",
    "seg_bg": "#3A3A3C",
    "seg_on": "#636366",
    "green": "#32D74B",
    "orange": "#FFA21F",
    "red": "#FF453A",
    "gray": "#8E8E93",
    "knob": "#FFFFFF",
    "tick": "#6E6E73",
    "shadow": "#000000",
}


def measure(text: str, size: int = 10, weight: str = "normal") -> int:
    return tkfont.Font(family=FONT, size=size, weight=weight).measure(text)


def ellipsize(text: str, size: int, max_px: int, bold: bool = False) -> str:
    """按像素宽度截断并补省略号。

    tk.Label 没有自动省略，超出容器的部分会被硬裁掉半个字 ——
    比截断加省略号难看得多，所以这里自己算。
    """
    if max_px <= 0 or not text:
        return ""
    f = tkfont.Font(family=FONT, size=size, weight="bold" if bold else "normal")
    if f.measure(text) <= max_px:
        return text
    tail = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if f.measure(text[:mid] + tail) <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + tail


def attach_focus(widget: tk.Canvas, repaint) -> None:
    """让 Canvas 控件可被 Tab 聚焦，并响应鼠标点击取焦。"""
    widget._focused = False
    try:
        widget.configure(takefocus=1)
    except tk.TclError:
        return

    def on_in(_event):
        widget._focused = True
        repaint()

    def on_out(_event):
        widget._focused = False
        repaint()

    widget.bind("<FocusIn>", on_in, add="+")
    widget.bind("<FocusOut>", on_out, add="+")
    widget.bind("<Button-1>", lambda _e: widget.focus_set(), add="+")


def is_focused(widget) -> bool:
    return bool(getattr(widget, "_focused", False))


# --------------------------------------------------------------------- 容器
class Card(tk.Frame):
    """圆角卡片，内容放在 self.body 里。

    结构上刻意让 body 用 pack 正常参与布局，背景画布用 place 铺满并
    **不参与尺寸计算**。之前是「画布 + create_window 装 body」，
    高度得靠 <Configure> 事件回推；而控件在从未被映射过时收不到这个事件，
    卡片就会永远停在 1px —— 表现为整个页面空白，且只在部分页面复现。
    """

    def __init__(self, parent, palette, radius=14, pad=(18, 16), fill_key="card",
                 border=True, bg_key="content"):
        super().__init__(parent, bg=palette[bg_key])
        self.p = palette
        self.radius = radius
        self.pad_x, self.pad_y = pad
        self.fill_key = fill_key
        self.has_border = border
        self._bg_item = None
        self._bg_size = (0, 0)

        self.canvas = tk.Canvas(self, bg=palette[bg_key], highlightthickness=0, bd=0,
                                width=1, height=1)
        self.canvas.place(x=0, y=0, relwidth=1, relheight=1)

        self.body = tk.Frame(self, bg=palette[fill_key])
        self.body.pack(fill="both", expand=True, padx=self.pad_x, pady=self.pad_y)
        self.body.lift()

        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self._paint(event.width, event.height)

    def _paint(self, width, height):
        width, height = int(width), int(height)
        if width < 4 or height < 4:
            return
        if (width, height) == self._bg_size and self._bg_item is not None:
            return
        border = self.p["sep"] if self.has_border else None
        photo = raster.rounded(
            self.canvas, width, height, self.radius, self.p[self.fill_key], border, 1
        )
        if photo is None:
            return
        if self._bg_item is None:
            self._bg_item = self.canvas.create_image(
                0, 0, image=photo, anchor="nw", tags="cardbg"
            )
        else:
            self.canvas.itemconfigure(self._bg_item, image=photo)
        self._bg_size = (width, height)


class ScrollHost(tk.Frame):
    """可纵向滚动的容器，内容放进 self.inner；内容不超高时自动隐藏滚动条。"""

    def __init__(self, parent, palette, bg_key="content"):
        super().__init__(parent, bg=palette[bg_key])
        self.p = palette
        self.bg_key = bg_key
        self.canvas = tk.Canvas(self, bg=palette[bg_key], highlightthickness=0, bd=0)
        style = ttk.Style(self)
        style.configure(
            "MT.Vertical.TScrollbar",
            background=palette["border"],
            troughcolor=palette[bg_key],
            bordercolor=palette[bg_key],
            arrowcolor=palette["sub"],
            relief="flat",
            width=8,
        )
        style.map("MT.Vertical.TScrollbar", background=[("active", palette["sub"])])
        self.vbar = ttk.Scrollbar(
            self, orient="vertical", command=self.canvas.yview, style="MT.Vertical.TScrollbar"
        )
        self.canvas.configure(yscrollcommand=self._on_set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=palette[bg_key])
        self._win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._sync)
        self.canvas.bind("<Configure>", self._resize)

    def _on_set(self, first, last):
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.vbar.pack_forget()
        elif not self.vbar.winfo_ismapped():
            self.vbar.pack(side="right", fill="y")
        self.vbar.set(first, last)

    def _sync(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _resize(self, event):
        self.canvas.itemconfigure(self._win, width=event.width)
        self._sync()

    def reset_scroll(self):
        self.canvas.yview_moveto(0)

    def on_wheel(self, event):
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class Hairline(tk.Frame):
    def __init__(self, parent, palette, bg_key="card"):
        super().__init__(parent, bg=palette["sep"], height=1)
        self.pack_propagate(False)


# --------------------------------------------------------------------- 侧边栏
class NavItem(tk.Canvas):
    """侧边栏条目：圆角选中底 + 图标 + 文字。"""

    def __init__(self, parent, label: str, icon: str, command, palette,
                 selected: bool = False, height: int = 32, icon_size: int = 17):
        self.p = palette
        self.label = label
        self.icon_name = icon
        self.command = command
        self.selected = selected
        self._h = height
        self._icon_size = icon_size
        self._hover = False
        super().__init__(parent, height=height, bg=palette["sidebar"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda _e: self._paint())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        self.bind("<space>", lambda _e: self.command())

    def _on_enter(self, _e):
        self._hover = True
        self._paint()

    def _on_leave(self, _e):
        self._hover = False
        self._paint()

    def set_selected(self, value: bool) -> None:
        if self.selected != value:
            self.selected = value
            self._paint()

    def _paint(self):
        self.delete("all")
        p = self.p
        w = max(self.winfo_width(), 10)
        h = self._h
        r = 7
        if self.selected:
            fill = p["nav_sel"]
            fg = p["nav_sel_fg"]
        elif self._hover:
            fill = p["nav_hover"]
            fg = p["nav_fg"]
        else:
            fill = None
            fg = p["nav_fg"]
        if fill:
            raster.rect(self, 0, 0, w, h, r, fill)
        pad = 9
        self.create_image(pad, h / 2, anchor="w",
                          image=icons.glyph(self, self.icon_name, self._icon_size, fg))
        self.create_text(pad + self._icon_size + 9, h / 2, anchor="w",
                         text=self.label, font=(FONT, 10), fill=fg)


class Sidebar(tk.Frame):
    """左导航栏。items: [(key, label, icon)]，分组用 None 分隔。"""

    def __init__(self, parent, palette, items, command, width: int = 208,
                 brand_title: str = "", brand_sub: str = "", search_factory=None):
        super().__init__(parent, bg=palette["sidebar"], width=width)
        self.pack_propagate(False)
        self.p = palette
        self.command = command
        self.items = items
        self._rows: dict[str, NavItem] = {}
        self._width = width

        pad = tk.Frame(self, bg=palette["sidebar"])
        pad.pack(fill="both", expand=True, padx=10, pady=(14, 10))
        self._pad = pad

        if brand_title:
            head = tk.Frame(pad, bg=palette["sidebar"])
            head.pack(fill="x", pady=(0, 12), padx=4)
            badge = tk.Canvas(head, width=34, height=34, bg=palette["sidebar"],
                              highlightthickness=0)
            badge.pack(side="left")
            self._brand_badge = badge
            text = tk.Frame(head, bg=palette["sidebar"])
            text.pack(side="left", padx=(9, 0))
            tk.Label(text, text=brand_title, font=(FONT, 11, "bold"), fg=palette["fg"],
                     bg=palette["sidebar"], anchor="w").pack(anchor="w")
            tk.Label(text, text=brand_sub, font=(FONT, 8), fg=palette["sub"],
                     bg=palette["sidebar"], anchor="w").pack(anchor="w")

        self._tail = tk.Frame(pad, bg=palette["sidebar"])
        self._tail.pack(side="bottom", fill="x")

        if search_factory is not None:
            self.search = search_factory(pad)
            self.search.pack(fill="x", padx=2, pady=(0, 10))
        else:
            self.search = None

        for item in items:
            if item is None:
                gap = tk.Frame(pad, bg=palette["sep"], height=1)
                gap.pack(fill="x", pady=8, padx=6)
                continue
            key, label, icon = item
            row = NavItem(pad, label, icon, lambda k=key: self.command(k), palette)
            row.pack(fill="x", pady=1)
            self._rows[key] = row

    def tail(self) -> tk.Frame:
        """底部区域（帮助 / 关于）。"""
        return self._tail

    def add_tail(self, key: str, label: str, icon: str) -> NavItem:
        row = NavItem(self._tail, label, icon, lambda: self.command(key), self.p)
        row.pack(fill="x", pady=1)
        self._rows[key] = row
        return row

    def draw_brand(self, render) -> None:
        if getattr(self, "_brand_badge", None) is not None:
            render(self._brand_badge)

    def select(self, key: str) -> None:
        for k, row in self._rows.items():
            row.set_selected(k == key)

    def filter(self, query: str) -> None:
        """按名称过滤导航项；空串恢复全部。"""
        q = (query or "").strip().lower()
        for key, row in self._rows.items():
            match = (not q) or (q in row.label.lower())
            if match:
                if not row.winfo_ismapped():
                    row.pack(fill="x", pady=1)
            elif row.winfo_ismapped():
                row.pack_forget()


# --------------------------------------------------------------------- 按钮
class PillButton(tk.Canvas):
    """胶囊按钮。kind: primary / secondary / ghost / danger"""

    def __init__(self, parent, text, command, palette, kind="secondary", size=10,
                 height=32, min_width=0, pill=True, bg_key="card", radius=None):
        self.p = palette
        self.text = text
        self.command = command
        self.kind = kind
        self.pill = pill
        self.bg_key = bg_key
        self._enabled = True
        weight = "bold" if kind == "primary" else "normal"
        self._font = (FONT, size, weight)
        width = max(measure(text, size, weight) + (38 if pill else 30), min_width, 52)
        r = radius if radius is not None else (height // 2 if pill else 7)
        super().__init__(parent, width=width, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._cw, self._ch, self._r = width, height, r
        self._hover = False
        self._pressed = False
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", lambda _e: self._activate())
        self.bind("<space>", lambda _e: self._activate())
        self._paint()
        attach_focus(self, self._paint)

    def _activate(self):
        if self._enabled and self.command:
            self.command()

    def _colors(self):
        p = self.p
        base = p[self.bg_key]
        if not self._enabled:
            return p["track"], p["track"], p["sub"]
        if self.kind == "primary":
            return (p["accent_hi"] if self._hover else p["accent"]), p["accent"], "#FFFFFF"
        if self.kind == "danger":
            return (p["red"] if self._hover else base), p["red"], p["red"]
        if self.kind == "ghost":
            return p["track"] if self._hover else base, base, p["accent_text"]
        fill = p["track"] if self._hover else p["card_alt"]
        return fill, p["border"], p["fg"]

    def _paint(self):
        self.delete("all")
        fill, outline, fg = self._colors()
        focused = is_focused(self)
        w, h = self._cw, self._ch
        offset = 1 if self._pressed else 0
        inset = 2 if focused else 0
        if focused:
            raster.rect(self, 0, 0, w, h, self._r, self.p["accent"])
        has_border = outline != fill
        raster.rect(
            self, inset, inset, w - inset * 2, h - inset * 2,
            max(self._r - inset, 2), fill,
            outline if has_border else None, 1 if has_border else 0,
        )
        self.create_text(w / 2, h / 2 + offset, text=self.text,
                         font=self._font, fill=fg)

    def _on_enter(self, _e):
        if self._enabled:
            self._hover = True
            self._paint()

    def _on_leave(self, _e):
        self._hover = False
        self._pressed = False
        self._paint()

    def _on_press(self, _e):
        if not self._enabled:
            return
        self._pressed = True
        self._paint()

    def _on_release(self, _e):
        if not self._enabled:
            return
        self._pressed = False
        self._paint()
        if self.command:
            self.command()

    def set_text(self, text: str):
        self.text = text
        self._paint()

    def set_enabled(self, enabled: bool):
        self._enabled = enabled
        self.configure(cursor="hand2" if enabled else "arrow")
        self._paint()


class IconButton(tk.Canvas):
    """方形图标按钮，悬停时浮出圆角底。"""

    def __init__(self, parent, icon: str, command, palette, size=30,
                 icon_size=17, bg_key="card", tip=""):
        self.p = palette
        self.icon_name = icon
        self.command = command
        self._size = size
        self._icon_size = icon_size
        self.bg_key = bg_key
        self._hover = False
        super().__init__(parent, width=size, height=size, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        if tip:
            self.bind("<Enter>", lambda _e: self._show_tip(tip), add="+")
        self._paint()
        attach_focus(self, self._paint)

    def _show_tip(self, text):
        try:
            self._tip = tk.Toplevel(self)
            self._tip.overrideredirect(True)
            self._tip.attributes("-topmost", True)
            tk.Label(self._tip, text=text, font=(FONT, 8), fg=self.p["fg"],
                     bg=self.p["card"], padx=7, pady=3).pack()
            x = self.winfo_rootx() + self._size // 2
            y = self.winfo_rooty() + self._size + 4
            self._tip.geometry(f"+{x - 30}+{y}")
            self.bind("<Leave>", lambda _e: self._hide_tip(), add="+")
        except tk.TclError:
            pass

    def _hide_tip(self):
        tip = getattr(self, "_tip", None)
        if tip is not None:
            try:
                tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    def _on_enter(self, _e):
        self._hover = True
        self._paint()

    def _on_leave(self, _e):
        self._hover = False
        self._paint()

    def _paint(self):
        self.delete("all")
        s = self._size
        if self._hover:
            raster.rect(self, 0, 0, s, s, 7, self.p["nav_hover"])
        color = self.p["fg"] if self._hover else self.p["sub"]
        self.create_image(s / 2, s / 2, image=icons.glyph(
            self, self.icon_name, self._icon_size, color))


class SearchField(tk.Canvas):
    """圆角搜索框：图标 + 无边框输入框。

    占位文字直接写进 Entry（灰色），而不是单独画在画布上 ——
    画在画布上的话会被 Entry 的白色背景整块盖住，等于看不见。
    """

    def __init__(self, parent, palette, placeholder="搜索设置…", command=None,
                 width=220, height=30, bg_key="sidebar"):
        self.p = palette
        self.command = command
        super().__init__(parent, width=width, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0)
        self._cw, self._ch = width, height
        self._placeholder = placeholder
        self._ph_on = True
        self.var = tk.StringVar(value=placeholder)
        self.entry = tk.Entry(
            self, textvariable=self.var, font=(FONT, 9), bd=0, relief="flat",
            bg=palette["field"], fg=palette["sub"], insertbackground=palette["fg"],
            highlightthickness=0,
        )
        self._win = self.create_window(30, height / 2, window=self.entry,
                                       anchor="w", width=width - 42, height=height - 10)
        self._paint()
        self.var.trace_add("write", self._on_change)
        self.entry.bind("<FocusIn>", self._on_focus_in)
        self.entry.bind("<FocusOut>", self._on_focus_out)
        self.entry.bind("<Escape>", lambda _e: self.clear())
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event):
        self._cw = event.width
        self.itemconfigure(self._win, width=max(event.width - 42, 20))
        self._paint()

    def _paint(self):
        self.delete("bg")
        raster.rect(self, 0, 0, self._cw, self._ch, self._ch / 2,
                    self.p["field"], self.p["sep"], 1, tags="bg")
        self.tag_lower("bg")
        self.create_image(15, self._ch / 2, image=icons.glyph(
            self, "search", 14, self.p["sub"]), tags="ico")
        self.tag_raise("ico")

    def _on_focus_in(self, _e):
        if self._ph_on:
            self._ph_on = False
            self.var.set("")
            self.entry.configure(fg=self.p["fg"])

    def _on_focus_out(self, _e):
        if not self.var.get().strip():
            self._ph_on = True
            self.var.set(self._placeholder)
            self.entry.configure(fg=self.p["sub"])

    def _on_change(self, *_args):
        text = self.var.get()
        if self._ph_on:
            if self.command:
                self.command("")
            return
        if self.command:
            self.command(text)

    def clear(self):
        self._ph_on = False
        self.var.set("")
        self.entry.configure(fg=self.p["fg"])


# --------------------------------------------------------------------- 开关
class Toggle(tk.Canvas):
    """iOS 风格开关。"""

    def __init__(self, parent, value: bool, command, palette, width=42, height=26,
                 bg_key="card"):
        self.p = palette
        self.value = bool(value)
        self.command = command
        super().__init__(parent, width=width, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._cw, self._ch = width, height
        self.bind("<Button-1>", self._toggle)
        self.bind("<Return>", self._toggle)
        self.bind("<space>", self._toggle)
        self._paint()
        attach_focus(self, self._paint)

    def _paint(self):
        self.delete("all")
        p = self.p
        w, h = self._cw, self._ch
        r = h / 2.0
        focused = is_focused(self)
        inset = 2 if focused else 0
        if focused:
            raster.rect(self, 0, 0, w, h, r, p["accent"])
        track = p["green"] if self.value else p["track"]
        raster.rect(self, inset, inset, w - inset * 2, h - inset * 2, r - inset, track)
        knob_r = r - 2.5 - inset
        cx = w - r if self.value else r
        raster.circle(self, cx - knob_r, h / 2.0 - knob_r, knob_r * 2, p["knob"])

    def _toggle(self, _event=None):
        self.value = not self.value
        self._paint()
        if self.command:
            self.command(self.value)

    def set(self, value: bool):
        self.value = bool(value)
        self._paint()


# --------------------------------------------------------------------- 分段
class Segmented(tk.Canvas):
    """分段控件。"""

    def __init__(self, parent, items, command, palette, index=0, height=30,
                 size=9, bg_key="card", equal=False, min_seg=54):
        self.p = palette
        self.items = list(items)
        self.command = command
        self.index = index
        self._size = size
        self._equal = equal
        pad = 3
        if equal:
            w = max(max(measure(t, size) for t in self.items) + 26, min_seg)
            widths = [w] * len(self.items)
        else:
            widths = [measure(t, size, "bold" if i == index else "normal") + 28
                      for i, t in enumerate(self.items)]
        total = sum(widths) + pad * 2
        super().__init__(parent, width=total, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._cw, self._ch = total, height
        self._pad = pad
        self._widths = widths
        self.bind("<Button-1>", self._on_click)
        self.bind("<Left>", lambda _e: self.select(max(self.index - 1, 0)))
        self.bind("<Right>", lambda _e: self.select(min(self.index + 1, len(self.items) - 1)))
        self._paint()
        attach_focus(self, self._paint)

    def _seg_bounds(self, i: int):
        x = self._pad + sum(self._widths[:i])
        return x, x + self._widths[i]

    def _paint(self):
        self.delete("all")
        p = self.p
        w, h = self._cw, self._ch
        pad = self._pad
        r = (h - pad * 2) / 2.0
        focused = is_focused(self)
        inset = 2 if focused else 0
        if focused:
            raster.rect(self, 0, 0, w, h, r + pad, p["accent"])
        raster.rect(self, inset, inset, w - inset * 2, h - inset * 2,
                    r + pad - inset, p["seg_bg"])
        x1, x2 = self._seg_bounds(self.index)
        raster.rect(self, x1 + inset, pad + inset,
                    (x2 - x1) - inset * 2, h - (pad + inset) * 2,
                    max(r - inset, 2), p["seg_on"])
        for i, text in enumerate(self.items):
            a, b = self._seg_bounds(i)
            self.create_text((a + b) / 2, h / 2, text=text,
                             font=(FONT, self._size,
                                   "bold" if i == self.index else "normal"),
                             fill=p["fg"] if i == self.index else p["sub"])

    def _on_click(self, event):
        for i in range(len(self.items)):
            a, b = self._seg_bounds(i)
            if a <= event.x <= b:
                self.select(i)
                return

    def select(self, index: int):
        if index == self.index or not (0 <= index < len(self.items)):
            return
        self.index = index
        self._paint()
        if self.command:
            self.command(index)


# --------------------------------------------------------------------- 滑块
class Slider(tk.Canvas):
    """Apple 风格滑块：细轨道 + 圆形白色手柄。"""

    def __init__(self, parent, low, high, value, palette, command=None, height=26,
                 step=1, bg_key="card"):
        self.p = palette
        self.low = float(low)
        self.high = float(high)
        self.value = float(value)
        self.command = command
        self.step = step
        self.bg_key = bg_key
        super().__init__(parent, height=height, width=1, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._ch = height
        self.bind("<Button-1>", self._on_drag)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<Configure>", lambda _e: self._paint())
        self.bind("<Left>", lambda _e: self.set(self.value - self.step))
        self.bind("<Right>", lambda _e: self.set(self.value + self.step))
        self.bind("<Home>", lambda _e: self.set(self.low))
        self.bind("<End>", lambda _e: self.set(self.high))
        self._paint()
        attach_focus(self, self._paint)

    def _bounds(self):
        width = max(self.winfo_width(), 1)
        return 9, max(width - 9, 10)

    def _x_for(self, value: float) -> float:
        left, right = self._bounds()
        ratio = (value - self.low) / max(self.high - self.low, 1.0)
        return left + (right - left) * ratio

    def _value_for(self, x: float) -> float:
        left, right = self._bounds()
        ratio = min(max((x - left) / max(right - left, 1), 0.0), 1.0)
        return self.low + ratio * (self.high - self.low)

    def _paint(self):
        self.delete("all")
        p = self.p
        left, right = self._bounds()
        cy = self._ch / 2.0
        x = self._x_for(self.value)
        focused = is_focused(self)
        if focused:
            raster.rect(self, 2, cy - 10, max(self.winfo_width(), 4) - 4, 20, 10,
                        p["accent_soft"])
        track_w = 4
        raster.hline(self, left, right, cy, track_w, p["track"])
        if x > left + 0.5:
            raster.hline(self, left, x, cy, track_w, p["accent"])
        knob = 8 if focused else 8.5
        raster.circle(self, x - knob, cy - knob, knob * 2, p["knob"], p["border"], 1)

    def _on_drag(self, event):
        self.set(self._value_for(event.x))

    def get(self) -> float:
        return self.value

    def set(self, value):
        try:
            numeric = float(value)
        except (TypeError, ValueError):
            return
        self.value = min(max(numeric, self.low), self.high)
        self._paint()
        if self.command:
            self.command(self.value)


# --------------------------------------------------------------------- 其他
class Badge(tk.Canvas):
    """胶囊徽章。"""

    def __init__(self, parent, palette, bg_key="card", size=9, height=20):
        super().__init__(parent, height=height, width=1, bg=palette[bg_key],
                         highlightthickness=0, bd=0)
        self.p = palette
        self.text = ""
        self._size = size
        self._badge_h = height
        self._badge_w = 1
        self._fill = palette["track"]
        self._fg = palette["sub"]

    def set(self, text: str, fill: str | None = None, fg: str | None = None) -> None:
        self.text = text or ""
        if fill:
            self._fill = fill
        if fg:
            self._fg = fg
        self._badge_w = measure(self.text, self._size) + 18
        self.configure(width=self._badge_w)
        self._paint()

    def _paint(self) -> None:
        self.delete("all")
        w, h = self._badge_w, self._badge_h
        raster.rect(self, 0, 0, w, h, h / 2.0, self._fill)
        self.create_text(w / 2, h / 2, text=self.text,
                         font=(FONT, self._size), fill=self._fg)


class Stepper(tk.Frame):
    """Apple 风格步进器：[−] 数值 [+]。"""

    def __init__(self, parent, value, low, high, command, palette,
                 step=1, suffix="", bg_key="card"):
        super().__init__(parent, bg=palette[bg_key])
        self.p = palette
        self.low, self.high, self.step = low, high, step
        self.suffix = suffix
        self.command = command
        self.value = max(low, min(high, int(value)))

        PillButton(self, "−", self._dec, palette, kind="secondary", height=26,
                   min_width=30, pill=False, bg_key=bg_key).pack(side="left")
        self.lbl = tk.Label(self, text=self._text(), font=(FONT, 9), fg=palette["fg"],
                            bg=palette[bg_key], width=5, anchor="center")
        self.lbl.pack(side="left", padx=2)
        PillButton(self, "+", self._inc, palette, kind="secondary", height=26,
                   min_width=30, pill=False, bg_key=bg_key).pack(side="left")

    def _text(self) -> str:
        return f"{self.value}{self.suffix}"

    def _dec(self):
        self.set(self.value - self.step)

    def _inc(self):
        self.set(self.value + self.step)

    def set(self, value):
        try:
            numeric = int(value)
        except (TypeError, ValueError):
            return
        self.value = max(self.low, min(self.high, numeric))
        self.lbl.configure(text=self._text())
        if self.command:
            self.command(self.value)

    def get(self) -> int:
        return self.value


class SettingRow(tk.Frame):
    """设置行：图标 + 标题/副标题 + 右侧控件。

    副标题可选；控件可以是任何 widget，也可以是 None（纯说明行）。
    """

    def __init__(self, parent, palette, title: str, subtitle: str = "",
                 icon: str = "", command=None, bg_key="card", pad_y=8,
                 title_size=10, icon_color=None, trailing=None):
        super().__init__(parent, bg=palette[bg_key])
        self.p = palette
        self.command = command
        self._bg_key = bg_key
        self.pack_configure(pady=(0, 0))

        inner = tk.Frame(self, bg=palette[bg_key])
        inner.pack(fill="x", padx=2, pady=pad_y)

        left = tk.Frame(inner, bg=palette[bg_key])
        left.pack(side="left", fill="x", expand=True)

        if icon:
            box = tk.Canvas(left, width=30, height=30, bg=palette[bg_key],
                            highlightthickness=0)
            box.pack(side="left", padx=(0, 10))
            box.create_image(15, 15, image=icons.glyph(
                box, icon, 17, icon_color or palette["accent_text"]))
            self.icon_box = box

        text = tk.Frame(left, bg=palette[bg_key])
        text.pack(side="left", fill="x", expand=True)
        self.lbl_title = tk.Label(text, text=title, font=(FONT, title_size),
                                  fg=palette["fg"], bg=palette[bg_key], anchor="w")
        self.lbl_title.pack(anchor="w")
        self.lbl_sub = None
        if subtitle:
            self.lbl_sub = tk.Label(text, text=subtitle, font=(FONT, 8),
                                    fg=palette["sub"], bg=palette[bg_key],
                                    anchor="w", justify="left")
            self.lbl_sub.pack(anchor="w", pady=(1, 0))

        self.trailing = tk.Frame(inner, bg=palette[bg_key])
        self.trailing.pack(side="right", padx=(10, 2))
        if trailing is not None:
            trailing(self.trailing)

        if command:
            for widget in (self, inner, left, text, self.lbl_title):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _e: self.command())
            if self.lbl_sub is not None:
                self.lbl_sub.configure(cursor="hand2")
                self.lbl_sub.bind("<Button-1>", lambda _e: self.command())

    def set_subtitle(self, text: str) -> None:
        if self.lbl_sub is not None:
            self.lbl_sub.configure(text=text)


class GestureRow(SettingRow):
    """手势行：图标 + 名称/说明 + 状态徽章或开关。"""

    def __init__(self, parent, palette, title, subtitle, icon, trailing=None,
                 command=None, bg_key="card"):
        super().__init__(parent, palette, title, subtitle, icon=icon,
                         command=command, bg_key=bg_key, pad_y=9, trailing=trailing)


class StatTile(tk.Canvas):
    """概览页的小信息块：图标 + 标签 + 值。"""

    def __init__(self, parent, palette, label: str, value: str, icon: str,
                 width=118, height=54, bg_key="card"):
        self.p = palette
        self._label = label
        self._value = value
        self._icon = icon
        self._cw, self._ch = width, height
        super().__init__(parent, width=width, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0)
        self._paint()

    def _paint(self):
        self.delete("all")
        p = self.p
        w, h = self._cw, self._ch
        self.create_image(12, h / 2, anchor="w",
                          image=icons.glyph(self, self._icon, 16, p["sub"]))
        self.create_text(36, h / 2 - 8, anchor="w", text=self._label,
                         font=(FONT, 8), fill=p["sub"])
        self.create_text(36, h / 2 + 8, anchor="w", text=self._value,
                         font=(FONT, 10, "bold"), fill=p["fg"])

    def set(self, value: str):
        self._value = value
        self._paint()


class ActionTile(tk.Canvas):
    """概览页的操作块：图标在上、文字在下，悬停浮出圆角底。"""

    def __init__(self, parent, palette, icon: str, label: str, command,
                 width=76, height=58, bg_key="card"):
        self.p = palette
        self._icon = icon
        self._label = label
        self.command = command
        self._cw, self._ch = width, height
        self._hover = False
        super().__init__(parent, width=width, height=height, bg=palette[bg_key],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        self._paint()
        attach_focus(self, self._paint)

    def _on_enter(self, _e):
        self._hover = True
        self._paint()

    def _on_leave(self, _e):
        self._hover = False
        self._paint()

    def _paint(self):
        self.delete("all")
        p = self.p
        w, h = self._cw, self._ch
        # 静止态也要有底：只有悬停才浮出底色时，这四块在卡片上看起来是四个裸图标，
        # 不像可点。左右各留 2px，四个块之间才有呼吸，不会连成一条。
        if self._hover:
            fill = p["track"]
        elif is_focused(self):
            fill = p["accent_soft"]
        else:
            fill = p["card_alt"]
        raster.rect(self, 2, 1, w - 2, h - 1, 9, fill)
        color = p["accent_text"] if self._hover else p["fg"]
        self.create_image(w / 2, h * 0.34,
                          image=icons.glyph(self, self._icon, 19, color))
        self.create_text(w / 2, h * 0.76, text=ellipsize(self._label, 8, w - 8),
                         font=(FONT, 8), fill=color)


class InfoRow(tk.Frame):
    """标签 + 值的一行。标签固定占位，值超宽时省略而不是被硬裁。"""

    def __init__(self, parent, palette, label: str, value: str = "—",
                 label_width: int = 52, bg_key="card", mono: bool = False):
        super().__init__(parent, bg=palette[bg_key])
        self.p = palette
        self._bg = bg_key
        self._raw = value
        self._mono = mono
        self._label_px = label_width
        self.lbl_label = tk.Label(self, text=label, font=(FONT, 8), fg=palette["sub"],
                                  bg=palette[bg_key], anchor="w")
        self.lbl_label.pack(side="left")
        self.lbl = tk.Label(
            self, text=value, font=("Consolas" if mono else FONT, 8),
            fg=palette["fg"], bg=palette[bg_key], anchor="w", justify="left",
        )
        self.lbl.pack(side="left", fill="x", expand=True, padx=(label_width, 0))
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, _event=None):
        if self._mono:
            return
        width = self.winfo_width()
        if width <= self._label_px + 20:
            return
        self.lbl.configure(text=ellipsize(self._raw, 8, width - self._label_px - 6))

    def set(self, value: str, color: str | None = None):
        self._raw = value or "—"
        self.lbl.configure(text=self._raw, fg=color or self.p["fg"])
        self._on_resize()
