"""程序化绘制的产品图与手势示意图。

为什么不放位图素材
------------------
界面要在 100%/125%/150% 缩放和深浅两套配色下都干净，外部 PNG 得准备十几份；
而且深色主题下白色触控板会显得像贴上去的。所以这里直接按目标尺寸和当前配色渲染：
渐变、边缘高光、投影都是算出来的，任何尺寸都清晰。

所有绘制都在 3 倍分辨率下完成，最后 BOX 降采样 —— 与 raster.py 同一套抗锯齿策略。
"""

from __future__ import annotations

import io

import tkinter as tk

from PIL import Image, ImageDraw, ImageFilter

SS = 3
_CACHE: dict[tuple, tk.PhotoImage] = {}
_ORDER: list[tuple] = []
_TK_ID: int | None = None


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _vgradient(w: int, h: int, top: tuple, bottom: tuple) -> Image.Image:
    """竖直渐变，逐行插值后横向拉伸。"""
    strip = Image.new("RGB", (1, max(h, 1)))
    px = strip.load()
    for y in range(h):
        t = y / max(h - 1, 1)
        px[0, y] = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return strip.resize((w, h), Image.BILINEAR)


def _rounded_mask(w: int, h: int, r: float) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    return m


def _slab(w: int, h: int, dark: bool) -> Image.Image:
    """一块没有投影的触控板本体（RGBA）。

    注意：深色主题下**不把本体压暗**。真实产品是白色玻璃面，
    在深色界面上依然发亮；把它调成深灰会让它看起来像一块塑料板，
    反而不像触控板了。深色下只把高光收敛一点、边框压深一点。
    """
    W, H = w * SS, h * SS
    r = min(W, H) * 0.155

    if dark:
        top, bottom = (0xEF, 0xEF, 0xF3), (0xB6, 0xB6, 0xBF)
        rim = (0x7E, 0x7E, 0x88)
        inner_hi = 150
        sheen_alpha = 74
    else:
        top, bottom = (0xFF, 0xFF, 0xFF), (0xD4, 0xD4, 0xDB)
        rim = (0xB8, 0xB8, 0xC1)
        inner_hi = 210
        sheen_alpha = 108

    body = _vgradient(W, H, top, bottom).convert("RGBA")
    mask = _rounded_mask(W, H, r)

    # 玻璃斜向高光：左上角一团柔和亮斑，比整条亮带更像玻璃反射
    gloss = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(gloss)
    gw, gh = int(W * 0.62), int(H * 0.52)
    gd.ellipse([-gw * 0.22, -gh * 0.30, gw, gh], fill=sheen_alpha)
    gloss = gloss.filter(ImageFilter.GaussianBlur(min(W, H) * 0.11))
    gloss = Image.composite(gloss, Image.new("L", (W, H), 0), mask)
    body = Image.alpha_composite(
        body, Image.merge("RGBA", (
            Image.new("L", (W, H), 255), Image.new("L", (W, H), 255),
            Image.new("L", (W, H), 255), gloss,
        ))
    )

    # 底部厚度：靠近下缘逐渐压暗
    shade = Image.new("L", (W, H), 0)
    shd = ImageDraw.Draw(shade)
    band = int(H * 0.26)
    for i in range(band):
        y = H - band + i
        shd.line([(0, y), (W, y)], fill=int(46 * (i / band) ** 1.8))
    shade = Image.composite(shade, Image.new("L", (W, H), 0), mask)
    body = Image.alpha_composite(
        body, Image.merge("RGBA", (
            Image.new("L", (W, H), 0), Image.new("L", (W, H), 0),
            Image.new("L", (W, H), 0), shade,
        ))
    )

    # 铝框：外圈 2px 深色，内侧 1px 高光，形成金属倒角
    rim_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim_layer)
    lw = max(2, int(1.6 * SS))
    rd.rounded_rectangle([0, 0, W - 1, H - 1], radius=r, outline=rim + (255,), width=lw)
    rd.rounded_rectangle(
        [lw, lw, W - 1 - lw, H - 1 - lw], radius=max(r - lw, 0),
        outline=(255, 255, 255, inner_hi), width=max(1, int(0.8 * SS)),
    )
    body = Image.alpha_composite(body, rim_layer)

    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(body, (0, 0), mask)
    return out


def _shadow(w: int, h: int, dark: bool) -> Image.Image:
    W, H = w * SS, h * SS
    pad = int(min(W, H) * 0.10)
    layer = Image.new("L", (W, H), 0)
    ImageDraw.Draw(layer).rounded_rectangle(
        [pad, pad + int(H * 0.06), W - pad, H - pad + int(H * 0.06)],
        radius=min(W, H) * 0.15, fill=110 if dark else 70,
    )
    layer = layer.filter(ImageFilter.GaussianBlur(min(W, H) * 0.035))
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.putalpha(layer)
    out.paste((0, 0, 0, 255), (0, 0), layer)
    return out


def _sync(tkobj) -> None:
    global _TK_ID
    tid = id(tkobj.tk)
    if _TK_ID != tid:
        _CACHE.clear()
        _ORDER.clear()
        _TK_ID = tid


def _to_photo(tkobj, key, img: Image.Image) -> tk.PhotoImage:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    photo = tk.PhotoImage(master=tkobj, data=buf.getvalue())
    _CACHE[key] = photo
    _ORDER.append(key)
    while len(_ORDER) > 40:
        _CACHE.pop(_ORDER.pop(0), None)
    return photo


def trackpad(tkobj, w: int, h: int, dark: bool) -> tk.PhotoImage:
    """产品图：带投影的触控板正面。"""
    _sync(tkobj)
    key = ("tp", int(w), int(h), dark)
    photo = _CACHE.get(key)
    if photo is not None:
        return photo

    W, H = int(w) * SS, int(h) * SS
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas = Image.alpha_composite(canvas, _shadow(int(w), int(h), dark))

    # 本体略小于画布，给投影留出空间
    inset_x, inset_y = int(W * 0.045), int(H * 0.055)
    slab = _slab(int(w * 0.91), int(h * 0.86), dark)
    canvas.alpha_composite(slab, (inset_x, inset_y))

    out = canvas.resize((int(w), int(h)), Image.BOX)
    return _to_photo(tkobj, key, out)


def _finger(canvas: Image.Image, cx: float, cy: float, r: float, glow: bool):
    """一个触点：外圈柔光 + 实心点。

    柔光必须画在独立图层上再整体 alpha_composite。
    ImageDraw 在 RGBA 上画半透明填充是**覆盖**像素而不是混合，
    直接在画布上叠六层圆，得到的是六个互相覆盖的脏圈，不是柔和光晕。
    """
    if glow:
        layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        for i in range(7, 0, -1):
            rr = r * (1.0 + i * 0.5)
            a = int(20 * (1.0 - (i - 1) / 7.0) ** 1.4)
            ld.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(10, 132, 255, a))
        layer = layer.filter(ImageFilter.GaussianBlur(r * 0.35))
        canvas.alpha_composite(layer)
    d = ImageDraw.Draw(canvas)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(10, 132, 255, 255))


def _motion(d: ImageDraw.ImageDraw, cx, cy, dx, dy, scale, color):
    """小箭头，表示手指移动方向。"""
    ln = 26 * scale
    w = max(2, int(3 * scale))
    x2, y2 = cx + dx * ln, cy + dy * ln
    d.line([(cx, cy), (x2, y2)], fill=color, width=w)
    # 箭头三角
    import math
    ang = math.atan2(dy, dx)
    for side in (+1, -1):
        a = ang + math.pi + side * 0.62
        d.line([(x2, y2), (x2 + math.cos(a) * ln * 0.34, y2 + math.sin(a) * ln * 0.34)],
               fill=color, width=w)


def gesture_preview(tkobj, w: int, h: int, dark: bool, dots: int = 2,
                    motion: tuple[float, float] | None = None) -> tk.PhotoImage:
    """手势示意图：触控板 + 触点 + 可选的方向箭头。"""
    _sync(tkobj)
    key = ("gp", int(w), int(h), dark, int(dots), motion)
    photo = _CACHE.get(key)
    if photo is not None:
        return photo

    W, H = int(w) * SS, int(h) * SS
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas = Image.alpha_composite(canvas, _shadow(int(w), int(h), dark))

    # 正视图，几乎铺满画布
    slab_w, slab_h = int(w * 0.80), int(h * 0.78)
    slab = _slab(slab_w, slab_h, dark)
    ox, oy = (W - slab_w * SS) // 2, int(H * 0.055)
    canvas.alpha_composite(slab, (ox, oy))

    d = ImageDraw.Draw(canvas)
    scale = SS
    cx = ox + slab_w * SS / 2.0
    cy = oy + slab_h * SS * 0.52

    spread = slab_w * SS * 0.16
    positions = []
    if dots == 1:
        positions = [(cx, cy)]
    elif dots == 2:
        positions = [(cx - spread, cy), (cx + spread, cy)]
    else:
        positions = [(cx - spread, cy), (cx, cy), (cx + spread, cy)]

    # 触点
    r = slab_w * SS * 0.055
    for px_, py_ in positions:
        _finger(canvas, px_, py_, r, glow=True)

    if motion:
        d = ImageDraw.Draw(canvas)
        color = (10, 132, 255, 230)
        for px_, py_ in positions:
            _motion(d, px_, py_ + r * 2.6, motion[0], motion[1], scale, color)

    out = canvas.resize((int(w), int(h)), Image.BOX)
    return _to_photo(tkobj, key, out)


def app_icon(tkobj, size: int) -> tk.PhotoImage:
    """应用图标（与 assets/app.ico 同一份画法）。"""
    from . import brand

    _sync(tkobj)
    key = ("app", int(size))
    photo = _CACHE.get(key)
    if photo is not None:
        return photo
    return _to_photo(tkobj, key, brand.icon_image(int(size)))
