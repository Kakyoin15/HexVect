"""选人阶段贴在三张英雄卡上的紧凑评级标签（点击穿透，不挡操作）。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import wr_color
from ...services.session import GameSession
from ..widgets import Label, T, fmt_pct
from .base import OverlayWindow


class CardHint(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.tier = "B"
        self.name = ""
        self.wr: Optional[float] = None
        self.rank: Optional[int] = None
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(9, 6, 9, 6)
        lay.setSpacing(0)
        self.line1 = QLabel("")
        self.line1.setStyleSheet("font-size: 11px; font-weight: 700; color: #E7B04A;")
        self.line2 = QLabel("")
        self.line2.setStyleSheet("font-size: 9px; color: #E8E1D5;")
        lay.addWidget(self.line1)
        lay.addWidget(self.line2)

    def set_data(self, champ: Dict[str, Any]) -> None:
        self.tier = str(champ.get("tier") or "-")
        self.name = champ.get("name") or ""
        self.wr = champ.get("wr")
        self.rank = champ.get("rank")
        self.line1.setText(f"{self.tier}  {self.name}")
        extra = f"胜率 {fmt_pct(self.wr, 1)}"
        if self.rank:
            extra += f" · 第{self.rank}位"
        self.line2.setText(extra)
        self.line2.setStyleSheet(f"font-size: 9px; color: {wr_color(self.wr)};")
        self.show()

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(9, 13, 20, 210)
        border = QColor(231, 176, 74, 150) if self.tier.upper().startswith("S") else QColor(255, 255, 255, 45)
        p.setBrush(bg)
        p.setPen(QPen(border, 1.2))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 7, 7)
        p.end()


class ChampHintsOverlay(OverlayWindow):
    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "champ_hints")
        self.set_click_through(True)
        self.hints = [CardHint(self) for _ in range(3)]
        self.hide()

    def paintEvent(self, e):  # noqa: ANN001
        # 父层只负责布局，不画任何底色；否则会像全屏遮罩一样把游戏压暗
        return

    def set_cards(self, cards: List[Dict[str, Any]]) -> None:
        for i, h in enumerate(self.hints):
            if i < len(cards):
                h.set_data(cards[i])
            else:
                h.hide()
        self.position_cards(len(cards))

    def position_cards(self, n: int) -> None:
        sx, sy, sw, sh = self.screen_rect()
        n = max(1, min(3, n))
        # 只覆盖三张卡顶部的一条窄带，绝不铺满全屏；避免 DWM 把整屏压灰。
        left = int(sx + sw * 0.30)
        top = int(sy + sh * 0.205)
        band_w = int(sw * 0.66)
        self.setGeometry(left, top, band_w, 50)
        xs = {1: (0.34,), 2: (0.16, 0.50), 3: (0.01, 0.345, 0.68)}[n]
        w = int(sw * 0.18)
        for i, hint in enumerate(self.hints[:n]):
            hint.setGeometry(int(band_w * xs[i]), 0, w, 46)

    def show_overlay(self) -> None:
        # 窄条透明层，不是全屏；子标签自身点击穿透
        self.show()
        self.raise_()
        self.set_click_through(True)
