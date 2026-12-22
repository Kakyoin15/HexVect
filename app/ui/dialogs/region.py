"""大区互通查询：选一个大区，看它能和哪些区加好友、组队。只做查询，不改任何设置。"""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import QComboBox, QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...services import regions
from ..widgets import HLine, Label, Panel, T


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
                item = self.combo.model().item(self.combo.count() - 1)
                if item is not None:
                    item.setForeground(QBrush(QColor(regions.server_color(srv))))
        for srv in regions.INDEPENDENT:
            self.combo.addItem(f"独立大区 · {srv}", srv)
            item = self.combo.model().item(self.combo.count() - 1)
            if item is not None:
                item.setForeground(QBrush(QColor(regions.server_color(srv))))

        idx = self.combo.findData(server) if server else -1
        if idx < 0:
            idx = 1 if self.combo.count() > 1 else 0
        self.combo.setCurrentIndex(idx)
        self.combo.currentIndexChanged.connect(self._update)
        card.box.addWidget(self.combo)

        self.result = Label("", 11, 500, T().text)
        self.result.setTextFormat(Qt.TextFormat.RichText)
        self.result.setWordWrap(True)
        card.box.addWidget(self.result)
        self.detail = Label("", 9, 400, T().text3)
        self.detail.setTextFormat(Qt.TextFormat.RichText)
        self.detail.setWordWrap(True)
        card.box.addWidget(self.detail)

        self._update()

    def _update(self) -> None:
        srv = self.combo.currentData() or ""
        if srv in regions.LEAGUES:
            return
        s = str(srv or "").strip()
        color = regions.server_color(s) if s else T().text
        me = f'<span style="color:{color}; font-weight:700">{escape(s or "未设置")}</span>'
        league = regions.league_of(s)
        if league:
            sib = regions.siblings(s)
            sib_html = "、".join(
                f'<span style="color:{regions.server_color(x)}; font-weight:600">{escape(x)}</span>'
                for x in sib
            )
            self.result.setText(
                me
                + f'<span style="color:{T().text2}"> · {escape(league)}，可与 </span>'
                + sib_html
                + f'<span style="color:{T().text2}"> 互通</span>'
            )
            members = regions.LEAGUES[league]
            members_html = "、".join(
                f'<span style="color:{regions.server_color(x)}; font-weight:600">{escape(x)}</span>'
                for x in members
            )
            self.detail.setText(f'<span style="color:{T().text3}">同联盟区服：</span>' + members_html)
        else:
            self.result.setText(me + f'<span style="color:{T().text2}"> · 独立大区，只能与本区玩家组队</span>')
            ind_html = "、".join(
                f'<span style="color:{regions.server_color(x)}; font-weight:600">{escape(x)}</span>'
                for x in regions.INDEPENDENT
            )
            self.detail.setText(ind_html + f'<span style="color:{T().text3}"> 为独立大区，暂不参与跨区匹配。</span>')
