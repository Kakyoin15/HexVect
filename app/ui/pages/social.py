"""社交页：好友、我的在线状态、观战、装饰入口。

数据全部来自客户端本地聊天服务（/lol-chat/*）。客户端没连上时，页面显示"未连接"，
好友列表回落到空状态，不做假数据。
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ...core.config import Settings
from ...services import social
from ...services.session import GameSession
from ..icons import get_icons
from ..widgets import (
    Avatar, Chip, HLine, Label, PageHeader, Panel, ResponsiveRow, ScrollPage, T,
)

AVAIL_COLOR = {
    "chat": "#1B7F6F",
    "online": "#1B7F6F",
    "away": "#C08A2E",
    "game": "#3F8FE0",
    "offline": "#A8A296",
}


def _ago(ms: int) -> str:
    if not ms:
        return "—"
    ts = ms / 1000 if ms > 1e12 else ms
    delta = max(0, int(time.time() - ts))
    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{delta // 60} 分钟前"
    if delta < 86400:
        return f"{delta // 3600} 小时前"
    if delta < 86400 * 30:
        return f"{delta // 86400} 天前"
    return time.strftime("%Y-%m-%d", time.localtime(ts))


class FriendRow(QWidget):
    """好友行：悬停时整行浅填充，右侧出现「观战」。"""

    def __init__(self, data: Dict[str, Any], icons, on_spectate, parent=None) -> None:
        super().__init__(parent)
        self.data = data
        self._hover = False
        self.setFixedHeight(46)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(10)

        self.av = Avatar(30, radius=9)
        pm = icons.profile(data.get("icon", 0), 60)
        self.av.set(pm, data.get("name", "?"))
        lay.addWidget(self.av)

        col = QVBoxLayout()
        col.setSpacing(1)
        top = QHBoxLayout()
        top.setSpacing(6)
        nm = Label(data.get("name") or "-", 12, 600, T().text)
        nm.setToolTip(data.get("display") or "")
        top.addWidget(nm)
        top.addStretch(1)
        col.addLayout(top)
        sub = QHBoxLayout()
        sub.setSpacing(6)
        dot = QWidget()
        dot.setFixedSize(6, 6)
        status_key = data.get("status_key") or (
            "offline" if data.get("availability") == "offline" else "online"
        )
        dot.setStyleSheet(
            f"background: {AVAIL_COLOR.get(status_key, '#A8A296')}; border-radius: 3px;"
        )
        sub.addWidget(dot)
        sub.addWidget(Label(data.get("status_text") or "离线", 9, 400, T().text2))
        if data.get("status"):
            sub.addWidget(Label("· " + str(data["status"])[:26], 9, 400, T().text3))
        sub.addStretch(1)
        col.addLayout(sub)
        lay.addLayout(col, 1)

        online = data.get("status_key") != "offline" and data.get("availability") not in ("offline", "")
        when = Label("" if online else _ago(data.get("last_online", 0)), 9, 400, T().text3)
        when.setFixedWidth(58)
        when.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(when)

        self.btn = None

    def enterEvent(self, e):  # noqa: ANN001
        self._hover = True
        self.update()

    def leaveEvent(self, e):  # noqa: ANN001
        self._hover = False
        self.update()

    def paintEvent(self, e):  # noqa: ANN001
        if not self._hover:
            return
        t = T()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.hover))
        p.drawRoundedRect(QRectF(0, 1, self.width(), self.height() - 2), 9, 9)
        p.end()


class SocialPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent=None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.icons = get_icons(self.s.perf().get("icon_download", True))
        self._rows: List[FriendRow] = []
        self._friends: List[Dict[str, Any]] = []
        self._last_refresh = 0.0
        self._connected = False
        self._filter = ""
        self._icon_tries = 0
        self._build()
        self.session.state_changed.connect(self.on_state)
        self._icon_timer = QTimer(self)
        self._icon_timer.setInterval(1400)
        self._icon_timer.timeout.connect(self._retry_icons)
        self.on_state(self.session.st.dict())

    # ------------------------------------------------------------ 构建
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = PageHeader("社交", "好友 · 召唤师状态 · 观战", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        root.addWidget(head)

        scroll = ScrollPage(margins=24)
        body = scroll.body
        root.addWidget(scroll, 1)

        body.addWidget(self._player_banner())

        right_host = QWidget()
        right = QVBoxLayout(right_host)
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(12)
        right.addWidget(self._status_panel())
        right.addWidget(self._spectate_panel())
        right.addStretch(1)
        body.addWidget(ResponsiveRow(self._friends_panel(), right_host, ratio=(3, 2), breakpoint=700))
        body.addStretch(1)

    # ------------------------------------------------------------ 我的信息
    def _player_banner(self) -> Panel:
        p = Panel(padding=14, radius=13, direction="h")
        p.box.setSpacing(14)
        self.me_avatar = Avatar(48, radius=24)
        p.box.addWidget(self.me_avatar)

        col = QVBoxLayout()
        col.setSpacing(3)
        self.me_name = Label("未连接游戏客户端", 17, 600, T().text)
        col.addWidget(self.me_name)
        line = QHBoxLayout()
        line.setSpacing(6)
        self.me_dot = QWidget()
        self.me_dot.setFixedSize(6, 6)
        self.me_dot.setStyleSheet("background: #A8A296; border-radius: 3px;")
        line.addWidget(self.me_dot)
        self.me_sub = Label("启动客户端后会自动连接", 10, 400, T().text3)
        line.addWidget(self.me_sub)
        line.addStretch(1)
        col.addLayout(line)
        p.box.addLayout(col, 1)

        self.me_level = Label("", 10, 500, T().text3)
        p.box.addWidget(self.me_level)
        self.me_state = Chip("离线", T().text3, T().bg3, size=9)
        p.box.addWidget(self.me_state)
        refresh = QPushButton("刷新好友")
        refresh.setFixedHeight(30)
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(self.refresh)
        p.box.addWidget(refresh)
        return p

    # ------------------------------------------------------------ 好友
    def _friends_panel(self) -> Panel:
        p = Panel(padding=14, radius=13)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(Label("好友", 13, 600, T().text))
        self.friend_meta = Label("—", 9, 400, T().text3)
        head.addWidget(self.friend_meta)
        head.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索好友")
        self.search.setFixedWidth(150)
        self.search.setFixedHeight(28)
        self.search.textChanged.connect(self._on_filter)
        head.addWidget(self.search)
        p.box.addLayout(head)

        p.box.addWidget(HLine(dotted=True))

        self.list_host = QWidget()
        self.list_lay = QVBoxLayout(self.list_host)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(2)
        self.list_lay.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(340)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        scroll.setWidget(self.list_host)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; }"
            "QScrollBar:vertical { width: 6px; background: transparent; margin: 0; }"
            "QScrollBar::handle:vertical { background: rgba(0,0,0,0.14); border-radius: 3px; min-height: 28px; }"
            "QScrollBar::handle:vertical:hover { background: rgba(0,0,0,0.24); }"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
        )
        p.box.addWidget(scroll)

        self.friend_empty = Label("客户端未连接，无法读取好友列表", 10, 400, T().text3)
        self.friend_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.friend_empty.setFixedHeight(300)
        return p

    def _on_filter(self, text: str) -> None:
        self._filter = (text or "").strip().lower()
        self._render_friends()

    def _render_friends(self) -> None:
        for r in self._rows:
            r.hide()
            r.setParent(None)
            r.deleteLater()
        self._rows = []
        data = self._friends
        shown = [f for f in data if not self._filter or self._filter in (f.get("display") or "").lower()]
        for f in shown[:80]:
            row = FriendRow(f, self.icons, self._spectate_friend)
            self.list_lay.addWidget(row)
            self._rows.append(row)
        if not shown:
            self.friend_empty.setText("客户端未连接，无法读取好友列表" if not data else "没有匹配的好友")
            self.list_lay.addWidget(self.friend_empty)
            self.friend_empty.setVisible(True)
        else:
            self.friend_empty.setVisible(False)
            self.friend_empty.hide()
        online = sum(1 for f in data if f.get("availability") not in ("offline",))
        self.friend_meta.setText(f"{len(data)} 位 · {online} 在线" if data else "—")

    # ------------------------------------------------------------ 我的状态
    def _status_panel(self) -> Panel:
        p = Panel(padding=14, radius=13, spacing=10)
        p.box.addWidget(Label("我的状态", 13, 600, T().text))
        p.box.addWidget(Label("与客户端聊天服务同步，改了立刻生效", 9, 400, T().text3))
        p.box.addWidget(HLine(dotted=True))

        caps = QHBoxLayout()
        caps.setSpacing(6)
        caps.addWidget(Label("在线状态", 9, 400, T().text3))
        caps.addStretch(1)
        p.box.addLayout(caps)

        box = QWidget()
        box.setStyleSheet(f"background: {T().bg3}; border-radius: 9px;")
        seg = QHBoxLayout(box)
        seg.setContentsMargins(3, 3, 3, 3)
        seg.setSpacing(2)
        self.state_btns: Dict[str, QPushButton] = {}
        for key in ("chat", "away", "offline"):
            b = QPushButton(social.AVAILABILITY_CN[key])
            b.setCheckable(True)
            b.setObjectName("Seg")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(26)
            b.setStyleSheet(
                f"QPushButton {{ border: none; border-radius: 7px; padding: 2px 0; font-size: 11px;"
                f" color: {T().text2}; background: transparent; }}"
                f"QPushButton:hover {{ color: {T().text}; }}"
                f"QPushButton:checked {{ background: {T().bg2}; color: {T().accent}; font-weight: 600; }}"
            )
            b.clicked.connect(lambda _=False, k=key: self._set_state(k))
            seg.addWidget(b, 1)
            self.state_btns[key] = b
        p.box.addWidget(box)
        return p

    # ------------------------------------------------------------ 观战
    def _spectate_panel(self) -> Panel:
        p = Panel(padding=14, radius=13, spacing=8)
        p.box.addWidget(Label("查询玩家", 13, 600, T().text))
        p.box.addWidget(Label("输入 ID + 编号，查询召唤师资料", 9, 400, T().text3))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.spectate_input = QLineEdit()
        self.spectate_input.setPlaceholderText("Yasuo#66666")
        self.spectate_input.setFixedHeight(30)
        self.spectate_input.returnPressed.connect(self._query_player)
        row.addWidget(self.spectate_input, 1)
        go = QPushButton("查询")
        go.setObjectName("Primary")
        go.setFixedHeight(30)
        go.clicked.connect(self._query_player)
        row.addWidget(go)
        p.box.addLayout(row)

        self.q_status = Label("", 9, 400, T().text3)
        self.q_status.setWordWrap(True)
        p.box.addWidget(self.q_status)

        self.q_result = QWidget()
        ql = QHBoxLayout(self.q_result)
        ql.setContentsMargins(0, 4, 0, 0)
        ql.setSpacing(8)
        self.q_avatar = Avatar(28, radius=8)
        ql.addWidget(self.q_avatar)
        self.q_name = Label("", 11, 600, T().text)
        ql.addWidget(self.q_name, 1)
        self.q_meta = Label("", 9, 400, T().text3)
        ql.addWidget(self.q_meta)
        self.q_result.setVisible(False)
        p.box.addWidget(self.q_result)

        self.q_rank = Label("", 9, 400, T().text3)
        self.q_rank.setWordWrap(True)
        self.q_rank.setVisible(False)
        p.box.addWidget(self.q_rank)

        self.q_hist_btn = QPushButton("查看最近战绩")
        self.q_hist_btn.setFixedHeight(26)
        self.q_hist_btn.setVisible(False)
        self.q_hist_btn.clicked.connect(self._load_player_history)
        p.box.addWidget(self.q_hist_btn)

        self.q_hist_host = QWidget()
        self.q_hist_lay = QVBoxLayout(self.q_hist_host)
        self.q_hist_lay.setContentsMargins(0, 2, 0, 0)
        self.q_hist_lay.setSpacing(2)
        self.q_hist_host.setVisible(False)
        p.box.addWidget(self.q_hist_host)
        self._q_puuid = ""
        self._q_name = ""
        return p

    # ------------------------------------------------------------ 数据刷新
    def refresh(self) -> None:
        self._last_refresh = time.time()
        self._friends = social.friends(self.session.client)
        self._render_friends()
        me = social.me(self.session.client)
        avail = (me.get("availability") or "").lower()
        ui_avail = "chat" if avail in ("dnd", "online", "mobile") else avail
        for k, b in self.state_btns.items():
            b.setChecked(k == ui_avail)
        if avail:
            self.me_state.set_style(social.AVAILABILITY_CN.get(ui_avail, "在线"),
                                    AVAIL_COLOR.get(ui_avail, T().text3), T().bg3)


    def _retry_icons(self) -> None:
        self._icon_tries += 1
        st = self.session.st
        if st.summoner_icon:
            pm = self.icons.profile(st.summoner_icon, 96)
            if pm is not None:
                self.me_avatar.set(pm, st.summoner or "?")
                self._icon_timer.stop()
                return
        if self._icon_tries > 8:
            self._icon_timer.stop()

    def on_state(self, st: Dict[str, Any]) -> None:
        connected = bool(st.get("connected"))
        name = st.get("summoner") or ""
        if connected:
            self.me_name.setText(name or "已连接")
            self.me_dot.setStyleSheet(f"background: {T().accent}; border-radius: 3px;")
            region = st.get("region") or "国服"
            self.me_sub.setText(f"{region} · 已连接")
            lv = int(st.get("summoner_level") or 0)
            self.me_level.setText(f"LV.{lv}" if lv else "")
        else:
            self.me_name.setText("未连接游戏客户端")
            self.me_dot.setStyleSheet("background: #A8A296; border-radius: 3px;")
            self.me_sub.setText("启动客户端后会自动连接")
            self.me_level.setText("")
        pm = self.icons.profile(int(st.get("summoner_icon") or 0), 96) if st.get("summoner_icon") else None
        self.me_avatar.set(pm, name or "?")
        if pm is None and st.get("summoner_icon") and connected:
            self._icon_tries = 0
            self._icon_timer.start()
        if connected != self._connected or (time.time() - self._last_refresh) > 5:
            self._connected = connected
            self.refresh()

    # ------------------------------------------------------------ 动作
    def _query_player(self) -> None:
        text = (self.spectate_input.text() or "").strip()
        if not text:
            self.q_status.set_color(T().text3)
            self.q_status.setText("先输入 ID + 编号，例如 Yasuo#66666")
            return
        if self.session.client is None:
            self.q_status.set_color("#BE5545")
            self.q_status.setText("客户端未连接：查询需要登录英雄联盟客户端。")
            return
        self.q_status.set_color(T().text3)
        self.q_status.setText("查询中…")
        try:
            data, msg = social.find_summoner(self.session.client, text)
        except Exception as exc:  # noqa: BLE001
            self.q_status.set_color("#BE5545")
            self.q_status.setText(f"查询失败：{exc}")
            return
        if not data:
            self.q_result.setVisible(False)
            self.q_status.set_color("#BE5545")
            self.q_status.setText(f"没查到「{text}」。{msg}；确认名字与编号，或换用不带编号的昵称再试。")
            self._toast(msg, False)
            return
        self.q_status.set_color(T().accent)
        self.q_status.setText("查询成功")
        name = data.get("gameName") or data.get("displayName") or ""
        tag = data.get("tagLine") or ""
        lv = int(data.get("summonerLevel") or 0)
        self.q_name.setText(f"{name}#{tag}" if tag else name)
        self.q_meta.setText(f"LV.{lv}" if lv else "")
        pm = self.icons.profile(int(data.get("profileIconId") or 0), 56)
        self.q_avatar.set(pm, name or "?")
        self.q_result.setVisible(True)
        self.q_rank.setVisible(True)
        self.q_rank.setText("段位：客户端只对本人返回排位数据，他人的历史段位需要第三方战绩服务（本工具未接入）。")
        self.q_hist_btn.setVisible(True)
        self.q_hist_host.setVisible(False)
        self._q_puuid = str(data.get("puuid") or "")
        self._q_name = f"{name}#{tag}" if tag else name
        self._toast("已找到召唤师", True)

    def _set_state(self, key: str) -> None:
        ok, msg = social.set_availability(self.session.client, key)
        if ok:
            for k, b in self.state_btns.items():
                b.setChecked(k == key)
        self._toast(msg, ok)

    def _spectate_friend(self, data: Dict[str, Any]) -> None:
        ok, msg = social.spectate(self.session.client, data.get("display", ""))
        self._toast(msg, ok)



    def _load_player_history(self) -> None:
        from PySide6.QtWidgets import QWidget as _W

        from ...services.dataset import get_dataset

        client = self.session.client
        if client is None or not self._q_puuid:
            return
        for i in reversed(range(self.q_hist_lay.count())):
            it = self.q_hist_lay.takeAt(i)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        games = client.player_matches(self._q_puuid, 8)
        if not games:
            self.q_hist_lay.addWidget(Label("没有读到该玩家的最近对局（可能未公开或接口限制）。", 9, 400, T().text3))
            self.q_hist_host.setVisible(True)
            return
        ds = get_dataset()
        for g in games:
            parts = g.get("participants") or []
            if not parts:
                continue
            st = parts[0].get("stats") or {}
            champ = ds.champ(parts[0].get("championId") or 0) or {}
            row = QHBoxLayout()
            row.setSpacing(6)
            av = Avatar(22, 6)
            av.set(self.icons.champion(parts[0].get("championId") or 0, 44), champ.get("name", "?"))
            row.addWidget(av)
            row.addWidget(Label(champ.get("name") or "-", 10, 500, T().text), 1)
            win = bool(st.get("win"))
            row.addWidget(Label("胜" if win else "负", 9, 600, "#2E8B6E" if win else "#D14B3E"))
            kda = f"{int(st.get('kills') or 0)}/{int(st.get('deaths') or 0)}/{int(st.get('assists') or 0)}"
            row.addWidget(Label(kda, 9, 500, T().text3, numeric=True))
            holder = _W()
            holder.setLayout(row)
            self.q_hist_lay.addWidget(holder)
        self.q_hist_host.setVisible(True)

    def _toast(self, msg: str, ok: bool = True) -> None:
        try:
            from ..widgets import Toast

            Toast(msg)
        except Exception:  # noqa: BLE001
            pass

    def on_show(self) -> None:
        self.refresh()
