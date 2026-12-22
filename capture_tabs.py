"""逐个分页截图，便于核对界面细节。"""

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
    log = AppLog(LOG_DIR / "capture.log")
    app = TrackpadApp(cfg, log, enable_tray=False)
    app.root.attributes("-topmost", True)
    app.root.geometry("900x840+80+20")
    app.root.update()
    time.sleep(1.2)
    app.root.update()

    for index in range(len(app.pages)):
        app._show_page(index)
        app.root.update()
        time.sleep(0.6)
        app.root.update()
        x, y = app.root.winfo_rootx(), app.root.winfo_rooty()
        w, h = app.root.winfo_width(), app.root.winfo_height()
        shot = ImageGrab.grab(bbox=(x, y, x + w, y + h))
        name = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"tab{index}.png")
        shot.save(name)
        print("saved", name, shot.size)

    app._quit()


if __name__ == "__main__":
    main()
