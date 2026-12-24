"""首页：一屏看清「我现在该做什么」——连接状态、版本强度、自动化开关、合规说明。"""
from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from ...core.config import PERF_PROFILES, Settings
from ...core.theme import RARITY_CN, RARITY_COLORS, wr_color
from ...services.dataset import get_dataset
from ...services.history import get_history, is_mvp_record
from ..icons import get_icons
from ...services.session import PHASE_CN, GameSession


def _ago(ts: float) -> str:
    import time

    d = max(0, int(time.time() - ts))
    if d < 3600:
        return f"{max(1, d // 60)} 分钟前"
    if d < 86400:
        return f"{d // 3600} 小时前"
    return f"{d // 86400} 天前"
from ..widgets import (
    AugIcon, Avatar, Chip, HLine, Label, PageHeader, Panel, RateBar, ResponsiveRow, ScrollPage,
    StatTile, T, TierBadge, ToggleSwitch, VLine, fmt_pct, toast,
)


class ChampionRow(QWidget):
    def __init__(self, rank: int, champ: Dict[str, Any], icons=None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(10)
        idx = Label(f"{rank:02d}", 10, 600, T().text3, numeric=True)
        idx.setFixedWidth(18)
        lay.addWidget(idx)
        av = Avatar(28, 8)
        pm = icons.champion(champ.get("id") or 0, 56) if icons is not None else None
        av.set(pm, champ["name"], champ.get("tier") or "")
        lay.addWidget(av)
        mid = QVBoxLayout()
        mid.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(Label(champ["name"], 12, 600, T().text))
        top.addWidget(TierBadge(champ.get("tier") or "-", 17))
        top.addStretch(1)
        top.addWidget(Label(fmt_pct(champ.get("wr"), 2), 12, 600, wr_color(champ.get("wr")), numeric=True))
        mid.addLayout(top)
        mid.addWidget(RateBar(champ.get("wr"), 3))
        lay.addLayout(mid, 1)


class AugmentRow(QWidget):
    def __init__(self, rank: int, aug: Dict[str, Any], icons=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 5, 0, 5)
        lay.setSpacing(9)
        idx = Label(f"{rank:02d}", 10, 600, T().text3, numeric=True)
        idx.setFixedWidth(18)
        lay.addWidget(idx)
        self.icon = AugIcon(26)
        self.icon.set_augment(aug, icons)
        lay.addWidget(self.icon)
        mid = QVBoxLayout()
        mid.setSpacing(1)
        name = Label(aug["name"], 12, 600, T().text)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        mid.addWidget(name)
        mid.addWidget(Label(f"增益 {((aug.get('delta') or 0) * 100):+.2f}%", 9, 400, T().text3))
        lay.addLayout(mid, 1)
        lay.addWidget(TierBadge(aug.get("tier", "B"), 19))
        wr = Label(fmt_pct(aug.get("wr"), 2), 12, 600, wr_color(aug.get("wr")), numeric=True)
        wr.setFixedWidth(48)
        wr.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(wr)


class AutoGrid(QWidget):
    """指标卡网格：宽屏一行 4 个，窄屏自动折成 2x2，避免最小窗口时横向被裁掉。"""

    def __init__(self, items, spacing: int = 12, breakpoint: int = 980,
                 cols_wide: int = 4, cols_narrow: int = 2, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._items = list(items)
        self._cols_wide = max(1, cols_wide)
        self._cols_narrow = max(1, cols_narrow)
        self._breakpoint = breakpoint
        self._cols = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(spacing)
        self._relayout(self._cols_wide)

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        cols = self._cols_wide if self.width() >= self._breakpoint else self._cols_narrow
        if cols != self._cols:
            self._relayout(cols)

    def _relayout(self, cols: int) -> None:
        self._cols = cols
        for w in self._items:
            self._grid.removeWidget(w)
        for i, w in enumerate(self._items):
            self._grid.addWidget(w, i // cols, i % cols)


class RuleBlock(QWidget):
    def __init__(self, key: str, desc: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(7)
        dot = QLabel()
        dot.setFixedSize(5, 5)
        dot.setStyleSheet(f"background: {T().accent}; border-radius: 2px;")
        top.addWidget(dot, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(Label(key, 11, 600, T().text))
        top.addStretch(1)
        lay.addLayout(top)
        d = Label(desc, 10, 400, T().text3)
        d.setWordWrap(True)
        d.setMinimumWidth(0)
        d.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        d.setContentsMargins(12, 0, 0, 0)
        lay.addWidget(d)


class HomePage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.ds = get_dataset()
        self.history = get_history()
        self.icons = get_icons(self.s.perf().get("icon_download", True))
        self._build()
        self._fill_static()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = PageHeader("首页", "国服 · 海克斯大乱斗 · 数据面板", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        root.addWidget(head)

        scroll = ScrollPage(margins=24)
        body = scroll.body
        root.addWidget(scroll, 1)

        body.addWidget(self._command_bar())

        self.tile_phase = StatTile("当前阶段", "未连接", "等待官方客户端", T().text)
        self.tile_patch = StatTile("数据版本", str(self.ds.meta.get("patch", "-")), f"统计日 {self.ds.meta.get('dataDate','-')}", T().accent)
        self.tile_wr = StatTile("我的胜率", "-", "本地记录", T().text)
        self.tile_ocr = StatTile("识别延迟", "-", "OCR 未启动", T().text)
        body.addWidget(AutoGrid(
            [self.tile_phase, self.tile_patch, self.tile_wr, self.tile_ocr],
            spacing=12, breakpoint=980, cols_wide=4, cols_narrow=2,
        ))

        body.addWidget(self._automation_strip())

        body.addWidget(ResponsiveRow(
            self._champion_panel(), self._augment_panel(), ratio=(1, 1), breakpoint=900,
        ))
        body.addWidget(ResponsiveRow(
            self._automation_panel(), self._compliance_panel(), ratio=(1, 1), breakpoint=1200,
        ))
        body.addWidget(self._recent_panel())
        body.addStretch(1)

    def _command_bar(self) -> Panel:
        p = Panel(padding=0, radius=15, spacing=0, fill=T().bg2, border=T().line2)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        glow = QLabel()
        glow.setFixedWidth(3)
        glow.setStyleSheet(f"background: {T().accent}; border-radius: 1px;")
        row.addWidget(glow)

        content = QVBoxLayout()
        content.setContentsMargins(16, 12, 16, 10)
        content.setSpacing(8)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        left = QVBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        self.cmd_title = Label("游戏客户端未连接", 16, 600, T().text)
        top = QHBoxLayout()
        top.setSpacing(7)
        self.cmd_dot = QLabel("●")
        self.cmd_dot.setStyleSheet(f"color: {T().accent if self.session.st.connected else T().text3}; font-size: 11px;")
        top.addWidget(self.cmd_dot, 0, Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.cmd_title)
        top.addStretch(1)
        left.addLayout(top)
        self.cmd_sub = Label("启动客户端后自动读取对局、战绩与海克斯数据", 9, 400, T().text3)
        self.cmd_sub.setWordWrap(True)
        self.cmd_sub.setMinimumWidth(0)
        left.addWidget(self.cmd_sub)
        top_row.addLayout(left, 1)
        self.launch_mode = QComboBox()
        self.launch_mode.addItem("纯净客户端", "client")
        self.launch_mode.addItem("WeGame 版", "wegame")
        self.launch_mode.addItem("自动", "auto")
        self.launch_mode.setFixedHeight(34)
        self.launch_mode.setFixedWidth(108)
        self.launch_mode.setToolTip("WeGame 版：WeGame 没开先启动它，再由 WeGame 拉起游戏；自动：默认纯净客户端")
        self.launch_mode.setCurrentIndex(max(0, ["client", "wegame", "auto"].index(
            getattr(self.s, "client_launch_mode", "auto")) if getattr(self.s, "client_launch_mode", "auto") in ("client", "wegame", "auto") else 2))
        self.launch_mode.currentIndexChanged.connect(self._on_launch_mode)
        top_row.addWidget(self.launch_mode)
        launch = QPushButton("启动游戏客户端")
        launch.setObjectName("Primary")
        launch.setFixedHeight(34)
        launch.setCursor(Qt.CursorShape.PointingHandCursor)
        launch.clicked.connect(self._launch_client)
        top_row.addWidget(launch)
        self.redetect_btn = QPushButton("重新检测客户端")
        self.redetect_btn.setFixedHeight(34)
        self.redetect_btn.setMinimumWidth(118)
        self.redetect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.redetect_btn.setToolTip("立即重新扫描本机所有盘符的 lockfile 与 LeagueClientUx 进程，判断客户端是否在线")
        self.redetect_btn.clicked.connect(self._redetect_client)
        top_row.addWidget(self.redetect_btn)
        content.addLayout(top_row)

        # 工具按钮单独一行右对齐：窄窗口（最小 1040）时不再把“工具箱/设置”挤出窗口
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        skip = QPushButton("跳过结算")
        skip.setObjectName("Ghost")
        skip.setFixedHeight(32)
        skip.clicked.connect(self._skip_stats)
        btn_row.addWidget(skip)
        reload_btn = QPushButton("热重载")
        reload_btn.setObjectName("Ghost")
        reload_btn.setFixedHeight(32)
        reload_btn.clicked.connect(self._restart_client)
        btn_row.addWidget(reload_btn)
        tools = QPushButton("工具箱")
        tools.setObjectName("Ghost")
        tools.setFixedHeight(32)
        tools.clicked.connect(self._goto_toolbox)
        btn_row.addWidget(tools)
        cfg = QPushButton("设置")
        cfg.setObjectName("Ghost")
        cfg.setFixedHeight(32)
        cfg.clicked.connect(self._goto_settings)
        btn_row.addWidget(cfg)
        content.addLayout(btn_row)
        row.addLayout(content, 1)
        p.box.addLayout(row)
        return p

    def _redetect_client(self) -> None:
        """不重启软件，立即重新检测电脑上的客户端进程/在线状态（扫描在后台线程执行）。"""
        fn = getattr(self.session, "redetect_client", None)
        if not callable(fn):
            toast("当前会话不支持重新检测", 2400)
            return
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            toast(f"重新检测失败：{exc}", 3200)
            return
        self.cmd_title.setText("正在重新检测客户端…")
        if hasattr(self, "redetect_btn"):
            self.redetect_btn.setText("检测中…")
        if hasattr(self, "cmd_dot"):
            self.cmd_dot.setStyleSheet(f"color: {T().accent}; font-size: 11px;")
        self.cmd_sub.setText(
            "正在后台扫描所有盘符的 lockfile 与 LeagueClientUx 进程，判断客户端是否在线；"
            "若客户端以管理员身份运行，请同样以管理员身份运行 HexVect"
        )
        toast("正在重新检测客户端…", 2000)

    def _on_launch_mode(self, _idx: int) -> None:
        mode = self.launch_mode.currentData() or "auto"
        self.s.client_launch_mode = mode
        self.s.save()

    def _launch_client(self) -> None:
        from ...services import launcher

        mode = getattr(self.s, "client_launch_mode", "auto")
        saved = (self.s.client_path or "").strip()
        ok, msg, path = launcher.launch_smart(mode, saved)
        if not ok or not path:
            # 没有可用路径时才让用户选一次，避免每次启动都做整盘扫描/弹重复候选框
            chosen, _ = QFileDialog.getOpenFileName(
                self, "选择 LeagueClient.exe 或 WeGame 启动器", "",
                "客户端 (*.exe);;所有文件 (*.*)",
            )
            if not chosen:
                toast(f"启动失败：{msg}")
                return
            path = chosen
            ok, msg = launcher.launch(path)
        if path:
            # 激活的是 WeGame/WeGameLauncher 时不覆盖上一次的纯净客户端路径，
            # 这样“自动/纯客户端”以后仍能直接启动纯净版；安装目录统一指向 LOL 根目录。
            if not launcher._saved_is_wegame(path):
                self.s.client_path = path
            from pathlib import Path as _P

            root = launcher.lol_root_for(path)
            if root and any((_P(root) / n).is_dir() for n in ("LeagueClient", "Launcher", "TCLS", "WeGameLauncher")):
                self.s.lcu.install_dir = root
            self.s.save()
        if ok and mode == "wegame":
            toast(msg or "已通过 WeGame 启动游戏", 4200)
        else:
            toast("已启动游戏客户端" if ok else f"启动失败：{msg}")
        if ok:
            self.session.log.emit("info", f"已请求启动客户端：{path}（{msg}）")

    def _skip_stats(self) -> None:
        c = self.session.client
        if c is None:
            toast("未连接客户端")
            return
        ok, _ = c.post("/lol-lobby/v2/play-again")
        toast("已跳过结算" if ok else "跳过失败：当前可能不在结算页")

    def _restart_client(self) -> None:
        c = self.session.client
        if c is None:
            toast("未连接客户端")
            return
        ok, _ = c.post("/riotclient/kill-and-restart-ux")
        toast("已发送热重载指令" if ok else "热重载失败")

    def _goto_toolbox(self) -> None:
        from ..main_window import NAV

        w = self.window()
        if not hasattr(w, "sidebar"):
            return
        idx = next((i for i, (k, _l, _g) in enumerate(NAV) if k == "toolbox"), len(NAV) - 1)
        w.sidebar.navigated.emit(idx)

    def _recent_panel(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=6)
        head = QHBoxLayout()
        head.addWidget(Label("最近战绩", 14, 600))
        head.addWidget(Chip("本地记录", T().text3, T().bg3, size=9))
        head.addStretch(1)
        more = Label("查看全部 →", 10, 500, T().accent)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.mouseReleaseEvent = lambda e: self._goto_history()  # type: ignore[assignment]
        head.addWidget(more)
        p.box.addLayout(head)
        p.box.addWidget(HLine())
        recs = list(getattr(self.history, "records", []) or [])[:4]
        if not recs:
            p.box.addWidget(Label("连接客户端后会自动读取最近 20 局；没有客户端时不展示演示数据。", 10, 400, T().text3))
            return p
        for rec in recs:
            row = QHBoxLayout()
            row.setSpacing(10)
            champ = self.ds.champ(rec.champion_id) or {}
            av = Avatar(24, 7)
            av.set(self.icons.champion(rec.champion_id, 48), champ.get("name", str(rec.champion_id)), "")
            row.addWidget(av)
            name = Label(champ.get("name") or "-", 11, 600, T().text)
            name.setFixedWidth(92)
            row.addWidget(name)
            res = Label("胜利" if rec.win else "失败", 10, 600, "#4FD1A5" if rec.win else "#E0603F")
            res.setFixedWidth(34)
            row.addWidget(res)
            row.addWidget(Label(f"{rec.kills}/{rec.deaths}/{rec.assists}", 10, 500, T().text2, numeric=True))
            # 不再显示无标签的伤害数字；只在该局自己是胜方最佳时标注 MVP
            is_mvp = is_mvp_record(rec, getattr(self.session, "_puuid", ""))
            if is_mvp:
                row.addWidget(Chip("MVP", "#E7B04A", "rgba(231,176,74,0.16)", size=8))
            row.addStretch(1)
            row.addWidget(Label(_ago(rec.ts), 9, 400, T().text3, numeric=True))
            p.box.addLayout(row)
        return p

    def _goto_history(self) -> None:
        from ..main_window import NAV

        w = self.window()
        if not hasattr(w, "sidebar"):
            return
        idx = next((i for i, (k, _l, _g) in enumerate(NAV) if k == "history"), len(NAV) - 1)
        w.sidebar.navigated.emit(idx)

    def _automation_strip(self) -> Panel:
        """一眼看到"现在有哪些自动化在替我动作"，带关键参数（如延时）。"""
        p = Panel(padding=12, radius=12, direction="h")
        p.box.setSpacing(8)
        cap = Label("生效中的自动化", 12, 600, T().text2)
        cap.setToolTip("仅通过官方本地接口执行，可随时在设置里关掉")
        p.box.addWidget(cap)
        self.auto_chips = QHBoxLayout()
        self.auto_chips.setSpacing(6)
        p.box.addLayout(self.auto_chips, 1)
        self.auto_empty = Label("全部关闭", 10, 400, T().text3)
        p.box.addWidget(self.auto_empty)
        go = QPushButton("调整")
        go.setObjectName("Ghost")
        go.setFixedHeight(28)
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.clicked.connect(self._goto_settings)
        p.box.addWidget(go)
        self._refresh_automation()
        return p

    def _refresh_automation(self) -> None:
        if not hasattr(self, "auto_chips"):
            return
        while self.auto_chips.count():
            it = self.auto_chips.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        a = self.s.automation
        items = []
        f = self.s.flash
        if f.apply_melee or f.apply_ranged:
            items.append(("自动换技能", f"{f.main_key} 闪" + ("·近战" if f.apply_melee else "") + ("·远程" if f.apply_ranged else "")))
        if a.enabled:
            if a.auto_accept:
                delay = max(0, a.accept_delay_ms)
                items.append(("自动接受对局", "立即" if delay < 100 else f"{delay / 1000:.1f}s 后"))
            if a.auto_honor:
                items.append(("赛后点赞", {"teammate": "优先队友", "mvp": "优先 MVP", "none": "不点赞"}.get(a.honor_strategy, "队友")))
            if a.auto_play_again:
                items.append(("返回房间", "结算后自动"))
        for name, extra in items:
            chip = Chip(f"{name} · {extra}", T().accent, T().accent_soft, size=10)
            chip.setFixedHeight(28)
            self.auto_chips.addWidget(chip)
        self.auto_empty.setVisible(not items)
        if not items:
            self.auto_empty.setText(
                "全部关闭 —— 自动接受 / 赛后点赞 / 返回房间，可在设置里逐项开启"
                if a.enabled else "总开关未开启 —— 自动接受、赛后点赞、返回房间均不会执行"
            )
        self.auto_chips.addStretch(1)

    def _goto_settings(self) -> None:
        from ..main_window import NAV

        w = self.window()
        if not hasattr(w, "sidebar"):
            return
        idx = next((i for i, (k, _l, _g) in enumerate(NAV) if k == "settings"), len(NAV) - 1)
        w.sidebar.navigated.emit(idx)

    def on_state(self, st: Dict[str, Any]) -> None:
        if not hasattr(self, "cmd_title"):
            return
        connected = bool(st.get("connected"))
        phase = st.get("phase") or ""
        self.cmd_title.setText("客户端已连接" if connected else "游戏客户端未连接")
        if hasattr(self, "redetect_btn"):
            self.redetect_btn.setText("重新检测客户端")
        if hasattr(self, "cmd_dot"):
            self.cmd_dot.setStyleSheet(f"color: {T().accent if connected else T().text3}; font-size: 11px;")
        self.cmd_sub.setText(
            f"当前阶段：{PHASE_CN.get(phase, phase)} · 启动客户端后自动读取对局、战绩与海克斯数据"
            if connected else "未检测到客户端？点「重新检测客户端」立即重新扫描；若客户端以管理员身份运行，请同样以管理员身份运行本软件"
        )


    def on_show(self) -> None:
        # 首页可能是最后创建的：切回来时主动用当前会话状态补一次，避免仍显示“未连接”
        try:
            from dataclasses import asdict

            self.on_state(asdict(self.session.st))
        except Exception:  # noqa: BLE001
            pass
        sig = (self.s.automation.enabled, self.s.automation.auto_accept, self.s.automation.auto_honor,
               self.s.automation.auto_play_again)
        if sig == getattr(self, "_auto_sig", None):
            return
        self._auto_sig = sig
        self._refresh_automation()
        self._sync_switches()

    def _champion_panel(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=4)
        head = QHBoxLayout()
        head.addWidget(Label("版本强势英雄", 14, 600))
        head.addWidget(Chip("胜率 + 选取 + 海克斯契合", T().text3, T().bg3, size=9))
        head.addStretch(1)
        more = Label("查看全部 →", 10, 500, T().accent)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.mouseReleaseEvent = lambda e: self._goto_champions()  # type: ignore[assignment]
        head.addWidget(more)
        p.box.addLayout(head)
        p.box.addWidget(HLine())
        # 版本强势英雄按胜率从高到低，不看榜位
        for i, c in enumerate(sorted(self.ds.champions, key=lambda x: (x.get("wr") or 0), reverse=True)[:6], 1):
            p.box.addWidget(ChampionRow(i, c, self.icons))
        return p

    def _augment_panel(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=4)
        head = QHBoxLayout()
        head.addWidget(Label("海克斯强度榜", 14, 600))
        head.addWidget(Chip("全英雄聚合", T().text3, T().bg3, size=9))
        head.addStretch(1)
        p.box.addLayout(head)
        p.box.addWidget(HLine())
        ranked = sorted(
            self.ds.augments,
            key=lambda a: (a.get("delta") or 0) * 0.65 + (a.get("wr") or 0.5) * 0.35,
            reverse=True,
        )[:6]
        icons = get_icons(self.s.perf()["icon_download"])
        for i, a in enumerate(ranked, 1):
            p.box.addWidget(AugmentRow(i, a, icons))
        return p

    def _automation_panel(self) -> Panel:
        p = Panel(padding=18, radius=14, spacing=12)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label("客户端自动化", 14, 600))
        head.addWidget(Chip("默认关闭 · 仅官方接口", T().text3, T().bg3, size=9))
        head.addStretch(1)
        p.box.addLayout(head)

        grid = QGridLayout()
        grid.setSpacing(10)
        self.switches: Dict[str, ToggleSwitch] = {}

        def _cell(title: str, desc: str, sw: ToggleSwitch) -> Panel:
            cell = Panel(padding=12, radius=11, spacing=3, fill=T().bg1, border=T().line)
            top = QHBoxLayout()
            top.setSpacing(8)
            top.addWidget(Label(title, 12, 600))
            top.addStretch(1)
            top.addWidget(sw)
            cell.box.addLayout(top)
            d = Label(desc, 10, 400, T().text3)
            d.setWordWrap(True)
            cell.box.addWidget(d)
            return cell

        # 总开关也作为 2x2 网格的第一格，和子项并排，右下角不再空一块
        self.master = ToggleSwitch(self.s.automation.enabled)
        self.master.toggled.connect(self._on_master)
        grid.addWidget(_cell("总开关", "关闭后下面三项都不执行；开启后可单独关闭子项", self.master), 0, 0)
        specs = [
            ("auto_accept", "自动接受对局", "就绪检查出现即接受；同一次就绪检查只接受并提示一次"),
            ("auto_honor", "赛后自动点赞", "结算界面自动给队友点赞"),
            ("auto_play_again", "自动返回房间", "点完赞后自动返回房间，避免卡在界面回不到房间"),
        ]
        for i, (key, title, desc) in enumerate(specs):
            sw = ToggleSwitch(bool(getattr(self.s.automation, key)))
            sw.toggled.connect(lambda on, k=key: self._on_switch(k, on))
            self.switches[key] = sw
            pos = i + 1
            grid.addWidget(_cell(title, desc, sw), pos // 2, pos % 2)
        p.box.addLayout(grid)
        self._sync_switches()
        hint = Label(
            "自动化只在阶段变化时触发一次，不会重复点击；开启前请自行确认符合所在赛区用户协议。",
            10, 400, T().text3,
        )
        hint.setWordWrap(True)
        p.box.addWidget(hint)
        return p

    def _compliance_panel(self) -> Panel:
        p = Panel(padding=18, radius=14, spacing=12)
        head = QHBoxLayout()
        head.addWidget(Label("合规边界", 14, 600))
        head.addStretch(1)
        trust_chip = Chip("不注入 · 不读内存", "#3FBF8F", "#173F33", size=11)
        trust_chip.setFixedHeight(30)
        head.addWidget(trust_chip)
        p.box.addLayout(head)
        p.box.addWidget(RuleBlock("只调用", "官方客户端本地 REST 接口（lockfile 端口 + 口令）"))
        p.box.addWidget(RuleBlock("只识别", "本地屏幕指定区域的简体中文，不抓包、不读内存"))
        p.box.addWidget(RuleBlock("不修改", "任何客户端文件；识别不到就显示「未识别」，不猜"))
        p.box.addWidget(HLine())
        src = Label(
            f"数据：Riot Data Dragon {self.ds.meta.get('ddragon','-')} + 第三方统计快照（{self.ds.meta.get('dataDate','-')}）。非官方数据，仅供参考。",
            10, 400, T().text3,
        )
        src.setWordWrap(True)
        p.box.addWidget(src)
        p.box.addStretch(1)
        return p

    def _goto_champions(self) -> None:
        win = self.window()
        if hasattr(win, "switch_page"):
            win.switch_page(1)  # type: ignore[attr-defined]

    def _after_auto_change(self) -> None:
        self.s.save()
        self._refresh_automation()
        self._sync_switches()
        w = self.window()
        try:
            if hasattr(w, "sidebar"):
                w.sidebar.refresh_automation()
        except Exception:  # noqa: BLE001
            pass

    def _on_master(self, on: bool) -> None:
        a = self.s.automation
        a.enabled = on
        # 总开关是"全选/全不选"：开启时四项一起开，关闭时一起关
        for key in ("auto_accept", "auto_honor", "auto_play_again"):
            setattr(a, key, on)
        self._after_auto_change()
        toast("已开启全部自动化" if on else "已关闭全部自动化")

    def _on_switch(self, key: str, on: bool) -> None:
        setattr(self.s.automation, key, on)
        if on and not self.s.automation.enabled:
            self.s.automation.enabled = True
            self.master.setChecked(True, silent=True)
        self._after_auto_change()

    def _sync_switches(self) -> None:
        a = self.s.automation
        if hasattr(self, "master"):
            self.master.setChecked(a.enabled, silent=True)
        for key, sw in getattr(self, "switches", {}).items():
            sw.setChecked(bool(getattr(a, key)), silent=True)
            sw.setEnabled(a.enabled)

    def _fill_static(self) -> None:
        s = self.history.summary()
        if s.get("games"):
            self.tile_wr.update_values(
                fmt_pct(s.get("winrate"), 1), f"{s['games']} 场 · KDA {s.get('kda', 0):.2f}", wr_color(s.get("winrate"))
            )
        else:
            self.tile_wr.update_values("-", "暂无本地记录")

    def on_state(self, st: Dict[str, Any]) -> None:
        connected = bool(st.get("connected"))
        phase = st.get("phase") or ""
        if hasattr(self, "cmd_title"):
            self.cmd_title.setText("客户端已连接" if connected else "游戏客户端未连接")
        if hasattr(self, "redetect_btn"):
            self.redetect_btn.setText("重新检测客户端")
        if hasattr(self, "cmd_dot"):
            self.cmd_dot.setStyleSheet(f"color: {T().accent if connected else T().text3}; font-size: 11px;")
            self.cmd_sub.setText(
                f"当前阶段：{PHASE_CN.get(phase, phase)} · 启动客户端后自动读取对局、战绩与海克斯数据"
                if connected else "未检测到客户端？点「重新检测客户端」立即重新扫描；若客户端以管理员身份运行，请同样以管理员身份运行本软件"
            )
    
        label = PHASE_CN.get(phase, phase or "未连接")
        champ = self.ds.champ(st.get("champion_id") or 0)
        self.tile_phase.update_values(
            label if st.get("connected") else "未连接",
            champ["name"] if champ else (st.get("summoner") or "等待官方客户端"),
            T().accent if st.get("connected") else T().text3,
        )
        ms = st.get("ocr_ms") or 0
        backend = st.get("ocr_backend") or "off"
        self.tile_ocr.update_values(
            f"{ms:.0f} ms" if ms else "-", f"{backend} · {PERF_PROFILES[self.s.perf_tier]['label']}"
        )
