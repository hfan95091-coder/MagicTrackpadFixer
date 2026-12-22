"""入口脚本：pythonw main.pyw（无控制台窗口）。"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mtfixer.app import main

if __name__ == "__main__":
    main()
