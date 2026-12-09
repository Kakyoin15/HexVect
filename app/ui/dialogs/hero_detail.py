"""英雄详情：整页式弹窗（从卡片展开），海克斯支持稀有度/阶段筛选。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

import json
from ...core import paths
from ...core.theme import wr_color
from ...services.dataset import get_dataset
from ..icons import get_icons
from ..widgets import (
    AugIcon, Avatar, Chip, HLine, Label, Panel, T, TierBadge, clear_layout, fmt_num, fmt_pct,
)

TAG_CN = {"Fighter": "战士", "Assassin": "刺客", "Mage": "法师", "Marksman": "射手",
          "Tank": "坦克", "Support": "辅助"}


class HeroDetailDialog(QDialog):
    def __init__(self, champ_id: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.ds = get_dataset()
        self.icons = get_icons(True)
        self.champ = self.ds.champ(champ_id) or {}
        self.detail = self.ds.detail(champ_id) or {}
        self._rarity = "全部"
        self._stage = "全阶段"
        self._body_built = False
        self._anim: Optional[QPropertyAnimation] = None
        self.resize(1060, 760)
        self._build()

    # ------------------------------------------------------------ 结构
    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        outer.setContentsMargins(0, 0, 0, 0)
        card = Panel(padding=18, radius=16, spacing=10)
        outer.addWidget(card)
        card.box.addLayout(self._header())
        card.box.addWidget(HLine(dotted=True))

        body = QHBoxLayout()
        body.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(12)
        balance = self._balance_card()
        self._balance_panel = balance
        left.addWidget(balance)
        aug = self._augment_panel()
        self._augment_panel = aug
        left.addWidget(aug, 1)
        body.addLayout(left, 5)

        right = QVBoxLayout()
        right.setSpacing(12)
        builds = self._builds_panel()
        self._builds_panel = builds
        right.addWidget(builds)
        pairs = self._pairs_panel()
        self._pairs_panel = pairs
        right.addWidget(pairs)
        right.addStretch(1)
        body.addLayout(right, 4)
        card.box.addLayout(body, 1)

    def _header(self) -> QHBoxLayout:
        c = self.champ
        h = QHBoxLayout()
        h.setSpacing(12)
        back = QPushButton("← 返回")
        back.setObjectName("Ghost")
        back.setFixedHeight(30)
        back.clicked.connect(self.close_animated)
        h.addWidget(back)

        av = Avatar(62, 14)
        av.set(self.icons.champion(c.get("id") or 0, 124), c.get("name", "?"), c.get("tier") or "")
        h.addWidget(av)

        col = QVBoxLayout()
        col.setSpacing(3)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(Label(c.get("name", "-"), 22, 600, T().text))
        row.addWidget(TierBadge(c.get("tier") or "-", 20))
        for t in (c.get("tags") or [])[:2]:
            tag = Chip(TAG_CN.get(t, t), T().text2, T().bg3, size=11)
            tag.setFixedHeight(26)
            row.addWidget(tag)
        row.addStretch(1)
        col.addLayout(row)
        roles = " / ".join(TAG_CN.get(x, x) for x in (c.get("tags") or []))
        col.addWidget(Label(f"{c.get('title', '')} · {roles}", 10, 400, T().text3))
        h.addLayout(col)
        h.addStretch(1)

        stats = QHBoxLayout()
        stats.setSpacing(20)
        for label, value, color in (
            ("排名", f"#{c.get('rank') or '-'}", T().text),
            ("胜率", fmt_pct(c.get("wr"), 1), wr_color(c.get("wr"))),
            ("选取率", fmt_pct(c.get("pr"), 1), T().text2),
            ("场次", fmt_num(c.get("n") or 0), T().text2),
        ):
            box = QVBoxLayout()
            box.setSpacing(1)
            lb = Label(label, 9, 400, T().text3)
            lb.setAlignment(Qt.AlignmentFlag.AlignRight)
            box.addWidget(lb)
            v = Label(value, 16, 600, color, numeric=True, serif=True)
            v.setAlignment(Qt.AlignmentFlag.AlignRight)
            box.addWidget(v)
            stats.addLayout(box)
        h.addLayout(stats)
        return h

    def _balance_card(self) -> Panel:
        p = Panel(padding=14, radius=13, spacing=6, fill=T().bg1)
        # 不同英雄的平衡说明行数不同；固定高度，避免切换英雄时把下面的
        # 海克斯面板整体推上推下（用户看到的“框在自适应跳动”）。
        p.setFixedHeight(108)
        head = QHBoxLayout()
        head.addWidget(Label("海克斯大乱斗调整", 12, 600, T().text))
        head.addStretch(1)
        p.box.addLayout(head)
        try:
            changes = json.loads((paths.data_dir() / "balance_changes.json").read_text(encoding="utf-8"))
            entry = (changes.get("champions") or {}).get(str(self.champ.get("id") or 0))
            if entry:
                p.box.addWidget(Label(f"v{changes.get('version', '-')} · {entry.get('summary', '')}",
                                      10, 500, "#3E9C8F" if entry.get("side") == "buff" else "#BE5545"))
                return p
        except Exception:  # noqa: BLE001
            pass
        entry = []
        try:
            entry = self.ds.balance_of(self.champ.get("id") or 0)[0]
        except Exception:  # noqa: BLE001
            entry = []
        if not entry:
            p.box.addWidget(Label("暂无专属调整数据。", 9, 400, T().text3))
        else:
            for e in entry[:4]:
                val = e.get("value")
                p.box.addWidget(Label(f"· {e.get('stat')} {val:+d}%" if isinstance(val, int) else f"· {e}",
                                      10, 500, T().text2))
        return p

    def _augment_panel(self) -> Panel:
        p = Panel(padding=14, radius=13, spacing=8, fill=T().bg1)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label("海克斯", 13, 600, T().text))
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索海克斯")
        self.search.setFixedWidth(220)
        self.search.setFixedHeight(30)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(160)
        self._search_timer.timeout.connect(self._fill_rows)
        self.search.textChanged.connect(lambda _t: self._search_timer.start())
        head.addWidget(self.search)
        p.box.addLayout(head)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        self.rarity_chips = {}
        for key in ("全部", "棱彩", "黄金", "白银"):
            c = Chip(key, T().text2, T().bg3, size=11)
            c.setFixedHeight(28)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, k=key: self._set_rarity(k)  # type: ignore[assignment]
            filters.addWidget(c)
            self.rarity_chips[key] = c
        filters.addSpacing(10)
        self.stage_chips = {}
        for key in ("全阶段", "1", "2", "3", "4"):
            c = Chip(key if key == "全阶段" else f"阶段{key}", T().text2, T().bg3, size=11)
            c.setFixedHeight(28)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, k=key: self._set_stage(k)  # type: ignore[assignment]
            filters.addWidget(c)
            self.stage_chips[key] = c
        filters.addStretch(1)
        p.box.addLayout(filters)

        cols = QHBoxLayout()
        cols.setSpacing(8)
        cols.addWidget(self._col("海克斯", 0, False))
        for name, width in (("档位", 28), ("胜率", 46), ("收益", 44), ("选取率", 44), ("场次", 58)):
            cols.addWidget(self._col(name, width, True))
        p.box.addLayout(cols)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self.rows_lay = QVBoxLayout(host)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(1)
        self.rows_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll.setWidget(host)
        p.box.addWidget(self.scroll, 1)
        self._fill_rows()
        return p

    def _pairs_panel(self) -> Panel:
        p = Panel(padding=14, radius=13, spacing=6, fill=T().bg1)
        # 组合数量/文字长度随英雄变化；固定高度避免右侧两块面板上下跳。
        p.setFixedHeight(300)
        head = QHBoxLayout()
        head.addWidget(Label("高胜率组合", 13, 600, T().text))
        head.addStretch(1)
        head.addWidget(Chip("双海克斯", T().text3, T().bg3, size=9))
        p.box.addLayout(head)
        self.pairs_lay = QVBoxLayout()
        self.pairs_lay.setSpacing(6)
        p.box.addLayout(self.pairs_lay)
        self._fill_pairs()
        return p

    def _builds_panel(self) -> Panel:
        from ...services.builds import champion_builds
        from ..widgets import ItemIcon

        p = Panel(padding=14, radius=13, spacing=8, fill=T().bg1)
        # 核心装/技能/出门装的行数随英雄变化；固定高度，防止整块面板跳动。
        p.setFixedHeight(280)
        head = QHBoxLayout()
        head.addWidget(Label("核心出装 · 召唤师技能", 12, 600, T().text))
        head.addStretch(1)
        cid = int(self.champ.get("id") or 0)
        ext = self.ds.hero_build(cid)
        local = champion_builds(cid)
        if ext:
            wr = ext.get("wr")
            pr = ext.get("pr")
            head.addWidget(Chip(f"ARAMKit · 胜率 {wr*100:.1f}% · 选取 {pr*100:.1f}%" if wr and pr else "ARAMKit",
                                T().accent, T().accent_soft, size=9))
        else:
            head.addWidget(Chip(f"本地 {local['games']} 场" if local else "本地 0 场", T().text3, T().bg3, size=9))
        p.box.addLayout(head)

        if ext:
            row = QHBoxLayout()
            row.setSpacing(8)
            for it in (ext.get("core") or [])[:3]:
                cell = QVBoxLayout()
                cell.setSpacing(2)
                ic = ItemIcon(40)
                ic.set(self.icons.item(it["id"], 80), str(it["id"]))
                cell.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
                cell.addWidget(Label(it.get("name") or str(it["id"]), 8, 500, T().text2),
                              0, Qt.AlignmentFlag.AlignHCenter)
                box = QWidget()
                box.setLayout(cell)
                row.addWidget(box)
            row.addStretch(1)
            p.box.addLayout(row)

            spell_ids = {"闪现": 4, "标记": 32, "疾跑": 6, "治疗": 7, "净化": 1,
                         "虚弱": 3, "点燃": 14, "传送": 12, "屏障": 21}
            spells = ext.get("spells") or []
            if spells:
                srow = QHBoxLayout()
                srow.setSpacing(10)
                for name in spells[:2]:
                    cell = QHBoxLayout()
                    cell.setSpacing(4)
                    sid = spell_ids.get(name, 0)
                    if sid:
                        ic = ItemIcon(26)
                        ic.set(self.icons.spell(sid, 52), str(sid))
                        cell.addWidget(ic)
                    cell.addWidget(Label(name, 9, 500, T().text2))
                    host = QWidget()
                    host.setLayout(cell)
                    srow.addWidget(host)
                srow.addStretch(1)
                p.box.addLayout(srow)

            if ext.get("skill"):
                p.box.addWidget(Label(f"技能加点  {ext['skill']}", 9, 600, T().accent))
            if ext.get("starters"):
                names = " / ".join(x.get("name", "") for x in ext["starters"][:5])
                p.box.addWidget(Label(f"出门装  {names}", 8, 400, T().text3))
            note = Label("核心装/召唤师技能/加点来自 aramkit.cn 公开统计（离线快照）；本机样本仅作补充。",
                         8, 400, T().text3)
            note.setWordWrap(True)
            p.box.addWidget(note)
            return p

        if not local:
            tip = Label("本机还没有这个英雄的对局样本，第三方数据也暂时没有拉到。", 9, 400, T().text3)
            tip.setWordWrap(True)
            p.box.addWidget(tip)
            return p

        items = local["items"]
        if local["games"] < 10:
            items = sorted(items, key=lambda x: (x["n"], x["wr"]), reverse=True)
        row = QHBoxLayout()
        row.setSpacing(8)
        for it in items[:4]:
            cell = QVBoxLayout()
            cell.setSpacing(2)
            ic = ItemIcon(40)
            ic.set(self.icons.item(it["id"], 80), str(it["id"]))
            cell.addWidget(ic, 0, Qt.AlignmentFlag.AlignHCenter)
            wr_text = f"{it['wr']*100:.0f}%" if it["n"] >= 3 else f"{it['n']} 次"
            cell.addWidget(Label(wr_text, 9, 500,
                                 wr_color(it["wr"]) if it["n"] >= 3 else T().text3, numeric=True),
                          0, Qt.AlignmentFlag.AlignHCenter)
            cell.addWidget(Label(f"{it['pr']*100:.0f}% 选", 8, 400, T().text3, numeric=True),
                          0, Qt.AlignmentFlag.AlignHCenter)
            box = QWidget()
            box.setLayout(cell)
            row.addWidget(box)
        row.addStretch(1)
        p.box.addLayout(row)

        spells = local.get("spells") or []
        if spells:
            srow = QHBoxLayout()
            srow.setSpacing(8)
            for sp in spells[:2]:
                cell = QVBoxLayout()
                cell.setSpacing(2)
                icons_row = QHBoxLayout()
                icons_row.setSpacing(2)
                for sid in sp["ids"]:
                    ic = ItemIcon(30)
                    ic.set(self.icons.spell(sid, 60), str(sid))
                    icons_row.addWidget(ic)
                cell.addLayout(icons_row)
                cell.addWidget(Label(f"{sp['wr']*100:.0f}% · {sp['pr']*100:.0f}% 选", 8, 400, T().text3, numeric=True))
                box = QWidget()
                box.setLayout(cell)
                srow.addWidget(box)
            srow.addStretch(1)
            p.box.addLayout(srow)
        return p

    # ------------------------------------------------------------ 数据
    def _set_rarity(self, key: str) -> None:
        self._rarity = key
        self._fill_rows()

    def _set_stage(self, key: str) -> None:
        self._stage = key
        self._fill_rows()

    def _rows(self) -> List[Dict[str, Any]]:
        base = self.champ.get("wr") or 0.5
        src = self.detail.get("all") or {}
        if self._stage != "全阶段":
            src = (self.detail.get("stages") or {}).get(self._stage) or {}
        q = (self.search.text() or "").strip().lower() if hasattr(self, "search") else ""
        rar_map = {"棱彩": "prismatic", "黄金": "gold", "白银": "silver"}
        out = []
        for aid, info in src.items():
            a = self.ds.aug(int(aid))
            if not a:
                continue
            if self._rarity != "全部" and (a.get("rarity") or "") != rar_map.get(self._rarity, ""):
                continue
            if q and q not in a["name"].lower():
                continue
            wr = info.get("wr")
            out.append({
                "aug": a, "tier": info.get("tier") or a.get("tier") or "-",
                "wr": wr, "pr": info.get("pr"), "n": info.get("n") or 0,
                "delta": (wr - base) if isinstance(wr, (int, float)) else None,
            })
        out.sort(key=lambda r: (r["wr"] or 0), reverse=True)
        return out

    def _fill_rows(self) -> None:
        scrollbar = getattr(self, "scroll", None).verticalScrollBar() if hasattr(self, "scroll") else None
        old_pos = scrollbar.value() if scrollbar is not None else 0
        clear_layout(self.rows_lay)
        rows = self._rows()
        for name, chip in self.rarity_chips.items():
            on = name == self._rarity
            chip.set_style(name, T().accent if on else T().text2, T().accent_soft if on else T().bg3)
        for key, chip in self.stage_chips.items():
            on = key == self._stage
            label = key if key == "全阶段" else f"阶段{key}"
            chip.set_style(label, T().accent if on else T().text2, T().accent_soft if on else T().bg3)
        self._all_rows = rows[:80]
        clear_layout(self.rows_lay)
        # 一次性建完。旧实现每 12 行分帧加载，滚动条和列表高度会一段段长出来，
        # 看起来就是“框在自适应跳动”；80 行一次构建的成本可以接受。
        for i, r in enumerate(self._all_rows):
            self.rows_lay.addWidget(self._row(i + 1, r))
        if hasattr(self, "scroll"):
            bar = self.scroll.verticalScrollBar()
            pos = old_pos
            QTimer.singleShot(0, lambda: bar.setValue(min(pos, bar.maximum())))

    def _row(self, rank: int, r: Dict[str, Any]) -> QWidget:
        w = QWidget()
        w.setFixedHeight(38)
        h = QHBoxLayout(w)
        h.setContentsMargins(4, 3, 6, 3)
        h.setSpacing(6)
        idx = Label(f"{rank:02d}", 9, 600, T().text3, numeric=True)
        idx.setFixedWidth(18)
        h.addWidget(idx)
        icon = AugIcon(26)
        icon.set_augment(r["aug"], self.icons)
        h.addWidget(icon)
        name = Label(r["aug"]["name"], 11, 500, T().text)
        name.setMaximumWidth(150)
        h.addWidget(name, 1)
        badge_host = QWidget()
        badge_host.setFixedWidth(28)
        bl = QHBoxLayout(badge_host)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge = TierBadge(r["tier"], 18)
        bl.addWidget(badge, 0, Qt.AlignmentFlag.AlignCenter)
        h.addWidget(badge_host)
        d = r["delta"]
        dl = Label(f"{d*100:+.1f}" if isinstance(d, (int, float)) else "—", 10, 600,
                   T().accent if isinstance(d, (int, float)) and d > 0 else T().text3, numeric=True)
        dl.setFixedWidth(44)
        dl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(dl)
        for value, color, width in (
            (fmt_pct(r["wr"], 1), wr_color(r["wr"]), 46),
            (fmt_pct(r["pr"], 1), T().text2, 44),
            (fmt_num(r["n"]), T().text3, 58),
        ):
            lb = Label(value, 10, 500, color, numeric=True)
            lb.setFixedWidth(width)
            lb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(lb)
        return w

    def _fill_pairs(self) -> None:
        clear_layout(self.pairs_lay)
        pairs = sorted(self.detail.get("pairs") or [], key=lambda p: (p.get("wr") or 0), reverse=True)[:5]
        if not pairs:
            self.pairs_lay.addWidget(Label("样本不足，暂无组合数据", 9, 400, T().text3))
            return
        for pr in pairs:
            row = QHBoxLayout()
            row.setSpacing(4)
            names = []
            for aid in (pr.get("a") or [])[:2]:
                a = self.ds.aug(aid)
                if not a:
                    continue
                ic = AugIcon(18)
                ic.set_augment(a, self.icons)
                row.addWidget(ic)
                names.append(a["name"])
            txt = Label(" + ".join(names), 10, 400, T().text2)
            txt.setWordWrap(True)
            row.addWidget(txt, 1)
            row.addWidget(Label(fmt_pct(pr.get("wr"), 1), 11, 600, wr_color(pr.get("wr")), numeric=True))
            holder = QWidget()
            holder.setLayout(row)
            self.pairs_lay.addWidget(holder)

    def _col(self, text: str, width: int, right: bool) -> Label:
        lb = Label(text, 9, 400, T().text3)
        if width:
            lb.setFixedWidth(width)
            lb.setAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                            | Qt.AlignmentFlag.AlignVCenter)
        return lb

    # ------------------------------------------------------------ 动效
    def _target_rect(self) -> QRect:
        parent = self.parentWidget()
        if parent is not None:
            center = parent.mapToGlobal(parent.rect().center())
            max_h = max(560, parent.height() - 60)
        else:
            center = self.screen().availableGeometry().center()
            max_h = 760
        w = 1060
        h = min(760, max_h, self.screen().availableGeometry().height() - 40)
        return QRect(center.x() - w // 2, center.y() - h // 2, w, h)

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        if not getattr(self, "_size_locked", False):
            self._size_locked = True
            self.setFixedSize(self.size())

    def show_from(self, source: QWidget) -> None:
        """淡入 + 轻微上浮：尺寸始终固定，不触发布局重排。"""
        target = self._target_rect()
        self.setGeometry(target)
        start_pos = target.topLeft() + QPoint(0, 14)
        self.move(start_pos)
        self.setWindowOpacity(1.0)
        self.show()
        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.setStartValue(start_pos)
        self._anim.setEndValue(target.topLeft())
        self._anim.start()

    def close_animated(self) -> None:
        # 直接关闭：不做缩放，避免缩小时闪出一个空窗口
        self.reject()
