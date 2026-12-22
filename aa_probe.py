"""对比四种圆角渲染方案的视觉质量（放大后人工核对）。

A: 当前实现（矩形 + pieslice 圆弧拼装）
B: 单多边形，密集采样弧点
C: PIL 3 倍超采样
D: PIL 4 倍超采样
"""

from __future__ import annotations

import math
import os
import tkinter as tk

from PIL import Image, ImageDraw, ImageGrab

ROOT = os.path.dirname(os.path.abspath(__file__))

BG = "#1C1C1E"
CARD = "#2C2C2E"
BORDER = "#48484A"
SEP = "#38383A"
ACCENT = "#0A84FF"

W, H = 640, 300


# ---------------------------------------------------------------- A: 现有实现
def round_rect_arc(canvas, x1, y1, x2, y2, r, fill, outline=None):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    if r <= 0.5:
        canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline="")
        return
    canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=fill, outline="")
    canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=fill, outline="")
    d = 2 * r
    for ax, ay, start in ((x1, y1, 90), (x2 - d, y1, 0), (x1, y2 - d, 180), (x2 - d, y2 - d, 270)):
        canvas.create_arc(ax, ay, ax + d, ay + d, start=start, extent=90,
                          style="pieslice", fill=fill, outline="")


# ---------------------------------------------------------------- B: 单多边形
def round_rect_poly(canvas, x1, y1, x2, y2, r, fill, outline=None, step=3.0):
    r = max(0.0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts: list[float] = []
    # 左上 -> 右上 -> 右下 -> 左下，每角按顺时针采样
    corners = (
        (x1 + r, y1 + r, 180, 270),
        (x2 - r, y1 + r, 270, 360),
        (x2 - r, y2 - r, 0, 90),
        (x1 + r, y2 - r, 90, 180),
    )
    for cx, cy, a0, a1 in corners:
        n = max(2, int(round((a1 - a0) / step)))
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            pts.extend((cx + r * math.cos(a), cy + r * math.sin(a)))
    canvas.create_polygon(pts, fill=fill, outline=outline or "",
                          width=1 if outline else 0, joinstyle="round")


# ---------------------------------------------------------------- C/D: PIL
def round_rect_pil(canvas, w, h, r, fill, outline=None, bw=1, bg=BG, S=4):
    W_, H_ = max(w * S, 1), max(h * S, 1)
    img = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(
        [0, 0, W_ - 1, H_ - 1], radius=int(round(r * S)),
        fill=fill, outline=outline, width=max(1, int(round(bw * S))),
    )
    img = img.resize((w, h), Image.BOX)
    base = Image.new("RGBA", (w, h), bg)
    base.alpha_composite(img)
    photo = tk.PhotoImage(data=_png(base))
    canvas._keep = getattr(canvas, "_keep", [])
    canvas._keep.append(photo)
    canvas.create_image(0, 0, image=photo, anchor="nw")


def _png(img) -> bytes:
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    root = tk.Tk()
    root.geometry(f"{W}x{H}+60+60")
    root.configure(bg=BG)
    canvas = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=0, bd=0)
    canvas.pack()

    labels = ["A 现有(矩形+弧)", "B 单多边形", "C PIL 3x", "D PIL 4x"]

    for i in range(4):
        ox = 10 + i * 155
        canvas.create_text(ox + 70, 16, text=labels[i], fill="#F5F5F7",
                           font=("Microsoft YaHei UI", 9))

        # 卡片角（radius 14，带 1px 边框）
        cw, ch, cr = 140, 90, 14
        if i == 0:
            round_rect_arc(canvas, ox, 32, ox + cw, 32 + ch, cr, SEP)
            round_rect_arc(canvas, ox + 1, 33, ox + cw - 1, 32 + ch - 1, cr - 1, CARD)
        elif i == 1:
            round_rect_poly(canvas, ox, 32, ox + cw, 32 + ch, cr, CARD, SEP)
        else:
            S = 3 if i == 2 else 4
            round_rect_pil(canvas, cw, ch, cr, CARD, SEP, 1, BG, S)
            canvas.coords(canvas.find_all()[-1], ox, 32)

        # 胶囊按钮（h=34, r=17, 有边框）
        bh, bw_ = 34, 130
        by = 140
        if i == 0:
            round_rect_arc(canvas, ox, by, ox + bw_, by + bh, bh // 2, BORDER)
            round_rect_arc(canvas, ox + 1, by + 1, ox + bw_ - 1, by + bh - 1, bh // 2 - 1, CARD)
        elif i == 1:
            round_rect_poly(canvas, ox, by, ox + bw_, by + bh, bh // 2, CARD, BORDER)
        else:
            S = 3 if i == 2 else 4
            round_rect_pil(canvas, bw_, bh, bh // 2, CARD, BORDER, 1, BG, S)
            canvas.coords(canvas.find_all()[-1], ox, by)

        # 实心强调色胶囊（无边框）
        if i == 0:
            round_rect_arc(canvas, ox, 190, ox + bw_, 190 + bh, bh // 2, ACCENT)
        elif i == 1:
            round_rect_poly(canvas, ox, 190, ox + bw_, 190 + bh, bh // 2, ACCENT)
        else:
            S = 3 if i == 2 else 4
            round_rect_pil(canvas, bw_, bh, bh // 2, ACCENT, None, 0, BG, S)
            canvas.coords(canvas.find_all()[-1], ox, 190)

        # 小半径（8）按钮
        if i == 0:
            round_rect_arc(canvas, ox, 240, ox + 90, 240 + 28, 8, BORDER)
            round_rect_arc(canvas, ox + 1, 241, ox + 89, 240 + 27, 7, CARD)
        elif i == 1:
            round_rect_poly(canvas, ox, 240, ox + 90, 240 + 28, 8, CARD, BORDER)
        else:
            S = 3 if i == 2 else 4
            round_rect_pil(canvas, 90, 28, 8, CARD, BORDER, 1, BG, S)
            canvas.coords(canvas.find_all()[-1], ox, 240)

    root.update()
    root.update_idletasks()
    import time
    time.sleep(0.4)

    x, y = root.winfo_rootx(), root.winfo_rooty()
    shot = ImageGrab.grab(bbox=(x, y, x + W, y + H))
    shot.save(os.path.join(ROOT, "aa_raw.png"))

    # 放大 5 倍：左上卡片角 + 按钮左上角
    for name, box in (
        ("aa_card.png", (0, 28, 320, 130)),
        ("aa_btn.png", (0, 136, 320, 232)),
    ):
        crop = shot.crop(box)
        crop.resize((crop.width * 5, crop.height * 5), Image.NEAREST).save(
            os.path.join(ROOT, name)
        )
        print("saved", name, crop.size)

    root.destroy()


if __name__ == "__main__":
    main()
