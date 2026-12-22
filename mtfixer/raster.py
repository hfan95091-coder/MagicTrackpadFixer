"""抗锯齿圆角图形光栅化。

为什么需要这一层
----------------
tkinter 的 Canvas 不做抗锯齿，`create_arc` / `create_oval` 的边缘是硬阶梯。
更糟的是"矩形 + 四段 pieslice 圆弧"这种拼装画法：圆弧的光栅化边界和矩形的填充
边界不落在同一像素列上，接缝处会留下 1px 的缺口 —— 放大看就是明显的断点。

这里的做法
----------
1. 用 Pillow 在 S 倍分辨率下，把圆角矩形画成**单条闭合多边形**。
   单多边形没有内部接缝，从根上消除断点。
2. 圆弧按弧长密集采样，保证多边形与真实圆弧的偏差远小于一个亚像素。
3. 用 BOX 降采样回目标尺寸。BOX 是严格的面积平均，等价于精确覆盖率，
   因此得到的是真正的抗锯齿边缘，而不是插值糊出来的灰边。
4. 输出 RGBA，交给 Tk 8.6 Canvas 做 alpha 合成（实测会与下层图形正确混合，
   包括多层半透明叠加），所以圆角处的透明像素能露出下面的边框，不需要预乘底色。
"""

from __future__ import annotations

import io
import math

import tkinter as tk

from PIL import Image, ImageDraw

# 图片缓存：同样的尺寸/颜色/半径只渲染一次
_CACHE: dict[tuple, tk.PhotoImage] = {}
_ORDER: list[tuple] = []
_CACHE_MAX = 256
_TK_ID: int | None = None


def _sync_interpreter(tkobj) -> None:
    """Tk 解释器换了就清缓存 —— 旧 PhotoImage 已随旧解释器失效。"""
    global _TK_ID
    tid = id(tkobj.tk)
    if _TK_ID != tid:
        _CACHE.clear()
        _ORDER.clear()
        _TK_ID = tid


def reset_cache() -> None:
    _CACHE.clear()
    _ORDER.clear()


def _scale_for(w: int, h: int) -> int:
    """小控件用 4 倍，大卡片降到 2 倍，兼顾质量与重绘耗时。"""
    m = max(w, h)
    if m <= 200:
        return 4
    if m <= 620:
        return 3
    return 2


def _round_path(x0: float, y0: float, x1: float, y1: float, r: float) -> list[tuple[float, float]]:
    """闭合圆角矩形路径，四角各按弧长采样。"""
    if r <= 0.4:
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    pts: list[tuple[float, float]] = []
    for cx, cy, a0, a1 in (
        (x0 + r, y0 + r, 180.0, 270.0),
        (x1 - r, y0 + r, 270.0, 360.0),
        (x1 - r, y1 - r, 0.0, 90.0),
        (x0 + r, y1 - r, 90.0, 180.0),
    ):
        # 步长按半径自适应：弦高误差 ≈ r(1-cos(θ/2))，这里控制在 ~0.05 亚像素
        n = max(3, min(int(r * 1.1) + 3, 80))
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def _render(w: int, h: int, r: float, fill: str, border: str | None, bw: int, s: int) -> Image.Image:
    W, H = w * s, h * s
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    rr = r * s

    if border and bw > 0:
        d.polygon(_round_path(0, 0, W, H, rr), fill=border)
        ins = bw * s
        if W - 2 * ins > 0 and H - 2 * ins > 0:
            d.polygon(_round_path(ins, ins, W - ins, H - ins, max(rr - ins, 0)), fill=fill)
    else:
        d.polygon(_round_path(0, 0, W, H, rr), fill=fill)

    return img.resize((w, h), Image.BOX)


def _to_photo(tkobj, key: tuple, img: Image.Image) -> tk.PhotoImage:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    photo = tk.PhotoImage(master=tkobj, data=buf.getvalue())
    _CACHE[key] = photo
    _ORDER.append(key)
    while len(_ORDER) > _CACHE_MAX:
        _CACHE.pop(_ORDER.pop(0), None)
    return photo


def rounded(tkobj, w, h, r, fill: str, border: str | None = None, bw: int = 1):
    """取一张抗锯齿圆角矩形图片（带缓存）。"""
    w, h = int(round(w)), int(round(h))
    if w <= 0 or h <= 0 or not fill:
        return None
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    _sync_interpreter(tkobj)
    key = (w, h, round(r, 2), fill, border, int(bw))
    photo = _CACHE.get(key)
    if photo is None:
        photo = _to_photo(tkobj, key, _render(w, h, r, fill, border, int(bw), _scale_for(w, h)))
    return photo


# --------------------------------------------------------------------- 画布助手
def rect(canvas: tk.Canvas, x, y, w, h, r, fill, border=None, bw=1, tags=()):
    """在画布上贴一个圆角矩形，返回 item id。"""
    photo = rounded(canvas, w, h, r, fill, border, bw)
    if photo is None:
        return None
    return canvas.create_image(
        int(round(x)), int(round(y)), image=photo, anchor="nw", tags=tags
    )


def circle(canvas: tk.Canvas, x, y, d, fill, border=None, bw=1, tags=()):
    d = int(round(d))
    return rect(canvas, x, y, d, d, d / 2.0, fill, border, bw, tags)


def hline(canvas: tk.Canvas, x1, x2, cy, thickness, fill, tags=()):
    """带圆形端点的水平粗线。

    两端用抗锯齿圆形，中间用整像素矩形 —— 避免 create_line 的硬阶梯端点，
    同时不会因为宽度连续变化把图片缓存撑爆。
    """
    t = int(round(thickness))
    r = t / 2.0
    x1, x2, cy = float(x1), float(x2), float(cy)
    circle(canvas, x1 - r, cy - r, t, fill, tags=tags)
    if x2 > x1:
        canvas.create_rectangle(x1, cy - r, x2, cy + r, fill=fill, outline="", tags=tags)
    circle(canvas, x2 - r, cy - r, t, fill, tags=tags)
