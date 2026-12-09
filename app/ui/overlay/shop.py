"""商店出装浮层：按已选海克斯给出四个页签，Ctrl+拖动可改位置并记住。"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from ...core.config import Settings
from ...core.theme import RARITY_CN, RARITY_COLORS, wr_color
from ...services.dataset import get_dataset
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import AugIcon, Avatar, Chip, HLine, ItemIcon, Label, T, clear_layout, fmt_num, fmt_pct
from .base import OverlayWindow

TABS = [("core", "核心出装"), ("synergy", "海克斯联动"), ("counter", "针对出装")]


class ShopOverlay(OverlayWindow):
    def __init__(self, settings: Settings, session: GameSession) -> None:
        super().__init__(settings, session, "shop")
        self.ds = get_dataset()
        self.icons = get_icons(settings.perf()["icon_download"])
        self.tab = settings.overlay.shop_tab or "core"
        if self.tab not in {k for k, _ in TABS}:
            self.tab = "core"
        self._drag: Optional[QPoint] = None
        self._drag_start = None
        self._drag_ts = 0.0
        self._picked: List[Dict[str, Any]] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(6)
        self.title = Label("出装推荐", 12, 700, T().text)
        head.addWidget(self.title)
        head.addStretch(1)
        self.hint = Label("Ctrl+拖动", 8, 400, T().text3)
        head.addWidget(self.hint)
        lay.addLayout(head)
        lay.addWidget(HLine())

        self.builds: Dict[str, List[Dict[str, Any]]] = {}
        self.tab_widget = QWidget()
        self.tab_lay = QHBoxLayout(self.tab_widget)
        self.tab_lay.setContentsMargins(0, 0, 0, 0)
        self.tab_lay.setSpacing(3)
        lay.addWidget(self.tab_widget)

        self.body = QWidget()
        self.body_lay = QVBoxLayout(self.body)
        self.body_lay.setContentsMargins(0, 0, 0, 0)
        self.body_lay.setSpacing(2)
        lay.addWidget(self.body, 1)

        self.note = Label("", 8, 400, T().text3)
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        # 页签/行都需要可点击，不能继承默认点击穿透
        self.set_click_through(False)

    # ---------------------------------------------------------- 交互
    def mousePressEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._drag = e.globalPosition().toPoint() - self.pos()
            self._drag_start = self.pos()
            self._drag_ts = time.monotonic()
            e.accept()

    def mouseMoveEvent(self, e):  # noqa: ANN001
        if self._drag is not None:
            self._drag_ts = time.monotonic()
            self.move(e.globalPosition().toPoint() - self._drag)
            e.accept()

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if self._drag is not None:
            self._drag = None
            self._drag_ts = 0.0
            sx, sy, sw, sh = self.screen_rect()
            self.s.overlay.offset_x = int((self.x() - sx) / max(1, sw) * 1000)
            self.s.overlay.offset_y = int((self.y() - sy) / max(1, sh) * 1000)
            self.s.save()
            e.accept()

    def dragging(self) -> bool:
        """Ctrl+拖动期间不要被 anchor_right 拉回原位。

        旧实现只看 `_drag is not None`：如果鼠标在窗口外松开、或拖动时切走焦点，
        release 事件收不到，`_drag` 就永久留着，之后 on_state 再也不会显示商店。
        """
        if self._drag is None:
            return False
        if time.monotonic() - self._drag_ts > 3.0:
            self._drag = None
            self._drag_start = None
            self._drag_ts = 0.0
            return False
        return True

    def hide_overlay(self) -> None:
        self._drag = None
        self._drag_ts = 0.0
        super().hide_overlay()

    def keyPressEvent(self, e):  # noqa: ANN001
        if e.key() == Qt.Key.Key_Escape:
            self.hide()

    def show_overlay(self) -> None:
        # 先让窗口真正显示，再渲染内容：即使出装数据异常，也不能出现“永远不弹”的死状态。
        self.set_click_through(False)
        super().show_overlay()
        if self.builds:
            try:
                self._render_body()
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------- 数据
    def set_builds(self, builds: Dict[str, List[Dict[str, Any]]], champion: Optional[Dict[str, Any]],
                   picked: List[Dict[str, Any]]) -> None:
        import json

        sig = (champion.get("id") if champion else 0, tuple(a.get("id") for a in picked),
               self.tab, json.dumps(builds, ensure_ascii=False, sort_keys=True, default=str))
        if getattr(self, "_build_sig", None) == sig:
            return
        self._build_sig = sig
        self.builds = builds
        self._picked = list(picked)
        self.title.setText(f"出装推荐 · {champion['name'] if champion else '—'}")
        self._render_tabs()
        self._render_body()

    def _render_tabs(self) -> None:
        clear_layout(self.tab_lay)
        for key, label in TABS:
            active = key == self.tab
            c = Chip(label, T().accent if active else T().text2, T().accent_soft if active else T().bg3, size=11)
            c.setFixedHeight(26)
            c.setCursor(Qt.CursorShape.PointingHandCursor)
            c.mouseReleaseEvent = lambda e, k=key: self._switch(k)  # type: ignore[assignment]
            self.tab_lay.addWidget(c)
        self.tab_lay.addStretch(1)

    def _render_body(self) -> None:
        """页签切换和首次显示走同一套渲染，避免第一次 10 件、第二次 7 件。"""
        tags = QWidget()
        tl = QHBoxLayout(tags)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(4)
        for a in self._picked[:4]:
            c = Chip(a.get("name", ""), RARITY_COLORS.get(a.get("rarity", "gold"), "#E5B053"), T().bg3, size=10)
            c.setFixedHeight(24)
            tl.addWidget(c)
        tl.addStretch(1)

        clear_layout(self.body_lay)
        self.body_lay.addWidget(tags)
        rows = self.builds.get(self.tab) or []
        self._rendered_ids = set()
        groups = (self.builds.get("core_groups") or []) if self.tab == "core" else []
        rendered = 0
        counter_note = ""
        if self.tab == "counter":
            counter_note = str(self.builds.get("counter_note") or "")
            if counter_note:
                summary = Label(counter_note, 9, 500, T().text3)
                summary.setWordWrap(True)
                self.body_lay.addWidget(summary)
            for it in rows[:6]:
                self.body_lay.addWidget(self._counter_row(it))
                rendered += 1
            if not rows:
                self.body_lay.addWidget(
                    Label("敌方阵容未取到，或当前没有需要针对的出装", 9, 400, T().text3)
                )
        elif rows:
            if self.tab == "core" and groups:
                # 核心出装按流派分组；用户要能一眼看出特效/暴击/穿甲/AP/坦克。
                for g in groups:
                    if rendered >= 10:
                        break
                    items = list(g.get("items") or [])[: 10 - rendered]
                    if not items:
                        continue
                    self.body_lay.addWidget(self._group_header(str(g.get("title") or "输出"), len(items)))
                    for it in items:
                        self.body_lay.addWidget(self._row(it))
                        rendered += 1
            else:
                for it in rows[:10]:
                    iid = int(it.get("id") or 0)
                    if self.tab == "core" and iid:
                        if iid in getattr(self, "_rendered_ids", set()):
                            continue
                        self._rendered_ids.add(iid)
                    self.body_lay.addWidget(self._row(it))
                    rendered += 1
        else:
            if self.tab == "synergy":
                self.body_lay.addWidget(Label("还没有可用的联动样本；选完海克斯后会自动按你选的海克斯过滤",
                                              9, 400, T().text3))
            else:
                self.body_lay.addWidget(Label("样本不足", 9, 400, T().text3))
        self.body_lay.addStretch(1)

        note = self.builds.get("transform_note")
        if not note:
            if self.tab == "synergy":
                if self._picked and rows:
                    note = "已按本局已选海克斯过滤；只展示与该海克斯相关的装备样本。"
                elif self._picked:
                    note = "当前已选海克斯没有匹配到装备样本，不拿通用联动硬凑。"
                else:
                    note = "选完海克斯后，这里只显示与已选海克斯相关的装备。"
            elif self.tab == "counter":
                note = "根据敌方阵容与已选海克斯；回复/护盾≥2 才针对性推荐。"
            else:
                # 用户要求删除原来“按流派分组；条件样本胜率…”的底部说明
                note = ""
        self.note.setText(note)

        # 以前 fit_content(min_h=屏幕 30%) 会让空页签也撑成大块空白；
        # 现在按实际行数算高度，空联动页保持紧凑。
        sh = self.screen_rect()[3]
        headers = len(groups) if self.tab == "core" and groups else 0
        row_h = 46 if self.tab == "counter" else 34
        extra = 82 + rendered * row_h + headers * 20 + (24 if counter_note else 0)
        self.setFixedHeight(min(int(sh * 0.86), max(170, extra)))

    def _counter_row(self, it: Dict[str, Any]) -> QWidget:
        w = QWidget()
        w.setMinimumHeight(44)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(8)
        iid = int(it.get("id") or 0)
        icon = ItemIcon(32)
        icon.set(self.icons.item(iid, 64), str(iid))
        lay.addWidget(icon)
        col = QVBoxLayout()
        col.setSpacing(1)
        name = Label(it.get("name") or f"装备 {iid}", 11, 500, T().text)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        col.addWidget(name)
        reason = Label(it.get("reason") or "", 8, 400, T().text3)
        reason.setWordWrap(True)
        col.addWidget(reason)
        lay.addLayout(col, 1)
        cat = Chip(it.get("category") or "针对", T().accent, T().accent_soft, size=8)
        cat.setFixedHeight(20)
        lay.addWidget(cat)
        return w

    def _group_header(self, title: str, count: int) -> QWidget:
        w = QWidget()
        w.setFixedHeight(20)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(2, 4, 2, 0)
        lay.setSpacing(6)
        bar = QWidget()
        bar.setFixedSize(3, 12)
        bar.setStyleSheet(f"background: {T().accent}; border-radius: 1px;")
        lay.addWidget(bar)
        lay.addWidget(Label(title, 10, 700, T().accent))
        lay.addWidget(Label(str(count), 8, 400, T().text3, numeric=True))
        lay.addStretch(1)
        return w

    def _row(self, it: Dict[str, Any]) -> QWidget:
        w = QWidget()
        w.setMinimumHeight(34)
        lay = QHBoxLayout(w)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(8)
        name = it.get("name") or ""
        aid = int(it.get("augment_id") or 0)
        if aid:
            ic = AugIcon(34)
            ic.set_augment(self.ds.aug(aid) or {"id": aid, "name": name, "rarity": "gold"}, self.icons)
        else:
            ic = Avatar(34, 9)
            iid = it.get("id") or 0
            # 推荐行有时只有名字没有 id：按名字反查一次，避免图标空成文字占位
            if (not iid or not self.ds.item(iid)) and name:
                for key, item in self.ds.items.items():
                    if item.get("name") == name:
                        iid = key
                        break
            ic.set(self.icons.item(iid, 48) if iid else None, name[:1] or "?", "")
        lay.addWidget(ic)
        col = QVBoxLayout()
        col.setSpacing(0)
        nm = Label(it.get("name") or "-", 12, 600, T().text)
        nm.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        col.addWidget(nm)
        sub = str(it.get("sub") or "")
        if sub:
            sb = Label(sub, 8, 400, T().text3)
            sb.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            col.addWidget(sb)
        lay.addLayout(col, 1)
        if it.get("stat"):
            d = it.get("delta")
            if d is None:
                lay.addWidget(Label(fmt_pct(it.get("wr"), 1), 10, 600, wr_color(it.get("wr")), numeric=True))
            else:
                col2 = "#E4572E" if d > 0.004 else ("#3E9C8F" if d < -0.004 else T().text2)
                lay.addWidget(Label(f"{d*100:+.1f}pp", 10, 600, col2, numeric=True))
            n = Label(fmt_num(it.get("n")), 8, 400, T().text3, numeric=True)
            n.setFixedWidth(36)
            n.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            lay.addWidget(n)
        else:
            lay.addWidget(Chip("思路", T().text3, T().bg3, size=8))
        return w

    def _switch(self, key: str) -> None:
        self.tab = key
        self.s.overlay.shop_tab = key
        self.s.save()
        self._rebuild_tabs()

    def _rebuild_tabs(self) -> None:
        self._render_tabs()
        self._render_body()

    def anchor_right(self) -> None:
        # 贴在商店面板右侧，随商店一起出现/消失；比旧版更宽，五个页签都能看清
        reg = self.session.region("shop")
        x = max(0.64, reg.x + reg.w + 0.005)
        self.anchor(min(0.70, x), max(0.06, reg.y + 0.01), 0.29, 0.55)
