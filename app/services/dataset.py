"""离线数据包加载与索引。全部为本地 JSON，启动时一次性载入（约 7MB，<120ms）。"""
from __future__ import annotations

import json
import math
import statistics
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional

from ..core import paths

AUG_TIER_ORDER = {"S": 5, "A": 4, "B": 3, "C": 2, "D": 1}


class Dataset:
    def __init__(self) -> None:
        self.meta: Dict[str, Any] = {}
        self.champions: List[Dict[str, Any]] = []
        self.augments: List[Dict[str, Any]] = []
        self.hero_details: Dict[str, Any] = {}
        self.items: Dict[str, Any] = {}
        self.champ_by_id: Dict[int, Dict[str, Any]] = {}
        self.champ_by_name: Dict[str, Dict[str, Any]] = {}
        self.champ_by_alias: Dict[str, Dict[str, Any]] = {}
        self.aug_by_id: Dict[int, Dict[str, Any]] = {}
        self.aug_by_name: Dict[str, Dict[str, Any]] = {}
        self.aug_rank: Dict[int, int] = {}
        self._pairs_by_aug: Dict[int, List[Dict[str, Any]]] = {}
        self._item_links_by_aug: Dict[int, List[Dict[str, Any]]] = {}
        self._load()

    # ------------------------------------------------------------ load
    def _read(self, name: str, default: Any) -> Any:
        p = paths.data_dir() / name
        if not p.exists():
            return default
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return default

    def _load(self) -> None:
        self.meta = self._read("meta.json", {})
        self.champions = self._read("champions.json", [])
        self.augments = self._read("augments.json", [])
        self.hero_details = self._read("hero_details.json", {})
        self.core_builds = self._read("core_builds.json", {})
        self.hero_builds = self._read("hero_builds.json", {})
        self.balance = self._read("balance.json", {})
        self.items = self._read("items.json", {})

        for c in self.champions:
            c["id"] = int(c["id"])
            self.champ_by_id[c["id"]] = c
            self.champ_by_name[c["name"]] = c
            if c.get("alias"):
                self.champ_by_alias[c["alias"].lower()] = c

        # 海克斯总排名：按 delta 与胜率的混合分排序
        ranked = sorted(
            [a for a in self.augments if a.get("wr") is not None],
            key=lambda a: (a.get("delta") or 0.0) * 0.65 + (a.get("wr") or 0.5) * 0.35,
            reverse=True,
        )
        for i, a in enumerate(ranked, 1):
            self.aug_rank[a["id"]] = i
        for a in self.augments:
            a["id"] = int(a["id"])
            self.aug_by_id[a["id"]] = a
            self.aug_by_name[a["name"]] = a

        # 组合索引 & 海克斯→装备索引
        for hid, det in self.hero_details.items():
            for p in det.get("pairs", []):
                ids = p.get("a") or []
                for aid in ids:
                    self._pairs_by_aug.setdefault(int(aid), []).append({**p, "_hero": int(hid)})
            for l in det.get("itemLinks", []):
                self._item_links_by_aug.setdefault(int(l["aug"]), []).append({**l, "_hero": int(hid)})
        for k in self._pairs_by_aug:
            self._pairs_by_aug[k].sort(key=lambda x: (x.get("wr") or 0), reverse=True)
        for k in self._item_links_by_aug:
            self._item_links_by_aug[k].sort(key=lambda x: (x.get("wr") or 0), reverse=True)

        # 全局海克斯均值，用于收缩估计
        wrs = [a["wr"] for a in self.augments if a.get("wr")]
        self.global_wr = statistics.fmean(wrs) if wrs else 0.52
        # 英雄池均值
        cwrs = [c["wr"] for c in self.champions if c.get("wr")]
        self.global_champ_wr = statistics.fmean(cwrs) if cwrs else 0.52

    # ------------------------------------------------------------ 查询
    def champ(self, cid: Any) -> Optional[Dict[str, Any]]:
        try:
            return self.champ_by_id.get(int(cid))
        except (TypeError, ValueError):
            return None

    def champ_by_text(self, text: str) -> Optional[Dict[str, Any]]:
        t = (text or "").strip()
        if not t:
            return None
        if t in self.champ_by_name:
            return self.champ_by_name[t]
        low = t.lower()
        if low in self.champ_by_alias:
            return self.champ_by_alias[low]
        for c in self.champions:
            if t in c["name"] or t in c.get("title", ""):
                return c
        return None

    def aug(self, aid: Any) -> Optional[Dict[str, Any]]:
        try:
            return self.aug_by_id.get(int(aid))
        except (TypeError, ValueError):
            return None

    def aug_by_text(self, text: str) -> Optional[Dict[str, Any]]:
        t = (text or "").strip()
        if t in self.aug_by_name:
            return self.aug_by_name[t]
        for name, a in self.aug_by_name.items():
            if t and (t in name or name in t):
                return a
        return None

    def detail(self, cid: Any) -> Dict[str, Any]:
        return self.hero_details.get(str(cid), {})

    def stage_rows(self, cid: Any, stage: int) -> Dict[str, Dict[str, Any]]:
        """某英雄第 stage 轮的海克斯表现表（key 为字符串 id）。"""
        det = self.detail(cid)
        return (det.get("stages") or {}).get(str(stage), {}) or {}

    def hero_aug_row(self, cid: Any, aid: int) -> Optional[Dict[str, Any]]:
        det = self.detail(cid)
        return (det.get("all") or {}).get(str(aid))

    def hero_build(self, cid: int) -> Dict[str, Any]:
        return self.hero_builds.get(str(int(cid or 0)), {}) or {}

    def core_build(self, cid: int) -> Dict[str, Any]:
        return self.core_builds.get(str(int(cid or 0)), {}) or {}

    def pairs_of(self, aid: int) -> List[Dict[str, Any]]:
        return self._pairs_by_aug.get(int(aid), [])

    def items_of(self, aid: int) -> List[Dict[str, Any]]:
        return self._item_links_by_aug.get(int(aid), [])

    def item(self, iid: Any) -> Optional[Dict[str, Any]]:
        return self.items.get(str(iid))

    def item_name(self, iid: Any) -> str:
        it = self.item(iid)
        return (it or {}).get("name") or f"装备 {iid}"

    def balance_of(self, cid: Any) -> tuple:
        """返回 (条目列表, 元信息)。条目为空时表示「暂无专属调整数据」。"""
        entries = (self.balance.get("entries") or {}).get(str(cid)) or []
        meta = {k: v for k, v in self.balance.items() if k != "entries"}
        return entries, meta

    def top_heroes_for_augment(self, aid: int, limit: int = 8, min_samples: int = 400) -> List[Dict[str, Any]]:
        rows = []
        for hid, det in self.hero_details.items():
            r = (det.get("all") or {}).get(str(aid))
            if not r or r.get("wr") is None or (r.get("n") or 0) < min_samples:
                continue
            c = self.champ(int(hid))
            if not c:
                continue
            rows.append({"champion": c, "wr": r["wr"], "pr": r.get("pr"), "n": r.get("n"), "tier": r.get("tier")})
        rows.sort(key=lambda x: (x["wr"], x["n"] or 0), reverse=True)
        return rows[:limit]

    def tiers_pool(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for c in self.champions:
            t = c.get("tier") or "-"
            out[t] = out.get(t, 0) + 1
        return out

    def champions_by_tier(self) -> Dict[str, List[Dict[str, Any]]]:
        out: Dict[str, List[Dict[str, Any]]] = {"S": [], "A": [], "B": [], "C": [], "D": []}
        for c in sorted(self.champions, key=lambda x: x.get("rank") or 999):
            out.setdefault(c.get("tier") or "-", []).append(c)
        return out

    def top_augments(self, cid: Optional[int] = None, stage: Optional[int] = None, limit: int = 12) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        if cid is not None:
            table = self.stage_rows(cid, stage) if stage else (self.detail(cid).get("all") or {})
            for aid, r in table.items():
                a = self.aug(int(aid))
                if not a:
                    continue
                rows.append({**a, "heroRow": r, "score": self.augment_score(cid, int(aid), stage)})
        else:
            for a in self.augments:
                rows.append({**a, "heroRow": None, "score": self.augment_score(None, a["id"], stage)})
        rows.sort(key=lambda x: x["score"], reverse=True)
        return rows[:limit]

    def augment_score(self, cid: Optional[int], aid: int, stage: Optional[int] = None) -> float:
        """0-100 综合分：样本收缩后的胜率增益为主，选取率仅做小幅校正。"""
        a = self.aug(aid)
        if not a:
            return 0.0
        wr = None
        n = 0
        champ = self.champ(cid) if cid is not None else None
        champ_wr = (champ or {}).get("wr") or self.global_champ_wr
        hero_row = False
        if cid is not None:
            row = None
            if stage:
                row = self.stage_rows(cid, stage).get(str(aid))
            if not row:
                row = self.hero_aug_row(cid, aid)
            if row and row.get("wr") is not None:
                wr, n = row["wr"], int(row.get("n") or 0)
                hero_row = True
        base = champ_wr if hero_row else self.global_wr
        target = champ_wr if hero_row else self.global_champ_wr
        if wr is None:
            wr = a.get("wr")
            n = int(a.get("n") or 0)
            base = self.global_wr
            target = self.global_champ_wr
        if wr is None:
            return 0.0
        prior = 900.0
        shrunk = (wr * n + base * prior) / (n + prior) if n >= 0 else wr
        # 必须和“本英雄自身平均胜率”比，而不是和全英雄平均比。
        # 否则 58% 的英雄拿 58% 的海克斯也会被算成大幅正收益，推荐整体虚高、排序失真。
        gain = shrunk - target
        pick = a.get("pr") if a.get("pr") is not None else 0.0
        score = 50 + gain * 235 + math.log10(1 + max(pick, 0) * 100) * 1.15
        # 稀有度微调：棱彩池上限更高但方差大
        if a.get("rarity") == "prismatic":
            score += 1.2
        return max(3.0, min(99.0, score))


_ds: Optional[Dataset] = None


def get_dataset() -> Dataset:
    global _ds
    if _ds is None:
        _ds = Dataset()
    return _ds


@lru_cache(maxsize=1)
def dataset_version() -> str:
    return str(get_dataset().meta.get("patch", "-"))
