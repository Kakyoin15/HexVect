"""浮层管理器：根据对局阶段与设置决定显示哪些浮层，并负责预览与截图。"""
from __future__ import annotations

from dataclasses import replace
import threading
import time
import traceback
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QPainter, QPen
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...core import paths
from ...core.config import Settings
from ...services import dock, gamewin
from ...services.dataset import get_dataset
from ...services.history import get_history
from ...services.overlay_policy import plan_overlays
from ...services.recommender import PickState, Recommender
from ...services.session import GameSession
from ..widgets import HLine, Label, T, fmt_pct, toast
from .augments import AugmentOverlay
from .base import OverlayWindow
from .champselect import ChampSelectOverlay
from .champ_hints import ChampHintsOverlay
from .gamepanel import GameSideOverlay
from .shop import ShopOverlay


class EdgeTab(OverlayWindow):
    """全屏/无留白时的左边缘折叠标签；鼠标移上去才展开侧栏。"""

    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "edgetab")
        self.animate_show = False
        self.set_click_through(True)
        self.setToolTip("鼠标移到屏幕左边缘展开 HexVect 侧栏")

    def show_tab(self, rect) -> None:  # noqa: ANN001
        x, y, w, h = [int(v) for v in rect]
        if self.geometry().getRect() != (x, y, w, h):
            self.setGeometry(x, y, w, h)
        if not self.isVisible():
            self.show()
            self.raise_()
            self._apply_win32(True)

    def paintEvent(self, e):  # noqa: ANN001
        self.paint_shell(8)
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(t.accent), 1))
        p.setFont(t.font(9, 700))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "侧\n栏")
        p.end()


class PostGameOverlay(OverlayWindow):
    """结算：点赞 / 再来一局。"""

    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "post")
        self._honor_thread: Optional[threading.Thread] = None
        self._honor_result: Dict[str, Any] = {}
        self._honor_ok = False
        self._info_owned = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 12)
        lay.setSpacing(6)
        lay.addWidget(Label("对局结束", 11, 700, T().text))
        self.info = Label("", 10, 400, T().text3)
        lay.addWidget(self.info)
        lay.addWidget(HLine())
        row = QHBoxLayout()
        row.setSpacing(6)
        from ..widgets import Chip

        # 用真正的按钮，避免 QLabel 上覆写 mouseReleaseEvent 时偶发收不到点击。
        self.honor_btn = QPushButton("点赞队友")
        self.honor_btn.setFixedHeight(32)
        self.honor_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.honor_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.honor_btn.clicked.connect(self._honor)
        self.honor_btn.setStyleSheet(
            f"QPushButton {{ color: {T().accent}; background: rgba(37,200,192,0.16);"
            f" border: 1px solid rgba(37,200,192,0.38); border-radius: 8px;"
            f" padding: 0 14px; font-size: 12px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: rgba(37,200,192,0.26); }}"
            f"QPushButton:pressed {{ background: rgba(37,200,192,0.34); }}"
            f"QPushButton:disabled {{ color: {T().text3}; background: {T().bg3}; border: none; }}"
        )
        row.addWidget(self.honor_btn)
        again = Chip("再来一局", T().text, T().bg3, size=12)
        again.setFixedHeight(32)
        again.setCursor(Qt.CursorShape.PointingHandCursor)
        again.mouseReleaseEvent = lambda e: self._again()  # type: ignore[assignment]
        row.addWidget(again)
        lay.addLayout(row)

    def show_overlay(self) -> None:
        # 结算按钮必须可点击：基类默认是点击穿透
        self.set_click_through(False)
        super().show_overlay()
        self.refresh_honor_state()

    def refresh_honor_state(self) -> None:
        """自动点赞成功后，已经打开的结算浮层也要同步成“已点赞”。"""
        if self._honor_thread is not None and self._honor_thread.is_alive():
            self.honor_btn.setText("点赞中…")
            self.honor_btn.setEnabled(False)
            return
        if self._honor_ok or getattr(self.session, "honored", False):
            self.honor_btn.setText("已点赞")
            self.honor_btn.setEnabled(False)
        else:
            self.honor_btn.setText("点赞队友")
            self.honor_btn.setEnabled(True)

    def reset_message(self) -> None:
        """结算浮层隐藏后，下一局重新允许 HUD 写默认说明。"""
        self._info_owned = False
        self._honor_ok = False
        self._honor_thread = None
        self._honor_result = {}
        self.info.setText("点赞可以提升队友评价；「再来一局」会回到房间。")

    def _honor(self) -> None:
        if not self.session.client:
            toast("未连接客户端")
            return
        if not self.honor_btn.isEnabled():
            return
        if self._honor_thread is not None and self._honor_thread.is_alive():
            return
        # 手动点赞：取消自动返回房间，避免“点完赞被切走/按钮像没反应”。
        try:
            self.session.begin_manual_honor()
        except Exception:  # noqa: BLE001
            pass
        self._info_owned = True
        self._honor_ok = False
        self.honor_btn.setEnabled(False)
        self.honor_btn.setText("点赞中…")
        self.info.setText("正在向客户端提交点赞…")
        QApplication.processEvents()
        result: Dict[str, Any] = {}
        self._honor_result = result

        def work() -> None:
            try:
                # 网络请求放到后台线程，UI 保持可响应；结算加载慢时最多等 2.5s。
                result["v"] = self.session.honor_teammates(wait=2.5)
            except Exception as exc:  # noqa: BLE001
                result["v"] = (0, f"点赞失败：{exc}")

        th = threading.Thread(target=work, name="HaiDouHonor", daemon=True)
        self._honor_thread = th
        th.start()
        QTimer.singleShot(80, self._poll_honor)

    def _poll_honor(self) -> None:
        th = self._honor_thread
        if th is not None and th.is_alive():
            QTimer.singleShot(80, self._poll_honor)
            return
        if th is not None:
            try:
                th.join(0.05)
            except Exception:  # noqa: BLE001
                pass
        res = self._honor_result or {}
        if "v" not in res:
            # 线程刚结束但结果还没写回时再等一帧
            QTimer.singleShot(60, self._poll_honor)
            return
        self._honor_thread = None
        try:
            n, msg = res.get("v") or (0, "点赞失败")
        except Exception:  # noqa: BLE001
            n, msg = 0, "点赞失败"
        self.info.setText(str(msg))
        toast(str(msg))
        if n or getattr(self.session, "honored", False):
            self._honor_ok = True
            self.honor_btn.setText("已点赞")
            self.honor_btn.setEnabled(False)
        else:
            self._honor_ok = False
            self.honor_btn.setText("点赞队友")
            self.honor_btn.setEnabled(True)

    def _again(self) -> None:
        c = self.session.client
        if not c:
            toast("未连接客户端")
            return
        try:
            self.session.cancel_auto_play_again()
        except Exception:  # noqa: BLE001
            pass
        ok, _ = c.play_again()
        toast("已返回房间" if ok else "操作失败")

    def anchor_bottom(self) -> None:
        self.anchor(0.36, 0.78, 0.28, 0.0)
        self.setFixedHeight(132)


class HudManager(QObject):
    def __init__(self, settings: Settings, session: GameSession, win=None) -> None:
        super().__init__()
        self.s = settings
        self.session = session
        self.win = win
        self.ds = get_dataset()
        self.rec = Recommender(self.ds)
        self._champ: Optional[ChampSelectOverlay] = None
        self._hints: Optional[ChampHintsOverlay] = None
        self._aug: Optional[AugmentOverlay] = None
        self._shop: Optional[ShopOverlay] = None
        self._game: Optional[GameSideOverlay] = None
        self._post: Optional[PostGameOverlay] = None
        self._enabled = True
        self._last_st: Dict[str, Any] = {}
        self._warned_fullscreen = False
        self._last_evals = []
        # 以前每 1.4 秒对所有半透明顶层窗口 raise 一次，会强制 DWM 重新合成，
        # 视觉上就是周期性闪一下；顶层窗口本身已有 StayOnTop，不需要轮询抬升。
        self._was_down = False
        self._click_timer = QTimer(self)
        self._click_timer.setInterval(50)
        self._click_timer.timeout.connect(self._poll_card_click)
        self._click_timer.start()
        now = time.monotonic()
        self._champ_last_seen = 0.0
        self._shop_was_open = False
        self._shop_open_since = 0.0
        self._shop_block_until = 0.0
        self._shop_manual_until = 0.0
        self._shop_build_key: tuple = ()
        # 快捷键手动关闭浮层后的抑制状态：防止下一帧 on_state 又把它自动弹出来
        self._hidden_aug_sig: Optional[tuple] = None
        self._hidden_shop = False
        self._hidden_post = False
        self._last_champ_rows: List[Dict[str, Any]] = []
        self._last_champ_rows_ts = 0.0
        # 商店打开后 session 不会为“等待 0.2 秒”再发一次状态，需要自己复查一次。
        self._shop_recheck = QTimer(self)
        self._shop_recheck.setSingleShot(True)
        self._shop_recheck.setInterval(230)
        self._shop_recheck.timeout.connect(lambda: self.on_state(self._last_st) if self._last_st else None)
        self._champ_recheck = QTimer(self)
        self._champ_recheck.setSingleShot(True)
        self._champ_recheck.setInterval(1250)
        self._champ_recheck.timeout.connect(lambda: self.on_state(self._last_st) if self._last_st else None)
        # 外侧停靠 / 全屏边缘折叠
        self._dock_mode = "inside"       # inside | dock | edge
        self._dock_monitor = None
        self._active_dock: List[tuple] = []
        self._fs_active: List[OverlayWindow] = []
        self._fs_force_names: set = set()
        self._fs_peek = False
        self._fs_last_over = 0.0
        self._edge_tab: Optional[EdgeTab] = None
        self._fs_timer = QTimer(self)
        self._fs_timer.setInterval(120)
        self._fs_timer.timeout.connect(self._fs_poll)
        self._dock_timer = QTimer(self)
        self._dock_timer.setInterval(650)
        self._dock_timer.timeout.connect(self._dock_tick)
        self._dock_timer.start()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    # ---------------------------------------------------------- 懒加载
    @property
    def champ(self) -> ChampSelectOverlay:
        if self._champ is None:
            self._champ = ChampSelectOverlay(self.s, self.session)
        return self._champ

    @property
    def hints(self) -> ChampHintsOverlay:
        if self._hints is None:
            self._hints = ChampHintsOverlay(self.s, self.session)
        return self._hints

    @property
    def aug(self) -> AugmentOverlay:
        if self._aug is None:
            self._aug = AugmentOverlay(self.s, self.session)
        return self._aug

    @property
    def shop(self) -> ShopOverlay:
        if self._shop is None:
            self._shop = ShopOverlay(self.s, self.session)
        return self._shop

    @property
    def game(self) -> GameSideOverlay:
        if self._game is None:
            self._game = GameSideOverlay(self.s, self.session)
        return self._game

    @property
    def post(self) -> PostGameOverlay:
        if self._post is None:
            self._post = PostGameOverlay(self.s, self.session)
        return self._post

    # ---------------------------------------------------------- 外侧停靠
    def _all_overlay_widgets(self) -> List[OverlayWindow]:
        return [ov for ov in (self._champ, self._game, self._aug, self._shop, self._post) if ov is not None]

    def _ensure_edge_tab(self) -> EdgeTab:
        if self._edge_tab is None:
            self._edge_tab = EdgeTab(self.s, self.session)
        return self._edge_tab

    def _hide_edge_tab(self) -> None:
        if self._edge_tab is not None and self._edge_tab.isVisible():
            self._edge_tab.hide()

    def _apply_docking(self, active: Optional[List[tuple]] = None) -> None:
        if active is None:
            active = list(self._active_dock)
        self._active_dock = list(active)
        names = [n for n, _ in active]
        prev_edge = self._dock_mode == "edge"
        prev_peek = self._fs_peek if prev_edge else False
        mode = "inside"
        mon = None
        rects: Dict[str, tuple] = {}
        if self.s.overlay.dock_outside and active:
            phase = str((self._last_st or {}).get("phase") or "")
            # 选人阶段游戏窗口还不存在，必须用客户端窗口 (LeagueClientUxRender)
            # 来算外侧留白；局内/结算优先用游戏窗口，找不到再退回客户端。
            if "champ" in names or phase == "ChampSelect":
                metrics = gamewin.client_window_metrics() or gamewin.game_window_metrics()
            else:
                metrics = gamewin.game_window_metrics() or gamewin.client_window_metrics()
            if metrics:
                res = dock.window_dock(names, metrics["game"], metrics["monitor"])
                if res["mode"] == "dock":
                    mode = "dock"
                    mon = metrics["monitor"]
                    rects = dict(res["rects"])  # type: ignore[arg-type]
                else:
                    mode = "edge"
                    mon = metrics["monitor"]
                    rects = dock.edge_dock(names, mon)
        self._dock_mode = mode
        self._dock_monitor = mon
        if mode == "dock":
            self._fs_peek = False
            self._fs_last_over = 0.0
            self._fs_active = []
            self._fs_force_names = set()
            self._fs_timer.stop()
            self._hide_edge_tab()
        elif mode == "edge":
            self._fs_active = [ov for _, ov in active]
            self._fs_force_names = {"augments", "post"} & set(names)
            self._fs_peek = prev_peek
            if not self._fs_timer.isActive():
                self._fs_timer.start()
        else:
            self._fs_peek = False
            self._fs_active = []
            self._fs_force_names = set()
            self._fs_timer.stop()
            self._hide_edge_tab()
        active_ovs = [ov for _, ov in active]
        for n, ov in active:
            ov.set_dock(rects.get(n))
        for ov in self._all_overlay_widgets():
            if ov not in active_ovs:
                ov.clear_dock()

    def _fs_sync(self) -> None:
        if self._dock_mode != "edge" or not self._fs_active or self._dock_monitor is None:
            self._hide_edge_tab()
            return
        for ov in self._fs_active:
            if self._fs_peek or ov.name in self._fs_force_names:
                self._show_raw(ov)
            else:
                self._hide(ov)
        if self._fs_peek:
            self._hide_edge_tab()
        else:
            self._ensure_edge_tab().show_tab(dock.edge_tab_rect(self._dock_monitor))

    def _fs_poll(self) -> None:
        if not self._enabled:
            return
        if self._dock_mode != "edge" or self._dock_monitor is None:
            return
        mon = self._dock_monitor
        ml, mt, mw, mh = mon
        pos = QCursor.pos()
        px, py = int(pos.x()), int(pos.y())
        over = px <= ml + 4
        tab = dock.edge_tab_rect(mon)
        if tab[0] <= px <= tab[0] + tab[2] and tab[1] <= py <= tab[1] + tab[3]:
            over = True
        if not over:
            for ov in self._fs_active:
                if ov.isVisible() and ov.geometry().contains(pos):
                    over = True
                    break
        now = time.monotonic()
        if over:
            self._fs_last_over = now
            if not self._fs_peek:
                self._fs_peek = True
                self._fs_sync()
        elif self._fs_peek and now - self._fs_last_over > 1.1:
            self._fs_peek = False
            self._fs_sync()

    def _dock_tick(self) -> None:
        if not self._last_st or not self._enabled or not self._active_dock:
            return
        try:
            self._apply_docking()
            if self._dock_mode == "edge":
                self._fs_sync()
        except Exception as exc:  # noqa: BLE001
            self._overlay_error("dock.tick", exc)

    # ---------------------------------------------------------- 状态路由
    @staticmethod
    def _shop_block_deadline(st: Dict[str, Any], now: float, current: float) -> float:
        """海克斯卡还在时给商店续 0.9s 封锁；卡已点掉（pending）不再续期。"""
        if st.get("candidates"):
            return max(current, now + 0.9)
        return current

    def on_state(self, st: Dict[str, Any]) -> None:
        self._last_st = st
        if not self._enabled:
            return
        phase = st.get("phase") or ""
        o = self.s.overlay
        now = time.monotonic()
        candidates = st.get("candidates") or []

        # 独占全屏 → 浮层可能不显示，提示一次
        if st.get("fullscreen") and not self._warned_fullscreen:
            self._warned_fullscreen = True
            toast("检测到全屏：侧栏折叠为左边缘小标签，鼠标移到屏幕左边缘展开；建议改用窗口化并留出侧边，可常驻外侧", 4600)

        if phase == "ChampSelect":
            self._champ_last_seen = now
            self._champ_recheck.stop()
        elif phase in ("", "None") and self._champ is not None and self._champ.isVisible():
            if not self._champ_recheck.isActive():
                self._champ_recheck.start()
        else:
            self._champ_recheck.stop()

        # 商店 UI 必须稳定打开 0.2 秒才允许出现，避免 OCR 单帧抖动就弹窗。
        shop_open = bool(st.get("shop_open"))
        if shop_open and not self._shop_was_open:
            self._shop_open_since = now
            self._shop_recheck.start()
        if not shop_open:
            self._shop_open_since = 0.0
            self._shop_recheck.stop()
        self._shop_was_open = shop_open
        shop_ready = bool(shop_open and now - self._shop_open_since >= 0.20)

        # 只有“海克斯卡还在屏幕上”时才封锁商店。pending_pick 表示卡已经被点掉，
        # 这时再封锁会把 shop_block_until 每帧续期，商店永远弹不出来。
        self._shop_block_until = self._shop_block_deadline(st, now, self._shop_block_until)
        if now < self._shop_block_until:
            shop_ready = False

        champ_grace = bool(
            phase in ("", "None")
            and self._champ is not None
            and self._champ.isVisible()
            and now - self._champ_last_seen < 1.2
        )
        plan = plan_overlays(st, o, shop_ready=shop_ready, champ_grace=champ_grace)
        # 快捷键手动关闭后，不允许下一次状态刷新把同一浮层立刻重新弹出来：
        # 海克斯候选组合变化（新一轮/刷新）、商店关闭、离开结算阶段时才解除抑制。
        cand_sig = tuple(sorted(candidates))
        if self._hidden_aug_sig is not None and (
            cand_sig != self._hidden_aug_sig or phase not in ("InProgress", "Reconnect", "", "None")
        ):
            self._hidden_aug_sig = None
        if self._hidden_shop and (not shop_open or phase not in ("InProgress", "Reconnect")):
            self._hidden_shop = False
        if self._hidden_post and phase not in ("EndOfGame", "PreEndOfGame", "WaitingForStats"):
            self._hidden_post = False
        if self._hidden_aug_sig is not None or self._hidden_shop or self._hidden_post:
            plan = replace(
                plan,
                augments=plan.augments and self._hidden_aug_sig is None,
                shop=plan.shop and not self._hidden_shop,
                post=plan.post and not self._hidden_post,
            )
        # 选人阶段把“英雄选择”合并进局内综合侧栏，只保留一个外侧面板；
        # 关闭局内左侧栏时退回原来的 ChampSelectOverlay。
        combined = bool(plan.champ and plan.game and self.s.overlay.game_panel)
        active: List[tuple] = []
        try:
            if plan.champ and not combined:
                active.append(("champ", self.champ))
            if plan.game:
                active.append(("game", self.game))
            # 海克斯浮层恢复在游戏内三张卡下方（不再停靠到客户端右侧/边缘）
            if plan.shop:
                active.append(("shop", self.shop))
            if plan.post:
                active.append(("post", self.post))
            self._apply_docking(active)
        except Exception as exc:  # noqa: BLE001
            self._overlay_error("dock.apply", exc)

        # 先隐藏不该显示的，顺序上先收商店，防止它压住即将出现的海克斯。
        # 正在 Ctrl+拖动的商店不要被 OCR 抖动收掉，松手后下一帧再按策略处理。
        manual_shop = bool(
            time.monotonic() < self._shop_manual_until
            and not (plan.augments or plan.champ or plan.post)
        )
        if not plan.shop and self._shop is not None and not self._shop.dragging() and not manual_shop:
            self._hide(self._shop)
        if not plan.augments and self._aug is not None:
            self._hide(self._aug)
        if not plan.champ and self._champ is not None:
            self._hide(self._champ)
        if not plan.post and self._post is not None:
            self._hide(self._post)
            self._post.reset_message()
        if not plan.game and self._game is not None:
            self._hide(self._game)
        if self._hints is not None:
            self._hide(self._hints)

        if plan.champ and combined:
            # 合并模式：候选已渲染进综合侧栏，隐藏独立的选人浮层
            if self._champ is not None:
                self._hide(self._champ)
        elif plan.champ:
            try:
                rows = self._players_from_state(st)
                if rows:
                    self._last_champ_rows = rows
                    self._last_champ_rows_ts = now
                elif self._last_champ_rows and now - self._last_champ_rows_ts < 1.2:
                    # 队伍数据偶发空一帧时沿用上一组，避免队友列表整段重建闪一下。
                    rows = self._last_champ_rows
                self.champ.set_state(st, rows)
                self.champ.anchor_left()
                self._show(self.champ)
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("champ", exc)
        elif phase not in ("", "None"):
            # 明确离开选人阶段才清缓存；短暂 phase 空读保留上一次内容，避免整块重建闪屏。
            if self._champ is not None:
                try:
                    self._champ.reset()
                except Exception as exc:  # noqa: BLE001
                    self._overlay_error("champ.reset", exc)

        if plan.game:
            try:
                # 选人阶段偶发 phase 空包时，只要候选/备战席还在就仍按合并选人界面渲染，
                # 避免面板突然从“英雄选择+套路”缩回“局内套路”。
                in_champ_ui = bool(
                    plan.champ or phase == "ChampSelect"
                    or (phase in ("", "None") and (st.get("bench") or st.get("offer_ids")))
                )
                self.game.set_state(st, self._players_from_state(st), in_champ=in_champ_ui)
                if not self.game.isVisible():
                    self.game.anchor_panel(in_champ=False)
                self._show(self.game)
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("gamepanel", exc)

        if plan.augments:
            try:
                self.aug.clear_dock()
                champ = self.ds.champ(st.get("champion_id") or 0)
                state = PickState(
                    champion_id=st.get("champion_id") or None,
                    stage=st.get("stage", 1),
                    picked=list(st.get("picked") or []),
                    candidates=list(candidates),
                    transformed=bool(st.get("transformed")),
                )
                evals = self.rec.evaluate(state)
                self._last_evals = evals
                # 卡片位置必须和屏幕上的三张一一对应：按候选识别顺序排，不按分数重排
                by_id = {e.augment["id"]: e for e in evals}
                ordered = [by_id[c] for c in candidates if c in by_id] or evals
                ranked = sorted(evals, key=lambda x: (0 if "推荐首选" in x.flags else 1, -x.score))
                rank = {e.augment["id"]: i + 1 for i, e in enumerate(ranked)}
                self.aug.set_state(st, ordered, champ, rank)
                self.aug.anchor_to_region()
                self._show(self.aug)
            except Exception as exc:  # noqa: BLE001
                # 海克斯评分失败不能连坐装备浮层：先记日志，后面的 shop 分支照常执行。
                self._overlay_error("augments", exc)

        if plan.shop:
            try:
                self._refresh_shop(st)
                if not self.shop.dragging():
                    self.shop.anchor_right()
                    self._show(self.shop)
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("shop", exc)
                # 数据重算失败时仍显示上一次的出装，不能让整个面板消失。
                try:
                    if not self.shop.dragging():
                        self.shop.anchor_right()
                        self._show(self.shop)
                except Exception as exc2:  # noqa: BLE001
                    self._overlay_error("shop.fallback", exc2)

        if plan.post:
            try:
                if not getattr(self.post, "_info_owned", False):
                    self.post.info.setText("点赞可以提升队友评价；「再来一局」会回到房间。")
                self.post.refresh_honor_state()
                self.post.anchor_bottom()
                self._show(self.post)
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("post", exc)

        if self._dock_mode == "edge":
            try:
                self._fs_sync()
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("dock.sync", exc)

    def _card_candidates(self, st: Dict[str, Any]) -> List[Dict[str, Any]]:
        ids = list(st.get("bench") or []) + list(st.get("offer_ids") or [])
        out = []
        seen = set()
        for cid in ids:
            c = self.ds.champ(cid)
            if c and int(c.get("id") or 0) not in seen:
                seen.add(int(c.get("id") or 0))
                out.append(c)
        out.sort(key=lambda c: ({"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}.get(str(c.get("tier") or "-")[:1].upper(), 0),
                                c.get("wr") or 0), reverse=True)
        return out[:3]

    def _players_from_state(self, st: Dict[str, Any]) -> List[Dict[str, Any]]:
        party = st.get("party") or []
        # my_team 的顺序不固定，而且第一项可能是自己；以前把本地玩家当成「队友1」，
        # 当名字还没加载时就会显示一排“队友1”。这里只取非本地玩家。
        team = [p for p in (st.get("my_team") or []) if not p.get("is_local")]
        rows = []
        for i, p in enumerate(team[:4]):
            sid = p.get("summoner_id")
            premade = party.index(sid) if sid in party else None
            name = p.get("name") or "队友数据加载中…"
            rows.append({"name": name, "premade": premade, "wr": None, "summoner_id": sid})
        return rows

    def _refresh_shop(self, st: Dict[str, Any]) -> None:
        key = (
            int(st.get("champion_id") or 0),
            int(st.get("stage") or 1),
            tuple(st.get("picked") or []),
            tuple(st.get("their_team") or []),
            bool(st.get("transformed")),
        )
        # 以前每 0.5 秒重算一次出装并清空重建列表，商店面板一直轻微闪。
        if key == self._shop_build_key:
            return
        self._shop_build_key = key
        champ = self.ds.champ(st.get("champion_id") or 0)
        state = PickState(
            champion_id=st.get("champion_id") or None,
            stage=st.get("stage", 1),
            picked=list(st.get("picked") or []),
        )
        builds = self.rec.item_builds(state)
        try:
            from ...services.counter_items import counter_items

            counter, counter_note = counter_items(
                self.ds, champ, st.get("their_team") or [], state.picked
            )
            builds["counter"] = counter
            builds["counter_note"] = counter_note
        except Exception:  # noqa: BLE001
            builds["counter"] = []
            builds["counter_note"] = "针对出装计算失败"
        picked = [self.ds.aug(a) for a in state.picked if self.ds.aug(a)]
        self.shop.set_builds(builds, champ, picked)  # type: ignore[arg-type]

    # ---------------------------------------------------------- 显示控制
    def eventFilter(self, obj, ev):  # noqa: ANN001
        try:
            if ev.type() == QEvent.Type.MouseButtonPress and ev.button() == Qt.MouseButton.LeftButton:
                if self._aug is not None and self._aug.isVisible() and self.session.st.candidates:
                    sx, sy, sw, sh = self._aug.screen_rect()
                    p = ev.globalPosition()
                    fx, fy = (p.x() - sx) / max(1, sw), (p.y() - sy) / max(1, sh)
                    # 只有真正点在候选卡附近才算已选；随手左键不再误推进轮次。
                    if self.session.card_at(fx, fy):
                        self.session.mark_picked_external(fx, fy)
        except Exception:  # noqa: BLE001
            pass
        return super().eventFilter(obj, ev)

    def _poll_card_click(self) -> None:
        """全局检测点击三张海克斯卡：不等 OCR 空读，点下即收起浮层。"""
        if self._aug is None or not self._aug.isVisible() or not self.session.st.candidates:
            self._was_down = False
            return
        try:
            import ctypes
            from ctypes import wintypes

            state = ctypes.windll.user32.GetAsyncKeyState(0x01)
            # 低 1 位表示“自上次查询以来按过”，能捕捉到很短的点击；高 1 位表示当前按住
            down = bool(state & 0x8000)
            pressed_since = bool(state & 0x0001)
            if (down and not self._was_down) or pressed_since:
                pt = wintypes.POINT()
                ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
                sx, sy, sw, sh = self._aug.screen_rect()
                fx, fy = (pt.x - sx) / max(1, sw), (pt.y - sy) / max(1, sh)
                # 只在点击落点属于某张候选卡时收起；位置映射见 GameSession.card_at。
                if self.session.card_at(fx, fy):
                    self.session.mark_picked_external(fx, fy)
            self._was_down = down
        except Exception:  # noqa: BLE001
            pass

    def _show(self, ov: OverlayWindow) -> None:
        # 全屏/无留白边缘模式下，常驻面板先折叠；只有鼠标移到左边缘或
        # 强制弹出的赛后浮层才显示，避免挡住游戏文字和图片。
        # 海克斯浮层例外：它恢复贴在游戏内三张卡下方，不走外侧停靠/边缘折叠。
        if (self._dock_mode == "edge" and ov is not self._aug
                and not (self._fs_peek or ov.name in self._fs_force_names)):
            return
        self._show_raw(ov)

    def _show_raw(self, ov: OverlayWindow) -> None:
        # 已可见就不要再 raise：每次状态刷新都抬升顶层窗口会造成周期性闪烁。
        if not ov.isVisible():
            try:
                ov.show_overlay()
            except Exception as exc:  # noqa: BLE001
                self._overlay_error(ov.name, exc)

    def _hide(self, ov: OverlayWindow) -> None:
        if ov.isVisible():
            try:
                ov.hide_overlay()
            except Exception as exc:  # noqa: BLE001
                self._overlay_error(ov.name, exc)

    def _overlay_error(self, name: str, exc: BaseException) -> None:
        """单个浮层出错只记日志，不能中断后续浮层的显示。

        以前 recommender 一个字段为 None 抛异常，会直接跳出 on_state，
        结果海克斯和装备浮层一起“弹不出来”，日志里也看不到原因。
        """
        try:
            with open(paths.log_path(), "a", encoding="utf-8") as f:
                f.write(f"[overlay:{name}] {type(exc).__name__}: {exc}\n")
                f.write(traceback.format_exc() + "\n")
        except Exception:  # noqa: BLE001
            pass

    def _fs_open_manual(self, name: str, ov: Optional[OverlayWindow]) -> None:
        """全屏边缘模式下按快捷键临时展开指定面板（鼠标移开后自动收起）。"""
        if self._dock_mode != "edge" or ov is None:
            return
        active = list(self._active_dock)
        if not any(o is ov for _, o in active):
            active.append((name, ov))
            self._apply_docking(active)
        self._fs_last_over = time.monotonic()
        self._fs_peek = True
        self._fs_sync()

    def _drop_from_active_dock(self, ov: OverlayWindow) -> None:
        """把刚被快捷键关掉的浮层从停靠列表移除，避免 650ms 的 _dock_tick 又把它拉回来。"""
        remain = [(n, o) for n, o in self._active_dock if o is not ov]
        if len(remain) == len(self._active_dock):
            return
        try:
            self._apply_docking(remain)
            if self._dock_mode == "edge":
                self._fs_sync()
        except Exception as exc:  # noqa: BLE001
            self._overlay_error("hotkey.hide", exc)

    def toggle_key(self, key: str) -> None:
        if key == "shop" and self._shop is None:
            # OCR 没命中时 Alt+2 不能什么都不做：按当前对局状态强制建一次，
            # 给自动识别留一个可靠的手动兜底。
            st = self._last_st or {}
            if st.get("phase") != "InProgress":
                toast("进入对局后才能打开装备推荐")
                return
            try:
                self._refresh_shop(st)
            except Exception as exc:  # noqa: BLE001
                self._overlay_error("shop.toggle", exc)
            if self._shop is None:
                toast("装备推荐暂时没有数据")
                return
            self._hidden_shop = False
            self._shop_manual_until = time.monotonic() + 8.0
            self._fs_open_manual("shop", self.shop)
            self.shop.anchor_right()
            self._show(self.shop)
            toast("已打开装备浮层")
            return
        ov = {"aug": self._aug, "shop": self._shop, "damage": self._post}.get(key)
        if ov is None:
            return
        label = {"aug": "海克斯", "shop": "装备", "damage": "赛后"}.get(key, "")
        if ov.isVisible():
            # 关闭：记录手动抑制，并同步停靠列表；否则 on_state / _dock_tick 会立刻弹回来
            if key == "shop":
                self._shop_manual_until = 0.0
                self._hidden_shop = True
            elif key == "aug":
                self._hidden_aug_sig = tuple(sorted((self._last_st or {}).get("candidates") or []))
            elif key == "damage":
                self._hidden_post = True
            self._hide(ov)
            self._drop_from_active_dock(ov)
            if label:
                toast(f"已关闭{label}浮层")
            return
        # 隐藏 → 显示：先解除手动抑制，再显示；全屏边缘模式同步展开
        if key == "shop":
            self._hidden_shop = False
            self._shop_manual_until = time.monotonic() + 8.0
        elif key == "aug":
            self._hidden_aug_sig = None
        elif key == "damage":
            self._hidden_post = False
        if self._dock_mode == "edge":
            self._fs_open_manual("post" if key == "damage" else key, ov)
        self._show(ov)
        if label:
            toast(f"已打开{label}浮层")

    def toggle_visible(self) -> None:
        self._enabled = not self._enabled
        if not self._enabled:
            self.close_all()
            toast("浮层已隐藏")
        else:
            toast("浮层已启用")
            if self._last_st:
                self.on_state(self._last_st)

    def apply_settings(self) -> None:
        # 选人、商店、结算、局内侧栏都有可点击控件，必须接收鼠标；只有海克斯浮层保持穿透。
        interactive = (self._champ, self._shop, self._post, self._game)
        for ov in (self._champ, self._aug, self._shop, self._post, self._game):
            if ov is not None:
                ov.setWindowOpacity(max(0.3, self.s.overlay.opacity / 100))
                ov.set_click_through(False if ov in interactive else self.s.overlay.click_through)
                ov.reposition()
        try:
            self._apply_docking()
        except Exception:  # noqa: BLE001
            pass

    def close_all(self) -> None:
        self._hide_edge_tab()
        for ov in (self._champ, self._hints, self._aug, self._shop, self._post, self._game, self._edge_tab):
            if ov is not None:
                try:
                    ov.close()
                except Exception:  # noqa: BLE001
                    pass

    # ---------------------------------------------------------- 预览
    def _demo_state(self) -> Dict[str, Any]:
        champ = self.ds.champ(157) or self.ds.champions[0]
        top = self.ds.top_augments(champ["id"], 2, 6)
        cands = [a["id"] for a in top[:3]]
        picked = [top[4]["id"]] if len(top) > 4 else []
        return {
            "phase": "InProgress", "connected": True, "summoner": "演示召唤师#12345",
            "champion_id": champ["id"], "stage": 2, "candidates": cands, "picked": picked,
            "pending_pick": [], "transformed": False, "ocr_ms": 34, "ocr_backend": "winrt",
            "bench": [c["id"] for c in self.ds.champions[1:6]],
            "my_team": [
                {"name": "演示召唤师", "champion": champ["id"], "summoner_id": 1, "is_local": True},
                {"name": "开黑队友A", "champion": self.ds.champions[5]["id"], "summoner_id": 2},
                {"name": "开黑队友B", "champion": self.ds.champions[6]["id"], "summoner_id": 3},
                {"name": "路人玩家", "champion": self.ds.champions[7]["id"], "summoner_id": 9},
            ],
            "party": [1, 2, 3], "shop_open": True, "timer": 24,
            "their_team": [c["id"] for c in self.ds.champions[8:13]],
        }

    def preview(self, key: str) -> None:
        st = self._demo_state()
        if key == "champ":
            st["phase"] = "ChampSelect"
            rows = [{"name": "演示召唤师（我）", "premade": 0, "wr": 0.57},
                    {"name": "开黑队友A", "premade": 1, "wr": 0.52},
                    {"name": "开黑队友B", "premade": 2, "wr": 0.49},
                    {"name": "路人玩家", "premade": None, "wr": 0.51}]
            self.champ.set_state(st, rows)
            self.champ.anchor_left()
            self._show(self.champ)
            # 卡面提示层的 XY 校准还不稳定，先关闭，避免再次出现压灰/错位/闪烁。
            if self._hints is not None:
                self._hide(self._hints)
        elif key == "aug":
            champ = self.ds.champ(st["champion_id"])
            state = PickState(champion_id=st["champion_id"], stage=st["stage"], picked=st["picked"], candidates=st["candidates"])
            evals = self.rec.evaluate(state)
            self._last_evals = evals
            ranked = sorted(evals, key=lambda x: (0 if "推荐首选" in x.flags else 1, -x.score))
            rank = {e.augment["id"]: i + 1 for i, e in enumerate(ranked)}
            self.aug.set_state(st, evals, champ, rank)
            self.aug.anchor_to_region()
            self._show(self.aug)
        elif key == "shop":
            st["shop_open"] = True
            self._refresh_shop(st)
            self.shop.anchor_right()
            self._show(self.shop)
        elif key == "post":
            self.post.info.setText("演示：点赞 / 再来一局 按钮")
            self.post.anchor_bottom()
            self._show(self.post)
        elif key == "game":
            self.game.set_state(st, self._players_from_state(st))
            self.game.anchor_panel()
            self._show(self.game)

    def preview_all(self, suffix: str = "") -> None:
        """截图用：依次显示并抓图。"""
        from ...core import paths
        from PySide6.QtWidgets import QApplication

        out = paths.user_dir() / "shots"
        out.mkdir(exist_ok=True)
        for key in ("champ", "game", "aug", "shop"):
            self.preview(key)
            # 新加入的卡片/条目要等一次布局才有 geometry；旧实现立刻 grab()，
            # 商店预览经常抓到空白列表（实际游戏里有内容）。
            for _ in range(5):
                QApplication.processEvents()
            for ov in (self._champ, self._game, self._aug, self._shop):
                if ov is not None and ov.isVisible():
                    ov.grab().save(str(out / f"{key}{suffix}.png"))
        self.close_all()
