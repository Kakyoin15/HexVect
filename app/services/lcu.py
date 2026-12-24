"""LCU（League Client Update）本地官方接口客户端。

合规说明：只访问客户端自己开在 127.0.0.1 上的 HTTPS REST 接口（lockfile 中的端口与口令），
这是官方客户端公开给本地程序的调试/集成通道；不注入进程、不读内存、不碰游戏网络封包、
不修改任何客户端文件。
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

requests.packages.urllib3.disable_warnings()  # type: ignore[attr-defined]

COMMON_DIRS = [
    r"C:\Riot Games\League of Legends",
    r"D:\Riot Games\League of Legends",
    r"E:\Riot Games\League of Legends",
    r"C:\Program Files\腾讯游戏\英雄联盟",
    r"C:\Program Files (x86)\腾讯游戏\英雄联盟",
    r"D:\腾讯游戏\英雄联盟",
    r"E:\腾讯游戏\英雄联盟",
    r"D:\WeGameApps\英雄联盟",
    r"D:\WeGameApps\英雄联盟\LeagueClient",
    r"C:\WeGameApps\英雄联盟",
    r"E:\WeGameApps\英雄联盟",
    r"F:\WeGameApps\英雄联盟",
    r"D:\WeGame\英雄联盟",
    r"D:\WeGame\games\英雄联盟",
    r"C:\WeGame\英雄联盟",
    r"C:\WeGame\games\英雄联盟",
    r"D:\英雄联盟",
    r"E:\英雄联盟",
    r"F:\英雄联盟",
]

# 驱动扫描时只在这些常见目录下做有限深度查找（避免全盘遍历拖慢低配机/机械盘）
DRIVE_ROOT_NAMES = (
    "Riot Games",
    "WeGameApps",
    "WeGame",
    "腾讯游戏",
    "英雄联盟",
    "League of Legends",
    "Games",
    os.path.join("Program Files", "腾讯游戏"),
    os.path.join("Program Files (x86)", "腾讯游戏"),
    os.path.join("Program Files", "Riot Games"),
    os.path.join("Program Files (x86)", "Riot Games"),
    os.path.join("Program Files", "WeGameApps"),
    os.path.join("Program Files (x86)", "WeGameApps"),
    os.path.join("Games", "WeGameApps"),
)


def _b64(user: str) -> str:
    return "Basic " + base64.b64encode(f"{user}".encode("utf-8")).decode("ascii")


def _summoner_id(entry: Any) -> int:
    """兼容国服/国际服不同的 ballot 玩家结构。"""
    if not isinstance(entry, dict):
        return 0
    for key in ("summonerId", "summonerID"):
        try:
            sid = int(entry.get(key) or 0)
        except Exception:  # noqa: BLE001
            sid = 0
        if sid:
            return sid
    for key in ("summoner", "player", "participant"):
        sid = _summoner_id(entry.get(key))
        if sid:
            return sid
    # 只有前面都没有时才用泛化的 id，避免把 participantId 当成 summonerId。
    try:
        return int(entry.get("id") or 0)
    except Exception:  # noqa: BLE001
        return 0


def honor_allies(ballot: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """国服 ballot 的队友字段是 eligibleAllies，旧文档里叫 eligiblePlayers。"""
    if not isinstance(ballot, dict):
        return []
    raw = None
    for key in ("eligibleAllies", "eligiblePlayers", "allies"):
        value = ballot.get(key)
        if isinstance(value, list) and value:
            raw = value
            break
    if raw is None:
        return []
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for p in raw:
        if not isinstance(p, dict):
            continue
        sid = _summoner_id(p)
        if not sid or sid in seen:
            continue
        seen.add(sid)
        q = dict(p)
        q["summonerId"] = sid
        out.append(q)
    return out


def honor_honored_ids(ballot: Optional[Dict[str, Any]]) -> set:
    """已经投过票的玩家，避免重复 POST 导致 400。"""
    if not isinstance(ballot, dict):
        return set()
    out = set()
    for key in ("honoredPlayers", "honoredAllies", "honored"):
        values = ballot.get(key)
        if not isinstance(values, list):
            continue
        for p in values:
            sid = _summoner_id(p)
            if sid:
                out.add(str(sid))
            elif p is not None and not isinstance(p, dict):
                out.add(str(p))
    return out


def honor_error_text(data: Any) -> str:
    text = ""
    if isinstance(data, dict):
        # 国服失败一般是 {"errorCode": "...", "message": "..."}；
        # 旧实现直接 str(dict)，toast 里会显示一大串花括号。
        text = str(data.get("errorCode") or data.get("message") or data.get("httpStatus") or "").strip()
        if not text:
            text = str(data)
    else:
        text = str(data or "")
    text = text.strip().strip('"')
    low = text.lower()
    table = {
        "failed_to_contact_honor_server": "客户端点赞服务未就绪，请在结算倒计时内点，或重启客户端后再试",
        "already_voted": "这名队友已经点过赞了",
        "already_honored": "这名队友已经点过赞了",
        "no_votes_left": "本局没有可用点赞次数",
        "invalid_game_id": "未取到本局 gameId，请等结算数据加载后再点",
        "not_eligible": "这名队友当前不可点赞",
        "summoner_not_found": "客户端没找到这名队友，请等结算加载完再试",
    }
    for key, cn in table.items():
        if key in low:
            return cn
    if low in ("", "{}", "none", "null"):
        return "客户端未返回原因"
    return text


def honor_votes(ballot: Optional[Dict[str, Any]]) -> int:
    """剩余点赞票数。

    国服实测 votePool = {fromGamePlayed/fromHighHonor/.../votes}；
    但部分客户端版本/结算早期只返回 ballot 本体，不带 votePool。
    旧实现把“字段缺失”当成 0 票，自动点赞会直接判成“没有可用点赞次数”并放弃，
    表现就是结算界面一闪而过、根本不点赞。字段缺失时应按 1 票处理，只有明确
    返回 votes=0 才表示已用完。
    """
    if not isinstance(ballot, dict):
        return 1
    pool = ballot.get("votePool")
    if isinstance(pool, dict):
        if "votes" in pool:
            try:
                return max(0, int(pool.get("votes") or 0))
            except Exception:  # noqa: BLE001
                pass
        for key in ("maxVotes", "availableVotes", "remainingVotes", "voteCount"):
            if key in pool:
                try:
                    return max(0, int(pool.get(key) or 0))
                except Exception:  # noqa: BLE001
                    pass
    for key in ("votesRemaining", "availableVotes", "remainingVotes", "votes"):
        if key in ballot:
            try:
                return max(0, int(ballot.get(key) or 0))
            except Exception:  # noqa: BLE001
                pass
    # ballot 已存在但结构里没有票数字段：至少还能点 1 个，不能自动跳过。
    return 1


class LcuClient:
    def __init__(self, port: int, token: str, scheme: str = "https") -> None:
        self.port = int(port)
        self.token = token
        self.base = f"{scheme}://127.0.0.1:{self.port}"
        self.session = requests.Session()
        self.session.verify = False
        self.session.auth = ("riot", self.token)
        retry = Retry(total=1, backoff_factor=0.1, status_forcelist=[500, 502, 503])
        self.session.mount("https://", HTTPAdapter(max_retries=retry))
        self.session.headers.update({"Accept": "application/json"})
        self._alive = False

    # ------------------------------------------------------------ 基础
    def _url(self, path: str) -> str:
        return f"{self.base}{path if path.startswith('/') else '/' + path}"

    def get(self, path: str, timeout: float = 1.6) -> Optional[Any]:
        try:
            r = self.session.get(self._url(path), timeout=timeout)
            if r.status_code == 200:
                return r.json() if r.text.strip() else {}
            return None
        except Exception:  # noqa: BLE001
            return None

    def get_bytes(self, path: str, timeout: float = 3.0) -> Optional[bytes]:
        try:
            r = self.session.get(self._url(path), timeout=timeout)
            if r.status_code == 200 and r.content:
                return r.content
        except Exception:  # noqa: BLE001
            pass
        return None

    def patch(self, path: str, json: Any = None, timeout: float = 3.0):
        return self.session.patch(self._url(path), json=json, timeout=timeout)

    def post(self, path: str, body: Any = None, timeout: float = 2.0) -> Tuple[bool, Any]:
        try:
            r = self.session.post(self._url(path), json=body, timeout=timeout)
            ok = 200 <= r.status_code < 300
            try:
                data = r.json() if r.text.strip() else {}
            except Exception:  # noqa: BLE001
                data = r.text[:200]
            return ok, data
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def put(self, path: str, body: Any = None, timeout: float = 2.0) -> Tuple[bool, Any]:
        try:
            r = self.session.put(self._url(path), json=body, timeout=timeout)
            ok = 200 <= r.status_code < 300
            try:
                data = r.json() if r.text.strip() else {}
            except Exception:  # noqa: BLE001
                data = r.text[:200]
            return ok, data
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    # ------------------------------------------------------------ 常用端点
    def alive(self) -> bool:
        self._alive = self.get("/lol-summoner/v1/current-summoner", timeout=1.2) is not None
        if not self._alive:
            # 进入对局/加载阶段时 current-summoner 偶尔 404，但 gameflow 仍可用
            self._alive = bool(self.phase())
        return self._alive

    def phase(self) -> str:
        v = self.get("/lol-gameflow/v1/gameflow-phase", timeout=1.0)
        return v if isinstance(v, str) else ""

    def summoner(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-summoner/v1/current-summoner")

    def champ_select(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-champ-select/v1/session", timeout=1.0)

    def current_champion(self) -> int:
        """选人阶段当前英雄兜底：myTeam.championId 偶尔在锁定时为空。"""
        v = self.get("/lol-champ-select/v1/current-champion", timeout=0.45)
        if isinstance(v, int):
            return int(v)
        if isinstance(v, dict):
            return int(v.get("championId") or v.get("id") or 0)
        return 0

    def pickable_champion_ids(self) -> List[int]:
        """当前阶段可选的英雄。

        ARAM 未选英雄前 benchChampions 有时是空数组，但
        /lol-champ-select/v1/pickable-champion-ids 会返回卡面上的 2~4 个英雄。
        这是“还没选英雄也能看到候选强度”的关键兜底；普通模式可能返回整个池子，
        调用方只在小规模（≤6）时采用。
        """
        v = self.get("/lol-champ-select/v1/pickable-champion-ids", timeout=0.45)
        out: List[int] = []
        if isinstance(v, list):
            for x in v:
                try:
                    cid = int(x.get("championId") or 0) if isinstance(x, dict) else int(x)
                except Exception:  # noqa: BLE001
                    cid = 0
                if cid > 0:
                    out.append(cid)
        return out

    def my_selection(self) -> Optional[Dict[str, Any]]:
        v = self.get("/lol-champ-select/v1/session/my-selection", timeout=0.45)
        return v if isinstance(v, dict) else None

    def summoner_by_id(self, summoner_id: int) -> Optional[Dict[str, Any]]:
        v = self.get(f"/lol-summoner/v1/summoners/{int(summoner_id)}", timeout=0.45)
        return v if isinstance(v, dict) else None

    def gameflow_session(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-gameflow/v1/session")

    def lobby_members(self) -> List[Dict[str, Any]]:
        v = self.get("/lol-lobby/v2/lobby/members")
        return v if isinstance(v, list) else []

    def ready_check(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-matchmaking/v1/ready-check")

    def ranked_stats(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-ranked/v1/current-ranked-stats")

    def recent_matches(self, start: int = 0, end: int = 20) -> Optional[Dict[str, Any]]:
        q = f"?begIndex={start}&endIndex={end}"
        for path in (
            "/lol-match-history/v1/products/lol/current-summoner/matches" + q,
            "/lol-match-history/v1/recent-matches" + q,
        ):
            v = self.get(path)
            if isinstance(v, dict) and (v.get("games") or v.get("matches")):
                return v
        return None

    # ------------------------------------------------------------ 自动化动作
    def match_history(self, limit: int = 20) -> List[Dict[str, Any]]:
        """最近对局（含十人数据）。国服实测返回 {"games": {"games": [...]}}。"""
        q = f"?begIndex=0&endIndex={max(1, limit) - 1}"
        v = self.get("/lol-match-history/v1/products/lol/current-summoner/matches" + q, timeout=4.0)
        if isinstance(v, dict):
            games = v.get("games")
            if isinstance(games, dict):
                games = games.get("games")
            if isinstance(games, list):
                return [g for g in games if isinstance(g, dict)]
        return []

    def game_detail(self, game_id: int) -> Optional[Dict[str, Any]]:
        """单局详情：实测返回十人 participants + 六件装备 + 海克斯。"""
        v = self.get(f"/lol-match-history/v1/games/{int(game_id)}", timeout=5.0)
        if isinstance(v, dict) and (v.get("participants") or v.get("participantIdentities")):
            return v
        return None

    def player_matches(self, puuid: str, limit: int = 10) -> List[Dict[str, Any]]:
        """按 puuid 取最近对局（列表里只有本人 summary，详情仍需 game_detail）。"""
        if not puuid:
            return []
        q = f"?begIndex=0&endIndex={max(1, limit) - 1}"
        v = self.get(f"/lol-match-history/v1/products/lol/{puuid}/matches{q}", timeout=5.0)
        if isinstance(v, dict):
            games = v.get("games")
            if isinstance(games, dict):
                games = games.get("games")
            if isinstance(games, list):
                return [g for g in games if isinstance(g, dict)]
        return []

    def eog_stats(self) -> Optional[Dict[str, Any]]:
        """结算界面整局数据（十人伤害/承伤/经济/补兵/装备）。"""
        for path in ("/lol-end-of-game/v1/eog-stats-block",):
            v = self.get(path, timeout=2.5)
            if isinstance(v, dict) and v.get("teams"):
                return v
        return None

    def accept_ready_check(self) -> Tuple[bool, Any]:
        return self.post("/lol-matchmaking/v1/ready-check/accept", {})

    def decline_ready_check(self) -> Tuple[bool, Any]:
        return self.post("/lol-matchmaking/v1/ready-check/decline", {})

    def honor_ballot(self) -> Optional[Dict[str, Any]]:
        return self.get("/lol-honor-v2/v1/ballot")

    def honor_player(self, summoner_id: int, honor_type: str = "HEART", game_id: int = 0) -> Tuple[bool, Any]:
        # gameId 在部分客户端版本必填；结算刚打开取不到时不要塞一个 0，
        # 让客户端按当前 ballot 兜底，否则会稳定 400/404，表现就是“点了没反应”。
        body: Dict[str, Any] = {
            "summonerId": int(summoner_id),
            "honorCategory": honor_type or "HEART",
        }
        if int(game_id or 0):
            body["gameId"] = int(game_id)
        ok, data = self.post("/lol-honor-v2/v1/honor-player", body)
        # 国服有些失败会返回 HTTP 200 + JSON 字符串 "failed_to_contact_honor_server"，
        # 只看状态码会误报“已点赞”。
        if ok:
            if isinstance(data, str):
                text = data.strip().strip('"')
                if text and text.lower() not in ("success", "ok", "honored", "completed"):
                    return False, text
            elif isinstance(data, dict):
                msg = str(data.get("message") or "").lower()
                if data.get("errorCode") or "fail" in msg or "error" in msg:
                    return False, data
        return ok, data

    def play_again(self) -> Tuple[bool, Any]:
        return self.post("/lol-lobby/v2/play-again", {})

    def search_match(self) -> Tuple[bool, Any]:
        return self.post("/lol-lobby/v2/lobby/matchmaking/search", {})

    def stop_search(self) -> Tuple[bool, Any]:
        return self.post("/lol-lobby/v2/lobby/matchmaking/search", {}) if False else self.session.delete(
            self._url("/lol-lobby/v2/lobby/matchmaking/search")
        ).status_code < 300

    def bench_swap(self, champion_id: int) -> Tuple[bool, Any]:
        """从备战席换上英雄（只换不锁，仍需点一次锁定）。"""
        try:
            r = self.patch(f"/lol-champ-select/v1/session/bench/swap/{int(champion_id)}", json={})
            return 200 <= r.status_code < 300, {}
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)

    def pick_champion(self, champion_id: int) -> Tuple[bool, Any]:
        return self.patch_action({"championId": champion_id})

    def patch_action(self, body: Dict[str, Any]) -> Tuple[bool, Any]:
        s = self.champ_select()
        if not s:
            return False, "no session"
        cell = s.get("localPlayerCellId")
        for group in s.get("actions") or []:
            for act in group:
                if act.get("actorCellId") == cell and act.get("type") == "pick" and not act.get("completed"):
                    return self.session.patch(
                        self._url(f"/lol-champ-select/v1/session/actions/{act['id']}"),
                        json={**body, "completed": True},
                        timeout=2.0,
                    ).status_code < 300, {}
        return False, "no pending pick action"


# ---------------------------------------------------------------- 发现
# 发现失败时给界面/日志看的诊断说明（不参与连接判断）
LAST_DISCOVER_NOTE = ""
_LAST_SCAN_DRIVES: List[str] = []
_PROC_ACCESS_DENIED = False
_LOCK_CACHE: Tuple[float, Optional[Path]] = (0.0, None)


def invalidate_discovery_cache() -> None:
    """清掉发现缓存；首页“重新检测客户端”会调用，保证立刻重新扫描。"""
    global _LOCK_CACHE, _PROC_ACCESS_DENIED
    _LOCK_CACHE = (0.0, None)
    _PROC_ACCESS_DENIED = False


def _available_drives() -> List[str]:
    """返回本机可用盘符（如 ['C:', 'D:', 'G:']），不再写死 C~F。"""
    out: List[str] = []
    try:
        import psutil

        for part in psutil.disk_partitions(all=False):
            opts = (part.opts or "").lower()
            if "cdrom" in opts:
                continue
            mp = (part.mountpoint or "").rstrip("\\/")
            if len(mp) == 2 and mp[1] == ":":
                out.append(mp.upper())
    except Exception:  # noqa: BLE001
        pass
    if not out:
        import string

        for ch in string.ascii_uppercase:
            if os.path.exists(f"{ch}:\\"):
                out.append(f"{ch}:")
    seen: set = set()
    res: List[str] = []
    for d in out:
        if d not in seen:
            seen.add(d)
            res.append(d)
    return res


def _lock_in_dir(base: Path) -> Optional[Path]:
    for cand in (base / "lockfile", base / "LeagueClient" / "lockfile"):
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


def _find_lockfiles_fast(extra_dirs: Optional[List[str]] = None) -> List[Path]:
    """先查已知安装目录 + 用户指定目录（毫秒级）。"""
    bases: List[str] = []
    if extra_dirs:
        bases.extend([d for d in extra_dirs if d])
    bases.extend(COMMON_DIRS)
    out: List[Path] = []
    seen: set = set()
    for base in bases:
        try:
            lf = _lock_in_dir(Path(base))
        except Exception:  # noqa: BLE001
            lf = None
        if lf is not None:
            key = str(lf).lower()
            if key not in seen:
                seen.add(key)
                out.append(lf)
    return out


def _scan_lockfiles_under(roots: List[Path], depth: int = 2, max_entries: int = 80) -> List[Path]:
    """在给定根目录下最多向下找 depth 层，找 lockfile；有界扫描避免拖慢低配机。"""
    found: List[Path] = []
    seen_files: set = set()
    seen_dirs: set = set()
    skip_names = {
        "logs", "cache", "gpucache", "code cache", "node_modules", "locales",
        "resources", "shader_cache", "webcache", "cef", "data",
    }

    def add(lf: Path) -> None:
        key = str(lf).lower()
        if key not in seen_files:
            seen_files.add(key)
            found.append(lf)

    def walk(d: Path, level: int) -> None:
        try:
            dkey = str(d).lower()
        except Exception:  # noqa: BLE001
            dkey = str(d)
        if dkey in seen_dirs:
            return
        seen_dirs.add(dkey)
        lf = _lock_in_dir(d)
        if lf is not None:
            add(lf)
        if level >= depth:
            return
        try:
            with os.scandir(d) as it:
                count = 0
                for e in it:
                    count += 1
                    if count > max_entries:
                        break
                    try:
                        if not e.is_dir(follow_symlinks=False):
                            continue
                        if e.name.startswith(".") or e.name.lower() in skip_names:
                            continue
                        walk(Path(e.path), level + 1)
                    except OSError:
                        continue
        except OSError:
            return

    for r in roots:
        try:
            if r.is_dir():
                walk(r, 0)
        except OSError:
            continue
    return found


def _find_lockfiles_on_drives(drives: List[str]) -> List[Path]:
    roots: List[Path] = []
    for drive in drives:
        for name in DRIVE_ROOT_NAMES:
            roots.append(Path(f"{drive}\\{name}"))
    return _scan_lockfiles_under(roots, depth=2)


def find_lockfile(extra_dirs: Optional[List[str]] = None) -> Optional[Path]:
    """查找 lockfile：已知目录 → 全盘符常见根目录（有界深度）。每次重新检查，不缓存“没找到”。"""
    global _LOCK_CACHE, _LAST_SCAN_DRIVES
    fast = _find_lockfiles_fast(extra_dirs)
    if fast:
        _LOCK_CACHE = (time.time(), fast[0])
        return fast[0]
    drives = _available_drives()
    _LAST_SCAN_DRIVES = list(drives)
    slow = _find_lockfiles_on_drives(drives)
    if slow:
        _LOCK_CACHE = (time.time(), slow[0])
        return slow[0]
    _LOCK_CACHE = (time.time(), None)
    return None


def parse_lockfile(path: Path) -> Optional[Tuple[int, str]]:
    try:
        parts = path.read_text(encoding="utf-8", errors="ignore").strip().split(":")
        if len(parts) >= 5:
            return int(parts[2]), parts[3]
    except Exception:  # noqa: BLE001
        return None
    return None


def _process_candidates() -> List[Tuple[int, str, str]]:
    """收集 LeagueClientUx / LeagueClient 进程可用的 (port, token, 来源)。

    先尝试从进程 exe 所在目录找 lockfile（不依赖 cmdline 权限）；
    再尝试读进程命令行参数。客户端以管理员身份运行而助手不是管理员时，
    这里可能读不到参数，会记录 _PROC_ACCESS_DENIED 供界面提示。
    """
    global _PROC_ACCESS_DENIED
    out: List[Tuple[int, str, str]] = []
    try:
        import psutil
    except Exception:  # noqa: BLE001
        return out
    seen_tokens: set = set()

    def add(port: int, token: str, src: str) -> None:
        key = (int(port), str(token))
        if key not in seen_tokens:
            seen_tokens.add(key)
            out.append((int(port), str(token), src))

    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if "leagueclientux" not in name and "leagueclient" not in name:
                continue
            try:
                exe = Path(proc.exe())
                for cand in (
                    exe.parent / "lockfile",
                    exe.parent.parent / "lockfile",
                    exe.parent / "LeagueClient" / "lockfile",
                    exe.parent.parent / "LeagueClient" / "lockfile",
                    exe.parent.parent.parent / "lockfile",
                ):
                    if cand.is_file():
                        parsed = parse_lockfile(cand)
                        if parsed:
                            add(parsed[0], parsed[1], f"进程目录 lockfile: {cand}")
            except Exception as exc:  # noqa: BLE001
                if "access" in str(exc).lower() or "denied" in str(exc).lower():
                    _PROC_ACCESS_DENIED = True
            try:
                cmd = " ".join(proc.cmdline() or [])
            except Exception as exc:  # noqa: BLE001
                if "access" in str(exc).lower() or "denied" in str(exc).lower():
                    _PROC_ACCESS_DENIED = True
                cmd = ""
            port = re.search(r"--app-port=(\d+)", cmd)
            token = re.search(r"--remoting-auth-token=([\w-]+)", cmd)
            if port and token:
                add(int(port.group(1)), token.group(1), "LeagueClientUx 进程参数")
        except Exception:  # noqa: BLE001
            continue
    return out


def find_from_process() -> Optional[Tuple[int, str]]:
    """从 LeagueClientUx 进程命令行/进程目录里取 --app-port / --remoting-auth-token（只读）。"""
    cands = _process_candidates()
    if cands:
        return cands[0][0], cands[0][1]
    return None


def discover(extra_dir: str = "") -> Optional[Tuple[LcuClient, str]]:
    """发现并验证在线客户端：候选 lockfile / 进程参数逐个 alive() 验证，跳过失效残留。

    旧实现找到第一个 lockfile 就直接返回，若旧安装目录残留了 lockfile（端口失效），
    即使新客户端在别的目录运行也永远连不上；现在会继续尝试后续候选与进程参数。
    """
    global LAST_DISCOVER_NOTE, _LAST_SCAN_DRIVES, _PROC_ACCESS_DENIED
    _PROC_ACCESS_DENIED = False
    extra = [extra_dir] if extra_dir else None
    tried: set = set()
    notes: List[str] = []
    seen_lf: set = set()

    def try_candidate(port: int, token: str, src: str):
        key = (int(port), str(token))
        if key in tried:
            return None
        tried.add(key)
        try:
            client = LcuClient(int(port), str(token))
            if client.alive():
                return client, src
        except Exception:  # noqa: BLE001
            pass
        return None

    similar: List[Tuple[int, str, str]] = []

    def add_lock(lf: Path, source_prefix: str = "") -> None:
        lk = str(lf).lower()
        if lk in seen_lf:
            return
        seen_lf.add(lk)
        parsed = parse_lockfile(lf)
        if not parsed:
            notes.append(f"{lf} 解析失败（客户端可能尚未写完或权限不足）")
            return
        similar.append((parsed[0], parsed[1], f"{source_prefix}lockfile: {lf}"))

    # 1) 用户指定目录 + 常见安装目录（最快）
    for lf in _find_lockfiles_fast(extra):
        add_lock(lf)

    # 2) 进程 exe 目录 / 命令行参数
    for port, token, src in _process_candidates():
        similar.append((port, token, src))

    # 3) 全盘符常见目录有界扫描（覆盖 WeGame/腾讯自定义安装盘，如 G:/H:）
    drives = _available_drives()
    _LAST_SCAN_DRIVES = list(drives)
    for lf in _find_lockfiles_on_drives(drives):
        add_lock(lf)

    for port, token, src in similar:
        hit = try_candidate(port, token, src)
        if hit:
            return hit
        notes.append(f"{src} 未响应")

    drive_txt = "、".join(d.rstrip(":") for d in drives) or "无"
    parts_note = "；".join(notes[-2:]) if notes else "未找到客户端 lockfile，也未发现可读取的 LeagueClientUx 进程"
    if _PROC_ACCESS_DENIED:
        parts_note += "；读取 LeagueClientUx 进程参数被拒绝（权限不足）"
    suffix = f"（已扫描盘符 {drive_txt}"
    if _PROC_ACCESS_DENIED:
        suffix += "；客户端可能以管理员身份运行，请右键 HexVect 选择“以管理员身份运行”"
    suffix += "）"
    LAST_DISCOVER_NOTE = parts_note + suffix
    return None


# ---------------------------------------------------------------- 会话解析
def parse_champ_select(session: Dict[str, Any]) -> Dict[str, Any]:
    """把 LCU 选人会话整理成 UI 需要的结构。"""
    my_cell = session.get("localPlayerCellId")
    my_team = session.get("myTeam") or []
    their_team = session.get("theirTeam") or []
    bench = []
    for b in session.get("benchChampions") or []:
        if isinstance(b, dict):
            cid = int(b.get("championId") or 0)
        else:
            try:
                cid = int(b or 0)
            except Exception:  # noqa: BLE001
                cid = 0
        if cid:
            bench.append(cid)
    actions = session.get("actions") or []
    picks: Dict[int, int] = {}
    banned: List[int] = []
    pick_locked = False
    for group in actions:
        for act in group:
            if act.get("type") == "ban" and act.get("completed") and act.get("championId"):
                banned.append(int(act["championId"]))
            if act.get("type") == "pick" and act.get("actorCellId") is not None:
                if act.get("championId"):
                    # 大乱斗/海克斯大乱斗里，当前英雄经常已经选中但 action 还没 completed；
                    # 只认 completed 会把当前英雄漏掉，浮层只剩备战席。这里按最后一个 pick 记录。
                    picks[int(act["actorCellId"])] = int(act["championId"])
                if act.get("completed") and act.get("actorCellId") == my_cell:
                    pick_locked = True
    me = next((p for p in my_team if p.get("cellId") == my_cell), {})
    my_pick = (
        picks.get(my_cell)
        or int(me.get("championId") or 0)
        or int(me.get("championPickIntent") or 0)
    )
    return {
        "session_id": session.get("gameSessionId") or "",
        "local_cell": my_cell,
        "my_champion": my_pick,
        "pick_locked": pick_locked,
        "picks": picks,
        "bans": banned,
        "bench": bench,
        "my_team": [
            {
                "cell": p.get("cellId"),
                "champion": picks.get(p.get("cellId")) or int(p.get("championId") or 0),
                "summoner_id": p.get("summonerId"),
                "puuid": p.get("puuid") or p.get("summonerPuuid") or "",
                "name": (
                    p.get("summonerName")
                    or p.get("displayName")
                    or (
                        f"{p.get('gameName')}#{p.get('tagLine')}"
                        if p.get("gameName") and p.get("tagLine")
                        else (p.get("gameName") or "")
                    )
                ),
                "assigned": p.get("assignedPosition") or "",
                "is_local": p.get("cellId") == my_cell,
            }
            for p in my_team
        ],
        "their_team": [int(p.get("championId") or 0) for p in their_team],
        "timer": (session.get("timer") or {}).get("adjustedTimeLeftInPhase"),
    }


def parse_lobby_party(members: List[Dict[str, Any]]) -> List[int]:
    """大厅成员 = 预组队小队，用于高亮「开黑队友」。"""
    out = []
    for m in members:
        sid = m.get("summonerId")
        if sid:
            out.append(int(sid))
    return out
