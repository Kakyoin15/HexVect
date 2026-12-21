"""设置页：外观 / 性能 / 浮层 / 自动化 / 键位 / 数据源 / 关于。"""
from __future__ import annotations

import json
from typing import Any, Callable, Dict, Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QSizePolicy,
    QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)

from ...core import paths
from ...core.config import PERF_PROFILES, Settings
from ...core.theme import ACCENTS, PALETTES
from ...services.dataset import get_dataset
from ...services.session import GameSession
from ..widgets import (
    Chip, HLine, Label, PageHeader, Panel, Segmented, T, ToggleSwitch, clear_layout, fmt_pct, toast,
)


class SettingRow(QWidget):
    def __init__(self, title: str, desc: str = "", control: Optional[QWidget] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 4)
        lay.setSpacing(14)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(Label(title, 12, 500))
        if desc:
            d = Label(desc, 9, 400, T().text3)
            d.setWordWrap(True)
            d.setMinimumWidth(150)
            col.addWidget(d)
        lay.addLayout(col, 1)
        if control is not None:
            lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)


class Section(Panel):
    def __init__(self, title: str, desc: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=18, radius=14, spacing=4)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label(title, 14, 600))
        if desc:
            head.addWidget(Chip(desc, T().text3, T().bg3, size=9))
        head.addStretch(1)
        self.box.addLayout(head)
        self.box.addSpacing(4)
        self.box.addWidget(HLine())
        self.box.addSpacing(2)


class SettingsPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, win=None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.win = win
        self.ds = get_dataset()
        self._build()

    # ------------------------------------------------------------ 结构
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = PageHeader("设置", "改动即时生效并保存到本地", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        root.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(24, 6, 24, 18)
        body.setSpacing(16)

        # 左侧分类导航
        nav = QWidget()
        nav.setFixedWidth(190)
        nv = QVBoxLayout(nav)
        nv.setContentsMargins(0, 0, 0, 0)
        nv.setSpacing(3)
        self.nav_search = QLineEdit()
        self.nav_search.setPlaceholderText("搜索设置")
        self.nav_search.setFixedHeight(30)
        self.nav_search.textChanged.connect(self._filter_nav)
        nv.addWidget(self.nav_search)
        self.nav_buttons: Dict[str, QPushButton] = {}
        self._section_widgets: Dict[str, List[QWidget]] = {
            "通用": [self._account(), self._general()],
            "外观": [self._appearance()],
            "性能": [self._performance()],
            "键位": [self._flash()],
            "浮层": [self._overlay()],
            "自动化": [self._automation()],
            "快捷键与窗口": [self._shortcuts()],
            "隐私与直播": [self._privacy()],
            "帮助与反馈": [self._help()],
            "关于": [self._about()],
        }
        for name in self._section_widgets:
            b = QPushButton(name)
            b.setCheckable(True)
            b.setFixedHeight(40)
            b.clicked.connect(lambda _=False, n=name: self._show_section(n))
            self.nav_buttons[name] = b
            nv.addWidget(b)
        nv.addStretch(1)
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_scroll.setFixedWidth(190)
        nav_scroll.setWidget(nav)
        body.addWidget(nav_scroll)

        # 右侧详情
        self.right_scroll = QScrollArea()
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.right_host = QWidget()
        self.right_lay = QVBoxLayout(self.right_host)
        self.right_lay.setContentsMargins(0, 0, 0, 0)
        self.right_lay.setSpacing(12)
        self.right_scroll.setWidget(self.right_host)
        body.addWidget(self.right_scroll, 1)
        root.addLayout(body, 1)
        self._show_section("通用")

    def _show_section(self, name: str) -> None:
        if name not in self._section_widgets:
            return
        # 只把旧内容摘下，不删除：这些 Section 会被反复复用
        while self.right_lay.count():
            it = self.right_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
        for w in self._section_widgets[name]:
            self.right_lay.addWidget(w)
            w.show()
        self.right_lay.addStretch(1)
        for n, b in self.nav_buttons.items():
            b.setChecked(n == name)
            active = n == name
            b.setStyleSheet(
                f"text-align: left; padding: 8px 12px; border-radius: 10px; border: 1px solid "
                f"{'transparent' if not active else T().line2};"
                f"background: {T().accent_soft if active else 'transparent'};"
                f"color: {T().accent if active else T().text2}; font-size: 13px; font-weight: 500;"
            )
        self.right_scroll.verticalScrollBar().setValue(0)

    def _filter_nav(self, text: str) -> None:
        q = (text or "").strip().lower()
        for name, b in self.nav_buttons.items():
            b.setVisible(q in name.lower())

    def _sync_sidebar(self) -> None:
        try:
            if self.win is not None:
                self.win.sidebar.refresh_automation()
                home = self.win.pages.get("home")
                if home is not None and hasattr(home, "_sync_switches"):
                    home._sync_switches()  # noqa: SLF001
                    home._refresh_automation()  # noqa: SLF001
        except Exception:  # noqa: BLE001
            pass

    def _set_launch_mode(self, mode: str) -> None:
        self.s.client_launch_mode = mode
        self.s.save()

    def _set_bg_mode(self, i: int) -> None:
        modes = ["default", "wall_gold", "wall_blue", "wall_min", "custom"]
        self.s.background_mode = modes[i] if 0 <= i < len(modes) else "default"
        self.s.save()
        try:
            self.win.backdrop.refresh()
        except Exception:  # noqa: BLE001
            pass

    def _set_bg_path(self, value: str) -> None:
        value = (value or "").strip()
        if hasattr(self, "_bg_path_edit") and self._bg_path_edit.text() != value:
            self._bg_path_edit.setText(value)
        if value == self.s.background_path:
            return
        self.s.background_path = value
        self.s.save()
        if self.s.background_mode != "custom":
            return
        try:
            self.win.backdrop.refresh()
        except Exception:  # noqa: BLE001
            pass

    def _pick_bg(self) -> None:
        f, _ = QFileDialog.getOpenFileName(self, "选择壁纸", "", "图片 (*.png *.jpg *.jpeg *.webp)")
        if f:
            self._set_bg_path(f)

    def _set_close(self, value: str) -> None:
        self.s.close_action = value
        self.s.save()

    # ------------------------------------------------------------ 通用 / 客户端
    def _general(self) -> Section:
        sec = Section("客户端与网络", "本地连接与远程下载")
        compat = ToggleSwitch(self.s.compat_mode)
        compat.toggled.connect(lambda on: self._set_compat(on))
        sec.box.addWidget(SettingRow("界面兼容模式", "高 DPI / 远程桌面下控件错位时开启，需重启", compat))
        auto = ToggleSwitch(self.s.lcu.auto_discover)
        auto.toggled.connect(lambda on: self._set_lcu("auto_discover", on))
        sec.box.addWidget(SettingRow("自动连接游戏客户端", "通过 Lockfile 自动发现；关闭后只使用手动路径", auto))
        launch_seg = Segmented(["自动", "WeGame", "纯客户端"],
                               {"auto": 0, "wegame": 1, "client": 2}.get(self.s.client_launch_mode, 0))
        launch_seg.changed.connect(lambda i: self._set_launch_mode(["auto", "wegame", "client"][i]))
        sec.box.addWidget(SettingRow("启动方式", "WeGame：没开先启动 WeGame，再由 WeGame 拉起游戏；纯客户端：直接启动 Launcher\\Client.exe；自动：默认纯净客户端", launch_seg))

        path_row = QHBoxLayout()
        path_edit = QLineEdit(self.s.lcu.install_dir)
        path_edit.setPlaceholderText("留空 = 自动发现")
        path_edit.editingFinished.connect(lambda: self._set_lcu("install_dir", path_edit.text().strip()))
        path_row.addWidget(path_edit, 1)
        browse = QPushButton("选择目录")
        browse.setFixedHeight(28)
        browse.clicked.connect(self._pick_install_dir)
        path_row.addWidget(browse)
        path_host = QWidget()
        path_host.setLayout(path_row)
        sec.box.addWidget(SettingRow("客户端路径", "只在自动发现失败时使用", path_host))

        proxy = Segmented(["跟随系统", "关闭下载", "手动代理"],
                          {"system": 0, "off": 1, "manual": 2}.get(self.s.lcu.proxy_mode, 0))
        proxy.changed.connect(lambda i: self._set_lcu("proxy_mode", ["system", "off", "manual"][i]))
        sec.box.addWidget(SettingRow("网络代理", "只影响图标/原画下载；本地客户端连接始终直连", proxy))
        proxy_edit = QLineEdit(self.s.lcu.proxy_url)
        proxy_edit.setPlaceholderText("http://127.0.0.1:7890")
        proxy_edit.editingFinished.connect(lambda: self._set_lcu("proxy_url", proxy_edit.text().strip()))
        sec.box.addWidget(SettingRow("代理地址", "手动代理模式使用", proxy_edit))
        return sec

    def _set_compat(self, on: bool) -> None:
        self.s.compat_mode = bool(on)
        self.s.save()
        toast("重启后生效", 1600)

    def _pick_install_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择英雄联盟客户端目录", self.s.lcu.install_dir or "")
        if d:
            self._set_lcu("install_dir", d)

    def _set_lcu(self, key: str, value: Any) -> None:
        setattr(self.s.lcu, key, value)
        self.s.save()
        if key in ("proxy_mode", "proxy_url"):
            from ..icons import configure_proxy

            configure_proxy(self.s.lcu.proxy_mode, self.s.lcu.proxy_url)

    # ------------------------------------------------------------ 账号
    def _account(self) -> Section:
        sec = Section("大区互通", "查询用")
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(10)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(Label("查一下能和哪些区一起玩", 12, 500, T().text))
        hint = Label("国服合区后，同一联盟大区内可跨区加好友、组队；这里只查询，不保存任何设置。", 9, 400, T().text3)
        hint.setWordWrap(True)
        col.addWidget(hint)
        rl.addLayout(col, 1)
        btn = QPushButton("打开查询")
        btn.setFixedHeight(30)
        btn.clicked.connect(self._open_region)
        rl.addWidget(btn)
        sec.box.addWidget(row)
        return sec

    def _open_region(self) -> None:
        from ..dialogs.region import RegionDialog

        RegionDialog(self.window()).exec()

    # ------------------------------------------------------------ 外观
    def _appearance(self) -> Section:
        sec = Section("外观", "三套色板，选中即生效")
        pal_row = QWidget()
        pl = QHBoxLayout(pal_row)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        for key in ("gold", "white", "blue"):
            p = PALETTES[key]
            active = key == self.s.palette
            chip = Chip(p.label, T().accent if active else T().text2,
                        T().accent_soft if active else T().bg3, size=12)
            chip.setFixedHeight(32)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.mouseReleaseEvent = lambda e, k=key: self._set_palette(k)  # type: ignore[assignment]
            pl.addWidget(chip)
        pl.addStretch(1)
        sec.box.addWidget(SettingRow("色板", "金色 / 白色 / 蓝色", pal_row))

        bg_keys = ["default", "wall_gold", "wall_blue", "wall_min", "custom"]
        bg_modes = Segmented(["默认", "暗金", "深蓝", "极简", "自定义"],
                             bg_keys.index(self.s.background_mode) if self.s.background_mode in bg_keys else 0)
        bg_modes.changed.connect(self._set_bg_mode)
        sec.box.addWidget(SettingRow("背景", "三套内置壁纸；自定义壁纸只在本机读取，不会上传", bg_modes))
        bg_path = QLineEdit(self.s.background_path)
        self._bg_path_edit = bg_path
        bg_path.setPlaceholderText("自定义壁纸路径（png/jpg）")
        bg_path.editingFinished.connect(lambda: self._set_bg_path(bg_path.text().strip()))
        browse_bg = QPushButton("选择图片")
        browse_bg.setFixedHeight(28)
        browse_bg.clicked.connect(self._pick_bg)
        bg_row = QHBoxLayout()
        bg_row.addWidget(bg_path, 1)
        bg_row.addWidget(browse_bg)
        bg_host = QWidget()
        bg_host.setLayout(bg_row)
        sec.box.addWidget(SettingRow("壁纸文件", "只在「自定义壁纸」模式下使用", bg_host))

        close_seg = Segmented(["每次询问", "最小化到托盘", "直接退出"],
                              {"ask": 0, "tray": 1, "exit": 2}.get(self.s.close_action, 0))
        close_seg.changed.connect(lambda i: self._set_close(["ask", "tray", "exit"][i]))
        sec.box.addWidget(SettingRow("关闭主窗口时", "点右上角 × 的行为，可随时改", close_seg))
        return sec

    def _set_theme_mode(self, mode: str) -> None:
        self.s.theme_mode = mode
        self.s.save()
        self._rebuild()

    def _set_palette(self, key: str) -> None:
        if not key:
            return
        self.s.palette = key
        self.s.theme_mode = PALETTES[key].mode
        self.s.accent = {"gold": "amber", "white": "jade", "blue": "indigo"}.get(key, self.s.accent)
        self.s.save()
        self._rebuild()

    def _set_accent(self, key: str) -> None:
        self.s.accent = key
        self.s.save()
        self._rebuild()

    def _rebuild(self) -> None:
        if self.win is not None and hasattr(self.win, "rebuild_theme"):
            QTimer.singleShot(0, self.win.rebuild_theme)  # type: ignore[attr-defined]

    # ------------------------------------------------------------ 性能
    def _performance(self) -> Section:
        sec = Section("性能", "低配机器建议低配档")
        seg = Segmented(["低配", "均衡", "高配", "自定义"],
                        {"low": 0, "balanced": 1, "high": 2, "custom": 3}.get(self.s.perf_tier, 1))
        seg.changed.connect(lambda i: self._set_perf(["low", "balanced", "high", "custom"][i]))
        sec.box.addWidget(SettingRow("性能档位", PERF_PROFILES[self.s.perf_tier]["desc"], seg))

        self.perf_detail = Label(self._perf_text(), 10, 400, T().text3)
        self.perf_detail.setWordWrap(True)
        sec.box.addWidget(self.perf_detail)

        perf = self.s.perf()
        sec.box.addWidget(self._slider_row(
            "识别间隔", "越小越跟手，CPU 占用越高（仅在对局内生效）",
            80, 600, perf["ocr_interval_ms"], "ms", lambda v: self._set_custom("ocr_interval_ms", v)))
        sec.box.addWidget(self._slider_row(
            "浮层帧率", "浮层自身刷新率，与游戏帧数无关",
            4, 30, perf["overlay_fps"], "fps", lambda v: self._set_custom("overlay_fps", v)))
        sec.box.addWidget(self._slider_row(
            "截图缩放", "降低分辨率可显著减少识别耗时",
            50, 100, int(perf["capture_scale"] * 100), "%", lambda v: self._set_custom("capture_scale", v / 100)))
        return sec

    def _perf_text(self) -> str:
        p = self.s.perf()
        return (
            f"当前：OCR 每 {p['ocr_interval_ms']}ms 一次 · 截图 {int(p['capture_scale']*100)}% · "
            f"浮层 {p['overlay_fps']}fps · 动画{'开' if p['animations'] else '关'}"
        )

    def _slider_row(self, title: str, desc: str, lo: int, hi: int, val: int, suffix: str,
                    on_change: Callable[[int], None]) -> QWidget:
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setValue(max(lo, min(hi, val)))
        slider.setMinimumWidth(110)
        slider.setMaximumWidth(158)
        slider.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lab = Label(f"{slider.value()}{suffix}", 10, 500, T().text2, numeric=True)
        lab.setFixedWidth(48)
        lab.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def _changed(v: int) -> None:
            lab.setText(f"{v}{suffix}")
            on_change(v)

        slider.valueChanged.connect(_changed)
        lay.addWidget(slider)
        lay.addWidget(lab)
        return SettingRow(title, desc, box)

    def _set_perf(self, tier: str) -> None:
        self.s.perf_tier = tier
        self.s.save()
        self.session.refresh_perf()
        if hasattr(self, "perf_detail"):
            self.perf_detail.setText(self._perf_text())

    def _set_custom(self, key: str, value: Any) -> None:
        self.s.perf_custom[key] = value
        if self.s.perf_tier != "custom":
            self.s.perf_tier = "custom"
        self.s.save()
        self.session.refresh_perf()
        if hasattr(self, "perf_detail"):
            self.perf_detail.setText(self._perf_text())

    # ------------------------------------------------------------ 键位
    def _flash(self) -> Section:
        sec = Section("键位与召唤师技能", "键位偏好 + 本地样本推荐")
        seg = Segmented(["D 闪", "F 闪"], 0 if self.s.flash.main_key.upper() == "D" else 1)
        seg.changed.connect(lambda i: self._set_flash("main_key", "D" if i == 0 else "F"))
        sec.box.addWidget(SettingRow("主闪现键", "另一个键位留给雪球/疾跑", seg))

        s1 = ToggleSwitch(self.s.flash.apply_melee)
        s1.toggled.connect(lambda on: self._set_flash("apply_melee", on))
        sec.box.addWidget(SettingRow("近战：闪现 + 雪球", "首次选到近战时自动设置，之后尊重你的手动修改", s1))

        s2 = ToggleSwitch(self.s.flash.apply_ranged)
        s2.toggled.connect(lambda on: self._set_flash("apply_ranged", on))
        sec.box.addWidget(SettingRow("远程：闪现 + 疾跑", "法师/射手等远程定位", s2))
        try:
            from ...services.builds import recommend_spells

            info = recommend_spells(None, 3, None)
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 2, 0, 2)
            bl.setSpacing(4)
            head = "全对局样本" if info.get("scope") == "all" else "通用推荐"
            bl.addWidget(Label(f"召唤师技能推荐 · {head}（{info.get('games', 0)} 人次）", 10, 600, T().text2))
            for i, row in enumerate(info.get("rows") or []):
                hl = QHBoxLayout()
                hl.setSpacing(8)
                hl.addWidget(Label(str(row.get("label") or ""), 10, 700 if i == 0 else 500,
                                   "#E7B04A" if i == 0 else T().text2))
                if row.get("wr") is None:
                    metrics = "本地样本不足，按英雄定位给通用组合"
                else:
                    metrics = (
                        f"胜率 {fmt_pct(row.get('wr'), 1)} · 选取 {fmt_pct(row.get('pr'), 1)}"
                        f" · 收益 {float(row.get('ret') or 0) * 100:+.1f}%"
                    )
                ml = Label(metrics, 9, 400, T().text3)
                ml.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                hl.addWidget(ml, 1)
                bl.addLayout(hl)
            sec.box.addWidget(box)
        except Exception:  # noqa: BLE001
            pass
        sec.box.addWidget(
            Label("说明：游戏内召唤师技能无法通过官方接口修改，本项只记录你的偏好并在浮层提示，不会自动改客户端设置。", 9, 400, T().text3)
        )
        return sec

    def _set_flash(self, key: str, value: Any) -> None:
        setattr(self.s.flash, key, value)
        self.s.save()
        self._sync_sidebar()

    # ------------------------------------------------------------ 浮层
    def _overlay(self) -> Section:
        sec = Section("浮层", "克制、不遮挡")
        for key, title, desc in (
            ("champ_select", "选人阶段浮层", "候选英雄卡片、队友近期表现、开黑高亮"),
            ("augments", "海克斯三选一浮层", "优先级、胜率、选取率、组合"),
            ("shop", "商店出装浮层", "按已选海克斯推荐四个页签"),
            ("game_panel", "局内左侧栏", "键位/召唤师技能推荐 + 套路与配套海克斯；选人右侧/对局内显示"),
            ("dock_outside", "悬浮窗外侧贴边", "窗口化时停靠游戏窗口外侧（同高自适应）；全屏/无留白改为左边缘标签悬停展开"),
            ("post_game", "赛后浮层", "点赞与返回房间"),
            ("compact", "紧凑模式", "更小的卡片与更少的文字"),
            ("click_through", "点击穿透（推荐）", "浮层不拦截鼠标；关闭后可点击卡片"),
        ):
            sw = ToggleSwitch(bool(getattr(self.s.overlay, key)))
            sw.toggled.connect(lambda on, k=key: self._set_overlay(k, on))
            sec.box.addWidget(SettingRow(title, desc, sw))

        sec.box.addWidget(self._slider_row(
            "不透明度", "浮层整体透明度", 50, 100, self.s.overlay.opacity, "%",
            lambda v: self._set_overlay("opacity", v)))
        sec.box.addWidget(self._slider_row(
            "缩放", "浮层整体大小", 70, 130, self.s.overlay.scale, "%",
            lambda v: self._set_overlay("scale", v)))
        return sec

    def _set_overlay(self, key: str, value: Any) -> None:
        setattr(self.s.overlay, key, value)
        # 拖动滑杆时高频触发：250ms 防抖再落盘/应用，避免卡顿
        if not hasattr(self, "_overlay_timer"):
            self._overlay_timer = QTimer(self)
            self._overlay_timer.setSingleShot(True)
            self._overlay_timer.timeout.connect(self._apply_overlay)
        self._overlay_timer.start(250)

    def _apply_overlay(self) -> None:
        self.s.save()
        win = self.win
        hud = getattr(win, "hud", None) if win else None
        if hud is not None:
            hud.apply_settings()

    # ------------------------------------------------------------ 自动化
    def _automation(self) -> Section:
        sec = Section("自动化", "与首页同一套开关")
        self._auto_master = ToggleSwitch(self.s.automation.enabled)
        self._auto_master.toggled.connect(lambda on: self._set_auto("enabled", on))
        sec.box.addWidget(SettingRow("总开关", "关闭后下面各项都不生效", self._auto_master))
        self._auto_switches: Dict[str, ToggleSwitch] = {}
        for key, title, desc in (
            ("auto_accept", "自动接受对局", "就绪检查出现时接受"),
            ("auto_honor", "赛后自动点赞", "结算界面给队友点赞"),
            ("auto_play_again", "自动返回房间", "点完赞后自动返回房间，避免卡在界面回不到房间"),
        ):
            s2 = ToggleSwitch(bool(getattr(self.s.automation, key)))
            s2.toggled.connect(lambda on, k=key: self._set_auto(k, on))
            self._auto_switches[key] = s2
            sec.box.addWidget(SettingRow(title, desc, s2))
        sec.box.addWidget(
            Label("自动化通过客户端官方本地接口执行，存在被判定为第三方自动化的风险，请自行评估后开启。", 9, 400, T().text3)
        )
        self._sync_auto_switches()
        return sec

    def _sync_auto_switches(self) -> None:
        a = self.s.automation
        if hasattr(self, "_auto_master"):
            self._auto_master.setChecked(a.enabled, silent=True)
        for key, sw in getattr(self, "_auto_switches", {}).items():
            sw.setChecked(bool(getattr(a, key)), silent=True)
            sw.setEnabled(a.enabled)

    def _set_auto(self, key: str, value: Any) -> None:
        a = self.s.automation
        if key == "enabled":
            a.enabled = bool(value)
            for k in ("auto_accept", "auto_honor", "auto_play_again"):
                setattr(a, k, bool(value))
        else:
            setattr(a, key, value)
            if value and not a.enabled:
                a.enabled = True
        self.s.save()
        self._sync_auto_switches()
        self._sync_sidebar()

    # ------------------------------------------------------------ 快捷键与窗口
    def _shortcuts(self) -> Section:
        sec = Section("快捷键与窗口", "全局生效，不抢游戏焦点")
        for key, title in (("hotkey_aug", "海克斯浮层"), ("hotkey_shop", "装备浮层"), ("hotkey_damage", "赛后浮层")):
            edit = QLineEdit(getattr(self.s.overlay, key))
            edit.setFixedWidth(120)
            edit.editingFinished.connect(lambda k=key, e=edit: self._set_hotkey(k, e.text()))
            sec.box.addWidget(SettingRow(title, "示例：Alt+1 / Ctrl+Alt+Q", edit))
        return sec

    def _set_hotkey(self, key: str, value: str) -> None:
        setattr(self.s.overlay, key, value.strip())
        self.s.save()

    # ------------------------------------------------------------ 隐私与直播
    def _privacy(self) -> Section:
        sec = Section("隐私与直播", "只影响本助手显示，不修改游戏")
        sm = ToggleSwitch(self.s.streamer_mode)
        sm.toggled.connect(self._set_streamer)
        sec.box.addWidget(SettingRow("主播模式", "隐藏召唤师昵称与区服信息", sm))
        sc = ToggleSwitch(self.s.streamer_use_champion)
        sc.toggled.connect(lambda on: self._set_streamer_option("streamer_use_champion", on))
        sec.box.addWidget(SettingRow("用角色名代替玩家名", "需先开启主播模式；十人表与侧栏一起生效", sc))
        cp = ToggleSwitch(self.s.content_protection)
        cp.toggled.connect(self._set_content_protection)
        sec.box.addWidget(SettingRow("内容保护", "Windows 截图/录屏时主窗口显示为黑（仅主窗口）", cp))
        return sec

    def _set_streamer(self, on: bool) -> None:
        self.s.streamer_mode = bool(on)
        self.s.save()
        self._sync_sidebar()

    def _set_streamer_option(self, key: str, value: bool) -> None:
        setattr(self.s, key, bool(value))
        self.s.save()
        self._sync_sidebar()

    def _set_content_protection(self, on: bool) -> None:
        self.s.content_protection = bool(on)
        self.s.save()
        if self.win is not None:
            self.win.apply_privacy()

    # ------------------------------------------------------------ 帮助与反馈
    def _help(self) -> Section:
        sec = Section("帮助与反馈", "日志只在本机，不会自动上传")
        row = QHBoxLayout()
        row.setSpacing(8)
        for text, cb in (("导出设置", self._export_settings), ("打开日志目录", self._open_logs),
                         ("导出反馈 ZIP", self._export_feedback), ("更新日志", self._open_changelog)):
            b = QPushButton(text)
            b.setFixedHeight(28)
            b.clicked.connect(cb)
            row.addWidget(b)
        row.addStretch(1)
        sec.box.addLayout(row)
        return sec

    def _export_settings(self) -> None:
        f, _ = QFileDialog.getSaveFileName(self, "导出设置", "HexVect-settings.json", "JSON (*.json)")
        if f:
            self.s.save()
            import shutil

            shutil.copy2(paths.settings_path(), f)
            toast("设置已导出", 1800)

    def _open_logs(self) -> None:
        import os

        os.startfile(str(paths.log_path().parent))

    def _export_feedback(self) -> None:
        import zipfile

        f, _ = QFileDialog.getSaveFileName(self, "导出反馈", "HexVect-feedback.zip", "ZIP (*.zip)")
        if not f:
            return
        with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
            for pth in (paths.settings_path(), paths.log_path(), paths.history_path()):
                try:
                    if pth.exists():
                        z.write(pth, pth.name)
                except Exception:  # noqa: BLE001
                    pass
        toast("反馈包已导出（未上传）", 2200)

    def _open_changelog(self) -> None:
        import os

        p = paths.project_root() / "docs" / "HANDOFF.md" if hasattr(paths, "project_root") else None
        if p and p.exists():
            os.startfile(str(p))

    # ------------------------------------------------------------ 关于
    def _about(self) -> Section:
        sec = Section("关于", f"v{paths.VERSION}")
        meta = self.ds.meta or {}
        grid = QGridLayout()
        grid.setSpacing(6)
        info = [
            ("数据版本", f"PATCH {meta.get('patch','-')} · Data Dragon {meta.get('ddragon','-')}"),
            ("统计日期", str(meta.get("dataDate", "-"))),
            ("数据来源", "Riot Data Dragon（官方）+ 第三方公开统计快照"),
            ("本地数据目录", str(paths.user_dir())),
        ]
        for i, (k, v) in enumerate(info):
            grid.addWidget(Label(k, 10, 400, T().text3), i, 0)
            vv = Label(v, 10, 500, T().text2)
            vv.setWordWrap(True)
            grid.addWidget(vv, i, 1)
        sec.box.addLayout(grid)
        dev = Label(("开发者模式：已开启" if self.s.dev_mode else f"v{paths.VERSION} · 点击 5 次开启开发者模式"),
                    9, 400, T().text3)
        dev.setCursor(Qt.CursorShape.PointingHandCursor)
        count = {"n": 0}
        def _dev_click():
            count["n"] += 1
            if count["n"] >= 5:
                self.s.dev_mode = not self.s.dev_mode
                self.s.save()
                dev.setText("开发者模式：已开启" if self.s.dev_mode else f"v{paths.VERSION}")
                toast("开发者模式已切换", 1600)
        dev.mousePressEvent = lambda e: _dev_click()  # type: ignore[assignment]
        sec.box.addWidget(dev)
        sec.box.addWidget(HLine())
        sec.box.addWidget(Label("合规边界", 10, 600, T().text2))
        for line in (
            "只调用官方客户端本地接口（lockfile 端口 + 口令），不注入进程、不读游戏内存、不解析封包。",
            "只识别屏幕指定区域的中文文字；识别不到时显示「未识别」，不猜测。",
            "自动化默认关闭，开启前有风险提示，可随时逐项关闭。",
            "不修改客户端文件，不修改游戏配置文件，不做反作弊对抗。",
        ):
            lb = Label("· " + line, 9, 400, T().text3)
            lb.setWordWrap(True)
            sec.box.addWidget(lb)
        sec.box.addWidget(HLine())
        disc = Label(
            "免责声明：本工具与 Riot Games、腾讯游戏无关。数据来自公开统计，仅供参考；"
            "请遵守《英雄联盟》用户协议，因使用本工具产生的任何后果由使用者自行承担。",
            9, 400, T().text3,
        )
        disc.setWordWrap(True)
        sec.box.addWidget(disc)
        return sec

    def on_state(self, st: Dict[str, Any]) -> None:
        pass
