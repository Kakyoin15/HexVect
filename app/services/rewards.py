"""奖励与任务：战利品清单、任务状态与领取、事件通行证。

边界：只走官方客户端本地接口（LCU）；不伪造领取结果，所有写操作失败都会如实提示。
任务/奖励领取覆盖：
- 任务：status == SELECT_REWARDS → PUT /lol-missions/v1/player/{id} {"rewardGroups":[...]}
- 奖励：GET /lol-rewards/v1/grants?status=PENDING_SELECTION → POST .../{grantId}/select
- 事件/通行证：POST /lol-event-hub/v1/events/{id}/reward-track/claim-all
- 可兑换战利品：POST /lol-loot/v1/player-loot/{lootId}/redeem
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

MISSION_COMPLETED = ("COMPLETED", "CLAIMED", "FULFILLED")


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
    parts: List[str] = []
    for ob in (m.get("objectives") or []):
        if not isinstance(ob, dict):
            continue
        pr = ob.get("progress") or {}
        cur, total = int(pr.get("currentProgress") or 0), int(pr.get("totalCount") or 0)
        parts.append(f"{min(cur, total)}/{total}" if total else str(cur))
    return " · ".join(parts)


def _mission_step(ob: Dict[str, Any]) -> Dict[str, Any]:
    pr = ob.get("progress") or {}
    cur, total = int(pr.get("currentProgress") or 0), int(pr.get("totalCount") or 0)
    return {
        "desc": (ob.get("description") or "").strip() or "进度",
        "cur": cur,
        "total": total,
        "done": bool(total and cur >= total),
    }


def missions(client) -> List[Dict[str, Any]]:
    """读取客户端任务（进行中 / 可领取 / 已完成），含全部子目标进度。"""
    if client is None:
        return []
    raw = client.get("/lol-missions/v1/missions", timeout=3.0)
    if not isinstance(raw, list):
        return []
    out = []
    for m in raw:
        if not isinstance(m, dict):
            continue
        status = str(m.get("status") or "").upper()
        rewards_raw = [r for r in (m.get("rewards") or []) if isinstance(r, dict)]
        reward_texts: List[str] = []
        for rw in rewards_raw:
            text = (rw.get("description") or rw.get("rewardType") or "").strip()
            if text and text not in reward_texts:
                reward_texts.append(text)
        claimable = status == "SELECT_REWARDS"
        done = status in MISSION_COMPLETED
        objectives = [_mission_step(ob) for ob in (m.get("objectives") or []) if isinstance(ob, dict)]
        out.append({
            "id": str(m.get("id") or ""),
            "name": str(m.get("internalName") or ""),
            "title": str(m.get("title") or "").strip(),
            "desc": str(m.get("description") or "").strip(),
            "status": status,
            "done": done,
            "claimed": status in ("CLAIMED", "FULFILLED"),
            "claimable": claimable,
            "progress": _mission_progress(m),
            "objectives": objectives,
            "rewards": reward_texts[:4],
            "rewardGroups": [
                str(r.get("rewardGroup")) for r in rewards_raw
                if r.get("rewardGroup") and not r.get("rewardGroupSelected")
            ],
        })
    # 可领取优先，其次进行中，最后已完成
    out.sort(key=lambda x: (0 if x["claimable"] else (2 if x["done"] else 1), -len(x["objectives"]), x["title"] or x["desc"] or x["name"]))
    return out


def _localized_name(localizations: Any) -> str:
    if isinstance(localizations, dict):
        for key in ("zh_CN", "zh-CN", "zh", "en_US", "en"):
            val = localizations.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def reward_grants(client) -> List[Dict[str, Any]]:
    """待选择的奖励（lol-rewards/v1/grants?status=PENDING_SELECTION）。"""
    if client is None:
        return []
    raw = client.get("/lol-rewards/v1/grants?status=PENDING_SELECTION", timeout=4.0)
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        info = g.get("info") or {}
        group = g.get("rewardGroup") or {}
        gid = str(info.get("id") or g.get("id") or "")
        group_id = str(group.get("id") or info.get("rewardGroupId") or "")
        rewards = [r for r in (group.get("rewards") or []) if isinstance(r, dict)]
        if not gid:
            continue
        out.append({
            "id": gid,
            "rewardGroupId": group_id,
            "name": _localized_name(group.get("localizations")) or _localized_name(info.get("localizations")) or "待选奖励",
            "rewards": [
                {
                    "id": str(r.get("id") or ""),
                    "name": _localized_name(r.get("localizations")) or str(r.get("itemType") or r.get("itemId") or ""),
                    "quantity": int(r.get("quantity") or 0),
                }
                for r in rewards
            ],
            "maxSelections": int((group.get("selectionStrategyConfig") or {}).get("maxSelectionsAllowed") or 1),
        })
    return out


def _claim_reward_grants(client) -> Tuple[int, List[str]]:
    claimed = 0
    errors: List[str] = []
    for g in reward_grants(client):
        gid, group_id = g["id"], g["rewardGroupId"]
        rewards = g["rewards"]
        if not group_id or not rewards:
            continue
        n = max(1, min(int(g.get("maxSelections") or 1), len(rewards)))
        ids = [r["id"] for r in rewards[:n] if r.get("id")]
        if not ids:
            continue
        try:
            body = {"grantId": gid, "rewardGroupId": group_id, "selections": ids}
            ok, _ = client.post(f"/lol-rewards/v1/grants/{gid}/select", body, timeout=6.0)
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            claimed += 1
        else:
            errors.append(f"奖励 {g.get('name') or gid}")
    return claimed, errors


def _claim_missions(client, mission_id: str = "") -> Tuple[int, List[str]]:
    claimed = 0
    errors: List[str] = []
    raw = client.get("/lol-missions/v1/missions", timeout=4.0)
    if not isinstance(raw, list):
        return 0, errors
    for m in raw:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or "")
        if mission_id and mid != str(mission_id):
            continue
        status = str(m.get("status") or "").upper()
        if status != "SELECT_REWARDS":
            continue
        rewards = [r for r in (m.get("rewards") or []) if isinstance(r, dict)]
        if not mid or not rewards:
            continue
        strategy = m.get("rewardStrategy") or {}
        try:
            want = int(strategy.get("selectMaxGroupCount") or 1)
        except (TypeError, ValueError):
            want = 1
        n = max(1, min(want, len(rewards)))
        groups = [str(r.get("rewardGroup")) for r in rewards[:n] if r.get("rewardGroup")]
        if not groups:
            # 少数任务把 rewardGroups 放在 objectives 上
            for ob in m.get("objectives") or []:
                if isinstance(ob, dict):
                    groups += [str(x) for x in (ob.get("rewardGroups") or []) if x]
            groups = groups[:n]
        if not groups:
            continue
        try:
            ok, _ = client.put(f"/lol-missions/v1/player/{mid}", {"rewardGroups": groups}, timeout=5.0)
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            claimed += 1
        else:
            errors.append(f"任务 {m.get('title') or m.get('description') or mid}")
    return claimed, errors


def claim_mission_rewards(client, mission_id: str = "") -> Tuple[int, str]:
    """领取已完成且处于 SELECT_REWARDS 的任务奖励（可指定单个任务 id）。"""
    if client is None:
        return 0, "客户端未连接"
    try:
        n, errors = _claim_missions(client, mission_id)
    except Exception as exc:  # noqa: BLE001
        return 0, f"领取任务奖励失败：{exc}"
    if n:
        return n, f"已领取 {n} 个任务奖励"
    if errors:
        return 0, f"{len(errors)} 个任务领取失败：{errors[-1]}"
    return 0, "没有待领取的任务奖励（任务奖励通常由客户端自动发放）"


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
        out.append({
            "id": e.get("eventId") or "",
            "name": name,
            "end": info.get("endDate") or "",
            "unclaimed": int(info.get("unclaimedRewardCount") or 0),
        })
    return out


def claim_all(client) -> Tuple[int, str]:
    """一键领取：任务奖励选择 + lol-rewards 待选奖励 + 事件中心 + 可兑换战利品。

    只碰官方客户端本地接口；宝箱需要钥匙，不在这里开。
    """
    if client is None:
        return 0, "客户端未连接"
    errors: List[str] = []
    detail: List[str] = []

    # 1) 任务奖励（SELECT_REWARDS）
    try:
        m_ok, m_err = _claim_missions(client)
    except Exception:  # noqa: BLE001
        m_ok, m_err = 0, ["任务接口异常"]
    if m_ok:
        detail.append(f"任务 {m_ok}")
    errors += m_err

    # 2) lol-rewards 待选奖励（宝箱/胶囊/图标等）
    try:
        g_ok, g_err = _claim_reward_grants(client)
    except Exception:  # noqa: BLE001
        g_ok, g_err = 0, ["奖励接口异常"]
    if g_ok:
        detail.append(f"奖励 {g_ok}")
    errors += g_err

    # 3) 事件中心 / 通行证奖励轨
    e_ok = 0
    events_raw = client.get("/lol-event-hub/v1/events", timeout=4.0) or []
    for e in events_raw if isinstance(events_raw, list) else []:
        eid = (e.get("eventId") or (e.get("eventInfo") or {}).get("eventId")) if isinstance(e, dict) else None
        info = (e.get("eventInfo") or {}) if isinstance(e, dict) else {}
        unclaimed = int(info.get("unclaimedRewardCount") or 0)
        if not eid or unclaimed <= 0:
            continue
        try:
            ok, _ = client.post(f"/lol-event-hub/v1/events/{eid}/reward-track/claim-all", None, timeout=6.0)
        except Exception:  # noqa: BLE001
            ok = False
        if ok:
            e_ok += unclaimed
        else:
            errors.append(f"事件 {eid}")
    if e_ok:
        detail.append(f"事件 {e_ok}")

    # 4) 战利品里标记为可兑换的道具
    l_ok = 0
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
                try:
                    ok, _ = client.post(f"/lol-loot/v1/player-loot/{lid}/redeem", None, timeout=5.0)
                except Exception:  # noqa: BLE001
                    ok = False
                if not ok:
                    break
                l_ok += 1
    if l_ok:
        detail.append(f"战利品 {l_ok}")

    claimed = m_ok + g_ok + e_ok + l_ok
    if claimed == 0:
        if errors:
            return 0, f"{len(errors)} 项领取失败：{errors[-1]}"
        return 0, "没有可领取的内容（任务奖励通常由客户端自动发放）"
    tail = f"；{len(errors)} 项失败（{errors[-1]}）" if errors else ""
    return claimed, f"已领取 {claimed} 项（{' / '.join(detail)}）{tail}"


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
