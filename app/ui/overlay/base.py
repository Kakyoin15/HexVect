"""浮层基座：无边框、置顶、可选点击穿透、按游戏窗口定位。"""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ...core.config import Settings
from ...services import gamewin
from ...services.session import GameSession
from ..widgets import T


class OverlayWindow(QWidget):
    """所有浮层的父类：统一视觉、统一穿透与定位。"""

    def __init__(self, settings: Settings, session: GameSession, name: str) -> None:
        super().__init__(None)
        self.s = settings
        self.session = session
        self.name = name
        self._click_through = True
        self._anchor_rect: Optional[Tuple[int, int, int, int]] = None
        self._dock: Optional[Tuple[int, int, int, int]] = None
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setWindowTitle(f"hda-{name}")

    # ---------------------------------------------------------- 视觉
    def paintEvent(self, e):  # noqa: ANN001
        self.paint_shell()

    def paint_shell(self, radius: int = 12) -> None:
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        bg = QColor(13, 16, 21, int(232 * self.s.overlay.opacity / 100))
        if not t.is_dark:
            bg = QColor(252, 253, 255, int(238 * self.s.overlay.opacity / 100))
        p.setBrush(bg)
        p.setPen(QPen(QColor(255, 255, 255, 26) if t.is_dark else QColor(16, 24, 40, 22), 1))
        p.drawRoundedRect(r, radius, radius)
        p.end()

    # ---------------------------------------------------------- 位置
    def screen_rect(self) -> Tuple[int, int, int, int]:
        win = gamewin.find_game_window()
        if win:
            _, rect = win
            return rect.as_tuple()
        scr = QGuiApplication.primaryScreen()
        g = scr.geometry()
        return (g.x(), g.y(), g.width(), g.height())

    # ---------------------------------------------------------- 外侧停靠
    def set_dock(self, rect: Optional[Tuple[int, int, int, int]]) -> None:
        """由 HudManager 指定游戏窗口外侧的停靠矩形；None 表示恢复游戏内定位。"""
        new = None if rect is None else (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        if new == self._dock:
            return
        old = self._dock
        self._dock = new
        try:
            self.on_dock_changed(old, new)
        except Exception:  # noqa: BLE001
            pass
        self._apply_dock_geometry()

    def clear_dock(self) -> None:
        if self._dock is not None:
            self.set_dock(None)

    def on_dock_changed(self, old, new) -> None:  # noqa: ANN001
        """子类可覆盖：停靠宽度/是否有停靠变化时清缓存、切换紧凑布局。"""

    def _apply_dock_geometry(self) -> None:
        if self._dock is None:
            return
        x, y, w, h = self._dock
        w, h = max(1, w), max(1, h)
        # 子类有时会用 setFixedWidth/Height 锁尺寸；停靠时以停靠槽为准。
        if self.minimumWidth() != 0 or self.maximumWidth() < 16777215:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)
        if self.minimumHeight() != 0 or self.maximumHeight() < 16777215:
            self.setMinimumHeight(0)
            self.setMaximumHeight(16777215)
        if self.geometry().getRect() != (x, y, w, h):
            self.setGeometry(x, y, w, h)

    def anchor(self, x_frac: float, y_frac: float, w_frac: float, h_frac: float, dpi_scale: bool = True) -> None:
        if self._dock is not None:
            self._apply_dock_geometry()
            return
        sx, sy, sw, sh = self.screen_rect()
        scale = self.s.overlay.scale / 100.0
        w = int(sw * w_frac)
        h = int(sh * h_frac) if h_frac else self.sizeHint().height()
        x = int(sx + sw * x_frac)
        y = int(sy + sh * y_frac)
        self._anchor_rect = (x, y, w, h)
        tw, th = max(80, int(w * scale)), max(40, int(h * scale))
        # 有些浮层用 setFixedWidth/Height 按内容锁死尺寸；此时不能再拿锚点尺寸反复
        # setGeometry（会被 Qt 夹回固定值，导致每帧都判定“尺寸变了”而重绘）。
        if self.minimumWidth() == self.maximumWidth() and self.minimumWidth() > 0:
            tw = self.width()
        if self.minimumHeight() == self.maximumHeight() and self.minimumHeight() > 0:
            th = self.height()
        tw = max(tw, self.minimumWidth())
        th = max(th, self.minimumHeight())
        # 浮层贴底/贴右时，内容变高后不能让它跑出屏幕；上移而不是裁掉最后一行。
        y = min(max(sy + 8, y), sy + sh - th - 8)
        x = min(max(sx + 8, x), sx + sw - tw - 8)
        self._anchor_rect = (x, y, w, h)
        geo = (x, y, tw, th)
        # 每 0.5 秒重复 setGeometry 会让 DWM 重新合成半透明窗口，表现为整块闪烁。
        if self.geometry().getRect() != geo:
            self.setGeometry(*geo)

    def content_height(self) -> int:
        """按布局真实内容算高度，不能读当前窗口的 sizeHint。

        窗口一旦被 `setFixedHeight(66)` 锁过，`self.sizeHint()` 会被固定高度钳住；
        后续内容到了再读，永远还是 66，表现就是浮层被拍成一条线、什么都看不到。
        这里先解除自身的 min/max 高度，再问 layout 要 sizeHint。
        """
        if self._dock is not None:
            return int(self._dock[3])
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        lay = self.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
            return max(0, int(lay.sizeHint().height()))
        return max(0, int(self.sizeHint().height()))

    def fit_content(self, max_frac: float = 0.82, min_h: int = 56) -> None:
        if self._dock is not None:
            self._apply_dock_geometry()
            return
        lay = self.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        hint = self.content_height()
        sh = self.screen_rect()[3]
        h = max(min_h, min(int(hint), int(sh * max_frac)))
        # 内容比 anchor 高度大时，窗口必须至少容纳内容，否则会出现
        # 候选行互相压住、最后一行被裁掉的“折叠窗口”。
        self.setMinimumHeight(h)
        self.setFixedHeight(h)

    def reposition(self) -> None:
        if self._dock is not None:
            self._apply_dock_geometry()
            return
        if self._anchor_rect:
            x, y, w, h = self._anchor_rect
            scale = self.s.overlay.scale / 100.0
            tw, th = max(80, int(w * scale)), max(40, int(h * scale))
            if self.minimumWidth() == self.maximumWidth() and self.minimumWidth() > 0:
                tw = self.width()
            if self.minimumHeight() == self.maximumHeight() and self.minimumHeight() > 0:
                th = self.height()
            tw = max(tw, self.minimumWidth())
            th = max(th, self.minimumHeight())
            sx, sy, sw, sh = self.screen_rect()
            x = min(max(sx + 8, x), sx + sw - tw - 8)
            y = min(max(sy + 8, y), sy + sh - th - 8)
            geo = (int(x), int(y), tw, th)
            if self.geometry().getRect() != geo:
                self.setGeometry(*geo)

    # ---------------------------------------------------------- 穿透
    def set_click_through(self, on: bool) -> None:
        self._click_through = on
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, on)
        if self.isVisible():
            self._apply_win32(on)

    def _apply_win32(self, on: bool) -> None:
        try:
            gamewin.set_click_through(int(self.winId()), on)
        except Exception:  # noqa: BLE001
            pass

    def show_overlay(self) -> None:
        self.show()
        if self._dock is not None:
            # 首次 show() 时 Qt 可能按布局 sizeHint 重新调整顶层窗口；
            # 停靠模式下必须把它拉回游戏外侧的槽位。
            self._apply_dock_geometry()
        self.raise_()
        self._apply_win32(self._click_through)
        if self.s.perf().get("animations", True) and getattr(self, "animate_show", True):
            self.setWindowOpacity(0.0)
            anim = QPropertyAnimation(self, b"windowOpacity", self)
            anim.setDuration(140)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.start()
            self._anim = anim
        else:
            self.setWindowOpacity(1.0)

    def hide_overlay(self) -> None:
        self.hide()
