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
