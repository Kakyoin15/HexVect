"""选人阶段浮层：左侧竖排候选英雄 + 队友概览，克制不遮挡。"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import wr_color
from ...services.dataset import get_dataset
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import Avatar, Chip, HLine, Label, T, TierBadge, clear_layout, fmt_pct, toast
from .base import OverlayWindow

PREPADE_COLORS = ["#4C9EEB", "#E5B053", "#C084FC", "#3FBF8F"]
GOLD = "#E7B04A"


def _wr_font(wr) -> str:
    """胜率字体：只有超过 55% 才用金色，其他一律普通文字色。"""
    return GOLD if isinstance(wr, (int, float)) and wr >= 0.55 else T().text2


def _bench_tier_color(tier) -> str:
    """备战席强度：S 黄色、A 金色高亮，B/C/D 一律灰色。"""
    t = str(tier or "").upper()
    if t in ("S", "S+"):
        return "#FFD54A"
    if t == "A":
        return "#E7B04A"
    return "#8A93A3"


class CandidateCard(QWidget):
    def __init__(self, champ: Dict[str, Any], icons, onclick, parent: Optional[QWidget] = None,
                 primary: bool = False, mode: str = "pick") -> None:
        super().__init__(parent)
        self.champ = champ
        self.hover = False
        self.primary = primary
        self.mode = mode
        self.setFixedHeight(50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._onclick = onclick
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(8)
        av = Avatar(34, 9)
        av.set(icons.champion(champ["id"], 70), champ["name"], champ.get("tier") or "")
        lay.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(5)
        top.addWidget(Label(champ["name"], 11, 600,
                            GOLD if (primary or _wr_font(champ.get("wr")) == GOLD) else T().text2))
        top.addWidget(TierBadge(champ.get("tier") or "-", 15, color=_bench_tier_color(champ.get("tier"))))
        if primary:
            top.addWidget(Chip("首选", "#E7B04A", "rgba(231,176,74,0.16)", size=7))
        top.addStretch(1)
        col.addLayout(top)
        sub = QHBoxLayout()
        sub.setSpacing(6)
        sub.addWidget(Label(f"#{champ.get('rank') or '-'}", 8, 500, T().text3, numeric=True))
        sub.addWidget(Label(f"胜率 {fmt_pct(champ.get('wr'), 2)}", 9, 500, _wr_font(champ.get("wr"))))
        sub.addStretch(1)
        sub.addWidget(Label(f"选取 {fmt_pct(champ.get('pr'), 1)}", 8, 400, T().text3, numeric=True))
        col.addLayout(sub)
        lay.addLayout(col, 1)

    def enterEvent(self, e):  # noqa: ANN001
        # 不跟随鼠标重绘：选人浮层是 translucent 置顶窗口，
        # 鼠标划过时重绘整张卡会让金框在 DWM 合成层里闪烁。
        pass

    def leaveEvent(self, e):  # noqa: ANN001
        pass

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self._onclick(self.champ, self.mode)

    def paintEvent(self, e):  # noqa: ANN001
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.primary:
            gold = QColor("#E7B04A")
            bg = QColor(gold)
            bg.setAlpha(22)
            p.setPen(QPen(gold, 1.3))
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 9, 9)

        p.end()


class ChampSelectOverlay(OverlayWindow):
    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "champselect")
        self.ds = get_dataset()
        self.icons = get_icons(settings.perf()["icon_download"])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(Label("英雄选择", 11, 700, T().text))
        self.phase = Chip("等待", T().text3, T().bg3, size=8)
        head.addWidget(self.phase)
        head.addStretch(1)
        lay.addLayout(head)
        lay.addWidget(HLine())

        self.my_box = QWidget()
        self.my_lay = QVBoxLayout(self.my_box)
        self.my_lay.setContentsMargins(0, 0, 0, 0)
        self.my_lay.setSpacing(4)
        lay.addWidget(self.my_box)

        self.list_box = QWidget()
        self.list_lay = QVBoxLayout(self.list_box)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(1)
        lay.addWidget(self.list_box)

        lay.addWidget(HLine())
        self.team_head = QWidget()
        team_head = QHBoxLayout(self.team_head)
        team_head.setContentsMargins(0, 0, 0, 0)
        team_head.setSpacing(4)
        team_head.addWidget(Label("队友", 9, 600, T().text3))
        team_head.addStretch(1)
        lay.addWidget(self.team_head)
        self.team_box = QWidget()
        self.team_lay = QVBoxLayout(self.team_box)
        self.team_lay.setContentsMargins(0, 0, 0, 0)
        self.team_lay.setSpacing(0)
        lay.addWidget(self.team_box)
        lay.addStretch(1)

    # ---------------------------------------------------------- 数据
    def set_state(self, st: Dict[str, Any], players: Optional[List[Dict[str, Any]]] = None) -> None:
        my = self.ds.champ(st.get("champion_id") or 0)
        self.phase.set_style("选人中", T().accent, "rgba(37,200,192,0.14)")
        render_key = (
            int(st.get("champion_id") or 0),
            bool(st.get("pick_locked")),
            tuple(sorted({int(x or 0) for x in (st.get("bench") or [])})),
            tuple(sorted({int(x or 0) for x in (st.get("offer_ids") or [])})),
            tuple(tuple(sorted(int(x) for x in g)) for g in (st.get("premade_groups") or [])),
            tuple((p.get("name"), p.get("wr"), p.get("premade")) for p in (players or [])),
        )
        if render_key == getattr(self, "_render_key", None):
            return
        self._render_key = render_key
        try:
            from ...core import paths

            with open(paths.log_path(), "a", encoding="utf-8") as f:
                f.write(
                    f"[champ-state] champ={int(st.get('champion_id') or 0)} "
                    f"locked={int(bool(st.get('pick_locked')))} "
                    f"bench={len(st.get('bench') or [])} "
                    f"offers={len(st.get('offer_ids') or [])} "
                    f"bench_ids={list(st.get('bench') or [])[:8]} "
                    f"offer_ids={list(st.get('offer_ids') or [])[:8]} "
                    f"players={len(players or [])}\n"
                )
        except Exception:  # noqa: BLE001
            pass
        # 候选池 / 当前英雄一起按「强度档位优先、胜率其次」推荐；
        # 选中后当前英雄也参与比较，所以推荐会跟着选中的英雄一起上移，而不是在剩余人里重选。
        bench_ids = list(st.get("bench") or [])
        client_bench = [c for c in (self.ds.champ(cid) for cid in bench_ids) if c]
        offer_bench = [c for c in (self.ds.champ(cid) for cid in (st.get("offer_ids") or [])) if c]
        # 大卡上的三个候选优先；bench 里可能包含备战席/重随池的英雄（例如没出现在卡面上的凯尔），
        # 不能拿来当“本局可选英雄”推荐。
        if my:
            # 已选英雄后，备战席才是玩家真正能换的英雄；把当前卡面的候选也并进来去重
            bench = []
            seen_ids = set()
            for c in client_bench + offer_bench:
                cid = int(c.get("id") or 0)
                if cid and cid not in seen_ids:
                    seen_ids.add(cid)
                    bench.append(c)
        else:
            # 未选英雄：卡面 OCR 优先；OCR 只读到 1 张时，用客户端候选补齐到
            # 至少 2 张（ARAM 每轮至少 2 张卡）。客户端候选只接受 2~3 个，
            # 超过 3 个通常是备战席/重随池，不拿来补，避免出现卡面没有的英雄。
            bench = []
            seen_ids = set()
            for c in offer_bench:
                cid = int(c.get("id") or 0)
                if cid and cid not in seen_ids:
                    seen_ids.add(cid)
                    bench.append(c)
            target = 3 if 2 <= len(client_bench) <= 3 else len(offer_bench)
            if 1 <= len(bench) < target and 2 <= len(client_bench) <= 3:
                for c in client_bench:
                    if len(bench) >= target:
                        break
                    cid = int(c.get("id") or 0)
                    if cid and cid not in seen_ids:
                        seen_ids.add(cid)
                        bench.append(c)
            elif not bench:
                # ARAM 备战席最多 5 个英雄；没有卡面 OCR 时把 5 个都列出来。
                bench = list(client_bench)[:5]
        if not bench and my and getattr(self, "_last_bench", None):
            # 鼠标经过卡面/OCR 单帧空读：短暂沿用上一组候选，避免推荐框闪一下消失
            if time.monotonic() - getattr(self, "_last_bench_ts", 0.0) < 1.2:
                bench = list(self._last_bench)
        # 只有“已锁定”之后候选行才是备战席换人；未锁定时点击候选卡是选英雄/锁定，
        # 旧逻辑把选人前也当成 bench，点浮层卡会走 bench_swap 而失败。
        is_bench = bool(bench) and bool(my) and bool(st.get("pick_locked"))
        # 当前英雄不要重复出现在候选行里（客户端偶尔会把已选英雄也留在 bench）
        if my:
            bench = [c for c in bench if int(c.get("id") or 0) != int(my.get("id") or 0)]
        all_options = []
        seen_ids = set()
        for c in ([my] if my else []) + bench:
            cid = int(c.get("id") or 0)
            if cid and cid not in seen_ids:
                seen_ids.add(cid)
                all_options.append(c)
        recommend = max(
            all_options,
            key=lambda c: ({"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(str(c.get("tier") or "-").upper()[:1], 0),
                           c.get("wr") or 0),
            default=None,
        )
        self._recommend_id = int(recommend.get("id") or 0) if recommend else 0
        if bench:
            self._last_bench = list(bench)
            self._last_bench_ts = time.monotonic()
        clear_layout(self.my_lay)
        if not my:
            hint = QWidget()
            hl = QHBoxLayout(hint)
            hl.setContentsMargins(2, 2, 2, 4)
            hl.setSpacing(6)
            hl.addWidget(Label("还没选英雄", 11, 600, T().text2))
            hl.addWidget(Chip("先看候选评级，别错过 S 档", T().text3, T().bg3, size=8))
            hl.addStretch(1)
            self.my_lay.addWidget(hint)
        if my:
            row = QWidget()
            # 顶部当前英雄行是重点信息，任何情况下都不允许被压成一条边框。
            row.setMinimumHeight(46)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(2, 2, 2, 4)
            rl.setSpacing(8)
            av = Avatar(40, 10)
            av.set(self.icons.champion(my["id"], 80), my["name"], my.get("tier") or "")
            recommended_now = bool(self._recommend_id) and int(my.get("id") or 0) == int(self._recommend_id)
            # 金色只保留最外层推荐框，头像不套任何金色描边
            av.set_ring(None)
            rl.addWidget(av)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(Label(my["name"], 13, 700,
                                 GOLD if (recommended_now or _wr_font(my.get("wr")) == GOLD) else T().text2))
            col.addWidget(Label(f"胜率 {fmt_pct(my.get('wr'), 2)} · 选取 {fmt_pct(my.get('pr'), 1)}", 9, 500, _wr_font(my.get("wr"))))
            rl.addLayout(col, 1)
            rl.addWidget(TierBadge(my.get("tier") or "-", 22, color=_bench_tier_color(my.get("tier"))))
            if recommended_now:
                rl.addWidget(Chip("首选推荐", "#E7B04A", "rgba(231,176,74,0.16)", size=8))
                row.setObjectName("RecommendedRow")
                row.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
                row.setStyleSheet(
                    "QWidget#RecommendedRow { border: 1px solid #E7B04A; border-radius: 8px;"
                    " background: rgba(231,176,74,0.10); }"
                )
            self.my_lay.addWidget(row)
            hint = QHBoxLayout()
            hint.setContentsMargins(2, 0, 2, 2)
            hint.setSpacing(5)
            main_key = self.s.flash.main_key.upper()
            other = "雪球" if my.get("rangeType") == "melee" else "疾跑"
            hint.addWidget(Chip(f"建议：{main_key}闪 + {other}", T().text2, T().bg3, size=8))
            if my.get("rangeType") == "melee":
                hint.addWidget(Chip("近战", T().text3, T().bg3, size=8))
            else:
                hint.addWidget(Chip("远程", T().text3, T().bg3, size=8))
            hint.addStretch(1)
            self.my_lay.addLayout(hint)

        clear_layout(self.list_lay)
        by_id = {int(c.get("id") or 0): c for c in bench}
        recommend_row = by_id.get(int(getattr(self, "_recommend_id", 0) or 0))
        bench.sort(key=lambda c: (0 if c is recommend_row else 1,
                                  c.get("wr") is None, -(c.get("wr") or 0)))
        # 推荐如果是当前英雄，金框只留在顶部当前英雄，不再给候选行重复一个金框
        best = None if (my and recommend_row and int(my.get("id") or 0) == int(recommend_row.get("id") or 0)) else recommend_row
        if not bench:
            tip = Label("等待客户端返回可选英雄…" if self.session.client else "客户端未连接，读不到候选英雄",
                        9, 400, T().text3)
            tip.setWordWrap(True)
            self.list_lay.addWidget(tip)
        for c in bench[:5]:
            card = CandidateCard(c, self.icons, self._choose, primary=(c is best), mode="bench" if is_bench else "pick")
            self.list_lay.addWidget(card)

        clear_layout(self.team_lay)
        rows = players or []
        # 队友名还没加载时不要塞一排“队友1/等待客户端”占位，整块先隐藏；
        # 名字/数据到了再显示，避免选人浮层看起来像半截残页。
        rows = [
            p for p in rows
            if p.get("name") and not str(p.get("name")).startswith("队友数据加载中")
        ]
        has_team = bool(rows)
        self.team_head.setVisible(has_team)
        self.team_box.setVisible(has_team)
        if has_team:
            groups = [
                {int(x) for x in g}
                for g in (st.get("premade_groups") or [])
                if g
            ]
            used: set = set()

            def add_row(p: Dict[str, Any]) -> None:
                sid = int(p.get("summoner_id") or 0)
                if sid and sid in used:
                    return
                if sid:
                    used.add(sid)
                self.team_lay.addWidget(self._team_row(p))

            for p in rows[:4]:
                sid = int(p.get("summoner_id") or 0)
                grp = next((g for g in groups if sid and sid in g and len(g) >= 2), None)
                if grp and not (grp & used):
                    # 近期战绩共同出现 >=2 局的队友：明显金框 + “开黑”标题
                    box = QWidget()
                    box.setObjectName("PremadeGroup")
                    box.setStyleSheet(
                        "QWidget#PremadeGroup { border: 1px solid #E7B04A; border-radius: 8px;"
                        " background: rgba(231,176,74,0.08); }"
                    )
                    bl = QVBoxLayout(box)
                    bl.setContentsMargins(4, 3, 4, 3)
                    bl.setSpacing(0)
                    head = QHBoxLayout()
                    head.setContentsMargins(2, 0, 2, 2)
                    head.setSpacing(4)
                    head.addWidget(Label("开黑", 9, 700, "#E7B04A"))
                    head.addWidget(Label(f"{len(grp)} 人", 8, 400, T().text3))
                    head.addStretch(1)
                    bl.addLayout(head)
                    for q in rows[:4]:
                        qsid = int(q.get("summoner_id") or 0)
                        if qsid in grp and qsid not in used:
                            used.add(qsid)
                            bl.addWidget(self._team_row(q))
                    self.team_lay.addWidget(box)
                elif sid not in used:
                    add_row(p)

        self._refit()

    def show_overlay(self) -> None:
        # 没有收到任何选人状态时不要显示空壳：否则只剩一条 66px 的标题线，
        # 看起来就是“被拍扁、什么都看不到”。等 set_state 真正填过内容再 show。
        if getattr(self, "_render_key", None) is None:
            try:
                from ...core import paths

                with open(paths.log_path(), "a", encoding="utf-8") as f:
                    f.write("[champ-show] skipped: no state yet\n")
            except Exception:  # noqa: BLE001
                pass
            return

        # 只在这里设置一次；以前每次 set_state 都改 Win32 扩展样式，会触发重绘闪烁。
        self.set_click_through(False)
        super().show_overlay()
        # show 之后再按真实内容量一次：某些 Windows 合成层会在 show 时用旧几何重排，
        # 仅靠 set_state 里那次 fit 会停在初始的 66px 高度。
        self.fit_content(0.78, 140)
        self.reposition()

    def _apply_width(self) -> None:
        _, _, sw, _ = self.screen_rect()
        w = int(sw * 0.205 * self.s.overlay.scale / 100)
        if w > 0 and (self.minimumWidth() != w or self.maximumWidth() != w):
            self.setFixedWidth(w)

    def _team_row(self, p: Dict[str, Any]) -> QWidget:
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(2, 2, 2, 2)
        rl.setSpacing(6)
        dot = QWidget()
        dot.setFixedSize(4, 14)
        color = PREPADE_COLORS[p["premade"] % 4] if p.get("premade") is not None else T().line2
        dot.setStyleSheet(f"background: {color}; border-radius: 2px;")
        rl.addWidget(dot)
        nm = Label(p.get("name") or "-", 9, 500, T().text2)
        nm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        rl.addWidget(nm, 1)
        wr = p.get("wr")
        rl.addWidget(Label(fmt_pct(wr, 1) if wr is not None else "—", 9, 600,
                           _wr_font(wr) if wr is not None else T().text3, numeric=True))
        return row

    def _refit(self) -> None:
        """候选/队友异步到达后重新撑开，避免停在“折叠”高度。"""
        # 先锁宽度再量高度：半屏宽度下中文可能换行，顺序反了会算矮。
        self._apply_width()
        # 先允许重算，再把各分区的最小高度锁到内容高度。
        # 否则窗口一旦被某个瞬时高度压小，顶部“当前英雄推荐”会被压成一条金线。
        for box in (self.my_box, self.list_box, self.team_box):
            box.setMinimumHeight(0)
            if box.layout() is not None:
                box.layout().invalidate()
                box.layout().activate()
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()
        for box in (self.my_box, self.list_box, self.team_box):
            box.setMinimumHeight(box.sizeHint().height())
        # 子布局各自 activate 之后主窗口的 sizeHint 才会包含新增候选行；
        # 否则会出现图片里“三行候选挤在一起、最后一行被裁掉”的折叠高度。
        if self.layout() is not None:
            self.layout().invalidate()
            self.layout().activate()
        self.adjustSize()
        self.fit_content(0.78, 140)
        self.reposition()
        if not getattr(self, "_refit_pending", False):
            self._refit_pending = True
            QTimer.singleShot(40, self._settle_refit)
        try:
            from ...core import paths

            with open(paths.log_path(), "a", encoding="utf-8") as f:
                f.write(
                    f"[champ-fit] {self.width()}x{self.height()} "
                    f"layout={self.layout().sizeHint().height()} "
                    f"my_box={self.my_box.sizeHint().height()} "
                    f"list={self.list_box.sizeHint().height()} "
                    f"team={self.team_box.sizeHint().height()}\n"
                )
        except Exception:  # noqa: BLE001
            pass

    def _settle_refit(self) -> None:
        self._refit_pending = False
        self.fit_content(0.78, 140)
        self.reposition()

    def anchor_left(self) -> None:
        h = 0.38 if not self.s.overlay.compact else 0.34
        self.anchor(0.008, 0.55, 0.205, h)
        self._apply_width()
        self.fit_content(0.78, 140)
        self.reposition()

    def reset(self) -> None:
        """新一局选人：清掉上一局的推荐锁定。"""
        self._recommend_id = 0
        self._bench_ids = ()
        self._last_bench = []
        self._last_bench_ts = 0.0
        self._render_key = None
        self._refit_pending = False

    def _retry_swap(self) -> None:
        import time as _time
        client = self.session.client
        target = int(getattr(self, "_swap_target", 0) or 0)
        if not client or not target:
            self._swap_timer.stop()
            return
        if target not in (self.session.st.bench or []):
            self._swap_timer.stop()
            self._swap_target = 0
            return
        ok, _ = client.bench_swap(target)
        if ok:
            self._swap_timer.stop()
            self._swap_target = 0
            toast(f"已从备战席换上 {getattr(self, '_swap_name', '')}", 2200)
            return
        if _time.monotonic() >= getattr(self, "_swap_until", 0):
            self._swap_timer.stop()
            self._swap_target = 0
            toast("换人没有成功，目标可能已被队友换走", 2600)

    def _choose(self, champ: Dict[str, Any], mode: str = "pick") -> None:
        client = self.session.client
        if not client:
            toast("未连接客户端，无法操作")
            return
        if mode == "bench":
            ok, _ = client.bench_swap(champ["id"])
            if ok:
                self._swap_target = 0
                if hasattr(self, "_swap_timer"):
                    self._swap_timer.stop()
                toast(f"已从备战席换上 {champ['name']}，再点锁定")
            else:
                # 不绕过客户端 CD：只帮用户守住这次点击，CD 结束立即重试
                import time as _time
                self._swap_target = int(champ["id"])
                self._swap_name = champ["name"]
                self._swap_until = _time.monotonic() + 8.0
                if not hasattr(self, "_swap_timer"):
                    self._swap_timer = QTimer(self)
                    self._swap_timer.setInterval(400)
                    self._swap_timer.timeout.connect(self._retry_swap)
                self._swap_timer.start()
                toast("换人冷却中：CD 结束会自动换上", 2200)
            return
        ok, _ = client.pick_champion(champ["id"])
        toast(f"已请求锁定 {champ['name']}" if ok else "当前没有可提交的选择")
