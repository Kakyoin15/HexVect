"""主页/设置共用的版本更新公告卡与详情弹窗。"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..core import paths
from .widgets import Chip, HLine, Label, Panel, T


def load_patch_notes() -> Dict[str, Any]:
    try:
        return json.loads((paths.data_dir() / "patch_notes.json").read_text(encoding="utf-8"))
    except Exception:
        return {"version": "26.24", "date": "", "title": "海克斯大乱斗 26.24",
                "summary": "数据已更新到 26.24。", "items": [], "brief": []}


class PatchNotesDialog(QDialog):
    def __init__(self, data: Optional[Dict[str, Any]] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        data = data or load_patch_notes()
        self.setWindowTitle(f"更新公告 · {data.get('version', '')}")
        self.setModal(True)
        self.resize(620, 640)
        self.setStyleSheet(f"QDialog {{ background: {T().bg0}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(Label(data.get("title", "更新公告"), 18, 700, T().text))
        head.addStretch(1)
        head.addWidget(Chip(f"v{data.get('version', '-')}", T().accent, T().accent_soft, size=9))
        lay.addLayout(head)
        lay.addWidget(Label(f"{data.get('date', '')} · 海克斯大乱斗", 9, 400, T().text3))
        summary = Label(data.get("summary", ""), 10, 400, T().text2)
        summary.setWordWrap(True)
        lay.addWidget(summary)
        lay.addWidget(HLine())
        box = QVBoxLayout()
        box.setSpacing(7)
        for it in data.get("items", []):
            lb = Label("· " + it, 10, 400, T().text2)
            lb.setWordWrap(True)
            box.addWidget(lb)
        lay.addLayout(box)
        lay.addStretch(1)
        note = Label(f"按官方 {data.get('version', '')} 公告整理为简版；具体数值以游戏内为准。", 8, 400, T().text3)
        lay.addWidget(note)
        row = QHBoxLayout()
        row.addStretch(1)
        close = QPushButton("知道了")
        close.setObjectName("Primary")
        close.setFixedHeight(34)
        close.clicked.connect(self.accept)
        row.addWidget(close)
        lay.addLayout(row)


class PatchNotesCard(Panel):
    """侧边栏底部的更新公告小卡，点击看完整简版。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=10, radius=10, direction="v", hoverable=True)
        data = load_patch_notes()
        self.data = data
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("查看本版本海克斯大乱斗改动")
        self.clicked.connect(lambda: PatchNotesDialog(data, self.window()).exec())
        head = QHBoxLayout()
        head.setSpacing(5)
        head.addWidget(Label("更新公告", 10, 600, T().text2))
        head.addStretch(1)
        head.addWidget(Chip(f"v{data.get('version', '-')}", T().accent, T().accent_soft, size=8))
        self.box.addLayout(head)
        brief = data.get("brief") or [x.split("：")[0] for x in data.get("items", [])[:3]]
        for it in brief[:2]:
            lb = Label("· " + it, 8, 400, T().text3)
            lb.setWordWrap(True)
            self.box.addWidget(lb)
