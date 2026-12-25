"""路径解析：开发态与 PyInstaller 打包态都基于 app 包位置定位资源；用户数据统一放 %APPDATA%。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "HexVect"
APP_NAME_OLD = "HaiDouAssistant"
APP_CN = "HexVect"
VERSION = "1.6.6"

# app/core/paths.py -> app/
PKG_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", PKG_ROOT))
    return PKG_ROOT.parent


def data_dir() -> Path:
    return PKG_ROOT / "data"


def asset_dir() -> Path:
    return PKG_ROOT / "assets"


_USER_DIR: Path | None = None


def user_dir() -> Path:
    global _USER_DIR
    if _USER_DIR is not None:
        return _USER_DIR
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    p = Path(base) / APP_NAME
    # 从旧品牌目录迁移一次，避免改名后设置、战绩、图标缓存全丢
    old = Path(base) / APP_NAME_OLD
    if not p.exists() and old.exists():
        try:
            import shutil

            shutil.copytree(old, p)
        except Exception:  # noqa: BLE001
            pass
    p.mkdir(parents=True, exist_ok=True)
    _USER_DIR = p
    return p


_CACHE_DIR: Path | None = None
_ICON_DIR: Path | None = None


def cache_dir() -> Path:
    global _CACHE_DIR
    if _CACHE_DIR is None:
        p = user_dir() / "cache"
        p.mkdir(parents=True, exist_ok=True)
        _CACHE_DIR = p
    return _CACHE_DIR


def icon_cache_dir() -> Path:
    global _ICON_DIR
    if _ICON_DIR is None:
        p = cache_dir() / "icons"
        p.mkdir(parents=True, exist_ok=True)
        _ICON_DIR = p
    return _ICON_DIR


def settings_path() -> Path:
    return user_dir() / "settings.json"


def history_path() -> Path:
    return user_dir() / "history.json"


def disclaimer_flag_path() -> Path:
    """整机一次免责声明标记（不是每个 Windows 用户/每次启动都弹）。"""
    base = os.environ.get("PROGRAMDATA") or str(Path.home())
    return Path(base) / APP_NAME / "disclaimer.accepted"


def log_path() -> Path:
    return user_dir() / "app.log"
