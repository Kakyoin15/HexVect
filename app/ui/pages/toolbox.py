"""工具箱：区域校准、OCR 自检、接口连通性、浮层预览、运行日志。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QProgressBar,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from ...core.config import Settings
from ...services import lcu
from ...services.dataset import get_dataset
from ...services.ocr import available_backends
from ...services.screen import REGION_LABELS
from ...services.session import PHASE_CN, GameSession
from ..widgets import (
    Chip, HLine, Label, Label as L, PageHeader, Panel, ScrollPage, Segmented, T, clear_layout, toast,
)

# ARAMKit 公开“海克斯稀有度概率”页（v16.24 · 2026-12-20 · 约 4958 万场）：
# 阶段基础分布（第 1 选）与相邻阶段条件转移矩阵（行=当前阶段稀有度，列=下一阶段）。
# 行/列顺序均为 (白银, 黄金, 棱彩)，单位为 %。
AUG_BASE = (11.5, 60.7, 27.8)
AUG_TRANS = (
    ((2.7, 57.0, 40.2), (33.4, 40.3, 26.3), (32.6, 48.8, 18.6)),   # 第 1 选 → 第 2 选
    ((27.1, 42.3, 30.6), (28.4, 43.7, 28.0), (35.2, 48.1, 16.7)),  # 第 2 选 → 第 3 选
    ((31.5, 40.0, 28.5), (26.8, 47.0, 26.2), (34.7, 47.3, 18.0)),  # 第 3 选 → 第 4 选
)
AUG_ODDS_NAMES = ("白银", "黄金", "棱彩")
AUG_ODDS_COLORS = ("#B9C4D4", "#E5B053", "#C084FC")


def conditional_odds(choices) -> Optional[List[List[float]]]:
    """已知部分阶段稀有度时，推算每个阶段的三档条件概率（%）。

    choices: 长度 4，0=未选，1=白银，2=黄金，3=棱彩。
    例：(1,0,0,0) 表示“第 1 选白银”，返回第 2/3/4 选分别的三档概率；
    (1,2,0,0) 表示“第 1 选白银、第 2 选黄金”，返回第 3/4 选的三档概率。
    做法：用阶段基础分布 + 相邻阶段条件转移枚举 3^4=81 条序列后条件归一化。
    组合概率为 0 时返回 None。
    """
    import itertools

    cs = [int(x or 0) for x in (choices or [])]
    cs = (cs + [0, 0, 0, 0])[:4]
    total = 0.0
    acc = [[0.0, 0.0, 0.0] for _ in range(4)]
    for seq in itertools.product(range(3), repeat=4):
        if any(c and seq[i] != c - 1 for i, c in enumerate(cs)):
            continue
        p = float(AUG_BASE[seq[0]])
        for st in range(3):
            p *= float(AUG_TRANS[st][seq[st]][seq[st + 1]]) / 100.0
        if p <= 0:
            continue
        total += p
        for st in range(4):
            acc[st][seq[st]] += p
    if total <= 0:
        return None
    return [[v / total * 100.0 for v in row] for row in acc]


class Row(QWidget):
    def __init__(self, title: str, desc: str, control: Optional[QWidget] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(1)
        col.addWidget(L(title, 12, 600))
        if desc:
            d = L(desc, 9, 400, T().text3)
            d.setWordWrap(True)
            col.addWidget(d)
        lay.addLayout(col, 1)
        if control is not None:
            lay.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)


class _RewardSignals(QObject):
    done = Signal(object, object, object, object)
    fail = Signal(str)


class _RewardJob(QRunnable):
    def __init__(self, client) -> None:
        super().__init__()
        self.client = client
        self.sig = _RewardSignals()

    def run(self) -> None:
        try:
            from ...services import rewards

            data = (
                rewards.loot_summary(self.client),
                rewards.missions(self.client),
                rewards.events(self.client),
                rewards.reward_grants(self.client),
            )
            self.sig.done.emit(*data)
        except Exception as exc:  # noqa: BLE001
            self.sig.fail.emit(str(exc))


class _ClaimSignals(QObject):
    done = Signal(int, str)
    fail = Signal(str)


class _ClaimJob(QRunnable):
    """领取放后台线程，避免 LCU 慢时卡住工具箱/游戏界面。"""

    def __init__(self, client, mission_id: str = "") -> None:
        super().__init__()
        self.client = client
        self.mission_id = mission_id
        self.sig = _ClaimSignals()

    def run(self) -> None:
        try:
            from ...services import rewards

            if self.mission_id:
                n, msg = rewards.claim_mission_rewards(self.client, self.mission_id)
            else:
                n, msg = rewards.claim_all(self.client)
            self.sig.done.emit(int(n or 0), str(msg or ""))
        except Exception as exc:  # noqa: BLE001
            self.sig.fail.emit(str(exc))


class ToolboxPage(QWidget):
    def __init__(self, settings: Settings, session: GameSession, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.s = settings
        self.session = session
        self.ds = get_dataset()
        self._build()
        self.session.log.connect(self._append_log)
        self._refresh_status()

    # ------------------------------------------------------------ 结构
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = PageHeader("工具箱", "区域校准 · OCR 自检 · 接口连通性 · 浮层预览", margins=(24, 14, 24, 2))
        head.setFixedHeight(74)
        root.addWidget(head)

        scroll = ScrollPage(margins=24)
        body = scroll.body
        root.addWidget(scroll, 1)

        cols = QHBoxLayout()
        cols.setSpacing(12)
        cols.addWidget(self._screen_card(), 1)
        cols.addWidget(self._lcu_card(), 1)
        body.addLayout(cols)

        cols2 = QHBoxLayout()
        cols2.setSpacing(12)
        cols2.addWidget(self._overlay_card(), 1)
        cols2.addWidget(self._data_card(), 1)
        body.addLayout(cols2)

        body.addWidget(self._augment_odds_card())
        body.addWidget(self._client_fix_card())
        body.addWidget(self._rewards_card())

        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setFixedHeight(180)
        self.log_box.setStyleSheet(
            f"background: {T().bg1}; border: 1px solid {T().line}; border-radius: 10px;"
            f" color: {T().text2}; font-family: Consolas; font-size: 11px; padding: 8px;"
        )
        log_card = Panel(padding=16, radius=14, spacing=8)
        top = QHBoxLayout()
        top.addWidget(L("运行日志", 13, 600))
        top.addStretch(1)
        clear = QPushButton("清空")
        clear.setObjectName("Ghost")
        clear.clicked.connect(self.log_box.clear)
        top.addWidget(clear)
        log_card.box.addLayout(top)
        log_card.box.addWidget(self.log_box)
        body.addWidget(log_card)
        body.addStretch(1)

    def _augment_odds_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=8)
        self._odds_choices = [0, 0, 0, 0]
        self._odds_segs = []
        head = QHBoxLayout()
        head.addWidget(L("海克斯稀有度概率（条件查询）", 13, 600))
        head.addWidget(Chip("可查询 · 16.24", T().accent, T().accent_soft, size=8))
        head.addStretch(1)
        reset = QPushButton("清空条件")
        reset.setObjectName("Ghost")
        reset.setFixedHeight(28)
        reset.clicked.connect(self._reset_odds)
        head.addWidget(reset)
        head.addWidget(L("ARAMKit · 2026-12-20 · 4958 万场", 8, 400, T().text3))
        p.box.addLayout(head)
        sub = L("选择已知阶段（可多选）：例如第 1 选白银 → 算出后 3 轮三档概率；第 1 选白银 + 第 2 选黄金 → 算出后 2 轮；以此类推。", 9, 400, T().text3)
        sub.setWordWrap(True)
        p.box.addWidget(sub)

        for i in range(4):
            r = QHBoxLayout()
            r.setSpacing(8)
            lb = L(f"第 {i + 1} 选", 10, 500, T().text2)
            lb.setFixedWidth(52)
            r.addWidget(lb)
            seg = Segmented(["未选", "白银", "黄金", "棱彩"], 0)
            seg.changed.connect(lambda idx, k=i: self._on_odds_choice(k, idx))
            self._odds_segs.append(seg)
            r.addWidget(seg)
            r.addStretch(1)
            p.box.addLayout(r)

        legend = QHBoxLayout()
        legend.setSpacing(8)
        legend.addWidget(L("图例：", 8, 400, T().text3))
        for nm, c in zip(AUG_ODDS_NAMES, AUG_ODDS_COLORS):
            legend.addWidget(L(nm, 9, 600, c))
        legend.addStretch(1)
        p.box.addLayout(legend)

        self._odds_box = QVBoxLayout()
        self._odds_box.setSpacing(6)
        p.box.addLayout(self._odds_box)
        self._render_odds()
        p.box.addWidget(HLine(dotted=True))
        p.box.addWidget(L(
            "数据：ARAMKit 公开概率页 16.24 / 2026-12-20（约 4958 万场）；由阶段基础分布与相邻阶段条件转移矩阵推算，"
            "仅作参考，实际以当局客户端为准。", 8, 400, T().text3))
        return p

    def _on_odds_choice(self, stage: int, idx: int) -> None:
        if 0 <= stage < 4:
            self._odds_choices[stage] = max(0, min(3, int(idx)))
        self._render_odds()

    def _reset_odds(self) -> None:
        self._odds_choices = [0, 0, 0, 0]
        for seg in getattr(self, "_odds_segs", []):
            seg.set_current(0)
        self._render_odds()

    def _render_odds(self) -> None:
        if not hasattr(self, "_odds_box"):
            return
        clear_layout(self._odds_box)
        choices = list(getattr(self, "_odds_choices", [0, 0, 0, 0]))
        probs = conditional_odds(choices)
        if probs is None:
            self._odds_box.addWidget(L("当前已选条件组合在样本中概率为 0%（未出现），请调整已选阶段。", 10, 500, "#E0913C"))
            return
        chosen = [f"第 {i + 1} 选 {AUG_ODDS_NAMES[c - 1]}" for i, c in enumerate(choices) if c]
        if chosen:
            cond = L("已选条件：" + "、".join(chosen) + " → 未选阶段显示条件概率，已选阶段固定为 100%", 9, 500, T().accent)
            cond.setWordWrap(True)
            self._odds_box.addWidget(cond)
        else:
            self._odds_box.addWidget(L("尚未选择条件，下面为各阶段的无条件出现率（第 1 选黄金最多）。", 9, 400, T().text3))
        for i in range(4):
            vals = probs[i]
            known = choices[i] > 0
            row = QHBoxLayout()
            row.setSpacing(8)
            lb = L(f"第 {i + 1} 选" + ("·已知" if known else ""), 10, 700 if known else 500,
                   T().accent if known else T().text2)
            lb.setFixedWidth(76)
            row.addWidget(lb)
            bar = QHBoxLayout()
            bar.setSpacing(2)
            for v, c in zip(vals, AUG_ODDS_COLORS):
                if v <= 0.05:
                    continue
                seg = QWidget()
                seg.setFixedHeight(9)
                seg.setStyleSheet(f"background: {c}; border-radius: 4px;")
                bar.addWidget(seg, max(1, int(round(v * 10))))
            if bar.count() == 0:
                bar.addStretch(1)
            row.addLayout(bar, 1)
            for v, c in zip(vals, AUG_ODDS_COLORS):
                val = L(f"{v:.1f}%", 9, 600, c, numeric=True)
                val.setFixedWidth(44)
                val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                row.addWidget(val)
            self._odds_box.addLayout(row)

    def _client_fix_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=8)
        head = QHBoxLayout()
        head.addWidget(L("客户端修复", 13, 600))
        head.addStretch(1)
        head.addWidget(Chip("LCU 公开接口", T().text3, T().bg3, size=8))
        p.box.addLayout(head)
        p.box.addWidget(L("卡在结算转圈、或客户端 UI 卡死时使用；热重载不会触发排队。", 9, 400, T().text3))
        row = QHBoxLayout()
        row.setSpacing(8)
        b1 = QPushButton("跳过结算")
        b1.setObjectName("Primary")
        b1.clicked.connect(self._skip_stats)
        b2 = QPushButton("热重载客户端")
        b2.setObjectName("Ghost")
        b2.clicked.connect(self._restart_client)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        p.box.addLayout(row)
        return p

    def _skip_stats(self) -> None:
        client = self.session.client
        if client is None:
            toast("未连接客户端")
            return
        ok, _ = client.post("/lol-lobby/v2/play-again")
        toast("已请求跳过结算，回到大厅" if ok else "跳过失败：客户端可能不在结算页")

    def _restart_client(self) -> None:
        client = self.session.client
        if client is None:
            toast("未连接客户端")
            return
        ok, _ = client.post("/riotclient/kill-and-restart-ux")
        toast("已发送热重载指令，客户端会重启" if ok else "热重载失败")

    def on_show(self) -> None:
        if hasattr(self, "rw_loot"):
            QTimer.singleShot(40, self._refresh_rewards)

    def _rewards_card(self) -> Panel:
        from ...services import rewards

        p = Panel(padding=16, radius=14, spacing=8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(L("奖励与任务", 13, 600))
        self.rw_chip = Chip("读取中", T().text3, T().bg3, size=11)
        self.rw_chip.setFixedHeight(26)
        head.addWidget(self.rw_chip)
        head.addStretch(1)
        refresh = QPushButton("刷新")
        refresh.setFixedHeight(28)
        refresh.clicked.connect(self._refresh_rewards)
        head.addWidget(refresh)
        claim_btn = QPushButton("一键领取")
        claim_btn.setFixedHeight(28)
        claim_btn.clicked.connect(self._claim_all)
        head.addWidget(claim_btn)
        p.box.addLayout(head)
        p.box.addWidget(L("任务进度实时读取自客户端；「一键领取」会处理：可领任务奖励、待选奖励、事件/通行证、可兑换战利品。"
                          "奖励实际发放由官方客户端确认，失败会如实提示；任务奖励若已由客户端自动发放，则只显示已完成。", 9, 400, T().text3))

        self.rw_loot = QHBoxLayout()
        self.rw_loot.setSpacing(6)
        p.box.addLayout(self.rw_loot)

        self.rw_mission_lay = QVBoxLayout()
        self.rw_mission_lay.setSpacing(3)
        p.box.addLayout(self.rw_mission_lay)

        self.rw_event = L("", 10, 400, T().text3)
        p.box.addWidget(self.rw_event)
        # 不在这里同步读 LCU：客户端忙时会把“打开工具箱”卡成 2–5 秒
        QTimer.singleShot(80, self._refresh_rewards)
        return p

    def _refresh_rewards(self) -> None:
        if getattr(self, "_refreshing", False):
            return
        client = self.session.client
        if client is None:
            self.rw_chip.set_style("未连接", T().text3, T().bg3)
            self.rw_event.setText("连上客户端后才能读取战利品与任务。")
            return
        self._refreshing = True
        self.rw_chip.set_style("读取中…", T().text3, T().bg3)
        job = _RewardJob(client)
        job.sig.done.connect(self._on_rewards)
        job.sig.fail.connect(self._on_rewards_fail)
        QThreadPool.globalInstance().start(job)

    def _on_rewards_fail(self, msg: str) -> None:
        self._refreshing = False
        self.rw_chip.set_style("读取失败", "#BE5545", T().bg3)
        self.rw_event.setText(f"读取失败：{msg}")

    def _on_rewards(self, summary, ms, ev, grants=None) -> None:  # noqa: ANN001
        self._refreshing = False
        self._render_rewards(summary, ms, ev, grants or [])

    def _render_rewards(self, summary, ms, ev, grants=None) -> None:  # noqa: ANN001
        grants = list(grants or [])
        clear_layout(self.rw_loot)
        clear_layout(self.rw_mission_lay)
        chest = sum(x["count"] for x in summary if x["type"] == "CHEST")
        claimable = [m for m in ms if m.get("claimable")]
        pending = [m for m in ms if not m.get("done") and not m.get("claimable")]
        done = [m for m in ms if m.get("done")]
        chip_bits = [f"{len(summary)} 类"]
        if chest:
            chip_bits.append(f"宝箱 {chest}")
        if claimable:
            chip_bits.append(f"可领任务 {len(claimable)}")
        if grants:
            chip_bits.append(f"待选奖励 {len(grants)}")
        self.rw_chip.set_style(" · ".join(chip_bits),
                               T().accent, T().accent_soft)
        for item in summary[:6]:
            chip = Chip(f"{item['type_cn']} {item['count']}", T().text2, T().bg3, size=11)
            chip.setFixedHeight(28)
            self.rw_loot.addWidget(chip)
        self.rw_loot.addStretch(1)

        head_row = QWidget()
        hl = QHBoxLayout(head_row)
        hl.setContentsMargins(0, 2, 0, 2)
        hl.setSpacing(6)
        hl.addWidget(L("任务与进度", 12, 600, T().text2))
        c1 = Chip(f"进行中 {len(pending)}", T().text3, T().bg3, size=10)
        c1.setFixedHeight(24)
        c2 = Chip(f"可领取 {len(claimable) + len(grants)}", T().accent, T().accent_soft, size=10)
        c2.setFixedHeight(24)
        c3 = Chip(f"已完成 {len(done)}", T().text3, T().bg3, size=10)
        c3.setFixedHeight(24)
        hl.addWidget(c1)
        hl.addWidget(c2)
        hl.addWidget(c3)
        hl.addStretch(1)
        self.rw_mission_lay.addWidget(head_row)

        show = (claimable + pending)[:8]
        for m in show:
            box = QWidget()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(0, 2, 0, 5)
            bl.setSpacing(2)
            trow = QHBoxLayout()
            trow.setSpacing(5)
            title = Label(m.get("title") or m.get("desc") or m.get("name") or "任务", 11, 500, T().text)
            title.setWordWrap(True)
            trow.addWidget(title, 1)
            if m.get("claimable"):
                c = Chip("可领取", T().accent, T().accent_soft, size=9)
                c.setFixedHeight(22)
                trow.addWidget(c)
                btn = QPushButton("领取")
                btn.setFixedHeight(24)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, mid=m.get("id"): self._claim_mission(mid))
                trow.addWidget(btn)
            else:
                c = Chip("进行中", T().text3, T().bg3, size=9)
                c.setFixedHeight(22)
                trow.addWidget(c)
            bl.addLayout(trow)
            if m.get("desc") and m.get("desc") != title.text():
                d = Label(m["desc"], 9, 400, T().text3)
                d.setWordWrap(True)
                bl.addWidget(d)
            objs = m.get("objectives") or []
            for ob in objs:
                text = ob.get("desc") or "进度"
                cur, total = int(ob.get("cur") or 0), int(ob.get("total") or 0)
                line = QHBoxLayout()
                line.setSpacing(6)
                line.addWidget(Label(text, 10, 400, T().text3), 1)
                line.addWidget(Label(f"{cur}/{total}" if total else f"{cur}", 10, 500, T().text2, numeric=True))
                bl.addLayout(line)
                if total:
                    bar = QProgressBar()
                    bar.setRange(0, max(1, total))
                    bar.setValue(min(cur, max(1, total)))
                    bar.setTextVisible(False)
                    bar.setFixedHeight(4)
                    bar.setStyleSheet(
                        f"QProgressBar{{background:{T().bg3};border:none;border-radius:2px;}}"
                        f"QProgressBar::chunk{{background:{T().accent};border-radius:2px;}}")
                    bl.addWidget(bar)
            if m.get("rewards"):
                bl.addWidget(Label("奖励：" + " / ".join(m["rewards"]), 9, 400, T().text3))
            self.rw_mission_lay.addWidget(box)

        if not show:
            self.rw_mission_lay.addWidget(L("· 没有进行中或可领取的任务", 9, 400, T().text3))
        elif len(claimable) + len(pending) > len(show):
            self.rw_mission_lay.addWidget(L(f"· 另有 {len(claimable) + len(pending) - len(show)} 个任务未展开", 9, 400, T().text3))

        tail_bits: List[str] = []
        if ev:
            names = "；".join(f"{e['name']}（至 {e['end'][:10]}）" for e in ev[:2])
            tail_bits.append("事件：" + names)
        else:
            tail_bits.append("事件：当前没有进行中的通行证")
        if grants:
            gnames = " / ".join(str(g.get("name") or "待选奖励") for g in grants[:2])
            tail_bits.append(f"待选奖励：{gnames}" + (f" 等 {len(grants)} 项" if len(grants) > 2 else ""))
        self.rw_event.setText("　".join(tail_bits))

    def _claim_all(self) -> None:
        if getattr(self, "_claiming", False):
            return
        client = self.session.client
        if client is None:
            from ..widgets import toast

            toast("未连接客户端")
            return
        self._claiming = True
        self.rw_chip.set_style("领取中…", T().text3, T().bg3)
        job = _ClaimJob(client)
        job.sig.done.connect(self._on_claim_done)
        job.sig.fail.connect(self._on_claim_fail)
        QThreadPool.globalInstance().start(job)

    def _claim_mission(self, mid: str) -> None:
        if getattr(self, "_claiming", False):
            return
        client = self.session.client
        if client is None:
            from ..widgets import toast

            toast("未连接客户端")
            return
        self._claiming = True
        job = _ClaimJob(client, str(mid or ""))
        job.sig.done.connect(self._on_claim_done)
        job.sig.fail.connect(self._on_claim_fail)
        QThreadPool.globalInstance().start(job)

    def _on_claim_done(self, _n: int, msg: str) -> None:
        from ..widgets import toast

        self._claiming = False
        toast(msg, 3600)
        self._refresh_rewards()

    def _on_claim_fail(self, msg: str) -> None:
        from ..widgets import toast

        self._claiming = False
        toast(f"领取失败：{msg}", 3200)
        self._refresh_rewards()

    def _screen_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=10)
        head = QHBoxLayout()
        head.addWidget(L("屏幕识别", 13, 600))
        head.addStretch(1)
        self.ocr_chip = Chip("检测中…", T().text3, T().bg3, size=9)
        head.addWidget(self.ocr_chip)
        p.box.addLayout(head)
        p.box.addWidget(HLine())

        be = available_backends()
        p.box.addWidget(
            Row(
                "识别后端",
                f"系统 OCR：{'可用' if be['winrt'] else '不可用'} · RapidOCR：{'可用' if be['rapidocr'] else '未安装'}",
                Chip(self.session.ocr.backend_name or "无", T().accent, T().accent_soft, size=9),
            )
        )
        test_btn = QPushButton("截取并识别一次")
        test_btn.setObjectName("Primary")
        test_btn.clicked.connect(self._test_ocr)
        p.box.addWidget(Row("OCR 自检", "对「海克斯三选一」区域截屏并识别，结果会显示在下方", test_btn))
        self.test_out = QPlainTextEdit()
        self.test_out.setReadOnly(True)
        self.test_out.setFixedHeight(64)
        self.test_out.setStyleSheet(
            f"background: {T().bg1}; border: 1px solid {T().line}; border-radius: 8px;"
            f" color: {T().text2}; font-family: Consolas; font-size: 10px; padding: 6px;"
        )
        p.box.addWidget(self.test_out)

        p.box.addWidget(HLine())
        p.box.addWidget(L("区域校准（相对屏幕的百分比，换分辨率不用重调）", 11, 600, T().text2))
        grid = QGridLayout()
        grid.setSpacing(6)
        self.spins: Dict[str, Dict[str, QSpinBox]] = {}
        for r, key in enumerate(["augments", "champ_cards", "shop"]):
            reg = self.session.region(key)
            grid.addWidget(L(REGION_LABELS.get(key, key), 10, 500, T().text2), r, 0)
            box = {}
            for c, (field, val) in enumerate((("x", reg.x), ("y", reg.y), ("w", reg.w), ("h", reg.h))):
                sp = QSpinBox()
                sp.setRange(0, 100)
                sp.setValue(int(round(val * 100)))
                sp.setSuffix("%")
                sp.setFixedWidth(64)
                sp.valueChanged.connect(self._save_regions)
                grid.addWidget(sp, r, 1 + c)
                box[field] = sp
            self.spins[key] = box
        p.box.addLayout(grid)
        hint = L("提示：默认值按 16:9 估算。若识别不到，先把「海克斯三选一」纵向范围对准卡片标题行。", 9, 400, T().text3)
        hint.setWordWrap(True)
        p.box.addWidget(hint)
        return p

    def _lcu_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=10)
        head = QHBoxLayout()
        head.addWidget(L("客户端接口（LCU）", 13, 600))
        head.addStretch(1)
        self.lcu_chip = Chip("未连接", T().text3, T().bg3, size=9)
        head.addWidget(self.lcu_chip)
        p.box.addLayout(head)
        p.box.addWidget(HLine())
        self.lcu_info = L("等待探测…", 10, 400, T().text2)
        self.lcu_info.setWordWrap(True)
        p.box.addWidget(self.lcu_info)
        self.dir_edit = QLineEdit(self.s.lcu.install_dir)
        self.dir_edit.setPlaceholderText(r"安装目录，例如 D:\WeGameApps\英雄联盟")
        self.dir_edit.editingFinished.connect(self._save_dir)
        p.box.addWidget(self.dir_edit)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        b1 = QPushButton("重新探测")
        b1.setObjectName("Primary")
        b1.clicked.connect(self._reconnect)
        btns.addWidget(b1)
        b2 = QPushButton("测试阶段读取")
        b2.clicked.connect(self._test_phase)
        btns.addWidget(b2)
        btns.addStretch(1)
        p.box.addLayout(btns)
        p.box.addWidget(
            L("只读取 lockfile 端口与口令，调用客户端本地 REST 接口；不注入、不改文件、不读内存。", 9, 400, T().text3)
        )
        return p

    def _overlay_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=10)
        p.box.addWidget(L("浮层预览", 13, 600))
        p.box.addWidget(HLine())
        p.box.addWidget(
            L("不用开游戏也能检查浮层版式：点下面的按钮会用演示数据把浮层显示在屏幕上方。", 10, 400, T().text3)
        )
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, (key, label) in enumerate((("champ", "选人浮层"), ("aug", "海克斯浮层"), ("shop", "商店浮层"), ("post", "结算浮层"))):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, k=key: self._preview(k))
            grid.addWidget(b, i // 2, i % 2)
        p.box.addLayout(grid)
        p.box.addWidget(HLine())
        self.overlay_state = L("浮层未显示", 9, 400, T().text3)
        p.box.addWidget(self.overlay_state)
        p.box.addStretch(1)
        return p

    def _data_card(self) -> Panel:
        p = Panel(padding=16, radius=14, spacing=10)
        p.box.addWidget(L("数据与缓存", 13, 600))
        p.box.addWidget(HLine())
        meta = self.ds.meta or {}
        p.box.addWidget(Row("数据版本", f"PATCH {meta.get('patch','-')} · 统计日 {meta.get('dataDate','-')}", None))
        p.box.addWidget(Row("数据规模", f"{len(self.ds.champions)} 英雄 · {len(self.ds.augments)} 海克斯 · {len(self.ds.items)} 装备", None))
        p.box.addWidget(Row("来源", "Riot Data Dragon（官方）+ 第三方公开统计快照", None))
        btns = QHBoxLayout()
        btns.setSpacing(8)
        b1 = QPushButton("重置区域")
        b1.clicked.connect(self._reset_regions)
        btns.addWidget(b1)
        b2 = QPushButton("清理图标缓存")
        b2.clicked.connect(self._clear_cache)
        btns.addWidget(b2)
        btns.addStretch(1)
        p.box.addLayout(btns)
        p.box.addStretch(1)
        return p

    # ------------------------------------------------------------ 动作
    def _save_regions(self) -> None:
        from ...services.screen import Region

        for key, box in self.spins.items():
            self.session.set_region(
                key,
                Region(box["x"].value() / 100, box["y"].value() / 100, box["w"].value() / 100, box["h"].value() / 100),
            )
        self.s.save()

    def _reset_regions(self) -> None:
        from ...services.screen import DEFAULT_REGIONS

        for key, reg in DEFAULT_REGIONS.items():
            self.session.set_region(key, reg)
            box = self.spins.get(key)
            if box:
                for f, v in (("x", reg.x), ("y", reg.y), ("w", reg.w), ("h", reg.h)):
                    box[f].setValue(int(round(v * 100)))
        self.s.save()
        toast("已恢复默认区域")

    def _clear_cache(self) -> None:
        from ...core import paths
        import shutil

        try:
            shutil.rmtree(paths.icon_cache_dir(), ignore_errors=True)
            paths.icon_cache_dir().mkdir(parents=True, exist_ok=True)
            toast("图标缓存已清理，重启后重新下载")
        except Exception as exc:  # noqa: BLE001
            toast(f"清理失败：{exc}")

    def _save_dir(self) -> None:
        self.s.lcu.install_dir = self.dir_edit.text().strip()
        self.s.save()

    def _reconnect(self) -> None:
        self._save_dir()
        self.session._discover()  # noqa: SLF001
        self._refresh_status()
        toast("已重新探测客户端")

    def _test_phase(self) -> None:
        c = self.session.client
        if not c:
            toast("未连接客户端")
            return
        phase = c.phase()
        s = c.summoner() or {}
        self.lcu_info.setText(
            f"阶段：{PHASE_CN.get(phase, phase)}（{phase}）\n"
            f"召唤师：{s.get('gameName','')}#{s.get('tagLine','')}\n"
            f"来源：{self.session.st.lcu_source or '-'}"
        )
        toast("接口读取正常")

    def _test_ocr(self) -> None:
        cap = self.session.capture
        if not cap.available:
            self.test_out.setPlainText("截图组件不可用")
            return
        reg = self.session.region("augments")
        frame = cap.grab_region(reg, cap.monitor_rect())
        if frame is None:
            self.test_out.setPlainText("截取失败（可能没有桌面权限）")
            return
        res = self.session.ocr.recognize(frame)
        lines = "\n".join(f"[{l.conf:.2f}] {l.text}" for l in res.lines) or "（未识别到文字）"
        self.test_out.setPlainText(f"{res.backend} · {res.elapsed_ms:.0f}ms · {frame.shape[1]}×{frame.shape[0]}\n{lines}")

    def _preview(self, key: str) -> None:
        win = self.window()
        hud = getattr(win, "hud", None)
        if hud is None:
            toast("浮层模块未就绪")
            return
        hud.preview(key)
        self.overlay_state.setText(f"已显示预览：{key}")

    # ------------------------------------------------------------ 状态
    def _refresh_status(self) -> None:
        st = self.session.st
        self.lcu_chip.setText("已连接" if st.connected else "未连接")
        self.lcu_chip.set_style(
            "已连接" if st.connected else "未连接",
            "#3FBF8F" if st.connected else T().text3,
            T().bg3,
        )
        self.ocr_chip.setText(f"{self.session.ocr.backend_name or 'off'}")
        if st.lcu_source:
            self.lcu_info.setText(f"来源：{st.lcu_source}\n召唤师：{st.summoner or '-'}")

    def _append_log(self, level: str, text: str) -> None:
        import time

        color = {"ok": "#3FBF8F", "warn": "#E0913C", "error": "#E4572E"}.get(level, T().text2)
        stamp = time.strftime("%H:%M:%S")
        self.log_box.appendHtml(f"<span style='color:{T().text3}'>{stamp}</span> <span style='color:{color}'>{text}</span>")

    def on_state(self, st: Dict[str, Any]) -> None:
        self._refresh_status()
