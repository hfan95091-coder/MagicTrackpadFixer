"""启动应用并截图，用于人工核对界面。"""

from __future__ import annotations

import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))


def main() -> None:
    pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    proc = subprocess.Popen([pyw, os.path.join(ROOT, "main.pyw")], cwd=ROOT)
    time.sleep(6)

    from PIL import ImageGrab

    shot = ImageGrab.grab()
    out = os.path.join(ROOT, "screenshot.png")
    shot.save(out)
    print("saved:", out, shot.size)
    print("pid:", proc.pid)


if __name__ == "__main__":
    main()
