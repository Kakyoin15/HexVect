"""社交能力：好友、我的在线状态、观战。

边界与其它模块一致——只调用客户端本地 REST 接口（lockfile 端口 + 口令），
不注入、不读内存、不抓包。客户端没登录或接口不开放时，返回明确的失败原因，
界面上显示「不可用」，而不是编一个结果。
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple
from urllib.parse import quote

AVAILABILITY_CN = {
    "chat": "在线",
    "online": "在线",
    "away": "离开",
    "dnd": "在线",
    "offline": "离线",
    "mobile": "在线",
}
AVAILABILITY_ORDER = ["chat", "away", "offline"]


def _friend_status(f: Dict[str, Any]) -> Tuple[str, str]:
    """好友状态只取三种：在线 / 离开 / 游戏中（离线单独显示）。

    客户端会把「游戏中」的好友标成 availability=dnd，同时给出
    lol.gameStatus=inGame；不能直接拿 availability 当状态。
    """
    avail = (f.get("availability") or "offline").lower()
    lol = f.get("lol") or {}
    game_status = str(lol.get("gameStatus") or f.get("gameStatus") or "").lower()
    if game_status in ("ingame", "in_game") or lol.get("gameId"):
        return "game", "游戏中"
    if avail == "offline":
        return "offline", "离线"
    if avail in ("away", "idle"):
        return "away", "离开"
    return "online", "在线"


def _err(body: Any) -> str:
    if isinstance(body, dict):
        msg = body.get("message") or body.get("errorCode")
        if msg:
            return str(msg)
    return "客户端未接受该操作"


def friends(client) -> List[Dict[str, Any]]:
    """好友列表。字段来自 /lol-chat/v1/friends；拿不到就是空列表。"""
    if client is None:
        return []
    raw = client.get("/lol-chat/v1/friends", timeout=1.4)
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, Any]] = []
    for f in raw:
        if not isinstance(f, dict):
            continue
        name = f.get("gameName") or f.get("name") or ""
        tag = f.get("gameTag") or ""
        avail = (f.get("availability") or "offline").lower()
        status_key, status_text = _friend_status(f)
        out.append(
            {
                "id": f.get("id") or f.get("puuid") or name,
                "name": name,
                "tag": tag,
                "display": f"{name}#{tag}" if tag else name,
                "icon": int(f.get("icon") or 0),
                "availability": avail,
                "status_key": status_key,
                "status_text": status_text,
                "in_game": status_key == "game",
                "group": f.get("groupName") or "好友",
                "last_online": int(f.get("lastSeenOnline") or 0),
                "puuid": f.get("puuid") or "",
                "status": f.get("statusMessage") or "",
            }
        )
    order = {"game": 0, "online": 1, "away": 2, "offline": 3}
    out.sort(key=lambda x: (order.get(x.get("status_key"), 3), -x["last_online"], x["name"]))
    return out


def me(client) -> Dict[str, Any]:
    if client is None:
        return {}
    v = client.get("/lol-chat/v1/me", timeout=1.4)
    return v if isinstance(v, dict) else {}


def set_status_message(client, text: str) -> Tuple[bool, str]:
    if client is None:
        return False, "客户端未连接"
    ok, body = client.put("/lol-chat/v1/me", {"statusMessage": text[:120]})
    return (True, "个性签名已更新") if ok else (False, _err(body))


def set_availability(client, key: str) -> Tuple[bool, str]:
    if client is None:
        return False, "客户端未连接"
    if key not in AVAILABILITY_CN:
        return False, "未知状态"
    ok, body = client.put("/lol-chat/v1/me", {"availability": key})
    return (True, f"状态已切换为「{AVAILABILITY_CN[key]}」") if ok else (False, _err(body))


def cosmetics_supported(client) -> bool:
    """客户端是否开放装饰（背景/头像框/勋章）接口。多数版本并不开放，先探测再决定按钮可用。"""
    if client is None:
        return False
    v = client.get("/lol-cosmetics/v1/inventory", timeout=1.0)
    return isinstance(v, (dict, list))


def spectate(client, target: str) -> Tuple[bool, str]:
    """按游戏 ID 或 召唤师名#TAG 请求观战。

    观战需要对方正在对局中，且客户端/大区允许；失败时给出可读原因。
    """
    if client is None:
        return False, "客户端未连接"
    text = (target or "").strip()
    if not text:
        return False, "请输入游戏 ID 或 召唤师名#TAG"

    body: Dict[str, Any]
    if text.isdigit():
        body = {"gameId": int(text)}
    else:
        sm = client.get("/lol-summoner/v1/summoners?name=" + quote(text), timeout=2.0)
        if not isinstance(sm, dict) or not sm.get("puuid"):
            return False, "未找到该召唤师"
        body = {"puuid": sm["puuid"]}

    for path in ("/lol-spectator/v1/spectate/launch", "/lol-spectator/v1/spectate/start"):
        ok, _resp = client.post(path, body, timeout=3.0)
        if ok:
            return True, "已请求观战，客户端会尝试进入对局"
    return False, "客户端未接受观战请求（对方可能未在局内，或该大区不支持）"


def find_summoner(client, target: str):
    """按 名字#编号 查询召唤师资料。返回 (资料, 提示)。

    实测（国服 16.23）：`/lol-summoner/v1/summoners?name=` 接收 **完整 Riot ID**
    （`Name#12345`，需 URL 编码），带 tagLine 参数反而会 400。
    """
    if client is None:
        return None, "客户端未连接"
    text = (target or "").strip().replace("＃", "#")
    if not text:
        return None, "请输入 名字#编号"
    name, _, tag = text.partition("#")
    full = f"{name.strip()}#{tag.strip()}" if tag else name.strip()

    v = client.get("/lol-summoner/v1/summoners?name=" + quote(full), timeout=2.5)
    if isinstance(v, dict) and (v.get("puuid") or v.get("gameName") or v.get("displayName")):
        return v, "已找到"

    # 回退：在好友列表里按名字找（好友接口给得到 icon / puuid）
    for f in friends(client):
        if f.get("name") == name.strip() or f.get("display") == text:
            return {
                "gameName": f.get("name"), "tagLine": f.get("tag"), "puuid": f.get("puuid"),
                "profileIconId": f.get("icon"), "summonerLevel": 0, "from_friend": True,
            }, "已找到（好友列表）"
    return None, "未找到该召唤师，确认名字和编号"


