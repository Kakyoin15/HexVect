"""针对敌方阵容的出装建议：重伤、护甲/魔抗、破盾。

只做本地数据推导，不接任何未授权接口：
- 敌方英雄来自 LCU 选人会话的 theirTeam（官方本地接口）；
- 装备 ID/名称来自随包分发的 items.json；
- 英雄定位来自 champions.json 的 tags/profile。
识别不到敌方阵容时返回空建议，不猜测。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

# 回复能力明显的英雄（不追求全量，覆盖常见高回复）
HEAL_IDS: Set[int] = {
    50,    # 斯维因
    223,   # 塔姆·肯奇
    16,    # 索拉卡
    8,     # 弗拉基米尔
    36,    # 蒙多医生
    19,    # 沃里克
    266,   # 亚托克斯
    517,   # 塞拉斯
    895,   # 尼菈
    37,    # 娑娜
    147,   # 萨勒芬妮
    350,   # 悠米
    902,   # 米利欧
    432,   # 巴德
    43,    # 卡尔玛
    235,   # 赛娜
    233,   # 贝蕾亚
    875,   # 瑟提
}

# 护盾能力明显的英雄（含团队护盾/护盾技能）
SHIELD_IDS: Set[int] = {
    157,   # 亚索（被动护盾）
    43,    # 卡尔玛
    147,   # 萨勒芬妮
    223,   # 塔姆·肯奇
    117,   # 璐璐
    40,    # 迦娜
    497,   # 洛
    427,   # 艾翁
    98,    # 慎
    25,    # 莫甘娜（黑盾）
    99,    # 拉克丝
    37,    # 娑娜
    875,   # 瑟提
    164,   # 卡蜜尔（被动护盾）
    3,     # 加里奥
    111,   # 诺提勒斯
}

# 标准成装 ID（items.json 里同时存在 22xxxx 的竞技场变体，这里用常规 ID）
ITEM_MORTAL_REMINDER = 3033      # 凡性的提醒（ADC 重伤）
ITEM_MORELLO = 3165              # 莫雷洛秘典（AP 重伤）
ITEM_CHAINSAW = 6609             # 炼金朋克链锯剑（战士/刺客重伤）
ITEM_THORNMAIL = 3075            # 荆棘之甲（坦克重伤/反甲）
ITEM_SERPENT = 6695              # 巨蛇之牙（AD 破盾）
ITEM_SHADOWFLAME = 4645          # 影焰（AP 破盾/护盾增伤）
ITEM_RANDUIN = 3143              # 兰顿之兆
ITEM_FROZEN_HEART = 3110         # 冰霜之心
ITEM_SPIRIT_VISAGE = 3065        # 振奋盔甲
ITEM_FORCE_NATURE = 4401         # 自然之力
ITEM_MAW = 3156                  # 玛莫提乌斯之噬
ITEM_ZHONYA = 3157               # 中娅沙漏
ITEM_BANSHEE = 3102              # 女妖面纱
ITEM_GA = 3026                   # 守护天使
ITEM_DEATH_DANCE = 6333          # 死亡之舞


def _damage_kind(champ: Dict[str, Any]) -> str:
    tags = {str(t).lower() for t in (champ.get("tags") or [])}
    prof = champ.get("profile") or {}
    ad = float(prof.get("ad", 0) or 0)
    ap = float(prof.get("ap", 0) or 0)
    if "marksman" in tags:
        return "ad"
    if "mage" in tags:
        return "ap"
    if "assassin" in tags or "fighter" in tags:
        return "ad" if ad >= ap else "ap"
    return "ad" if ad >= ap else "ap"


def _item(ds, iid: int, reason: str, category: str) -> Optional[Dict[str, Any]]:
    it = ds.item(iid) or {}
    if not it:
        return None
    return {
        "id": int(iid),
        "name": it.get("name") or f"装备 {iid}",
        "reason": reason,
        "category": category,
        "total": it.get("total"),
        "tags": it.get("tags") or [],
    }


def counter_items(
    ds,
    champ: Optional[Dict[str, Any]],
    enemy_ids: Sequence[int],
    picked_ids: Sequence[int] = (),
) -> Tuple[List[Dict[str, Any]], str]:
    """返回 (推荐列表, 敌方阵容摘要)。敌方为空或没有可推荐项时列表为空。"""
    enemies = [ds.champ(int(i)) for i in (enemy_ids or []) if int(i or 0)]
    enemies = [c for c in enemies if c]
    if not champ or not enemies:
        return [], "选人阶段未取到敌方阵容"

    from .recommender import role_of

    role = role_of(champ)
    prof = champ.get("profile") or {}
    role_ap = role == "mage" or (role == "support" and float(prof.get("ap", 0) or 0) >= 0.5)

    heal = [c for c in enemies if int(c.get("id") or 0) in HEAL_IDS]
    shield = [c for c in enemies if int(c.get("id") or 0) in SHIELD_IDS]
    ad = [c for c in enemies if _damage_kind(c) == "ad"]
    ap = [c for c in enemies if _damage_kind(c) == "ap"]

    picked = set(int(x) for x in (picked_ids or []) if int(x or 0))
    magic_to_phys = any(
        "魔法转物理" in ((ds.aug(a) or {}).get("name") or "") for a in picked
    )

    recs: List[Dict[str, Any]] = []

    def add(iid: int, reason: str, category: str) -> None:
        if iid in {int(r["id"]) for r in recs}:
            return
        r = _item(ds, iid, reason, category)
        if r:
            recs.append(r)

    heal_names = " / ".join(c.get("name") or "?" for c in heal[:3])
    shield_names = " / ".join(c.get("name") or "?" for c in shield[:3])

    # 1) 重伤：敌方回复英雄 >= 2，按定位选装备
    if len(heal) >= 2:
        reason = f"敌方回复强（{len(heal)}）：{heal_names}"
        if role in ("marksman",):
            add(ITEM_MORTAL_REMINDER, reason, "重伤")
        elif role == "mage" or role_ap:
            add(ITEM_MORELLO, reason, "重伤")
        elif role in ("fighter", "assassin"):
            add(ITEM_CHAINSAW, reason, "重伤")
        elif role == "tank":
            add(ITEM_THORNMAIL, reason, "重伤/护甲")
        else:
            add(ITEM_MORELLO if role_ap else ITEM_THORNMAIL, reason, "重伤")

    # 2) 纯 AD / 物理伤害为主：按定位补护甲
    if len(ad) >= 4 and len(ad) > len(ap):
        reason = f"敌方物理伤害为主（{len(ad)} AD）"
        if role == "tank":
            add(ITEM_RANDUIN, reason, "护甲")
            add(ITEM_FROZEN_HEART, reason, "护甲")
        elif role == "fighter":
            add(ITEM_DEATH_DANCE, reason, "护甲/续航")
            add(ITEM_RANDUIN, reason, "护甲")
        elif role == "marksman":
            add(ITEM_GA, reason, "护甲/保命")
        elif role == "mage":
            add(ITEM_ZHONYA, reason, "护甲/保命")
        else:
            add(ITEM_RANDUIN, reason, "护甲")

    # 3) 纯 AP / 魔法伤害为主：按定位补魔抗
    if len(ap) >= 4 and len(ap) > len(ad):
        reason = f"敌方魔法伤害为主（{len(ap)} AP）"
        if role == "tank":
            add(ITEM_SPIRIT_VISAGE, reason, "魔抗")
            add(ITEM_FORCE_NATURE, reason, "魔抗")
        elif role in ("fighter", "marksman", "assassin"):
            add(ITEM_MAW, reason, "魔抗/保命")
        elif role == "mage":
            add(ITEM_BANSHEE, reason, "魔抗")
        else:
            add(ITEM_SPIRIT_VISAGE, reason, "魔抗")

    # 4) 护盾：敌方护盾英雄 >= 2
    if len(shield) >= 2:
        reason = f"敌方护盾多（{len(shield)}）：{shield_names}"
        if role in ("marksman", "fighter", "assassin"):
            add(ITEM_SERPENT, reason, "破盾")
        elif role == "mage" or role_ap:
            # 纯 AP 不推荐巨蛇之牙；拿到「魔法转物理」后才允许
            add(ITEM_SERPENT if magic_to_phys else ITEM_SHADOWFLAME, reason, "破盾")
        # 坦克不推荐巨蛇之牙，也不硬塞 AP 装

    if len(recs) > 6:
        recs = recs[:6]

    summary = (
        f"敌方：{len(ad)} AD / {len(ap)} AP · 回复 {len(heal)} · 护盾 {len(shield)}"
    )
    return recs, summary
