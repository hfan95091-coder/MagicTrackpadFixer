"""把界面逐页截图，用于视觉核对。

用法：
  python capture_ui.py            # 浅色 + 深色各截一遍
  python capture_ui.py light      # 只截浅色
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import ImageGrab

from mtfixer.app import PAGE_META, TrackpadApp
from mtfixer.config import LOG_DIR, Config
from mtfixer.logbook import AppLog

OUT = Path(__file__).resolve().parent / "shots"


def pump(app, seconds: float = 1.0) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.root.update()
        time.sleep(0.03)


def grab(app, path: Path) -> None:
    app.root.lift()
    app.root.attributes("-topmost", True)
    pump(app, 0.45)
    x, y = app.root.winfo_rootx(), app.root.winfo_rooty()
    w, h = app.root.winfo_width(), app.root.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    app.root.attributes("-topmost", False)
    print("saved", path.name, img.size)


def main() -> None:
    want = sys.argv[1] if len(sys.argv) > 1 else "both"
    modes = {"light": 1, "dark": 2}
    if want in modes:
        modes = {want: modes[want]}

    cfg = Config()
    log = AppLog(LOG_DIR / "capture.log")
    app = TrackpadApp(cfg, log, enable_tray=False)
    app.root.geometry("1060x780+80+40")
    pump(app, 2.0)

    for mode, index in modes.items():
        app._set_appearance(index)
        pump(app, 1.2)
        for key in PAGE_META:
            app._show_page(key)
            pump(app, 0.5)
            grab(app, OUT / f"{mode}-{key}.png")

    app._quit()
    print("done")


if __name__ == "__main__":
    main()
