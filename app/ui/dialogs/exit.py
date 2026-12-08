"""关闭主窗口时的询问框：最小化到托盘 / 直接退出，可记住选择。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..widgets import HLine, Label, Panel, T


class ExitDialog(QDialog):
    """返回值：self.action in {"tray", "exit"}；取消则 reject。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(400)
        self.action = ""
        self.remember = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Panel(padding=18, radius=14, spacing=10)
        outer.addWidget(card)

        card.box.addWidget(Label("要关闭 HexVect 吗？", 14, 600, T().text))
        hint = Label("最小化后浮层与自动化继续工作；退出会结束识别与浮层。", 9, 400, T().text3)
        hint.setWordWrap(True)
        card.box.addWidget(hint)
        card.box.addWidget(HLine(dotted=True))

        self.check = QCheckBox("记住我的选择，下次不再询问")
        self.check.setChecked(False)
        card.box.addWidget(self.check)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        cancel = QPushButton("取消")
        cancel.setFixedHeight(30)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        tray = QPushButton("最小化到托盘")
        tray.setFixedHeight(30)
        tray.clicked.connect(lambda: self._done("tray"))
        row.addWidget(tray)
        quit_btn = QPushButton("退出程序")
        quit_btn.setObjectName("Primary")
        quit_btn.setFixedHeight(30)
        quit_btn.clicked.connect(lambda: self._done("exit"))
        row.addWidget(quit_btn)
        card.box.addLayout(row)

        card.box.addWidget(Label("之后可以在「设置 → 关闭主窗口时」修改。", 9, 400, T().text3))

    def _done(self, action: str) -> None:
        self.action = action
        self.remember = self.check.isChecked()
        self.accept()
