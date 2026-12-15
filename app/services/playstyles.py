"""局内“套路与数据”：用英雄专属海克斯组合 + 核心装/联动装拼出玩法流派。

数据全部来自随包离线快照（hero_details / hero_builds / core_builds），
不抓取第三方接口。关键是标出该流派里最核心的海克斯（按英雄专属排名/胜率）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .recommender import role_of

ROLE_CN = {
    "marksman": "射手", "mage": "法师", "fighter": "战士", "tank": "坦克",
    "assassin": "刺客", "support": "辅助",
}


def _aug_stats(ds, cid: int, aid: int) -> Dict[str, Any]:
    allstats = (ds.detail(cid).get("all") or {})
    st = allstats.get(str(aid)) or {}
    aug = ds.aug(aid) or {}
    return {
        "id": aid,
        "name": aug.get("name") or st.get("name") or f"海克斯 {aid}",
        "rarity": aug.get("rarity") or "gold",
        "wr": st.get("wr") if st.get("wr") is not None else aug.get("wr"),
        "pr": st.get("pr"),
        "n": st.get("n") or 0,
        "tier": st.get("tier") or aug.get("tier") or "-",
        "rank": st.get("rank"),
    }


def _items_for(ds, cid: int, aids: List[int]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()

    def add(iid: int, name: str = "") -> None:
        iid = int(iid or 0)
        if not iid or iid in seen:
            return
        it = ds.item(iid) or {}
        nm = name or it.get("name") or ""
        if not nm:
            return
        seen.add(iid)
        out.append({"id": iid, "name": nm})

    for it in (ds.core_build(cid).get("items") or []):
        add(int(it.get("id") or 0), str(it.get("name") or ""))
    for it in (ds.hero_build(cid).get("core") or []):
        add(int(it.get("id") or 0), str(it.get("name") or ""))
    links = [
        l for l in (ds.detail(cid).get("itemLinks") or [])
        if int(l.get("aug") or 0) in set(aids)
    ]
    links.sort(key=lambda l: ((l.get("d") or 0) * 0.6 + (l.get("wr") or 0) * 0.4), reverse=True)
    for l in links:
        add(int(l.get("item") or 0))
    return out


def build_playstyles(ds, cid: int, picked: Optional[List[int]] = None,
                     limit: int = 5) -> List[Dict[str, Any]]:
    champ = ds.champ(cid) or {}
    detail = ds.detail(cid) or {}
    picked_set = {int(x) for x in (picked or []) if int(x or 0)}
    role_cn = ROLE_CN.get(role_of(champ), "通用")
    rows: List[Dict[str, Any]] = []
    used_pairs = set()

    for pr in (detail.get("pairs") or []):
        aids = [int(x) for x in (pr.get("a") or []) if int(x or 0)]
        if len(aids) < 2:
            continue
        stats = [_aug_stats(ds, cid, a) for a in aids[:2]]
        if any(not s["name"] for s in stats):
            continue
        # 最关键海克斯：英雄专属排名越小越关键；没有 rank 时看胜率。
        def key_of(s: Dict[str, Any]):
            return (s["rank"] is None, s["rank"] or 999, -(s["wr"] or 0), -(s["n"] or 0))

        key_idx = min(range(len(stats)), key=lambda i: key_of(stats[i]))
        for i, s in enumerate(stats):
            s["key"] = i == key_idx
        items = _items_for(ds, cid, aids)
        key_name = stats[key_idx]["name"]
        other_name = stats[1 - key_idx]["name"] if len(stats) > 1 else key_name
        used_pairs.add(tuple(sorted(aids)))
        hit = bool(picked_set & set(aids))
        # 一个已选海克斯会同时出现在多条组合里，只在第一条命中的套路上标“已选”，
        # 避免整页都是“已选”徽章失去重点。
        mark_picked = hit and not any(r.get("picked") for r in rows)
        rows.append({
            "title": f"{key_name} · {other_name}",
            "key_id": stats[key_idx]["id"],
            "key_name": key_name,
            "augs": stats,
            "items": items[:6],
            "item_count": len(items),
            "wr": pr.get("wr"),
            "pr": pr.get("pr"),
            "n": pr.get("n"),
            "picked": mark_picked,
        })
        if len(rows) >= limit:
            break

    # 组合样本不足时，用英雄专属单海克斯补成“单核流派”。
    if len(rows) < limit:
        allstats = detail.get("all") or {}
        ranked = sorted(
            allstats.items(),
            key=lambda kv: ((kv[1].get("rank") is None), kv[1].get("rank") or 999,
                            -(kv[1].get("wr") or 0)),
        )
        for aid_s, _st in ranked:
            if len(rows) >= limit:
                break
            aid = int(aid_s)
            if any(aid in [x["id"] for x in r["augs"]] for r in rows):
                continue
            if any(tuple(sorted([aid])) == p for p in used_pairs):
                continue
            s = _aug_stats(ds, cid, aid)
            s["key"] = True
            items = _items_for(ds, cid, [aid])
            rows.append({
                "title": f"{role_cn}·{s['name']}",
                "key_id": aid,
                "key_name": s["name"],
                "augs": [s],
                "items": items[:6],
                "item_count": len(items),
                "wr": s["wr"], "pr": None, "n": s["n"],
                "picked": aid in picked_set,
            })
    return rows[:limit]


def champion_augments(ds, cid: int, limit: int = 8) -> List[Dict[str, Any]]:
    allstats = (ds.detail(cid).get("all") or {})
    rows = []
    for aid_s, st in allstats.items():
        aid = int(aid_s)
        s = _aug_stats(ds, cid, aid)
        if s["wr"] is None and not s["n"]:
            continue
        rows.append(s)
    rows.sort(key=lambda s: ((s.get("rank") is None), s.get("rank") or 999,
                             -(s.get("wr") or 0), -(s.get("n") or 0)))
    if rows:
        return rows[:limit]
    out = []
    for a in ds.top_augments(cid, None, limit):
        aug = a.get("augment") or a
        row = dict(aug)
        row.setdefault("name", a.get("name"))
        row.setdefault("key", len(out) == 0)
        out.append(row)
    return out[:limit]
