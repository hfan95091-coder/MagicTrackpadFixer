"""验证接管横幅的渲染：手动显示横幅并截图。"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import ImageGrab

from mtfixer.app import TrackpadApp
from mtfixer.config import LOG_DIR, Config
from mtfixer.logbook import AppLog


def main() -> None:
    cfg = Config()
    log = AppLog(LOG_DIR / "banner.log")
    app = TrackpadApp(cfg, log, enable_tray=False)
    app.root.attributes("-topmost", True)
    app.root.geometry("900x840+80+20")
    app.root.update()
    time.sleep(0.8)

    app.lbl_headline.configure(text="已配对 · 未连接", fg=app.tints["offline"][1])
    app.dot.itemconfigure(app._dot_item, fill="#D6980C")
    app.lbl_detail.configure(text="Magic Trackpad　·　配对名 Magic Trackpad")
    app.takeover_bar.pack(fill="x", pady=(12, 0))
    app.lbl_takeover.configure(
        text="尚未连上，剩余 47 秒。请现在关闭再打开触控板电源，或插一下数据线再拔掉"
    )
    app.root.update()
    time.sleep(0.8)
    app.root.update()

    x, y = app.root.winfo_rootx(), app.root.winfo_rooty()
    w, h = app.root.winfo_width(), app.root.winfo_height()
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "banner.png")
    ImageGrab.grab(bbox=(x, y, x + w, y + 320)).save(out)
    print("saved", out)
    app._quit()


if __name__ == "__main__":
    main()
