"""浮层显示策略：任何改动都必须先过这里，保证商店只在商店界面出现。

之前商店/海克斯互相覆盖的根因是显示条件散落在 HudManager 里，且
``pending_pick``（刚选完海克斯、候选已清空）没有被算作“海克斯界面”。
这里用纯函数把规则集中起来，UI 只负责执行，方便回归测试。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class OverlayPlan:
    champ: bool = False
    augments: bool = False
    shop: bool = False
    post: bool = False
    game: bool = False          # 局内左侧综合侧栏（键位/召唤师技能/套路）


def plan_overlays(
    st: Mapping[str, Any],
    overlay: Any,
    *,
    shop_ready: bool = False,
    champ_grace: bool = False,
) -> OverlayPlan:
    """计算当前应该显示哪些浮层。

    硬规则：
    - 商店只在 InProgress + 商店 UI 稳定打开时显示；
    - 有海克斯候选、待确认选择时绝不显示商店；
    - 选人 / 结算阶段绝不显示商店；
    - 海克斯优先级高于商店，二者永远不会同时为真。
    """
    phase = str(st.get("phase") or "")
    connected = bool(st.get("connected"))
    candidates = bool(st.get("candidates"))

    post = bool(
        getattr(overlay, "post_game", False)
        and phase in ("EndOfGame", "PreEndOfGame", "WaitingForStats")
    )
    champ = bool(
        getattr(overlay, "champ_select", False)
        and connected
        and (phase == "ChampSelect" or (champ_grace and phase in ("", "None")))
    )
    # 对局中 LCU 偶发一次 phase 空包时，不要立刻把海克斯浮层藏掉再显示；
    # 只要候选还在，就按对局中处理，候选 TTL 会负责真正收起。
    in_game = phase in ("InProgress", "Reconnect") or (phase in ("", "None") and candidates)
    augments = bool(
        getattr(overlay, "augments", False)
        and connected
        and in_game
        and candidates
    )

    shop = bool(
        getattr(overlay, "shop", False)
        and connected
        and phase == "InProgress"
        and bool(st.get("shop_open"))
        and shop_ready
        and not augments
        and not candidates
        and not champ
        and not post
    )

    # 互斥兜底：除商店外的任何界面，都不允许商店浮层残留。
    # 不再用 augment_visible 当商店阻断：它只是“候选卡出现”的派生状态，
    # 而候选本身已经由 candidates 挡住商店；旧写法会让一个滞留的 True
    # 把商店永久压住（1.1.0 开启真实置位后暴露）。
    if augments or champ or post:
        shop = False
    # 局内侧栏在对局内显示；选人阶段显示在选人浮层的右侧（不重叠），
    # 这样选人时也能看到键位/召唤师技能/套路。phase 偶发空包但已有英雄时
    # 继续显示，避免侧栏闪一下消失。
    game_phase = phase in ("InProgress", "Reconnect") or champ or (
        phase in ("", "None") and bool(st.get("champion_id")) and not champ
    )
    game = bool(
        getattr(overlay, "game_panel", False)
        and connected
        and game_phase
    )
    return OverlayPlan(champ=champ, augments=augments, shop=shop, post=post, game=game)
