"""打包脚本：PyInstaller → 单文件 exe。

用法：
    python build.py            # 正式版（无控制台 + 强制管理员清单）
    python build.py --test     # 测试版（带控制台、不强制提权，便于自动验证）
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ICON = ROOT / "assets" / "app.ico"

HIDDEN = [
    "win32com.client.dynamic",
    "pythoncom",
    "pywintypes",
    "win32timezone",
    "pystray._win32",
]

EXCLUDE = [
    "numpy", "matplotlib", "pandas", "scipy", "pytest", "setuptools",
    "PIL.ImageQt", "PyQt5", "PyQt6", "PySide2", "PySide6",
]


def _version_tuple(version: str) -> tuple[int, int, int, int]:
    parts = [int(x) for x in version.split(".") if x.isdigit()][:4]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts)  # type: ignore[return-value]


def write_version_file(name: str, version: str, path: Path) -> Path:
    """生成 PyInstaller 的版本资源。

    没有这个文件，exe 的属性页「详细信息」是空的，任务管理器里也看不到版本，
    安装包看起来就不像一个正经软件。语言用 0x0804（简体中文）+ 1200（Unicode）。
    """
    v = _version_tuple(version)
    v4 = ", ".join(str(x) for x in v)
    text = f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({v4}),
    prodvers=({v4}),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('080404B0', [
        StringStruct('CompanyName', 'Magic Trackpad Fixer'),
        StringStruct('FileDescription', 'Magic Trackpad 连接助手'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('InternalName', '{name}'),
        StringStruct('OriginalFilename', '{name}.exe'),
        StringStruct('ProductName', 'Magic Trackpad 连接助手'),
        StringStruct('ProductVersion', '{version}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    path.write_text(text, encoding="utf-8")
    return path


def build(test: bool = False) -> Path:
    name = "MagicTrackpadFixer_test" if test else "MagicTrackpadFixer"
    from mtfixer import __version__

    vfile = write_version_file(name, __version__, ROOT / "build" / f"{name}.version")
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile",
        "--name", name,
        "--icon", str(ICON),
        "--version-file", str(vfile),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
    ]
    for mod in HIDDEN:
        args += ["--hidden-import", mod]
    for mod in EXCLUDE:
        args += ["--exclude-module", mod]

    if test:
        args += ["--console"]
    else:
        args += ["--windowed", "--uac-admin"]

    args.append(str(ROOT / "main.pyw"))
    print(">>>", " ".join(args[:8]), "...")
    subprocess.run(args, cwd=ROOT, check=True)

    exe = ROOT / "dist" / f"{name}.exe"
    if not exe.exists():
        raise SystemExit(f"构建产物不存在：{exe}")
    print(f"\nOK  {exe}  {exe.stat().st_size / 1024 / 1024:.1f} MB")
    return exe


if __name__ == "__main__":
    build(test="--test" in sys.argv)
