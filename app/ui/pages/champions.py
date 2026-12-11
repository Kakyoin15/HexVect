"""英雄数据页：英雄榜（S/A/B/C/D + 专属平衡 + 海克斯契合）与海克斯榜（全英雄胜率排行）。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QModelIndex, QPoint, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap, QStandardItem, QStandardItemModel,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QScrollArea,
    QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QToolTip, QVBoxLayout, QWidget,
)

from ...core.config import Settings
from ...core.theme import RARITY_CN, RARITY_COLORS, TIER_COLORS, wr_color
from ...services.dataset import get_dataset
from ...services.recommender import PickState, Recommender
from ...services.session import GameSession
from ..easter import search_text
from ..icons import get_icons
from ..widgets import (
    AugIcon, Avatar, Chip, EmptyState, FlowLayout, HLine, Label, MiniBars, PageHeader, Panel,
    RateBar, ResponsiveRow, Segmented, T, TierBadge, clear_layout, fmt_num, fmt_pct,
)

TIER_ORDER = ["S", "A", "B", "C", "D"]


def _tier_label(tier: Any) -> str:
    """S+ 在界面上统一显示为 S；内部评级仍保留 S+ 用于排序。"""
    return "S" if str(tier or "").upper() in ("S+", "S") else str(tier or "")
_ALIASES: Optional[Dict[str, List[str]]] = None


def _aliases() -> Dict[str, List[str]]:
    global _ALIASES
    if _ALIASES is None:
        try:
            from ...core import paths
            _ALIASES = json.loads((paths.data_dir() / "champion_aliases.json").read_text(encoding="utf-8"))
        except Exception:
            _ALIASES = {}
    return _ALIASES
ROLE_CN = {"Fighter": "战士", "Tank": "坦克", "Mage": "法师", "Marksman": "射手", "Assassin": "刺客", "Support": "辅助"}


_BALANCE_CACHE: Optional[Dict[str, Any]] = None


def _load_balance_changes() -> Dict[str, Any]:
    global _BALANCE_CACHE
    if _BALANCE_CACHE is None:
        try:
            from ...core import paths
            _BALANCE_CACHE = json.loads((paths.data_dir() / "balance_changes.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _BALANCE_CACHE = {}
    return _BALANCE_CACHE


class BalanceBadge(QLabel):
    """版本平衡图标：鼠标移上去立即显示，不等 Qt 默认 tooltip 延迟。"""

    def __init__(self, icon: str, tip: str, color: str) -> None:
        super().__init__(icon)
        self._tip = tip
        self.setFixedSize(17, 17)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.setStyleSheet(f"color: {color}; font-size: 10px; font-weight: 700;"
                           f" background: rgba(255,255,255,0.06); border-radius: 4px;")
        self.setToolTip(tip)

    def enterEvent(self, e):  # noqa: ANN001
        QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self._tip, self)

    def leaveEvent(self, e):  # noqa: ANN001
        QToolTip.hideText()


def _balance_badge(cid: Any, kind: str = "champions") -> Optional[QLabel]:
    """版本平衡调整图标：▲加强 / ▼削弱 / ◆混合；悬停显示具体数值。"""
    changes = _load_balance_changes()
    entry = (changes.get(kind) or {}).get(str(cid))
    if entry:
        side = entry.get("side")
        icon = "▲" if side == "buff" else ("▼" if side == "nerf" else "◆")
        color = "#3E9C8F" if icon == "▲" else ("#BE5545" if icon == "▼" else "#C08A2E")
        return BalanceBadge(icon, f"{changes.get('version', '当前版本')} 平衡调整\n{entry.get('summary', '')}", color)
    try:
        entries, meta = get_dataset().balance_of(cid)
    except Exception:  # noqa: BLE001
        return None
    if not entries:
        return None
    plus = [e for e in entries if isinstance(e.get("value"), (int, float)) and e["value"] > 0]
    minus = [e for e in entries if isinstance(e.get("value"), (int, float)) and e["value"] < 0]
    icon = "▲" if plus and not minus else ("▼" if minus and not plus else "◆")
    color = "#3E9C8F" if icon == "▲" else ("#BE5545" if icon == "▼" else "#C08A2E")
    version = str(meta.get("patch") or meta.get("updated") or "当前版本")
    lines = [f"{version} 平衡调整"]
    for e in entries:
        val = e.get("value")
        if isinstance(val, (int, float)):
            lines.append(f"{e.get('stat', '调整')} {val:+g}%")
        else:
            lines.append(str(e))
    return BalanceBadge(icon, "\n".join(lines), color)


class ChampionCard(Panel):
    hovered = Signal(dict)

    def __init__(self, champ: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=10, radius=12, hoverable=True, spacing=0)
        self.champ = champ
        self._selected = False
        self.set_size(186, 96)
        self.box.setContentsMargins(10, 9, 10, 8)
        self.box.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.av = Avatar(42, 11)
        # 英雄头像随数据包离线分发，直接同步读取，避免搜索结果先显示首字占位
        self.av.set(get_icons().champion(champ["id"], 68), champ["name"], _tier_label(champ.get("tier") or ""))
        top.addWidget(self.av)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(Label(champ["name"], 13, 600, T().text))
        col.addWidget(Label(f"#{champ.get('rank') or '-'}", 9, 500, T().text3, numeric=True))
        top.addLayout(col)
        top.addStretch(1)
        badge = _balance_badge(champ.get("id") or 0)
        if badge is not None:
            top.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
        top.addWidget(TierBadge(_tier_label(champ.get("tier") or "-"), 22), 0, Qt.AlignmentFlag.AlignTop)
        self.box.addLayout(top)
        bottom = QVBoxLayout()
        bottom.setSpacing(0)
        bottom.addWidget(Label(f"胜率 {fmt_pct(champ.get('wr'), 2)}", 9, 600, wr_color(champ.get("wr")), numeric=True))
        bottom.addWidget(Label(f"选取率 {fmt_pct(champ.get('pr'), 1)}", 8, 400, T().text3, numeric=True))
        self.box.addLayout(bottom)

    def set_size(self, w: int, h: int) -> None:
        self.setFixedSize(w, h)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        super().paintEvent(e)
        if self._selected:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(QPen(QColor(T().accent), 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.7, 0.7, self.width() - 1.4, self.height() - 1.4), 12, 12)
            p.end()


class AugmentListRow(QWidget):
    clicked = Signal()

    def __init__(self, aug: Dict[str, Any], rank: int = 0, icons=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.aug = aug
        self.hover = False
        self.selected = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(44)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 10, 4)
        lay.setSpacing(8)
        idx = Label(f"#{rank}", 9, 600, T().text3, numeric=True)
        idx.setFixedWidth(28)
        lay.addWidget(idx)
        icon = AugIcon(30)
        icon.set_augment(aug, icons)
        lay.addWidget(icon)
        lay.addWidget(Label(aug["name"], 12, 600, T().text), 1)
        ab = _balance_badge(aug.get("id") or 0, "augments")
        if ab is not None:
            lay.addWidget(ab)
        lay.addWidget(TierBadge(aug.get("tier", "B"), 18))
        v = Label(fmt_pct(aug.get("wr"), 2), 11, 600, wr_color(aug.get("wr")), numeric=True)
        v.setFixedWidth(46)
        v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(v)

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()

    def enterEvent(self, e):  # noqa: ANN001
        self.hover = True
        self.update()
        self.hovered.emit(self.champ)

    def leaveEvent(self, e):  # noqa: ANN001
        self.hover = False
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.selected:
            p.setBrush(QColor(T().accent))
            p.setOpacity(0.10)
            p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 9, 9)
            p.setOpacity(1.0)
        elif self.hover:
            p.setBrush(QColor(T().hover))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 9, 9)
        p.end()


class ChampionDelegate(QStyledItemDelegate):
    """英雄墙自绘：只画当前可见的卡片，不再为 173 个英雄各建一套 QWidget。

    这是低配机流畅的关键：旧实现 173 张 Panel+Avatar+Label，创建/布局/滚动
    都在主线程重算；QListView 只对可见项调用 paint。
    """

    def __init__(self, icons, view: QListView) -> None:
        super().__init__(view)
        self.icons = icons
        self.view = view
        self.card_w = 186
        self.card_h = 96
        self._cache: Dict[tuple, QPixmap] = {}
        self._theme_sig = None

    def sizeHint(self, option, index):  # noqa: ANN001, N802
        return QSize(self.card_w, self.card_h)

    def clear_cache(self) -> None:
        self._cache.clear()

    def paint(self, p: QPainter, option, index):  # noqa: ANN001, N802
        champ = index.data(Qt.ItemDataRole.UserRole) or {}
        if not champ:
            return
        t = T()
        sig = (t.text, t.text3, t.bg2, t.line, t.accent, t.hover)
        if sig != self._theme_sig:
            self._cache.clear()
            self._theme_sig = sig
        cid = int(champ.get("id") or 0)
        w = max(1, int(option.rect.width()))
        h = max(1, int(option.rect.height()))
        dpr = float(self.view.devicePixelRatioF() or 1.0)
        key = (cid, w, h, dpr)
        card = self._cache.get(key)
        if card is None:
            # 静态内容（头像/名字/档位/胜率）只画一次，滚动时只 blit。
            # 旧 QWidget 卡片每次重绘都要排版 5 段文字，是滚动卡顿的主因。
            card = QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
            card.setDevicePixelRatio(dpr)
            card.fill(Qt.GlobalColor.transparent)
            pc = QPainter(card)
            # QPixmap 已设置 devicePixelRatio，QPainter 的坐标就是逻辑像素；
            # 再 scale(dpr) 会把内容放大 dpr 倍并裁掉右侧/底部。
            pc.setRenderHint(QPainter.RenderHint.Antialiasing)
            pc.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self._paint_content(pc, champ, QRectF(0, 0, w, h), t)
            pc.end()
            self._cache[key] = card

        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.setBrush(QColor(t.hover if hover else t.bg2))
        p.setPen(QPen(QColor(t.line), 1))
        p.drawRoundedRect(r, 12, 12)
        p.drawPixmap(QPointF(r.x(), r.y()), card)
        if selected:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(t.accent), 1.4))
            p.drawRoundedRect(r, 12, 12)

    def _paint_content(self, p: QPainter, champ: Dict[str, Any], r: QRectF, t) -> None:  # noqa: ANN001
        cid = int(champ.get("id") or 0)
        name = str(champ.get("name") or "")
        av = QRectF(r.x() + 10, r.y() + 10, 42, 42)
        pm = self.icons.champion(cid, 68)
        p.save()
        path = QPainterPath()
        path.addRoundedRect(av, 11, 11)
        p.setClipPath(path)
        if pm is not None and not pm.isNull():
            p.drawPixmap(av.toRect(), pm)
        else:
            p.fillRect(av, QColor(t.bg3))
            p.setFont(t.font(15, 600))
            p.setPen(QColor(t.text3))
            p.drawText(av, Qt.AlignmentFlag.AlignCenter, (name or "?")[:1])
        p.restore()

        tier = _tier_label(champ.get("tier") or "-")
        badge = QRectF(r.right() - 32, r.y() + 9, 22, 22)
        col = QColor(TIER_COLORS.get(tier, t.text3))
        bg = QColor(col)
        bg.setAlpha(38)
        p.setBrush(bg)
        p.setPen(QPen(col, 1))
        p.drawRoundedRect(badge, 6, 6)
        p.setFont(t.font(10, 700))
        p.setPen(col)
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tier)

        name_rect = QRectF(r.x() + 58, r.y() + 8, max(20, r.width() - 96), 22)
        name_font = t.font(13, 600)
        p.setFont(name_font)
        p.setPen(QColor(t.text))
        fm = QFontMetrics(name_font)
        p.drawText(
            name_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            fm.elidedText(name, Qt.TextElideMode.ElideRight, int(name_rect.width())),
        )
        p.setFont(t.font(9, 500))
        p.setPen(QColor(t.text3))
        p.drawText(QRectF(r.x() + 58, r.y() + 30, r.width() - 96, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"#{champ.get('rank') or '-'}")

        # 这里必须用 UI 字体：stats 文本含中文“胜率/选取率”，
        # Bahnschrift(numeric) 没有中文字形，逐帧 fallback 实测单张卡会多 10ms。
        p.setFont(t.font(9, 600))
        p.setPen(QColor(wr_color(champ.get("wr"))))
        p.drawText(QRectF(r.x() + 10, r.bottom() - 30, r.width() - 20, 14),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"胜率 {fmt_pct(champ.get('wr'), 2)}")
        p.setFont(t.font(8, 400))
        p.setPen(QColor(t.text3))
        p.drawText(QRectF(r.x() + 10, r.bottom() - 16, r.width() - 20, 14),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"选取率 {fmt_pct(champ.get('pr'), 1)}")


class AugmentDelegate(QStyledItemDelegate):
    """海克斯榜自绘行：234 行不再各建一套 QWidget，切换页签基本即时。"""

    def __init__(self, icons, ds, view: QListView) -> None:
        super().__init__(view)
        self.icons = icons
        self.ds = ds
        self.balance = _load_balance_changes().get("augments") or {}

    def sizeHint(self, option, index):  # noqa: ANN001, N802
        return QSize(280, 44)

    def paint(self, p: QPainter, option, index):  # noqa: ANN001, N802
        aug = index.data(Qt.ItemDataRole.UserRole) or {}
        if not aug:
            return
        t = T()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        p.setBrush(QColor(t.hover if hover else t.bg2))
        p.setPen(QPen(QColor(t.accent if selected else t.line), 1.2 if selected else 1.0))
        p.drawRoundedRect(r, 9, 9)

        rank = int(self.ds.aug_rank.get(aug.get("id"), 0) or 0)
        p.setFont(t.font(9, 600))
        p.setPen(QColor(t.text3))
        p.drawText(QRectF(r.x() + 8, r.y(), 30, r.height()),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"#{rank}")

        aid = int(aug.get("id") or 0)
        icon = QRectF(r.x() + 38, r.y() + 7, 30, 30)
        pm = self.icons.augment(aid, 30)
        if pm is not None and not pm.isNull():
            p.drawPixmap(icon.toRect(), pm)
        else:
            col = QColor(RARITY_COLORS.get(aug.get("rarity", "gold"), t.text3))
            p.setBrush(col)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(icon, 6, 6)

        tier = str(aug.get("tier", "B"))
        badge = QRectF(r.right() - 88, r.y() + 13, 18, 18)
        col = QColor(TIER_COLORS.get(tier, t.text3))
        bg = QColor(col)
        bg.setAlpha(38)
        p.setBrush(bg)
        p.setPen(QPen(col, 1))
        p.drawRoundedRect(badge, 5, 5)
        p.setFont(t.font(9, 700))
        p.setPen(col)
        p.drawText(badge, Qt.AlignmentFlag.AlignCenter, tier)

        name_rect = QRectF(r.x() + 76, r.y(), max(20, r.width() - 190), r.height())
        p.setFont(t.font(12, 600))
        p.setPen(QColor(t.text))
        fm = QFontMetrics(t.font(12, 600))
        p.drawText(name_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(str(aug.get("name") or ""), Qt.TextElideMode.ElideRight, int(name_rect.width())))

        entry = self.balance.get(str(aid)) or {}
        if entry:
            side = str(entry.get("side") or "")
            icon = "▲" if side == "buff" else ("▼" if side == "nerf" else "◆")
            color = "#3E9C8F" if side == "buff" else ("#BE5545" if side == "nerf" else "#C08A2E")
            p.setFont(t.font(9, 700))
            p.setPen(QColor(color))
            p.drawText(QRectF(r.right() - 112, r.y(), 16, r.height()),
                       Qt.AlignmentFlag.AlignCenter, icon)

        p.setFont(t.font(11, 600))
        p.setPen(QColor(wr_color(aug.get("wr"))))
        p.drawText(QRectF(r.right() - 68, r.y(), 60, r.height()),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                   fmt_pct(aug.get("wr"), 2))


class ChampionsPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.ds = get_dataset()
        self.icons = get_icons(settings.perf()["icon_download"])
        self.champ: Optional[Dict[str, Any]] = None
        self.aug: Optional[Dict[str, Any]] = None
        self.cards: List[ChampionCard] = []
        self.aug_rows: List[AugmentListRow] = []
        self._hero_icons: List[Any] = []
        self.tier_filter = "全部"
        self.rarity_filter = "全部"
        self.sort_key = "胜率"
        self._last_card_size: tuple = (0, 0)
        self._rows: Dict[int, int] = {}
        self._icon_ticks = 0
        self._build()
        if self.ds.champions:
            self._select_champion(self.ds.champions[0])
        # 海克斯榜是懒构建的，等切到那一页再选默认项
        self._icon_timer = QTimer(self)
        self._icon_timer.timeout.connect(self._refresh_icons)
        self._icon_timer.start(900)
        self._hero_cache: Dict[int, Any] = {}
        self._hover_champ: Optional[Dict[str, Any]] = None
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(80)
        self._resize_timer.timeout.connect(self._apply_card_size)
        self._prebuild_timer = QTimer(self)
        self._prebuild_timer.setSingleShot(True)
        self._prebuild_timer.setInterval(220)
        self._prebuild_timer.timeout.connect(self._prebuild_hover)

    # ------------------------------------------------------------ 结构
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = PageHeader("英雄数据", "全英雄排名 · 专属平衡 · 海克斯契合 · 出装思路", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        self.tabs = Segmented(["英雄榜", "海克斯榜"], 0)
        self.tabs.changed.connect(self._switch_tab)
        head.add_action(self.tabs)
        root.addWidget(head)

        self.heroes_view = self._build_heroes()
        # 海克斯榜 234 行，首次点开再建，别拖慢进入页面
        self.augments_view = QWidget()
        root.addWidget(self.heroes_view, 1)
        root.addWidget(self.augments_view, 1)
        self.augments_view.hide()
        self._aug_built = False

    def _switch_tab(self, i: int) -> None:
        if i == 1 and not self._aug_built:
            self._aug_built = True
            built = self._build_augments()
            lay = self.augments_view.layout()
            if lay is None:
                lay = QVBoxLayout(self.augments_view)
                lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(built)
            if self.ds.augments:
                self._select_augment(
                    sorted(self.ds.augments, key=lambda a: self.ds.aug_rank.get(a["id"], 999))[0]
                )
        self.heroes_view.setVisible(i == 0)
        self.augments_view.setVisible(i == 1)

    # ------------------------------------------------------------ 英雄榜
    def _build_heroes(self) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(24, 10, 24, 20)
        lay.setSpacing(14)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索英雄 / 称号 / 外号 / 拼音")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(34)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(170)
        self._search_timer.timeout.connect(self._rebuild_grid)
        self.search.textChanged.connect(self._on_search)
        left.addWidget(self.search)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.tier_chips: Dict[str, Chip] = {}
        counts: Dict[str, int] = {}
        for c in self.ds.champions:
            key = _tier_label(c.get("tier") or "-")
            counts[key] = counts.get(key, 0) + 1
        for t in ["全部"] + TIER_ORDER:
            n = sum(counts.values()) if t == "全部" else counts.get(t, 0)
            c = Chip(f"{t}  {n}", T().text2, T().bg3, size=11)
            c.setFixedHeight(30)
            c.setMinimumWidth(58)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, tt=t: self._set_tier(tt)  # type: ignore[assignment]
            chips.addWidget(c)
            self.tier_chips[t] = c
        chips.addStretch(1)
        for name in ["排名", "胜率", "选取率"]:
            c = Chip(name, T().text3, T().bg3, size=11)
            c.setFixedHeight(30)
            c.setMinimumWidth(58)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, nm=name: self._set_sort(nm)  # type: ignore[assignment]
            chips.addWidget(c)
        left.addLayout(chips)

        self.empty_state = EmptyState("没有匹配的英雄", "换个关键词或切换档位试试")
        self.empty_state.hide()
        left.addWidget(self.empty_state)
        self.card_view = QListView()
        self.card_view.setViewMode(QListView.ViewMode.IconMode)
        self.card_view.setResizeMode(QListView.ResizeMode.Adjust)
        self.card_view.setFlow(QListView.Flow.LeftToRight)
        self.card_view.setWrapping(True)
        self.card_view.setMovement(QListView.Movement.Static)
        self.card_view.setUniformItemSizes(True)
        self.card_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.card_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.card_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.card_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.card_view.setFrameShape(QFrame.Shape.NoFrame)
        self.card_view.setSpacing(10)
        self.card_view.setMouseTracking(True)
        self.card_view.setStyleSheet(
            "QListView { background: transparent; border: none; }"
            "QListView::item { background: transparent; border: none; }"
        )
        self.card_model = QStandardItemModel(self.card_view)
        self.card_view.setModel(self.card_model)
        self.card_delegate = ChampionDelegate(self.icons, self.card_view)
        self.card_view.setItemDelegate(self.card_delegate)
        self.card_view.clicked.connect(self._on_card_clicked)
        left.addWidget(self.card_view, 1)
        left_host = QWidget()
        left_host.setLayout(left)

        # 详情已改为弹窗，右栏不再常驻；不再构建隐藏的旧详情面板
        lay.addWidget(left_host, 1)
        self._rebuild_grid()
        return wrap

    def _rebuild_grid(self) -> None:
        champs = self._filtered()
        self.card_model.clear()
        self._rows = {}
        self.cards = []
        if not champs:
            self.card_view.hide()
            self.empty_state.show()
            return
        self.empty_state.hide()
        self.card_view.show()
        for c in champs:
            item = QStandardItem()
            item.setData(c, Qt.ItemDataRole.UserRole)
            self.card_model.appendRow(item)
            self._rows[int(c.get("id") or 0)] = self.card_model.rowCount() - 1
        self._apply_card_size(force=True)
        self.card_view.scrollToTop()
        self._icon_ticks = 0
        if hasattr(self, "_icon_timer") and not self._icon_timer.isActive():
            self._icon_timer.start(900)
        if self.champ:
            row = self._rows.get(int(self.champ.get("id") or 0))
            if row is not None:
                self.card_view.setCurrentIndex(self.card_model.index(row, 0))

    def _card_size(self):
        vp = getattr(self, "card_view", None)
        avail = (vp.viewport().width() if vp is not None else 900) - 20
        # 一列固定 5 个：按可用宽度均分，宽度限制在 120~190
        w = int((avail - 4 * 10) / 5)
        w = max(120, min(190, w))
        # 旧卡高 96；保持紧凑，低配机一屏能多看到一行。
        return w, max(96, int(w * 0.48) + 8)

    def _apply_card_size(self, force: bool = False) -> None:
        if not hasattr(self, "card_delegate"):
            return
        w, h = self._card_size()
        if not force and (w, h) == getattr(self, "_last_card_size", (0, 0)):
            return
        self._last_card_size = (w, h)
        self.card_delegate.card_w = w
        self.card_delegate.card_h = h
        self.card_delegate.clear_cache()
        self.card_view.setGridSize(QSize(w, h))
        self.card_view.setSpacing(10)
        self.card_view.viewport().update()

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        # 窗口拖动/页面切换会连续触发 resize；合并成 80ms 后一次更新网格。
        if hasattr(self, "_resize_timer"):
            self._resize_timer.start()

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        self._apply_card_size()
        if hasattr(self, "_icon_timer") and not self._icon_timer.isActive():
            self._icon_timer.start(900)

    def _on_card_clicked(self, index: QModelIndex) -> None:
        champ = index.data(Qt.ItemDataRole.UserRole)
        if champ:
            self._open_hero(champ, self.card_view)

    def _filtered(self) -> List[Dict[str, Any]]:
        q = self.search.text().strip().lower() if hasattr(self, "search") else ""
        out = []
        for c in self.ds.champions:
            if self.tier_filter != "全部" and _tier_label(c.get("tier") or "-") != self.tier_filter:
                continue
            nicks = _aliases().get(c.get("name") or "", [])
            hay = " ".join([c.get("name") or "", c.get("title") or "", c.get("alias") or "", *nicks]).lower()
            if q and q not in hay:
                continue
            out.append(c)
        if self.sort_key == "胜率":
            out.sort(key=lambda c: c.get("wr") or 0, reverse=True)
        elif self.sort_key == "选取率":
            out.sort(key=lambda c: c.get("pr") or 0, reverse=True)
        else:
            out.sort(key=lambda c: c.get("rank") or 999)
        return out

    def _on_search(self, text: str) -> None:
        self._search_timer.start()
        line = search_text(text)
        if line:
            from ..widgets import toast

            toast(line, 3000)

    def _set_tier(self, tier: str) -> None:
        self.tier_filter = tier
        for k, chip in self.tier_chips.items():
            active = k == tier
            chip.set_style(chip.text(), T().accent if active else T().text2, T().accent_soft if active else T().bg3)
        self._rebuild_grid()

    def _set_sort(self, key: str) -> None:
        self.sort_key = key
        self._rebuild_grid()

    # ------------------------------------------------------------ 英雄详情
    def _build_hero_detail(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=8)
        p.setMinimumWidth(348)
        p.setMaximumWidth(420)
        p.setMinimumHeight(560)
        p.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        head = QHBoxLayout()
        head.setSpacing(10)
        self.d_avatar = Avatar(52, 12)
        head.addWidget(self.d_avatar)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.d_name = Label("-", 16, 700, T().text)
        self.d_title = Label("", 10, 400, T().text3)
        col.addWidget(self.d_name)
        col.addWidget(self.d_title)
        head.addLayout(col)
        head.addStretch(1)
        self.d_tier = TierBadge("B", 30)
        head.addWidget(self.d_tier)
        p.box.addLayout(head)

        self.d_stats = QWidget()
        self.d_stats_lay = QHBoxLayout(self.d_stats)
        self.d_stats_lay.setContentsMargins(0, 2, 0, 2)
        self.d_stats_lay.setSpacing(16)
        p.box.addWidget(self.d_stats)

        p.box.addWidget(HLine())
        p.box.addWidget(Label("海克斯大乱斗专属平衡", 11, 600, T().text2))
        self.d_balance = QWidget()
        self.d_balance_lay = QVBoxLayout(self.d_balance)
        self.d_balance_lay.setContentsMargins(0, 0, 0, 0)
        self.d_balance_lay.setSpacing(4)
        p.box.addWidget(self.d_balance)

        p.box.addWidget(HLine())
        p.box.addWidget(Label("海克斯契合 Top 6", 11, 600, T().text2))
        self.d_augs = QWidget()
        self.d_augs_lay = QVBoxLayout(self.d_augs)
        self.d_augs_lay.setContentsMargins(0, 0, 0, 0)
        self.d_augs_lay.setSpacing(2)
        p.box.addWidget(self.d_augs)

        p.box.addWidget(HLine())
        p.box.addWidget(Label("高胜率组合", 11, 600, T().text2))
        self.d_pairs = QWidget()
        self.d_pairs_lay = QVBoxLayout(self.d_pairs)
        self.d_pairs_lay.setContentsMargins(0, 0, 0, 0)
        self.d_pairs_lay.setSpacing(2)
        p.box.addWidget(self.d_pairs)

        p.box.addWidget(HLine())
        p.box.addStretch(1)
        self.d_hint = Label("点击左侧卡片查看详情。", 9, 400, T().text3)
        self.d_hint.setWordWrap(True)
        p.box.addWidget(self.d_hint)
        return p

    def _metric(self, value: str, label: str, color: str) -> QVBoxLayout:
        box = QVBoxLayout()
        box.setSpacing(0)
        box.addWidget(Label(value, 14, 600, color, numeric=True))
        box.addWidget(Label(label, 9, 400, T().text3))
        return box

    def _schedule_prebuild(self, champ: Dict[str, Any]) -> None:
        self._hover_champ = champ
        self._prebuild_timer.start()

    def _prebuild_hover(self) -> None:
        """悬停时预构建，点击时直接显示，避免点击后 150-250ms 的主线程卡顿。"""
        champ = self._hover_champ
        if not champ or not self.isVisible():
            return
        cid = int(champ.get("id") or 0)
        if not cid or cid in self._hero_cache:
            return
        dlg = getattr(self, "_hero_dialog", None)
        if dlg is not None and dlg.isVisible():
            return
        from ..dialogs.hero_detail import HeroDetailDialog

        # 只保留最近两个隐藏的预构建窗，避免占内存
        while len(self._hero_cache) >= 2:
            old_id, old = next(iter(self._hero_cache.items()))
            self._hero_cache.pop(old_id, None)
            old.deleteLater()
        dlg = HeroDetailDialog(cid, self.window())
        # 把样式/布局的首次计算放到悬停阶段，点击 show 时更轻
        dlg.ensurePolished()
        if dlg.layout() is not None:
            dlg.layout().activate()
        self._hero_cache[cid] = dlg

    def _open_hero(self, champ: Dict[str, Any], source=None) -> None:
        """同一时间只允许一个详情窗；已打开时点其它英雄只提示，不叠窗。"""
        dlg = getattr(self, "_hero_dialog", None)
        if dlg is not None and dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()
            from ..widgets import toast

            toast("先关闭当前英雄详情，再看其他英雄", 1800)
            return
        from ..dialogs.hero_detail import HeroDetailDialog

        cid = int(champ.get("id") or 0)
        dlg = self._hero_cache.pop(cid, None)
        if dlg is None:
            dlg = HeroDetailDialog(cid, self.window())
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.setModal(False)
        if source is not None:
            dlg.show_from(source)
        else:
            dlg.show()
        self._hero_dialog = dlg
        dlg.finished.connect(lambda _r: setattr(self, "_hero_dialog", None))
        # 背景页的选中态/指标/海克斯列表晚一点再更新，先让弹窗无延迟出现
        QTimer.singleShot(0, lambda: self._select_champion(champ))

    def _select_champion(self, champ: Optional[Dict[str, Any]]) -> None:
        if not champ:
            return
        self.champ = champ
        row = self._rows.get(int(champ.get("id") or 0)) if hasattr(self, "_rows") else None
        if row is not None:
            self.card_view.setCurrentIndex(self.card_model.index(row, 0))
        # 详情已是独立弹窗；旧右栏详情面板不再构建，也不再做无用的
        # 头像/指标/海克斯列表刷新（每次点卡都会白算一遍）。
        return

    # ------------------------------------------------------------ 海克斯榜
    def _build_augments(self) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(24, 10, 24, 20)
        lay.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.aug_search = QLineEdit()
        self.aug_search.setPlaceholderText("搜索海克斯名称或描述")
        self.aug_search.setClearButtonEnabled(True)
        self.aug_search.setFixedHeight(34)
        self.aug_search.textChanged.connect(self._rebuild_aug_list)
        left.addWidget(self.aug_search)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        self.rarity_chips: Dict[str, Chip] = {}
        for key, label in (("全部", "全部"), ("prismatic", "棱彩"), ("gold", "黄金"), ("silver", "白银")):
            c = Chip(label, T().text2, T().bg3, size=10)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, k=key: self._set_rarity(k)  # type: ignore[assignment]
            chips.addWidget(c)
            self.rarity_chips[key] = c
        chips.addStretch(1)
        left.addLayout(chips)

        self.aug_empty = EmptyState("没有匹配的海克斯")
        self.aug_empty.hide()
        left.addWidget(self.aug_empty)
        self.aug_view = QListView()
        self.aug_view.setViewMode(QListView.ViewMode.ListMode)
        self.aug_view.setUniformItemSizes(True)
        self.aug_view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.aug_view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.aug_view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.aug_view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.aug_view.setFrameShape(QFrame.Shape.NoFrame)
        self.aug_view.setSpacing(2)
        self.aug_view.setMouseTracking(True)
        self.aug_view.setStyleSheet(
            "QListView { background: transparent; border: none; }"
            "QListView::item { background: transparent; border: none; }"
        )
        self.aug_model = QStandardItemModel(self.aug_view)
        self.aug_view.setModel(self.aug_model)
        self.aug_delegate = AugmentDelegate(self.icons, self.ds, self.aug_view)
        self.aug_view.setItemDelegate(self.aug_delegate)
        self.aug_view.clicked.connect(self._on_aug_clicked)
        left.addWidget(self.aug_view, 1)
        lay.addLayout(left, 1)

        self.aug_detail = self._build_aug_detail()
        lay.addWidget(self.aug_detail)
        self._rebuild_aug_list()
        return wrap

    def _build_aug_detail(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=8)
        p.setMinimumWidth(348)
        p.setMaximumWidth(420)
        p.setMinimumHeight(560)
        p.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        head = QHBoxLayout()
        head.setSpacing(8)
        self.a_icon = AugIcon(38)
        head.addWidget(self.a_icon)
        self.a_name = Label("-", 15, 700, T().text)
        self.a_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.addWidget(self.a_name, 1)
        self.a_rarity = Chip("棱彩", RARITY_COLORS["prismatic"], T().bg3, size=9)
        head.addWidget(self.a_rarity)
        self.a_tier = TierBadge("S", 24)
        head.addWidget(self.a_tier)
        p.box.addLayout(head)
        self.a_desc = Label("", 10, 400, T().text2)
        self.a_desc.setWordWrap(True)
        p.box.addWidget(self.a_desc)

        self.a_stats = QWidget()
        self.a_stats_lay = QHBoxLayout(self.a_stats)
        self.a_stats_lay.setContentsMargins(0, 2, 0, 2)
        self.a_stats_lay.setSpacing(16)
        p.box.addWidget(self.a_stats)

        p.box.addWidget(HLine())
        p.box.addWidget(Label("各阶段收益", 11, 600, T().text2))
        self.a_stage = MiniBars([None, None, None, None], ["1", "2", "3", "4"])
        p.box.addWidget(self.a_stage)

        p.box.addWidget(HLine())
        p.box.addWidget(Label("最契合英雄", 11, 600, T().text2))
        self.a_heroes = QWidget()
        self.a_heroes_lay = QVBoxLayout(self.a_heroes)
        self.a_heroes_lay.setContentsMargins(0, 0, 0, 0)
        self.a_heroes_lay.setSpacing(2)
        p.box.addWidget(self.a_heroes)
        p.box.addStretch(1)
        return p

    def _set_rarity(self, key: str) -> None:
        self.rarity_filter = key
        for k, chip in self.rarity_chips.items():
            active = k == key
            chip.set_style(chip.text(), T().accent if active else T().text2, T().accent_soft if active else T().bg3)
        self._rebuild_aug_list()

    def _rebuild_aug_list(self) -> None:
        self.aug_model.clear()
        self.aug_rows = []
        self._aug_rows: Dict[int, int] = {}
        q = self.aug_search.text().strip().lower() if hasattr(self, "aug_search") else ""
        items = []
        for a in self.ds.augments:
            if self.rarity_filter != "全部" and a.get("rarity") != self.rarity_filter:
                continue
            if q and q not in a["name"].lower() and q not in (a.get("desc") or "").lower():
                continue
            items.append(a)
        items.sort(key=lambda a: self.ds.aug_rank.get(a["id"], 999))
        if not items:
            self.aug_view.hide()
            self.aug_empty.show()
            return
        self.aug_empty.hide()
        self.aug_view.show()
        for a in items:
            item = QStandardItem()
            item.setData(a, Qt.ItemDataRole.UserRole)
            self.aug_model.appendRow(item)
            self._aug_rows[int(a.get("id") or 0)] = self.aug_model.rowCount() - 1
        self.aug_view.scrollToTop()
        if self.aug:
            row = self._aug_rows.get(int(self.aug.get("id") or 0))
            if row is not None:
                self.aug_view.setCurrentIndex(self.aug_model.index(row, 0))

    def _on_aug_clicked(self, index: QModelIndex) -> None:
        aug = index.data(Qt.ItemDataRole.UserRole)
        if aug:
            self._select_augment(aug)

    def _select_augment(self, aug: Optional[Dict[str, Any]]) -> None:
        if not aug:
            return
        self.aug = aug
        row = self._aug_rows.get(int(aug.get("id") or 0)) if hasattr(self, "_aug_rows") else None
        if row is not None:
            self.aug_view.setCurrentIndex(self.aug_model.index(row, 0))
        self.a_name.setText(aug["name"])
        self.a_icon.set_augment(aug, self.icons)
        self.a_rarity.set_style(
            RARITY_CN.get(aug.get("rarity", "gold"), "黄金"),
            RARITY_COLORS.get(aug.get("rarity", "gold"), "#E5B053"),
            T().bg3,
        )
        self.a_tier.set_tier(aug.get("tier", "B"))
        self.a_desc.setText(aug.get("desc") or "（暂无描述）")

        clear_layout(self.a_stats_lay)
        self.a_stats_lay.addLayout(self._metric(fmt_pct(aug.get("wr"), 2), "胜率", wr_color(aug.get("wr"))))
        self.a_stats_lay.addLayout(self._metric(f"{(aug.get('delta') or 0)*100:+.2f}%", "增益", T().text))
        self.a_stats_lay.addLayout(self._metric(fmt_num(aug.get("n")), "样本", T().text2))
        self.a_stats_lay.addStretch(1)

        self.a_stage.set_values([((aug.get("stages") or {}).get(str(s)) or {}).get("wr") for s in (1, 2, 3, 4)])

        clear_layout(self.a_heroes_lay)
        self._hero_icons = []
        heroes = self.ds.top_heroes_for_augment(aug["id"], 7)
        if not heroes:
            self.a_heroes_lay.addWidget(Label("样本不足，暂无英雄维度数据", 10, 400, T().text3))
        for h in heroes:
            row = QWidget()
            rl = QHBoxLayout(row)
            row.setMinimumHeight(38)
            rl.setContentsMargins(0, 3, 0, 3)
            rl.setSpacing(8)
            av = Avatar(30, 8)
            av.set(self.icons.champion(h["champion"]["id"], 40), h["champion"]["name"], _tier_label(h["champion"].get("tier") or ""))
            av.setToolTip(h["champion"]["name"])
            self._hero_icons.append((av, h["champion"]))
            rl.addWidget(av)
            rl.addWidget(Label(h["champion"]["name"], 11, 500, T().text), 1)
            rl.addWidget(Label(fmt_pct(h["wr"], 1), 12, 600, wr_color(h["wr"]), numeric=True))
            self.a_heroes_lay.addWidget(row)

    # ------------------------------------------------------------ 图标
    def _refresh_icons(self) -> None:
        # 只刷新可见项，让 delegate 按需加载图标；不要每 900ms 遍历 173 个英雄
        # 去读 QPixmap（实测会造成一次 300ms 的周期性卡顿）。
        if hasattr(self, "card_view"):
            if hasattr(self, "card_delegate"):
                self.card_delegate.clear_cache()
            self.card_view.viewport().update()
        self._icon_ticks += 1
        if self._icon_ticks >= 3 and self._icon_timer.isActive():
            self._icon_timer.stop()

    def on_state(self, st: Dict[str, Any]) -> None:
        pass
