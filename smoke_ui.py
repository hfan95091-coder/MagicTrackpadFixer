"""界面冒烟测试：不进入 mainloop，构建窗口并泵事件几秒，检查关键控件。

覆盖点：
  * 七个页面都能切换且不抛异常
  * 深浅两套配色都能重建（tkinter 没有主题机制，重建路径最容易崩）
  * 手势可用性徽章、设备详情等真实字段都已回填
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mtfixer.app import PAGE_META, TrackpadApp
from mtfixer.config import LOG_DIR, Config
from mtfixer.logbook import AppLog


def pump(app, seconds: float = 1.2) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.root.update()
        time.sleep(0.03)


def main() -> None:
    cfg = Config()
    log = AppLog(LOG_DIR / "smoke.log")
    app = TrackpadApp(cfg, log, enable_tray=False)
    pump(app, 2.5)

    print("geometry      :", app.root.geometry())
    print("theme         :", "dark" if app.p.get("dark") else "light")
    print("headline      :", app.lbl_headline.cget("text"))
    print("state         :", app.lbl_state.cget("text"))
    print("badge         :", app.lbl_badge.text)
    print("driver        :", app.row_driver.lbl.cget("text"))
    print("ptp           :", app.row_ptp.lbl.cget("text"))
    print("detail        :", app.lbl_detail.cget("text"))
    print("pages         :", len(app.pages), sorted(app.pages))
    print("gesture badges:", len(app._gesture_badges), len(app._all_gesture_badges))
    print("preview title :", app.lbl_preview_title.cget("text"))
    print("speed         :", app.sld_speed.get(), app.sld_speed2.get())
    print("wheel         :", app.sld_wheel.get(), app.sld_wheel2.get())
    print("accel toggle  :", app.tg_accel.value)
    print("swap toggle   :", app.tg_swap.value)

    for key in PAGE_META:
        app._show_page(key)
        pump(app, 0.25)
    print("paging ok     : True")

    for _ in range(4):
        app._cycle_preview(1)
        pump(app, 0.1)
    print("carousel ok   : True")

    # 深浅切换（走完整的重建路径）
    for mode, index in (("light", 1), ("dark", 2), ("auto", 0)):
        app._set_appearance(index)
        pump(app, 1.0)
        print(f"rebuild {mode:5s} : theme=", "dark" if app.p.get("dark") else "light",
              "pages=", len(app.pages), "headline=", app.lbl_headline.cget("text"))

    app._show_page("overview")
    pump(app, 0.4)
    app._quit()
    print("SMOKE OK")


if __name__ == "__main__":
    main()
