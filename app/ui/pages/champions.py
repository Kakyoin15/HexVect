"""英雄数据页：英雄榜（S/A/B/C/D + 专属平衡 + 海克斯契合）与海克斯榜（全英雄胜率排行）。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import RARITY_CN, RARITY_COLORS, wr_color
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
        self._build()
        if self.ds.champions:
            self._select_champion(self.ds.champions[0])
        # 海克斯榜是懒构建的，等切到那一页再选默认项
        self._icon_timer = QTimer(self)
        self._icon_timer.timeout.connect(self._refresh_icons)
        self._icon_timer.start(900)
        self._hero_cache: Dict[int, Any] = {}
        self._hover_champ: Optional[Dict[str, Any]] = None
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

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.grid_holder = holder
        self.grid = FlowLayout(holder, 0, 10, 10)
        scroll.setWidget(holder)
        self.card_scroll = scroll
        left.addWidget(scroll, 1)
        left_host = QWidget()
        left_host.setLayout(left)

        # 详情改为弹窗，右栏不再常驻；这里仍构建但不上屏，保持兼容
        self.hero_detail = self._build_hero_detail()
        self.hero_detail.setVisible(False)
        lay.addWidget(left_host, 1)
        self._rebuild_grid()
        return wrap

    def _rebuild_grid(self) -> None:
        """一次建完：173 张卡片约 140ms，避免"只显示一部分"的错觉。"""
        clear_layout(self.grid)
        self.cards = []
        champs = self._filtered()
        if not champs:
            self.grid.addWidget(EmptyState("没有匹配的英雄", "换个关键词或切换档位试试"))
            self._update_grid_height()
            return
        cw, ch = self._card_size()
        # 首屏只建 40 张，其余滚到接近底部再加载：173 张一次铺会阻塞 0.8 秒
        self._gen = getattr(self, "_gen", 0) + 1
        first, rest = champs[:30], champs[30:]
        self._queue = rest
        for c in first:
            card = ChampionCard(c)
            card.set_size(cw, ch)
            card.clicked.connect(lambda cc=c, w=card: self._open_hero(cc, w))
            self.grid.addWidget(card)
            self.cards.append(card)
            if self.champ and card.champ["id"] == self.champ["id"]:
                card.set_selected(True)
        self._update_grid_height()
        if rest and hasattr(self, "card_scroll") and not getattr(self, "_scroll_hooked", False):
            self._scroll_hooked = True
            self.card_scroll.verticalScrollBar().valueChanged.connect(self._maybe_more)
        # 重建后回到顶部，避免落在列表中段
        if hasattr(self, "card_scroll"):
            self.card_scroll.verticalScrollBar().setValue(0)
        # 「全部」要真正显示全部英雄：首屏先上 30 张，其余后台分批补齐，
        # 不依赖用户滚动，避免高分辨率下 30 张铺不满又看不到滚动条。
        if rest:
            QTimer.singleShot(20, lambda g=self._gen: self._auto_pump(g))

    def _update_grid_height(self) -> None:
        holder = getattr(self, "grid_holder", None)
        if holder is None:
            return
        width = max(200, self.card_scroll.viewport().width() if hasattr(self, "card_scroll") else holder.width())
        h = self.grid.heightForWidth(width)
        holder.setMinimumHeight(h)
        holder.resize(width, h)
        holder.updateGeometry()

    def _card_size(self):
        vp = getattr(self, "card_scroll", None)
        avail = (vp.viewport().width() if vp is not None else 900) - 14
        # 一列固定 5 个：按可用宽度均分，宽度限制在 120~190
        w = int((avail - 4 * 10) / 5)
        w = max(120, min(190, w))
        return w, max(92, int(w * 0.52) + 16)

    def _apply_card_size(self) -> None:
        w, h = self._card_size()
        for card in getattr(self, "cards", []):
            card.set_size(w, h)
        self._update_grid_height()

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        self._apply_card_size()

    def _auto_pump(self, gen: int) -> None:
        if gen != getattr(self, "_gen", 0) or not getattr(self, "_queue", None):
            return
        self._pump_cards(gen)
        if getattr(self, "_queue", None):
            QTimer.singleShot(15, lambda g=gen: self._auto_pump(g))

    def _pump_cards(self, gen: int) -> None:
        if gen != getattr(self, "_gen", 0) or not getattr(self, "_queue", None):
            return
        batch, self._queue = self._queue[:12], self._queue[12:]
        cw, ch = self._card_size()
        for c in batch:
            card = ChampionCard(c)
            card.set_size(cw, ch)
            card.clicked.connect(lambda cc=c, w=card: self._open_hero(cc, w))
            self.grid.addWidget(card)
            self.cards.append(card)
            if self.champ and card.champ["id"] == self.champ["id"]:
                card.set_selected(True)
        # 剩下的滚到接近底部再建，避免一次性铺满
        self._apply_card_size()
        if self._queue and not getattr(self, "_scroll_hooked", False):
            self._scroll_hooked = True
            self.card_scroll.verticalScrollBar().valueChanged.connect(self._maybe_more)

    def _maybe_more(self, _value: int) -> None:
        if not getattr(self, "_queue", None):
            return
        bar = self.card_scroll.verticalScrollBar()
        if bar.maximum() - bar.value() < 240:
            self._pump_cards(getattr(self, "_gen", 0))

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
        for card in self.cards:
            card.set_selected(card.champ["id"] == champ["id"])
        self.d_avatar.set(self.icons.champion(champ["id"], 104), champ["name"], champ.get("tier") or "")
        self.d_name.setText(champ["name"])
        self.d_title.setText(f"{champ.get('title','')} · {' / '.join(ROLE_CN.get(t, t) for t in champ.get('tags', [])[:2])}")
        self.d_tier.set_tier(_tier_label(champ.get("tier") or "-"))

        clear_layout(self.d_stats_lay)
        self.d_stats_lay.addLayout(self._metric(fmt_pct(champ.get("wr"), 2), "胜率", wr_color(champ.get("wr"))))
        self.d_stats_lay.addLayout(self._metric(fmt_pct(champ.get("pr"), 2), "选取率", T().text))
        self.d_stats_lay.addLayout(self._metric(fmt_num(champ.get("n")), "样本", T().text2))
        self.d_stats_lay.addStretch(1)

        clear_layout(self.d_balance_lay)
        entries, meta = self.ds.balance_of(champ["id"])
        if entries:
            row = QHBoxLayout()
            row.setSpacing(5)
            row.setContentsMargins(0, 0, 0, 0)
            for e in entries[:5]:
                val = e.get("value", 0)
                col = "#3FBF8F" if val > 0 else ("#E4572E" if val < 0 else T().text3)
                row.addWidget(Chip(f"{e['stat']} {val:+d}%", col, T().bg3, size=9))
            row.addStretch(1)
            self.d_balance_lay.addLayout(row)
            self.d_balance_lay.addWidget(Label(f"来源：{meta.get('source','-')}", 9, 400, T().text3))
        else:
            self.d_balance_lay.addWidget(Label("暂无专属调整数据", 10, 400, T().text3))

        clear_layout(self.d_augs_lay)
        for a in self.ds.top_augments(champ["id"], None, 6):
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 1, 0, 1)
            rl.setSpacing(6)
            ai = AugIcon(18)
            ai.set_augment(a, self.icons)
            rl.addWidget(ai)
            rl.addWidget(TierBadge(a.get("tier", "B"), 16))
            nm = Label(a["name"], 10, 500, T().text)
            nm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            rl.addWidget(nm, 1)
            wr = (a.get("heroRow") or {}).get("wr") or a.get("wr")
            rl.addWidget(Label(fmt_pct(wr, 1), 10, 600, wr_color(wr), numeric=True))
            self.d_augs_lay.addWidget(row)

        clear_layout(self.d_pairs_lay)
        pairs = (self.ds.detail(champ["id"]).get("pairs") or [])[:3]
        if not pairs:
            self.d_pairs_lay.addWidget(Label("暂无组合样本", 10, 400, T().text3))
        for pr in pairs:
            names = [self.ds.aug(i)["name"] for i in (pr.get("a") or []) if self.ds.aug(i)]
            row = QWidget()
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 1, 0, 1)
            rl.setSpacing(6)
            txt = Label(" + ".join(names), 10, 400, T().text2)
            txt.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            rl.addWidget(txt, 1)
            rl.addWidget(Label(fmt_pct(pr.get("wr"), 1), 10, 600, wr_color(pr.get("wr")), numeric=True))
            self.d_pairs_lay.addWidget(row)

        self.d_hint.setText("对局内选人阶段，浮层上的卡片同样可点击锁定该英雄（调用官方接口）。")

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

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        holder = QWidget()
        self.aug_list = QVBoxLayout(holder)
        self.aug_list.setContentsMargins(0, 0, 0, 0)
        self.aug_list.setSpacing(2)
        scroll.setWidget(holder)
        self.card_scroll = scroll
        left.addWidget(scroll, 1)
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
        clear_layout(self.aug_list)
        self.aug_rows = []
        q = self.aug_search.text().strip().lower() if hasattr(self, "aug_search") else ""
        items = []
        for a in self.ds.augments:
            if self.rarity_filter != "全部" and a.get("rarity") != self.rarity_filter:
                continue
            if q and q not in a["name"].lower() and q not in (a.get("desc") or "").lower():
                continue
            items.append(a)
        items.sort(key=lambda a: self.ds.aug_rank.get(a["id"], 999))
        for a in items:
            row = AugmentListRow(a, self.ds.aug_rank.get(a["id"], 0), self.icons)
            row.selected = bool(self.aug and self.aug["id"] == a["id"])
            row.clicked.connect(lambda aa=a: self._select_augment(aa))
            self.aug_list.addWidget(row)
            self.aug_rows.append(row)
        if not items:
            self.aug_list.addWidget(EmptyState("没有匹配的海克斯"))

    def _select_augment(self, aug: Optional[Dict[str, Any]]) -> None:
        if not aug:
            return
        self.aug = aug
        for row in self.aug_rows:
            row.selected = row.aug["id"] == aug["id"]
            row.update()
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
        for card in self.cards:
            if card.av._pm is None:
                pm = self.icons.champion(card.champ["id"], 68)
                if pm is not None:
                    card.av.set(pm, card.champ["name"], card.champ.get("tier") or "")
        for av, champ in self._hero_icons:
            if av._pm is None:
                pm = self.icons.champion(champ["id"], 40)
                if pm is not None:
                    av.set(pm, champ["name"], champ.get("tier") or "")
        if self.champ and self.d_avatar._pm is None:
            pm = self.icons.champion(self.champ["id"], 104)
            if pm is not None:
                self.d_avatar.set(pm, self.champ["name"], self.champ.get("tier") or "")

    def on_state(self, st: Dict[str, Any]) -> None:
        pass
