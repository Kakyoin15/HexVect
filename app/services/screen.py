"""屏幕采集：按归一化区域截取指定区域，带缩放与变化检测，尽量少占用 GPU/CPU。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Tuple

import numpy as np

try:
    import mss  # type: ignore
except Exception:  # noqa: BLE001
    mss = None


@dataclass
class Region:
    """归一化区域（0~1，相对显示器），保证不同分辨率通用。"""

    x: float
    y: float
    w: float
    h: float

    def to_px(self, screen: Tuple[int, int, int, int]) -> Dict[str, int]:
        sx, sy, sw, sh = screen
        return {
            "left": int(sx + self.x * sw),
            "top": int(sy + self.y * sh),
            "width": max(4, int(self.w * sw)),
            "height": max(4, int(self.h * sh)),
        }

    def as_dict(self) -> Dict[str, float]:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}

    @classmethod
    def from_dict(cls, d: Dict[str, float]) -> "Region":
        return cls(float(d.get("x", 0)), float(d.get("y", 0)), float(d.get("w", 1)), float(d.get("h", 1)))


# 默认区域（16:9 基准，可在「工具箱 → 区域校准」里原地调整）
DEFAULT_REGIONS: Dict[str, Region] = {
    # 海克斯选择：只截卡面「名字带」，横向必须盖住 3 张或 4 张卡的整排标题。
    # 4 张卡时（如「升级：贪欲九头蛇」）最右卡标题中心约在屏宽 0.79、右缘到 0.84，
    # 旧区域 0.19~0.81 会把第 4 张长标题截断 → 首帧只读到 3 张，刷新后才变 4 张。
    # 新区域 0.12~0.88 覆盖 4 卡全宽；纵向只留 34%~47%，避免喂给 OCR 大量描述行。
    "augments": Region(0.12, 0.34, 0.76, 0.13),
    # 选英雄：候选英雄卡片行
    "champ_cards": Region(0.06, 0.135, 0.88, 0.075),
    # 选英雄：只截三张大卡的「名字带」。y 上限 0.77 是为了排除下方
    # 备战席/小卡行（约 0.78 起）——旧区域 0.48~0.86 会把底部候选名
    # 一起读进来，出现“李青”这种没在大卡上出现的英雄。
    "champ_offer": Region(0.22, 0.50, 0.56, 0.27),
    # 三张大卡按固定列位分别截标题，避免一张宽图 OCR 混入邻卡/底部行
    "champ_offer_0": Region(0.30, 0.50, 0.17, 0.27),
    "champ_offer_1": Region(0.41, 0.50, 0.18, 0.27),
    "champ_offer_2": Region(0.55, 0.50, 0.17, 0.27),
    # 商店面板整体（用于判断商店是否打开 + 读取推荐位）
    "shop": Region(0.13, 0.10, 0.56, 0.80),
    # 结算界面
    "postgame": Region(0.28, 0.62, 0.44, 0.16),
}

REGION_LABELS = {
    "augments": "海克斯三选一",
    "champ_cards": "选英雄卡片",
    "champ_offer": "选英雄大卡标题",
    "champ_offer_0": "选英雄左卡",
    "champ_offer_1": "选英雄中卡",
    "champ_offer_2": "选英雄右卡",
    "shop": "商店/推荐位",
    "postgame": "结算界面",
}


class ScreenCapture:
    def __init__(self, scale: float = 1.0) -> None:
        self.scale = max(0.3, min(1.0, scale))
        self._sct = None
        if mss is not None:
            try:
                self._sct = mss.mss()
            except Exception:  # noqa: BLE001
                self._sct = None

    @property
    def available(self) -> bool:
        return self._sct is not None

    def monitors(self) -> list:
        if not self._sct:
            return []
        return list(self._sct.monitors)

    def monitor_rect(self, index: int = 1) -> Tuple[int, int, int, int]:
        if not self._sct:
            return (0, 0, 1920, 1080)
        mons = self._sct.monitors
        if index < len(mons):
            m = mons[index]
        else:
            m = mons[0]
        return int(m["left"]), int(m["top"]), int(m["width"]), int(m["height"])

    def grab_rect(self, rect: Dict[str, int], scale: Optional[float] = None) -> Optional[np.ndarray]:
        if not self._sct:
            return None
        try:
            raw = self._sct.grab(rect)
            arr = np.frombuffer(raw.rgb, dtype=np.uint8).reshape((raw.height, raw.width, 3))
            arr = arr[:, :, ::-1].copy()  # RGB -> BGR
        except Exception:  # noqa: BLE001
            return None
        s = self.scale if scale is None else max(0.3, min(1.0, scale))
        if s < 0.99:
            arr = self._downscale(arr, s)
        return arr

    @staticmethod
    def _downscale(arr: np.ndarray, s: float) -> np.ndarray:
        h, w = arr.shape[:2]
        nw, nh = max(4, int(w * s)), max(4, int(h * s))
        if nw == w and nh == h:
            return arr
        try:
            import cv2

            return cv2.resize(arr, (nw, nh), interpolation=cv2.INTER_AREA)
        except Exception:  # noqa: BLE001
            # 打包版排除了 cv2；旧实现用 arr[::step] 对 0.7/0.9 实际是
            # step=1，等于完全没缩放。这里改成真正的最近邻采样，
            # 商店大图（约 1400×1150）可少一半以上像素，OCR 明显变快。
            yi = (np.arange(nh, dtype=np.int32) * (h / nh)).astype(np.int32)
            xi = (np.arange(nw, dtype=np.int32) * (w / nw)).astype(np.int32)
            return arr[yi][:, xi].copy()

    def grab_region(
        self,
        region: Region,
        screen: Optional[Tuple[int, int, int, int]] = None,
        scale: Optional[float] = None,
    ) -> Optional[np.ndarray]:
        screen = screen or (0, 0, *self.monitor_rect()[2:])
        return self.grab_rect(region.to_px(screen), scale=scale)

    def grab_window(self, rect: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        return self.grab_rect({"left": rect[0], "top": rect[1], "width": rect[2], "height": rect[3]})
