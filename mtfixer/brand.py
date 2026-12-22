"""应用图标：一份画法，同时供 .ico 打包和界面内品牌图标使用。

设计取舍
--------
* 底是「靛蓝 → 紫罗兰」对角渐变，而不是原来的纯蓝 —— 纯蓝方块的辨识度太低，
  和系统里一堆蓝色工具图标混在一起分不出来。
* 主体是白色触控板俯视轮廓，带轻微立体感：底部厚度带 + 顶部玻璃高光 + 一圈
  内嵌细边。细边是关键 —— 没有它，白板在渐变底上就是一块没有材质的色块。
* 板上两个蓝色触点，直接点题「这是一块多点触控板」。

三条防止「看着像聊天气泡」的硬约束
----------------------------------
1. 宽高比 1.36，接近真实 Magic Trackpad 正面（160×115mm = 1.39）。
   早期版本用了 1.48 且圆角 0.24×高，短而圆的形状 + 左右对称两个点，
   在 48px 以上会被读成「带眼睛的气泡」。
2. 圆角收到 0.14×高。真机边角本来就不算大圆角，收小之后才有「设备感」。
3. 触点压到板高的 0.62 处，也就是偏下。脸的眼睛在正中偏上，把点挪到下半部，
   「脸」的解读就立不住了。

在 2 倍分辨率下绘制再 BOX 降采样，小尺寸边缘不会出现阶梯。
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFilter

SS = 2


def _rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _diag_gradient(size: int, start: str, end: str) -> Image.Image:
    """左上到右下的对角渐变。

    做法：先画一条水平渐变条，旋转 45° 后取中间区域，
    比逐像素算投影快得多，视觉上也没有可见的方向误差。
    """
    diag = int(size * 1.42)
    strip = Image.new("RGB", (diag, diag))
    px = strip.load()
    a, b = _rgb(start), _rgb(end)
    for x in range(diag):
        t = x / max(diag - 1, 1)
        color = tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))
        for y in range(diag):
            px[x, y] = color
    strip = strip.rotate(45, resample=Image.BICUBIC, expand=False)
    off = (diag - size) // 2
    return strip.crop((off, off, off + size, off + size))


def _squircle_mask(size: int, radius_ratio: float = 0.2225) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        [0, 0, size - 1, size - 1], radius=int(size * radius_ratio), fill=255
    )
    return m


def icon_image(size: int = 1024) -> Image.Image:
    """渲染图标（RGBA）。"""
    S = size * SS
    canvas = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # ---- 底：渐变 + 顶部柔光
    base = _diag_gradient(S, "#5468FF", "#8443F0").convert("RGBA")
    gloss = Image.new("L", (S, S), 0)
    gd = ImageDraw.Draw(gloss)
    gd.ellipse([-S * 0.25, -S * 0.55, S * 1.05, S * 0.45], fill=44)
    gloss = gloss.filter(ImageFilter.GaussianBlur(S * 0.08))
    base = Image.alpha_composite(
        base, Image.merge("RGBA", (
            Image.new("L", (S, S), 255), Image.new("L", (S, S), 255),
            Image.new("L", (S, S), 255), gloss,
        ))
    )

    mask = _squircle_mask(S)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(base, (0, 0), mask)

    # ---- 触控板投影
    tw, th = int(S * 0.68), int(S * 0.50)
    tx, ty = (S - tw) // 2, int(S * 0.255)
    rad = max(2, int(th * 0.14))
    shadow = Image.new("L", (S, S), 0)
    ImageDraw.Draw(shadow).rounded_rectangle(
        [tx, ty + int(S * 0.040), tx + tw, ty + th + int(S * 0.040)],
        radius=rad, fill=130,
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(S * 0.030))
    shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shade.paste((18, 10, 58, 255), (0, 0), shadow)
    out = Image.alpha_composite(out, shade)

    # ---- 板体：三段渐变 + 圆角
    # 顶边刻意从 #F3F4FA 起步，而不是纯白：白到白没有余量，顶部高光就画不出来，
    # 板子会显得是一片死白的色块。先压暗 4%，再让高光把它提回纯白，才有玻璃感。
    slab = Image.new("RGB", (tw, th))
    px = slab.load()
    stops = ((0.00, (0xF3, 0xF4, 0xFA)), (0.10, (0xFF, 0xFF, 0xFF)),
             (0.58, (0xFD, 0xFD, 0xFF)), (1.00, (0xD4, 0xD7, 0xE7)))
    for y in range(th):
        t = y / max(th - 1, 1)
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                u = 0.0 if t1 <= t0 else min(max((t - t0) / (t1 - t0), 0.0), 1.0)
                color = tuple(round(c0[i] + (c1[i] - c0[i]) * u) for i in range(3))
                break
        for x in range(tw):
            px[x, y] = color
    slab = slab.convert("RGBA")
    smask = Image.new("L", (tw, th), 0)
    ImageDraw.Draw(smask).rounded_rectangle(
        [0, 0, tw - 1, th - 1], radius=rad, fill=255
    )
    out.paste(slab, (tx, ty), smask)

    # 顶部高光
    # 这里刻意**不**用大椭圆柔光：白板本来已经是白的，再叠一层半透明白只会
    # 留下椭圆下缘那道可见的弧线，128px 以上会被读成「信封翻盖」。
    # 换成贴着上边缘的一条细高光 —— 玻璃边缘的反射本来就是一道线，不是一片光。
    #
    # 关键：遮罩画在 L 通道上再上色，不要画在 RGBA 上再模糊。
    # RGBA 图层里透明像素的 RGB 是 (0,0,0)，高斯模糊会把黑色混进白色，
    # 结果白高光变成一道灰色凹槽 —— 第一版就是这么翻车的。
    hi = Image.new("L", (tw, th), 0)
    inset = max(1, int(S * 0.010))
    ImageDraw.Draw(hi).rounded_rectangle(
        [inset + tw * 0.09, inset, tw - inset - tw * 0.09, inset + max(1, th * 0.030)],
        radius=rad, fill=150,
    )
    hi = hi.filter(ImageFilter.GaussianBlur(max(0.6, th * 0.012)))
    hi = Image.composite(hi, Image.new("L", (tw, th), 0), smask)
    out.paste((255, 255, 255), (tx, ty), hi)

    # 底部厚度带：真机是楔形，底边有一道更暗的窄带，这道带子最能说明「这是实物」
    band_h = max(2, int(th * 0.20))
    bm = Image.new("L", (tw, band_h), 0)
    bd = ImageDraw.Draw(bm)
    for i in range(band_h):
        t = i / max(band_h - 1, 1)
        bd.line([(0, i), (tw, i)], fill=int(58 * t ** 1.6))
    bm = bm.filter(ImageFilter.GaussianBlur(max(1, th * 0.02)))
    out.paste((0x9E, 0xA2, 0xB8), (tx, ty + th - band_h), bm)

    # 内嵌细边：给板体一个「材质边缘」，没有它白板就是一块没厚度的色块
    rim = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle(
        [tx + 0.5, ty + 0.5, tx + tw - 0.5, ty + th - 0.5],
        radius=rad, outline=(0x7C, 0x82, 0x9C, 56),
        width=max(1, int(S * 0.0035)),
    )
    out = Image.alpha_composite(out, rim)

    # ---- 触点
    # 两个等大的点、横向并排、压在板高 0.66 的下三分之一处。
    # 这个位置是试出来的，三个失败方案各有各的错法：
    #   * 等大点放正中 → 白色板面上就是一张脸的两只眼；
    #   * 一大一小对角错位 → 近方形的白面加两点，读成骰子的「2」；
    #   * 单点加拖影 → 256px 下糊成一块污渍。
    # 板子拉宽到 1.36、点压低并靠近中心，读法才稳定成「两根手指搭在板上」。
    r = S * 0.032
    cy = ty + th * 0.66
    centers = (tx + tw * 0.37, tx + tw * 0.63)
    glow = Image.new("L", (S, S), 0)
    gd = ImageDraw.Draw(glow)
    for cx in centers:
        for i in range(6, 0, -1):
            rr = r * (1.0 + i * 0.50)
            gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                       fill=int(28 * (1 - i / 7)))
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.018))
    out.paste((10, 132, 255), (0, 0), glow)

    dots = ImageDraw.Draw(out)
    for cx in centers:
        dots.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(10, 132, 255, 255))

    return out.resize((size, size), Image.BOX)
