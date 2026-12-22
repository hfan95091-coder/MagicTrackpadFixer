"""浅色模式截图：临时强制使用 LIGHT 调色板，验证双外观。"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import ImageGrab

import mtfixer.app as appmod
from mtfixer import uikit
from mtfixer.config import LOG_DIR, Config
from mtfixer.logbook import AppLog

appmod.load_palette = lambda: uikit.LIGHT


def main() -> None:
    cfg = Config()
    log = AppLog(LOG_DIR / "light.log")
    app = appmod.TrackpadApp(cfg, log, enable_tray=False)
    app.root.attributes("-topmost", True)
    app.root.geometry("900x840+80+20")
    app.root.update()
    time.sleep(1.0)
    app.root.update()

    for index in (0, 2):
        app._show_page(index)
        app.root.update()
        time.sleep(0.5)
        app.root.update()
        x, y = app.root.winfo_rootx(), app.root.winfo_rooty()
        w, h = app.root.winfo_width(), app.root.winfo_height()
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"light{index}.png")
        ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(out)
        print("saved", out)

    app._quit()


if __name__ == "__main__":
    main()
