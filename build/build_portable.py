"""网吧/临时机器单文件版打包：内嵌 VC++ 运行库，避免目标机缺 msvcp140.dll。"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "release" / "portable"
WORK = ROOT / "build" / "pyi_onefile"
SPEC = ROOT / "build" / "onefile_spec"
NAME = "HexVect_Portable"

HIDDEN = [
    "winrt.windows.media.ocr",
    "winrt.windows.graphics.imaging",
    "winrt.windows.storage.streams",
    "winrt.windows.globalization",
    "winrt.windows.foundation",
    "winrt.windows.foundation.collections",
    "mss",
    "requests",
]

EXCLUDE = [
    "tkinter", "matplotlib", "pandas", "scipy", "IPython", "notebook",
    "rapidocr_onnxruntime", "onnxruntime", "cv2", "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick",
    "PySide6.Qt3DCore", "PySide6.QtNetworkAuth",
    "PySide6.QtPdf", "PySide6.QtCharts", "PySide6.QtDataVisualization",
]

RUNTIME_DLLS = [
    "msvcp140.dll",
    "msvcp140_1.dll",
    "msvcp140_2.dll",
    "concrt140.dll",
]


def main() -> int:
    DIST.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--icon", str(ROOT / "build" / "app.ico"),
        "--add-data", f"{ROOT / 'app' / 'data'};app/data",
        "--add-data", f"{ROOT / 'app' / 'assets'};app/assets",
        "--distpath", str(DIST),
        "--workpath", str(WORK),
        "--specpath", str(SPEC),
    ]
    system32 = Path("C:/Windows/System32")
    for dll in RUNTIME_DLLS:
        src = system32 / dll
        if src.exists():
            cmd += ["--add-binary", f"{src};."]
    for h in HIDDEN:
        cmd += ["--hidden-import", h]
    for e in EXCLUDE:
        cmd += ["--exclude-module", e]
    cmd.append(str(ROOT / "run.py"))
    print(" ".join(cmd))
    rc = subprocess.call(cmd)
    if rc == 0:
        print("done:", DIST / f"{NAME}.exe")
    return rc


if __name__ == "__main__":
    sys.exit(main())
