"""验证 Tk 8.6 Canvas 是否对 RGBA 图片做真正的 alpha 合成。

结论决定渲染架构：
- 若会合成 -> 图片可以带透明角，能安全叠加在任意已有图形之上
- 若不会合成 -> 只能把图片预乘到已知背景色上，嵌套时需手工传背景色
"""

from __future__ import annotations

import io
import os
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageGrab

ROOT = os.path.dirname(os.path.abspath(__file__))


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> None:
    root = tk.Tk()
    root.geometry("360x200+80+80")
    c = tk.Canvas(root, width=360, height=200, bg="#000000", highlightthickness=0, bd=0)
    c.pack()

    # 场景 1：纯黑画布上放 50% 白 -> 期望灰 (127,127,127)
    half = Image.new("RGBA", (60, 60), (255, 255, 255, 128))
    p1 = tk.PhotoImage(data=png_bytes(half))
    c.create_image(10, 10, image=p1, anchor="nw")

    # 场景 2：先画红矩形，再叠 50% 白 -> 期望粉 (255,127,127)
    c.create_rectangle(90, 10, 150, 70, fill="#FF0000", outline="")
    p2 = tk.PhotoImage(data=png_bytes(half))
    c.create_image(90, 10, image=p2, anchor="nw")

    # 场景 3：红矩形 + 不透明绿圆角图片，圆角处应为红（验证不透明图覆盖）
    sq = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    ImageDraw.Draw(sq).ellipse([0, 0, 59, 59], fill=(0, 255, 0, 255))
    c.create_rectangle(170, 10, 230, 70, fill="#FF0000", outline="")
    p3 = tk.PhotoImage(data=png_bytes(sq))
    c.create_image(170, 10, image=p3, anchor="nw")

    # 场景 4：两个 50% 白方块重叠 -> 期望更亮 (191,191,191)
    p4 = tk.PhotoImage(data=png_bytes(half))
    p5 = tk.PhotoImage(data=png_bytes(half))
    c.create_image(250, 10, image=p4, anchor="nw")
    c.create_image(280, 10, image=p5, anchor="nw")

    c.create_text(10, 100, text="1 black+50%white   2 red+50%white", fill="#888888",
                  font=("Microsoft YaHei UI", 8), anchor="nw")
    c.create_text(10, 118, text="3 red+opaque circle   4 overlap 50%+50%", fill="#888888",
                  font=("Microsoft YaHei UI", 8), anchor="nw")

    root.update()
    time.sleep(0.4)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    shot = ImageGrab.grab(bbox=(x, y, x + 360, y + 200))
    shot.save(os.path.join(ROOT, "alpha_probe.png"))

    print("scene1 black+50%white  :", shot.getpixel((40, 40)), "expect ~(127,127,127)")
    print("scene2 red+50%white    :", shot.getpixel((120, 40)), "expect ~(255,127,127)")
    print("scene3 red, circle rim :", shot.getpixel((172, 12)), "expect red-ish if alpha respected")
    print("scene4 overlap center  :", shot.getpixel((295, 40)), "expect ~(191,191,191)")
    root.destroy()


if __name__ == "__main__":
    main()
