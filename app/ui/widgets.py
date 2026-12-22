"""通用 UI 组件：全部自绘，保证圆角、间距与深浅主题一致。"""
from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Optional, Sequence

from PySide6.QtCore import (
    QEasingCurve, QPoint, QPointF, Property, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer,
    QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QBoxLayout, QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLayout,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ..core.theme import RARITY_CN, RARITY_COLORS, TIER_COLORS, Theme, wr_color

DEFAULT_THEME: Optional[Theme] = None


def T() -> Theme:
    global DEFAULT_THEME
    if DEFAULT_THEME is None:
        from ..core.theme import build_theme

        DEFAULT_THEME = build_theme("light", "paper", "jade")
    return DEFAULT_THEME


def set_theme(theme: Theme) -> None:
    global DEFAULT_THEME
    DEFAULT_THEME = theme


def _c(x: str) -> QColor:
    return QColor(x) if x else QColor("#888888")


def fmt_pct(v: Optional[float], digits: int = 1) -> str:
    return "-" if v is None else f"{v * 100:.{digits}f}%"


def fmt_num(v: Optional[float]) -> str:
    if v is None:
        return "-"
    if v >= 10000:
        return f"{v/10000:.1f}万"
    return f"{int(v):,}"


class Panel(QFrame):
    """圆角卡片，可点击、可悬停高亮。"""

    clicked = Signal()

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        padding: int = 16,
        radius: int = 14,
        hoverable: bool = False,
        fill: Optional[str] = None,
        border: Optional[str] = None,
        spacing: int = 10,
        direction: str = "v",
        shadow: bool = True,
    ) -> None:
        super().__init__(parent)
        self._radius = radius
        self._shadow = shadow
        self._hoverable = hoverable
        self._hover = False
        self._fill_override = fill
        self._border_override = border
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if direction == "v":
            self.box = QVBoxLayout(self)
        else:
            self.box = QHBoxLayout(self)
        self.box.setContentsMargins(padding, padding, padding, padding)
        self.box.setSpacing(spacing)
        if hoverable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):  # noqa: ANN001
        if self._hoverable:
            self._hover = True
            self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: ANN001
        if self._hoverable:
            self._hover = False
            self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if self._hoverable and e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        # 纸感：卡片只在下方留一道极淡的"落影"，不画四周光晕（避免像双描边）
        if self._shadow and not t.is_dark:
            p.setPen(Qt.PenStyle.NoPen)
            shadow = QColor(t.palette.shadow)
            shadow.setAlpha(16)
            p.setBrush(shadow)
            p.drawRoundedRect(r.adjusted(2, 1.5, -2, 1.5), self._radius, self._radius)
        base = QColor(self._fill_override or t.bg2)
        if self._hover and self._hoverable:
            base = QColor(t.hover)
        p.setBrush(base)
        border = QColor(self._border_override or t.line)
        if self._hover and self._hoverable:
            border = QColor(t.line2)
        p.setPen(QPen(border, 1))
        p.drawRoundedRect(r, self._radius, self._radius)
        p.end()


class HLine(QFrame):
    def __init__(self, parent: Optional[QWidget] = None, color: Optional[str] = None,
                 dotted: bool = False) -> None:
        super().__init__(parent)
        self._color = color
        self._dotted = dotted
        self.setFixedHeight(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        col = _c(self._color or T().line)
        if self._dotted:
            pen = QPen(col, 1)
            pen.setStyle(Qt.PenStyle.DotLine)
            pen.setDashPattern([1, 2.4])
            p.setPen(pen)
            p.drawLine(0, 0, self.width(), 0)
        else:
            p.fillRect(self.rect(), col)
        p.end()


class VLine(QFrame):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(1)

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.fillRect(self.rect(), _c(T().line))
        p.end()


class Label(QLabel):
    def __init__(
        self,
        text: str = "",
        size: int = 13,
        weight: int = 400,
        color: Optional[str] = None,
        parent: Optional[QWidget] = None,
        numeric: bool = False,
        serif: bool = False,
    ) -> None:
        super().__init__(text, parent)
        t = T()
        self._size, self._weight, self._color, self._numeric = size, weight, color, numeric
        self._serif = serif
        # 长句默认允许换行：否则会把整块内容的最小宽度撑大，窄窗口下被裁切
        if len(text) > 34:
            self.setWordWrap(True)
        self.apply_theme(t)

    def apply_theme(self, t: Theme) -> None:
        f = t.font(self._size, self._weight, self._numeric, getattr(self, "_serif", False))
        self.setFont(f)
        # 默认色交给全局样式，避免每个 Label 都单独 setStyleSheet（QSS 解析很贵）
        if self._color and self._color != t.text:
            self.setStyleSheet(f"color: {self._color}; background: transparent;")
        else:
            self.setStyleSheet("")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def set_color(self, color: str) -> None:
        if color == self._color:
            return
        self._color = color
        t = T()
        if color == t.text:
            self.setStyleSheet("")
        else:
            self.setStyleSheet(f"color: {color}; background: transparent;")


class ElideLabel(Label):
    """单行文本，超宽自动省略成「…」，避免把列挤乱。"""

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self.font())
        p.setPen(QColor(self._color or t.text))
        fm = QFontMetrics(self.font())
        text = fm.elidedText(self.text(), Qt.TextElideMode.ElideRight, max(10, self.width() - 2))
        p.drawText(self.rect(), int(self.alignment() or (Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)), text)
        p.end()


class Chip(QLabel):
    """小标签：自带底色的圆角胶囊。"""

    def __init__(
        self,
        text: str = "",
        color: Optional[str] = None,
        bg: Optional[str] = None,
        parent: Optional[QWidget] = None,
        size: int = 11,
    ) -> None:
        super().__init__(text, parent)
        self._color = color or T().text2
        self._bg = bg
        self._size = size
        self.setFont(T().font(size, 500))
        self._restyle()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def _restyle(self) -> None:
        bg = self._bg or T().bg3
        self.setStyleSheet(
            f"color: {self._color}; background: {bg}; border-radius: 7px;"
            f" padding: 2px 7px; font-size: {self._size}px;"
        )

    def set_style(self, text: str, color: str, bg: str) -> None:
        if (text, color, bg) == (self.text(), self._color, self._bg):
            return
        self.setText(text)
        self._color, self._bg = color, bg
        self._restyle()

    def apply_theme(self, t: Theme) -> None:
        self.setFont(t.font(self._size, 500))
        self._restyle()


class MiniTag(QWidget):
    """小徽章（MVP / SVP）：自绘，保证窄宽度下文字不被压掉。"""

    def __init__(self, text: str, color: str, size: int = 8, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._text = text
        self._color = color
        self._font = T().font(size, 700)
        fm = QFontMetrics(self._font)
        self.setFixedSize(max(30, fm.horizontalAdvance(text) + 12), 16)
        self.setToolTip(text)

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(self._color)
        bg = QColor(col)
        bg.setAlpha(30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 5, 5)
        p.setPen(col)
        p.setFont(self._font)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class TierBadge(QWidget):
    """S/A/B/C/D 档位徽章。"""

    def __init__(self, tier: str = "B", size: int = 24, parent: Optional[QWidget] = None,
                 filled: bool = True, color: Optional[str] = None) -> None:
        super().__init__(parent)
        tier = "S" if str(tier or "").upper() == "S+" else (tier or "-")
        self.tier = tier
        self._size = size
        self._filled = filled
        self._color_override = color
        self.setFixedSize(size, size)

    def set_tier(self, tier: str) -> None:
        self.tier = "S" if str(tier or "").upper() == "S+" else (tier or "-")
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = _c(self._color_override or TIER_COLORS.get(self.tier, "#6B7A90"))
        rect = QRectF(0.5, 0.5, self._size - 1, self._size - 1)
        if self._filled:
            bg = QColor(col)
            bg.setAlpha(38)
            p.setBrush(bg)
            p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 110), 1))
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(col, 1))
        rr = self._size * 0.3
        p.drawRoundedRect(rect, rr, rr)
        f = T().font(max(8, int(self._size * 0.46)), 700)
        p.setFont(f)
        p.setPen(col)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.tier)
        p.end()


class RateBar(QWidget):
    """胜率条：左起填充，区间 [lo, hi] 归一化，50% 处有刻度。"""

    def __init__(self, value: Optional[float] = None, height: int = 3, parent: Optional[QWidget] = None,
                 lo: float = 0.44, hi: float = 0.60) -> None:
        super().__init__(parent)
        self.value = value
        self._h = height
        self.lo, self.hi = lo, hi
        self.setFixedHeight(height + 3)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_value(self, v: Optional[float]) -> None:
        self.value = v
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        if self.value is None:
            return
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        y = (h - self._h) / 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(t.bg3))
        p.drawRoundedRect(QRectF(0, y, w, self._h), self._h / 2, self._h / 2)
        frac = (min(max(self.value, self.lo), self.hi) - self.lo) / max(1e-6, self.hi - self.lo)
        acc = QColor(t.accent)
        # 底噪（值本身很低时更淡），整体是一条克制的主色条，强弱由数字颜色表达
        alpha = 90 if self.value < 0.48 else (135 if self.value < 0.53 else 185)
        p.setBrush(QColor(acc.red(), acc.green(), acc.blue(), alpha))
        p.drawRoundedRect(QRectF(0, y, max(3.0, w * frac), self._h), self._h / 2, self._h / 2)
        mid = (0.5 - self.lo) / max(1e-6, self.hi - self.lo)
        if 0 < mid < 1:
            p.setBrush(QColor(t.text3))
            p.setOpacity(0.5)
            p.drawRect(QRectF(w * mid, y - 1, 1, self._h + 2))
            p.setOpacity(1.0)
        p.end()


class Sparkline(QWidget):
    def __init__(self, values: Sequence[float] = (), color: Optional[str] = None, parent: Optional[QWidget] = None,
                 height: int = 34, fill: bool = True) -> None:
        super().__init__(parent)
        self.values = list(values)
        self.color = color
        self.fill = fill
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: Sequence[float]) -> None:
        self.values = list(values)
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        if len(self.values) < 2:
            return
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height() - 2
        lo, hi = min(self.values), max(self.values)
        rng = (hi - lo) or 1e-6
        pts = []
        for i, v in enumerate(self.values):
            x = 2 + (w - 4) * i / (len(self.values) - 1)
            y = 2 + h - (v - lo) / rng * (h - 4)
            pts.append(QPoint(int(x), int(y)))
        col = _c(self.color or t.accent)
        path = QPainterPath()
        path.moveTo(pts[0])
        for pt in pts[1:]:
            path.lineTo(pt)
        if self.fill:
            area = QPainterPath(path)
            area.lineTo(pts[-1].x(), h + 2)
            area.lineTo(pts[0].x(), h + 2)
            area.closeSubpath()
            grad = QLinearGradient(0, 0, 0, h)
            c1 = QColor(col)
            c1.setAlpha(70)
            c2 = QColor(col)
            c2.setAlpha(0)
            grad.setColorAt(0, c1)
            grad.setColorAt(1, c2)
            p.setBrush(QBrush(grad))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(area)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(col, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.setBrush(col)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(pts[-1], 2.4, 2.4)
        p.end()


class Avatar(QWidget):
    """英雄/玩家头像：有图用图，没图用首字 + 档位色。"""

    def __init__(self, size: int = 40, radius: Optional[int] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self._radius = radius if radius is not None else int(size * 0.26)
        self._pm: Optional[QPixmap] = None
        self._text = ""
        self._tier = ""
        self._ring: Optional[str] = None
        self.setFixedSize(size, size)

    def set(self, pm: Optional[QPixmap], text: str = "", tier: str = "") -> None:
        self._pm, self._text, self._tier = pm, text, tier
        self.update()

    def set_ring(self, color: Optional[str]) -> None:
        self._ring = color
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self._size, self._size), self._radius, self._radius)
        p.setClipPath(path)
        if self._pm and not self._pm.isNull():
            p.drawPixmap(self.rect(), self._pm)
        else:
            col = _c(TIER_COLORS.get(self._tier, "#5D6B7E"))
            p.fillRect(self.rect(), _c(t.bg3))
            overlay = QColor(col)
            overlay.setAlpha(46)
            p.fillRect(self.rect(), overlay)
            p.setFont(t.font(int(self._size * 0.36), 600))
            p.setPen(QColor(col))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, (self._text or "?")[:1])
        p.setClipping(False)
        if self._ring:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(_c(self._ring), 2))
            p.drawRoundedRect(QRectF(1, 1, self._size - 2, self._size - 2), self._radius, self._radius)
        p.end()


class ToggleSwitch(QWidget):
    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._checked = checked
        self._t = 1.0 if checked else 0.0   # 初始状态直接到位，避免"开着却显示关"
        self.setFixedSize(38, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    # Qt 动画需要一个真正的属性，否则只有 "non-existing property" 警告且不动画
    def _get_offset(self) -> float:
        return self._t

    def _set_offset(self, v: float) -> None:
        self._t = float(v)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def _on_anim(self, v) -> None:  # noqa: ANN001
        self._t = float(v)
        self.update()

    def isChecked(self) -> bool:  # noqa: N802
        return self._checked

    def setChecked(self, on: bool, silent: bool = False) -> None:  # noqa: N802
        if on == self._checked:
            return
        self._checked = on
        self._animate()
        if not silent:
            self.toggled.emit(on)

    def _animate(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(1.0 if self._checked else 0.0)
        self._anim.start()

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self.setChecked(not self._checked)
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        w, h = self.width(), self.height()
        off = _c(t.line2)
        on = _c(t.accent)
        col = QColor(
            int(off.red() + (on.red() - off.red()) * self._t),
            int(off.green() + (on.green() - off.green()) * self._t),
            int(off.blue() + (on.blue() - off.blue()) * self._t),
        )
        p.setPen(QPen(QColor(255, 255, 255, 26) if t.is_dark else QColor(16, 24, 40, 26), 1))
        p.setBrush(col)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), h / 2, h / 2)
        p.setPen(Qt.PenStyle.NoPen)
        x = 2 + (w - h) * self._t
        p.setBrush(QColor("#FFFFFF"))
        p.drawEllipse(QRectF(x + 1, 3, h - 6, h - 6))
        p.end()


class Segmented(QWidget):
    """分段控件：用于页签、档位切换。"""

    changed = Signal(int)

    def __init__(self, items: Sequence[str], current: int = 0, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(3, 3, 3, 3)
        self._layout.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: List[QPushButton] = []
        for i, name in enumerate(items):
            b = QPushButton(name)
            b.setObjectName("Seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setChecked(i == current)
            b.setFont(T().font(11, 500))
            b.setMinimumWidth(46)
            b.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            self.group.addButton(b, i)
            self._layout.addWidget(b)
            self.buttons.append(b)
        self.group.idClicked.connect(self.changed.emit)
        self._bg = _c(T().bg3)

    def set_current(self, i: int) -> None:
        if 0 <= i < len(self.buttons):
            self.buttons[i].setChecked(True)

    def current(self) -> int:
        return self.group.checkedId()

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(_c(T().line), 1))
        p.setBrush(_c(T().bg2))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 9, 9)
        p.end()


class StatTile(Panel):
    """指标卡：大数字 + 说明 + 可选副标题。"""

    def __init__(self, label: str, value: str = "-", sub: str = "", accent: Optional[str] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=14, radius=13, spacing=4)
        self.lbl = Label(label, 11, 400, T().text3)
        self.val = Label(value, 23, 600, accent or T().text, numeric=True, serif=True)
        self.sub = Label(sub, 11, 400, T().text3)
        self.box.addWidget(self.lbl)
        self.box.addWidget(self.val)
        self.box.addWidget(self.sub)
        self.box.addStretch(1)
        self.setMinimumHeight(92)

    def update_values(self, value: str, sub: str = "", color: Optional[str] = None) -> None:
        if self.val.text() != value:
            self.val.setText(value)
        if self.sub.text() != sub:
            self.sub.setText(sub)
        if color:
            self.val.set_color(color)


class SearchBox(QLineEdit):
    def __init__(self, placeholder: str = "搜索…", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setMinimumHeight(34)
        self.setFont(T().font(12))


class CountUp(QLabel):
    """数字滚动：从 0 快速涨到目标值，用于对局详情。"""

    def __init__(self, value: int = 0, fmt: str = "{}", size: int = 16, weight: int = 600,
                 color: Optional[str] = None, serif: bool = True, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._value = int(value or 0)
        self._fmt = fmt
        self._size, self._weight, self._serif = size, weight, serif
        self._color = color or T().text
        t = T()
        self.setFont(t.font(size, weight, numeric=True, serif=serif))
        self.setStyleSheet(f"color: {self._color}; background: transparent;")
        self.setText(self._fmt.format(self._value))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(900)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)

    def _on_tick(self, v) -> None:  # noqa: ANN001
        self.setText(self._fmt.format(int(v)))

    def set_value(self, value: int, animate: bool = True) -> None:
        target = int(value or 0)
        self._value = target
        if not animate:
            self.setText(self._fmt.format(target))
            return
        self._anim.stop()
        self._anim.setStartValue(0)
        self._anim.setEndValue(target)
        self._anim.start()

    def set_color(self, color: str) -> None:
        if color == self._color:
            return
        self._color = color
        self.setStyleSheet(f"color: {color}; background: transparent;")


class ItemIcon(QWidget):
    """装备图标：圆角 + 细边，没图时显示首字。"""

    def __init__(self, size: int = 26, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self._pm: Optional[QPixmap] = None
        self._text = ""
        self.setFixedSize(size, size)

    def set(self, pm: Optional[QPixmap], text: str = "") -> None:
        self._pm, self._text = pm, text
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = 5 if self._size <= 30 else 8
        path = QPainterPath()
        path.addRoundedRect(QRectF(0.5, 0.5, self._size - 1, self._size - 1), r, r)
        p.setClipPath(path)
        if self._pm is not None and not self._pm.isNull():
            p.drawPixmap(self.rect(), self._pm)
        else:
            p.fillRect(self.rect(), QColor(t.bg3))
            p.setPen(QColor(t.text3))
            p.setFont(t.font(int(self._size * 0.4), 600))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, (self._text or "?")[:1])
        p.setClipping(False)
        p.setPen(QPen(QColor(t.line), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(0.5, 0.5, self._size - 1, self._size - 1), r, r)
        p.end()


class RadarChart(QWidget):
    """六维雷达：伤害 / 承伤 / 经济 / 补兵 / 参团率 / KDA。"""

    def __init__(self, size: int = 210, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._labels = ["伤害", "承伤", "经济", "补兵", "参团率", "KDA"]
        self._values = [0.0] * 6
        self._max = 1.0
        self.setFixedSize(size, size)

    def set_values(self, values: Sequence[float]) -> None:
        self._values = [(max(0.0, min(1.0, v))) for v in values][:6]
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = min(self.width(), self.height())
        cx, cy = self.width() / 2, self.height() / 2
        R = w * 0.34
        n = 6

        def pt(i: int, k: float):
            import math

            a = -math.pi / 2 + 2 * math.pi * i / n
            return QPointF(cx + math.cos(a) * R * k, cy + math.sin(a) * R * k)

        # 网格
        pen = QPen(QColor(t.line2), 1)
        pen.setStyle(Qt.PenStyle.DotLine)
        p.setPen(pen)
        for ring in (0.35, 0.6, 0.85, 1.0):
            path = QPainterPath()
            for i in range(n):
                path.moveTo(pt(i, ring)) if i == 0 else path.lineTo(pt(i, ring))
            path.closeSubpath()
            p.drawPath(path)
        for i in range(n):
            p.drawLine(QPointF(cx, cy), pt(i, 1.0))

        # 数据面
        path = QPainterPath()
        for i, v in enumerate(self._values):
            path.moveTo(pt(i, max(0.04, v))) if i == 0 else path.lineTo(pt(i, max(0.04, v)))
        path.closeSubpath()
        acc = QColor(t.accent)
        fill = QColor(acc)
        fill.setAlpha(38)
        p.setBrush(fill)
        p.setPen(QPen(acc, 1.4))
        p.drawPath(path)
        p.setBrush(QColor(acc))
        for i, v in enumerate(self._values):
            p.drawEllipse(pt(i, max(0.04, v)), 2.2, 2.2)

        # 标签
        p.setPen(QColor(t.text3))
        p.setFont(t.font(9, 400))
        for i, label in enumerate(self._labels):
            pos = pt(i, 1.22)
            p.drawText(QRectF(pos.x() - 40, pos.y() - 10, 80, 20),
                       Qt.AlignmentFlag.AlignCenter, label)
        p.end()


class ResponsiveRow(QWidget):
    """一排两块内容：够宽时左右并排，窗口变窄自动改上下堆叠。

    用法：row = ResponsiveRow(left_widget, right_widget, ratio=(3, 2), breakpoint=1000)
    """

    def __init__(self, left: QWidget, right: QWidget, ratio=(1, 1), breakpoint: int = 1040,
                 spacing: int = 12, parent: Optional[QWidget] = None, auto: bool = True) -> None:
        super().__init__(parent)
        self._left, self._right = left, right
        self._ratio = ratio
        self._breakpoint = breakpoint
        self._horizontal: Optional[bool] = None
        self._spacing = spacing
        self._auto = auto
        self._lay = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(spacing)
        self._relayout(True)

    def is_horizontal(self) -> bool:
        return bool(self._horizontal)

    def _needed(self) -> int:
        """按左右比例反推所需总宽度，避免两块的“最小宽度之和”够、分到单块却不够。"""
        try:
            lm = self._left.minimumSizeHint().width()
            rm = self._right.minimumSizeHint().width()
            a, b = max(1, self._ratio[0]), max(1, self._ratio[1])
            total = max(lm * (a + b) / a, rm * (a + b) / b)
            return int(total + self._spacing + 8)
        except Exception:  # noqa: BLE001
            return self._breakpoint

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        need = max(self._breakpoint, self._needed()) if self._auto else self._breakpoint
        want = self.width() >= need
        if want != self._horizontal:
            self._relayout(want)

    def _relayout(self, horizontal: bool) -> None:
        self._horizontal = horizontal
        self._lay.setDirection(
            QBoxLayout.Direction.LeftToRight if horizontal else QBoxLayout.Direction.TopToBottom
        )
        for w in (self._left, self._right):
            self._lay.removeWidget(w)
        if horizontal:
            self._lay.addWidget(self._left, self._ratio[0])
            self._lay.addWidget(self._right, self._ratio[1])
        else:
            self._lay.addWidget(self._left)
            self._lay.addWidget(self._right)


class ScrollPage(QScrollArea):
    """统一的滚动页面：内容自适应宽度；极端窄尺寸下才出横向滚动条，避免文字被硬裁掉。"""

    def __init__(self, parent: Optional[QWidget] = None, margins: int = 24) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(margins, margins - 4, margins, margins)
        self.body.setSpacing(14)
        self.setWidget(self.content)
        self.body.setAlignment(Qt.AlignmentFlag.AlignTop)


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: Optional[QWidget] = None,
                 margins: tuple = (0, 0, 0, 4)) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(*margins)
        lay.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(3)
        self.title = Label(title, 24, 600, T().text)
        self.subtitle = Label(subtitle, 11, 400, T().text3)
        left.addWidget(self.title)
        if subtitle:
            left.addWidget(self.subtitle)
        lay.addLayout(left)
        lay.addStretch(1)
        self.right = QHBoxLayout()
        self.right.setSpacing(8)
        lay.addLayout(self.right)
        self._margins = margins

    def paintEvent(self, e):  # noqa: ANN001
        """页脚画一条点线：作为"数据来源可追溯"的视觉母题。"""
        t = T()
        p = QPainter(self)
        pen = QPen(QColor(t.line2), 1)
        pen.setStyle(Qt.PenStyle.DotLine)
        pen.setDashPattern([1, 2.6])
        p.setPen(pen)
        left = self._margins[0]
        right = self.width() - self._margins[2]
        y = self.height() - 1
        p.drawLine(left, y, right, y)
        p.end()

    def add_action(self, w: QWidget) -> None:
        self.right.addWidget(w)


class Toast(QWidget):
    """轻提示：右下角浮出，自动淡出，不抢焦点。"""

    _alive: List["Toast"] = []

    def __init__(self, text: str, parent: Optional[QWidget] = None, ms: int = 2400) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.ToolTip | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 16, 10)
        dot = QLabel()
        dot.setFixedSize(6, 6)
        dot.setStyleSheet(f"background: {T().accent}; border-radius: 3px;")
        lay.addWidget(dot)
        lab = Label(text, 12, 500, T().text)
        lay.addWidget(lab)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade)
        self._timer.start(ms)
        self.adjustSize()
        Toast._alive.append(self)
        self._reposition()

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(_c(T().line2), 1))
        p.setBrush(_c(T().bg1))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 11, 11)
        p.end()

    def _reposition(self) -> None:
        from PySide6.QtGui import QGuiApplication

        scr = QGuiApplication.primaryScreen().availableGeometry()
        idx = Toast._alive.index(self)
        x = scr.right() - self.width() - 22
        y = scr.bottom() - self.height() - 22 - idx * (self.height() + 8)
        self.move(x, y)

    def _fade(self) -> None:
        eff = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(220)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.finished.connect(self._done)
        anim.start()
        self._anim = anim

    def _done(self) -> None:
        if self in Toast._alive:
            Toast._alive.remove(self)
        self.close()

    def show_(self) -> None:
        self.show()
        self.raise_()


def toast(text: str, ms: int = 2400) -> None:
    t = Toast(text, ms=ms)
    t.show_()


class KeyValueRow(QWidget):
    """左标签右数值的行，用于详情页。"""

    def __init__(self, key: str, value: str, color: Optional[str] = None, parent: Optional[QWidget] = None,
                 key_size: int = 12, val_size: int = 12) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.k = Label(key, key_size, 400, T().text3)
        self.v = Label(value, val_size, 600, color or T().text, numeric=True)
        lay.addWidget(self.k)
        lay.addStretch(1)
        lay.addWidget(self.v)


class EmptyState(QWidget):
    def __init__(self, title: str, desc: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 28, 0, 28)
        lay.setSpacing(6)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ring = QLabel("◇")
        ring.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ring.setStyleSheet(f"color: {T().text3}; font-size: 22px;")
        lay.addWidget(ring)
        t = Label(title, 13, 600, T().text2)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(t)
        if desc:
            d = Label(desc, 10, 400, T().text3)
            d.setWordWrap(True)
            d.setFixedWidth(420)
            d.setMinimumHeight(46)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.setWordWrap(True)
            lay.addWidget(d)


def clear_layout(layout) -> None:  # noqa: ANN001
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            # 保持父对象直到销毁：先 setParent(None) 会让可见子控件瞬间变成顶层窗口（点击时闪白框）
            w.hide()
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


class FlowLayout(QLayout):
    """自动换行布局：英雄卡片墙用。"""

    def __init__(self, parent: Optional[QWidget] = None, margin: int = 0, hspacing: int = 10, vspacing: int = 10) -> None:
        super().__init__(parent)
        self._items = []
        self._h = hspacing
        self._v = vspacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):  # noqa: N802
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):  # noqa: N802
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):  # noqa: N802, ANN001
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):  # noqa: N802, ANN001
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):  # noqa: N802
        return self.minimumSize()

    def minimumSize(self):  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect, test_only: bool) -> int:  # noqa: ANN001
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = eff.x(), eff.y(), 0
        for item in self._items:
            hint = self._item_size(item)
            w, h = hint.width(), hint.height()
            if x + w > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y = y + line_h + self._v
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += w + self._h
            line_h = max(line_h, h)
        return y + line_h - rect.y() + m.bottom()

    @staticmethod
    def _item_size(item):  # noqa: ANN001
        """固定尺寸卡片直接取 widget.size()。

        QWidgetItem.sizeHint() 会重新计算卡片内部布局；英雄墙 173 张卡、
        每次 heightForWidth 都算一遍，实测能占 600ms 以上。卡片本身
        setFixedSize，min==max，直接取 size 即可，布局变成纯加法。
        """
        w = item.widget()
        if w is not None and w.minimumWidth() == w.maximumWidth() and w.minimumHeight() == w.maximumHeight():
            return w.size()
        return item.sizeHint()


class MiniBars(QWidget):
    """四段小柱状图：用于「第 1–4 轮收益」对比。"""

    def __init__(self, values: Sequence[Optional[float]] = (), labels: Sequence[str] = (),
                 parent: Optional[QWidget] = None, height: int = 46, highlight: int = -1) -> None:
        super().__init__(parent)
        self.values = list(values)
        self.labels = list(labels)
        self.highlight = highlight
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values: Sequence[Optional[float]], highlight: int = -1) -> None:
        self.values = list(values)
        self.highlight = highlight
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        if not self.values:
            return
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.values)
        w = self.width() / max(1, n)
        lo, hi = 0.42, 0.62  # 固定量纲，避免 0.3pp 的差异被放大成悬崖
        span = hi - lo
        for i, v in enumerate(self.values):
            x = i * w + w * 0.18
            bw = w * 0.64
            base = self.height() - 14
            if v is None:
                continue
            frac = max(0.0, min(1.0, (v - lo) / span))
            hh = 6 + frac * (base - 12)
            col = QColor(wr_color(v))
            if i == self.highlight:
                col = QColor(t.accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 190))
            p.drawRoundedRect(QRectF(x, base - hh, bw, hh), 3, 3)
            p.setFont(t.font(9, 500, numeric=True))
            p.setPen(QColor(t.text2))
            label = self.labels[i] if i < len(self.labels) else str(i + 1)
            p.drawText(QRectF(i * w, base + 2, w, 12), Qt.AlignmentFlag.AlignCenter, label)
        p.end()


class ProportionBar(QWidget):
    """按 value/max 填充的细条，用于伤害占比等。"""

    def __init__(self, value: float = 0, max_value: float = 1, color: Optional[str] = None,
                 parent: Optional[QWidget] = None, height: int = 4) -> None:
        super().__init__(parent)
        self.value, self.max_value, self.color, self._h = value, max_value, color, height
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_c(t.bg3))
        p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), self._h / 2, self._h / 2)
        frac = 0.0 if not self.max_value else max(0.0, min(1.0, self.value / self.max_value))
        p.setBrush(_c(self.color or t.accent))
        p.drawRoundedRect(QRectF(0, 0, max(2.0, self.width() * frac), self.height()), self._h / 2, self._h / 2)
        p.end()


class AugIcon(QWidget):
    """海克斯图标：圆角方框 + 稀有度描边，与游戏内观感一致。"""

    def __init__(self, size: int = 28, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self._pm: Optional[QPixmap] = None
        self._rarity = "gold"
        self._name = ""
        self.setFixedSize(size, size)

    def set_augment(self, aug: Optional[Dict[str, Any]], icons=None) -> None:
        if not aug:
            self._pm = None
            self.update()
            return
        self._rarity = aug.get("rarity", "gold")
        self._name = aug.get("name", "")
        self._pm = icons.augment(aug["id"], self._size * 2) if icons is not None else None
        self.setToolTip(f"{self._name} · {RARITY_CN.get(self._rarity, '黄金')}")
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        from . import glyphs

        t = T()
        col = _c(RARITY_COLORS.get(self._rarity, "#E5B053"))
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(0.7, 0.7, self.width() - 1.4, self.height() - 1.4)
        radius = self._size * 0.28
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        p.setClipPath(path)
        # 图标为白色符号 + 透明底，统一垫深色底，浅色主题下也清晰
        p.fillRect(self.rect(), QColor(21, 27, 38))
        if self._pm is not None and not self._pm.isNull():
            p.drawPixmap(self.rect(), self._pm)
        elif self._name and not self._name.isdigit():
            p.setPen(QColor(col).lighter(115))
            p.setFont(t.font(int(self._size * 0.46), 700))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._name[:1])
        else:
            glyphs.draw(p, "hex", QRectF(self._size * 0.22, self._size * 0.22, self._size * 0.56, self._size * 0.56), QColor(col).name(), 1.4)
        p.setClipping(False)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(col.red(), col.green(), col.blue(), 150), 1.2))
        p.drawRoundedRect(rect, radius, radius)
        p.end()
