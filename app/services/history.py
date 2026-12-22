"""本地战绩库 + 隐藏分估算 + 第三方隐藏分查询适配层。

说明：国服没有公开的「海克斯大乱斗隐藏分」官方接口。这里做两件事：
1. 用本机记录的真实对局（LCU 能拿到的部分）+ 统计源胜率，给出一个本地估算分（明确标注「本地估算」）。
2. 预留第三方查询适配层：用户填入获授权的接口地址/令牌后才可用；未配置时如实提示，
   不内置任何抓取逻辑（aramkit.cn 的 /api/ 在 robots.txt 中为 Disallow，不做爬取）。
"""
from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from ..core import paths
from .dataset import Dataset, get_dataset

TIERS = [
    (0, "黑铁", "#6B7280"),
    (900, "青铜", "#A0714A"),
    (1100, "白银", "#9AA6B2"),
    (1250, "黄金", "#E0A93B"),
    (1400, "铂金", "#38BDF8"),
    (1550, "翡翠", "#34D399"),
    (1700, "钻石", "#818CF8"),
    (1850, "大师", "#C084FC"),
    (2000, "宗师", "#F472B6"),
    (2150, "王者", "#E4572E"),
]


def tier_of(rating: float) -> tuple[str, str]:
    name, color = TIERS[0][1], TIERS[0][2]
    for lo, nm, col in TIERS:
        if rating >= lo:
            name, color = nm, col
    return name, color


def player_score(p: Dict[str, Any]) -> int:
    """综合评分：伤害为主，击杀/助攻加权，死亡扣分。用于标 MVP / SVP。"""
    return (int(p.get("damage") or 0)
            + 900 * (int(p.get("kills") or 0) + int(p.get("assists") or 0))
            - 150 * int(p.get("deaths") or 0))


@dataclass
class MatchRecord:
    id: str
    ts: float
    champion_id: int
    win: bool
    kills: int
    deaths: int
    assists: int
    duration: int
    augments: List[int] = field(default_factory=list)
    items: List[int] = field(default_factory=list)
    damage: int = 0
    taken: int = 0
    healing: int = 0
    team: List[Dict[str, Any]] = field(default_factory=list)
    # 完整十人数据（来自结算接口）：name/tag/champion/team/win/kills/deaths/assists/
    # damage/taken/gold/cs/items/augments/puuid
    players: List[Dict[str, Any]] = field(default_factory=list)
    demo: bool = False
    me_puuid: str = ""
    rating: Optional[float] = None

    @property
    def kda(self) -> float:
        return (self.kills + self.assists) / max(1, self.deaths)

    def dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["kda"] = round(self.kda, 2)
        return d


def is_mvp_record(rec: MatchRecord, my_puuid: str = "") -> bool:
    """该局记录里的本人是否是胜方综合评分最高者（首页最近战绩标 MVP 用）。"""
    players = rec.players or []
    if len(players) < 3:
        return False
    puuid = (rec.me_puuid or my_puuid or "").strip()
    me = next((p for p in players if puuid and p.get("puuid") == puuid), None)
    if me is None:
        me = next((p for p in players if int(p.get("team") or 0) == 1
                   and int(p.get("champion") or 0) == int(rec.champion_id or 0)), None)
    winners = [p for p in players if int(p.get("team") or 0) == (1 if rec.win else 2)]
    if me is None or not winners:
        return False
    best = max(winners, key=player_score)
    return bool(me.get("puuid") and me.get("puuid") == best.get("puuid"))


class HistoryStore:
    def __init__(self, ds: Optional[Dataset] = None) -> None:
        self.ds = ds or get_dataset()
        self.records: List[MatchRecord] = []
        self.players: Dict[str, Dict[str, Any]] = {}
        self._profiles_cache: Dict[str, Dict[str, Any]] = {}
        self.load()
        # 不再给所有用户预置演示战绩：没有客户端时战绩页应保持空态，
        # 连上客户端后由 session._import_history() 自动拉最近 20 局。
        if any(getattr(r, "demo", False) for r in self.records):
            self.records = [r for r in self.records if not getattr(r, "demo", False)]
            self.save()

    # ---------------- 持久化
    def load(self) -> None:
        p = paths.history_path()
        if not p.exists():
            return
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return
        self.records = [MatchRecord(**r) for r in raw.get("records", []) if isinstance(r, dict)]
        # 旧记录里 playerAugment1..6 可能写成 0：清掉 0 占位，避免详情页拿 0 去查图标显示一排空六边形
        for rec in self.records:
            rec.augments = [int(a) for a in (rec.augments or []) if int(a or 0) > 0]
        self.players = raw.get("players", {})

    def save(self) -> None:
        try:
            payload = {
                "records": [r.dict() for r in self.records[:800]],
                "players": self.players,
                "savedAt": time.time(),
            }
            for r in payload["records"]:
                r.pop("kda", None)
            paths.history_path().write_text(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
            )
        except Exception:  # noqa: BLE001
            pass

    def add(self, rec: MatchRecord) -> None:
        self.records.insert(0, rec)
        self._profiles_cache = {}
        self.save()

    def add_many(self, recs: List[MatchRecord]) -> int:
        if not recs:
            return 0
        have = {r.id for r in self.records}
        fresh = [r for r in recs if r.id and r.id not in have]
        if not fresh:
            return 0
        self.records = sorted(self.records + fresh, key=lambda r: r.ts, reverse=True)
        self._profiles_cache = {}
        self.save()
        return len(fresh)

    def replace(self, rec: MatchRecord) -> None:
        for i, r in enumerate(self.records):
            if r.id == rec.id:
                self.records[i] = rec
                break
        else:
            self.records.insert(0, rec)
        self._profiles_cache = {}
        self.save()

    def drop_demo(self) -> None:
        """有真实对局后清掉演示数据，避免混在一起看不清。"""
        self.records = [r for r in self.records if not r.demo]
        self._profiles_cache = {}
        self.save()

    # ---------------- 演示数据（首次启动填充，界面上会标「演示」）
    def seed_demo(self) -> None:
        rnd = random.Random(20261201)
        champs = [c for c in self.ds.champions if c.get("rank")][:60]
        augs = [a["id"] for a in self.ds.augments]
        now = time.time()
        for i in range(14):
            c = rnd.choice(champs)
            det = self.ds.detail(c["id"])
            pool = [int(k) for k in (det.get("all") or {}).keys()] or augs
            picks = rnd.sample(pool, k=min(4, len(pool)))
            items = []
            for l in det.get("itemLinks", []):
                if l.get("item") not in items:
                    items.append(l["item"])
                if len(items) >= 6:
                    break
            win = rnd.random() < 0.57
            dur = rnd.randint(14, 32) * 60
            self.records.append(
                MatchRecord(
                    id=f"demo-{i}",
                    ts=now - i * 5400 - rnd.randint(300, 2400),
                    champion_id=c["id"],
                    win=win,
                    kills=rnd.randint(2, 18),
                    deaths=rnd.randint(2, 14),
                    assists=rnd.randint(6, 30),
                    duration=dur,
                    augments=picks,
                    items=items,
                    damage=rnd.randint(12000, 42000),
                    taken=rnd.randint(14000, 48000),
                    healing=rnd.randint(0, 9000),
                    demo=True,
                )
            )
        self.players = {
            "我": {"rating": 1380, "games": len(self.records), "name": "本地召唤师"},
        }

    # ---------------- 统计
    def summary(self) -> Dict[str, Any]:
        rs = self.records
        if not rs:
            return {"games": 0, "winrate": None, "kda": None, "streak": 0}
        wins = sum(1 for r in rs if r.win)
        kda = sum(r.kda for r in rs) / len(rs)
        streak = 0
        for r in rs:
            if r.win:
                streak += 1
            else:
                break
        if streak == 0:
            for r in rs:
                if not r.win:
                    streak -= 1
                else:
                    break
        return {
            "games": len(rs),
            "winrate": wins / len(rs),
            "kda": kda,
            "streak": streak,
            "avg_damage": sum(r.damage for r in rs) / len(rs),
        }

    def champion_stats(self) -> Dict[int, Dict[str, Any]]:
        out: Dict[int, Dict[str, Any]] = {}
        for r in self.records:
            s = out.setdefault(r.champion_id, {"games": 0, "wins": 0, "kda": 0.0})
            s["games"] += 1
            s["wins"] += 1 if r.win else 0
            s["kda"] += r.kda
        for s in out.values():
            s["winrate"] = s["wins"] / s["games"]
            s["kda"] /= s["games"]
        return out

    def augment_stats(self) -> Dict[int, Dict[str, Any]]:
        out: Dict[int, Dict[str, Any]] = {}
        for r in self.records:
            for aid in r.augments:
                if not aid:
                    continue
                s = out.setdefault(aid, {"games": 0, "wins": 0})
                s["games"] += 1
                s["wins"] += 1 if r.win else 0
        for s in out.values():
            s["winrate"] = s["wins"] / max(1, s["games"])
        return out

    def profiles(self) -> Dict[str, Dict[str, Any]]:
        """按 名字#编号 汇总本地对局，供对局页标注「遇到过 / 上局队友 / 开黑」。"""
        if self._profiles_cache:
            return self._profiles_cache
        out: Dict[str, Dict[str, Any]] = {}
        for idx, r in enumerate(self.records):
            for p in (r.players or []):
                key = p.get("key") or f"{p.get('name','')}#{p.get('tag','')}"
                if not key:
                    continue
                cur = out.setdefault(key, {
                    "key": key, "name": p.get("name"), "tag": p.get("tag"),
                    "games": 0, "wins": 0, "kills": 0, "deaths": 0, "assists": 0,
                    "same_team": 0, "last_team": None, "last_index": 10**9,
                    "items": [], "champion": p.get("champion"),
                })
                cur["games"] += 1
                cur["wins"] += 1 if p.get("win") else 0
                cur["kills"] += int(p.get("kills") or 0)
                cur["deaths"] += int(p.get("deaths") or 0)
                cur["assists"] += int(p.get("assists") or 0)
                if p.get("team") == 1:
                    cur["same_team"] += 1
                if idx < cur["last_index"]:
                    cur["last_index"] = idx
                    cur["last_team"] = p.get("team")
                    cur["champion"] = p.get("champion")
        for v in out.values():
            v["winrate"] = v["wins"] / max(1, v["games"])
            v["kda"] = (v["kills"] + v["assists"]) / max(1, v["deaths"])
        self._profiles_cache = out
        return out

    def profile_of(self, name: str, tag: str = "") -> Optional[Dict[str, Any]]:
        key = f"{name}#{tag}" if tag else name
        table = self._profiles_cache or {}
        if key in table:
            return table[key]
        for k, v in table.items():
            if v.get("name") == name:
                return v
        return None

    def player(self, name: str) -> Optional[Dict[str, Any]]:
        if not name:
            return None
        if name in self.players:
            return self.players[name]
        for k, v in self.players.items():
            if name in k:
                return v
        return None


# ---------------------------------------------------------------- 隐藏分
class RatingService:
    """本地估算 + 第三方适配层。"""

    def __init__(self, store: HistoryStore) -> None:
        self.store = store

    def local_estimate(self) -> Dict[str, Any]:
        s = self.store.summary()
        if not s["games"]:
            return {"rating": 1200, "tier": "黄金", "color": "#E0A93B", "games": 0, "local": True}
        wr = s["winrate"] or 0.5
        # 简化 Elo：以 50% 为 1200 基准，每 1% 胜率约 22 分，场次做置信度收缩
        raw = 1200 + (wr - 0.5) * 2200 * min(1.0, s["games"] / 40)
        rating = max(600, min(2300, raw))
        name, color = tier_of(rating)
        return {
            "rating": round(rating),
            "tier": name,
            "color": color,
            "games": s["games"],
            "winrate": wr,
            "local": True,
            "note": "本地估算：基于本机记录与统计源胜率，非官方 MMR",
        }

    @staticmethod
    def third_party_query(base_url: str, token: str, name: str, tag: str) -> Dict[str, Any]:
        """第三方隐藏分查询适配层。

        约定返回 JSON：{"rating": 1234, "tier": "钻石", "recent": [...]}
        未配置时抛错，由 UI 显示「未配置数据源」。
        """
        if not base_url:
            raise RuntimeError("未配置第三方隐藏分接口")
        import requests

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        url = base_url.rstrip("/") + "/query"
        r = requests.get(url, params={"name": name, "tag": tag}, headers=headers, timeout=8)
        r.raise_for_status()
        data = r.json()
        if "rating" not in data:
            raise RuntimeError("接口返回格式不符合约定（缺少 rating 字段）")
        return data


_store: Optional[HistoryStore] = None


def get_history() -> HistoryStore:
    global _store
    if _store is None:
        _store = HistoryStore()
    return _store


# ---------------------------------------------------------------- 结算解析
def _num(d: Dict[str, Any], *keys: str, default: int = 0) -> int:
    for k in keys:
        v = d.get(k)
        if isinstance(v, (int, float)):
            return int(v)
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return default


def record_from_eog(block: Dict[str, Any], my_puuid: str = "",
                    augments: Optional[List[int]] = None,
                    items: Optional[List[int]] = None) -> Optional[MatchRecord]:
    """把 EOG（结算接口）响应转成一条本地战绩。

    字段名在不同版本间有差异，这里做宽松匹配；拿不到的字段留 0，不编造。
    """
    teams = block.get("teams") or []
    if not teams:
        return None
    rows: List[Dict[str, Any]] = []
    my_team_id = None
    for t in teams:
        team_id = t.get("teamId") or t.get("team") or 0
        for p in (t.get("players") or []):
            st = p.get("stats") or p
            name = p.get("gameName") or p.get("summonerName") or p.get("displayName") or ""
            tag = p.get("tagLine") or p.get("summonerTag") or ""
            row = {
                "name": name, "tag": tag,
                "key": f"{name}#{tag}" if tag else name,
                "puuid": p.get("puuid") or "",
                "champion": p.get("championId") or p.get("champion") or 0,
                "kills": _num(st, "CHAMPIONS_KILLED", "kills"),
                "deaths": _num(st, "NUM_DEATHS", "deaths"),
                "assists": _num(st, "ASSISTS", "assists"),
                "damage": _num(st, "TOTAL_DAMAGE_DEALT_TO_CHAMPIONS", "totalDamageDealtToChampions", "damage"),
                "taken": _num(st, "TOTAL_DAMAGE_TAKEN", "totalDamageTaken", "taken"),
                "gold": _num(st, "GOLD_EARNED", "goldEarned", "gold"),
                "cs": _num(st, "MINIONS_KILLED", "minionsKilled", "cs"),
                "items": [int(i) for i in (p.get("items") or st.get("ITEMS") or []) if i] if isinstance(p.get("items") or st.get("ITEMS") or [], list) else [],
                "team_raw": team_id,
                "win": bool(_num(st, "WIN", "win")) if ("WIN" in st or "win" in st) else None,
            }
            if my_puuid and row["puuid"] == my_puuid:
                my_team_id = team_id
            rows.append(row)
    if not rows:
        return None
    if my_team_id is None:
        my_team_id = rows[0]["team_raw"]
    for r in rows:
        r["team"] = 1 if r["team_raw"] == my_team_id else 2
    # 胜负：优先用本人 WIN，其次用队伍里出现次数最多的 WIN
    mine = next((r for r in rows if r["team"] == 1 and r.get("win") is not None), None)
    if mine is not None:
        win = bool(mine["win"])
    else:
        wins = [r["win"] for r in rows if r.get("win") is not None]
        win = bool(sum(1 for w in wins if w) * 2 > len(wins)) if wins else False
    for r in rows:
        if r.get("win") is None:
            r["win"] = win if r["team"] == 1 else (not win)
    me = next((r for r in rows if r["team"] == 1 and my_puuid and r["puuid"] == my_puuid), None) or \
        next((r for r in rows if r["team"] == 1), rows[0])
    dur = int(block.get("gameLength") or block.get("gameDuration") or 0) or 1
    return MatchRecord(
        id=str(block.get("gameId") or f"eog-{int(time.time())}"),
        ts=time.time(),
        champion_id=int(me.get("champion") or 0),
        win=win,
        kills=int(me.get("kills") or 0),
        deaths=int(me.get("deaths") or 0),
        assists=int(me.get("assists") or 0),
        duration=dur,
        augments=[int(a) for a in (augments or []) if int(a or 0) > 0],
        items=list(items or me.get("items") or []),
        damage=int(me.get("damage") or 0),
        taken=int(me.get("taken") or 0),
        players=rows,
        me_puuid=str(me.get("puuid") or my_puuid or ""),
    )


def record_from_match_history(game: Dict[str, Any], my_puuid: str = "") -> Optional[MatchRecord]:
    """把 /lol-match-history 的一局解析成 MatchRecord（含十人明细与海克斯）。"""
    parts = game.get("participants") or []
    idents = {i.get("participantId"): (i.get("player") or {}) for i in (game.get("participantIdentities") or [])}
    if not parts:
        return None
    rows: List[Dict[str, Any]] = []
    my_team = None
    for p in parts:
        st = p.get("stats") or {}
        who = idents.get(p.get("participantId")) or {}
        name = who.get("gameName") or who.get("summonerName") or ""
        tag = who.get("tagLine") or ""
        puuid = who.get("puuid") or ""
        dmg = int(st.get("totalDamageDealtToChampions")
                  or (int(st.get("physicalDamageDealtToChampions") or 0)
                      + int(st.get("magicDamageDealtToChampions") or 0)
                      + int(st.get("trueDamageDealtToChampions") or 0)))
        row = {
            "name": name, "tag": tag, "key": f"{name}#{tag}" if tag else name,
            "puuid": puuid,
            "champion": p.get("championId") or 0,
            "team_raw": p.get("teamId"),
            "kills": int(st.get("kills") or 0), "deaths": int(st.get("deaths") or 0),
            "assists": int(st.get("assists") or 0),
            "damage": dmg,
            "taken": int(st.get("totalDamageTaken") or 0),
            "gold": int(st.get("goldEarned") or 0),
            "cs": (int(st.get("minionsKilled") or 0)
                   + int(st.get("totalMinionsKilled") or 0)
                   + int(st.get("neutralMinionsKilled") or 0)),
            "turret": int(st.get("turretKills") or 0),
            "vision": int(st.get("visionScore") or 0),
            "items": [int(st.get(f"item{i}") or 0) for i in range(7) if int(st.get(f"item{i}") or 0)],
            "augments": [a for a in (int(st.get(f"playerAugment{i}") or 0) for i in range(1, 7)) if a],
            "spell1": p.get("spell1Id") or 0,
            "spell2": p.get("spell2Id") or 0,
            "win": bool(st.get("win")),
            "platform": who.get("platformId") or "",
        }
        if my_puuid and puuid == my_puuid:
            my_team = row["team_raw"]
        rows.append(row)
    if not rows:
        return None
    if my_team is None:
        my_team = rows[0]["team_raw"]
    for r in rows:
        r["team"] = 1 if r["team_raw"] == my_team else 2
    me = next((r for r in rows if my_puuid and r["puuid"] == my_puuid), None) or \
        next((r for r in rows if r["team"] == 1), rows[0])
    return MatchRecord(
        id=str(game.get("gameId") or ""),
        ts=float(game.get("gameCreation") or 0) / 1000.0 or time.time(),
        champion_id=int(me.get("champion") or 0),
        win=bool(me.get("win")),
        kills=int(me.get("kills") or 0), deaths=int(me.get("deaths") or 0), assists=int(me.get("assists") or 0),
        duration=int(game.get("gameDuration") or 0),
        augments=list(me.get("augments") or []),
        items=list(me.get("items") or []),
        damage=int(me.get("damage") or 0), taken=int(me.get("taken") or 0),
        players=rows,
        me_puuid=str(me.get("puuid") or my_puuid or ""),
    )
