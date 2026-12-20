"""配置与性能档位。所有可调项集中在此，热更新后立即持久化到 %APPDATA%\\HaiDouAssistant。"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, asdict, fields
from typing import Any, Dict

from . import paths


# ---------------------------------------------------------------- 性能档位
PERF_PROFILES: Dict[str, Dict[str, Any]] = {
    "low": {
        "label": "低配优先",
        "desc": "OCR 约 3.5 次/秒、截图降采样 70%、浮层 8fps、关闭动画。适合核显/老机器。",
        "ocr_interval_ms": 280,
        "capture_scale": 0.70,
        "overlay_fps": 8,
        "animations": False,
        "icon_download": False,
        "history_limit": 120,
        "diff_threshold": 3.0,
    },
    "balanced": {
        "label": "均衡（推荐）",
        "desc": "OCR 约 7 次/秒、截图 90% 缩放、浮层 15fps。识别与帧数兼顾。",
        "ocr_interval_ms": 140,
        "capture_scale": 0.90,
        "overlay_fps": 15,
        "animations": True,
        "icon_download": True,
        "history_limit": 300,
        "diff_threshold": 2.0,
    },
    "high": {
        "label": "高配",
        "desc": "OCR 约 9 次/秒、浮层 24fps、全量图标缓存。适合独显机器。",
        "ocr_interval_ms": 110,
        "capture_scale": 1.0,
        "overlay_fps": 24,
        "animations": True,
        "icon_download": True,
        "history_limit": 600,
        "diff_threshold": 1.2,
    },
    "custom": {
        "label": "自定义",
        "desc": "手动指定识别频率、截图缩放与浮层帧率。",
        "ocr_interval_ms": 260,
        "capture_scale": 0.85,
        "overlay_fps": 12,
        "animations": True,
        "icon_download": True,
        "history_limit": 300,
        "diff_threshold": 2.0,
    },
}


@dataclass
class OverlaySettings:
    champ_select: bool = True
    augments: bool = True
    shop: bool = True
    game_panel: bool = True              # 局内左侧：键位/召唤师技能 + 套路海克斯
    dock_outside: bool = True            # 窗口化时停靠游戏窗口外侧；全屏/无留白自动折叠
    post_game: bool = True
    champion_cards: bool = True          # 候选英雄卡片数据层
    click_through: bool = True           # 默认穿透，不抢鼠标
    opacity: int = 96                    # 浮层不透明度 %
    scale: int = 100                     # 缩放 %
    offset_x: int = 0
    offset_y: int = 0
    compact: bool = False                # 紧凑模式（更小、更克制）
    show_tier_badge: bool = True
    show_balance_buff: bool = True
    hide_when_unfocused: bool = False
    shop_tab: str = "core"
    hotkey_aug: str = "Alt+1"
    hotkey_shop: str = "Alt+2"
    hotkey_damage: str = "Alt+3"


@dataclass
class AutomationSettings:
    enabled: bool = True                 # 默认开启，用户可随时关闭
    auto_accept: bool = True
    auto_honor: bool = True
    honor_strategy: str = "teammate"     # teammate | mvp | none
    auto_play_again: bool = True         # 赛后自动返回房间
    accept_delay_ms: int = 300
    queue_delay_ms: int = 2500
    only_when_visible: bool = True       # 仅在前台/游戏窗口存在时动作


@dataclass
class FlashSettings:
    main_key: str = "D"                  # D 闪 / F 闪
    apply_melee: bool = True             # 近战：闪+雪球
    apply_ranged: bool = True            # 远程：闪+疾跑
    applied_once: Dict[str, bool] = field(default_factory=dict)   # 已自动改过的英雄，避免反复覆盖


@dataclass
class OcrSettings:
    backend: str = "auto"                # auto | winrt | rapidocr | off
    min_confidence: float = 0.55
    region_preset: str = "1080p"
    capture_cursor_monitor: bool = True
    save_debug_frames: bool = False
    primary_only: bool = True


@dataclass
class DataSettings:
    mode: str = "bundled"                # bundled | veyra | custom
    custom_url: str = ""                 # 自定义统计源（JSON，见 docs/data-source.md）
    aramkit_token: str = ""              # 预留：aramkit 授权接口令牌（其 /api/ 为 robots Disallow）
    auto_check_update: bool = False
    last_check: float = 0.0
    show_placeholder_badge: bool = True


@dataclass
class LcuSettings:
    auto_discover: bool = True
    install_dir: str = ""
    port: int = 0
    token: str = ""
    proxy_mode: str = "system"           # system | off | manual
    proxy_url: str = ""


@dataclass
class Settings:
    theme_mode: str = "dark"             # dark | light | system
    palette: str = "gold"
    accent: str = "amber"
    compat_mode: bool = False
    background_mode: str = "default"     # default | wall_gold | wall_blue | wall_min | custom
    background_path: str = ""
    client_launch_mode: str = "auto"      # auto | wegame | client
    automation_defaults_v2: bool = False
    appearance_defaults_v2: bool = False
    regions_schema: int = 0
    streamer_mode: bool = False
    streamer_use_champion: bool = False
    content_protection: bool = False
    dev_mode: bool = False
    perf_tier: str = "balanced"
    perf_custom: Dict[str, Any] = field(default_factory=dict)
    overlay: OverlaySettings = field(default_factory=OverlaySettings)
    automation: AutomationSettings = field(default_factory=AutomationSettings)
    flash: FlashSettings = field(default_factory=FlashSettings)
    ocr: OcrSettings = field(default_factory=OcrSettings)
    data: DataSettings = field(default_factory=DataSettings)
    lcu: LcuSettings = field(default_factory=LcuSettings)
    nav_index: int = 0
    close_action: str = "ask"            # ask | tray | exit
    first_run: bool = True
    disclaimer_accepted: bool = False
    window_geometry: str = ""
    server_region: str = "国服"
    player_name: str = ""
    player_tag: str = ""
    regions: Dict[str, Any] = field(default_factory=dict)
    client_path: str = ""

    # ---------------- 派生
    def perf(self) -> Dict[str, Any]:
        base = dict(PERF_PROFILES.get(self.perf_tier, PERF_PROFILES["balanced"]))
        if self.perf_tier == "custom":
            base.update({k: v for k, v in self.perf_custom.items() if k in base})
        if self.lcu.proxy_mode == "off":
            base["icon_download"] = False
        base["tier"] = self.perf_tier
        return base

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    # ---------------- 持久化
    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "Settings":
        if not isinstance(raw, dict):
            return cls()
        nested = {
            "overlay": OverlaySettings, "automation": AutomationSettings, "flash": FlashSettings,
            "ocr": OcrSettings, "data": DataSettings, "lcu": LcuSettings,
        }
        kwargs: Dict[str, Any] = {}
        for f in fields(cls):
            if f.name not in raw:
                continue
            val = raw[f.name]
            if f.name in nested and isinstance(val, dict):
                target = nested[f.name]
                allow = {x.name for x in fields(target)}
                kwargs[f.name] = target(**{k: v for k, v in val.items() if k in allow})
            elif f.name in nested:
                continue
            else:
                kwargs[f.name] = val
        obj = cls(**kwargs)
        # 旧版色板/强调色 key 迁移，并保证色板与明暗模式一致
        from .theme import ACCENTS, LEGACY_ACCENTS, LEGACY_PALETTES, PALETTES

        obj.palette = LEGACY_PALETTES.get(obj.palette, obj.palette)
        obj.accent = LEGACY_ACCENTS.get(obj.accent, obj.accent)
        if obj.accent not in ACCENTS:
            obj.accent = "jade"
        if not getattr(obj, "appearance_defaults_v2", False):
            obj.palette = "gold"
            obj.accent = "amber"
            obj.theme_mode = "dark"
            obj.appearance_defaults_v2 = True
        pal = PALETTES.get(obj.palette)
        if obj.theme_mode in ("dark", "light") and (pal is None or pal.mode != obj.theme_mode):
            same = [k for k, v in PALETTES.items() if v.mode == obj.theme_mode]
            obj.palette = same[0] if same else obj.palette
        # 旧版本总开关与子项不同步（开着总开关但四项全关）→ 按"总开关=全选"修正一次
        a = obj.automation
        if not getattr(obj, "automation_defaults_v2", False):
            # 1.0.62 起自动化默认开启；旧配置若全关，迁移一次
            if not a.enabled and not any((a.auto_accept, a.auto_honor, a.auto_play_again)):
                a.enabled = a.auto_accept = a.auto_honor = a.auto_play_again = True
            obj.automation_defaults_v2 = True
        if a.enabled and not any((a.auto_accept, a.auto_honor, a.auto_play_again)):
            a.auto_accept = a.auto_honor = a.auto_play_again = True
        return obj

    def save(self) -> None:
        try:
            paths.settings_path().write_text(
                json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:  # noqa: BLE001
            pass

    @classmethod
    def load(cls) -> "Settings":
        p = paths.settings_path()
        if not p.exists():
            return cls()
        try:
            return cls.from_dict(json.loads(p.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            try:
                p.replace(p.with_suffix(f".broken.{int(time.time())}.json"))
            except Exception:  # noqa: BLE001
                pass
            return cls()

    # ---------------- 通用点号读写（设置页用）
    def get(self, dotted: str, default: Any = None) -> Any:
        obj: Any = self
        for part in dotted.split("."):
            if not hasattr(obj, part):
                return default
            obj = getattr(obj, part)
        # 旧版本总开关与子项不同步（开着总开关但四项全关）→ 按"总开关=全选"修正一次
        if obj is not self:
            return obj
        a = obj.automation
        if not getattr(obj, "automation_defaults_v2", False):
            # 1.0.62 起自动化默认开启；旧配置若全关，迁移一次
            if not a.enabled and not any((a.auto_accept, a.auto_honor, a.auto_play_again)):
                a.enabled = a.auto_accept = a.auto_honor = a.auto_play_again = True
            obj.automation_defaults_v2 = True
        if a.enabled and not any((a.auto_accept, a.auto_honor, a.auto_play_again)):
            a.auto_accept = a.auto_honor = a.auto_play_again = True
        return obj

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        obj: Any = self
        for part in parts[:-1]:
            obj = getattr(obj, part)
        setattr(obj, parts[-1], value)
