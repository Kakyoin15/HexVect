"""离线数据包构建脚本（开发期运行一次，产物提交到 app/data/）。

数据来源（均可配置，见 core/config.py 的 data_sources）：
  1. Riot 官方 Data Dragon  —— 英雄中文名/称号/定位/攻击距离、装备中文名与价格标签
     https://ddragon.leagueoflegends.com/cdn/<ver>/data/zh_CN/champion.json
  2. veyra-assist 公开统计目录 —— 海克斯 234 条与英雄 173 条的大乱斗胜率/选取率/分轮/组合
     https://veyra-assist.com/data/current.json  （含版本指针与数据日期）
  3. 大乱斗专属平衡调整 —— 官方与第三方均未提供可机器读取的公开接口，故单独维护
     balance.json（带 source/verified 标记），UI 上会明确标注来源状态。

用法： python tools/build_dataset.py
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "app" / "data"
UA = {"User-Agent": "HaiDouAssistant/0.1 (dataset builder)"}
TIMEOUT = 25

RARITY_CN = {"kSilver": "silver", "kGold": "gold", "kPrismatic": "prismatic"}


def get_json(url: str, retries: int = 3):
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers=UA, timeout=TIMEOUT)
            if r.status_code == 200:
                return r.json()
            last = RuntimeError(f"{r.status_code} {url}")
        except Exception as exc:  # noqa: BLE001
            last = exc
        time.sleep(0.6 * (i + 1))
    raise last  # type: ignore[misc]


def tier_of(delta: float, pool: list[float]) -> str:
    """按 winRateDelta 在该稀有度池内的百分位分档，避免不同稀有度混排。"""
    if not pool:
        return "B"
    better = sum(1 for x in pool if x > delta)
    pct = better / len(pool)
    if pct <= 0.12:
        return "S"
    if pct <= 0.34:
        return "A"
    if pct <= 0.66:
        return "B"
    if pct <= 0.88:
        return "C"
    return "D"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    meta_path = OUT / "meta.json"
    old_meta: dict = {}
    try:
        if meta_path.exists():
            old_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        old_meta = {}

    print("[1/5] 官方 Data Dragon 版本与英雄/装备…")
    versions = get_json("https://ddragon.leagueoflegends.com/api/versions.json")
    ver = versions[0]
    dd_champ = get_json(f"https://ddragon.leagueoflegends.com/cdn/{ver}/data/zh_CN/champion.json")["data"]
    dd_item = get_json(f"https://ddragon.leagueoflegends.com/cdn/{ver}/data/zh_CN/item.json")["data"]
    print(f"      patch={ver}  champions={len(dd_champ)}  items={len(dd_item)}")

    print("[2/5] 统计源指针与总表…")
    cur = get_json("https://veyra-assist.com/data/current.json")
    base = "https://veyra-assist.com" + cur["base"]
    v_heroes = get_json(base + "heroes/index.json")
    v_augs = get_json(base + "augments/index.json")
    print(f"      stat patch={cur.get('patch')}  dataDate={cur.get('dataDate')}  heroes={len(v_heroes)}  augments={len(v_augs)}")

    # ---------- 英雄 ----------
    by_id = {int(h["id"]): h for h in v_heroes}
    champions = []
    for key, c in dd_champ.items():
        cid = int(c["key"])
        stat = by_id.get(cid)
        atk_range = c.get("stats", {}).get("attackrange", 0)
        # 中文 Data Dragon 的 name 字段实际是「称号」，title 才是英雄名，这里纠正成
        # name=英雄名 / title=称号；统计源有中文名时以统计源为准。
        disp_name = (stat or {}).get("name") or c.get("title") or c["name"]
        disp_title = (stat or {}).get("title") or (c["name"] if c.get("title") else "")
        champions.append(
            {
                "id": cid,
                "alias": c["id"],
                "name": disp_name,
                "title": disp_title,
                "tags": c.get("tags", []),
                "partype": c.get("partype", ""),
                "rangeType": "ranged" if atk_range >= 300 else "melee",
                "attackRange": atk_range,
                "tier": (stat or {}).get("tier"),
                "rank": (stat or {}).get("rank"),
                "wr": (stat or {}).get("winRate"),
                "pr": (stat or {}).get("pickRate"),
                "n": (stat or {}).get("sampleCount"),
            }
        )
    # 统计源里存在、但 Data Dragon 尚未命中的英雄（新英雄）补位
    known = {c["id"] for c in champions}
    for h in v_heroes:
        if int(h["id"]) not in known:
            champions.append(
                {
                    "id": int(h["id"]), "alias": "", "name": h["name"], "title": h.get("title", ""),
                    "tags": [], "partype": "", "rangeType": "melee", "attackRange": 0,
                    "tier": h.get("tier"), "rank": h.get("rank"), "wr": h.get("winRate"),
                    "pr": h.get("pickRate"), "n": h.get("sampleCount"),
                }
            )
    champions.sort(key=lambda c: (c["rank"] is None, c["rank"] or 9999, c["name"]))
    for i, c in enumerate(champions):
        c["order"] = i

    # ---------- 海克斯 ----------
    pools: dict[str, list[float]] = {}
    for a in v_augs:
        if a.get("winRateDelta") is None:
            continue
        pools.setdefault(RARITY_CN.get(a["rarity"], "gold"), []).append(float(a["winRateDelta"]))
    augments = []
    for a in v_augs:
        name = a.get("name") or ""
        if not name or not any("\u4e00" <= ch <= "\u9fff" for ch in name):
            continue  # 未本地化占位条目
        rarity = RARITY_CN.get(a["rarity"], "gold")
        delta = a.get("winRateDelta")
        augments.append(
            {
                "id": int(a["id"]),
                "name": name,
                "rarity": rarity,
                "desc": a.get("description", ""),
                "n": a.get("sampleCount"),
                "wr": a.get("winRate"),
                "delta": delta,
                "heroCount": a.get("heroCount"),
                "posHero": a.get("positiveHeroCount"),
                "bestHero": a.get("bestHeroId"),
                "worstHero": a.get("worstHeroId"),
                "stageSamples": a.get("stageSampleCounts"),
                "tier": tier_of(float(delta), pools.get(rarity, [])) if delta is not None else "B",
            }
        )
    augments.sort(key=lambda a: a["name"])

    # ---------- 海克斯图标（转 96px PNG 后打进离线包） ----------
    print(f"[2.5/5] 下载 {len(v_augs)} 个海克斯图标…")
    icon_dir = OUT / "aug_icons"
    icon_dir.mkdir(exist_ok=True)
    icon_paths = {int(a["id"]): a.get("icon") for a in v_augs}
    icon_ok: dict[int, str] = {}

    def fetch_icon(aid: int):
        rel = icon_paths.get(aid)
        if not rel:
            return aid, None
        dest = icon_dir / f"{aid}.png"
        if dest.exists() and dest.stat().st_size > 200:
            return aid, f"aug_icons/{aid}.png"
        try:
            r = requests.get(base + rel, headers=UA, timeout=TIMEOUT)
            if r.status_code != 200 or not r.content:
                return aid, None
            import io

            from PIL import Image

            im = Image.open(io.BytesIO(r.content)).convert("RGBA")
            im = im.resize((96, 96), Image.LANCZOS)
            im.save(dest, "PNG", optimize=True)
            return aid, f"aug_icons/{aid}.png"
        except Exception:  # noqa: BLE001
            return aid, None

    with ThreadPoolExecutor(max_workers=10) as pool:
        for aid, rel in pool.map(fetch_icon, [int(a["id"]) for a in v_augs]):
            if rel:
                icon_ok[aid] = rel
    for a in augments:
        a["icon"] = icon_ok.get(a["id"])
    print(f"      图标成功 {len(icon_ok)}/{len(v_augs)}")

    # ---------- 英雄详情（分轮 / 组合 / 海克斯-装备） ----------
    print(f"[3/5] 拉取 {len(v_heroes)} 个英雄详情…")

    def fetch_detail(hid: int):
        try:
            return hid, get_json(f"{base}heroes/{hid}.json")
        except Exception as exc:  # noqa: BLE001
            print(f"      ! hero {hid}: {exc}")
            return hid, None

    details: dict[str, dict] = {}
    items_seen: dict[str, dict] = {}
    stage_acc: dict[int, dict[int, list[float]]] = {1: {}, 2: {}, 3: {}, 4: {}}

    def compact(rows):
        out = {}
        for r in rows or []:
            out[int(r["id"])] = {
                "wr": r.get("winRate"), "pr": r.get("pickRate"), "n": r.get("sampleCount"),
                "rank": r.get("rank"), "tier": r.get("tier"),
            }
        return out

    with ThreadPoolExecutor(max_workers=8) as pool:
        for hid, raw in pool.map(fetch_detail, [int(h["id"]) for h in v_heroes]):
            if not raw:
                continue
            stages = {}
            for s in ("1", "2", "3", "4"):
                rows = raw.get("stages", {}).get(s) or []
                stages[s] = compact(rows)
                acc = stage_acc[int(s)]
                for r in rows:
                    if r.get("winRate") is None or not r.get("sampleCount"):
                        continue
                    acc.setdefault(int(r["id"]), []).append((float(r["winRate"]), int(r["sampleCount"])))
            details[str(hid)] = {
                "all": compact(raw.get("all")),
                "stages": stages,
                "pairs": [
                    {
                        "a": [int(x) for x in p.get("augmentIds", [])],
                        "wr": p.get("winRate"), "pr": p.get("pickRate"), "n": p.get("sampleCount"),
                    }
                    for p in (raw.get("pairs") or [])
                ],
                "itemLinks": [
                    {
                        "aug": int(p["augmentId"]), "item": int(p["itemId"]), "wr": p.get("winRate"),
                        "pr": p.get("pickRate"), "n": p.get("sampleCount"), "d": p.get("synergyDelta"),
                    }
                    for p in (raw.get("itemLinks") or [])
                ],
            }
            for iid, meta in (raw.get("items") or {}).items():
                items_seen[str(iid)] = {"name": meta.get("name", "")}

    # 海克斯分轮加权收益（跨英雄，按样本量加权）
    aug_by_id = {a["id"]: a for a in augments}
    for sid, acc in stage_acc.items():
        for aid, vals in acc.items():
            if aid not in aug_by_id or not vals:
                continue
            tot = sum(v[1] for v in vals)
            if tot <= 0:
                continue
            wr = sum(v[0] * v[1] for v in vals) / tot
            aug_by_id[aid].setdefault("stages", {})[str(sid)] = {"wr": round(wr, 5), "n": tot}

    # ---------- 装备 ----------
    print("[4/5] 合并装备字典…")
    items = {}
    for iid, d in dd_item.items():  # 官方全量装备（含模式专属装备），用于名称/图标/分类兜底
        tags = d.get("tags", [])
        total = (d.get("gold") or {}).get("total")
        items[iid] = {
            "name": d.get("name", iid),
            "total": total,
            "tags": tags,
            "boots": "Boots" in tags,
            "starter": bool(total is not None and total <= 1100 and "Boots" not in tags and "Consumable" not in tags),
            "official": True,
        }
    for iid, meta in items_seen.items():
        d = dd_item.get(iid) or {}
        tags = d.get("tags", [])
        total = (d.get("gold") or {}).get("total")
        items[iid] = {
            "name": meta.get("name") or d.get("name", iid),
            "total": total,
            "tags": tags,
            "boots": "Boots" in tags,
            "starter": bool(total is not None and total <= 1100 and "Boots" not in tags and "Consumable" not in tags),
        }

    # ---------- 出装结构画像（按 itemLinks 样本加权，用于区分 AD/AP 混合定位）----------
    AD_TAGS = {"CriticalStrike", "AttackSpeed", "LifeSteal", "ArmorPenetration"}
    AP_TAGS = {"SpellDamage"}
    TANK_TAGS = {"Health", "Armor", "SpellBlock"}
    SUP_TAGS = {"GoldPer", "Aura", "HealAndShieldPower"}
    tag_map = {}
    for iid, d in dd_item.items():
        tg = set(d.get("tags", []))
        kind = []
        if tg & AD_TAGS:
            kind.append("ad")
        if tg & AP_TAGS:
            kind.append("ap")
        if tg & TANK_TAGS:
            kind.append("tank")
        if tg & SUP_TAGS:
            kind.append("sup")
        tag_map[iid] = kind
    for c in champions:
        det = details.get(str(c["id"])) or {}
        acc = {"ad": 0.0, "ap": 0.0, "tank": 0.0, "sup": 0.0}
        tot = 0.0
        for link in det.get("itemLinks", []):
            n = float(link.get("n") or 0)
            if n <= 0:
                continue
            tot += n
            for kind in tag_map.get(str(link["item"]), []):
                acc[kind] += n
        if tot > 0:
            c["profile"] = {k: round(v / tot, 3) for k, v in acc.items()}
        else:
            c["profile"] = None

    # ---------- 输出 ----------
    def dump(name: str, obj) -> None:
        p = OUT / name
        p.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"      {name:24s} {p.stat().st_size/1024:8.1f} KB")

    # 国服公告使用 26.x 版本号（如 26.24），而 Riot Data Dragon / 第三方统计源用 16.x；
    # 两者是同一补丁，meta.patch 保持国服命名，避免界面显示不同步。
    raw_patch = str(cur.get("patch") or ver)
    cn_patch = "26." + raw_patch.split(".", 1)[1] if raw_patch.startswith("16.") else raw_patch
    sources = [
        s for s in (old_meta.get("sources") or [])
        if isinstance(s, dict) and "veyra" not in str(s.get("name") or "").lower()
    ]
    if not sources:
        sources = [
            {"name": "Riot Data Dragon（官方）", "url": "https://ddragon.leagueoflegends.com/", "usage": "英雄中文名/称号/定位/攻击距离、装备中文名与价格标签"},
        ]
    sources.append({
        "name": "veyra-assist 公开统计目录（第三方）",
        "url": "https://veyra-assist.com/",
        "usage": "海克斯与英雄的大乱斗胜率/选取率/分轮/组合样本；仅作参考统计，非官方数据",
    })
    meta = {
        "patch": cn_patch,
        "statPatch": raw_patch,
        "ddragon": ver,
        "dataDate": cur.get("dataDate"),
        "builtAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "sources": sources,
        "disclaimer": old_meta.get("disclaimer") or "数据为第三方公开统计的离线快照，仅用于趋势参考。非 Riot 官方数据，不保证准确性。",
        "counts": {"champions": len(champions), "augments": len(augments), "heroDetails": len(details), "items": len(items)},
        "aramkit": old_meta.get("aramkit") or {
            "note": "仅用公开评级页交叉核对；/api/ 在 robots.txt 中为 Disallow，未抓取。",
            "url": "https://aramkit.cn/zh-CN",
        },
    }

    print("[5/5] 写出数据包…")
    dump("champions.json", champions)
    dump("augments.json", augments)
    dump("hero_details.json", details)
    dump("items.json", items)
    dump("meta.json", meta)
    print("完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
