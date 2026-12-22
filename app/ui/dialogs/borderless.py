"""启动强提醒：请把游戏画面设为无边框模式，否则悬浮窗无法正常在游戏外侧显示。"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...core.config import Settings
from ..widgets import Chip, HLine, Label, T


class BorderlessReminderDialog(QDialog):
    def __init__(self, settings: Settings, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("HexVect · 无边框模式提醒")
        self.setModal(True)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setFixedWidth(560)
        self.setStyleSheet(
            "QDialog { background: #14161B; border: 2px solid #E7B04A; border-radius: 14px; }"
            "QPushButton { background: #262A33; color: #E8EDF5; border: 1px solid #3A4150;"
            " border-radius: 8px; padding: 8px 16px; font-size: 13px; }"
            "QPushButton:hover { background: #303642; }"
            "QPushButton#Primary { background: #E7B04A; color: #16110A; font-weight: 700; border: none; }"
            "QPushButton#Primary:hover { background: #F2C264; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(10)
        badge = QWidget()
        badge.setObjectName("WarnBadge")
        badge.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        badge.setFixedSize(36, 36)
        badge.setStyleSheet("QWidget#WarnBadge { background: #E7B04A; border-radius: 18px; }")
        badge_lay = QVBoxLayout(badge)
        badge_lay.setContentsMargins(0, 0, 0, 0)
        icon = Label("!", 22, 800, "#16110A")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge_lay.addWidget(icon)
        top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(4)
        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        badge_row.addWidget(Chip("重要提醒", "#1A1206", "#F0B44C", size=9))
        badge_row.addWidget(Chip("每次启动提醒", T().text3, T().bg3, size=8))
        badge_row.addStretch(1)
        col.addLayout(badge_row)
        title = Label("请把游戏画面设置为「无边框模式」", 16, 700, "#FFD27A")
        col.addWidget(title)
        top.addLayout(col, 1)
        root.addLayout(top)
        root.addWidget(HLine())

        why = Label(
            "独占全屏下，助手悬浮窗无法正常显示，或者会被折叠成屏幕左边缘的小标签，"
            "无法常驻在游戏窗口左侧。",
            10, 500, T().text,
        )
        why.setWordWrap(True)
        root.addWidget(why)

        steps = [
            "1. 进入游戏后按 Esc → 视频 → 将「窗口模式」改为「无边框」；",
            "2. 分辨率建议与显示器一致；",
            "3. 改为无边框并重启一局后，选人/对局悬浮窗会自动贴在游戏窗口外侧。",
        ]
        for text in steps:
            lb = Label(text, 10, 400, T().text2)
            lb.setWordWrap(True)
            root.addWidget(lb)

        tip = Label(
            "点「不再重复提醒」后不再弹出；之后可在 设置 → 浮层 → 启动提醒无边框模式 重新开启。",
            9, 400, T().text3,
        )
        tip.setWordWrap(True)
        root.addWidget(tip)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        never = QPushButton("不再重复提醒")
        never.setCursor(Qt.CursorShape.PointingHandCursor)
        never.clicked.connect(self._never)
        buttons.addWidget(never)
        ok = QPushButton("我知道了")
        ok.setObjectName("Primary")
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.clicked.connect(self.accept)
        buttons.addWidget(ok)
        root.addLayout(buttons)

        self.adjustSize()
        try:
            from PySide6.QtWidgets import QApplication

            scr = QApplication.primaryScreen()
            if scr is not None:
                geo = scr.availableGeometry()
                self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
        except Exception:  # noqa: BLE001
            pass

    def _never(self) -> None:
        self.s.overlay.borderless_reminder = False
        try:
            self.s.save()
        except Exception:  # noqa: BLE001
            pass
        self.accept()
