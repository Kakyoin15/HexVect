"""首次启动的合规确认。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from ...core import paths
from ...core.theme import apply_theme, build_theme, system_is_dark
from .. import glyphs
from ..widgets import Chip, HLine, Label as L, Panel, T


class _Mark(QWidget):
    def __init__(self, size: int = 30, parent=None) -> None:
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)

    def paintEvent(self, e):  # noqa: ANN001
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter

        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 0, self._size, self._size)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.accent))
        p.setOpacity(0.16)
        p.drawRoundedRect(r, 9, 9)
        p.setOpacity(1.0)
        glyphs.draw(p, "hex", r.adjusted(4, 4, -4, -4), t.accent, 1.6)
        p.end()


class DisclaimerDialog(QDialog):
    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("使用说明与合规边界")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(600, 470)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        card = Panel(padding=22, radius=16, spacing=12)
        root.addWidget(card)

        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(_Mark(30))
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(L(f"{paths.APP_CN}", 16, 700))
        col.addWidget(L(f"v{paths.VERSION} · 仅本机运行 · 不联网上传任何对局数据", 9, 400, T().text3))
        head.addLayout(col)
        head.addStretch(1)
        head.addWidget(Chip("合规模式", T().accent, T().accent_soft, size=9))
        card.box.addLayout(head)
        card.box.addWidget(HLine())

        items = [
            ("只调用官方接口", "通过客户端自带的本地 REST 接口（lockfile 端口与口令）读取阶段、选人、结算信息。"),
            ("只识别本地屏幕", "对屏幕指定区域做简体中文文字识别，用于海克斯三选一与商店判断。"),
            ("不注入、不读内存、不抓包", "不修改任何客户端文件，不读写游戏进程内存，不解析网络封包。"),
            ("自动化默认关闭", "自动接受、点赞、再来一局等需手动开启，存在被判定为第三方自动化的风险。"),
            ("数据仅供参考", "胜率与排名来自公开统计快照，非 Riot 官方数据，版本更新后可能滞后。"),
        ]
        for k, v in items:
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel()
            dot.setFixedSize(6, 6)
            dot.setStyleSheet(f"background: {T().accent}; border-radius: 3px;")
            row.addWidget(dot, 0, Qt.AlignmentFlag.AlignTop)
            txt = QVBoxLayout()
            txt.setSpacing(1)
            txt.addWidget(L(k, 11, 600))
            d = L(v, 10, 400, T().text3)
            d.setWordWrap(True)
            txt.addWidget(d)
            row.addLayout(txt, 1)
            card.box.addLayout(row)

        card.box.addWidget(HLine())
        note = L(
            "本工具与 Riot Games、腾讯游戏无任何关联。请遵守《英雄联盟》用户协议；"
            "因使用本工具产生的一切后果由使用者自行承担。",
            9, 400, T().text3,
        )
        note.setWordWrap(True)
        card.box.addWidget(note)

        self.agree = QCheckBox("我已阅读并理解以上内容，自行承担使用风险")
        self.agree.setChecked(bool(self.s.disclaimer_accepted))
        card.box.addWidget(self.agree)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        exit_btn = QPushButton("退出")
        exit_btn.clicked.connect(lambda: self.reject())
        btns.addWidget(exit_btn)
        ok = QPushButton("开始使用")
        ok.setObjectName("Primary")
        ok.clicked.connect(self._accept)
        btns.addWidget(ok)
        card.box.addLayout(btns)
        card.box.addStretch(1)

    def _accept(self) -> None:
        if not self.agree.isChecked():
            from ..widgets import toast

            toast("请先勾选确认")
            return
        self.s.disclaimer_accepted = True
        self.s.save()
        self.accept()
