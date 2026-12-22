"""矢量图标：24×24 网格，Pillow 4 倍超采样后 BOX 降采样。

为什么不直接用 Unicode 符号
--------------------------
`⌂ ⇅ ⤢` 这类字符在不同字体下粗细、基线、字宽全都不一样，
在 16px 上有的糊成一团、有的偏到行外，而且没法着色成同一灰度。
所以这里用几何图元自己画：统一 24 单位网格、约 1.9px 描边、圆头圆角，
视觉密度接近 SF Symbols，任意尺寸都能干净渲染。

所有字形都画成「描边 + 端点圆」的组合：
PIL 的 line 只有平头端点，端点补一个半径 = 线宽/2 的实心圆就得到圆头。
"""

from __future__ import annotations

import io
import math

import tkinter as tk

from PIL import Image, ImageDraw

GRID = 24.0
SS = 4  # 超采样倍数

_CACHE: dict[tuple, tk.PhotoImage] = {}
_ORDER: list[tuple] = []
_CACHE_MAX = 400
_TK_ID: int | None = None


# --------------------------------------------------------------------- 图元
def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _stroke(d, seq, k, w, color, closed=False):
    """折线 + 圆头端点。"""
    pts = [(x * k, y * k) for x, y in seq]
    if closed:
        pts.append(pts[0])
    width = max(1, int(round(w)))
    d.line(pts, fill=color, width=width, joint="curve")
    r = w / 2.0
    for x, y in pts:
        d.ellipse([x - r, y - r, x + r, y + r], fill=color)


def _poly(d, seq, k, color):
    d.polygon([(x * k, y * k) for x, y in seq], fill=color)


def _dot(d, cx, cy, r, k, color):
    x, y, rr = cx * k, cy * k, r * k
    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=color)


def _ring(d, cx, cy, r, k, w, color):
    x, y, rr = cx * k, cy * k, r * k
    d.ellipse([x - rr, y - rr, x + rr, y + rr],
              outline=color, width=max(1, int(round(w))))


def _rrect(d, box, radius, k, w, color, fill=None):
    x0, y0, x1, y1 = [v * k for v in box]
    d.rounded_rectangle([x0, y0, x1, y1], radius=radius * k,
                        outline=color if w else None, width=max(1, int(round(w))) if w else 0,
                        fill=fill)


def _arc(d, box, start, end, k, w, color):
    x0, y0, x1, y1 = [v * k for v in box]
    d.arc([x0, y0, x1, y1], start, end, fill=color, width=max(1, int(round(w))))


def _arc_arrow(d, box, start, end, k, w, color, head=3.6):
    """圆弧 + 落在弧端点的切向箭头。

    箭头方向必须按切线算，否则会变成飘在旁边的碎三角 ——
    第一版就是手填坐标，看起来像掉了块渣。
    """
    _arc(d, box, start, end, k, w, color)
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    r = (x1 - x0) / 2.0
    th = math.radians(end)
    px, py = cx + r * math.cos(th), cy + r * math.sin(th)
    tx, ty = -math.sin(th), math.cos(th)      # 角度增大方向（顺时针）的切向
    nx, ny = -ty, tx                          # 法向
    _poly(d, [
        (px + tx * head * 0.95, py + ty * head * 0.95),
        (px + nx * head * 0.62, py + ny * head * 0.62),
        (px - nx * head * 0.62, py - ny * head * 0.62),
    ], k, color)


# --------------------------------------------------------------------- 字形
def _g_home(d, k, w, c):
    _stroke(d, [(3.4, 11.2), (12, 3.6), (20.6, 11.2)], k, w, c)
    _stroke(d, [(5.9, 9.5), (5.9, 20.2), (18.1, 20.2), (18.1, 9.5)], k, w, c)


def _g_tap(d, k, w, c):
    """单指轻点：触点 + 外圈。"""
    _ring(d, 12, 12, 7.6, k, w * 0.9, c)
    _dot(d, 12, 12, 2.7, k, c)


def _g_cursor(d, k, w, c):
    _poly(d, [(6.2, 3.4), (6.2, 18.6), (9.9, 14.9), (12.7, 21.0),
              (15.3, 19.8), (12.5, 13.8), (17.7, 13.8)], k, c)


def _g_trackpad(d, k, w, c):
    _rrect(d, (6.0, 4.2, 18.0, 19.8), 3.4, k, w, c)
    _stroke(d, [(8.8, 16.3), (15.2, 16.3)], k, w * 0.85, c)


def _g_sliders(d, k, w, c):
    for y, knob in ((7.4, 15.4), (12.0, 9.0), (16.6, 14.0)):
        _stroke(d, [(3.8, y), (20.2, y)], k, w * 0.9, c)
        _dot(d, knob, y, 2.35, k, c)


def _g_help(d, k, w, c):
    _ring(d, 12, 12, 8.5, k, w, c)
    _arc(d, (8.7, 6.6, 15.3, 13.4), 165, 20, k, w, c)
    _stroke(d, [(12, 13.0), (12, 14.6)], k, w, c)
    _dot(d, 12, 17.1, 1.25, k, c)


def _g_info(d, k, w, c):
    _ring(d, 12, 12, 8.5, k, w, c)
    _dot(d, 12, 7.9, 1.25, k, c)
    _stroke(d, [(12, 11.0), (12, 16.6)], k, w, c)


def _g_bluetooth(d, k, w, c):
    _stroke(d, [(12, 2.9), (12, 21.1)], k, w, c)
    _stroke(d, [(12, 2.9), (18.2, 7.5), (5.8, 16.5)], k, w, c)
    _stroke(d, [(12, 21.1), (18.2, 16.5), (5.8, 7.5)], k, w, c)


def _g_search(d, k, w, c):
    _ring(d, 10.7, 10.7, 6.1, k, w, c)
    _stroke(d, [(15.3, 15.3), (20.0, 20.0)], k, w * 1.1, c)


def _g_chevron(d, k, w, c):
    _stroke(d, [(9.6, 5.4), (16.2, 12), (9.6, 18.6)], k, w, c)


def _g_chevron_left(d, k, w, c):
    _stroke(d, [(14.4, 5.4), (7.8, 12), (14.4, 18.6)], k, w, c)


def _g_arrow_lr(d, k, w, c):
    _stroke(d, [(4.0, 12), (20.0, 12)], k, w, c)
    _stroke(d, [(7.6, 8.4), (4.0, 12), (7.6, 15.6)], k, w, c)
    _stroke(d, [(16.4, 8.4), (20.0, 12), (16.4, 15.6)], k, w, c)


def _g_arrow_ud(d, k, w, c):
    _stroke(d, [(12, 4.0), (12, 20.0)], k, w, c)
    _stroke(d, [(8.4, 7.6), (12, 4.0), (15.6, 7.6)], k, w, c)
    _stroke(d, [(8.4, 16.4), (12, 20.0), (15.6, 16.4)], k, w, c)


def _g_arrow_up(d, k, w, c):
    _stroke(d, [(12, 20.2), (12, 4.6)], k, w, c)
    _stroke(d, [(6.6, 10.0), (12, 4.6), (17.4, 10.0)], k, w, c)


def _g_arrow_down(d, k, w, c):
    _stroke(d, [(12, 3.8), (12, 19.4)], k, w, c)
    _stroke(d, [(6.6, 14.0), (12, 19.4), (17.4, 14.0)], k, w, c)


def _g_arrow_left(d, k, w, c):
    _stroke(d, [(20.2, 12), (4.6, 12)], k, w, c)
    _stroke(d, [(10.0, 6.6), (4.6, 12), (10.0, 17.4)], k, w, c)


def _g_arrow_right(d, k, w, c):
    _stroke(d, [(3.8, 12), (19.4, 12)], k, w, c)
    _stroke(d, [(14.0, 6.6), (19.4, 12), (14.0, 17.4)], k, w, c)


def _g_pinch(d, k, w, c):
    _stroke(d, [(4.2, 4.2), (9.4, 9.4)], k, w, c)
    _stroke(d, [(9.9, 6.3), (9.9, 9.9), (6.3, 9.9)], k, w, c)
    _stroke(d, [(19.8, 19.8), (14.6, 14.6)], k, w, c)
    _stroke(d, [(14.1, 17.7), (14.1, 14.1), (17.7, 14.1)], k, w, c)


def _g_rotate(d, k, w, c):
    # 缺口留在右上，箭头落在弧端、指向顺时针
    _arc_arrow(d, (4.6, 4.6, 19.4, 19.4), 35, 348, k, w, c)


def _g_refresh(d, k, w, c):
    _arc_arrow(d, (4.6, 4.6, 19.4, 19.4), 215, 168, k, w, c)


def _g_check(d, k, w, c):
    _stroke(d, [(5.0, 12.6), (9.8, 17.4), (19.2, 6.4)], k, w * 1.1, c)


def _g_warning(d, k, w, c):
    _stroke(d, [(12, 3.4), (21.2, 19.8), (2.8, 19.8)], k, w, c, closed=True)
    _stroke(d, [(12, 9.2), (12, 14.0)], k, w * 1.15, c)
    _dot(d, 12, 17.0, 1.3, k, c)


def _g_sparkle(d, k, w, c):
    _poly(d, [(12, 2.6), (13.9, 10.1), (21.4, 12), (13.9, 13.9),
              (12, 21.4), (10.1, 13.9), (2.6, 12), (10.1, 10.1)], k, c)


def _g_power(d, k, w, c):
    _arc(d, (4.6, 4.8, 19.4, 19.4), -58, 238, k, w, c)
    _stroke(d, [(12, 3.2), (12, 10.4)], k, w * 1.05, c)


def _g_folder(d, k, w, c):
    _stroke(d, [(3.6, 19.2), (3.6, 6.4), (9.6, 6.4), (11.6, 9.0),
                (20.4, 9.0), (20.4, 19.2)], k, w, c, closed=True)


def _g_dots(n):
    def draw(d, k, w, c):
        gap = 5.8 if n == 2 else 5.2
        start = 12 - gap * (n - 1) / 2.0
        for i in range(n):
            _dot(d, start + gap * i, 12, 2.05 if n > 1 else 2.2, k, c)
    return draw


def _g_tap2(d, k, w, c):
    """双指轻点：两个触点落在一块板面上。"""
    _rrect(d, (4.2, 6.8, 19.8, 17.2), 5.0, k, w * 0.85, c)
    _dot(d, 8.8, 12, 2.1, k, c)
    _dot(d, 15.2, 12, 2.1, k, c)


GLYPHS = {
    "home": _g_home,
    "tap": _g_tap,
    "tap2": _g_tap2,
    "cursor": _g_cursor,
    "trackpad": _g_trackpad,
    "sliders": _g_sliders,
    "help": _g_help,
    "info": _g_info,
    "bluetooth": _g_bluetooth,
    "search": _g_search,
    "chevron": _g_chevron,
    "chevron_left": _g_chevron_left,
    "arrow_lr": _g_arrow_lr,
    "arrow_ud": _g_arrow_ud,
    "arrow_up": _g_arrow_up,
    "arrow_down": _g_arrow_down,
    "arrow_left": _g_arrow_left,
    "arrow_right": _g_arrow_right,
    "pinch": _g_pinch,
    "rotate": _g_rotate,
    "refresh": _g_refresh,
    "check": _g_check,
    "warning": _g_warning,
    "sparkle": _g_sparkle,
    "power": _g_power,
    "folder": _g_folder,
    "dot1": _g_dots(1),
    "dot2": _g_dots(2),
    "dot3": _g_dots(3),
}


# --------------------------------------------------------------------- 对外接口
def _sync(tkobj) -> None:
    global _TK_ID
    tid = id(tkobj.tk)
    if _TK_ID != tid:
        _CACHE.clear()
        _ORDER.clear()
        _TK_ID = tid


def render(name: str, size: int, color: str, weight: float = 1.9) -> Image.Image:
    """渲染成 PIL 图片（RGBA）。"""
    fn = GLYPHS.get(name)
    if fn is None:
        fn = _g_info
    px = int(round(size * SS))
    img = Image.new("RGBA", (px, px), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = px / GRID
    fn(d, k, weight * SS, _rgb(color) + (255,))
    return img.resize((int(size), int(size)), Image.BOX)


def glyph(tkobj, name: str, size: int, color: str, weight: float = 1.9) -> tk.PhotoImage:
    """取一张图标图片（带缓存）。"""
    _sync(tkobj)
    key = (name, int(size), color, round(weight, 2))
    photo = _CACHE.get(key)
    if photo is not None:
        return photo
    img = render(name, size, color, weight)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    photo = tk.PhotoImage(master=tkobj, data=buf.getvalue())
    _CACHE[key] = photo
    _ORDER.append(key)
    while len(_ORDER) > _CACHE_MAX:
        _CACHE.pop(_ORDER.pop(0), None)
    return photo


def names() -> list[str]:
    return sorted(GLYPHS)
