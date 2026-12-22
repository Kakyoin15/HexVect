"""战绩页：左侧对局列表 + 右侧整局详情（十人数据、雷达、装备、海克斯）。"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QLabel, QToolTip,
    QSizePolicy,
    QFrame, QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ...core import paths
from ...core.config import Settings
from ...core.theme import wr_color
from ...services import social
from ...services.dataset import get_dataset
from ...services.history import MatchRecord, RatingService, get_history
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import (
    AugIcon, Avatar, Chip, CountUp, ElideLabel, EmptyState, HLine, ItemIcon, Label, MiniTag,
    ElideLabel, PageHeader, Panel, RadarChart, ResponsiveRow, ScrollPage, T, clear_layout, fmt_num, fmt_pct,
    toast,
)

WIN_COLOR = "#2E8B6E"   # 胜利用绿色
SVP_COLOR = "#D14B3E"   # SVP 用红色，和 MVP 的金色区分

# 十人表列宽：表头与行共用，保证严格对齐
COL_PLAYER, COL_DMG, COL_TAKEN, COL_GOLD, COL_ITEM = 170, 44, 44, 40, 96
STRETCH = (26, 10, 10, 9, 15)
LOSE_COLOR = "#D14B3E"  # 失败用红色
GOLD = "#C08A2E"


def _ago(ts: float) -> str:
    d = max(0, int(time.time() - ts))
    if d < 60:
        return "刚刚"
    if d < 3600:
        return f"{d // 60} 分钟前"
    if d < 86400:
        return f"{d // 3600} 小时前"
    if d < 86400 * 7:
        return f"{d // 86400} 天前"
    return time.strftime("%m-%d %H:%M", time.localtime(ts))


def _mvp_badge(rec: MatchRecord) -> str:
    """整局：胜方最高分 = MVP，败方最高分 = SVP；我是哪一个就在列表里标出来。"""
    from ...services.history import player_score

    rows = rec.players or []
    if len(rows) < 6 or not rec.me_puuid:
        return ""
    mine = next((p for p in rows if p.get("puuid") == rec.me_puuid), None)
    if mine is None:
        return ""
    team = [p for p in rows if p.get("team") == mine.get("team")]
    if not team:
        return ""
    best = max(team, key=player_score)
    if best.get("puuid") != rec.me_puuid:
        return ""
    return "MVP" if rec.win else "SVP"


def _dur(sec: int) -> str:
    sec = int(sec or 0)
    return f"{sec // 60}:{sec % 60:02d}"


class RecordRow(QWidget):
    clicked = Signal(object)

    def __init__(self, rec: MatchRecord, ds, icons, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.rec = rec
        self._selected = False
        self._hover = False
        self.setFixedHeight(58)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 10, 6)
        lay.setSpacing(10)

        champ = ds.champ(rec.champion_id) or {}
        av = Avatar(34, 9)
        av.set(icons.champion(rec.champion_id, 68), champ.get("name", "?"), champ.get("tier") or "")
        lay.addWidget(av)

        col = QVBoxLayout()
        col.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(Label(champ.get("name") or f"#{rec.champion_id}", 12, 600, T().text))
        if rec.demo:
            top.addWidget(Chip("演示", T().text3, T().bg3, size=8))
        badge = _mvp_badge(rec)
        if badge:
            top.addWidget(MiniTag(badge, GOLD if badge == "MVP" else SVP_COLOR))
        top.addStretch(1)
        col.addLayout(top)
        sub = QHBoxLayout()
        sub.setSpacing(6)
        sub.addWidget(Label("胜利" if rec.win else "失败", 9, 600, WIN_COLOR if rec.win else LOSE_COLOR))
        sub.addWidget(Label(f"{rec.kills}/{rec.deaths}/{rec.assists}", 9, 500, T().text2, numeric=True))
        sub.addStretch(1)
        dur = Label(f"⏱ {_dur(rec.duration)}", 9, 400, T().text3, numeric=True)
        sub.addWidget(dur)
        col.addLayout(sub)
        lay.addLayout(col, 1)
        tm = Label(_ago(rec.ts), 9, 400, T().text3)
        lay.addWidget(tm)

    def set_selected(self, on: bool) -> None:
        self._selected = on
        self.update()

    def enterEvent(self, e):  # noqa: ANN001
        self._hover = True
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):  # noqa: ANN001
        self._hover = False
        self.update()
        super().leaveEvent(e)

    def mouseReleaseEvent(self, e):  # noqa: ANN001
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.rec)
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):  # noqa: ANN001
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._selected:
            p.setPen(QPen(QColor(t.accent_line), 1))
            p.setBrush(QColor(t.accent_soft))
            p.drawRoundedRect(QRectF(0.5, 1.5, self.width() - 1, self.height() - 3), 9, 9)
        elif self._hover:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.hover))
            p.drawRoundedRect(QRectF(0.5, 1.5, self.width() - 1, self.height() - 3), 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(WIN_COLOR if self.rec.win else LOSE_COLOR))
        p.drawRoundedRect(QRectF(4, 12, 3, self.height() - 24), 1.5, 1.5)
        p.end()


class StatCell(QWidget):
    def __init__(self, title: str, value: int = 0, fmt: str = "{}", color: Optional[str] = None,
                 suffix: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.title = title
        self.setMinimumWidth(70)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(Label(title, 9, 400, T().text3))
        row = QHBoxLayout()
        row.setSpacing(2)
        self.num = CountUp(value, fmt, 15, 600, color or T().text, serif=True)
        row.addWidget(self.num)
        if suffix:
            row.addWidget(Label(suffix, 9, 400, T().text3))
        row.addStretch(1)
        lay.addLayout(row)

    def set_value(self, value: float, text: Optional[str] = None) -> None:
        if text is not None:
            self.num._anim.stop()
            self.num.setText(text)
            return
        self.num.set_value(int(value))


class ReviewPreviewDialog(QDialog):
    """复盘图预览：先看效果，再决定保存/复制。"""

    def __init__(self, image: QImage, default_name: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.image = image
        self.default_name = default_name
        self.setWindowTitle("复盘图预览")
        self.setModal(True)
        self.resize(980, 820)
        self.setStyleSheet(f"QDialog {{ background: {T().bg0}; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label("复盘图预览", 16, 700, T().text))
        head.addWidget(Chip(f"{image.width()} × {image.height()}", T().text3, T().bg3, size=9))
        head.addStretch(1)
        lay.addLayout(head)
        tip = Label("确认构图后再保存；保存时会同时复制到剪贴板。", 9, 400, T().text3)
        lay.addWidget(tip)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet(f"QScrollArea {{ background: {T().bg1}; border-radius: 10px; }}")
        holder = QWidget()
        holder.setStyleSheet(f"background: {T().bg1};")
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(12, 12, 12, 12)
        hl.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        pic = QLabel()
        pix = QPixmap.fromImage(image)
        dpr = pix.devicePixelRatio() or 1.0
        target = int(900 * dpr)
        if pix.width() > target:
            pix = pix.scaledToWidth(target, Qt.TransformationMode.SmoothTransformation)
        pic.setPixmap(pix)
        pic.setFixedSize(int(pix.width() / dpr), int(pix.height() / dpr))
        hl.addWidget(pic)
        scroll.setWidget(holder)
        lay.addWidget(scroll, 1)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        save = QPushButton("保存图片")
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        copy = QPushButton("复制")
        copy.clicked.connect(self._copy)
        close = QPushButton("关闭")
        close.clicked.connect(self.reject)
        for b in (copy, close, save):
            b.setFixedHeight(34)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        lay.addLayout(row)

    def _copy(self) -> None:
        QApplication.clipboard().setPixmap(QPixmap.fromImage(self.image))
        toast("复盘图已复制到剪贴板")

    def _save(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "保存复盘图", self.default_name, "PNG 图片 (*.png)")
        if not path:
            return
        if self.image.save(path, "PNG"):
            QApplication.clipboard().setPixmap(QPixmap.fromImage(self.image))
            toast("复盘图已保存并复制到剪贴板")
        else:
            toast("保存失败")


class ClientLaunchCard(Panel):
    """未连接客户端时的启动卡：检测本机客户端，启动后由 session 自动导入最近战绩。"""

    def __init__(self, page: "HistoryPage", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent, padding=18, radius=14, spacing=10)
        self.page = page
        self.setMaximumWidth(580)
        from ...services import launcher

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label("连接英雄联盟客户端", 15, 700, T().text))
        head.addStretch(1)
        head.addWidget(Chip(f"v{paths.VERSION}",
                            T().text3, T().bg3, size=9))
        self.box.addLayout(head)
        sub = Label("启动并登录后，自动读取最近 20 局战绩；不注入、不修改客户端。", 9, 400, T().text3)
        sub.setWordWrap(True)
        self.box.addWidget(sub)
        self.box.addWidget(HLine())
        cands = []
        try:
            cands = launcher.detect()
        except Exception:  # noqa: BLE001
            pass
        if cands:
            for label, path in cands[:2]:
                row = QHBoxLayout()
                row.setSpacing(8)
                icon = Label("▷", 12, 600, T().accent)
                icon.setFixedWidth(18)
                row.addWidget(icon)
                col = QVBoxLayout()
                col.setSpacing(0)
                col.addWidget(Label(label, 10, 600, T().text2))
                path_lb = ElideLabel(path, 8, 400, T().text3)
                path_lb.setToolTip(path)
                col.addWidget(path_lb)
                row.addLayout(col, 1)
                b = QPushButton("启动")
                b.setFixedSize(58, 28)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.clicked.connect(lambda _=False, p=path: self._launch(p))
                row.addWidget(b)
                self.box.addLayout(row)
        else:
            hint = Label("未检测到客户端路径。可点下方按钮手动选择 LeagueClient.exe / 启动器。", 9, 400, T().text3)
            hint.setWordWrap(True)
            self.box.addWidget(hint)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        pick = QPushButton("选择客户端")
        pick.setFixedHeight(32)
        pick.setCursor(Qt.CursorShape.PointingHandCursor)
        pick.clicked.connect(self._pick)
        btns.addWidget(pick)
        main = QPushButton("启动游戏客户端")
        main.setObjectName("Primary")
        main.setFixedHeight(32)
        main.setCursor(Qt.CursorShape.PointingHandCursor)
        main.clicked.connect(lambda: self._launch(cands[0][1] if cands else ""))
        btns.addWidget(main, 1)
        self.box.addLayout(btns)
        tip = Label("启动后保持本工具运行；客户端登录完成会自动连接。", 8, 400, T().text3)
        self.box.addWidget(tip)
        self._cands = cands

    def _pick(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择英雄联盟客户端", "", "客户端 (*.exe)")
        if path:
            self._launch(path)

    def _launch(self, path: str) -> None:
        from ...services import launcher

        if not path:
            self._pick()
            return
        ok, msg = launcher.launch(path)
        toast("已启动客户端，连接后自动读取最近战绩" if ok else f"启动失败：{msg}", 3200)


class HistoryPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.ds = get_dataset()
        self.store = get_history()
        self.icons = get_icons(settings.perf()["icon_download"])
        self.rating = RatingService(self.store)
        self.current: Optional[MatchRecord] = None
        self.rows: List[RecordRow] = []
        self._connected: Optional[bool] = None
        self._pending_icons: List[tuple] = []
        self._build()
        self._icon_timer = QTimer(self)
        self._icon_timer.setInterval(1100)
        self._icon_timer.timeout.connect(self._refresh_icons)
        self._icon_timer.start()
        self._enrich_timer = QTimer(self)
        self._enrich_timer.setInterval(360)
        self._enrich_timer.timeout.connect(self._enrich_step)
        self._fill_summary()
        self._render_list()
        if self.store.records:
            # 首屏先出列表，详情延后一帧，避免第一次点进战绩卡半秒
            QTimer.singleShot(0, lambda: self._select(self.store.records[0]) if self.store.records else None)

    # ------------------------------------------------------------ 结构
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = PageHeader("战绩", "本地记录 · 整局详情 · 隐藏分估算", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        self.query = QLineEdit()
        self.query.setPlaceholderText("查询玩家  昵称#编号")
        self.query.setFixedWidth(220)
        self.query.setFixedHeight(30)
        self.query.returnPressed.connect(self._do_query)
        head.add_action(self.query)
        share = QPushButton("复盘图")
        share.setFixedHeight(30)
        share.clicked.connect(self._share_image)
        head.add_action(share)
        refetch = QPushButton("刷新详情")
        refetch.setFixedHeight(30)
        refetch.clicked.connect(self._refetch_all)
        head.add_action(refetch)
        refresh = QPushButton("刷新")
        refresh.setFixedHeight(30)
        refresh.clicked.connect(self._refresh_history)
        head.add_action(refresh)
        root.addWidget(head)

        scroll = ScrollPage(margins=24)
        body = scroll.body
        root.addWidget(scroll, 1)

        self.summary = Panel(padding=14, radius=13, direction="h")
        self.summary.box.setSpacing(20)
        body.addWidget(self.summary)

        self.list_panel = Panel(padding=10, radius=13, spacing=6)
        self.list_panel.setMinimumWidth(260)
        head_row = QHBoxLayout()
        head_row.setSpacing(8)
        head_row.addWidget(Label("对局", 13, 600, T().text))
        self.list_meta = Label("", 9, 400, T().text3)
        head_row.addWidget(self.list_meta)
        head_row.addStretch(1)
        self.list_panel.box.addLayout(head_row)
        self.list_panel.box.addWidget(HLine(dotted=True))

        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        sc.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        host = QWidget()
        self.list_lay = QVBoxLayout(host)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(2)
        self.list_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        sc.setWidget(host)
        self.list_panel.box.addWidget(sc, 1)

        self.detail = Panel(padding=16, radius=14, spacing=8)
        self.detail.setMinimumWidth(430)
        self.detail_body = QVBoxLayout()
        self.detail_body.setSpacing(10)
        self.detail.box.addLayout(self.detail_body)

        self.list_panel.setMinimumHeight(380)
        # 十人表本身较宽：窗口 <1180 时改为上下堆叠，详情占满整宽，避免列被挤压重叠
        self.row_main = ResponsiveRow(self.list_panel, self.detail, ratio=(2, 3), breakpoint=800,
                                      auto=False)
        body.addWidget(self.row_main, 1)
        body.addStretch(1)

    # ------------------------------------------------------------ 汇总
    def _fill_summary(self) -> None:
        clear_layout(self.summary.box)
        recent = self.store.records[:20]
        wr = (sum(1 for r in recent if r.win) / len(recent)) if recent else None
        kda = (sum(r.kda for r in recent) / len(recent)) if recent else None
        dmg = (sum(r.damage for r in recent) / len(recent)) if recent else 0
        gold = 0
        for r in recent:
            me = next((p for p in (r.players or []) if p.get("puuid") and p.get("puuid") == getattr(r, "me_puuid", "")), None)
            gold += int((me or {}).get("gold") or 0)
        for title, value, color in (
            ("近 20 场胜率", fmt_pct(wr, 0), wr_color(wr)),
            ("平均 KDA", f"{kda:.2f}" if kda else "-", T().text),
            ("场均伤害", fmt_num(dmg) if dmg else "-", T().text2),
            ("场均经济", fmt_num(gold / max(1, len(recent))) if gold else "-", T().text2),
            ("总场次", str(len(self.store.records)), T().text2),
        ):
            box = QVBoxLayout()
            box.setSpacing(1)
            box.addWidget(Label(title, 9, 400, T().text3))
            box.addWidget(Label(value, 16, 600, color, numeric=True, serif=True))
            holder = QWidget()
            holder.setLayout(box)
            self.summary.box.addWidget(holder, 1)
        self.summary.box.addStretch(1)

    # ------------------------------------------------------------ 列表
    def _refresh_history(self) -> None:
        try:
            self.session.refresh_history()
        except Exception:  # noqa: BLE001
            pass
        self._reload(force=True)

    def _reload(self, force: bool = True) -> None:
        from ...core import paths

        p = paths.history_path()
        try:
            stamp = p.stat().st_mtime_ns if p.exists() else 0
        except Exception:  # noqa: BLE001
            stamp = 0
        if not force and stamp == getattr(self, "_stamp", None):
            return
        self._stamp = stamp
        self.store.load()
        self._fill_summary()
        self._render_list()
        if self.store.records:
            # 首屏先出列表，详情延后一帧，避免第一次点进战绩卡半秒
            QTimer.singleShot(0, lambda: self._select(self.store.records[0]) if self.store.records else None)

    def _render_list(self) -> None:
        sig = (len(self.store.records), self.store.records[0].id if self.store.records else 0)
        if getattr(self, "_list_sig", None) == sig:
            return
        self._list_sig = sig
        for r in self.rows:
            r.hide()
            r.deleteLater()
        self.rows = []
        for rec in self.store.records[:24]:
            row = RecordRow(rec, self.ds, self.icons)
            row.clicked.connect(self._select)
            self.list_lay.addWidget(row)
            self.rows.append(row)
            if self.current is not None and rec.id == self.current.id:
                row.set_selected(True)
        self.list_meta.setText(f"{len(self.store.records)} 场" if self.store.records else "")
        if not self.store.records:
            if getattr(self, "_connected", False):
                self.list_lay.addWidget(EmptyState("还没有对局", "再打一局，结算后会自动记录"))
            else:
                self.list_lay.addWidget(EmptyState("连接客户端后显示", "启动并登录英雄联盟客户端，会自动读取最近 20 局战绩"))
                clear_layout(self.detail_body)
                wrap = QWidget()
                wl = QVBoxLayout(wrap)
                wl.setContentsMargins(0, 18, 0, 18)
                wl.addStretch(1)
                wl.addWidget(ClientLaunchCard(self), 0, Qt.AlignmentFlag.AlignHCenter)
                wl.addStretch(2)
                self.detail_body.addWidget(wrap)

    def _select(self, rec: MatchRecord) -> None:
        QToolTip.hideText()
        self.current = rec
        for row in self.rows:
            row.set_selected(row.rec.id == rec.id)
        # 关掉中间重绘：一次构建完成再上屏，避免点击时闪白/闪空
        self.detail.setUpdatesEnabled(False)
        try:
            self._fill_detail(rec)
        finally:
            self.detail.setUpdatesEnabled(True)
            self.detail.update()
        # 窄窗时两栏是上下堆叠，点完列表要能立刻看到详情
        self._sync_list_height()
        if getattr(self, "row_main", None) is not None and not self.row_main.is_horizontal():
            from PySide6.QtCore import QTimer as _QTimer

            _QTimer.singleShot(30, lambda: self._scroll_to_detail())
        if len(rec.players or []) < 3 and self.session.client is not None and str(rec.id).isdigit():
            self._enrich(rec)

    def _scroll_to_detail(self) -> None:
        parent = self.parentWidget()
        while parent is not None and not hasattr(parent, "ensureWidgetVisible"):
            parent = parent.parentWidget()
        if parent is not None and hasattr(parent, "ensureWidgetVisible"):
            parent.ensureWidgetVisible(self.detail, 0, 12)

    def _refetch_all(self) -> None:
        """重新拉最近若干局的十人详情（用于旧记录补全 / 修正字段）。"""
        from ...services.history import record_from_match_history

        client = self.session.client
        if client is None:
            toast("客户端未连接", 2000)
            return
        done = 0
        for rec in list(self.store.records[:20]):
            if not str(rec.id).isdigit():
                continue
            detail = client.game_detail(int(rec.id))
            if not detail:
                continue
            fresh = record_from_match_history(detail, getattr(self.session, "_puuid", ""))
            if fresh is not None and len(fresh.players) >= 3:
                self.store.replace(fresh)
                done += 1
        self._reload()
        toast(f"已刷新 {done} 局详情", 2400)

    def _enrich_step(self) -> None:
        if self.session.client is None:
            self._enrich_timer.stop()
            return
        target = next((r for r in self.store.records[:20]
                       if len(r.players or []) < 3 and str(r.id).isdigit()), None)
        if target is None:
            self._enrich_timer.stop()
            return
        self._enrich(target, keep_selection=True)

    def _enrich(self, rec: MatchRecord, keep_selection: bool = False) -> None:
        """列表接口只给本人；点开某局时用 gameId 拉十人详情补全。"""
        from ...services.history import record_from_match_history

        detail = self.session.client.game_detail(int(rec.id)) if self.session.client else None
        if not detail:
            return
        fresh = record_from_match_history(detail, getattr(self.session, "_puuid", ""))
        if fresh is None or len(fresh.players) < 3:
            return
        self.store.replace(fresh)
        if keep_selection:
            if self.current is not None and self.current.id == fresh.id:
                self.current = fresh
                self._fill_detail(fresh)
            for row in self.rows:
                if row.rec.id == fresh.id:
                    row.rec = fresh
            return
        if self.current is not None and self.current.id == fresh.id:
            self.current = fresh
            self._fill_detail(fresh)

    # ------------------------------------------------------------ 详情
    def _fill_detail(self, rec: MatchRecord) -> None:
        clear_layout(self.detail_body)
        self._detail_gen = getattr(self, "_detail_gen", 0) + 1
        champ = self.ds.champ(rec.champion_id) or {}
        players = rec.players or []
        my_puuid = getattr(self.session, "_puuid", "")
        my_row = next((p for p in players if p.get("puuid") and my_puuid and p.get("puuid") == my_puuid), None)
        if my_row is None:
            my_row = next((p for p in players if p.get("team") == 1
                           and int(p.get("champion") or 0) == int(rec.champion_id or 0)), None)
        if my_row is None:
            my_row = next((p for p in players if p.get("team") == 1), None)
        self._last_players = players
        self._last_my = my_row or {}
        self._last_champ = champ
        my_gold = int((my_row or {}).get("gold") or 0)
        my_cs = int((my_row or {}).get("cs") or 0)

        head = QHBoxLayout()
        head.setSpacing(10)
        av = Avatar(46, 12)
        av.set(self.icons.champion(rec.champion_id, 92), champ.get("name", "?"), champ.get("tier") or "")
        head.addWidget(av)
        col = QVBoxLayout()
        col.setSpacing(2)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(Label("胜利" if rec.win else "失败", 15, 600, WIN_COLOR if rec.win else LOSE_COLOR))
        line.addWidget(Label(champ.get("name") or "-", 14, 600, T().text))
        if rec.demo:
            line.addWidget(Chip("演示数据", T().text3, T().bg3, size=9))
        line.addStretch(1)
        col.addLayout(line)
        meta = Label(f"海克斯大乱斗 · 时长 {_dur(rec.duration)} · {_ago(rec.ts)}", 9, 400, T().text3)
        col.addWidget(meta)
        head.addLayout(col, 1)
        self.detail_body.addLayout(head)
        self.detail_body.addWidget(HLine(dotted=True))

        team_kills = sum(int(p.get("kills") or 0) for p in players if p.get("team") == 1) or max(1, rec.kills)
        part = (rec.kills + rec.assists) / max(1, team_kills)

        def metric(title: str, value: str = "", count: int = 0, fmt: str = "{}",
                   color: str = "", suffix: str = "") -> QWidget:
            host = QWidget()
            box = QVBoxLayout(host)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            box.addWidget(Label(title, 7, 400, T().text3))
            row = QHBoxLayout()
            row.setSpacing(1)
            if count or not value:
                row.addWidget(CountUp(count, fmt, 11, 600, color or T().text, serif=True))
            else:
                row.addWidget(Label(value, 11, 600, color or T().text, numeric=True, serif=True))
            if suffix:
                row.addWidget(Label(suffix, 7, 400, T().text3))
            row.addStretch(1)
            box.addLayout(row)
            return host

        stats_panel = Panel(padding=8, radius=9, spacing=0, fill=T().bg1, border=T().line)
        stats_grid = QGridLayout()
        stats_grid.setHorizontalSpacing(10)
        stats_grid.setVerticalSpacing(2)
        items = [
            metric("K / D / A", value=f"{rec.kills}/{rec.deaths}/{rec.assists}",
                   color=WIN_COLOR if rec.win else T().text),
            metric("KDA", value=f"{rec.kda:.2f}", color=T().accent),
            metric("伤害", count=rec.damage, fmt="{:,}"),
            metric("承伤", count=rec.taken, fmt="{:,}"),
            metric("经济", count=my_gold, fmt="{:,}"),
            metric("参团率", value=f"{part*100:.1f}", suffix="%", color=T().text2),
        ]
        for i, w in enumerate(items):
            stats_grid.addWidget(w, i // 3, i % 3)
        stats_panel.box.addLayout(stats_grid)

        maxd = max([int(p.get("damage") or 0) for p in players] + [rec.damage, 1])
        maxt = max([int(p.get("taken") or 0) for p in players] + [rec.taken, 1])
        maxg = max([int(p.get("gold") or 0) for p in players] + [my_gold, 1])
        maxcs = max([int(p.get("cs") or 0) for p in players] + [my_cs, 1])
        maxk = max([int(p.get("kills") or 0) + int(p.get("assists") or 0) for p in players] + [1])
        # 必须先把雷达图挂到详情容器，再设置可见性；
        # 否则 setVisible(True) 会让它作为顶层 QWidget 闪一下白框。
        radar = RadarChart(140, self.detail)
        radar.set_values([
            rec.damage / maxd, rec.taken / maxt, my_gold / maxg, my_cs / maxcs,
            part, (rec.kills + rec.assists) / maxk,
        ])

        body = QHBoxLayout()
        body.setSpacing(10)
        body.addWidget(stats_panel, 1)
        body.addWidget(radar, 0, Qt.AlignmentFlag.AlignTop)
        self.detail_body.addLayout(body)
        radar.setVisible(len(players) >= 3)

        row = QHBoxLayout()
        row.setSpacing(5)
        row.addWidget(Label("装备", 9, 400, T().text3))
        self._pending_icons = []
        for iid in (rec.items or [])[:7]:
            ic = ItemIcon(26)
            ic.set(self.icons.item(iid, 52), str(iid))
            row.addWidget(ic)
            self._pending_icons.append((ic, "item", iid, 52))
        row.addSpacing(10)
        me_src = my_row or {}
        for sid in (me_src.get("spell1"), me_src.get("spell2")):
            if sid:
                sp = ItemIcon(26)
                sp.set(self.icons.spell(int(sid), 52), str(sid))
                row.addWidget(sp)
        row.addSpacing(10)
        row.addWidget(Label("海克斯", 9, 400, T().text3))
        # 旧记录里 augments 可能混着 0，过滤掉；优先用 rec.augments，缺失时回退玩家行数据
        def _valid_aug_ids(seq) -> List[int]:
            out: List[int] = []
            for x in (seq or []):
                try:
                    v = int(x or 0)
                except (TypeError, ValueError):
                    continue
                if v > 0 and v not in out:
                    out.append(v)
            return out

        aug_ids = _valid_aug_ids(rec.augments)
        if not aug_ids:
            aug_ids = _valid_aug_ids((my_row or {}).get("augments"))
        for aid in aug_ids[:6]:
            a = self.ds.aug(aid)
            ic = AugIcon(26)
            if a:
                ic.set_augment(a, self.icons)
                nm = str(a.get("name") or f"海克斯 #{aid}")
                desc = str(a.get("desc") or "").strip()
                ic.setToolTip(f"海克斯：{nm}" + (f"\n{desc}" if desc else ""))
            else:
                ic.set_augment({"id": aid, "name": f"#{aid}", "rarity": "silver"}, self.icons)
                ic.setToolTip(f"海克斯 #{aid}（当前数据包未收录名称）")
            row.addWidget(ic)
        if not aug_ids:
            row.addWidget(Label("暂无记录", 8, 400, T().text3))
        row.addStretch(1)
        self.detail_body.addLayout(row)
        self.detail_body.addWidget(HLine(dotted=True))
        if self._pending_icons and not self._icon_timer.isActive():
            self._icon_timer.start()
        self._enrich_timer = QTimer(self)
        self._enrich_timer.setInterval(360)
        self._enrich_timer.timeout.connect(self._enrich_step)

        rid = rec.id
        gen = self._detail_gen
        QTimer.singleShot(60, lambda: self._fill_teams(rid, rec, players, part, gen))


    def _fill_teams(self, rid, rec, players, part, gen: int = 0) -> None:
        """十人表延迟一帧构建：先让头部/指标上屏，点击不阻塞。"""
        if gen != getattr(self, "_detail_gen", 0):
            return
        if self.current is None or self.current.id != rid:
            return
        if len(players) < 3:
            tip = Label("这一局只拿到了本人的数据：客户端的对局历史接口不返回其他人的明细。"
                        "从下一局开始，结算时会抓取双方十人的伤害、承伤、经济与装备。", 9, 400, T().text3)
            tip.setWordWrap(True)
            self.detail_body.addWidget(tip)
            return

        from ...services.history import player_score

        best_by_team: Dict[int, str] = {}
        for team in (1, 2):
            group = [p for p in players if p.get("team") == team]
            if group:
                best_by_team[team] = max(group, key=player_score).get("puuid") or ""
        winner_team = 1 if rec.win else 2
        maxes = {
            "kda": max(int(p.get("kills") or 0) + int(p.get("assists") or 0) for p in players),
            "damage": max(int(p.get("damage") or 0) for p in players),
            "taken": max(int(p.get("taken") or 0) for p in players),
            "gold": max(int(p.get("gold") or 0) for p in players),
            "cs": max(int(p.get("cs") or 0) for p in players),
            "kills": max(int(p.get("kills") or 0) for p in players),
            "assists": max(int(p.get("assists") or 0) for p in players),
            "deaths_min": min(int(p.get("deaths") or 0) for p in players),
        }
        for team, title in ((1, "我方"), (2, "对方")):
            block = QVBoxLayout()
            block.setSpacing(2)
            group = [p for p in players if p.get("team") == team]
            kills = sum(int(p.get("kills") or 0) for p in group)
            goldsum = sum(int(p.get("gold") or 0) for p in group)
            turret = sum(int(p.get("turret") or 0) for p in group)
            vision = sum(int(p.get("vision") or 0) for p in group)
            ws = self._col_widths()
            stats = f"击杀 {kills} · 经济 {fmt_num(goldsum)} · 推塔 {turret} · 视野 {vision}"
            # 队伍汇总单独占一整行显示完整数据（击杀/经济/推塔/视野），不再挤在
            # 玩家列里被省略号截成“推塔 0 · ...”；列标题另起一行仍与数据行严格对齐。
            block.addWidget(self._team_summary(title, team, stats))
            block.addWidget(self._header_row(ws))
            team_players = [p for p in players if p.get("team") == team]
            tmaxes = dict(maxes)
            if team_players:
                tmaxes["kills"] = max(int(x.get("kills") or 0) for x in team_players)
                tmaxes["assists"] = max(int(x.get("assists") or 0) for x in team_players)
                tmaxes["deaths_min"] = min(int(x.get("deaths") or 0) for x in team_players)
            for idx_p, p in enumerate(team_players):
                if True:
                    tag = ""
                    if best_by_team.get(team) and p.get("puuid") == best_by_team[team]:
                        tag = "MVP" if team == winner_team else "SVP"
                    medals = []
                    if int(p.get("damage") or 0) >= maxes["damage"]:
                        medals.append("最高伤害")
                    if int(p.get("gold") or 0) >= maxes["gold"]:
                        medals.append("最高经济")
                    if int(p.get("kills") or 0) >= maxes["kills"]:
                        medals.append("最多击杀")
                    if int(p.get("taken") or 0) >= maxes["taken"]:
                        medals.append("最高承伤")
                    block.addWidget(self._player_row(p, tmaxes, tag, medals, ws))
            self.detail_body.addLayout(block)
        self.detail_body.addStretch(1)

    @staticmethod
    def _col(text: str, width: int, right: bool) -> Label:
        lb = Label(text, 9, 400, T().text3)
        if width:
            lb.setFixedWidth(width)
            lb.setAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                            | Qt.AlignmentFlag.AlignVCenter)
        return lb

    def _col_widths(self):
        avail = max(370, (self.detail.width() or 520) - 70)
        player = max(155, int(avail * 0.30))
        dmg = max(44, int(avail * 0.11))
        taken = dmg
        gold = max(38, int(avail * 0.09))
        item = max(96, avail - player - dmg - taken - gold)
        if item > 140:
            extra = item - 140
            item = 140
            dmg += extra // 3
            taken += extra // 3
            gold += extra // 6
            player += extra - (extra // 3) * 2 - extra // 6
        return player, dmg, taken, gold, item

    def _team_summary(self, title: str, team: int, stats: str) -> QWidget:
        """队伍标题 + 完整汇总数据，整行显示，不省略。"""
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(7, 0, 7, 0)
        h.setSpacing(8)
        h.addWidget(Label(title, 10, 600, T().accent if team == 1 else "#BE5545"), 0, Qt.AlignmentFlag.AlignVCenter)
        lb = Label(stats, 8, 400, T().text3)
        lb.setWordWrap(True)
        lb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        h.addWidget(lb, 1)
        return w

    def _header_row(self, ws=None) -> Panel:
        """伤害/承伤/经济/装备列表头；固定列宽与玩家行严格共用，数值右对齐。"""
        ws = ws or self._col_widths()
        # 不要用 Panel(padding=6) + 固定 18 高：上下 padding 会把列标题裁成半截；
        # 改为无 padding，左右 margin 7 与玩家行（Panel padding 6 + 内 margin 1）完全一致。
        w = Panel(padding=0, radius=9, spacing=0, fill="transparent", border="transparent")
        w.setFixedHeight(20)
        w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        h = QHBoxLayout()
        h.setContentsMargins(7, 0, 7, 0)
        h.setSpacing(6)
        w.box.addLayout(h)
        cell = QWidget()
        cell.setFixedWidth(ws[0])
        h.addWidget(cell)
        for i, name in enumerate(("伤害", "承伤", "经济")):
            lb = Label(name, 8, 400, T().text3)
            lb.setFixedWidth(ws[i + 1])
            lb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            h.addWidget(lb)
        # 装备列和玩家行一样吃剩余宽度并右对齐，表头“装备”才会正好在图标上方
        eq = Label("装备", 8, 400, T().text3)
        eq.setMinimumWidth(ws[4])
        eq.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        eq.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        h.addWidget(eq, 1)
        return w

    def _player_row(self, p: Dict[str, Any], maxes: Dict[str, int], tag: str = "",
                    medals: Optional[List[str]] = None, ws=None) -> QWidget:
        ws = ws or self._col_widths()
        w = Panel(padding=6, radius=9, spacing=0, fill=T().bg1, border=T().line2)
        w.setFixedHeight(58)
        h = QHBoxLayout()
        h.setContentsMargins(1, 1, 1, 1)
        h.setSpacing(6)
        w.box.addLayout(h)

        # 玩家列：固定宽度，名字省略，勋章放第二行
        cell = QWidget()
        cell.setFixedWidth(ws[0])
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(6)
        av = Avatar(26, 8)
        champ = self.ds.champ(p.get("champion") or 0) or {}
        av.set(self.icons.champion(p.get("champion") or 0, 48), champ.get("name", "?"), champ.get("tier") or "")
        cl.addWidget(av)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        line1 = QHBoxLayout()
        line1.setSpacing(4)
        line1.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        shown_name = p.get("name") or "-"
        if getattr(self.s, "streamer_mode", False):
            shown_name = champ.get("name") or "英雄"
        nm = ElideLabel(shown_name, 10, 500, T().text)
        nm.setFixedWidth(min(150, max(42, nm.fontMetrics().horizontalAdvance(shown_name) + 4)))
        tip_name = shown_name if getattr(self.s, "streamer_mode", False) else (p.get("name") or "")

        nm.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        line1.addWidget(nm)
        if tag:
            line1.addWidget(MiniTag(tag, GOLD if tag == "MVP" else SVP_COLOR))
        col.addLayout(line1)
        k = int(p.get("kills") or 0)
        d = int(p.get("deaths") or 0)
        a = int(p.get("assists") or 0)
        ck = "#E0603F" if k and k >= maxes.get("kills", 0) else T().text3
        cd = GOLD if d <= maxes.get("deaths_min", 99) else T().text3
        ca = GOLD if a and a >= maxes.get("assists", 0) else T().text3
        sub = QWidget()
        sl = QHBoxLayout(sub)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(0)
        for i, (val, c) in enumerate(((k, ck), (d, cd), (a, ca))):
            sl.addWidget(Label(str(val), 9, 600 if c != T().text3 else 500, c, numeric=True))
            if i < 2:
                sl.addWidget(Label("/", 9, 400, T().text3, numeric=True))
        sl.addStretch(1)
        col.addWidget(sub)
        cl.addLayout(col, 1)
        spell_col = QVBoxLayout()
        spell_col.setContentsMargins(0, 0, 0, 0)
        spell_col.setSpacing(1)
        spell_sz = 22 if self.detail.width() >= 600 else 19
        for sid in (p.get("spell1"), p.get("spell2")):
            if sid:
                sp = ItemIcon(spell_sz)
                sp.set(self.icons.spell(int(sid), spell_sz * 2), str(sid))
                spell_col.addWidget(sp, 0, Qt.AlignmentFlag.AlignHCenter)
        cl.addLayout(spell_col)
        h.addWidget(cell)

        h.addWidget(self._val(fmt_num(int(p.get("damage") or 0)), ws[1], int(p.get("damage") or 0) >= maxes["damage"]))
        h.addWidget(self._val(fmt_num(int(p.get("taken") or 0)), ws[2], int(p.get("taken") or 0) >= maxes["taken"]))
        h.addWidget(self._val(fmt_num(int(p.get("gold") or 0)), ws[3], int(p.get("gold") or 0) >= maxes["gold"]))
        items = QHBoxLayout()
        items.setSpacing(1)
        items.setContentsMargins(0, 0, 0, 0)
        items.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        icon_sz = 22 if self.detail.width() >= 600 else 16
        for iid in (p.get("items") or [])[:6]:
            ic = ItemIcon(icon_sz)
            ic.set(self.icons.item(iid, icon_sz * 2 + 4), str(iid))
            items.addWidget(ic)
        holder = QWidget()
        holder.setLayout(items)
        holder.setMinimumWidth(ws[4])
        holder.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        # 装备列吃掉剩余宽度并右对齐，全屏时不再留一大片空白
        h.addWidget(holder, 1)
        return w

    @staticmethod
    def _val(text: str, width: int, gold: bool = False) -> Label:
        lb = Label(text, 10, 600 if gold else 500, GOLD if gold else T().text2, numeric=True)
        lb.setFixedWidth(width)
        # 与表头“伤害/承伤/经济”保持同一右对齐基准；旧版这里用 AlignCenter 会错位
        lb.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return lb

    # ------------------------------------------------------------ 状态 / 查询
    def _refresh_icons(self) -> None:
        rest = []
        for ic, kind, iid, size in self._pending_icons:
            pm = self.icons.item(iid, size) if kind == "item" else None
            if pm is None:
                rest.append((ic, kind, iid, size))
            else:
                ic.set(pm, str(iid))
        self._pending_icons = rest
        if not rest:
            self._icon_timer.stop()

    def on_state(self, st: Dict[str, Any]) -> None:
        connected = bool(st.get("connected"))
        if connected != self._connected:
            self._connected = connected
            self._fill_summary()
            self._render_list()
            if self.store.records:
                self._select(self.store.records[0])

    def _ai_summary(self, rec: MatchRecord) -> List[str]:
        """本地规则生成的复盘结论：不依赖云端，也不会瞎编不存在的操作。"""
        players = getattr(self, "_last_players", []) or []
        my = getattr(self, "_last_my", {}) or {}
        dmg = int(my.get("damage") or rec.damage or 0)
        taken = int(my.get("taken") or rec.taken or 0)
        gold = int(my.get("gold") or 0)
        rank = 1 + sum(1 for p in players if int(p.get("damage") or 0) > dmg) if players else 1
        team = [p for p in players if p.get("team") == 1]
        team_kills = sum(int(p.get("kills") or 0) for p in team) or max(1, rec.kills)
        part = (rec.kills + rec.assists) / max(1, team_kills)
        top_team = max(team, key=lambda p: int(p.get("damage") or 0), default={})
        enemy = [p for p in players if p.get("team") == 2]
        top_enemy = max(enemy, key=lambda p: int(p.get("damage") or 0), default={})
        augs = []
        for aid in (rec.augments or [])[:3]:
            a = self.ds.aug(aid) or {}
            if a.get("name"):
                augs.append(a["name"])
        items = []
        for iid in (rec.items or [])[:3]:
            nm = self.ds.item_name(iid)
            if nm:
                items.append(nm)
        if len(players) < 3:
            return ["本局只拿到本人数据，客户端对局历史接口不返回其他九人的明细；下一局结算时会自动抓取十人数据。"]
        lines = [
            f"你使用{getattr(self, '_last_champ', {}).get('name', '本英雄')}打出 {rec.kills}/{rec.deaths}/{rec.assists}，"
            f"KDA {rec.kda:.2f}；伤害 {fmt_num(dmg)}（全场第 {rank}），承伤 {fmt_num(taken)}，经济 {fmt_num(gold)}，参团率 {part:.0%}。",
        ]
        if rec.win:
            lines.append(
                f"取胜点：我方最高伤害来自{top_team.get('name') or '队友'}（{fmt_num(int(top_team.get('damage') or 0))}），"
                f"对方最高仅 {fmt_num(int(top_enemy.get('damage') or 0))}；你的死亡 {rec.deaths} 次，"
                + ("控制得不错，没有给对面连续起势的机会。" if rec.deaths <= 8
                   else ("略多，领先时仍要给后排让出输出空间。" if rec.deaths <= 12
                         else "偏高，赢团后也要先撤一步，避免把赏金送回去。"))
            )
        else:
            lines.append(
                f"败因：我方最高伤害 {fmt_num(int(top_team.get('damage') or 0))}，对方最高 "
                f"{fmt_num(int(top_enemy.get('damage') or 0))}；你死亡 {rec.deaths} 次，"
                + ("前排承伤压力过大，需要更早做出保命装。" if taken >= dmg else "输出环境被压缩，下一次优先补一件保命装。")
            )
        tail = []
        if augs:
            tail.append("海克斯：" + " / ".join(augs))
        if items:
            tail.append("核心装备：" + " / ".join(items))
        if tail:
            lines.append("；".join(tail) + "。")
        return lines

    def _grab_detail_hi(self, scale: int = 2) -> QImage:
        w, h = max(1, self.detail.width()), max(1, self.detail.height())
        img = QImage(w * scale, h * scale, QImage.Format.Format_ARGB32)
        img.fill(QColor(T().bg0))
        p = QPainter(img)
        p.scale(scale, scale)
        self.detail.render(p, QPoint(0, 0))
        p.end()
        return img

    def _share_image(self) -> None:
        from datetime import datetime

        if self.current is None:
            toast("先选择一局战绩")
            return
        self.detail.repaint()
        pix = self._grab_detail_hi(2)
        if pix.isNull():
            toast("生成失败，详情还没渲染完")
            return
        dl_w, dl_h = self.detail.width(), self.detail.height()
        pad, top = 24, 92
        w = max(900, int(dl_w) + pad * 2)
        font = QFont(self.font())
        font.setPointSizeF(9.5)
        fm = QFontMetrics(font)
        lines = self._ai_summary(self.current)
        wrap_w = w - pad * 2 - 32
        heights = [fm.boundingRect(0, 0, wrap_w, 1000, Qt.TextFlag.TextWordWrap, line).height() for line in lines]
        summary_h = 52 + sum(heights) + 8 * max(0, len(lines) - 1) + 14
        detail_top = top + summary_h + 12
        total_h = detail_top + int(dl_h) + pad
        scale = 2
        img = QImage(w * scale, total_h * scale, QImage.Format.Format_ARGB32)
        img.fill(QColor("#0B0F14"))
        p = QPainter(img)
        p.scale(scale, scale)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setPen(QColor("#5FE3C0"))
        f = QFont(self.font()); f.setPointSize(18); f.setBold(True); p.setFont(f)
        p.drawText(pad, 38, "HEXVECT · 对局复盘")
        f.setPointSize(9); f.setBold(False); p.setFont(f)
        p.setPen(QColor("#8A93A6"))
        champ = self.ds.champ(self.current.champion_id) or {}
        p.drawText(pad, 62, f"{champ.get('name','-')} · {'胜利' if self.current.win else '失败'} · 海克斯大乱斗 · {datetime.now():%Y-%m-%d %H:%M}")
        # AI 总结
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#101A22"))
        p.drawRoundedRect(pad, top, w - pad * 2, summary_h, 12, 12)
        p.setPen(QColor("#5FE3C0"))
        f.setPointSize(10); f.setBold(True); p.setFont(f)
        p.drawText(pad + 16, top + 26, "AI 本局总结")
        f.setPointSizeF(9.5); f.setBold(False); p.setFont(font)
        p.setPen(QColor("#D7DEE8"))
        y = top + 46
        for line, hh in zip(lines, heights):
            p.drawText(QRectF(pad + 16, y, wrap_w, hh + 2), int(Qt.TextFlag.TextWordWrap), line)
            y += hh + 8
        p.drawImage(QRectF(pad, detail_top, dl_w, dl_h), pix)
        p.end()
        default = f"复盘_{champ.get('name','对局')}_{datetime.now():%Y%m%d_%H%M}.png"
        ReviewPreviewDialog(img, default, self.window()).exec()

    def _do_query(self) -> None:
        text = (self.query.text() or "").strip()
        if not text:
            return
        data, msg = social.find_summoner(self.session.client, text)
        if not data:
            toast(msg, 2400)
            return
        name = data.get("gameName") or data.get("displayName") or ""
        tag = data.get("tagLine") or ""
        prof = self.store.profile_of(name, tag)
        if prof:
            toast(f"{name}#{tag} · 本地 {prof['games']} 场，胜率 {prof['winrate']*100:.0f}%", 3200)
        else:
            toast(f"{name}#{tag} · 本地没有交手记录", 2800)

    def resizeEvent(self, e):  # noqa: ANN001
        super().resizeEvent(e)
        self._sync_list_height()

    def _sync_list_height(self) -> None:
        row = getattr(self, "row_main", None)
        if row is None:
            return
        if row.is_horizontal():
            self.list_panel.setMaximumHeight(16777215)
        else:
            self.list_panel.setMaximumHeight(380)  # 堆叠时列表不超过 380，详情就在下面

    def on_show(self) -> None:
        self._reload(force=False)
        if not self._enrich_timer.isActive():
            self._enrich_timer.start()

    def hideEvent(self, e):  # noqa: ANN001
        self._enrich_timer.stop()
        self._icon_timer.stop()
        super().hideEvent(e)

    def showEvent(self, e):  # noqa: ANN001
        super().showEvent(e)
        if self._pending_icons and not self._icon_timer.isActive():
            self._icon_timer.start()
