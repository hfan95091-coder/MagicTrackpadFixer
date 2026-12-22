"""控件库预览：验证 Apple 风格控件渲染效果。"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tkinter as tk

from PIL import ImageGrab

from mtfixer import uikit

P = uikit.LIGHT


def main() -> None:
    root = tk.Tk()
    root.configure(bg=P["bg"])
    root.geometry("520x560+140+100")
    root.attributes("-topmost", True)

    wrap = tk.Frame(root, bg=P["bg"])
    wrap.pack(fill="both", expand=True, padx=18, pady=18)

    head = tk.Frame(wrap, bg=P["bg"])
    head.pack(fill="x")
    tk.Label(head, text="Magic Trackpad", font=(uikit.FONT, 15, "bold"),
             fg=P["fg"], bg=P["bg"]).pack(side="left")

    card = uikit.Card(wrap, P)
    card.pack(fill="x", pady=(14, 0))
    tk.Label(card.body, text="断连检测", font=(uikit.FONT, 10, "bold"),
             fg=P["fg"], bg=P["card"]).pack(anchor="w")

    for label in ("启用后台监控", "断开后自动重连", "断开时弹出提示窗"):
        row = tk.Frame(card.body, bg=P["card"])
        row.pack(fill="x", pady=(10, 0))
        tk.Label(row, text=label, font=(uikit.FONT, 10), fg=P["fg"], bg=P["card"]).pack(side="left")
        uikit.Toggle(row, True, lambda v: None, P).pack(side="right")

    tk.Frame(card.body, bg=P["sep"], height=1).pack(fill="x", pady=(14, 10))
    tk.Label(card.body, text="指针速度", font=(uikit.FONT, 10), fg=P["fg"], bg=P["card"]).pack(anchor="w")
    slider = uikit.Slider(card.body, 1, 20, 10, P)
    slider.pack(fill="x", pady=(6, 0))

    seg = uikit.Segmented(wrap, ["自动化", "重连策略", "指针手感", "日志"], lambda i: None, P)
    seg.pack(anchor="w", pady=(16, 0))

    btns = tk.Frame(wrap, bg=P["bg"])
    btns.pack(fill="x", pady=(16, 0))
    uikit.PillButton(btns, "立即重连", lambda: None, P, kind="primary").pack(side="left")
    uikit.PillButton(btns, "打开蓝牙设置", lambda: None, P).pack(side="left", padx=(8, 0))
    uikit.PillButton(btns, "以管理员重启", lambda: None, P).pack(side="left", padx=(8, 0))
    uikit.PillButton(btns, "方形", lambda: None, P, pill=False).pack(side="left", padx=(8, 0))

    root.update()
    time.sleep(1.0)
    root.update()

    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_uikit.png")
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out)
    print("saved", out)
    root.destroy()


if __name__ == "__main__":
    main()
