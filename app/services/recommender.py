"""推荐引擎：海克斯评分、组合联动、重随建议、出装推荐、分轮收益。

设计要点
- 一切以「英雄 × 轮次 × 已选集合」为上下文，任何上下文变化都会让旧结论立即失效
  （调用方不做缓存，UI 每次拿到新状态就整表重算，避免出现「拿了回归基本功还推荐最终形态」）。
- 样本量不足时向全局均值收缩（贝叶斯式），防止 300 场的小样本把结论带偏。
- 组合加成只在「同英雄的真实 pair 样本」里取，取不到就明确降级为「协同标签」，不编造数值。
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from .dataset import Dataset, get_dataset

# 与「质变 / 潘多拉的盒子」等改写池子的海克斯：命中后旧推荐必须整体失效
POOL_REWRITERS = {
    "质变", "潘多拉的盒子", "潘朵拉的盒子", "命运之武器", "回归基本功", "最终形态",
    "混沌召唤", "海克斯科技龙", "终极符文",
}

# 角色定位 → 通用出装思路（仅在缺少统计样本时作为「思路」展示，不冒充实测数据）
ROLE_EXTRA_ITEMS: Dict[str, List[str]] = {
    "marksman": ["中娅沙漏", "守护天使", "水银弯刀"],
    "mage": ["中娅沙漏", "虚空之杖", "莫雷洛秘典"],
    "fighter": ["死亡之舞", "斯特拉克的挑战护手", "守护天使"],
    "tank": ["兰顿之兆", "自然之力", "振奋盔甲"],
    "assassin": ["夜之锋刃", "守护天使", "赛瑞尔达的怨恨"],
    "support": ["救赎", "米凯尔的祝福", "钢铁烈阳之匣"],
}

ROLE_BUILD_HINTS: Dict[str, Dict[str, List[str]]] = {
    "marksman": {
        "core": ["无尽之刃", "海妖杀手", "疾射火炮"],
        "boots": ["狂战士胫甲"],
        "starter": ["守护者战锤", "多兰之刃"],
    },
    "mage": {
        "core": ["灭世者的死亡之帽", "卢登的伙伴", "影焰"],
        "boots": ["法师之靴"],
        "starter": ["多兰之戒", "增幅典籍"],
    },
    "fighter": {
        "core": ["三相之力", "死亡之舞", "斯特拉克的挑战护手"],
        "boots": ["铁板靴", "狂战士胫甲"],
        "starter": ["多兰之刃", "多兰之盾"],
    },
    "tank": {
        "core": ["日炎圣盾", "狂徒铠甲", "石像鬼石板甲"],
        "boots": ["铁板靴", "水银之靴"],
        "starter": ["多兰之盾", "红水晶"],
    },
    "assassin": {
        "core": ["幽梦之灵", "暗行者之爪", "收集者"],
        "boots": ["爱欧尼亚之靴"],
        "starter": ["长剑", "多兰之刃"],
    },
    "support": {
        "core": ["救赎", "基克的聚合", "月石再生器"],
        "boots": ["爱欧尼亚之靴"],
        "starter": ["圣物之盾", "窃法之刃"],
    },
}


def role_of(champ: Dict[str, Any]) -> str:
    tags = [t.lower() for t in (champ or {}).get("tags", [])]
    prof = (champ or {}).get("profile") or {}
    # 混合定位（如卡牌=法师/射手、凯尔=战士/法师）用真实出装样本判方向
    if "marksman" in tags and "mage" in tags:
        return "marksman" if (prof.get("ad", 0) or 0) >= (prof.get("ap", 0) or 0) else "mage"
    if "fighter" in tags and "mage" in tags:
        # 兰博这类法系战士：用主伤害占比决定走 AP 还是 AD，避免把三相塞进热门
        return "mage" if (prof.get("ap", 0) or 0) >= (prof.get("ad", 0) or 0) else "fighter"
    if "marksman" in tags:
        return "marksman"
    if "tank" in tags and "support" in tags:
        return "support"
    if "fighter" in tags:
        return "fighter"
    if "tank" in tags:
        return "tank"
    if "mage" in tags:
        return "mage"
    if "assassin" in tags:
        return "assassin"
    if "support" in tags:
        return "support"
    return "fighter"


@dataclass
class PickState:
    champion_id: Optional[int] = None
    stage: int = 1
    picked: List[int] = field(default_factory=list)
    candidates: List[int] = field(default_factory=list)
    transformed: bool = False          # 质变/潘多拉 已生效
    revision: int = 0                  # 上下文版本号，UI 用于判断结论是否过期

    def bump(self, **kw) -> "PickState":
        for k, v in kw.items():
            setattr(self, k, v)
        self.revision += 1
        return self


@dataclass
class CandidateEval:
    augment: Dict[str, Any]
    score: float
    stage_wr: Optional[float] = None
    stage_n: int = 0
    pick_rate: Optional[float] = None
    tier: str = "B"
    pool_rank: Optional[int] = None
    pool_size: Optional[int] = None
    combo: Optional[Dict[str, Any]] = None
    flags: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    fresh: bool = True

    @property
    def name(self) -> str:
        return self.augment.get("name", "")


# “推荐首选”的最低选取率：选取率 0.0%~0.1% 的候选样本极小（常见是冷门/
# 错配，胜率也常低于 40%），即使评分被组合加成抬高也不能当首选。
MIN_FIRST_PICK = 0.001


def choose_first(evals: Sequence[CandidateEval]) -> Optional[CandidateEval]:
    """按评分排序后，选出真正够格当“推荐首选”的第一名。

    优先跳过：本局已选过（fresh=False）、选取率低于 0.1% 的极小样本。
    - 全部候选都没有选取率数据（数据源只给胜率/样本）时，退而取胜率最高的一项；
    - 有选取率数据但全部低于 0.1% 时，不硬推任何一项，返回 None。
    """
    ordered = sorted(evals, key=lambda e: -e.score)
    fresh = [e for e in ordered if e.fresh]
    for e in fresh:
        # 选取率缺失也按“没有可信的选取数据”处理；不再让 0.0% / 未知选取
        # 的候选凭组合加成拿“推荐首选”。
        if e.pick_rate is None or e.pick_rate < MIN_FIRST_PICK:
            continue
        return e
    if fresh and all(e.pick_rate is None for e in fresh):
        return max(fresh, key=lambda e: ((e.stage_wr or 0.0), e.score))
    return None


class Recommender:
    def __init__(self, ds: Optional[Dataset] = None) -> None:
        self.ds = ds or get_dataset()

    # ------------------------------------------------------------ 候选评分
    def evaluate(self, state: PickState) -> List[CandidateEval]:
        ds = self.ds
        cid = state.champion_id
        champ = ds.champ(cid) if cid else None
        base_wr = (champ or {}).get("wr") or ds.global_champ_wr
        picked = [p for p in state.picked if p]
        stage_rows = ds.stage_rows(cid, state.stage) if cid else {}
        pool_scores: List[float] = []
        if stage_rows:
            pool_scores = sorted(
                [ds.augment_score(cid, int(a), state.stage) for a in stage_rows.keys()], reverse=True
            )
        elif picked is not None:
            pool_scores = sorted([ds.augment_score(cid, a["id"], state.stage) for a in ds.augments], reverse=True)

        out: List[CandidateEval] = []
        for aid in state.candidates:
            a = ds.aug(aid)
            if not a:
                continue
            ev = CandidateEval(augment=a, score=ds.augment_score(cid, aid, state.stage))
            row = stage_rows.get(str(aid)) or ds.hero_aug_row(cid, aid) or {}
            if row:
                ev.stage_wr = row.get("wr")
                ev.stage_n = int(row.get("n") or 0)
                # 分轮数据常常只有 wr/n，没有本英雄选取率；回退到该海克斯的全池
                # 选取率，避免前端显示“选取 0.0%”还拿推荐首选。
                ev.pick_rate = row.get("pr") if row.get("pr") is not None else a.get("pr")
                ev.tier = row.get("tier") or a.get("tier") or "B"
                ev.pool_rank = row.get("rank")
            else:
                ev.stage_wr = a.get("wr")
                ev.stage_n = int(a.get("n") or 0)
                ev.pick_rate = a.get("pr")
                ev.tier = a.get("tier") or "B"
            if ev.stage_wr is not None:
                pr = ev.pick_rate
                if ev.stage_n and pr is not None:
                    ev.reasons.append(f"胜率 {ev.stage_wr*100:.2f}% · 选取 {pr*100:.1f}%")
                else:
                    ev.reasons.append(f"全池胜率 {ev.stage_wr*100:.2f}%")

            # —— 与已选海克斯的联动
            combo_best: Optional[Dict[str, Any]] = None
            for p in picked:
                for pair in ds.pairs_of(p):
                    ids = pair.get("a") or []
                    if aid in ids and (cid is None or pair.get("_hero") in (None, cid)):
                        if pair.get("n", 0) < 120:
                            continue
                        if combo_best is None or (pair.get("wr") or 0) > (combo_best.get("wr") or 0):
                            combo_best = pair
            if combo_best:
                gain = (combo_best.get("wr") or base_wr) - max(ev.stage_wr or base_wr, base_wr)
                conf = min(1.0, math.log10(1 + (combo_best.get("n") or 0)) / 3.2)
                ev.score = min(100.0, ev.score + max(-10.0, min(13.0, gain * 260)) * conf + 1.5)
                ev.combo = combo_best
                ev.reasons.append(
                    f"与已选组合胜率 {combo_best.get('wr',0)*100:.2f}%（{combo_best.get('n',0):,} 场）"
                )

            # —— 与版本池的相对位置
            if pool_scores and ev.stage_wr is not None:
                beat = sum(1 for s in pool_scores if s <= ev.score)
                ev.pool_rank = ev.pool_rank or (len(pool_scores) - beat + 1)
                ev.pool_size = ev.pool_size or len(pool_scores)

            # —— 转化后（质变/潘多拉）池子已改写：只保留「形态类」推荐，其余标为待重算
            if state.transformed and a.get("name") in POOL_REWRITERS:
                ev.fresh = False
                ev.reasons.append("池子已被改写，此结论需要新候选重新计算")

            if picked and aid in picked:
                ev.fresh = False
                ev.reasons.append("本局已选过")

            out.append(ev)

        out.sort(key=lambda e: e.score, reverse=True)
        if out:
            best = choose_first(out)
            if best is not None:
                best.flags.append("推荐首选")
            pool_median = statistics.median(pool_scores) if pool_scores else 55.0
            # 建议重随：仅当三项都明显低于池子中位数时给最弱的一项，避免「满屏警告」
            if best is not None and best.score < pool_median * 0.94 and len(out) >= 2:
                worst = out[-1]
                if worst.score < pool_median * 0.88:
                    worst.flags.append("建议重随")
                    worst.reasons.append(f"评分 {worst.score:.0f} 低于池子中位 {pool_median:.0f}")
        return out

    # ------------------------------------------------------------ 组合推荐
    def combos(self, state: PickState, limit: int = 8) -> List[Dict[str, Any]]:
        ds = self.ds
        cid = state.champion_id
        picked = set(state.picked)
        rows: List[Dict[str, Any]] = []
        seen: set[tuple] = set()
        for p in state.picked:
            for pair in ds.pairs_of(p):
                ids = tuple(sorted(pair.get("a") or []))
                if len(ids) != 2 or ids in seen:
                    continue
                if cid is not None and pair.get("_hero") not in (None, cid):
                    continue
                if set(ids) - picked and not (set(ids) & picked):
                    continue
                seen.add(ids)
                other = [i for i in ids if i not in picked]
                rows.append(
                    {
                        "ids": list(ids),
                        "with": ds.aug(other[0]) if other else None,
                        "picked": [ds.aug(i) for i in ids if i in picked],
                        "wr": pair.get("wr"),
                        "pr": pair.get("pr"),
                        "n": pair.get("n"),
                        "same_hero": pair.get("_hero") == cid,
                    }
                )
        rows.sort(key=lambda r: ((r.get("wr") or 0) * 0.7 + min((r.get("n") or 0) / 40000, 1) * 0.3), reverse=True)
        return rows[:limit]

    # ------------------------------------------------------------ 分轮收益
    def stage_yield(self, cid: Optional[int], aids: Sequence[int]) -> List[Dict[str, Any]]:
        """每个海克斯在第 1–4 轮的独立收益（本英雄数据优先）。"""
        ds = self.ds
        out = []
        for aid in aids:
            a = ds.aug(aid)
            if not a:
                continue
            stages = {}
            for s in (1, 2, 3, 4):
                row = ds.stage_rows(cid, s).get(str(aid)) if cid else None
                if row:
                    stages[s] = {"wr": row.get("wr"), "n": row.get("n"), "rank": row.get("rank"), "tier": row.get("tier")}
                else:
                    g = (a.get("stages") or {}).get(str(s))
                    stages[s] = {"wr": (g or {}).get("wr"), "n": (g or {}).get("n"), "rank": None, "tier": a.get("tier")}
            out.append({"id": aid, "augment": a, "stages": stages})
        return out

    # ------------------------------------------------------------ 出装
    def item_builds(self, state: PickState) -> Dict[str, List[Dict[str, Any]]]:
        """返回四个页签的数据：出门装 / 热门 / 鞋子 / 核心。统计优先，缺样本时给「思路」。"""
        ds = self.ds
        cid = state.champion_id
        champ = ds.champ(cid) if cid else None

        detail = ds.detail(cid) if cid else {}
        allstats = detail.get("all") or {}
        role = role_of(champ or {})
        primary = (role or "fighter").lower()

        def allowed(iid: int, it: Dict[str, Any]) -> bool:
            if iid in {3131, 443060, 663060, 773131} or iid >= 440000:
                return False  # 竞技场/斗魂等非大乱斗装备；22xxxx 里有大乱斗守护者装，不能误杀
            tags = {str(t) for t in (it.get("tags") or [])}
            name = str(it.get("name") or "")
            if "Jungle" in tags:
                return False  # 打野蛋/惩戒系
            if "阿塔玛" in name:
                return False  # 数据站也不推荐的大乱斗陷阱装
            # 无蓝条英雄不推荐魔宗/大天使等法力装
            partype = str((champ or {}).get("partype") or "")
            if "法力" not in partype and "Mana" not in partype:
                if tags & {"Mana", "ManaRegen"}:
                    return False
            # 近战不出远程专属装
            if str((champ or {}).get("rangeType") or "") == "melee":
                if any(x in name for x in ("卢安娜", "疾射火炮")):
                    return False
            if primary == "marksman":
                if any(x in name for x in ("香炉", "班德尔音管", "黎明核心", "流水法杖", "救赎", "米凯尔")):
                    return False  # 辅助装不塞给 ADC
                # 纯 AP 装备过滤；像电刃这种同时有 AD/攻速/OnHit 的混合装保留
                if "SpellDamage" in tags and not tags & {"Damage", "CriticalStrike", "AttackSpeed", "LifeSteal", "OnHit"}:
                    return False
                if not tags & {"Damage", "CriticalStrike", "AttackSpeed", "LifeSteal", "ArmorPenetration", "OnHit"}:
                    return False
            if primary == "mage":
                # 法系核心只保留法强/技能急速/法力装，避免三相、黑切、荆棘之甲混入
                if "CriticalStrike" in tags:
                    return False
                if not tags & {"SpellDamage", "Mana"}:
                    return False
            if primary == "support" and "CriticalStrike" in tags:
                return False
            return True
        links: Dict[int, set] = {}
        for link in detail.get("itemLinks", []) or []:
            links.setdefault(int(link.get("item") or 0), set()).add(int(link.get("aug") or 0))
        champ_wr = (champ or {}).get("wr") or ds.global_champ_wr
        rows = []
        for iid_s, st in allstats.items():
            try:
                iid = int(iid_s)
            except Exception:  # noqa: BLE001
                continue
            it = ds.item(iid)
            if not it or not allowed(iid, it):
                continue
            total = it.get("total") or 0
            boots = bool(it.get("boots"))
            starter = bool(it.get("starter"))
            rows.append({
                "id": iid,
                "name": it.get("name") or f"装备 {iid}",
                "wr": st.get("wr"),
                "delta": (st.get("wr") - champ_wr) if st.get("wr") is not None else None,
                "pr": st.get("pr") or 0,
                "n": int(st.get("n") or 0),
                "boots": boots,
                "starter": starter,
                "legendary": (total >= 2200) and not boots and not starter,
                "total": total,
                "tags": it.get("tags") or [],
                "hit": sorted(links.get(iid, set()) & set(state.picked)),
                "stat": True,
                "allowed": True,
            })

        def top(pred, key, k=6):
            return sorted([r for r in rows if pred(r)], key=key, reverse=True)[:k]

        boots = top(lambda r: r["boots"], lambda r: ((r["wr"] or 0) * 0.6 + min(r["n"] / 5000, 1) * 0.4))
        starter_names = ("多兰", "守护者", "生命药水", "复用型药水", "腐败药水", "饼干")
        starters = top(
            lambda r: r.get("starter") and (not r["boots"]) and
            any(str(r["name"]).startswith(x) for x in starter_names),
            lambda r: ((r["wr"] or 0) * 0.55 + min(r["n"] / 3000, 1) * 0.45),
        )
        # 只推成装：过滤掉无用大棒/吸血鬼节杖这类组件，避免出现“核心是无尽+耀光”这种错误
        core = top(lambda r: r.get("legendary"), lambda r: ((r["wr"] or 0) * 0.5 + min((r["pr"] or 0) / 0.15, 1) * 0.5))
        prof = (champ or {}).get("profile") or {}
        ap_ratio = prof.get("ap") or 0
        def hot_ok(r: Dict[str, Any]) -> bool:
            if not r.get("legendary"):
                return False
            tags = set(r.get("tags") or [])
            # 非 AP 英雄的热门页不再塞纯法强装（核心页仍以英雄数据里的成装组合为准）
            if primary in ("fighter", "tank", "assassin") and ap_ratio < 0.35:
                if "SpellDamage" in tags and not tags & {"Damage", "AttackSpeed", "LifeSteal"}:
                    return False
            return True
        hot = top(hot_ok, lambda r: (min((r["pr"] or 0) / 0.15, 1) * 0.6 + (r["wr"] or 0) * 0.4))

        # 已选海克斯专属：优先展示与该海克斯强相关的装备
        if state.picked:
            hit_items = [r for r in rows if r["hit"] and r.get("legendary")]
            if hit_items:
                # 不能把核心替换成“只有联动装”，否则第一次打开和选完海克斯后的数量会变少
                seen_hit = {int(r.get("id") or 0) for r in hit_items}
                merged_core = list(hit_items) + [r for r in core if int(r.get("id") or 0) not in seen_hit]
                core = sorted(merged_core, key=lambda r: ((r["wr"] or 0) * 0.6 + min(r["n"] / 2000, 1) * 0.4), reverse=True)[:10]

        # 官方核心三件（aramkit 汇总的成装组合），优先于单件胜率
        core_data = ds.core_build(cid) if cid else {}
        if core_data.get("items"):
            by_id = {r["id"]: r for r in rows}
            ordered = []
            for it in core_data["items"]:
                iid = int(it.get("id") or 0)
                if not by_id.get(iid):
                    tmp = ds.item(iid)
                    if not tmp or not allowed(iid, tmp):
                        continue
                base = by_id.get(iid)
                if base is None:
                    tmp = ds.item(iid) or {}
                    base = {
                        "id": iid, "name": it.get("name") or tmp.get("name") or f"装备 {iid}",
                        "wr": core_data.get("wr"), "pr": core_data.get("pr"),
                        "n": 0, "boots": False, "starter": False, "legendary": True,
                        "total": tmp.get("total"), "tags": tmp.get("tags") or [],
                        "hit": sorted(links.get(iid, set()) & set(state.picked)),
                        "stat": True, "core": True,
                    }
                else:
                    base = dict(base)
                    base["core"] = True
                ordered.append(base)
            core = ordered

        # 缺统计时用角色思路兜底（明确标注 stat=False）
        hint = ROLE_BUILD_HINTS.get(role, ROLE_BUILD_HINTS["fighter"])
        def fallback(names: List[str], bucket: str) -> List[Dict[str, Any]]:
            out = []
            for nm in names:
                iid = next((k for k, v in ds.items.items() if v.get("name") == nm), None)
                out.append(
                    {
                        "id": int(iid) if iid else 0,
                        "name": nm,
                        "wr": None, "pr": None, "n": 0,
                        "boots": bucket == "boots", "starter": bucket == "starter",
                        "total": None, "tags": [], "hit": [], "stat": False,
                    }
                )
            return out

        # 海克斯联动：与已选海克斯同场出现且胜率提升最多的装备
        synergy = sorted(
            [r for r in rows if r["hit"]],
            key=lambda r: ((r["delta"] or 0) * 0.7 + (r["wr"] or 0) * 0.3),
            reverse=True,
        )[:6]
        for r in synergy:
            names = [((ds.aug(int(a)) or {}).get("name") or "") for a in (r.get("hit") or [])]
            names = [n for n in names if n]
            if names:
                r["sub"] = "联动「" + " / ".join(names[:2]) + "」"
        # 已选海克斯的匹配可能只有 1-2 件；只在有已选海克斯时用
        # 与该海克斯直接关联的 itemLinks 补齐，不能拿全英雄通用联动硬凑。
        picked_set = set(int(x) for x in (state.picked or []))
        if len(synergy) < 3 and picked_set:
            link_rows = []
            for link in (detail.get("itemLinks") or []):
                try:
                    iid = int(link.get("item") or 0)
                    aid = int(link.get("aug") or 0)
                except Exception:  # noqa: BLE001
                    continue
                if aid not in picked_set:
                    continue
                item = ds.item(iid)
                aug = ds.aug(aid)
                if not iid or not item or not aug or not allowed(iid, item):
                    continue
                link_rows.append({
                    "id": iid,
                    "augment_id": 0,
                    "name": item.get("name") or f"装备 {iid}",
                    "sub": f"联动「{aug.get('name', '')}」",
                    "wr": link.get("wr"),
                    "pr": link.get("pr"),
                    "n": int(link.get("n") or 0),
                    "delta": link.get("d"),
                    "stat": True,
                    "from_link": True,
                    "link_aug": aid,
                })
            link_rows.sort(
                key=lambda r: ((r.get("delta") or 0) * 0.7 + (r.get("wr") or 0) * 0.3, r.get("n") or 0),
                reverse=True,
            )
            seen_link_items = {int(r.get("id") or 0) for r in synergy}
            for r in link_rows:
                if len(synergy) >= 6:
                    break
                iid = int(r.get("id") or 0)
                if iid and iid in seen_link_items:
                    continue
                if iid:
                    seen_link_items.add(iid)
                synergy.append(r)

        # 热门 + 核心融合：去重后至少 6 件，并按打法分组，不再拆成两个页签
        merged: List[Dict[str, Any]] = []
        seen_items = set()
        # 以英雄页的核心/后续出装为主，不再把全量统计里的杂装备直接塞进来
        core_source: List[Dict[str, Any]] = list(core or [])
        try:
            hb = ds.hero_build(cid) if cid else {}
            for it in (hb.get("later") or []):
                iid = int(it.get("id") or 0)
                if not iid or iid in seen_items:
                    continue
                tmp = ds.item(iid)
                if not tmp or not allowed(iid, tmp):
                    continue
                base = next((r for r in rows if int(r.get("id") or 0) == iid), None)
                if base is None:
                    base = {"id": iid, "name": it.get("name") or tmp.get("name"), "wr": None,
                            "pr": None, "n": 0, "boots": False, "starter": False,
                            "total": tmp.get("total"), "tags": tmp.get("tags") or [],
                            "hit": [], "stat": False}
                core_source.append(dict(base))
        except Exception:  # noqa: BLE001
            pass
        if not core_source:
            core_source = list(hot or [])
        for r in core_source:
            iid = int(r.get("id") or 0)
            if iid and iid not in seen_items:
                seen_items.add(iid)
                merged.append(dict(r))
        # 补齐其他可玩流派：从角色过滤后的成装里按类别补，最多 10 件
        for r in sorted(rows, key=lambda x: ((x.get("wr") or 0) * 0.5 + min((x.get("pr") or 0) / 0.15, 1) * 0.5), reverse=True):
            if len(merged) >= 10:
                break
            if not hot_ok(r):
                continue
            iid = int(r.get("id") or 0)
            if iid and iid not in seen_items:
                seen_items.add(iid)
                merged.append(dict(r))
        if len(merged) < 6:
            for nm in ROLE_EXTRA_ITEMS.get(role, ROLE_EXTRA_ITEMS["fighter"]):
                if len(merged) >= 6:
                    break
                iid = next((int(k) for k, v in ds.items.items() if v.get("name") == nm), 0)
                if iid and iid not in seen_items:
                    seen_items.add(iid)
                    merged.append({"id": iid, "name": nm, "wr": None, "pr": None, "n": 0,
                                   "boots": False, "starter": False, "total": None, "tags": [],
                                   "hit": [], "stat": False})

        def category(r: Dict[str, Any]) -> str:
            tags = set(r.get("tags") or [])
            name = str(r.get("name") or "")
            # 先分「怎么打」再分「什么伤害」：羊刀/破败/海妖/智慧末刃这类
            # 即便同时带暴击或法强，玩家认知里仍是特效流。
            if "OnHit" in tags:
                return "特效流"
            if "ArmorPenetration" in tags and "CriticalStrike" not in tags:
                return "穿甲流"
            if "CriticalStrike" in tags:
                return "暴击流"
            if "SpellDamage" in tags:
                return "AP流"
            if tags & {"Health", "Armor", "SpellBlock"} and not tags & {"Damage", "SpellDamage"}:
                return "坦克流"
            if "穿甲" in name:
                return "穿甲流"
            return "战士流"

        group_order = ["特效流", "暴击流", "穿甲流", "AP流", "坦克流", "战士流"]
        core_groups = []
        for title in group_order:
            items = [r for r in merged if category(r) == title]
            if items:
                core_groups.append({"title": title, "items": items})
        return {
            "synergy": synergy,
            "starter": starters if len(starters) >= 2 else fallback(hint["starter"], "starter"),
            "hot": hot,
            "boots": boots or fallback(hint["boots"], "boots"),
            "core": merged or fallback(hint["core"], "core"),
            "core_groups": core_groups,
            "role": role,
            "transform_note": self._transform_note(state),
        }

    def _transform_note(self, state: PickState) -> Optional[str]:
        ds = self.ds
        names = {ds.aug(a).get("name") for a in state.picked if ds.aug(a)}
        for nm in names:
            if not nm:
                continue
            if "质变" in nm:
                return "已选「质变」：属性与职业被重写，出装按当前实际定位取第一件，旧推荐已作废。"
            if "潘多拉" in nm:
                return "已选「潘多拉的盒子」：装备池被替换，优先按本次开出的装备路线落地。"
            if "命运之武器" in nm:
                return "已选「命运之武器」：第一件按当前英雄定位给，后续按实际形态走。"
        return None

    # ------------------------------------------------------------ 一句话结论
    def headline(self, state: PickState) -> str:
        evals = self.evaluate(state)
        if not evals:
            return "等待候选海克斯…"
        best = evals[0]
        cid = state.champion_id
        champ = self.ds.champ(cid) if cid else None
        who = champ["name"] if champ else "本局"
        return f"{who}：首选「{best.name}」{best.score:.0f} 分"
