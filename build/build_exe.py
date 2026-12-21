"""一键打包脚本：python build/build_exe.py [--onefile]

产物：
  dist/HexVect/HexVect.exe      （onedir，启动快，推荐）
  dist/HexVect.exe              （onefile，便于分发；Qt6Core 解压不稳定，不作主分发包）
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
NAME = "HexVect"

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
    # 彩蛋视频已删除，不再需要 QtMultimedia（避免白带视频/音频解码 DLL）
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
]


def run(onefile: bool) -> int:
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", NAME,
        "--icon", str(BUILD / "app.ico"),
        "--add-data", f"{ROOT / 'app' / 'data'};app/data",
        "--add-data", f"{ROOT / 'app' / 'assets'};app/assets",
        "--distpath", str(DIST), "--workpath", str(BUILD / "pyi"), "--specpath", str(BUILD),
    ]
    for h in HIDDEN:
        cmd += ["--hidden-import", h]
    for e in EXCLUDE:
        cmd += ["--exclude-module", e]
    if onefile:
        cmd += ["--onefile"]
    cmd.append(str(ROOT / "run.py"))
    print(" ".join(cmd))
    return subprocess.call(cmd)


def main() -> int:
    onefile = "--onefile" in sys.argv
    # 每次打包先跑历史问题回归；失败直接拒绝出包，避免旧 bug 再被带出去。
    rc = subprocess.call([sys.executable, str(BUILD / "check_regressions.py")])
    if rc != 0:
        print("preflight failed, packaging aborted")
        return rc
    rc = run(onefile)
    if rc != 0:
        return rc
    # 附带使用说明与第三方声明
    target = DIST / NAME
    if not onefile and target.exists():
        for doc in ("README.md", "THIRD_PARTY_NOTICES.md"):
            src = ROOT / doc
            if src.exists():
                shutil.copy2(src, target / doc)
    print("done:", target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
