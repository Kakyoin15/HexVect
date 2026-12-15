"""本地出装/召唤师技能统计：从本机对局记录里按英雄聚合。

数据来源只有我们自己抓到的对局（结算 / 对局历史），样本会随着对局增加而变多。
不接入、不抓取第三方站点的接口；技能加点需要逐场比赛的加点顺序，客户端不返回，暂缺。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .history import get_history


def _agg() -> Dict[int, Dict[str, Any]]:
    store = get_history()
    out: Dict[int, Dict[str, Any]] = {}
    for rec in store.records:
        for p in (rec.players or []):
            cid = int(p.get("champion") or 0)
            if not cid:
                continue
            cur = out.setdefault(cid, {"champion": cid, "games": 0, "wins": 0,
                                       "items": {}, "spells": {}})
            cur["games"] += 1
            cur["wins"] += 1 if p.get("win") else 0
            for iid in (p.get("items") or [])[:7]:
                iid = int(iid or 0)
                if iid <= 0:
                    continue
                it = cur["items"].setdefault(iid, {"id": iid, "n": 0, "wins": 0})
                it["n"] += 1
                it["wins"] += 1 if p.get("win") else 0
            sp = (p.get("spell1"), p.get("spell2"))
            if sp[0] and sp[1]:
                key = tuple(sorted(int(x) for x in sp))
                s = cur["spells"].setdefault(key, {"ids": key, "n": 0, "wins": 0})
                s["n"] += 1
                s["wins"] += 1 if p.get("win") else 0
    return out


def champion_builds(cid: int, min_games: int = 1) -> Optional[Dict[str, Any]]:
    data = _agg().get(int(cid))
    if not data or data["games"] < min_games:
        return None
    games = data["games"]
    items = []
    for it in data["items"].values():
        items.append({**it, "wr": it["wins"] / max(1, it["n"]), "pr": it["n"] / max(1, games)})
    items.sort(key=lambda x: (x["wr"], x["n"]), reverse=True)
    spells = []
    for sp in data["spells"].values():
        spells.append({**sp, "wr": sp["wins"] / max(1, sp["n"]), "pr": sp["n"] / max(1, games)})
    spells.sort(key=lambda x: (x["wr"], x["n"]), reverse=True)
    return {
        "games": games, "winrate": data["wins"] / max(1, games),
        "items": items[:6], "spells": spells[:2],
    }


SPELL_CN = {
    4: "闪现", 32: "雪球", 6: "疾跑", 7: "治疗", 21: "屏障",
    3: "虚弱", 1: "净化", 14: "引燃", 12: "传送", 13: "清晰术", 11: "惩戒",
}
SPELL_DEFAULT_IDS = (4, 32, 6, 7, 21, 3)


def spell_name(sid: int) -> str:
    return SPELL_CN.get(int(sid or 0), f"技能{sid}")


def _spell_aggregate(records, cid: Optional[int] = None) -> Dict[str, Any]:
    """按本地真实对局统计召唤师技能组合；收益率 = 组合胜率 - 同一样本总体胜率。"""
    table: Dict[tuple, Dict[str, int]] = {}
    total = wins = 0
    for rec in records:
        for p in (rec.players or []):
            if cid is not None and int(p.get("champion") or 0) != int(cid):
                continue
            s1, s2 = int(p.get("spell1") or 0), int(p.get("spell2") or 0)
            if not s1 or not s2 or s1 == s2:
                continue
            key = tuple(sorted((s1, s2)))
            cur = table.setdefault(key, {"n": 0, "wins": 0})
            cur["n"] += 1
            cur["wins"] += 1 if p.get("win") else 0
            total += 1
            wins += 1 if p.get("win") else 0
    baseline = wins / total if total else 0.0
    rows = []
    for ids, cur in table.items():
        n = cur["n"]
        wr = cur["wins"] / max(1, n)
        rows.append({
            "ids": ids,
            "names": [spell_name(ids[0]), spell_name(ids[1])],
            "label": f"{spell_name(ids[0])} + {spell_name(ids[1])}",
            "n": n, "wins": cur["wins"], "wr": wr,
            "pr": n / max(1, total),
            "ret": wr - baseline,
        })
    rows.sort(key=lambda r: (r["wr"], r["n"]), reverse=True)
    return {"rows": rows, "games": total, "baseline": baseline}


def spell_stats(cid: Optional[int] = None) -> Dict[str, Any]:
    """返回 {rows, games, baseline, scope}；scope=champion/all/none。"""
    store = get_history()
    if cid:
        data = _spell_aggregate(store.records, int(cid))
        rows = [r for r in data["rows"] if r["n"] >= 3]
        if data["games"] >= 12 and rows:
            data["rows"] = rows
            data["scope"] = "champion"
            return data
    data = _spell_aggregate(store.records, None)
    if data["games"] >= 100:
        # 全对局样本里 1~2% 选取率的小组合波动极大，至少 3% 选取率再进推荐。
        rows = [r for r in data["rows"] if r["n"] >= max(20, int(data["games"] * 0.03))]
        if rows:
            data["rows"] = rows
    data["scope"] = "all" if data["games"] else "none"
    return data


def _default_spell_rows(champ: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    tags = {str(t).lower() for t in ((champ or {}).get("tags") or [])}
    rng = str((champ or {}).get("rangeType") or "")
    if "support" in tags or "mage" in tags and "tank" in tags:
        pairs = [(4, 7), (4, 3), (4, 6)]
    elif rng == "melee":
        pairs = [(4, 32), (4, 6), (4, 7)]
    else:
        pairs = [(4, 6), (4, 7), (4, 21)]
    out = []
    for a, b in pairs:
        out.append({
            "ids": (a, b), "names": [spell_name(a), spell_name(b)],
            "label": f"{spell_name(a)} + {spell_name(b)}",
            "n": 0, "wins": 0, "wr": None, "pr": None, "ret": None,
        })
    return out


def recommend_spells(cid: Optional[int] = None, limit: int = 3,
                     champ: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """面板用：本英雄样本够就按本英雄，否则退回全体对局，最后退回通用推荐。"""
    data = spell_stats(cid)
    rows = list(data["rows"])
    if not rows:
        rows = _default_spell_rows(champ)
    return {
        "rows": rows[:limit],
        "games": data["games"],
        "baseline": data["baseline"],
        "scope": data["scope"],
    }
