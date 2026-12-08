"""大区互通查询：选一个大区，看它能和哪些区加好友、组队。只做查询，不改任何设置。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...services import regions
from ..widgets import Chip, HLine, Label, Panel, T


class RegionDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, server: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle("大区互通查询")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(460)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Panel(padding=18, radius=14, spacing=10)
        outer.addWidget(card)

        head = QHBoxLayout()
        head.addWidget(Label("大区互通查询", 14, 600, T().text))
        head.addStretch(1)
        close = QPushButton("关闭")
        close.setObjectName("Ghost")
        close.setFixedHeight(26)
        close.clicked.connect(self.reject)
        head.addWidget(close)
        card.box.addLayout(head)
        card.box.addWidget(Label("2024 年起国服把 26 个大区并为 5 个联盟大区，同联盟内可跨区加好友、组队玩所有模式。", 9, 400, T().text3))
        card.box.addWidget(HLine(dotted=True))

        self.combo = QComboBox()
        for league, servers in regions.LEAGUES.items():
            self.combo.addItem(f"{league}（{len(servers)} 个区）", league)
            item = self.combo.model().item(self.combo.count() - 1)
            if item is not None:
                item.setEnabled(False)
            for srv in servers:
                self.combo.addItem(f"    {srv}", srv)
        for srv in regions.INDEPENDENT:
            self.combo.addItem(f"独立大区 · {srv}", srv)

        idx = self.combo.findData(server) if server else -1
        if idx < 0:
            idx = 1 if self.combo.count() > 1 else 0
        self.combo.setCurrentIndex(idx)
        self.combo.currentIndexChanged.connect(self._update)
        card.box.addWidget(self.combo)

        self.result = Label("", 11, 500, T().accent)
        self.result.setWordWrap(True)
        card.box.addWidget(self.result)
        self.detail = Label("", 9, 400, T().text3)
        self.detail.setWordWrap(True)
        card.box.addWidget(self.detail)

        foot = QHBoxLayout()
        foot.addStretch(1)
        self.chip = Chip("同联盟互通", T().accent, T().accent_soft, size=9)
        foot.addWidget(self.chip)
        card.box.addLayout(foot)

        self._update()

    def _update(self) -> None:
        srv = self.combo.currentData() or ""
        if srv in regions.LEAGUES:
            return
        self.result.setText(regions.summary(srv))
        league = regions.league_of(srv)
        if league:
            members = regions.LEAGUES[league]
            self.detail.setText("同联盟区服：" + "、".join(members))
            self.chip.set_style(f"{league}", T().accent, T().accent_soft)
        else:
            self.detail.setText("艾欧尼亚、黑色玫瑰、峡谷之巅为独立大区，暂不参与跨区匹配。")
            self.chip.set_style("独立大区", T().text3, T().bg3)
