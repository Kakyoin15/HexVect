"""生成 Windows 安装版：python build/build_installer.py

前置：
- 已执行 `python build/build_exe.py`，存在 `dist/HexVect/HexVect.exe`
- 已存在 `release/HexVect_Windows_<version>/HexVect/使用说明.txt`
- Inno Setup 7 已安装在 build/tools/InnoSetup7/ISCC.exe（或系统默认安装位置）

产物：release/HexVect_Setup_<version>.exe
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
RELEASE = ROOT / "release"


def app_version() -> str:
    text = (ROOT / "app" / "core" / "paths.py").read_text(encoding="utf-8")
    m = re.search(r'VERSION\s*=\s*"([^"]+)"', text)
    if not m:
        raise SystemExit("无法从 app/core/paths.py 读取 VERSION")
    return m.group(1)


def find_iscc() -> Path:
    cands = [
        os.environ.get("INNO_SETUP_ISCC", ""),
        str(BUILD / "tools" / "InnoSetup7" / "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe",
        r"C:\Program Files\Inno Setup 7\ISCC.exe",
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for c in cands:
        if c and Path(c).is_file():
            return Path(c)
    raise SystemExit("未找到 ISCC.exe（Inno Setup 7）。可设置环境变量 INNO_SETUP_ISCC 指向 ISCC.exe")


def main() -> int:
    if "--skip-preflight" not in sys.argv:
        rc = subprocess.call([sys.executable, str(BUILD / "check_regressions.py")])
        if rc != 0:
            print("preflight failed, installer build aborted")
            return rc
    version = app_version()
    dist_exe = ROOT / "dist" / "HexVect" / "HexVect.exe"
    if not dist_exe.is_file():
        print(f"缺少 {dist_exe}，请先运行 build/build_exe.py")
        return 2
    manual = RELEASE / f"HexVect_Windows_{version}" / "HexVect" / "使用说明.txt"
    if not manual.is_file():
        print(f"缺少 {manual}（请先生成该版本的便携版目录）")
        return 2
    iscc = find_iscc()
    script = BUILD / "installer.iss"
    cmd = [str(iscc), "/Qp", f"/DAppVersion={version}", str(script)]
    print(" ".join(cmd))
    rc = subprocess.call(cmd, cwd=str(BUILD))
    if rc != 0:
        print(f"ISCC 编译失败：exit={rc}")
        return rc
    out = RELEASE / f"HexVect_Setup_{version}.exe"
    if not out.is_file():
        print(f"未生成预期安装包：{out}")
        return 3
    h = hashlib.sha256(out.read_bytes()).hexdigest().upper()
    print(f"done: {out}")
    print(f"size: {out.stat().st_size / 1048576:.1f} MB")
    print(f"sha256: {h}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
