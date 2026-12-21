"""海克斯三选一浮层：与游戏内三张卡对齐，给出优先级、胜率、选取率、档位与组合。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import RARITY_CN, RARITY_COLORS, wr_color
from ...services.recommender import CandidateEval
from ...services.session import GameSession
from ..widgets import AugIcon, Chip, Label, T, fmt_num, fmt_pct
from .base import OverlayWindow

ORD = ["①", "②", "③", "④"]


class AugmentCard(QWidget):
    def __init__(self, icons=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._icons = icons
        self.eval: Optional[CandidateEval] = None
        self.index = 0
        self.primary = False
        self.reroll = False
        self.setMinimumHeight(136)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 11, 14, 11)
        lay.setSpacing(5)

        top = QHBoxLayout()
        top.setSpacing(6)
        self.rank = Label("①", 12, 700, T().accent)
        top.addWidget(self.rank)
        self.tier = Chip("S", "#E7B04A", "rgba(231,176,74,0.14)", size=10)
        top.addWidget(self.tier)
        self.rarity = Chip("棱彩", "#C084FC", "rgba(192,132,252,0.12)", size=10)
        top.addWidget(self.rarity)
        top.addStretch(1)
        self.flag = Chip("推荐首选", "#E7B04A", "rgba(231,176,74,0.18)", size=10)
        top.addWidget(self.flag)
        lay.addLayout(top)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)
        self.icon = AugIcon(34)
        name_row.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self.name = Label("-", 18, 700, T().text)
        self.name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        name_row.addWidget(self.name, 1)
        lay.addLayout(name_row)

        self.metrics = Label("", 10, 500, T().text2, numeric=True)
        lay.addWidget(self.metrics)

        note_row = QHBoxLayout()
        note_row.setSpacing(5)
        self.combo_icon = AugIcon(20)
        self.combo_icon.hide()
        note_row.addWidget(self.combo_icon)
        self.note = Label("", 10, 400, T().text3)
        self.note.setWordWrap(True)
        self.note.setMinimumHeight(32)
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        note_row.addWidget(self.note, 1)
        lay.addLayout(note_row)
        lay.addStretch(1)

    def set_eval(self, ev: CandidateEval, index: int, rank_no: int = 0) -> None:
        self.eval = ev
        self.index = index
        self.primary = "推荐首选" in ev.flags
        self.reroll = "建议重随" in ev.flags
        shown = (rank_no or index + 1) - 1
        self.rank.setText(ORD[shown] if 0 <= shown < len(ORD) else f"{shown+1}")
        self.rank.setStyleSheet("color: #E7B04A;" if self.primary else "")
        rar = ev.augment.get("rarity", "gold")
        self.rarity.set_style(RARITY_CN.get(rar, "黄金"), RARITY_COLORS.get(rar, "#E5B053"), "rgba(255,255,255,0.06)")
        self.tier.set_style(ev.tier or "-", "#E7B04A", "rgba(231,176,74,0.14)")
        self.name.setText(ev.name)
        self.icon.set_augment(ev.augment, self._icons)
        wr = ev.stage_wr
        pick_txt = f"选取 {fmt_pct(ev.pick_rate, 1)}" if ev.pick_rate is not None else "选取 —"
        parts = [f"胜率 {fmt_pct(wr, 2)}", pick_txt]
        self.metrics.setText("  ·  ".join(parts))
        if ev.combo:
            other = [i for i in (ev.combo.get("a") or []) if i != ev.augment["id"]]
            from ...services.dataset import get_dataset

            ds = get_dataset()
            combo_aug = ds.aug(other[0]) if other else None
            nm = (combo_aug or {}).get("name", "")
            pr = ev.combo.get("pr")
            extra = f" · 选取 {fmt_pct(pr, 1)}" if pr is not None else ""
            self.note.setText(f"联动 {nm} · 组合 {fmt_pct(ev.combo.get('wr'), 1)}{extra}")
            if combo_aug:
                self.combo_icon.set_augment(combo_aug, self._icons)
                self.combo_icon.show()
            else:
                self.combo_icon.hide()
        elif ev.augment:
            # 没有已选组合时，列出该海克斯在数据里最常出现的联动项
            from ...services.dataset import get_dataset

            ds = get_dataset()
            names = []
            for pr in ds.pairs_of(int(ev.augment.get("id") or 0)):
                for aid in (pr.get("a") or []):
                    if int(aid) != int(ev.augment.get("id") or 0):
                        a = ds.aug(aid)
                        if a and a.get("name") not in names:
                            names.append(a.get("name"))
                if len(names) >= 2:
                    break
            self.note.setText("联动：" + " / ".join(names[:2]) if names else "")
            self.combo_icon.hide()
        elif ev.reasons:
            self.note.setText(ev.reasons[0])
            self.combo_icon.hide()
        else:
            self.note.setText("")
            self.combo_icon.hide()
        self.flag.setVisible(self.primary)
        if self.reroll:
            self.flag.set_style("建议重随", "#E0913C", "rgba(224,145,60,0.16)")
            self.flag.setVisible(True)
        elif not self.primary:
            self.flag.setVisible(False)
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0.5, 0.5, self.width() - 1, self.height() - 1)
        bg = QColor(255, 255, 255, 11) if t.is_dark else QColor(16, 24, 40, 8)
        border = QColor(255, 255, 255, 34) if t.is_dark else QColor(16, 24, 40, 26)
        if self.primary:
            bg = QColor("#E7B04A")
            bg.setAlpha(26)
            border = QColor("#E7B04A")
        elif self.reroll:
            border = QColor(224, 145, 60, 130)
        p.setBrush(bg)
        p.setPen(QPen(border, 2.4 if self.primary else 1.2))
        p.drawRoundedRect(r, 12, 12)
        if self.primary:
            accent = QColor(t.accent)
            p.setBrush(accent)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 12, 2.5, max(12, self.height() - 24)), 1.2, 1.2)
        p.end()

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton and self.eval is not None:
            self.parent_overlay_pick(self.eval.augment["id"]) if hasattr(self, "parent_overlay_pick") else None


class AugmentOverlay(OverlayWindow):
    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "augments")
        # 海克斯候选偶发漏读时，隐藏后再出现不要重新做淡入；淡入本身就是一次“闪”。
        self.animate_show = False
        self.setWindowTitle("hda-augments")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 15)
        lay.setSpacing(9)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.title = Label("海克斯推荐", 12, 700, T().text)
        head.addWidget(self.title)
        self.sub = Label("", 9, 400, T().text3)
        head.addWidget(self.sub)
        head.addStretch(1)
        self.latency = Label("", 8, 400, T().text3, numeric=True)
        self.latency.hide()
        head.addWidget(self.latency)
        lay.addLayout(head)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.row = row
        self.cards: List[AugmentCard] = []
        from ..icons import get_icons

        icons = get_icons(settings.perf()["icon_download"])
        for i in range(4):
            c = AugmentCard(icons)
            c.parent_overlay_pick = self._record  # type: ignore[attr-defined]
            row.addWidget(c, 1)
            self.cards.append(c)
        lay.addLayout(row, 1)

        self.pending = QWidget()
        pl = QHBoxLayout(self.pending)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(6)
        self.pending_label = Label("上一张选了哪张？", 10, 500, T().text2)
        pl.addWidget(self.pending_label)
        self.pending_btns: List[Chip] = []
        for i in range(4):
            b = Chip("—", T().text, T().bg3, size=9)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.mouseReleaseEvent = lambda e, idx=i: self._record_pending(idx)  # type: ignore[assignment]
            pl.addWidget(b)
            self.pending_btns.append(b)
        skip = Chip("跳过", T().text3, T().bg3, size=9)
        skip.setCursor(Qt.CursorShape.PointingHandCursor)
        skip.mouseReleaseEvent = lambda e: self._skip_pending()  # type: ignore[assignment]
        pl.addWidget(skip)
        pl.addStretch(1)
        lay.addWidget(self.pending)
        self.pending.hide()

    def on_dock_changed(self, old, new) -> None:  # noqa: ANN001
        # 停靠到窄侧栏时三张卡改成竖排；横排宽度不够会被压得看不清。
        narrow = bool(new and new[2] < 640)
        self.row.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        for c in self.cards:
            c.setMinimumHeight(104 if narrow else 136)
        # 竖排时卡片贴 top，不把 800 高的侧栏均分成三个巨型空卡
        if self.layout() is not None:
            self.layout().setStretch(1, 0 if narrow else 1)
        self._state_sig = None

    # ---------------------------------------------------------- 数据
    def set_state(self, st: Dict[str, Any], evals: List[CandidateEval], champion: Optional[Dict[str, Any]],
                  ranks: Optional[Dict[int, int]] = None) -> None:
        picked = st.get("picked") or []
        pending = st.get("pending_pick") or []
        sig = (
            tuple(e.augment["id"] for e in evals),
            tuple(picked),
            tuple(pending),
            bool(st.get("transformed")),
            int((champion or {}).get("id") or 0),
            tuple(sorted((ranks or {}).items())),
        )
        # 状态刷新但内容没变时不要重设每张卡的图标/文字，避免半透明窗口反复重绘。
        if sig == getattr(self, "_state_sig", None):
            return
        self._state_sig = sig
        self.title.setText("海克斯选择")
        bits = []
        candidate_count = len(st.get("candidates") or [])
        if candidate_count >= 4:
            bits.append("4 选 1")
        elif 1 <= candidate_count <= 2:
            # 少于三张时不猜缺失的是哪一个，只如实提示卡位未识别。
            bits.append(f"还有 {3 - candidate_count} 张未识别")
        if st.get("transformed"):
            bits.append("池子已改写")
        self.sub.setText(" · ".join(bits))
        self.latency.setText("")

        self.pending.hide()
        # 不要在每次状态刷新时重复改 Win32 扩展样式；那会让半透明窗口反复重绘。
        for i, card in enumerate(self.cards):
            if i < len(evals):
                card.set_eval(evals[i], i, (ranks or {}).get(evals[i].augment["id"], i + 1))
                card.show()
            else:
                card.hide()

        self.fit_content(0.42, min_h=150)
        self.reposition()

    def show_overlay(self) -> None:
        self.set_click_through(self.s.overlay.click_through)
        super().show_overlay()

    def anchor_to_region(self) -> None:
        reg = self.session.region("augments")
        # 固定在游戏内三张卡下方（恢复正常游戏内定位，不再停靠到客户端右侧）
        self.anchor(reg.x + 0.01, 0.80, max(0.3, reg.w - 0.02), 0.0)

    def _record(self, aid: int) -> None:
        self.session.record_pick(aid)

    def _record_pending(self, idx: int) -> None:
        pending = self.session.st.pending_pick
        if 0 <= idx < len(pending):
            self.session.record_pick(pending[idx])
        else:
            self.session.dismiss_pending()

    def _skip_pending(self) -> None:
        self.session.dismiss_pending()
