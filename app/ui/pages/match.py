"""对局页：双方十人的段位、胜率、KDA、近期战绩与预组队标识。"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import wr_color
from ...services.dataset import get_dataset
from ...services.history import RatingService, get_history, tier_of
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import (
    Avatar, Chip, HLine, Label, PageHeader, Panel, RateBar, ResponsiveRow, ScrollPage, T,
    fmt_num, fmt_pct,
)

PREPADE_COLORS = ["#4C9EEB", "#E5B053", "#C084FC", "#3FBF8F"]


@dataclass
class PlayerRow:
    name: str
    champion_id: int
    rating: float
    wr: float
    kda: float
    recent: List[bool] = field(default_factory=list)
    premade: Optional[int] = None
    is_me: bool = False
    demo: bool = True
    tags: List[tuple] = field(default_factory=list)

    @property
    def tier(self) -> str:
        return tier_of(self.rating)[0]

    @property
    def tier_color(self) -> str:
        return tier_of(self.rating)[1]


def demo_players(champion_ids: List[int], me_champion: int = 0) -> List[PlayerRow]:
    ds = get_dataset()
    rnd = random.Random(20261201 + (me_champion or 0))
    pool = [c for c in ds.champions if c.get("rank")][:80] or ds.champions
    names = ["TopPlayer", "打野怪", "中单法王", "ADC狂魔", "辅助小天使",
             "对面一哥", "对面打野", "对面中单", "对面射手", "对面辅助"]
    rows: List[PlayerRow] = []
    used = set()
    for i, nm in enumerate(names):
        cid = champion_ids[i] if i < len(champion_ids) and champion_ids[i] else rnd.choice(pool)["id"]
        if cid in used:
            cid = rnd.choice(pool)["id"]
        used.add(cid)
        rows.append(
            PlayerRow(
                name=nm if i != 0 else (get_history().players.get("我", {}).get("name") or "我"),
                champion_id=cid,
                rating=rnd.randint(1050, 2050),
                wr=rnd.uniform(0.44, 0.62),
                kda=rnd.uniform(1.6, 5.2),
                recent=[rnd.random() < 0.52 for _ in range(5)],
                premade=(0 if i in (0, 2, 3) else None),  # 0/2/3 号位示意为三排
                is_me=(i == 0),
                demo=True,
            )
        )
    return rows


class PlayerCell(QWidget):
    def __init__(self, row: PlayerRow, icons, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.row = row
        self.setFixedHeight(56)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(10)
        av = Avatar(38, 10)
        av.set(icons.champion(row.champion_id, 80), (get_dataset().champ(row.champion_id) or {}).get("name", "?"), "")
        if row.premade is not None:
            av.set_ring(PREPADE_COLORS[row.premade % len(PREPADE_COLORS)])
        lay.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(6)
        nm = row.name + ("（我）" if row.is_me else "")
        top.addWidget(Label(nm, 11, 600, T().text))
        if row.premade is not None:
            c = Chip("小队", PREPADE_COLORS[row.premade % len(PREPADE_COLORS)], T().bg3, size=8)
            top.addWidget(c)
        for text, color in row.tags[:3]:
            top.addWidget(Chip(text, color, T().bg3, size=8))
        top.addStretch(1)
        top.addWidget(Chip(row.tier, row.tier_color, T().bg3, size=8))
        col.addLayout(top)
        champ = get_dataset().champ(row.champion_id)
        sub = QHBoxLayout()
        sub.setSpacing(8)
        sub.addWidget(Label(champ["name"] if champ else "-", 9, 400, T().text3))
        sub.addWidget(Label(f"KDA {row.kda:.2f}", 9, 400, T().text3, numeric=True))
        sub.addStretch(1)
        for w in row.recent:
            d = QWidget()
            d.setFixedSize(9, 9)
            d.setStyleSheet(f"background: {'#E4572E' if w else '#3E9C8F'}; border-radius: 4px;")
            sub.addWidget(d)
        col.addLayout(sub)
        lay.addLayout(col, 1)
        wr = Label(fmt_pct(row.wr, 1), 11, 600, wr_color(row.wr), numeric=True)
        wr.setFixedWidth(44)
        wr.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(wr)


class MatchPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.ds = get_dataset()
        self.icons = get_icons(settings.perf()["icon_download"])
        self.rating = RatingService(get_history())
        self._last_key = ""
        self._build()
        self._render(None)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = PageHeader("对局", "双方十人 · 段位 · 胜率 · KDA · 预组队标识", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        self.phase_chip = Chip("未连接", T().text3, T().bg3, size=10)
        head.add_action(self.phase_chip)
        root.addWidget(head)

        scroll = ScrollPage(margins=24)
        body = scroll.body
        root.addWidget(scroll, 1)

        self.summary = Panel(padding=16, radius=14, spacing=8)
        body.addWidget(self.summary)

        self.ally = Panel(padding=16, radius=14, spacing=2)
        self.enemy = Panel(padding=16, radius=14, spacing=2)
        self.row_teams = ResponsiveRow(self.ally, self.enemy, ratio=(1, 1), breakpoint=700)
        body.addWidget(self.row_teams)

        self.legend = Panel(padding=16, radius=14, spacing=6)
        body.addWidget(self.legend)
        body.addStretch(1)

    # ---------------------------------------------------------- 渲染
    def _render(self, st: Optional[Dict[str, Any]]) -> None:
        self._clear(self.summary)
        self._clear(self.ally)
        self._clear(self.enemy)
        self._clear(self.legend)

        connected = bool(st and st.get("connected"))
        my_team = (st or {}).get("my_team") or []
        their = (st or {}).get("their_team") or []
        phase = (st or {}).get("phase") or ""
        has_live = bool(my_team or their) and phase in ("ChampSelect", "GameStart", "InProgress", "Reconnect")
        if not connected or not has_live:
            from ..widgets import EmptyState

            self.summary.box.addWidget(EmptyState(
                "开启游戏后显示对局详情",
                "进入选人阶段或对局后，这里会显示双方十人阵容、段位、胜率、近 5 场、"
                "预组队标识和装备；没有进入对局时不生成演示数据。",
            ))
            self.row_teams.setVisible(False)
            self.legend.setVisible(False)
            self.summary.setVisible(True)
            return
        self.row_teams.setVisible(True)
        self.legend.setVisible(True)
        my_champ = (st or {}).get("champion_id") or 0

        champ_ids = [p.get("champion") for p in my_team][:5]
        if not any(champ_ids) and not any(their):
            from ..widgets import EmptyState

            self.summary.box.addWidget(EmptyState("正在同步阵容", "客户端已经进入对局，但阵容还没返回；稍等或刷新。"))
            self.row_teams.setVisible(False)
            self.legend.setVisible(False)
            return
        else:
            rows = demo_players(champ_ids + list(their), my_champ)
            ally_rows, enemy_rows = rows[:5], rows[5:]
            for i, p in enumerate(my_team[:5]):
                ally_rows[i].name = p.get("name") or ally_rows[i].name
                ally_rows[i].champion_id = p.get("champion") or ally_rows[i].champion_id
                ally_rows[i].is_me = bool(p.get("is_local"))
            demo = False

        self._annotate(ally_rows)
        avg_ally = sum(r.wr for r in ally_rows) / max(1, len(ally_rows))
        avg_enemy = sum(r.wr for r in enemy_rows) / max(1, len(enemy_rows))

        h = QHBoxLayout()
        h.setSpacing(18)
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(Label("本局双方实力对比", 14, 600))
        title.addWidget(Label("段位与近期战绩来自本地估算/演示数据；接入客户端后以官方接口为准", 9, 400, T().text3))
        h.addLayout(title, 1)
        h.addWidget(Chip("演示数据" if demo else "官方接口", T().text3, T().bg3, size=9))
        self.summary.box.addLayout(h)
        self.summary.box.addWidget(HLine())

        grid = QGridLayout()
        grid.setSpacing(12)
        for i, (label, val, other) in enumerate((("我方平均胜率", avg_ally, avg_enemy), ("敌方平均胜率", avg_enemy, avg_ally))):
            box = QVBoxLayout()
            box.setSpacing(4)
            top = QHBoxLayout()
            top.addWidget(Label(label, 10, 400, T().text3))
            top.addStretch(1)
            top.addWidget(Label(fmt_pct(val, 1), 16, 600, wr_color(val), numeric=True))
            box.addLayout(top)
            box.addWidget(RateBar(val, 4, lo=0.42, hi=0.62))
            grid.addLayout(box, 0, i)
        self.summary.box.addLayout(grid)

        self._team_panel(self.ally, "我方", ally_rows, "#3FBF8F")
        self._team_panel(self.enemy, "敌方", enemy_rows, "#E4572E")

        self.legend.box.addWidget(Label("标识说明", 12, 600))
        row = QHBoxLayout()
        row.setSpacing(18)
        for txt in ("同一小队用同色描边 +「小队」标签", "近 5 场：红=胜 · 青=负", "KDA 取近期平均"):
            row.addWidget(Label("· " + txt, 9, 400, T().text3))
        row.addStretch(1)
        self.legend.box.addLayout(row)

    def _team_panel(self, panel: Panel, title: str, rows: List[PlayerRow], color: str) -> None:
        head = QHBoxLayout()
        head.setSpacing(8)
        bar = QWidget()
        bar.setFixedSize(3, 14)
        bar.setStyleSheet(f"background: {color}; border-radius: 1.5px;")
        head.addWidget(bar)
        head.addWidget(Label(title, 13, 600))
        head.addStretch(1)
        avg = sum(r.wr for r in rows) / max(1, len(rows))
        head.addWidget(Label(f"平均 {fmt_pct(avg, 1)}", 9, 500, T().text3, numeric=True))
        panel.box.addLayout(head)
        panel.box.addSpacing(4)
        for r in rows:
            panel.box.addWidget(PlayerCell(r, self.icons))
        panel.box.addStretch(1)

    def _annotate(self, rows: List["PlayerRow"]) -> None:
        """根据本地对局档案标注：开黑 / 上局队友 / 上局对手 / 遇到过。"""
        store = get_history()
        profiles = store.profiles()
        for row in rows:
            tags = []
            if row.is_me:
                row.tags = tags
                continue
            name = row.name
            prof = None
            for k, v in profiles.items():
                if v.get("name") == name:
                    prof = v
                    break
            if prof:
                if prof.get("same_team", 0) >= 2:
                    tags.append(("开黑", PREPADE_COLORS[0]))
                if prof.get("last_team") == 1:
                    tags.append(("上局队友", T().accent))
                elif prof.get("last_team") == 2:
                    tags.append(("上局对手", "#BE5545"))
                elif prof.get("games", 0) >= 1:
                    tags.append(("遇到过", T().text3))
                row.wr = prof.get("winrate")
                row.kda = prof.get("kda") or row.kda
            row.tags = tags

    @staticmethod
    def _clear(panel: Panel) -> None:
        from ..widgets import clear_layout

        clear_layout(panel.box)

    # ---------------------------------------------------------- 状态
    def on_state(self, st: Dict[str, Any]) -> None:
        from ...services.session import PHASE_CN

        phase = st.get("phase") or ""
        self.phase_chip.setText(PHASE_CN.get(phase, phase) if st.get("connected") else "未连接")
        key = f"{phase}|{st.get('champion_id')}|{len(st.get('my_team') or [])}|{len(st.get('their_team') or [])}"
        if key != self._last_key:
            self._last_key = key
            self._render(st)
