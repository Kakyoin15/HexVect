"""会话编排：把「LCU 官方接口 + 屏幕 OCR」合成一份 UI 可消费的状态。

原则
- LCU 只读/只调用官方本地 REST 接口；屏幕只截取固定区域做文字识别。
- 任何识别结果都带置信度与来源，识别不到就如实显示「未识别」，不猜。
- 海克斯轮次与「已选」由候选卡出现/消失 + 人工确认共同维护；池子被改写（质变/潘多拉）时
  立即作废旧结论，避免过期推荐。
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal

from ..core.config import Settings
from . import gamewin, lcu
from .dataset import Dataset, get_dataset
from .ocr import (
    FrameGate,
    OcrEngine,
    OcrResult,
    OcrWorker,
    compact,
    prepare_augment_frame,
    prepare_champ_frame,
)
from .recommender import PickState, Recommender
from .screen import DEFAULT_REGIONS, Region, ScreenCapture

PHASE_CN = {
    "": "未连接",
    "None": "空闲",
    "Lobby": "房间中",
    "Matchmaking": "匹配中",
    "ReadyCheck": "已就绪检查",
    "ChampSelect": "选人阶段",
    "GameStart": "载入中",
    "InProgress": "对局中",
    "Reconnect": "重连中",
    "WaitingForStats": "结算中",
    "PreEndOfGame": "对局结束",
    "EndOfGame": "结算界面",
    "TerminatedInError": "异常结束",
}

# 玩家在卡面上可能的文字（OCR 用来判断现在是不是选海克斯界面）
AUGMENT_HINTS = ("海克斯", "强化", "选择一个", "轮")


@dataclass
class SessionState:
    phase: str = ""
    connected: bool = False
    window_focused: bool = True
    lcu_source: str = ""
    summoner: str = ""
    summoner_icon: int = 0
    summoner_level: int = 0
    region: str = "国服"
    champion_id: int = 0
    pick_locked: bool = False
    bench: List[int] = field(default_factory=list)
    my_team: List[Dict[str, Any]] = field(default_factory=list)
    their_team: List[int] = field(default_factory=list)
    premade_groups: List[List[int]] = field(default_factory=list)
    party: List[int] = field(default_factory=list)
    timer: Optional[float] = None
    game_rect: Optional[Tuple[int, int, int, int]] = None
    fullscreen: bool = False
    # 海克斯
    stage: int = 1
    candidates: List[int] = field(default_factory=list)
    picked: List[int] = field(default_factory=list)
    pending_pick: List[int] = field(default_factory=list)   # 卡片消失后待确认的三张
    transformed: bool = False
    ocr_text: str = ""
    ocr_ms: float = 0.0
    ocr_backend: str = ""
    ocr_seen: float = 0.0
    shop_open: bool = False
    augment_visible: bool = False
    offer_ids: List[int] = field(default_factory=list)
    special: str = ""
    message: str = ""
    last_error: str = ""

    def dict(self) -> Dict[str, Any]:
        return {
            "phase": self.phase, "connected": self.connected, "window_focused": self.window_focused,
            "summoner": self.summoner,
            "champion_id": self.champion_id, "pick_locked": self.pick_locked,
            "bench": self.bench, "my_team": self.my_team, "premade_groups": self.premade_groups,
            "their_team": self.their_team, "party": self.party, "timer": self.timer,
            "game_rect": self.game_rect, "fullscreen": self.fullscreen, "stage": self.stage,
            "candidates": self.candidates, "picked": self.picked, "pending_pick": self.pending_pick,
            "transformed": self.transformed, "ocr_text": self.ocr_text, "ocr_ms": self.ocr_ms,
            "ocr_backend": self.ocr_backend, "shop_open": self.shop_open,
            "augment_visible": self.augment_visible, "message": self.message,
            "offer_ids": self.offer_ids, "special": self.special,
            "lcu_source": self.lcu_source, "summoner_icon": self.summoner_icon,
            "summoner_level": self.summoner_level, "region": self.region,
        }


class GameSession(QObject):
    state_changed = Signal(dict)
    log = Signal(str, str)          # level, text
    toast = Signal(str)
    phase_changed = Signal(str)

    def __init__(self, settings: Settings, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.s = settings
        # 低配机（4~12 线程的 i3/i5、锐龙 3/5）默认仍选“均衡”，但把无效的
        # 高频 OCR 降下来：海克斯 100ms、商店 0.7s、商店开着时 1.2s 探测一次。
        # 用户显式选“低配优先”时同样走这套间隔（低配档本身 280ms 已更慢）。
        cpu_threads = os.cpu_count() or 8
        self._cpu_threads = int(cpu_threads)
        self._lite = GameSession._is_lite(self.s.perf().get("tier", "balanced"), cpu_threads)
        # 更严格一档：低配档或 ≤8 线程（常见 4C/4T、4C/8T、6C/6T）。这类机器即使有
        # 1650S 独显，CPU 也容易被“主线程截图 + 高频 OCR + 同步 LCU 请求”拖到卡死，
        # 因此进一步降低轮询频率，把 UI 响应让出来。
        self._very_lite = bool(self.s.perf().get("tier") == "low" or self._cpu_threads <= 8)
        self._lcu_poller: Optional[Any] = None
        self._screen_poller: Optional[Any] = None
        self.ds: Dataset = get_dataset()
        self.rec = Recommender(self.ds)
        self.st = SessionState()
        self.client: Optional[lcu.LcuClient] = None
        self._last_discover = 0.0
        self._last_lcu = 0.0
        self._last_screen = 0.0
        self._client_fail_count = 0
        self._manual_redetect = False
        self._last_phase = ""
        self._honored = False
        self._played_again = False
        self._queued = False
        # 点赞是一个“结算界面还没加载完就点会失败”的时序问题：自动点赞必须等
        # ballot/gameId 就绪，失败后按退避重试，不能每个 LCU tick 都硬点一次。
        self._honor_ready_at = 0.0
        self._honor_try_at = 0.0
        self._honor_attempts = 0
        self._honor_game_id = 0
        self._honor_gid_next = 0.0
        self._honor_gave_up = False
        # 手动点赞与自动点赞共用同一套 LCU 接口：加锁串行，避免两边同时 POST；
        # 用户点了“点赞队友”后取消自动返回房间，并且自动流程不再插手。
        self._honor_lock = threading.Lock()
        self._manual_honor = False
        self._auto_play_again_cancelled = False
        self._title_map: Dict[str, int] = {}
        self._name_map: Dict[str, int] = {}
        for c in self.ds.champions:
            title = (c.get("title") or "").replace(" ", "")
            name = (c.get("name") or "").replace(" ", "")
            if title:
                self._title_map[title] = int(c["id"])
            if name:
                self._name_map[name] = int(c["id"])
        self._regions: Dict[str, Region] = dict(DEFAULT_REGIONS)
        old_shop = self.s.regions.get("shop") or {}
        if abs(float(old_shop.get("x", 0)) - 0.02) < 0.01 and abs(float(old_shop.get("w", 0)) - 0.34) < 0.01:
            self.s.regions.pop("shop", None)  # 旧区域太窄且含 HUD 文字，导致商店关闭后浮层不消失
        # 旧版本默认区域迁移：用户升级后 settings.json 里仍保存着旧坐标，
        # 会让新 OCR 区域完全不生效（海克斯不弹、只识别一个英雄）。
        legacy_regions = {
            "augments": ((0.18, 0.38), (0.14, 0.44), (0.145, 0.585), (0.14, 0.58)),
            "champ_offer": ((0.22, 0.45),),
            "champ_offer_0": ((0.23, 0.47),),
            "champ_offer_1": ((0.45, 0.47),),
            "champ_offer_2": ((0.67, 0.47),),
        }
        # 这几块区域随版本改过多次；旧存档一旦写死会导致识别完全失效。
        # 只在 schema 升级时重置一次，之后仍允许用户在区域校准里自定义。
        if int(getattr(self.s, "regions_schema", 0) or 0) < 2:
            for key in ("augments", "champ_offer", "champ_offer_0", "champ_offer_1", "champ_offer_2"):
                self.s.regions.pop(key, None)
            self.s.regions_schema = 2
            try:
                self.s.save()
            except Exception:  # noqa: BLE001
                pass
        # 1.6.5：4 个海克斯选项时，旧默认区域 0.19~0.81 会把第 4 张长标题截断。
        # 仅当用户仍是旧默认坐标时迁移到新默认 0.12~0.88；手动校准过的区域不动。
        if int(getattr(self.s, "regions_schema", 0) or 0) < 3:
            cur_aug = self.s.regions.get("augments") or {}
            try:
                vals = (
                    float(cur_aug.get("x", -1)), float(cur_aug.get("y", -1)),
                    float(cur_aug.get("w", -1)), float(cur_aug.get("h", -1)),
                )
            except Exception:  # noqa: BLE001
                vals = None
            if vals and all(abs(a - b) < 0.02 for a, b in zip(vals, (0.19, 0.34, 0.62, 0.13))):
                self.s.regions.pop("augments", None)
            self.s.regions_schema = 3
            try:
                self.s.save()
            except Exception:  # noqa: BLE001
                pass
        self._gates: Dict[str, "FrameGate"] = {}
        self._last_ocr: Dict[str, float] = {}
        for k, v in (self.s.regions or {}).items():
            try:
                self._regions[k] = Region.from_dict(v)
            except Exception:  # noqa: BLE001
                continue
        self.capture = ScreenCapture(scale=self.s.perf()["capture_scale"])
        self.gate = FrameGate(threshold=self.s.perf()["diff_threshold"])
        self.ocr = OcrEngine(prefer=self.s.ocr.backend, min_conf=self.s.ocr.min_confidence)
        self.st.ocr_backend = self.ocr.backend_name or "off"
        self.ocr_worker = OcrWorker(self.ocr, self._on_ocr)
        self._augment_names = [a["name"] for a in self.ds.augments]
        self._name_to_id = {a["name"]: a["id"] for a in self.ds.augments}
        # 精确匹配走字典，避免每帧对 234 个名字跑 SequenceMatcher（每行 3~5ms）。
        self._compact_name = {
            compact(a["name"]): a["name"] for a in self.ds.augments if a.get("name")
        }
        # 26.24 官方名是「电涌力场」；玩家/OCR 常写成「电力涌场/电涌立场」，
        # 短名 OCR 偶发把「豪猪」看成「豪诸」，用别名兜住。
        self._compact_name.setdefault("电力涌场", "电涌力场")
        self._compact_name.setdefault("电涌立场", "电涌力场")
        self._compact_name.setdefault("豪诸", "豪猪")
        self._candidate_lost_at = 0.0
        self._last_candidate_seen = 0.0
        self._empty_since = 0.0
        self._pending_until = 0.0
        self._candidate_pos: Dict[int, Tuple[float, float]] = {}
        self._augment_positions: Dict[int, Tuple[float, float]] = {}
        self._augment_confident = False
        self._augment_raw_frame = None
        self._augment_raw_ts = 0.0
        self._last_augment_rearm = 0.0
        self._champ_frames: Dict[str, np.ndarray] = {}
        self._champ_threshold: Dict[str, float] = {}
        self._offer_slots: Dict[str, List[int]] = {}
        self._offer_empty: Dict[str, int] = {}
        self._offer_slot_ts: Dict[str, float] = {}
        self._offer_slot_pending: Dict[str, tuple] = {}
        self._offer_slot_hits: Dict[str, int] = {}
        self._offer_pending: List[int] = []
        self._offer_stable_hits = 0
        self._last_champ_probe = 0.0
        self._last_pickable: tuple = ()
        self._premade_session = ""
        self._premade_thread: Optional[Any] = None
        self._premade_cache: Dict[int, tuple] = {}
        self._summoner_names: Dict[int, str] = {}
        self._stable_key: tuple = ()
        self._stable_hits = 0
        self._empty_hits = 0
        self._timer = QTimer(self)
        # 同一次就绪检查只自动接受/提示一次；阶段切走再切回 ReadyCheck 才重置。
        self._ready_accepted = False
        # 25ms tick 只是检查节拍；LCU 仍 0.5s 一次、屏幕按 interval 节流。
        # 这样“无候选时 70ms 抢帧”才能真正生效（100ms timer 会把 70ms 卡成 100ms）。
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)
        self._screen_enabled = True
        self._last_emit: Dict[str, Any] = {}
        self._puuid = ""
        self._last_eog = 0.0
        self._last_eog_id = ""
        self._imported = False
        self.log.emit("info", f"OCR 后端：{self.ocr.backend_name or '不可用'}")
        self.log.emit(
            "info",
            f"识别负载：{'低配模式' if self._lite else '标准模式'}（{os.cpu_count() or '?'} 线程）",
        )

    # ------------------------------------------------------------ 生命周期
    @staticmethod
    def _is_lite(tier: str, cpu_threads: int) -> bool:
        """低配识别模式：用户显式选低配，或机器只有 ≤12 个逻辑线程。

        12 线程覆盖常见的 4C/8T i3、6C/6T 与 6C/12T i5；16 线程以上的机器
        才走 70ms 高频轮询。想强制省电可在设置里选「低配优先」。
        """
        return bool(tier == "low" or int(cpu_threads or 0) <= 12)

    def start(self) -> None:
        self._timer.start()
        # 关键：LCU 轮询（网络请求、历史导入）与屏幕捕获/预处理都放后台线程，
        # 主线程只做轻量状态过期检查和界面刷新。以前这两件事都在 25ms QTimer 的
        # 主线程里同步跑，遇到客户端忙/低配 CPU/高分辨率时会卡到点不动软件。
        self._lcu_poller = _LcuPoller(self)
        self._lcu_poller.start()
        self._screen_poller = _ScreenPoller(self)
        self._screen_poller.start()
        self.log.emit("info", f"会话监控已启动（{'低配/省电' if self._very_lite else ('轻量' if self._lite else '标准')}负载）")

    def stop(self) -> None:
        self._timer.stop()
        for name in ("_lcu_poller", "_screen_poller"):
            th = getattr(self, name, None)
            if th is not None:
                try:
                    th.stop()
                except Exception:  # noqa: BLE001
                    pass
        self.ocr_worker.stop()

    def refresh_perf(self) -> None:
        perf = self.s.perf()
        tier = perf.get("tier", "balanced")
        self._lite = GameSession._is_lite(tier, self._cpu_threads)
        self._very_lite = bool(tier == "low" or self._cpu_threads <= 8)
        self.capture.scale = perf["capture_scale"]
        self.gate.threshold = perf["diff_threshold"]
        for gate in getattr(self, "_gates", {}).values():
            gate.threshold = perf["diff_threshold"]

    def _cache_self_icon(self) -> None:
        """Data Dragon 没有的新头像，从客户端本地资源补一份到缓存。"""
        if not self.client or not self.st.summoner_icon:
            return
        from ..core import paths

        ver = str(self.ds.meta.get("ddragon") or "16.23.1")
        dest = paths.icon_cache_dir() / f"profile_{int(self.st.summoner_icon)}_{ver}.jpg"
        if dest.exists() and dest.stat().st_size > 0:
            return
        data = self.client.get_bytes(f"/lol-game-data/assets/v1/profile-icons/{int(self.st.summoner_icon)}.jpg")
        if data:
            try:
                dest.write_bytes(data)
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ LCU
    def redetect_client(self) -> None:
        """首页“重新检测客户端”按钮：立即清空旧连接/扫描缓存并在后台重新发现。

        不在这里直接调用 lcu.discover（扫盘/验证 alive 可能耗时），
        而是把 _last_lcu/_last_discover 归零唤醒 _LcuPoller，由后台线程马上执行。
        """
        self._manual_redetect = True
        self._client_fail_count = 0
        try:
            lcu.invalidate_discovery_cache()
        except Exception:  # noqa: BLE001
            pass
        self.client = None
        self.st.connected = False
        self._last_discover = 0.0
        self._last_lcu = 0.0
        self.st.last_error = ""
        self._emit()

    def _discover(self) -> None:
        self._last_discover = time.time()
        manual = bool(getattr(self, "_manual_redetect", False))
        if self.s.lcu.auto_discover:
            found = lcu.discover(self.s.lcu.install_dir)
        else:
            found = lcu.discover(self.s.lcu.install_dir) if self.s.lcu.install_dir else None
        if not found:
            if self.client is not None:
                self.log.emit("warn", "客户端已断开")
            self.client = None
            self.st.connected = False
            if manual:
                note = getattr(lcu, "LAST_DISCOVER_NOTE", "") or "未找到客户端"
                self.log.emit("warn", f"重新检测未找到客户端：{note}")
                self.toast.emit(f"未检测到客户端：{note}")
                self._manual_redetect = False
            self._emit()
            return
        client, src = found
        if client.alive():
            self.client = client
            self.st.connected = True
            self.st.lcu_source = src
            self._client_fail_count = 0
            s = client.summoner() or {}
            name = s.get("gameName") or s.get("displayName") or ""
            tag = s.get("tagLine") or ""
            self.st.summoner = f"{name}#{tag}" if tag else name
            self._puuid = str(s.get("puuid") or "")
            self.st.summoner_icon = int(s.get("profileIconId") or 0)
            self.st.summoner_level = int(s.get("summonerLevel") or 0)
            self.st.region = self.s.server_region or "国服"
            self.s.player_name = name
            self.s.player_tag = tag
            self.log.emit("info", f"已连接客户端（{src}），召唤师 {self.st.summoner}")
            if manual:
                self.toast.emit(f"已重新连接客户端（{src}）")
                self._manual_redetect = False
            self._cache_self_icon()
            self._import_history()
        else:
            self.client = None
            self.st.connected = False
            if manual:
                note = "发现客户端端口但未响应（可能客户端尚未登录完成或正在启动）"
                self.log.emit("warn", f"重新检测失败：{note}")
                self.toast.emit(f"未检测到客户端：{note}")
                self._manual_redetect = False
        self._emit()

    def _fill_champ_select_identity(self, parsed: Dict[str, Any]) -> None:
        """补齐 LCU 选人会话里偶尔缺失的英雄/队友名。

        myTeam.championId 在锁定时可能为空，current-champion / my-selection 仍能拿到；
        myTeam 的 summonerName 在国服也可能为空，按 summonerId 补一次并缓存。
        """
        if not self.client:
            return
        now = time.time()
        if not parsed.get("my_champion") and now - self._last_champ_probe > 1.5:
            self._last_champ_probe = now
            cid = 0
            try:
                sel = self.client.my_selection() or {}
                cid = int(sel.get("championId") or 0)
            except Exception:  # noqa: BLE001
                cid = 0
            if not cid:
                try:
                    cid = int(self.client.current_champion() or 0)
                except Exception:  # noqa: BLE001
                    cid = 0
            if cid:
                parsed["my_champion"] = cid
                for p in parsed.get("my_team") or []:
                    if p.get("is_local"):
                        p["champion"] = cid
                        break
        budget = 1
        for p in parsed.get("my_team") or []:
            if p.get("name"):
                continue
            sid = int(p.get("summoner_id") or 0)
            if not sid:
                continue
            if sid in self._summoner_names:
                p["name"] = self._summoner_names[sid]
                continue
            if budget <= 0:
                continue
            budget -= 1
            name = ""
            puuid = ""
            try:
                v = self.client.summoner_by_id(sid) or {}
                puuid = str(v.get("puuid") or "")
                if v.get("gameName") and v.get("tagLine"):
                    name = f"{v['gameName']}#{v['tagLine']}"
                else:
                    name = str(v.get("gameName") or v.get("displayName") or v.get("summonerName") or "")
            except Exception:  # noqa: BLE001
                name = ""
            self._summoner_names[sid] = name
            p["name"] = name
            if puuid:
                p["puuid"] = puuid

    def _maybe_start_premade(self, session_id: str) -> None:
        """一次选人只启动一次后台战绩比对，避免阻塞 LCU 轮询/UI。"""
        if not session_id or session_id == self._premade_session or not self.client:
            return
        self._premade_session = session_id
        self.st.premade_groups = []
        own = {int(x) for x in (self.st.party or []) if x}
        local = next(
            (int(p.get("summoner_id") or 0) for p in self.st.my_team if p.get("is_local")), 0
        )
        members = []
        for p in self.st.my_team:
            if p.get("is_local"):
                continue
            sid = int(p.get("summoner_id") or 0)
            if not sid or sid in own:
                continue
            members.append((sid, str(p.get("puuid") or "")))
        if len(members) < 2:
            return
        self._premade_thread = threading.Thread(
            target=self._premade_worker,
            args=(session_id, members, own, local),
            name="premade-detect",
            daemon=True,
        )
        self._premade_thread.start()

    def _premade_worker(self, session_id: str, members, own, local: int) -> None:
        try:
            client = lcu.LcuClient(self.client.port, self.client.token) if self.client else None
        except Exception:  # noqa: BLE001
            return
        if client is None:
            return
        histories: Dict[int, set] = {}
        for sid, puuid in members:
            try:
                if not puuid:
                    s = client.summoner_by_id(sid) or {}
                    puuid = str(s.get("puuid") or "")
                if not puuid:
                    continue
                cached = self._premade_cache.get(sid)
                if cached and time.time() - cached[0] < 600:
                    games = set(cached[1])
                else:
                    games = {
                        str(g.get("gameId"))
                        for g in client.player_matches(puuid, 10)
                        if g.get("gameId")
                    }
                    self._premade_cache[sid] = (time.time(), games)
                histories[sid] = games
            except Exception:  # noqa: BLE001
                continue
        from .premade import infer_premade_groups

        exclude = set(own)
        if local:
            exclude.add(int(local))
        groups = infer_premade_groups(histories, exclude=exclude)
        if session_id == self._premade_session:
            self.st.premade_groups = groups
            if groups:
                self.log.emit(
                    "info",
                    "检测到开黑分组："
                    + " / ".join(",".join(str(x) for x in g) for g in groups),
                )
            self._emit()

    def _poll_lcu(self) -> None:
        if not self.client:
            self.st.connected = False
            # 手动点“重新检测客户端”时 _last_discover/_last_lcu 已被归零，马上重新扫描；
            # 自动模式下每 5 秒发现一次（发现失败不再被 20 秒负缓存卡住）。
            wait = 0.0 if getattr(self, "_manual_redetect", False) else 5.0
            if time.time() - self._last_discover >= wait:
                self._discover()
            return
        phase = self.client.phase()
        if not phase:
            # 旧版 client 一旦非空就永不重新发现：客户端重启/换端口后 phase 一直空，
            # 软件会永久停在“未连接”。连续 3 次请求失败（约 1.5 秒）就丢弃旧 client 重连。
            self._client_fail_count = int(getattr(self, "_client_fail_count", 0)) + 1
            if self._client_fail_count >= 3:
                self.client = None
                self.st.connected = False
                self._client_fail_count = 0
                self._last_discover = 0.0
                self._last_lcu = 0.0
                self.st.last_error = "客户端连接失联，正在自动重新检测"
                self.log.emit("warn", "客户端连接失联，正在自动重新检测…")
                self._emit()
            return
        self._client_fail_count = 0
        self.st.connected = True
        if phase != self._last_phase:
            old_phase = self._last_phase
            self._last_phase = phase
            self._ready_accepted = False
            self.st.phase = phase
            self.phase_changed.emit(phase)
            self.log.emit("info", f"阶段：{PHASE_CN.get(phase, phase)}")
            if phase not in ("InProgress", "Reconnect"):
                self.st.augment_visible = False
            if phase != "InProgress":
                self.st.shop_open = False
            if phase in ("Lobby", "Matchmaking"):
                self._honored = False
                self._played_again = False
                self._queued = False
                self._honor_ready_at = 0.0
                self._honor_try_at = 0.0
                self._honor_attempts = 0
                self._honor_game_id = 0
                self._honor_gid_next = 0.0
                self._honor_gave_up = False
                self._manual_honor = False
                self._auto_play_again_cancelled = False
                self.st.pending_pick = []
                self._pending_until = 0.0
                self.st.picked = []
                self.st.candidates = []
                self.st.stage = 1
                self.st.transformed = False
            elif phase in ("EndOfGame", "PreEndOfGame", "WaitingForStats") and old_phase not in (
                "EndOfGame", "PreEndOfGame", "WaitingForStats"
            ):
                # 新一局结算：必须先清掉上一局的“已点赞/已返回房间”状态。
                # 有些机器结算后直接回房间/再开一局，不一定经过 Lobby 阶段；
                # 只在 Lobby/Matchmaking 重置会让自动点赞被上一局的 _honored 挡住。
                self._honored = False
                self._played_again = False
                # 客户端刚进结算时 ballot 往往还是空壳（gameId=0、eligibleAllies=[]）。
                # 先留 1.2 秒让结算服务就绪，再开始自动点赞；之后空 ballot 仍会退避重试。
                now = time.monotonic()
                self._honor_ready_at = now + 1.2
                self._honor_try_at = self._honor_ready_at
                self._honor_attempts = 0
                self._honor_game_id = 0
                self._honor_gid_next = 0.0
                self._honor_gave_up = False
                self._manual_honor = False
                self._auto_play_again_cancelled = False
        else:
            self.st.phase = phase

        party = []
        members = self.client.lobby_members()
        if members:
            party = lcu.parse_lobby_party(members)
            self.st.party = party

        if phase == "ChampSelect":
            sess = self.client.champ_select()
            if sess:
                parsed = lcu.parse_champ_select(sess)
                self._fill_champ_select_identity(parsed)
                # 未选英雄时 benchChampions 是客户端给的卡面/备战席候选，优先保留。
                # pickable 只用于诊断和“bench 为空”时的兜底：它可能只返回当前
                # 高亮的一张，或混入备战席/重随池英雄，直接当候选会出现
                # “只推荐一个”或“李青”这种不在大卡上的英雄。
                if not int(parsed.get("my_champion") or 0):
                    try:
                        pickable = self.client.pickable_champion_ids()
                    except Exception:  # noqa: BLE001
                        pickable = []
                    if not parsed.get("bench") and 2 <= len(pickable) <= 6:
                        parsed["bench"] = list(pickable)
                    key = tuple(pickable)
                    if key != getattr(self, "_last_pickable", ()):
                        self._last_pickable = key
                        self.log.emit(
                            "info",
                            f"客户端可选英雄 {len(pickable)} 个：{pickable[:8]}；"
                            f"benchChampions={len(parsed.get('bench') or [])}",
                        )
                sid = parsed.get("session_id") or ""
                if sid and sid != getattr(self, "_cs_session", ""):
                    # 新的一轮选人：清掉上一把的英雄/候选，避免卡牌翻转期还显示旧推荐
                    self._cs_session = sid
                    self._reset_offer_state()
                    self.st.champion_id = 0
                    self.st.pick_locked = False
                    self.st.bench = []
                    self.st.offer_ids = []
                    self.st.my_team = []
                    self.st.premade_groups = []
                    self.st.their_team = []
                    self.st.timer = 0
                    self.st.picked = []
                old_champ = int(self.st.champion_id or 0)
                self.st.champion_id = parsed["my_champion"]
                self.st.pick_locked = bool(parsed.get("pick_locked"))
                if int(parsed["my_champion"] or 0) != old_champ:
                    self._reset_offer_state()
                    self.st.offer_ids = []
                self.st.bench = [c for c in parsed["bench"] if c]
                self.st.my_team = parsed["my_team"]
                self.st.their_team = parsed["their_team"]
                self.st.timer = parsed["timer"]
                self._maybe_start_premade(sid)
        elif phase in ("InProgress", "GameStart", "Reconnect"):
            # 已经离开选人界面：候选/备战席不应继续留在状态里（保留 champion_id 给海克斯用）
            self.st.bench = []
            self.st.offer_ids = []
            self.st.timer = 0
            self.st.pick_locked = False
            # 选人阶段识别出的开黑分组保留到本局结束，局内侧栏继续标注。
        elif phase in ("EndOfGame", "PreEndOfGame", "WaitingForStats"):
            self.st.bench = []
            self.st.offer_ids = []
            self.st.timer = 0
            self.st.pick_locked = False
            self.st.premade_groups = []
            self._capture_game()
            self._maybe_honor()

        self._automate(phase)
        self._emit()

    def _import_history(self, force: bool = False, limit: int = 50) -> None:
        """首次/手动刷新时拉最近对局；自定义对局缺 participants 时再取详情补全。"""
        if not self.client or not self._puuid:
            return
        if self._imported and not force:
            return
        from .history import get_history, record_from_match_history

        try:
            games = self.client.match_history(limit)
        except Exception:  # noqa: BLE001
            return
        recs = []
        for g in games:
            try:
                rec = record_from_match_history(g, self._puuid)
                if rec is None and g.get("gameId"):
                    # 自定义/部分队列的列表项不带 participants，用详情接口补
                    detail = self.client.game_detail(int(g.get("gameId") or 0))
                    if detail:
                        rec = record_from_match_history(detail, self._puuid)
            except Exception:  # noqa: BLE001
                continue
            if rec is not None:
                recs.append(rec)
        self._imported = True
        store = get_history()
        added = store.add_many(recs)
        if added:
            store.drop_demo()
            self.log.emit("ok", f"已导入最近 {added} 局战绩（含自定义）")
            self.toast.emit(f"已导入最近 {added} 局战绩（含自定义）")

    def refresh_history(self) -> None:
        self._imported = False
        self._import_history(force=True, limit=50)

    # ------------------------------------------------------------ 战绩
    def _capture_game(self) -> None:
        """结算阶段抓一次整局数据存进本地战绩（同一局只存一次）。"""
        if not self.client:
            return
        now = time.time()
        if now - self._last_eog < 15:
            return
        block = self.client.eog_stats()
        if not block:
            return
        gid = str(block.get("gameId") or "")
        if gid and gid == self._last_eog_id:
            return
        self._last_eog = now
        self._last_eog_id = gid
        from .history import get_history, record_from_eog

        try:
            rec = record_from_eog(block, self._puuid, self.st.picked, [])
        except Exception as exc:  # noqa: BLE001
            self.log.emit("warn", f"战绩解析失败：{exc}")
            return
        if rec is None:
            return
        get_history().add(rec)
        self.log.emit("ok", f"已保存对局 {rec.id}（{rec.kills}/{rec.deaths}/{rec.assists}）")

    # ------------------------------------------------------------ 自动化
    def _automate(self, phase: str) -> None:
        a = self.s.automation
        if not a.enabled or not self.client:
            return
        if phase == "ReadyCheck" and a.auto_accept:
            # _poll_lcu 每 0.5 秒都会进来：接受成功后必须记住本次 ReadyCheck 已处理，
            # 否则同一轮就绪检查里会反复 accept 并连弹一堆“已自动接受对局”。
            if getattr(self, "_ready_accepted", False):
                return
            rc = self.client.ready_check() or {}
            if (rc.get("state") or "") in ("InProgress", "AwaitingReady"):
                ok, _ = self.client.accept_ready_check()
                if ok:
                    self._ready_accepted = True
                    self.toast.emit("已自动接受对局")
                    self.log.emit("ok", "自动接受对局")
                self._sleep(a.accept_delay_ms)

    @property
    def honored(self) -> bool:
        return self._honored

    def _resolve_game_id(self) -> int:
        """ballot 的 gameId 在结算刚打开时经常是 0，从当前 gameflow 兜底。"""
        if self._honor_game_id:
            return self._honor_game_id
        if not self.client:
            return 0
        now = time.monotonic()
        # eog-stats 在结算服务没起来时会等 2.5s 超时；手动点赞的等待循环里
        # 不能每 0.18 秒都去撞一次，否则按钮会像卡死。
        if now < getattr(self, "_honor_gid_next", 0.0):
            return 0
        self._honor_gid_next = now + 1.2
        gid = 0
        try:
            sess = self.client.gameflow_session() or {}
            gid = int((sess.get("gameData") or {}).get("gameId") or 0)
        except Exception:  # noqa: BLE001
            gid = 0
        if not gid:
            try:
                eog = self.client.eog_stats() or {}
                gid = int(eog.get("gameId") or 0)
            except Exception:  # noqa: BLE001
                gid = 0
        if gid:
            self._honor_game_id = gid
        return gid

    @staticmethod
    def _honor_transient(text: str) -> bool:
        low = str(text or "").lower()
        return any(
            k in low
            for k in (
                "未就绪", "未取到", "failed_to_contact", "timeout", "timed out",
                "connection", "服务", "404", "500", "502", "503",
            )
        )

    def honor_teammates(self, max_votes: int = 0, strategy: str = "teammate",
                        wait: float = 0.0) -> tuple[int, str]:
        """给队友点赞；返回 (成功人数, 给用户看的说明)。

        国服 ballot 用 eligibleAllies，且 honor-player 必须带 gameId；
        结算刚出现时 ballot 可能还是空壳（gameId=0、没有 eligibleAllies），
        所以这里允许短等待，并对“客户端点赞服务未就绪”做一次重试。
        手动按钮和自动点赞可能并发，用锁串行，避免同一玩家重复 POST。
        """
        lock = getattr(self, "_honor_lock", None)
        if lock is None:
            return GameSession._honor_teammates_impl(self, max_votes, strategy, wait)
        with lock:
            return GameSession._honor_teammates_impl(self, max_votes, strategy, wait)

    def begin_manual_honor(self) -> None:
        """用户点了“点赞队友”：取消自动返回房间，并让自动点赞流程退出。"""
        self._manual_honor = True
        self._auto_play_again_cancelled = True
        self._honor_try_at = 0.0

    def cancel_auto_play_again(self) -> None:
        self._auto_play_again_cancelled = True

    def _honor_teammates_impl(self, max_votes: int = 0, strategy: str = "teammate",
                              wait: float = 0.0) -> tuple[int, str]:
        if not self.client:
            return 0, "未连接客户端"

        deadline = time.monotonic() + max(0.0, float(wait))
        ballot: Dict[str, Any] = {}
        players: List[Dict[str, Any]] = []
        votes = 0
        game_id = 0
        already: set = set()
        while True:
            ballot = self.client.honor_ballot() or {}
            raw_players = lcu.honor_allies(ballot)
            votes = lcu.honor_votes(ballot)
            already = lcu.honor_honored_ids(ballot)
            players = [p for p in raw_players if str(p.get("summonerId")) not in already]
            game_id = int(ballot.get("gameId") or 0) or self._resolve_game_id()
            if not players and already:
                # 自动点赞/玩家已经点过：直接返回，不要空等 2.5 秒让按钮像卡死
                self._honored = True
                return 0, "本局已经点过赞了"
            # 结算刚打开时 gameId 经常还是 0；不要再因此空等/直接放弃。
            # 有候选且票数>0 就先提交，honor-player 内部会在 gameId=0 时省略该字段，
            # 由客户端按当前 ballot 兜底。
            if players and votes > 0:
                if game_id or time.monotonic() >= deadline:
                    break
            if time.monotonic() >= deadline:
                if not raw_players:
                    return 0, "当前没有可点赞的队友（结算服务尚未就绪）"
                if votes <= 0:
                    if already:
                        self._honored = True
                        return 0, "本局已经点过赞了"
                    return 0, "本局没有可用点赞次数"
                if not players:
                    self._honored = True
                    return 0, "本局已经点过赞了"
                break
            time.sleep(0.18)

        if strategy == "mvp":
            players.sort(key=lambda p: int((p.get("scores") or {}).get("mvp", 0) or 0), reverse=True)
        limit = votes if not max_votes else min(votes, max(1, int(max_votes)))
        limit = min(limit, len(players))
        category = str(ballot.get("honorCategory") or "HEART")
        done = 0
        errors: List[str] = []
        tried: List[int] = []
        for p in players:
            if done >= limit:
                break
            sid = int(p.get("summonerId") or 0)
            if not sid:
                continue
            tried.append(sid)
            name = p.get("summonerName") or p.get("displayName") or str(sid)
            for attempt in range(3):
                ok, data = self.client.honor_player(sid, category, game_id)
                if ok:
                    done += 1
                    self.log.emit("ok", f"已点赞：{name}")
                    break
                err = lcu.honor_error_text(data)
                # 客户端/用户已经点过：目的已达成，不能算失败。
                if "已经点过赞" in err or "已点过" in err:
                    done += 1
                    break
                # 客户端刚进结算时 honor 服务常返回 failed_to_contact_honor_server；
                # 同一名队友稍等再点一次，比直接判定失败可靠。
                if attempt < 2 and self._honor_transient(err):
                    time.sleep(0.2)
                    continue
                # 国服/国际服对 gameId 的校验不一致：带 gameId 被拒时，去掉该字段
                # 再按当前 ballot 试一次。部分客户端版本并不需要 gameId。
                if attempt == 0 and game_id and "gameid" in err.lower():
                    ok, data = self.client.honor_player(sid, category, 0)
                    if ok:
                        done += 1
                        self.log.emit("ok", f"已点赞：{name}")
                        break
                errors.append(err)
                self.log.emit("warn", f"点赞失败（summonerId={sid}, gameId={game_id}）：{err}")
                break

        # 有些国服响应是 200 + 错误字符串，但票其实已经记上；用 ballot 兜底核对。
        # 反过来说：HTTP 200 也不代表客户端真的记上了，所以每次点完都核对一次，
        # 确认不了就如实提示“等待客户端确认”，不再直接显示“已点赞”骗用户。
        confirmed: set = set()
        if tried:
            wanted = {str(x) for x in tried}
            try:
                for _ in range(2):
                    after = self.client.honor_ballot() or {}
                    confirmed = lcu.honor_honored_ids(after) & wanted
                    if confirmed:
                        break
                    time.sleep(0.16)
            except Exception:  # noqa: BLE001
                pass
            if confirmed:
                if done == 0:
                    done = len(confirmed)
                self.log.emit("ok", f"点赞已由客户端确认：{len(confirmed)} 位")

        if done:
            self._honored = True
            extra = f"；{len(errors)} 位失败：{errors[-1]}" if errors else ""
            if tried and not confirmed:
                extra += "；提交成功，客户端确认有延迟"
            return done, f"已点赞 {done} 位队友{extra}"
        return 0, f"点赞失败：{errors[-1] if errors else '客户端未返回原因'}"

    def _maybe_honor(self) -> None:
        a = self.s.automation
        if (not self.client or not a.enabled or not a.auto_honor or self._honored
                or self._honor_gave_up or getattr(self, "_manual_honor", False)):
            return
        now = time.monotonic()
        if now < self._honor_ready_at or now < self._honor_try_at:
            return
        done, msg = self.honor_teammates(
            max_votes=1,
            strategy="mvp" if a.honor_strategy == "mvp" else "teammate",
            wait=0.0,
        )
        if done:
            self.toast.emit(msg)
            if a.auto_play_again and not getattr(self, "_auto_play_again_cancelled", False):
                # 先让客户端把点赞落盘并让玩家看清“已点赞”，再返回房间；
                # 手动点“点赞队友”后本定时器会被 _auto_play_again_cancelled 取消。
                # 注意 _maybe_honor 现在运行在 LCU 后台线程，不能在那里用 QTimer.singleShot
                # （Qt 定时器只属于主线程事件循环）；用普通 Timer 线程即可。
                t = threading.Timer(1.5, self._play_again)
                t.daemon = True
                t.start()
            return
        if self._honored:
            return
        # 结算服务/ballot 尚未就绪：退避重试，最多约 25~35 秒；手动按钮不受影响。
        # “当前没有可点赞的队友”同样是结算数据未加载完的常见形态，必须继续等，
        # 不能按 4 次失败直接跳过整个点赞环节。
        self._honor_attempts += 1
        ready_issue = any(
            k in msg
            for k in (
                "未进入结算", "未取到本局", "没有可用点赞次数", "没有可点赞",
                "未就绪", "点赞服务", "连接", "gameId",
            )
        )
        if self._honor_attempts >= (22 if ready_issue else 5):
            self._honor_gave_up = True
            self.log.emit("warn", f"自动点赞已停止重试：{msg}")
            return
        self._honor_try_at = now + min(3.0, 0.7 + 0.35 * self._honor_attempts)

    def _play_again(self) -> None:
        if not self.client or self._played_again:
            return
        if getattr(self, "_auto_play_again_cancelled", False):
            # 用户已经手动点过“点赞队友”，不要再自动切回房间
            return
        # 延迟期间用户可能已经手动返回房间/开始下一局，避免误触。
        if self.st.phase not in ("EndOfGame", "PreEndOfGame", "WaitingForStats"):
            return
        ok, _ = self.client.play_again()
        if ok:
            self._played_again = True
            self.log.emit("ok", "已请求返回房间")
            self.toast.emit("已返回房间")


    @staticmethod
    def _sleep(ms: int) -> None:
        if ms > 0:
            time.sleep(min(ms, 2000) / 1000.0)

    # ------------------------------------------------------------ 屏幕
    def _screen_regions(self, phase: str) -> List[str]:
        """当前阶段需要 OCR 的区域。

        商店和“海克斯是否开启”必须解耦：关闭海克斯浮层时商店仍应工作；
        pending_pick 只表示卡片刚被点掉，此时商店已经可见，不能挡住商店 OCR。
        """
        o = self.s.overlay
        regions: List[str] = []
        if phase == "ChampSelect" and o.champ_select:
            # 三张大卡分槽识别：宽区域会把底部备战席名字一起读进来，
            # 导致推荐出现卡面上根本没有的英雄（如“李青”）。
            regions.append("champ_offer_0")
            regions.append("champ_offer_1")
            regions.append("champ_offer_2")
        if phase in ("InProgress", "Reconnect"):
            # 海克斯浮层开启时始终扫描卡名带：商店开着也要扫，否则卡出现时
            # 会整轮漏识别。_poll_screen 对“商店开着”的情况做低频探测，
            # _on_ocr 只接受三张卡名逐字命中的强结果，避免装备名误判。
            if o.augments:
                regions.append("augments")
            # 海克斯三张卡还在时不扫商店，避免卡面文字误判；卡片消失后（含 pending）立即恢复。
            if o.shop and not self.st.candidates and phase == "InProgress":
                regions.append("shop")
        return regions

    def _ocr_target_rect(self, phase: str) -> Optional[Tuple[int, int, int, int]]:
        """OCR 只允许在游戏/选人客户端窗口内进行。

        以前选人阶段直接拿整个显示器做归一化基准，游戏一旦是窗口化，
        区域就会落到桌面上，把网页/聊天/其他程序的文字也 OCR 进来，
        于是偶尔会“推荐”出这局根本没出现过的海克斯。
        找不到对应窗口时宁可不识别，也不回退到全屏。
        """
        if phase in ("InProgress", "GameStart", "Reconnect"):
            win = gamewin.find_game_window()
            if win:
                _, rect = win
                return rect.as_tuple()
            return None
        if phase == "ChampSelect":
            # 回退 1.1.3 的严格类名/前台校验：部分客户端窗口类名不同，
            # 或浮层自身/主窗在前台时会找不到目标，导致所有浮层不显示。
            win = gamewin.find_client_window() or gamewin.find_game_window()
            if win:
                _, rect = win
                return rect.as_tuple()
            return None
        return None

    def _poll_screen(self, cap: Optional[ScreenCapture] = None) -> None:
        """屏幕捕获 + 预处理 + 入 OCR 队列；由后台 _ScreenPoller 调用（绝不在 UI 线程跑）。"""
        cap = cap or self.capture
        if not self._screen_enabled or not cap.available or not self.ocr.ready:
            return
        phase = self.st.phase
        regions = self._screen_regions(phase)
        if not regions:
            return
        target = self._ocr_target_rect(phase)
        if not target:
            # 没有确认是游戏/选人窗口，绝不扫描桌面其他区域。
            return
        if phase in ("InProgress", "GameStart", "Reconnect"):
            self.st.game_rect = target
            win = gamewin.find_game_window()
            if win:
                self.st.fullscreen = gamewin.is_exclusive_fullscreen(win[1])
        screen = target
        for key in regions:
            now = time.time()
            # 商店区域很大（半屏），逐帧 OCR 会明显拉低游戏帧数；
            # 商店开/关不需要 100ms 级响应，独立节流。低配机进一步降到约 1.25 次/秒。
            shop_interval = 0.70 if self._lite else 0.45
            if key == "shop" and now - self._last_ocr.get(key, 0) < shop_interval:
                continue
            # 海克斯卡名文字小，标准机保持原分辨率；低配机用 0.9 截图（实测
            # 1440p 三选一仍能 3/3 读对，OCR 从约 25ms 降到约 12ms），
            # 不足 3 张时仍会走全图增强兜底。商店页签文字也较大，但为保证
            # “所有物品/配装方案”可读，最低只降到 0.8（低配档的 0.7 不用于商店）。
            # 选人阶段不在游戏内，保持原分辨率，避免给选人识别引入新风险。
            if key == "augments":
                frame_scale = 0.9 if self._lite else 1.0
            elif key == "shop":
                frame_scale = max(0.80, cap.scale)
            else:
                frame_scale = 1.0
            frame = cap.grab_region(self._regions[key], screen, scale=frame_scale)
            if frame is None:
                continue
            gate = self._gates.get(key)
            if gate is None:
                gate = FrameGate(threshold=self.s.perf()["diff_threshold"])
                self._gates[key] = gate
            # 画面静止也要定期重识别：否则识别失败后会一直不重试（表现为「切屏才弹出」）。
            # 海克斯卡是短窗口操作，0.4 秒足够让漏读/动画中的错字快速自愈；
            # 低配机放到 0.55 秒，少跑一些无意义的重复 OCR。
            retry_after = (0.55 if self._lite else 0.40) if key == "augments" else 1.0
            if key == "augments" and self.st.shop_open and not self.st.candidates:
                # 商店开着时商店区域每帧都在变，不能靠画面差分触发；
                # 低频探测卡名带即可。低配机 1.2 秒一次，标准机 0.8 秒一次。
                retry_after = 1.20 if self._lite else 0.80
                if now - self._last_ocr.get(key, 0) <= retry_after:
                    continue
            else:
                force = now - self._last_ocr.get(key, 0) > retry_after
                if not (gate.changed(frame) or force):
                    continue
            self._last_ocr[key] = now
            if key == "augments":
                # 原图先交给 OCR；只有不足 3 张时 _on_ocr 才会用增强图重试。
                self._augment_raw_frame = frame
                self._augment_raw_ts = now
            elif key.startswith("champ_offer"):
                # 选人卡名用二值化+2x。不同卡面/稀有度的最佳阈值不同（实测
                # 铁铠冥魂 170、无畏战车 180、幻翎 160），按槽位记住上次成功的阈值，
                # 后续帧直接用它，避免每帧都跑整条阈值链。
                self._champ_frames[key] = frame
                frame = prepare_champ_frame(frame, self._champ_threshold.get(key, 160.0))
            self.ocr_worker.put(frame, key)

    def _reset_offer_state(self) -> None:
        self._offer_slots = {}
        self._offer_empty = {}
        self._offer_slot_ts = {}
        self._offer_slot_pending = {}
        self._offer_slot_hits = {}
        self._offer_pending = []
        self._offer_stable_hits = 0

    def _apply_offer_slot(self, slot: str, found: List[int]) -> None:
        """单个大卡槽位带滞回：单帧漏读/换字不能立刻把卡从推荐里删掉。

        旧逻辑一帧没读到就 `_offer_slots[slot]=[]`，三张卡会在 3/2 之间反复跳。
        现在：
        - 同一张卡持续出现时刷新时间；
        - 新卡名要连续两帧一致才替换；
        - 空读保留最后一张 1.5 秒，超过才清空。
        """
        now = time.time()
        if found:
            cid = int(found[0])
            cur = list(self._offer_slots.get(slot) or [])
            if cur == [cid]:
                self._offer_slot_ts[slot] = now
                self._offer_slot_pending[slot] = ()
                self._offer_slot_hits[slot] = 0
                return
            pending = self._offer_slot_pending.get(slot) or ()
            if pending == (cid,):
                hits = int(self._offer_slot_hits.get(slot, 0)) + 1
            else:
                self._offer_slot_pending[slot] = (cid,)
                hits = 1
            self._offer_slot_hits[slot] = hits
            # 首次出现立即采用；换卡名要连续两帧，避免单帧错字让推荐闪动。
            if not cur or hits >= 2:
                self._offer_slots[slot] = [cid]
                self._offer_slot_ts[slot] = now
                self._offer_slot_pending[slot] = ()
                self._offer_slot_hits[slot] = 0
            else:
                self._offer_slot_ts[slot] = now
        else:
            ts = float(self._offer_slot_ts.get(slot, 0.0) or 0.0)
            if ts and now - ts > 1.5:
                self._offer_slots[slot] = []
                self._offer_slot_ts[slot] = 0.0
                self._offer_slot_pending[slot] = ()
                self._offer_slot_hits[slot] = 0

    def _publish_offer_slots(self) -> None:
        merged: List[int] = []
        for key in ("champ_offer_0", "champ_offer_1", "champ_offer_2", "champ_offer"):
            for cid in self._offer_slots.get(key, []):
                if cid not in merged:
                    merged.append(cid)
        if merged == self.st.offer_ids:
            self._offer_pending = list(merged)
            self._offer_stable_hits = 0
            return
        # 首次出现（没有旧候选）立即发布，别让玩家干等两帧；
        # 后续变化仍要连续两帧一致，防止 OCR 抖动改推荐。
        if not self.st.offer_ids:
            self.st.offer_ids = list(merged)
            self._offer_pending = list(merged)
            self._offer_stable_hits = 0
            self._emit()
            return
        # 卡面 OCR 每 100ms 可能多认/漏认一个英雄；旧逻辑一变化就重排整个推荐框，
        # 视觉上就是“英雄推荐一直闪”。同一组结果连续两帧才采纳，先稳住列表。
        if merged == self._offer_pending:
            self._offer_stable_hits += 1
        else:
            self._offer_pending = list(merged)
            self._offer_stable_hits = 1
        if self._offer_stable_hits >= 2:
            self.st.offer_ids = merged
            self._offer_pending = list(merged)
            self._offer_stable_hits = 0
            self._emit()

    def _augment_read(self, res: OcrResult) -> Tuple[List[int], Dict[int, Tuple[float, float]], bool]:
        """从 OCR 行里挑出「卡面标题」，返回 (ids, 屏幕坐标, 是否高置信)。

        关键不是把每个字都往 234 个名字上硬套，而是先确定标题行：
        - 标题行是同一排、横向分布 2~4 个短文本；
        - 标题行比描述行短得多（整行包围盒宽度差 3~5 倍），用宽度直接排除描述；
        - 同一排的列距必须像三张卡（0.1~0.3 屏宽），防止散落的短词凑成一行；
        - 只接受高相似度 + 高 OCR 置信度的短行，短名字必须完全一致。

        这个函数只读不写实例状态：原图结果不够 3 张时还会用增强图再识别一次，
        最后只采纳其中更好的一份，避免两次解析互相覆盖坐标。
        """
        if not res.lines:
            return [], {}, False

        reg = self._regions.get("augments") or DEFAULT_REGIONS["augments"]
        matches: List[Dict[str, Any]] = []
        for line in res.lines:
            raw = compact(line.text)
            if not (2 <= len(raw) <= 12):
                continue
            # 卡名下方常带稀有度标签（棱彩/黄金/白银），WinRT 偶尔会把两行并成
            # 一行，例如「死之舞黄金」。直接拿整串匹配会让长度比掉到 0.72 以下，
            # 整张卡就被判成“未识别”。这里同时尝试带/不带稀有度后缀的形式，
            # 只有能匹配到真实海克斯名的形式才会被采纳。
            forms = [raw]
            for word in ("棱彩", "黄金", "白银"):
                if raw.endswith(word) and len(raw) - len(word) >= 2:
                    forms.append(raw[: -len(word)])
                if raw.startswith(word) and len(raw) - len(word) >= 2:
                    forms.append(raw[len(word):])
            if not any(2 <= len(f) <= 12 for f in forms):
                continue
            # 标题行的整行包围盒只占区域宽度的 0.5%~20%；描述行通常 >25%。
            # 旧下限 1.2% 在 2K/4K 下会把「豪猪」这种两字名直接滤掉（4K 只有 1%）。
            rel_w = (line.w / res.img_w) if res.img_w else 0.0
            if rel_w and not (0.005 <= rel_w <= 0.20):
                continue
            best_name = ""
            best_score = 0.0
            best_ratio = 0.0
            for form in forms:
                # 4 字以上的名字允许 OCR 错 1 个字（候选只看最上面标题行，误报风险可控）；
                # 2~3 字的名字错一个字就可能撞上另一个海克斯，必须全等。
                min_score = 0.74 if len(form) >= 4 else 0.82
                exact = getattr(self, "_compact_name", {}).get(form)
                if exact:
                    candidate, score = exact, 1.0
                else:
                    candidate, score = OcrEngine.best_match(
                        form, self._augment_names, threshold=min_score
                    )
                if not candidate:
                    continue
                canonical = compact(candidate)
                if not canonical:
                    continue
                # 2~3 字名的常规 OCR 必须全等；但如果命中的是显式别名
                # （如「豪诸」→ 豪猪），也允许通过，不能一刀切拒绝。
                exact_alias = bool(exact and canonical == compact(exact))
                if len(form) <= 3 and form != canonical and not exact_alias:
                    continue
                ratio = min(len(form), len(canonical)) / max(len(form), len(canonical))
                # 标题和名字长度应接近；长描述里包含一个名字时（ratio 很小）直接丢掉。
                # 两字名在 4K 下字号小、WinRT 置信度可能只有 0.3~0.4；
                # 已经精确命中时放宽置信度门槛。
                min_quality = 0.30 if (exact_alias or (len(form) <= 3 and form == canonical)) else 0.50
                if ratio < 0.72 or score < min_score or score * line.conf < min_quality:
                    continue
                if score > best_score or (score == best_score and ratio > best_ratio):
                    best_name, best_score, best_ratio = candidate, score, ratio
            if not best_name:
                continue
            name, score = best_name, best_score
            aid = self._name_to_id.get(name)
            if aid is None:
                continue
            if res.img_w > 0 and res.img_h > 0:
                nx = reg.x + (line.cx / res.img_w) * reg.w
                ny = reg.y + (line.cy / res.img_h) * reg.h
            else:
                nx = line.cx
                ny = line.cy
            matches.append(
                {
                    "aid": aid, "nx": nx, "ny": ny,
                    "score": score, "conf": line.conf,
                    "quality": score * line.conf,
                    "short": len(form) <= 3,
                    "exact": bool(exact),
                }
            )
        # 只读到一张时，旧逻辑直接丢弃，导致「豪猪」这类两字海克斯
        # 在其余两张漏读时完全不显示。精确命中的短名允许单张出候选。
        if len(matches) == 1:
            m = matches[0]
            if m.get("short") and m.get("exact") and m["quality"] >= 0.35:
                aid = int(m["aid"])
                return [aid], {aid: (m["nx"], m["ny"])}, True
            return [], {}, False
        if len(matches) < 2:
            return [], {}, False

        # 按 y 聚成“行”。OCR 行序不可靠，先排序再聚类。
        # 行内 y 抖动只有几个像素；0.045 屏高（1440p 约 65px）足够容错，
        # 又不会把标题和下一行描述并成同一排。
        matches.sort(key=lambda m: (m["ny"], m["nx"]))
        rows: List[Dict[str, Any]] = []
        for m in matches:
            if not rows or abs(m["ny"] - rows[-1]["ny"]) > 0.045:
                rows.append({"ny": m["ny"], "items": [m]})
            else:
                rows[-1]["items"].append(m)

        valid: List[Dict[str, Any]] = []
        for row in rows:
            # 同一个 x 附近只留一个，避免标题/图标被 OCR 拆成两行时重复计数。
            items = sorted(row["items"], key=lambda m: (-m["quality"], m["nx"]))
            picked: List[Dict[str, Any]] = []
            for m in items:
                if all(abs(m["nx"] - q["nx"]) > 0.080 for q in picked):
                    picked.append(m)
            picked.sort(key=lambda m: m["nx"])
            if len(picked) < 2:
                continue
            span = picked[-1]["nx"] - picked[0]["nx"]
            if span < 0.15 or span > 0.62:
                continue
            if len(picked) >= 3:
                gaps = [picked[i + 1]["nx"] - picked[i]["nx"] for i in range(len(picked) - 1)]
                # 三/四张卡是等距排布；散落的描述短词很难同时满足列距和总跨度。
                if min(gaps) < 0.095 or max(gaps) > 0.32:
                    continue
            valid.append(
                {
                    "ny": row["ny"],
                    "items": picked,
                    "quality": sum(m["quality"] for m in picked) / len(picked),
                }
            )
        if not valid:
            return [], {}, False

        # 取最靠上的一行有效标题：卡面标题永远在描述上方。若按“数量多”排序，
        # 描述里恰好被误认出的几个短词可能凑出更多行，反而把真标题挤掉。
        valid.sort(key=lambda r: (r["ny"], -len(r["items"]), -r["quality"]))
        row = valid[0]
        out: List[int] = []
        pos: Dict[int, Tuple[float, float]] = {}
        for m in row["items"]:
            aid = int(m["aid"])
            if aid in pos:
                continue
            out.append(aid)
            pos[aid] = (float(m["nx"]), float(m["ny"]))
            if len(out) >= 4:
                break
        if len(out) < 2:
            return [], {}, False
        # 3 张以上、每个名字都几乎逐字命中时，卡面已经非常明确，可以单帧直接采用；
        # 这样从卡面出现到浮层更新只多一次 OCR，不再固定多等一帧。
        scores = [float(m["score"]) for m in row["items"][: len(out)]]
        confs = [float(m["conf"]) for m in row["items"][: len(out)]]
        confident = bool(len(out) >= 3 and scores and min(scores) >= 0.95 and min(confs) >= 0.85)
        return out, pos, confident

    @staticmethod
    def _augment_slots_ok(pos: Dict[int, Tuple[float, float]]) -> bool:
        """3 或 4 张海克斯卡是否落在国服标准列位附近。

        3 张：中心约 0.29 / 0.50 / 0.71；
        4 张：中心约 0.21 / 0.40 / 0.60 / 0.79（实测截图中 4 卡等距排布）。
        商店开着时用它判断“这一帧像不像真的海克斯选择”，像的话可以单帧发布；
        不像则必须连续两帧一致，避免商店格子被误认后立刻关掉商店浮层。
        """
        if len(pos) not in (3, 4):
            return False
        xs = sorted(x for x, _ in pos.values())
        expected = (0.29, 0.50, 0.71) if len(xs) == 3 else (0.21, 0.40, 0.60, 0.79)
        return all(abs(x - e) <= 0.075 for x, e in zip(xs, expected))

    @staticmethod
    def _augment_partial_four(pos: Dict[int, Tuple[float, float]]) -> bool:
        """识别到 3 张但列位属于 4 卡布局（缺了首/尾或中间一张）时返回 True。"""
        if len(pos) != 3:
            return False
        xs = sorted(x for x, _ in pos.values())
        expected = (0.21, 0.40, 0.60, 0.79)
        for start in (0, 1):
            if all(abs(x - expected[start + i]) <= 0.075 for i, x in enumerate(xs)):
                return True
        return False

    def _augment_candidates(self, res: OcrResult) -> List[int]:
        out, pos, confident = GameSession._augment_read(self, res)
        self._augment_positions = pos
        self._augment_confident = confident
        return out

    def _match_champ_text(self, key: str) -> int:
        """选人大卡显示的是英雄称号；按称号模糊匹配，短名字要求长度相近。

        旧实现把英雄名也放进匹配池，“烬”这种单字名会命中“灰烬驱魔人”
        里的“烬”，把洛克错认成烬；这里只对称号做模糊匹配，另加长度比过滤。
        """
        key = (key or "").strip().replace(" ", "")
        if len(key) < 2:
            return 0
        cid = self._title_map.get(key) or self._name_map.get(key)
        if cid:
            return int(cid)
        name, score = OcrEngine.best_match(key, list(self._title_map.keys()), threshold=0.58)
        if not name:
            return 0
        canonical = name.replace(" ", "")
        ratio = min(len(key), len(canonical)) / max(len(key), len(canonical))
        if ratio < 0.60:
            return 0
        return int(self._title_map.get(name) or 0)

    def _on_ocr(self, res: OcrResult) -> None:
        self.st.ocr_ms = res.elapsed_ms
        self.st.ocr_backend = res.backend
        self.st.ocr_text = res.text
        self.st.ocr_seen = time.time()
        text = compact(res.joined())
        if not text:
            if res.tag.startswith("champ_offer"):
                # 空读不能立刻清槽：交给 _apply_offer_slot 的 1.5 秒保持
                slot = res.tag if res.tag != "champ_offer" else "champ_offer_0"
                self._apply_offer_slot(slot, [])
                self._publish_offer_slots()
            elif res.tag == "augments":
                self._note_empty_augment()
            elif res.tag == "shop" and self.st.shop_open:
                # 商店面板关闭后区域里基本没有文字；连续空读 1.2 秒再收，
                # 防止单帧 OCR 失败把还开着的商店误关。
                if time.time() - getattr(self, "_shop_seen", 0) > 1.2:
                    self.st.shop_open = False
                    self._emit()
            return

        if res.tag.startswith("champ_offer"):
            slot = res.tag if res.tag != "champ_offer" else "champ_offer_0"
            found: List[int] = []
            for line in res.lines:
                key = line.text.strip().replace(" ", "")
                if len(key) < 2 or len(key) > 12:
                    continue
                cid = self._match_champ_text(key)
                if cid and cid not in found:
                    found.append(cid)
            if not found:
                # 主阈值漏读时依次换阈值重试；不同卡面/稀有度的最佳阈值不同。
                # 记住命中的阈值，下一帧直接用它，避免每帧跑整条链。
                raw = self._champ_frames.get(res.tag)
                if raw is not None:
                    # 只跳过本帧已用过的阈值；180 必须保留在重试链里
                    # （无畏战车等卡在 180 才清楚）。
                    tried = {float(self._champ_threshold.get(res.tag, 160.0))}
                    for thr in (170.0, 180.0, 190.0, 200.0, 140.0):
                        if thr in tried:
                            continue
                        tried.add(thr)
                        alt = self.ocr.recognize(prepare_champ_frame(raw, thr))
                        for line in alt.lines:
                            key = line.text.strip().replace(" ", "")
                            if 2 <= len(key) <= 12:
                                cid = self._match_champ_text(key)
                                if cid and cid not in found:
                                    found.append(cid)
                        if found:
                            self._champ_threshold[res.tag] = thr
                            break
            self._apply_offer_slot(slot, found)
            self._publish_offer_slots()
            return

        if res.tag == "shop":
            # 只用商店区域自己的强特征判定。以前把「装备 / 推荐 / 合成」也算商店，
            # 海克斯卡面描述里出现这些词就会误判成商店打开，装备浮层随即盖住海克斯。
            # 商店页签/搜索框的强特征。OCR 对「所有物品」偶尔会漏字，因此允许
            # “搜索 + 物品/装备/购买”和“购买 + 装备 + 金币”这两组组合。
            strong = (
                "所有物品", "全部物品", "配装方案", "可合成", "搜索物品", "搜索装备",
            )
            soft_search = (
                "搜索" in text
                and any(k in text for k in ("物品", "购买"))
            )
            soft_purchase = (
                "购买" in text and "装备" in text and ("金币" in text or "商店" in text)
            )
            # 先认商店页签：部分版本商店里也有「海克斯」筛选/页签，旧实现一看到
            # 这两个字就立刻把 shop_open 置 False，表现为“开商店不出装备浮层”。
            if any(k in text for k in strong) or soft_search or soft_purchase:
                self._shop_seen = time.time()
                if not self.st.shop_open:
                    self.st.shop_open = True
                    self._emit()
                return
            # 没有页签强特征时，才把「海克斯/强化」当成卡面文字。
            # 商店本身也可能有“海克斯”页签：给 1.1 秒宽限，避免单帧 OCR
            # 只读到页签名就把整个商店关掉（表现为装备浮层不弹/闪没）。
            if any(k in text for k in ("海克斯", "强化")):
                if self.st.shop_open and time.time() - getattr(self, "_shop_seen", 0) > 1.1:
                    self.st.shop_open = False
                    self._emit()
                return
            if self.st.shop_open and time.time() - getattr(self, "_shop_seen", 0) > 1.1:
                # 0.55 秒太短：OCR 偶尔漏掉一帧页签就会让浮层闪没；
                # 1.1 秒仍能在商店关闭后及时收起。
                self.st.shop_open = False
                self._emit()
            return

        if res.tag == "augments" and time.time() < getattr(self, "_aug_hide_until", 0):
            return
        # 海克斯候选：只认卡面最上面那排标题，不能把下面的描述文字也当成海克斯。
        # 旧逻辑把区域里每一行都拿去做 0.70 模糊匹配，描述里只要出现一个短词
        # （甚至只是字形接近）就会多出一个候选，UI 上看起来就是“推荐了不存在的海克斯”。
        found, pos, confident = self._augment_read(res)

        # 原图优先：实测 2560×1440 三选一原图 19~24ms 就能 3/3 读对，而增强图要
        # 14ms 预处理 + 约 40ms OCR。只有原图不足 3 张时才用增强图重试一次，
        # 既保留 1.0.105 在难背景上的准确率，又不再让每帧都多付约 34ms。
        shop_bypass = bool(self.st.shop_open and not self.st.candidates)
        raw_frame = getattr(self, "_augment_raw_frame", None)
        raw_age = time.time() - getattr(self, "_augment_raw_ts", 0.0)
        if (
            len(found) < 3 or (len(found) == 3 and GameSession._augment_partial_four(pos))
        ) and raw_frame is not None and res.img_w and not shop_bypass and raw_age <= 0.35:
            # 4 张卡布局时若首帧漏了第 4 张（只剩标准 4 卡列位中的 3 个），也用增强图兜底重试
            res2 = self.ocr.recognize(prepare_augment_frame(raw_frame))
            res2.tag = res.tag
            found2, pos2, confident2 = self._augment_read(res2)
            if len(found2) > len(found) or (
                len(found2) == len(found) and found2 and (confident2 or not confident)
            ):
                found, pos, confident = found2, pos2, confident2
                self.st.ocr_ms = res.total_ms + res2.elapsed_ms
                self.st.ocr_text = res2.text
                res = res2
            else:
                self.st.ocr_ms = res.total_ms
        else:
            self.st.ocr_ms = res.total_ms
        self._augment_positions = pos
        self._augment_confident = confident

        # 商店开着时，商店大图可能盖住卡面。旧逻辑直接不扫海克斯，卡出现也永远识别不到
        # （整轮漏卡）。现在允许扫，但只认“3~4 张卡名都逐字命中”的强结果：
        # 装备名/描述文字凑不出多列等距、每列都精确匹配的高置信行。
        if shop_bypass and not (confident and len(found) >= 3):
            return

        if len(found) >= 2 or (len(found) == 1 and confident):
            before = tuple(self.st.candidates)
            self._candidate_pos = dict(pos)
            self._last_candidate_seen = time.time()
            self._empty_hits = 0
            self._empty_since = 0.0
            # 商店开着时不用单帧直接采用：必须连续两帧同一组三张卡名，
            # 避免商店格子/装备名被误认后立刻把商店判成关闭、装备浮层不弹。
            # 例外：三张卡正好落在标准列位（0.29/0.50/0.71），这类布局可信度足够高。
            immediate = bool(
                confident and (
                    len(found) == 1
                    or not shop_bypass
                    or GameSession._augment_slots_ok(pos)
                )
            )
            self._update_candidates(found, immediate=immediate)
            # 只在候选集合真正变化时提示一次，避免每 0.4s 重识别都刷日志。
            if len(found) < 3 and tuple(self.st.candidates) != before:
                self.log.emit("warn", f"海克斯只识别到 {len(found)} 张，剩余卡位按未识别处理")
        elif res.tag == "augments":
            # 只读到 1 张也算“卡还在”，不能按空读处理；否则 OCR 漏两张时
            # 候选会在 1 秒内被清掉，下一帧又恢复，浮层就会闪。
            if found:
                self._last_candidate_seen = time.time()
                self._empty_hits = 0
                self._empty_since = 0.0
            else:
                self._note_empty_augment()

    def _update_candidates(self, found: List[int], immediate: bool = False) -> None:
        key = tuple(sorted(found))
        cur = tuple(sorted(self.st.candidates))
        if key != cur:
            # 防抖：普通候选连续两帧一致才采纳；如果本轮 3 张以上标题都逐字命中，
            # 单帧已经足够可靠，immediate=True 直接采用，避免固定多等一帧。
            if key == self._stable_key:
                self._stable_hits += 1
            else:
                self._stable_key = key
                self._stable_hits = 1
            if self._stable_hits < 2 and not immediate:
                return
        else:
            return
        # 轮次只由“已选数量”决定：OCR 从 2 张补到 3 张不会再加一轮
        if key != cur:
            self._candidates_since = time.time()
        self.st.candidates = list(found)
        self.st.augment_visible = True
        # 海克斯界面打开时商店不可能同时可用；立即清掉，避免 UI 抢层。
        self.st.shop_open = False
        if not self.st.pending_pick:
            self.st.stage = min(4, len(self.st.picked) + 1)
        now = time.time()
        self.st.special = ""
        self._stable_key = key
        self._stable_hits = 0
        self._empty_hits = 0
        self._empty_since = 0.0
        self.st.message = ""
        names = "、".join((self.ds.aug(a) or {}).get("name", str(a)) for a in found[:4])
        self.log.emit("info", f"识别到 {len(found)} 个海克斯候选：{names}")
        self._emit()

    # ------------------------------------------------------------ 由 UI 调用
    def pick_state(self) -> PickState:
        return PickState(
            champion_id=self.st.champion_id or None,
            stage=self.st.stage,
            picked=list(self.st.picked),
            candidates=list(self.st.candidates),
            transformed=self.st.transformed,
        )

    def _is_pool_rewriter(self, aid: int) -> bool:
        a = self.ds.aug(aid) if aid else None
        name = (a or {}).get("name") or ""
        return any(
            k in name
            for k in ("质变", "潘多拉", "潘朵拉", "命运之武器", "回归基本功", "最终形态",
                      "混沌召唤", "海克斯科技龙", "终极符文")
        )

    def card_at(self, x_frac: float, y_frac: float) -> int:
        """把点击坐标映射到候选卡；不在任何卡附近时返回 0，避免误判成“已选”。"""
        cands = list(self.st.candidates or [])
        if not cands:
            return 0
        pos = self._candidate_pos
        pts = [(aid, pos[aid]) for aid in cands if aid in pos]
        if pts:
            best_id, best_d = 0, 9.0
            for aid, (px, py) in pts:
                d = abs(px - x_frac) * 2.0 + abs(py - y_frac)
                if d < best_d:
                    best_id, best_d = aid, d
            # 卡面标题到卡面下沿还有一段距离，y 容差放宽；x 必须落在卡片附近。
            if best_id:
                px, py = pos[best_id]
                if abs(px - x_frac) <= 0.115 and abs(py - y_frac) <= 0.22:
                    return best_id
            if len(pts) >= len(cands):
                return 0
        # OCR 没给坐标时的降级：按卡面区域等分，只在卡面纵向范围内生效。
        reg = self._regions.get("augments") or DEFAULT_REGIONS["augments"]
        if reg.x - 0.02 <= x_frac <= reg.x + reg.w + 0.02 and reg.y - 0.05 <= y_frac <= reg.y + reg.h + 0.12:
            rel = (x_frac - reg.x) / max(0.01, reg.w)
            idx = max(0, min(len(cands) - 1, int(rel * len(cands))))
            return int(cands[idx])
        return 0

    def mark_picked_external(self, x_frac: Optional[float] = None, y_frac: Optional[float] = None) -> None:
        """玩家在游戏里点掉一张卡：按点击位置记录实际海克斯，而不是一律记 0。"""
        if not self.st.candidates:
            return
        picked_id = 0
        if x_frac is not None and y_frac is not None:
            picked_id = self.card_at(float(x_frac), float(y_frac))
            if not picked_id:
                # 点在卡面外：不要因为一次随手左键就收起推荐/推进轮次。
                return
        self.st.augment_visible = False
        self.st.shop_open = False
        self.st.pending_pick = list(self.st.candidates)
        self._pending_until = time.time() + 0.9
        self.st.candidates = []
        self.st.picked.append(int(picked_id))
        if picked_id and self._is_pool_rewriter(picked_id):
            self.st.transformed = True
        self._candidate_pos = {}
        self._last_pick_ts = time.time()
        self._aug_hide_until = self._last_pick_ts + 0.9
        self.st.stage = min(4, len(self.st.picked) + 1)
        self._emit(force=True)

    def swap_bench(self, index: int) -> None:
        """Alt+1..5 快速换英雄：只对备战席已有英雄发一次 bench/swap（仅选人阶段）。"""
        if getattr(self.st, "phase", "") != "ChampSelect":
            return
        ids = [c for c in (self.st.bench or []) if c]
        if not ids or not (0 <= index < len(ids)):
            return
        if self.client is None:
            return
        ok, _ = self.client.bench_swap(ids[index])
        from ..ui.widgets import toast

        ch = self.ds.champ(ids[index]) or {}
        toast(f"已换上 {ch.get('name', ids[index])}" if ok else "换人失败（可能不在备战席）")

    def record_pick(self, augment_id: int) -> None:
        if augment_id and augment_id not in self.st.picked:
            self.st.picked.append(augment_id)
            self.st.candidates = []
            self._last_pick_ts = time.time()
            self._aug_hide_until = self._last_pick_ts + 0.9
            a = self.ds.aug(augment_id)
            self.log.emit("ok", f"记录已选：{a['name'] if a else augment_id}")
            if a and any(k in a["name"] for k in ("质变", "潘多拉", "潘朵拉")):
                self.st.transformed = True
        self.st.pending_pick = []
        self._pending_until = 0.0
        self.st.candidates = []
        self.st.augment_visible = False
        self._candidate_pos = {}
        self.st.stage = min(4, max(self.st.stage, len(self.st.picked) + 1))
        self._emit()

    def _note_empty_augment(self) -> None:
        """只记录空读，不在这里收起浮层。

        浮层隐藏只允许由三种事件触发：
        1. 玩家点击卡面（全局点击检测，立即）；
        2. 离开 InProgress；
        3. 连续 1.5 秒没有任何候选回包（_tick 兜底）。
        OCR 的单帧/两帧漏读不再能造成 hide/show 闪烁。
        """
        if not self.st.candidates or self.st.pending_pick:
            self._empty_hits = 0
            self._empty_since = 0.0
            return
        if not self._empty_since:
            self._empty_since = time.time()
        self._empty_hits += 1

    def dismiss_pending(self) -> None:
        self.st.pending_pick = []
        self._pending_until = 0.0
        self._emit()

    def set_screen_enabled(self, on: bool) -> None:
        self._screen_enabled = on
        self.log.emit("info", f"屏幕识别{'开启' if on else '关闭'}")

    def region(self, key: str) -> Region:
        return self._regions.get(key, DEFAULT_REGIONS[key])

    def set_region(self, key: str, region: Region) -> None:
        self._regions[key] = region
        self.s.regions[key] = region.as_dict()

    # ------------------------------------------------------------ 内部
    def _screen_interval(self) -> float:
        """当前阶段/档位下两次屏幕轮询的间隔（秒）。由后台 _ScreenPoller 调用。"""
        perf = self.s.perf()
        interval = perf["ocr_interval_ms"] / 1000.0
        phase = getattr(self.st, "phase", "")
        tier = perf.get("tier")
        very_lite = bool(getattr(self, "_very_lite", False))
        if phase in ("InProgress", "Reconnect") and tier in ("balanced", "high"):
            # 低配/≤8线程不再按 70~100ms 抢帧：海克斯卡只出现几秒，但 CPU 先被
            # 主线程截图+OCR 占满时反而“卡到点不动”，体验更差。适当放到 0.12~0.20s。
            if very_lite:
                want = (0.20 if self.st.candidates else 0.17) if tier == "balanced" else (0.16 if self.st.candidates else 0.12)
                interval = max(interval, want)
            else:
                interval = min(interval, 0.16 if self._lite and self.st.candidates else
                               (0.10 if self._lite else (0.12 if self.st.candidates else 0.07)))
        if phase == "ChampSelect" and self.s.overlay.champ_select:
            if tier == "low":
                interval = min(interval, 0.15)
            elif tier in ("balanced", "high"):
                if very_lite:
                    interval = max(interval, 0.16 if tier == "balanced" else 0.12)
                elif self._lite:
                    interval = min(interval, 0.10)
                else:
                    interval = min(interval, 0.07)
        return interval

    def _tick(self) -> None:
        """UI 主线程轻量节拍：只做过期状态清理，不再同步抓屏或请求 LCU。"""
        now = time.time()
        # pending_pick 只是“刚点掉卡片”的短暂标记；旧版本没有过期时间，
        # 点卡后它会一直留着，导致后续海克斯轮次不推进、商店 OCR 也被跳过。
        if self.st.pending_pick and self._pending_until and now >= self._pending_until:
            self.st.pending_pick = []
            self._pending_until = 0.0
            self._emit()
        # 不再根据单帧/短时空读隐藏海克斯浮层；只有连续 1.5 秒没有任何候选回包
        # 才确认本轮已经选完。玩家点卡时 mark_picked_external 会更早收起。
        # 1.0.105 的 0.9 秒在 OCR 排队/动画期间太激进，会把“暂时没读出来”误判成已选完。
        if self.st.candidates and time.time() - getattr(self, "_last_candidate_seen", now) > 1.5:
            self.st.pending_pick = []
            self._pending_until = 0.0
            self.st.candidates = []
            self.st.augment_visible = False
            self.st.picked.append(0)
            self.st.stage = min(4, len(self.st.picked) + 1)
            self._candidate_pos = {}
            self._empty_hits = 0
            self._empty_since = 0.0
            self.log.emit("warn", "1.5 秒没有新的海克斯候选，按本轮已选完处理")
            self._emit(force=True)
        # 海克斯识别自愈：长时间没有候选时，重置该区域的门控/节流，
        # 强制下一帧重新截图 OCR。避免一次异常后“海克斯推荐再也不出现”。
        if (
            getattr(self.st, "phase", "") in ("InProgress", "Reconnect")
            and self.s.overlay.augments
            and not self.st.candidates
            and now - getattr(self, "_last_augment_rearm", 0.0) > 3.0
        ):
            self._last_augment_rearm = now
            self._last_ocr.pop("augments", None)
            self._gates.pop("augments", None)

    def _emit(self, force: bool = False) -> None:
        d = self.st.dict()
        # ocr_ms/text 每帧都在变：不参与去重，否则每个 OCR tick 都会重刷全部浮层
        sig = {k: v for k, v in d.items() if k not in ("ocr_ms", "ocr_text", "ocr_seen")}
        if not force and sig == getattr(self, "_last_sig", None):
            return
        self._last_sig = sig
        self._last_emit = d
        self.state_changed.emit(d)


class _LcuPoller(threading.Thread):
    """独立线程轮询 LCU（0.5 秒一次）：网络请求/客户端发现/历史导入都不占 UI 线程。"""

    def __init__(self, session: GameSession) -> None:
        super().__init__(name="lcu-poller", daemon=True)
        self.session = session
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        se = self.session
        while not self._stop.is_set():
            try:
                now = time.time()
                if now - se._last_lcu >= 0.5:
                    se._last_lcu = now
                    se._poll_lcu()
            except Exception as exc:  # noqa: BLE001
                se.st.last_error = str(exc)
            self._stop.wait(0.02)


class _ScreenPoller(threading.Thread):
    """独立线程做屏幕捕获/缩放/差分门控/选人图预处理；OCR 仍交给 OcrWorker。

    mss 的 GDI/DXGI 抓屏与 numpy 缩放如果在主线程同步执行，低配 CPU 或高分辨率下
    一次抓 3~5 个区域就能把 UI 卡住几百毫秒，表现为“点不动软件”。放到这里后，
    UI 线程只消费 OCR/LCU 发来的状态信号。
    """

    def __init__(self, session: GameSession) -> None:
        super().__init__(name="screen-poller", daemon=True)
        self.session = session
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        se = self.session
        cap = ScreenCapture(scale=se.s.perf()["capture_scale"])
        while not self._stop.is_set():
            try:
                if se._screen_enabled and se.ocr.ready:
                    now = time.time()
                    interval = se._screen_interval()
                    if now - se._last_screen >= interval:
                        se._last_screen = now
                        cap.scale = se.s.perf()["capture_scale"]
                        se._poll_screen(cap)
            except Exception as exc:  # noqa: BLE001
                se.st.last_error = str(exc)
            self._stop.wait(0.01)
