"""游戏内侧栏：键位 + 召唤师技能推荐 + 套路/海克斯数据。

默认只在 InProgress/Reconnect 显示，位置左上；商店在右，海克斯三选一在中，
互不遮挡。面板内容全部来自本地战绩与随包离线数据。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import TIER_COLORS, wr_color
from ...services.builds import recommend_spells
from ...services.dataset import get_dataset
from ...services.playstyles import build_playstyles, champion_augments
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import AugIcon, Avatar, Chip, HLine, Label, T, TierBadge, clear_layout, fmt_pct, toast
from .base import OverlayWindow
from .champselect import CandidateCard, _bench_tier_color, prepare_champ_select

GOLD = "#E7B04A"
TEAL = "#3FC6C0"
TEAL_SOFT = "rgba(63,198,192,0.14)"


def _tag(text: str, key: bool = False) -> QLabel:
    lb = Label(text, 8, 700 if key else 400, GOLD if key else T().text3)
    lb.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    if key:
        lb.setStyleSheet(
            f"color: {GOLD}; border: 1px solid rgba(231,176,74,0.62);"
            " border-radius: 6px; padding: 2px 5px; background: rgba(231,176,74,0.12);"
            " font-size: 8px; font-weight: 700;"
        )
    else:
        lb.setStyleSheet(
            f"color: {T().text3}; border: 1px solid {T().line};"
            f" border-radius: 6px; padding: 2px 5px; background: {T().bg3};"
            " font-size: 8px; font-weight: 400;"
        )
    # QLabel 加 stylesheet 后 sizeHint 不会立刻把 padding/border 算进去，
    # 布局会按旧的窄宽度摆位置；两个标签按旧尺寸相邻、显示时又各自变宽，
    # 结果就是一个被拉出大空格、另一个叠在一起。这里按字宽锁死尺寸。
    fm = QFontMetrics(T().font(8, 700 if key else 400))
    w = max(24, fm.horizontalAdvance(text) + 18)
    lb.setFixedSize(w, 22)
    return lb


class GameSideOverlay(OverlayWindow):
    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "gamepanel")
        self.ds = get_dataset()
        self.icons = get_icons(settings.perf()["icon_download"])
        self.tab = "play"
        self.champ: Optional[Dict[str, Any]] = None
        self._champ_key = -1
        self._style_key: tuple = ()
        self._picked_cache: tuple = ()
        self._playstyles: List[Dict[str, Any]] = []
        self._augs: List[Dict[str, Any]] = []
        self._spell_info: Dict[str, Any] = {"rows": [], "scope": "none", "games": 0}
        self._players: List[Dict[str, Any]] = []
        self._premade_groups: List[Any] = []
        self._team_key: tuple = ()
        self._in_champ = False
        self._in_champ_select = False
        self._select_key: tuple = ()
        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(0)
        self._refit_timer.timeout.connect(self.anchor_panel)

        lay = QVBoxLayout(self)
        self._root_lay = lay
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(5)

        # ---- 键位 + 召唤师技能
        head = QHBoxLayout()
        head.setSpacing(5)
        head.addWidget(Label("键位与召唤师技能", 11, 700, T().text))
        head.addStretch(1)
        self.scope_chip = Chip("本地样本", T().text3, T().bg3, size=7)
        self.scope_chip.setFixedHeight(20)
        head.addWidget(self.scope_chip)
        lay.addLayout(head)

        self.key_lbl = Label("", 10, 700, TEAL)
        lay.addWidget(self.key_lbl)
        self.spell_box = QVBoxLayout()
        self.spell_box.setContentsMargins(0, 0, 0, 0)
        self.spell_box.setSpacing(3)
        lay.addLayout(self.spell_box)
        self.team_row = QWidget()
        self.team_lay = QVBoxLayout(self.team_row)
        self.team_lay.setContentsMargins(0, 2, 0, 2)
        self.team_lay.setSpacing(2)
        self.team_row.hide()
        lay.addWidget(self.team_row)
        lay.addWidget(HLine())

        # 选人阶段把“英雄选择（当前英雄 + 候选/备战席）”合并进同一块面板；
        # 对局中没有选人内容，改用下面简洁的当前英雄头。
        self.select_box = QWidget()
        self.select_lay = QVBoxLayout(self.select_box)
        self.select_lay.setContentsMargins(0, 0, 0, 0)
        self.select_lay.setSpacing(3)
        self.select_box.hide()
        lay.addWidget(self.select_box)

        # ---- 套路与数据
        self.champ_head = QWidget()
        chead = QHBoxLayout(self.champ_head)
        chead.setContentsMargins(0, 0, 0, 0)
        chead.setSpacing(6)
        self.c_avatar = Avatar(28, 8)
        chead.addWidget(self.c_avatar)
        ccol = QVBoxLayout()
        ccol.setSpacing(0)
        self.c_name = Label("-", 11, 700, T().text)
        self.c_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        ccol.addWidget(self.c_name)
        self.c_sub = Label("", 8, 400, T().text3)
        ccol.addWidget(self.c_sub)
        chead.addLayout(ccol, 1)
        self.c_tier = TierBadge("-", 20)
        chead.addWidget(self.c_tier, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.champ_head)

        tabs = QHBoxLayout()
        tabs.setSpacing(5)
        self.tab_play = Chip("套路", TEAL, TEAL_SOFT, size=9)
        self.tab_aug = Chip("海克斯", T().text3, T().bg3, size=9)
        for c in (self.tab_play, self.tab_aug):
            c.setFixedHeight(22)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tab_play.mouseReleaseEvent = lambda e: self._set_tab("play")  # type: ignore[assignment]
        self.tab_aug.mouseReleaseEvent = lambda e: self._set_tab("aug")  # type: ignore[assignment]
        tabs.addWidget(self.tab_play)
        tabs.addWidget(self.tab_aug)
        tabs.addStretch(1)
        lay.addLayout(tabs)

        self.style_box = QVBoxLayout()
        self.style_box.setContentsMargins(0, 0, 0, 0)
        self.style_box.setSpacing(4)
        lay.addLayout(self.style_box)
        # 停靠槽高度=游戏窗口高度；内容不够高时不要把文字均匀拉散，贴顶排。
        lay.addStretch(1)

    def _compact(self) -> bool:
        d = self._dock
        h_thr = 760 if getattr(self, "_in_champ_select", False) else 620
        return bool(d and (d[2] < 270 or d[3] < h_thr))

    def on_dock_changed(self, old, new) -> None:  # noqa: ANN001
        h_thr = 760 if getattr(self, "_in_champ_select", False) else 620
        compact = bool(new and (new[2] < 270 or new[3] < h_thr))
        if hasattr(self, "_root_lay"):
            self._root_lay.setContentsMargins(6 if compact else 10, 6 if compact else 8,
                                               6 if compact else 10, 8 if compact else 10)
            self._root_lay.setSpacing(3 if compact else 5)
        # 宽度/高度变了要按紧凑/普通模式重新生成文字
        self._champ_key = -1
        self._style_key = ()
        self._team_key = ()
        self._select_key = ()

    # ---------------------------------------------------------------- state
    def set_state(self, st: Dict[str, Any], players: Optional[List[Dict[str, Any]]] = None,
                  in_champ: bool = False) -> None:
        cid = int(st.get("champion_id") or 0)
        picked = tuple(int(x) for x in (st.get("picked") or []) if int(x or 0))
        new_ic = bool(in_champ)
        if new_ic != self._in_champ_select:
            self._in_champ_select = new_ic
            self.select_box.setVisible(new_ic)
            self.champ_head.setVisible(not new_ic)
            self._champ_key = -1
            self._style_key = ()
            self._select_key = ()
        if cid != self._champ_key:
            self._champ_key = cid
            self.champ = self.ds.champ(cid) if cid else None
            self._render_spells()
            self._render_champion()
        if new_ic:
            if self._render_select(st):
                self._refit_timer.start(0)
        self._players = list(players or [])
        self._premade_groups = list(st.get("premade_groups") or [])
        tkey = (
            tuple((p.get("name"), p.get("premade"), p.get("summoner_id")) for p in self._players),
            tuple(tuple(int(x) for x in g) for g in self._premade_groups),
        )
        if tkey != self._team_key:
            self._team_key = tkey
            self._render_team()
            self._refit_timer.start(0)
        key = (cid, picked, self.tab)
        if key == self._style_key:
            return
        self._style_key = key
        self._render_style(picked)
        # 切换页签/已选海克斯后内容高度会变，等布局稳定后再收紧窗口；
        # 否则立即 fit 会沿用旧高度把新列表压扁。
        self._refit_timer.start(0)

    def reset(self) -> None:
        self._champ_key = -1
        self._style_key = ()
        self._team_key = ()
        self._select_key = ()

    # ---------------------------------------------------------- 英雄选择（合并）
    def _render_select(self, st: Dict[str, Any]) -> bool:
        compact = self._compact()
        key = (
            int(st.get("champion_id") or 0),
            bool(st.get("pick_locked")),
            tuple(int(x or 0) for x in (st.get("bench") or [])),
            tuple(int(x or 0) for x in (st.get("offer_ids") or [])),
            compact,
        )
        if key == self._select_key:
            return False
        self._select_key = key
        clear_layout(self.select_lay)
        my, bench, recommend, is_bench = prepare_champ_select(self.ds, st)
        self.select_lay.addWidget(Label("英雄选择", 9 if compact else 10, 700, T().text2))
        recommend_id = int(recommend.get("id") or 0) if recommend else 0
        if my:
            recommended_now = recommend_id == int(my.get("id") or 0)
            row = QWidget()
            if recommended_now:
                row.setObjectName("MergedRecommendedRow")
                row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                row.setStyleSheet(
                    "QWidget#MergedRecommendedRow { border: 1px solid #3FC6C0; border-radius: 8px;"
                    " background: rgba(63,198,192,0.10); }"
                )
            rl = QHBoxLayout(row)
            rl.setContentsMargins(4, 3, 4, 3)
            rl.setSpacing(5 if compact else 7)
            av = Avatar(30 if compact else 36, 8 if compact else 9)
            av.set(self.icons.champion(my["id"], 80), my["name"], my.get("tier") or "")
            av.set_ring(None)
            rl.addWidget(av)
            col = QVBoxLayout()
            col.setSpacing(0)
            name_row = QHBoxLayout()
            name_row.setSpacing(4)
            name_row.addWidget(Label(my["name"], 11 if compact else 12, 700,
                                     TEAL if recommended_now else T().text))
            tier_now = str(my.get("tier") or "").strip() or "-"
            name_row.addWidget(TierBadge(tier_now, 14 if compact else 16, color=_bench_tier_color(tier_now)))
            if recommended_now and not compact:
                name_row.addWidget(Chip("首选", TEAL, "rgba(63,198,192,0.16)", size=7))
            name_row.addStretch(1)
            col.addLayout(name_row)
            if compact:
                sub = f"胜率 {fmt_pct(my.get('wr'), 2)}"
            else:
                sub = f"胜率 {fmt_pct(my.get('wr'), 2)} · 选取 {fmt_pct(my.get('pr'), 1)}"
            col.addWidget(Label(sub, 8 if compact else 9, 500, wr_color(my.get("wr"))))
            rl.addLayout(col, 1)
            self.select_lay.addWidget(row)
        else:
            self.select_lay.addWidget(Label("还没选英雄，先看下面候选评级", 9, 400, T().text3))

        by_id = {int(c.get("id") or 0): c for c in bench}
        recommend_row = by_id.get(recommend_id)
        bench.sort(key=lambda c: (0 if c is recommend_row else 1, c.get("wr") is None, -(c.get("wr") or 0)))
        best = None if (my and recommend_row and int(my.get("id") or 0) == int(recommend_row.get("id") or 0)) else recommend_row
        for c in bench[:6]:
            card = CandidateCard(
                c, self.icons, self._choose_champ, primary=(c is best),
                mode="bench" if is_bench else "pick", compact=compact,
            )
            self.select_lay.addWidget(card)
        return True

    def _choose_champ(self, champ: Dict[str, Any], mode: str = "pick") -> None:
        client = self.session.client
        if not client:
            toast("未连接客户端，无法操作")
            return
        cid = int(champ.get("id") or 0)
        if not cid:
            return
        name = champ.get("name") or ""
        if mode == "bench":
            ok, _ = client.bench_swap(cid)
            toast(f"已从备战席换入 {name}，再点锁定" if ok else "换人失败或冷却中，请稍后再试", 2000)
        else:
            ok, _ = client.pick_champion(cid)
            toast(f"已请求锁定 {name}" if ok else "当前没有可提交的选择", 2000)

    def _render_team(self) -> None:
        clear_layout(self.team_lay)
        groups = [set(int(x) for x in g) for g in self._premade_groups if g]
        premade: List[str] = []
        for p in self._players:
            name = str(p.get("name") or "")
            if not name or name.startswith("队友数据加载中"):
                continue
            sid = int(p.get("summoner_id") or 0)
            if p.get("premade") is not None or any(sid and sid in g for g in groups):
                premade.append(name)
        if not premade:
            self.team_row.hide()
            return
        # 玩家 ID 比较长，原来挤在一行 8px 胶囊里看不清；改成每行一个，
        # 11px 名字 + 金色圆点；窄侧栏自动收一点（10px、去掉行尾开黑胶囊）。
        compact = self._compact()
        self.team_lay.addWidget(Label(f"开黑队友 · {len(premade)} 人", 8 if compact else 9, 700, GOLD))
        limit = 3 if compact else 4
        for name in premade[:limit]:
            row = QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            row.addWidget(Label("●", 8 if compact else 9, 700, GOLD))
            nm = Label(name, 10 if compact else 11, 600, T().text)
            nm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            row.addWidget(nm, 1)
            if not compact:
                row.addWidget(Chip("开黑", GOLD, "rgba(231,176,74,0.14)", size=8))
            self.team_lay.addLayout(row)
        if len(premade) > limit:
            self.team_lay.addWidget(Label(f"另有 {len(premade) - limit} 位开黑队友", 8, 400, T().text3))
        self.team_row.show()

    def _set_tab(self, tab: str) -> None:
        if tab == self.tab:
            return
        self.tab = tab
        self._style_key = ()
        self._render_style(self._picked_cache)
        self._refit_timer.start(0)

    def _render_tabs(self) -> None:
        active, idle = TEAL, T().text3
        self.tab_play.set_style(f"套路 {len(self._playstyles)}", active if self.tab == "play" else idle,
                                TEAL_SOFT if self.tab == "play" else T().bg3)
        self.tab_aug.set_style("海克斯", active if self.tab == "aug" else idle,
                               TEAL_SOFT if self.tab == "aug" else T().bg3)

    def _render_spells(self) -> None:
        clear_layout(self.spell_box)
        champ = self.champ or {}
        main_key = str(self.s.flash.main_key or "D").upper()
        other_key = "F" if main_key == "D" else "D"
        secondary = "雪球" if str(champ.get("rangeType") or "") == "melee" else "疾跑"
        self.key_lbl.setText(f"{main_key} 闪现   ·   {other_key} {secondary}")

        compact = self._compact()
        info = recommend_spells(int(champ.get("id") or 0) or None, 2 if compact else 3, champ)
        self._spell_info = info
        scope = info.get("scope")
        self.scope_chip.setVisible(not compact)
        if scope == "champion":
            self.scope_chip.set_style(f"本英雄样本 {info.get('games', 0)}", T().text3, T().bg3)
        elif scope == "all":
            self.scope_chip.set_style(f"全对局样本 {info.get('games', 0)}", T().text3, T().bg3)
        else:
            self.scope_chip.set_style("通用推荐", T().text3, T().bg3)

        for i, row in enumerate(info.get("rows") or []):
            self.spell_box.addWidget(self._spell_row(row, first=i == 0, compact=compact))

    def _spell_row(self, row: Dict[str, Any], first: bool = False, compact: bool = False) -> QWidget:
        w = QWidget()
        if first:
            w.setObjectName("SpellFirst")
            w.setStyleSheet(
                "QWidget#SpellFirst { border: 1px solid rgba(63,198,192,0.55); border-radius: 7px;"
                " background: rgba(63,198,192,0.09); }"
            )
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4 if compact else 6, 2 if compact else 3, 4 if compact else 6, 2 if compact else 3)
        lay.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(4)
        top.addWidget(Label(str(row.get("label") or ""), 9 if compact else 10, 700 if first else 500,
                            TEAL if first else T().text3))
        if first and not compact:
            top.addWidget(Chip("推荐", TEAL, TEAL_SOFT, size=7))
        top.addStretch(1)
        lay.addLayout(top)
        if row.get("wr") is None:
            metrics = "样本不足，按定位给通用组合" if compact else "本地样本不足，先按英雄定位给通用组合"
            color = T().text3
        else:
            if compact:
                # 窄栏也要完整显示“胜率/选取/收益率”和百分号，宁可换成两行也不缩写成“益”
                metrics = (
                    f"胜率 {float(row.get('wr')) * 100:.1f}% · 选取 {float(row.get('pr') or 0) * 100:.1f}%\n"
                    f"收益率 {float(row.get('ret') or 0) * 100:+.1f}%"
                )
            else:
                metrics = (
                    f"胜率 {fmt_pct(row.get('wr'), 1)}  ·  选取 {fmt_pct(row.get('pr'), 1)}"
                    f"  ·  收益率 {float(row.get('ret') or 0) * 100:+.1f}%"
                )
            # 首选亮色（白/浅青），其余灰字，避免所有推荐项看起来一样重。
            color = T().text if first else T().text3
        lb = Label(metrics, 8, 500 if first else 400, color)
        lb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        lay.addWidget(lb)
        return w

    def _render_champion(self) -> None:
        champ = self.champ or {}
        cid = int(champ.get("id") or 0)
        if not cid:
            self.c_name.setText("等待英雄数据")
            self.c_sub.setText("")
            self.c_tier.set_tier("-")
            self.c_avatar.set(None, "?", "")
            return
        self.c_avatar.set(self.icons.champion(cid, 60), champ.get("name") or "?", champ.get("tier") or "")
        self.c_name.setText(str(champ.get("name") or "-"))
        if self._compact():
            self.c_sub.setText(f"胜率 {fmt_pct(champ.get('wr'), 1)} · #{champ.get('rank') or '-'}")
        else:
            self.c_sub.setText(
                f"胜率 {fmt_pct(champ.get('wr'), 1)} · 第 {champ.get('rank') or '-'} 名"
            )
        self.c_tier.set_tier(champ.get("tier") or "-")

    def _render_style(self, picked: tuple) -> None:
        self._picked_cache = picked
        cid = int((self.champ or {}).get("id") or 0)
        clear_layout(self.style_box)
        if not cid:
            self.style_box.addWidget(Label("选到英雄后显示套路与海克斯", 9, 400, T().text3))
            return
        compact = self._compact()
        self._playstyles = build_playstyles(self.ds, cid, list(picked), 3 if compact else 4)
        self._augs = champion_augments(self.ds, cid, 4 if compact else 6)
        self._render_tabs()
        if self.tab == "play":
            if not self._playstyles:
                self.style_box.addWidget(Label("样本不足，暂无套路数据", 9, 400, T().text3))
            for ps in self._playstyles:
                self.style_box.addWidget(self._playstyle_row(ps))
        else:
            if not self._augs:
                self.style_box.addWidget(Label("样本不足，暂无海克斯数据", 9, 400, T().text3))
            for i, a in enumerate(self._augs):
                self.style_box.addWidget(self._augment_row(a, key=(i == 0)))

    def _playstyle_row(self, ps: Dict[str, Any]) -> QWidget:
        w = QWidget()
        picked = bool(ps.get("picked"))
        compact = self._compact()
        if picked:
            w.setObjectName("PlayPicked")
            w.setStyleSheet(
                "QWidget#PlayPicked { border: 1px solid rgba(231,176,74,0.45); border-radius: 8px;"
                " background: rgba(231,176,74,0.06); }"
            )
        lay = QVBoxLayout(w)
        lay.setContentsMargins(5 if compact else 7, 4 if compact else 5, 5 if compact else 7, 4 if compact else 5)
        lay.setSpacing(2 if compact else 3)
        head = QHBoxLayout()
        head.setSpacing(4)
        title_text = str(ps.get("key_name") or ps.get("title") or "") if compact else str(ps.get("title") or "")
        title = Label(title_text, 9 if compact else 10, 700, T().text)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        head.addWidget(title, 1)
        if not compact:
            if picked:
                head.addWidget(Chip("已选", GOLD, "rgba(231,176,74,0.16)", size=7))
            else:
                head.addWidget(Chip("局内推荐", TEAL, TEAL_SOFT, size=7))
        lay.addLayout(head)
        if compact:
            # 窄栏放不下两个并排胶囊，改成一枚一行，长海克斯名不再被截断。
            tags = QVBoxLayout()
            tags.setContentsMargins(0, 0, 0, 0)
            tags.setSpacing(2)
            for a in ps.get("augs") or []:
                box = QHBoxLayout()
                box.setContentsMargins(0, 0, 0, 0)
                box.setSpacing(3)
                box.addWidget(_tag(("★ " if a.get("key") else "") + str(a.get("name") or ""), bool(a.get("key"))))
                box.addStretch(1)
                tags.addLayout(box)
            lay.addLayout(tags)
        else:
            tags = QHBoxLayout()
            tags.setSpacing(4)
            for a in ps.get("augs") or []:
                tags.addWidget(_tag(("★ " if a.get("key") else "") + str(a.get("name") or ""), bool(a.get("key"))))
            tags.addStretch(1)
            lay.addLayout(tags)
        # 多套流派的核心装几乎完全一样（如图里全是 收集者/狂妄/死亡之舞），
        # 每行重复展示既占空间又没有区分度，按需求从套路卡片里去掉装备行。
        return w

    def _augment_row(self, a: Dict[str, Any], key: bool = False) -> QWidget:
        w = QWidget()
        compact = self._compact()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(3 if compact else 4, 2, 3 if compact else 4, 2)
        lay.setSpacing(4 if compact else 6)
        ic = AugIcon(22 if compact else 24)
        ic.set_augment(a, self.icons)
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        nm = Label(str(a.get("name") or ""), 8 if compact else 9, 700 if key else 600, GOLD if key else T().text2)
        nm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        col.addWidget(nm)
        if compact:
            sub = f"胜 {fmt_pct(a.get('wr'), 1)}"
            if a.get("tier"):
                sub += f" · {a.get('tier')}"
            if a.get("rank"):
                sub += f" · #{a.get('rank')}"
        else:
            sub = f"胜率 {fmt_pct(a.get('wr'), 1)}"
            if a.get("tier"):
                sub += f" · {a.get('tier')}"
            if a.get("rank"):
                sub += f" · 第 {a.get('rank')} 关键"
        col.addWidget(Label(sub, 8, 400, T().text3))
        lay.addLayout(col, 1)
        return w

    # ---------------------------------------------------------------- anchor
    def _apply_width(self) -> None:
        sw = self.screen_rect()[2]
        w = max(300, min(390, int(sw * 0.235)))
        self.setFixedWidth(w)

    def anchor_panel(self, in_champ: Optional[bool] = None) -> None:
        if in_champ is not None:
            self._in_champ = bool(in_champ)
        self._apply_width()
        for sub in (self.spell_box, self.style_box):
            try:
                sub.invalidate()
                sub.activate()
            except Exception:  # noqa: BLE001
                pass
        lay = self.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        # 选人阶段选人浮层贴左（宽度=屏宽*0.205*缩放，x=0.008），侧栏放到它右边；
        # 对局中左侧没有选人浮层，直接贴左。按缩放后的实际宽度算，避免高缩放重叠。
        if self._in_champ:
            sw = max(1, self.screen_rect()[2])
            scale = self.s.overlay.scale / 100.0
            x_frac = 0.008 + 0.205 * scale + 14.0 / sw
        else:
            x_frac = 0.008
        self.anchor(x_frac, 0.10, 0.235, 0.0)
        self.fit_content(0.82, 180)
        self.reposition()

    def show_overlay(self) -> None:
        self.set_click_through(False)
        super().show_overlay()
