"""矢量小图标：用 QPainterPath 画，避免引入图片资源、也能跟随主题换色。"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


def _pen(p: QPainter, color: str, w: float = 1.6) -> None:
    pen = QPen(QColor(color), w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)


def draw(p: QPainter, name: str, rect: QRectF, color: str, width: float = 1.6) -> None:
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    _pen(p, color, width)
    x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
    cx, cy = x + w / 2, y + h / 2
    if name == "home":
        path = QPainterPath()
        path.moveTo(x + w * 0.12, y + h * 0.45)
        path.lineTo(cx, y + h * 0.14)
        path.lineTo(x + w * 0.88, y + h * 0.45)
        p.drawPath(path)
        p.drawRoundedRect(QRectF(x + w * 0.24, y + h * 0.44, w * 0.52, h * 0.42), 2, 2)
    elif name == "grid":
        s = w * 0.32
        gap = w * 0.12
        for i in range(2):
            for j in range(2):
                p.drawRoundedRect(QRectF(x + w * 0.16 + i * (s + gap), y + h * 0.16 + j * (s + gap), s, s), 2.5, 2.5)
    elif name == "swords":
        p.drawLine(QPointF(x + w * 0.22, y + h * 0.78), QPointF(x + w * 0.76, y + h * 0.22))
        p.drawLine(QPointF(x + w * 0.24, y + h * 0.22), QPointF(x + w * 0.78, y + h * 0.78))
        p.drawLine(QPointF(x + w * 0.18, y + h * 0.62), QPointF(x + w * 0.38, y + h * 0.82))
        p.drawLine(QPointF(x + w * 0.62, y + h * 0.82), QPointF(x + w * 0.82, y + h * 0.62))
    elif name == "clock":
        p.drawEllipse(QRectF(x + w * 0.14, y + h * 0.14, w * 0.72, h * 0.72))
        p.drawLine(QPointF(cx, cy), QPointF(cx, y + h * 0.3))
        p.drawLine(QPointF(cx, cy), QPointF(x + w * 0.68, cy))
    elif name == "tool":
        p.drawEllipse(QRectF(x + w * 0.18, y + h * 0.18, w * 0.34, h * 0.34))
        p.drawLine(QPointF(x + w * 0.47, y + h * 0.47), QPointF(x + w * 0.82, y + h * 0.82))
    elif name == "users":
        p.drawEllipse(QRectF(x + w * 0.06, y + h * 0.16, w * 0.34, h * 0.34))
        head = QPainterPath()
        head.moveTo(x + w * 0.02, y + h * 0.88)
        head.quadTo(cx - w * 0.20, y + h * 0.52, x + w * 0.46, y + h * 0.88)
        p.drawPath(head)
        p.drawEllipse(QRectF(x + w * 0.50, y + h * 0.08, w * 0.36, h * 0.36))
        body = QPainterPath()
        body.moveTo(x + w * 0.44, y + h * 0.88)
        body.quadTo(x + w * 0.62, y + h * 0.44, x + w * 0.98, y + h * 0.88)
        p.drawPath(body)
    elif name == "gear":
        p.drawEllipse(QRectF(cx - w * 0.18, cy - h * 0.18, w * 0.36, h * 0.36))
        for i in range(6):
            a = math.pi * 2 * i / 6
            p.drawLine(
                QPointF(cx + math.cos(a) * w * 0.26, cy + math.sin(a) * h * 0.26),
                QPointF(cx + math.cos(a) * w * 0.38, cy + math.sin(a) * h * 0.38),
            )
    elif name == "chart":
        p.drawLine(QPointF(x + w * 0.16, y + h * 0.84), QPointF(x + w * 0.86, y + h * 0.84))
        for i, hh in enumerate((0.28, 0.48, 0.68)):
            p.drawLine(
                QPointF(x + w * (0.28 + i * 0.2), y + h * 0.84),
                QPointF(x + w * (0.28 + i * 0.2), y + h * (0.84 - hh * 0.7)),
            )
    elif name == "bolt":
        path = QPainterPath()
        path.moveTo(x + w * 0.56, y + h * 0.1)
        path.lineTo(x + w * 0.3, y + h * 0.55)
        path.lineTo(x + w * 0.5, y + h * 0.55)
        path.lineTo(x + w * 0.42, y + h * 0.9)
        path.lineTo(x + w * 0.72, y + h * 0.42)
        path.lineTo(x + w * 0.5, y + h * 0.42)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "search":
        p.drawEllipse(QRectF(x + w * 0.14, y + h * 0.14, w * 0.5, h * 0.5))
        p.drawLine(QPointF(x + w * 0.62, y + h * 0.62), QPointF(x + w * 0.86, y + h * 0.86))
    elif name == "close":
        p.drawLine(QPointF(x + w * 0.26, y + h * 0.26), QPointF(x + w * 0.74, y + h * 0.74))
        p.drawLine(QPointF(x + w * 0.74, y + h * 0.26), QPointF(x + w * 0.26, y + h * 0.74))
    elif name == "min":
        p.drawLine(QPointF(x + w * 0.26, cy), QPointF(x + w * 0.74, cy))
    elif name == "max":
        p.drawRoundedRect(QRectF(x + w * 0.28, y + h * 0.28, w * 0.44, h * 0.44), 1.6, 1.6)
    elif name == "back":
        path = QPainterPath()
        path.moveTo(x + w * 0.58, y + h * 0.22)
        path.lineTo(x + w * 0.32, cy)
        path.lineTo(x + w * 0.58, y + h * 0.78)
        p.drawPath(path)
    elif name == "check":
        path = QPainterPath()
        path.moveTo(x + w * 0.24, y + h * 0.52)
        path.lineTo(x + w * 0.44, y + h * 0.72)
        path.lineTo(x + w * 0.78, y + h * 0.3)
        p.drawPath(path)
    elif name == "warn":
        path = QPainterPath()
        path.moveTo(cx, y + h * 0.14)
        path.lineTo(x + w * 0.88, y + h * 0.82)
        path.lineTo(x + w * 0.12, y + h * 0.82)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(cx, y + h * 0.42), QPointF(cx, y + h * 0.6))
        p.drawPoint(QPointF(cx, y + h * 0.71))
    elif name == "hex":
        path = QPainterPath()
        for i in range(6):
            a = math.pi / 3 * i - math.pi / 2
            pt = QPointF(cx + math.cos(a) * w * 0.38, cy + math.sin(a) * h * 0.38)
            path.moveTo(pt) if i == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
    p.restore()
