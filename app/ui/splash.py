"""启动动画：轻量、无边框、带扫描线的科技感开屏。"""
from __future__ import annotations

import math

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..core import paths
from .widgets import T


class StartupSplash(QWidget):
    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.resize(560, 250)
        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - 280, scr.center().y() - 125)
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        self._t += 0.016
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor(8, 12, 18, 246))
        p.setPen(QPen(QColor(70, 220, 200, 80), 1.2))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 18, 18)

        # 四角科技感括号
        p.setPen(QPen(QColor(t.accent), 1.6))
        for sx, sy, dx, dy in ((18, 18, 1, 1), (self.width() - 18, 18, -1, 1),
                               (18, self.height() - 18, 1, -1),
                               (self.width() - 18, self.height() - 18, -1, -1)):
            p.drawLine(sx, sy, sx + 24 * dx, sy)
            p.drawLine(sx, sy, sx, sy + 24 * dy)

        p.setPen(QColor(t.text))
        f = QFont(t.font(24, 700).family())
        f.setPixelSize(28)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.drawText(QRectF(36, 42, 360, 40), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   paths.APP_CN.upper())
        p.setPen(QColor(t.text3))
        f.setPixelSize(10)
        f.setWeight(QFont.Weight.Normal)
        p.setFont(f)
        p.drawText(QRectF(38, 82, 420, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "ARAM INTELLIGENCE  ·  v" + paths.VERSION)

        # 扫描线 + 进度
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        for y in (118, 132, 146):
            p.drawLine(36, y, self.width() - 36, y)
        x = 36 + int((self.width() - 72) * min(1.0, self._t / 0.8))
        p.setPen(QPen(QColor(t.accent), 2.2))
        p.drawLine(36, 132, x, 132)
        p.setBrush(QColor(t.accent))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            rr = 2.2 + 1.6 * math.sin(self._t * 7 + i * 1.4)
            p.drawEllipse(QRectF(self.width() - 70 + i * 13, 180, rr * 2, rr * 2))

        p.setPen(QColor(t.text3))
        f.setPixelSize(9)
        p.setFont(f)
        p.drawText(QRectF(36, 190, 400, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "正在初始化识别引擎与本地数据…")
        p.end()
