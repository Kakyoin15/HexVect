"""主窗口：左侧导航 + 右侧详情双栏，自绘标题栏，支持最小化到托盘。"""
from __future__ import annotations

import os

from typing import Dict, List, Optional

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QSizeGrip, QSizePolicy,
    QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from ..core import paths
from ..core.config import PERF_PROFILES, Settings
from ..core.theme import Palette, Theme, apply_theme, build_theme, system_is_dark
from ..services.dataset import get_dataset
from ..services.session import PHASE_CN, GameSession
from . import glyphs, widgets
from .icons import get_icons
from .widgets import Chip, ElideLabel, Label, T, set_theme

NAV = [
    ("home", "首页", "home"),
    ("champions", "英雄数据", "grid"),
    ("match", "对局", "swords"),
    ("social", "社交", "users"),
    ("history", "战绩", "clock"),
    ("toolbox", "工具箱", "tool"),
    ("settings", "设置", "gear"),
]


class NavButton(QWidget):
    clicked = Signal()

    def __init__(self, key: str, text: str, glyph: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.key, self.text, self.glyph = key, text, glyph
        self.active = False
        self.hover = False
        self.setFixedHeight(38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def enterEvent(self, e):  # noqa: ANN001
        self.hover = True
        self.update()

    def leaveEvent(self, e):  # noqa: ANN001
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(10, 3, self.width() - 20, self.height() - 6)
        if self.hover and not self.active:
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(r, 9, 9)
        col = t.accent if self.active else (t.text if self.hover else t.text2)
        glyphs.draw(p, self.glyph, QRectF(24, 11, 16, 16), col, 1.5)
        p.setPen(QColor(col))
        p.setFont(t.font(12, 600 if self.active else 400))
        p.drawText(QRectF(50, 0, self.width() - 60, self.height()), Qt.AlignmentFlag.AlignVCenter, self.text)
        p.end()


class Sidebar(QWidget):
    navigated = Signal(int)

    def __init__(self, settings: Settings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.setFixedWidth(212)
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 14, 0, 12)
        lay.setSpacing(4)

        brand = QWidget()
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(20, 0, 16, 0)
        bl.setSpacing(10)
        self.mark = _LogoMark(32)
        bl.addWidget(self.mark)
        names = QVBoxLayout()
        names.setSpacing(1)
        # 只保留产品名 + 版本行；去掉了旧副标题，名字/版本字号相应放大填满 32px 品牌块
        n1 = Label("HexVect", 17, 700, T().text)
        n3 = Label(f"ASSIST · v{paths.VERSION}", 9, 500, T().text3)
        n1.setToolTip(f"HexVect ASSIST · v{paths.VERSION}")
        names.addWidget(n1)
        names.addWidget(n3)
        bl.addLayout(names)
        bl.addStretch(1)
        lay.addWidget(brand)
        lay.addSpacing(14)

        self._indicator = _NavIndicator(self)
        self._indicator.hide()
        self._active_idx = 0
        self._ind_anim = QPropertyAnimation(self._indicator, b"geometry", self)
        self._ind_anim.setDuration(190)
        self._ind_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.buttons: List[NavButton] = []
        for i, (key, text, glyph) in enumerate(NAV):
            if key == "toolbox":
                sep = widgets.HLine(dotted=True)
                sep.setContentsMargins(20, 6, 20, 6)
                wrap = QWidget()
                wl = QVBoxLayout(wrap)
                wl.setContentsMargins(18, 4, 18, 4)
                wl.addWidget(sep)
                lay.addWidget(wrap)
            b = NavButton(key, text, glyph)
            b.clicked.connect(lambda idx=i: self.navigated.emit(idx))
            lay.addWidget(b)
            self.buttons.append(b)
        self.set_active(0)

        lay.addSpacing(10)
        from .patch_notes import PatchNotesCard

        self.patch_card = PatchNotesCard(self)
        lay.addWidget(self.patch_card)
        # 更新公告与底部卡片之间的弹性空间：放“悬浮窗快捷键”卡并让它吸收多余高度；
        # 窗口较矮时隐藏卡片、由 side_spacer 顶开底部卡片，避免挤压/重叠。
        self.hotkey_card = self._hotkey_card()
        lay.addWidget(self.hotkey_card, 1)
        self.side_spacer = QWidget()
        self.side_spacer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        lay.addWidget(self.side_spacer)
        self.auto_card = self._auto_card()
        lay.addWidget(self.auto_card)
        lay.addSpacing(6)
        self.player_card = self._player_card()
        lay.addWidget(self.player_card)
        lay.addSpacing(6)
        self.footer = self._footer()
        lay.addWidget(self.footer)

    def sync_hotkey_card(self, height: Optional[int] = None) -> None:
        """大屏才显示快捷键卡；侧栏自身 height 会被卡片最小高度撑大，必须用顶层窗口高度。"""
        if not hasattr(self, "hotkey_card"):
            return
        win = self.window()
        h = int(height) if height is not None else (
            win.height() if win is not None and win is not self else self.height()
        )
        # 1080p@125% 缩放时最大化后的逻辑高度约 864，因此阈值不能设太高（850 可覆盖）
        show = h >= 850
        if self.hotkey_card.isVisible() != show:
            self.hotkey_card.setVisible(show)
        if hasattr(self, "side_spacer"):
            self.side_spacer.setVisible(not show)

    def _hotkey_card(self) -> QWidget:
        ov = self.s.overlay
        card = widgets.Panel(padding=8, radius=10, spacing=2)
        card.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        card.box.setContentsMargins(10, 8, 10, 8)
        card.box.setSpacing(2)
        card.setToolTip("快捷键可在 设置 → 快捷键与窗口 修改")
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(Label("悬浮窗快捷键", 9, 600, T().text3))
        head.addStretch(1)
        chip = Chip("可改", T().text3, T().bg3, size=8)
        chip.setFixedHeight(18)
        head.addWidget(chip)
        card.box.addLayout(head)
        for key, label in (
            (ov.hotkey_aug, "海克斯浮层"),
            (ov.hotkey_shop, "装备浮层"),
            (ov.hotkey_damage, "赛后浮层"),
        ):
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            cap = Label(str(key or "-"), 8, 600, T().text2)
            cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cap.setFixedWidth(54)
            cap.setFixedHeight(20)
            cap.setStyleSheet(
                f"color: {T().text2}; background: {T().bg3}; border: 1px solid {T().line};"
                " border-radius: 5px; padding: 1px 4px; font-size: 8px;"
            )
            row.addWidget(cap)
            row.addWidget(Label(label, 9, 400, T().text3), 1)
            card.box.addLayout(row)
        # 卡片被拉高填充全屏空白时，把提示压到底部，不会出现内容挤在顶端/大段空背景
        card.box.addStretch(1)
        card.box.addWidget(widgets.HLine(dotted=True))
        for tip_text in ("鼠标移到屏幕左边缘展开侧栏", "游戏请使用无边框模式"):
            tip = Label(tip_text, 8, 400, T().text3)
            tip.setWordWrap(True)
            card.box.addWidget(tip)
        return card

    def _auto_card(self) -> QWidget:
        from ..services import regions as _regions  # noqa: F401

        card = widgets.Panel(padding=10, radius=11, spacing=4)
        card.box.setContentsMargins(12, 10, 12, 10)
        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(Label("已开启", 9, 600, T().text3))
        head.addStretch(1)
        self.auto_count = Chip("0", T().text3, T().bg3, size=9)
        head.addWidget(self.auto_count)
        card.box.addLayout(head)
        self.auto_body = QVBoxLayout()
        self.auto_body.setSpacing(3)
        card.box.addLayout(self.auto_body)
        self.refresh_automation()
        return card

    def refresh_automation(self) -> None:
        if not hasattr(self, "auto_body"):
            return
        while self.auto_body.count():
            it = self.auto_body.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        a = self.s.automation
        items = []
        if a.enabled:
            if a.auto_accept:
                items.append("自动接受对局" + ("（立即）" if a.accept_delay_ms < 100 else f"（{a.accept_delay_ms/1000:.1f}s）"))
            if a.auto_honor:
                items.append("赛后点赞")
            if a.auto_play_again:
                items.append("自动返回房间")
        f = self.s.flash
        if f.apply_melee:
            items.append(f"自动换技能·{f.main_key} 闪 + 雪球")
        if f.apply_ranged:
            items.append(f"自动换技能·{f.main_key} 闪 + 疾跑")

        self.auto_count.set_style(str(len(items)), T().accent if items else T().text3,
                                  T().accent_soft if items else T().bg3)
        if not items:
            self.auto_body.addWidget(Label("自动化全部关闭", 9, 400, T().text3))
            return
        # 侧栏高度有限：最多显示 4 条，其余汇总成一行，避免行被压扁成一条线
        for text in items[:4]:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(6)
            dot = QWidget()
            dot.setFixedSize(4, 4)
            dot.setStyleSheet(f"background: {T().accent}; border-radius: 2px;")
            row.addWidget(dot)
            lb = ElideLabel(text, 9, 400, T().text2)
            lb.setToolTip(text)
            lb.setMinimumWidth(0)
            row.addWidget(lb, 1)
            box = QWidget()
            box.setFixedHeight(18)
            box.setLayout(row)
            self.auto_body.addWidget(box)
        if len(items) > 4:
            more = Label(f"另有 {len(items) - 4} 项", 8, 400, T().text3)
            more.setFixedHeight(14)
            self.auto_body.addWidget(more)

    def _player_card(self) -> Panel:
        """小尺寸玩家卡：头像、昵称、大区·连接状态。未连接时整体降级为灰。"""
        card = widgets.Panel(padding=9, radius=11, direction="h", hoverable=True)
        card.setToolTip("点击复制 ID，方便加好友")
        card.clicked.connect(self._copy_id)
        card.box.setContentsMargins(10, 8, 10, 8)
        card.box.setSpacing(8)
        self.p_avatar = widgets.Avatar(30, radius=9)
        self.p_avatar.set(None, "?")
        card.box.addWidget(self.p_avatar)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.p_name = Label("未连接", 11, 600, T().text2)
        col.addWidget(self.p_name)
        line = QHBoxLayout()
        line.setSpacing(4)
        self.p_dot = QWidget()
        self.p_dot.setFixedSize(5, 5)
        self.p_dot.setStyleSheet("background: #A8A296; border-radius: 2px;")
        line.addWidget(self.p_dot)
        self.p_sub = Label("等待客户端", 9, 400, T().text3)
        line.addWidget(self.p_sub)
        line.addStretch(1)
        col.addLayout(line)
        rl = QHBoxLayout()
        rl.setSpacing(4)
        self.p_region = Label("", 9, 400, T().text3)
        rl.addWidget(self.p_region, 1)
        self.p_info = Label("ⓘ", 9, 600, T().text3)
        self.p_info.setCursor(Qt.CursorShape.PointingHandCursor)
        self.p_info.setToolTip("查看跨区互通说明")
        self.p_info.mouseReleaseEvent = lambda e: self._show_region_help()  # type: ignore[assignment]
        rl.addWidget(self.p_info)
        col.addLayout(rl)
        card.box.addLayout(col, 1)
        return card

    def _copy_id(self) -> None:
        from PySide6.QtGui import QGuiApplication

        text = getattr(self, "_last_summoner", "") or ""
        if not text or text == "未连接":
            widgets.toast("还没连上客户端，暂时没有可复制的 ID")
            return
        QGuiApplication.clipboard().setText(text)
        widgets.toast(f"已复制 {text}", 2200)

    def _show_region_help(self) -> None:
        from .dialogs.region import RegionDialog

        RegionDialog(self.window()).exec()

    def _footer(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(20, 6, 20, 0)
        lay.setSpacing(5)
        self.status = Label("", 9, 500, T().text3)
        self.status.setVisible(False)
        self.meta = Label("OCR 待命 · 均衡档", 9, 400, T().text3)
        lay.addWidget(self.meta)
        return w

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        self.sync_hotkey_card()
        if hasattr(self, "_indicator") and hasattr(self, "_active_idx"):
            self._place_indicator()

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        QTimer.singleShot(0, self._place_indicator)

    def _place_indicator(self) -> None:
        idx = getattr(self, "_active_idx", 0)
        if not (0 <= idx < len(getattr(self, "buttons", []))):
            return
        btn = self.buttons[idx]
        self._indicator.setGeometry(QRect(10, btn.y() + 3, self.width() - 20, max(8, btn.height() - 6)))
        self._indicator.show()
        self._indicator.raise_()

    def set_active(self, idx: int) -> None:
        self._active_idx = idx
        if hasattr(self, "patch_card"):
            self.patch_card.setVisible(True)
        for i, b in enumerate(self.buttons):
            b.active = i == idx
            b.update()
        if not (0 <= idx < len(self.buttons)):
            return
        btn = self.buttons[idx]
        target = QRect(10, btn.y() + 3, self.width() - 20, btn.height() - 6)
        self._indicator.show()
        self._indicator.raise_()
        if self._indicator.geometry().isNull():
            self._indicator.setGeometry(target)
        else:
            self._ind_anim.stop()
            self._ind_anim.setStartValue(self._indicator.geometry())
            self._ind_anim.setEndValue(target)
            self._ind_anim.start()

    def update_status(self, state: Dict) -> None:
        t = T()
        key = (
            bool(state.get("connected")), state.get("summoner"), state.get("region"),
            int(state.get("summoner_icon") or 0), state.get("ocr_backend"),
            round(float(state.get("ocr_ms") or 0)), self.s.perf_tier,
            self.s.streamer_mode, self.s.streamer_use_champion,
        )
        if key == getattr(self, "_status_key", None):
            return
        self._status_key = key
        if state.get("connected"):
            self.status.setText(f"● 已连接 · {state.get('summoner') or '客户端'}")
            self.status.set_color("#3FBF8F")
        else:
            self.status.setText("● 客户端未连接")
            self.status.set_color(t.text3)
        # 玩家小卡
        if state.get("connected"):
            real = state.get("summoner") or "已连接"
            self._last_summoner = real
            if getattr(self.s, "streamer_mode", False):
                if getattr(self.s, "streamer_use_champion", False):
                    from ..services.dataset import get_dataset

                    champ = get_dataset().champ(state.get("champion_id") or 0) or {}
                    nm = champ.get("name") or "主播模式"
                else:
                    nm = "主播模式"
            else:
                nm = real
            self.p_name.setText(nm if len(nm) <= 10 else nm[:10] + "…")
            self.p_name.set_color(t.text)
            self.p_dot.setStyleSheet(f"background: {t.accent}; border-radius: 2px;")
            from ..services import regions

            self.p_sub.setText("敏感信息已隐藏" if getattr(self.s, "streamer_mode", False)
                               else f"{state.get('region') or '国服'} · 已连接")
            self.p_region.setText("大区互通查询")
            self.p_region.setToolTip("查看可以和哪些大区一起玩")
            icon_id = int(state.get("summoner_icon") or 0)
            self._avatar_icon_id = icon_id
            pm = get_icons(self.s.perf().get("icon_download", True)).profile(icon_id, 60) if icon_id else None
            self.p_avatar.set(pm, nm)
        else:
            self.p_name.setText("未连接")
            self.p_name.set_color(t.text2)
            self.p_dot.setStyleSheet("background: #A8A296; border-radius: 2px;")
            self.p_sub.setText("等待客户端")
            self.p_region.setText("大区互通查询")
            self.p_region.setToolTip("查看可以和哪些大区一起玩")
        backend = state.get("ocr_backend") or "off"
        ms = state.get("ocr_ms") or 0
        tier = PERF_PROFILES.get(self.s.perf_tier, {}).get("label", "均衡")
        self.meta.setText(f"OCR {backend} · {ms:.0f}ms · {tier}" if ms else f"OCR {backend} · {tier}")


class _NavIndicator(QWidget):
    """导航激活条：整块背景 + 左侧竖条，切换时上下滑动。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, self.width(), self.height())
        p.setPen(Qt.PenStyle.NoPen)
        col = QColor(t.accent)
        col.setAlpha(30)
        p.setBrush(col)
        p.drawRoundedRect(r, 9, 9)
        p.setBrush(QColor(t.accent))
        p.drawRoundedRect(QRectF(0, r.center().y() - 8, 3, 16), 1.5, 1.5)
        p.end()


class _LogoMark(QWidget):
    def __init__(self, size: int = 30, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, e):  # noqa: ANN001
        from PySide6.QtGui import QPainterPath

        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(0, 0, self._size, self._size)
        icon_file = paths.data_dir() / "app_icon.png"
        if icon_file.exists():
            pm = QPixmap(str(icon_file))
            if not pm.isNull():
                path = QPainterPath()
                path.addRoundedRect(r, self._size * 0.28, self._size * 0.28)
                p.setClipPath(path)
                p.drawPixmap(self.rect(), pm)
                p.end()
                return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.accent))
        p.setOpacity(0.16)
        p.drawRoundedRect(r, 9, 9)
        p.setOpacity(1.0)
        glyphs.draw(p, "hex", r.adjusted(4, 4, -4, -4), t.accent, 1.6)
        p.end()


class TitleBar(QWidget):
    def __init__(self, win: "MainWindow") -> None:
        super().__init__(win)
        self.win = win
        self.setFixedHeight(46)
        self._drag: Optional[QPoint] = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 6, 8, 6)
        lay.setSpacing(8)
        self.crumb = Label("HexVect", 13, 700, T().text2)
        lay.addWidget(self.crumb)
        self.phase = Chip("未连接", T().text3, T().bg3, size=12)
        self.phase.setFixedHeight(28)
        lay.addWidget(self.phase)
        self.auto_chip = Chip("", T().accent, T().accent_soft, size=11)
        self.auto_chip.setFixedHeight(28)
        self.auto_chip.setVisible(False)
        lay.addWidget(self.auto_chip)
        lay.addStretch(1)
        lay.addSpacing(10)
        for glyph, tip, slot in (("min", "最小化", self.win.showMinimized), ("max", "最大化", self.win.toggle_max), ("close", "关闭", self.win.close)):
            b = _WinButton(glyph, tip)
            b.clicked.connect(slot)
            lay.addWidget(b)

    def mousePressEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.win.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):  # noqa: ANN001
        if self._drag and e.buttons() & Qt.MouseButton.LeftButton:
            if self.win.isMaximized():
                return
            self.win.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        self._drag = None

    def mouseDoubleClickEvent(self, e):  # noqa: ANN001
        self.win.toggle_max()


class _WinButton(QWidget):
    clicked = Signal()

    def __init__(self, glyph: str, tip: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.glyph, self.tip = glyph, tip
        self.hover = False
        self.setFixedSize(30, 26)
        self.setToolTip(tip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def enterEvent(self, e):  # noqa: ANN001
        self.hover = True
        self.update()

    def leaveEvent(self, e):  # noqa: ANN001
        self.hover = False
        self.update()

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.hover:
            col = "#E4572E" if self.glyph == "close" else t.hover
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 7, 7)
        glyphs.draw(p, self.glyph, QRectF(8, 5, 14, 16), "#FFFFFF" if (self.hover and self.glyph == "close") else t.text2, 1.4)
        p.end()


class _Backdrop(QWidget):
    """主窗口背景：默认纯色 / 三套内置壁纸 / 自定义壁纸。"""

    WALLPAPERS = {
        "wall_gold": "wallpapers/wall1.jpg",
        "wall_blue": "wallpapers/wall3.jpg",
        "wall_min": "wallpapers/wall2.jpg",
    }

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.s = settings
        self._hero_pm: Optional[QPixmap] = None
        self._wall_pm: Optional[QPixmap] = None
        self._scaled: Optional[QPixmap] = None
        self._scaled_key = (0, 0, 0)
        self._pending_pm: Optional[QPixmap] = None
        self._pending_key = (0, 0, 0)
        self._scale_timer = QTimer(self)
        self._scale_timer.setSingleShot(True)
        self._scale_timer.setInterval(120)
        self._scale_timer.timeout.connect(self._rescale_pending)
        self._opacity = 0.0
        self._champ = 0
        self.refresh()

    def _do_scale(self, pm: QPixmap, key) -> None:  # noqa: ANN001
        self._scaled = pm.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
        self._scaled_key = key
        self._pending_pm = None

    def _rescale_pending(self) -> None:
        if self._pending_pm is not None and not self._pending_pm.isNull():
            # 若期间已经缩回原尺寸（缓存仍然有效），不要再按过期尺寸重采样
            if self._pending_key[:2] == (self.width(), self.height()):
                self._do_scale(self._pending_pm, self._pending_key)
                self.update()

    def refresh(self) -> None:
        if hasattr(self, "_scale_timer"):
            self._scale_timer.stop()
        self._pending_pm = None
        mode = getattr(self.s, "background_mode", "default")
        self._wall_pm = None
        if mode in self.WALLPAPERS:
            path = paths.asset_dir() / self.WALLPAPERS[mode]
            if path.exists():
                self._wall_pm = QPixmap(str(path))
        elif mode == "custom":
            path = getattr(self.s, "background_path", "")
            if path:
                self._wall_pm = QPixmap(path)
        # 旧版「英雄背景」不再支持，回退到默认，避免残留状态导致切不回去
        if mode == "hero":
            self.s.background_mode = "default"
        self._scaled = None
        self._scaled_key = (0, 0, 0)
        self._hero_pm = None
        self._opacity = 0.82 if mode in self.WALLPAPERS else (0.50 if mode == "custom" else 0.0)
        self.update()
        self.repaint()

    def set_champ(self, cid: int) -> None:
        self._champ = int(cid or 0)
        self.refresh()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor(t.bg0))
        pm = self._wall_pm or self._hero_pm
        if pm is not None and not pm.isNull():
            key = (self.width(), self.height(), id(pm))
            exact = self._scaled is not None and self._scaled_key == key
            if not exact:
                if self._scaled is None:
                    self._do_scale(pm, key)
                else:
                    # 拖边框时每帧都用 Smooth 重采样整张壁纸非常卡：先用旧缓存拉伸过渡，
                    # 停下 120ms 后再高质量缩放一次。
                    self._pending_pm = pm
                    self._pending_key = key
                    if not self._scale_timer.isActive():
                        self._scale_timer.start(120)
            scaled = self._scaled
            if scaled is not None:
                p.setOpacity(self._opacity)
                if self._scaled_key == key:
                    x = (self.width() - scaled.width()) // 2
                    y = (self.height() - scaled.height()) // 2
                    p.drawPixmap(x, y, scaled)
                else:
                    p.drawPixmap(self.rect(), scaled)
                p.setOpacity(1.0)
            p.fillRect(self.rect(), QColor(8, 10, 12, 70) if t.is_dark else QColor(242, 243, 245, 110))
        p.end()


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication, settings: Settings, session: GameSession) -> None:
        super().__init__()
        self.app = app
        self.s = settings
        self.session = session
        self.setWindowTitle(f"{paths.APP_CN} v{paths.VERSION}")
        self.setMinimumSize(1040, 720)
        self.resize(1280, 820)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self._build()
        self._apply_theme(recreate=False)
        self._tray()
        self._rz_edge = ""
        self._rz_start = None
        self._rz_geo = None
        self._rz_cursor = False
        self._rz_pending = None
        # 拖边框时鼠标事件可能 125~1000Hz；合并到约 12ms 一次 setGeometry，避免每帧整窗重排卡顿
        self._rz_apply_timer = QTimer(self)
        self._rz_apply_timer.setSingleShot(True)
        self._rz_apply_timer.setInterval(12)
        self._rz_apply_timer.timeout.connect(self._apply_rz_pending)
        self._avatar_icon_id = 0
        self._avatar_timer = QTimer(self)
        self._avatar_timer.setInterval(1200)
        self._avatar_timer.timeout.connect(self._refresh_avatar)
        self._avatar_timer.start()
        app.installEventFilter(self)
        self.session.state_changed.connect(self._on_state)
        self.session.toast.connect(widgets.toast)
        if settings.window_geometry:
            try:
                from PySide6.QtCore import QByteArray

                self.restoreGeometry(QByteArray.fromHex(settings.window_geometry.encode()))
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 四边/四角手动缩放
    def _edge_at(self, gpos):  # noqa: ANN001
        r = self.geometry()
        origin = self.mapToGlobal(QPoint(0, 0))
        b = 9
        x, y = gpos.x() - origin.x(), gpos.y() - origin.y()
        if x < -b or y < -b or x > self.width() + b or y > self.height() + b:
            return ""
        left, right = x <= b, x >= self.width() - b
        top, bottom = y <= b, y >= self.height() - b
        if top and left: return "tl"
        if top and right: return "tr"
        if bottom and left: return "bl"
        if bottom and right: return "br"
        if left: return "l"
        if right: return "r"
        if top: return "t"
        if bottom: return "b"
        return ""

    def leaveEvent(self, e):  # noqa: ANN001
        self._clear_resize_cursor()
        super().leaveEvent(e)

    def changeEvent(self, e):  # noqa: ANN001
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self._clear_resize_cursor()
        super().changeEvent(e)

    def _clear_resize_cursor(self) -> None:
        from PySide6.QtWidgets import QApplication

        # 之前每次 MouseMove 都 setOverrideCursor，会堆叠几十层；必须一次清空
        while QApplication.overrideCursor() is not None:
            QApplication.restoreOverrideCursor()
        self._rz_cursor = False

    def _apply_rz_pending(self) -> None:
        p = self._rz_pending
        if not p:
            return
        self._rz_pending = None
        x, y, w, h = p
        if (int(x), int(y), int(w), int(h)) == (self.x(), self.y(), self.width(), self.height()):
            return
        self.setGeometry(int(x), int(y), int(w), int(h))

    def eventFilter(self, obj, ev):  # noqa: ANN001
        try:
            et = ev.type()
            # 先过滤非鼠标事件：以前每个事件都进 Python eventFilter 并调 super()，
            # 拖边框重绘/布局期间事件量很大，会额外卡顿。
            if et not in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
                return False
            if self._rz_edge:
                if et == QEvent.Type.MouseMove and (ev.buttons() & Qt.MouseButton.LeftButton):
                    d = ev.globalPosition().toPoint() - self._rz_start
                    g = self._rz_geo
                    x, y, w, h = g.x(), g.y(), g.width(), g.height()
                    minw, minh = self.minimumWidth(), self.minimumHeight()
                    if "l" in self._rz_edge:
                        nw = max(minw, w - d.x()); x = g.x() + (w - nw); w = nw
                    if "r" in self._rz_edge:
                        w = max(minw, w + d.x())
                    if "t" in self._rz_edge:
                        nh = max(minh, h - d.y()); y = g.y() + (h - nh); h = nh
                    if "b" in self._rz_edge:
                        h = max(minh, h + d.y())
                    self._rz_pending = (x, y, w, h)
                    if not self._rz_apply_timer.isActive():
                        self._rz_apply_timer.start()
                    return True
                if et == QEvent.Type.MouseButtonRelease:
                    self._rz_apply_timer.stop()
                    self._apply_rz_pending()
                    self._rz_edge = ""
                    self._clear_resize_cursor()
                    return True
            if self.isMaximized() or QApplication.activeWindow() is not self:
                return False
            if et == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                edge = self._edge_at(ev.globalPosition().toPoint())
                if edge:
                    self._rz_edge = edge
                    self._rz_start = ev.globalPosition().toPoint()
                    self._rz_geo = self.geometry()
                    self._rz_pending = None
                    return True
            elif et == QEvent.Type.MouseMove:
                edge = self._edge_at(ev.globalPosition().toPoint())
                shapes = {"l": Qt.CursorShape.SizeHorCursor, "r": Qt.CursorShape.SizeHorCursor,
                          "t": Qt.CursorShape.SizeVerCursor, "b": Qt.CursorShape.SizeVerCursor,
                          "tl": Qt.CursorShape.SizeFDiagCursor, "br": Qt.CursorShape.SizeFDiagCursor,
                          "tr": Qt.CursorShape.SizeBDiagCursor, "bl": Qt.CursorShape.SizeBDiagCursor}
                if edge:
                    if not self._rz_cursor:
                        QApplication.setOverrideCursor(shapes[edge])
                        self._rz_cursor = True
                elif self._rz_cursor:
                    self._clear_resize_cursor()
        except Exception:  # noqa: BLE001
            pass
        return False

    # ------------------------------------------------------------ 构建
    def _build(self) -> None:
        self.backdrop = _Backdrop(self.s)
        root = self.backdrop
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.sidebar = Sidebar(self.s)
        self.sidebar.navigated.connect(self.switch_page)
        outer.addWidget(self.sidebar)

        right = QWidget()
        right.setObjectName("ContentArea")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.titlebar = TitleBar(self)
        rl.addWidget(self.titlebar)
        self.stack = QStackedWidget()
        rl.addWidget(self.stack, 1)

        grip_row = QWidget()
        grip_row.setFixedHeight(14)
        gl = QHBoxLayout(grip_row)
        gl.setContentsMargins(0, 0, 2, 2)
        gl.addStretch(1)
        gl.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignRight)
        rl.addWidget(grip_row)
        outer.addWidget(right, 1)

        self.pages: Dict[str, QWidget] = {}
        self._load_pages()
        self.switch_page(min(self.s.nav_index, len(NAV) - 1), save=False)

    def _load_pages(self) -> None:
        """页面按需构建：首屏只建首访页，切到哪页才建哪页，启动更快。"""
        self.pages = {}
        self._built: set = set()
        for key, _label, _g in NAV:
            holder = QWidget()
            holder.setObjectName(f"holder_{key}")
            self.pages[key] = holder
            self.stack.addWidget(holder)
        self._ensure_page(NAV[min(self.s.nav_index, len(NAV) - 1)][0])

    def _factory(self, key: str):
        from .pages import champions, history, home, match, settings as settings_page, social, toolbox

        return {
            "home": lambda: home.HomePage(self.s, self.session),
            "champions": lambda: champions.ChampionsPage(self.s, self.session),
            "match": lambda: match.MatchPage(self.s, self.session),
            "social": lambda: social.SocialPage(self.s, self.session),
            "history": lambda: history.HistoryPage(self.s, self.session),
            "toolbox": lambda: toolbox.ToolboxPage(self.s, self.session),
            "settings": lambda: settings_page.SettingsPage(self.s, self.session, self),
        }.get(key)

    def _ensure_page(self, key: str) -> QWidget:
        if key in self._built:
            return self.pages[key]
        factory = self._factory(key)
        if factory is None:
            return self.pages[key]
        idx = self.stack.indexOf(self.pages[key])
        old = self.pages[key]
        try:
            page = factory()
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            try:
                self.session.log.emit("error", f"页面 {key} 加载失败：{exc}")
            except Exception:  # noqa: BLE001
                pass
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(28, 28, 28, 28)
            lay.addWidget(Label(f"页面加载失败：{exc}", 12, 600, "#BE5545"))
            lay.addWidget(Label("已记录到运行日志，请把日志发给开发者。", 9, 400, T().text3))
            lay.addStretch(1)
        self.stack.insertWidget(idx, page)
        self.stack.removeWidget(old)
        old.deleteLater()
        self.pages[key] = page
        self._built.add(key)
        return page

    # ------------------------------------------------------------ 显示器
    def _on_hotkey(self, key: str) -> None:
        if key.startswith("bench"):
            # 备战席换人只在选人阶段有意义；对局内按 Alt+4/5 不再弹“备战席没有这个位置”。
            if getattr(self.session.st, "phase", "") == "ChampSelect":
                try:
                    self.session.swap_bench(int(key[-1]))
                except Exception:  # noqa: BLE001
                    pass
            return
        if getattr(self, "hud", None) is not None:
            self.hud.toggle_key(key)

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        if hasattr(self, "sidebar"):
            self.sidebar.sync_hotkey_card(self.height())

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        if hasattr(self, "sidebar"):
            self.sidebar.sync_hotkey_card(self.height())
        if getattr(self, "_screen_hooked", False):
            return
        self._screen_hooked = True
        handle = self.windowHandle()
        if handle is not None:
            handle.screenChanged.connect(self._on_screen_changed)

    def _on_screen_changed(self, screen) -> None:  # noqa: ANN001
        """拖到另一块屏（分辨率/缩放不同）时，把窗口收回可用区域并重排。"""
        if screen is None:
            return
        avail = screen.availableGeometry()
        w = min(max(self.width(), self.minimumWidth()), avail.width())
        h = min(max(self.height(), self.minimumHeight()), avail.height())
        if (w, h) != (self.width(), self.height()):
            self.resize(w, h)
        frame = self.frameGeometry()
        if not avail.contains(frame):
            frame.moveCenter(avail.center())
            self.move(frame.topLeft())
        self.stack.updateGeometry()
        self.update()

    # ------------------------------------------------------------ 主题
    def _apply_theme(self, recreate: bool = True) -> None:
        mode = self.s.theme_mode
        if mode == "system":
            mode = "dark" if system_is_dark() else "light"
        theme = build_theme(mode, self.s.palette, self.s.accent)
        set_theme(theme)
        apply_theme(self.app, theme)
        self._repaint_all(self)

    def rebuild_theme(self) -> None:
        idx = self.stack.currentIndex()
        old = [self.pages[k] for k in self.pages]
        self._apply_theme()
        self._load_pages()
        for w in old:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.switch_page(idx, save=False)

    def _repaint_all(self, w: QWidget) -> None:
        w.update()
        for c in w.findChildren(QWidget):
            c.update()

    # ------------------------------------------------------------ 导航
    def switch_page(self, idx: int, save: bool = True) -> None:
        if idx < 0 or idx >= len(NAV):
            return
        if idx == self.stack.currentIndex() and self.stack.currentWidget() is not None:
            return
        import time as _t

        self._last_switch_ts = _t.monotonic()
        self._ensure_page(NAV[idx][0])
        self.stack.setCurrentIndex(idx)
        self._fade_in(self.stack.currentWidget())
        self.sidebar.set_active(idx)
        key, label, _ = NAV[idx]
        self.titlebar.crumb.setText("HexVect")
        page = self.pages.get(key)
        fn = getattr(page, "on_show", None)
        if callable(fn):
            try:
                fn()
            except Exception:  # noqa: BLE001
                pass
        if save:
            self.s.nav_index = idx
            # 连续点侧栏时不要每次都写盘（杀软/磁盘扫描会造成偶发 2–3 秒卡顿）
            if not hasattr(self, "_nav_save_timer"):
                self._nav_save_timer = QTimer(self)
                self._nav_save_timer.setSingleShot(True)
                self._nav_save_timer.timeout.connect(self.s.save)
            self._nav_save_timer.start(700)

    def _fade_in(self, w) -> None:
        """页面切换淡入：用一层会淡出的遮罩，避免 QGraphicsOpacityEffect 让滚动页整页透明。"""
        # 整页 opacity 效果会强制 DWM 建离屏层，连续切页时可能造成 2–3 秒合成停顿；
        # 侧栏指示器仍有动画，这里默认不做整页淡入。
        return
        if w is None or not self.s.perf().get("animations", True):
            return
        import time as _time

        now = _time.monotonic()
        if now - getattr(self, "_last_fade_ts", 0.0) < 1.0:
            return
        self._last_fade_ts = now
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        veil = QWidget(w)
        veil.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        veil.setStyleSheet(f"background: {T().bg0};")
        veil.setGeometry(w.rect())
        veil.show()
        veil.raise_()
        eff = QGraphicsOpacityEffect(veil)
        eff.setOpacity(0.92)
        veil.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", self)
        anim.setDuration(120)
        anim.setStartValue(0.92)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        if not hasattr(self, "_page_anims"):
            self._page_anims = []
        self._page_anims.append(anim)
        QTimer.singleShot(260, veil.deleteLater)

    def _refresh_avatar(self) -> None:
        if not getattr(self, "p_avatar", None) or not self._avatar_icon_id:
            return
        if self.p_avatar._pm is not None:
            return
        pm = get_icons(self.s.perf().get("icon_download", True)).profile(self._avatar_icon_id, 60)
        if pm is not None:
            self.p_avatar.set(pm, self._last_summoner or "?")

    def _on_state(self, st: Dict) -> None:
        if not hasattr(self, "_hotkeys"):
            from ..services.hotkeys import HotkeyManager

            self._hotkeys = HotkeyManager(self.s, self)
            self._hotkeys.triggered.connect(self._on_hotkey)
        if hasattr(self, "backdrop") and getattr(self.s, "background_mode", "default") == "hero":
            self.backdrop.set_champ(st.get("champion_id") or 0)
        self.sidebar.update_status(st)
        phase = st.get("phase") or ""
        label = PHASE_CN.get(phase, phase or "未连接")
        self.titlebar.phase.setText(label if st.get("connected") else "未连接")
        a = self.s.automation
        n = sum(1 for f in (a.auto_accept, a.auto_honor, a.auto_play_again) if f) if a.enabled else 0
        self.titlebar.auto_chip.setVisible(bool(n))
        if n:
            self.titlebar.auto_chip.set_style(f"自动化 {n}", T().accent, T().accent_soft)
        for page in self.pages.values():
            fn = getattr(page, "on_state", None)
            if callable(fn):
                try:
                    fn(st)
                except Exception:  # noqa: BLE001
                    pass
        if getattr(self, "hud", None) is not None:
            try:
                self.hud.on_state(st)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 托盘 / 窗口
    def _tray(self) -> None:
        self.tray = QSystemTrayIcon(_tray_icon(), self)
        self.tray.setToolTip(f"{paths.APP_CN} v{paths.VERSION}")
        menu = QMenu()
        act_show = QAction("显示主界面", self)
        act_show.triggered.connect(self._restore)
        act_overlay = QAction("显示/隐藏浮层", self)
        act_overlay.triggered.connect(self._toggle_overlay)
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self._quit)
        menu.addAction(act_show)
        menu.addAction(act_overlay)
        menu.addSeparator()
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self._restore() if r == QSystemTrayIcon.ActivationReason.DoubleClick else None)
        self.tray.show()

    def attach_hud(self, hud) -> None:  # noqa: ANN001
        self.hud = hud

    def _toggle_overlay(self) -> None:
        hud = getattr(self, "hud", None)
        if hud is not None:
            hud.toggle_visible()

    def _restore(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _quit(self) -> None:
        self._really_close = True
        self.hide()
        self._quit_now()
        # 兜底：某些 Windows 环境下 QApplication.quit() 被托盘/浮层拖住
        QTimer.singleShot(1500, lambda: os._exit(0))

    def toggle_max(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def _on_hotkey(self, key: str) -> None:
        if key.startswith("bench"):
            # 备战席换人只在选人阶段有意义；对局内按 Alt+4/5 不再弹“备战席没有这个位置”。
            if getattr(self.session.st, "phase", "") == "ChampSelect":
                try:
                    self.session.swap_bench(int(key[-1]))
                except Exception:  # noqa: BLE001
                    pass
            return
        if getattr(self, "hud", None) is not None:
            self.hud.toggle_key(key)

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        self.apply_privacy()
        if not getattr(self, "_warm_started", False):
            self._warm_started = True
            QTimer.singleShot(900, lambda: self._warm_pages(0))

    def _warm_pages(self, i: int = 0) -> None:
        """空闲时逐页预构建：把首次点击的 300–900ms 摊到后台，界面不集中卡。"""
        import time as _t

        if _t.monotonic() - getattr(self, "_last_switch_ts", 0.0) < 0.9:
            QTimer.singleShot(400, lambda: self._warm_pages(i))
            return
        order = ["settings", "champions", "history", "toolbox", "match", "social"]
        if i >= len(order):
            return
        key = order[i]
        if key not in self._built:
            try:
                self._ensure_page(key)
            except Exception:  # noqa: BLE001
                pass
        # 低配机把空闲预热间隔拉长，避免后台建页和前台滚动抢主线程。
        gap = 420 if self.s.perf_tier == "low" else 220
        QTimer.singleShot(gap, lambda: self._warm_pages(i + 1))

    def apply_privacy(self) -> None:
        """主播模式：Windows 内容保护，截图/录屏时主窗口显示为黑。"""
        if not getattr(self.s, "content_protection", False):
            return
        try:
            import ctypes

            ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()), 0x11)
        except Exception:  # noqa: BLE001
            pass

    def refresh_theme(self) -> None:
        from .theme import apply_theme

        apply_theme(self.app, T())
        if hasattr(self, "backdrop"):
            self.backdrop.refresh()
        self.update()
        for page in self.pages.values():
            page.update()

    def _apply_close(self, action: str) -> None:
        if action == "exit":
            self._quit()
        else:
            self.hide()
            try:
                self.tray.showMessage(paths.APP_CN, "已最小化到托盘，浮层仍在工作。",
                                      QSystemTrayIcon.MessageIcon.Information, 2000)
            except Exception:  # noqa: BLE001
                pass

    def _quit_now(self) -> None:
        """真正退出：不依赖再次触发 closeEvent（重入会被 Qt 忽略，导致关不掉）。"""
        self.s.window_geometry = bytes(self.saveGeometry().toHex()).decode()
        self.s.save()
        try:
            self.session.stop()
        except Exception:  # noqa: BLE001
            pass
        if getattr(self, "hud", None):
            self.hud.close_all()
        QApplication.quit()

    def closeEvent(self, e):  # noqa: ANN001
        if getattr(self, "_really_close", False):
            e.accept()
            self._quit_now()
            return
        mode = getattr(self.s, "close_action", "ask")
        if mode == "tray" and self.tray.isVisible():
            e.ignore()
            self._apply_close("tray")
            return
        if mode == "exit":
            e.accept()
            self._quit_now()
            return
        e.ignore()
        from .dialogs.exit import ExitDialog

        dlg = ExitDialog(self)
        if dlg.exec() != ExitDialog.DialogCode.Accepted or not dlg.action:
            return
        if dlg.remember:
            self.s.close_action = dlg.action
            self.s.save()
        self._apply_close(dlg.action)


def _tray_icon() -> QIcon:
    icon_file = paths.data_dir() / "app_icon.png"
    if icon_file.exists():
        pm = QPixmap(str(icon_file))
        if not pm.isNull():
            return QIcon(pm)
    t = T()
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(t.bg1))
    p.setPen(QPen(QColor(t.accent), 3))
    p.drawRoundedRect(QRectF(2, 2, 60, 60), 16, 16)
    glyphs.draw(p, "hex", QRectF(14, 14, 36, 36), t.accent, 3.2)
    p.end()
    return QIcon(pm)
