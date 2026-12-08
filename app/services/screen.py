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
    # 海克斯三选一：只截三张卡的「名字带」。
    # 国服实测名字在画面高度 36.5%~45.5% 之间（cardTop=18%，cardBot=66%）；
    # 旧区域截到 33%~61%，会把卡面描述也喂给 OCR，既慢又容易把描述里的短词
    # 误认成第 4 个海克斯。这里只留 34%~47%，比整块卡面少一半以上像素。
    "augments": Region(0.19, 0.34, 0.62, 0.13),
    # 选英雄：候选英雄卡片行
    "champ_cards": Region(0.06, 0.135, 0.88, 0.075),
    "champ_offer": Region(0.14, 0.48, 0.74, 0.38),
    # 三张大卡分别截标题，避免一张宽图 OCR 只命中其中一张
    "champ_offer_0": Region(0.23, 0.58, 0.20, 0.24),
    "champ_offer_1": Region(0.45, 0.58, 0.20, 0.24),
    "champ_offer_2": Region(0.67, 0.58, 0.20, 0.24),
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
            try:
                import cv2

                arr = cv2.resize(arr, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            except Exception:  # noqa: BLE001
                arr = arr[:: max(1, int(1 / s)), :: max(1, int(1 / s))]
        return arr

    def grab_region(self, region: Region, screen: Optional[Tuple[int, int, int, int]] = None) -> Optional[np.ndarray]:
        screen = screen or (0, 0, *self.monitor_rect()[2:])
        return self.grab_rect(region.to_px(screen))

    def grab_window(self, rect: Tuple[int, int, int, int]) -> Optional[np.ndarray]:
        return self.grab_rect({"left": rect[0], "top": rect[1], "width": rect[2], "height": rect[3]})
