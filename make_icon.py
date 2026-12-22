"""生成应用图标 assets/app.ico 与 assets/app.png。

画法在 mtfixer/brand.py 里，界面内的品牌图标用的是同一份代码，
所以 .ico 和界面里看到的一定一致，不会出现两套设计。

用法：
  python make_icon.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from mtfixer import brand  # noqa: E402

OUT = ROOT / "assets" / "app.ico"

SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    master = brand.icon_image(256)
    master.save(OUT, format="ICO", sizes=SIZES)
    master.save(OUT.with_suffix(".png"))
    print("saved", OUT, OUT.stat().st_size, "bytes")

    # 自检：ICO 里确实包含多个尺寸，否则资源管理器缩放时会用最近邻放大，边缘发糊
    raw = OUT.read_bytes()
    count = int.from_bytes(raw[4:6], "little")
    print("ico entries:", count, "(expected", len(SIZES), ")")


if __name__ == "__main__":
    main()
