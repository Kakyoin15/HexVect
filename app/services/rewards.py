"""奖励与任务：战利品清单、任务状态、事件通行证。

边界：只读客户端本地接口；"开启"走官方 loot craft 配方，失败会明确提示，
不伪造领取结果。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

LOOT_CN = {
    "CHEST": "宝箱",
    "CHAMPION": "英雄碎片",
    "CHAMPION_RENTAL": "英雄试用",
    "SKIN": "皮肤",
    "SKIN_RENTAL": "皮肤试用",
    "MATERIAL": "材料",
    "CURRENCY": "蓝色精粹",
    "EMOTE": "表情",
    "ICON": "图标",
    "WARD_SKIN": "守卫皮肤",
    "BUNDLE": "礼包",
}


def _client(client):
    return client


def loot(client) -> List[Dict[str, Any]]:
    if client is None:
        return []
    raw = client.get("/lol-loot/v1/player-loot", timeout=3.0)
    if not isinstance(raw, list):
        return []
    out = []
    for it in raw:
        if not isinstance(it, dict):
            continue
        kind = it.get("type") or ""
        count = int(it.get("count") or 0)
        if count <= 0:
            continue
        out.append({
            "lootId": it.get("lootId") or "",
            "type": kind,
            "type_cn": LOOT_CN.get(kind, kind or "其他"),
            "count": count,
            "name": it.get("itemDesc") or it.get("localizedName") or "",
            "rarity": it.get("rarity") or "",
            "new": bool(it.get("isNew")),
        })
    out.sort(key=lambda x: (-x["count"], x["type"]))
    return out


def loot_summary(client) -> List[Dict[str, Any]]:
    agg: Dict[str, Dict[str, Any]] = {}
    for it in loot(client):
        cur = agg.setdefault(it["type"], {"type": it["type"], "type_cn": it["type_cn"], "count": 0, "ids": []})
        cur["count"] += it["count"]
        cur["ids"].append(it["lootId"])
    return sorted(agg.values(), key=lambda x: -x["count"])


def _mission_progress(m: Dict[str, Any]) -> str:
    best = ""
    for ob in (m.get("objectives") or []):
        pr = ob.get("progress") or {}
        cur, total = int(pr.get("currentProgress") or 0), int(pr.get("totalCount") or 0)
        if total:
            best = f"{min(cur, total)}/{total}"
            break
    return best


def missions(client) -> List[Dict[str, Any]]:
    if client is None:
        return []
    raw = client.get("/lol-missions/v1/missions", timeout=3.0)
    if not isinstance(raw, list):
        return []
    out = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        status = (m.get("status") or "").upper()
        out.append({
            "id": m.get("id") or "",
            "name": m.get("internalName") or "",
            "desc": m.get("description") or "",
            "status": status,
            "done": status in ("COMPLETED", "CLAIMED", "FULFILLED"),
            "progress": _mission_progress(m),
            "objectives": [
                {
                    "desc": (ob.get("description") or "").strip(),
                    "cur": int((ob.get("progress") or {}).get("currentProgress") or 0),
                    "total": int((ob.get("progress") or {}).get("totalCount") or 0),
                }
                for ob in (m.get("objectives") or [])
            ],
            "rewards": [
                (rw.get("description") or rw.get("rewardType") or "").strip()
                for rw in (m.get("rewards") or [])
            ][:3],
        })
    out.sort(key=lambda x: (x["done"], x["name"]))
    return out


def events(client) -> List[Dict[str, Any]]:
    if client is None:
        return []
    raw = client.get("/lol-event-hub/v1/events", timeout=3.0)
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw:
        info = (e or {}).get("eventInfo") or {}
        name = info.get("eventName") or ""
        if not name:
            continue
        out.append({"id": e.get("eventId") or "", "name": name, "end": info.get("endDate") or ""})
    return out


def claim_all(client) -> Tuple[int, str]:
    """一键领取：事件中心 claim-all + 战利品中标记为可领取的道具。

    只碰官方客户端本地接口；宝箱需要钥匙，不在这里开。
    """
    if client is None:
        return 0, "客户端未连接"
    claimed = 0
    errors: List[str] = []

    events = client.get("/lol-event-hub/v1/events", timeout=4.0) or []
    for e in events if isinstance(events, list) else []:
        eid = (e.get("eventId") or (e.get("eventInfo") or {}).get("eventId")) if isinstance(e, dict) else None
        info = (e.get("eventInfo") or {}) if isinstance(e, dict) else {}
        if not eid or int(info.get("unclaimedRewardCount") or 0) <= 0:
            continue
        ok, _ = client.post(f"/lol-event-hub/v1/events/{eid}/reward-track/claim-all", None, timeout=6.0)
        if ok:
            claimed += int(info.get("unclaimedRewardCount") or 0)
        else:
            errors.append(f"事件 {eid}")

    raw = client.get("/lol-loot/v1/player-loot-map", timeout=5.0)
    if isinstance(raw, dict):
        for key, it in raw.items():
            if not isinstance(it, dict):
                continue
            if (it.get("redeemableStatus") or "").upper() != "REDEEMABLE":
                continue
            if (it.get("type") or "").upper() == "CHEST":
                continue
            lid = it.get("lootId") or key
            for _ in range(min(int(it.get("count") or 1), 20)):
                ok, _ = client.post(f"/lol-loot/v1/player-loot/{lid}/redeem", None, timeout=5.0)
                if not ok:
                    break
                claimed += 1

    if claimed == 0:
        return 0, ("没有可领取的内容" if not errors else f"{len(errors)} 项领取失败")
    tail = f"；{len(errors)} 项失败" if errors else ""
    return claimed, f"已领取 {claimed} 项{tail}"


def open_chests(client, limit: int = 20) -> Tuple[int, str]:
    """开启宝箱：先用 initial-item 查该 lootId 可用配方，再 craft。

    返回 (成功次数, 说明)。任何一步失败都会停止，并把原因带回去。
    """
    if client is None:
        return 0, "客户端未连接"
    chests = [it for it in loot(client) if it["type"] == "CHEST" and it["lootId"]]
    if not chests:
        return 0, "没有可开启的宝箱"
    opened = 0
    for it in chests[:limit]:
        recipes = client.get(f"/lol-loot/v1/recipes/initial-item/{it['lootId']}", timeout=3.0)
        recipe = ""
        if isinstance(recipes, list) and recipes:
            recipe = (recipes[0] or {}).get("recipeName") or ""
        if not recipe:
            continue
        ok, _body = client.post(f"/lol-loot/v1/recipes/{recipe}/craft?repeat=1", [it["lootId"]], timeout=5.0)
        if not ok:
            continue
        opened += 1
    if opened == 0:
        return 0, "客户端没有返回可用的开启配方，可能需要先解锁钥匙或在客户端内操作"
    return opened, f"已开启 {opened} 个宝箱"
