"""国服大区与跨区互通关系。

2024 年起国服把 26 个大区并成 5 个「联盟大区」，同联盟内可以互相加好友、
组队玩所有模式；艾欧尼亚、黑色玫瑰、峡谷之巅保持独立。

这份表只用于界面提示（"你可以和谁一起玩"），不参与匹配判断。
"""
from __future__ import annotations

from typing import Dict, List, Optional

LEAGUES: Dict[str, List[str]] = {
    "联盟一区": ["祖安", "皮尔特沃夫", "巨神峰", "教育网", "男爵领域", "均衡教派", "影流", "守望之海"],
    "联盟二区": ["卡拉曼达", "暗影岛", "征服之海", "诺克萨斯", "战争学院", "雷瑟守备"],
    "联盟三区": ["班德尔城", "裁决之地", "水晶之痕", "钢铁烈阳", "皮城警备"],
    "联盟四区": ["比尔吉沃特", "弗雷尔卓德", "扭曲丛林"],
    "联盟五区": ["德玛西亚", "无畏先锋", "恕瑞玛", "巨龙之巢"],
}

INDEPENDENT = ["艾欧尼亚", "黑色玫瑰", "峡谷之巅"]

# 区 → 联盟
_SERVER_TO_LEAGUE: Dict[str, str] = {}
for _league, _servers in LEAGUES.items():
    for _s in _servers:
        _SERVER_TO_LEAGUE[_s] = _league


def all_servers() -> List[str]:
    out: List[str] = []
    for servers in LEAGUES.values():
        out.extend(servers)
    out.extend(INDEPENDENT)
    return out


def league_of(server: str) -> Optional[str]:
    return _SERVER_TO_LEAGUE.get((server or "").strip())


def siblings(server: str) -> List[str]:
    """同联盟内除自己以外、可以互相加好友组队的大区。独立大区返回空。"""
    s = (server or "").strip()
    league = league_of(s)
    if not league:
        return []
    return [x for x in LEAGUES[league] if x != s]


def summary(server: str) -> str:
    """一句话提示，直接放到界面上。"""
    s = (server or "").strip()
    if s in ("", "国服"):
        return "未设置所在大区"
    league = league_of(s)
    if not league:
        return f"{s} · 独立大区，只能与本区玩家组队"
    sib = siblings(s)
    if not sib:
        return f"{s} · {league}"
    return f"{s} · {league}，可与 {'、'.join(sib)} 互通"


# 每个区服固定一个差异化颜色（同一联盟内依次取不同颜色，便于在界面里快速区分）
SERVER_PALETTE = (
    "#E7B04A", "#3FC6C0", "#7AA2F7", "#C084FC", "#7DD3A8", "#F28B82",
    "#F6A96B", "#B9C4D4", "#E58CD8", "#8FD14F", "#5DA9E9", "#FFD166",
    "#FF7B72", "#63B3ED", "#D6BCFA", "#9AE6B4",
)


def server_color(server: str) -> str:
    s = (server or "").strip()
    try:
        idx = all_servers().index(s)
    except ValueError:
        idx = sum(ord(ch) for ch in s)
    return SERVER_PALETTE[idx % len(SERVER_PALETTE)]


def color_of(server: str) -> str:
    return server_color(server)


def colored_summary_html(server: str, text_color: str = "#8B93A1") -> str:
    """把 summary 里的每个区服名用不同颜色渲染（QLabel RichText）。"""
    from html import escape

    s = (server or "").strip()
    if s in ("", "国服"):
        return f'<span style="color:{text_color}">未设置所在大区</span>'
    me = f'<span style="color:{server_color(s)}; font-weight:700">{escape(s)}</span>'
    league = league_of(s)
    if not league:
        return me + f'<span style="color:{text_color}"> · 独立大区，只能与本区玩家组队</span>'
    sib = siblings(s)
    if not sib:
        return me + f'<span style="color:{text_color}"> · {escape(league)}</span>'
    sib_html = "、".join(
        f'<span style="color:{server_color(x)}; font-weight:600">{escape(x)}</span>' for x in sib
    )
    return (me + f'<span style="color:{text_color}"> · {escape(league)}，可与 </span>'
            + sib_html + f'<span style="color:{text_color}"> 互通</span>')


def short(server: str) -> str:
    s = (server or "").strip()
    if s in ("", "国服"):
        return "未设置大区"
    league = league_of(s)
    if not league:
        return "独立大区"
    return f"{league} · 同联盟 {len(LEAGUES[league])} 区"


def tooltip(server: str) -> str:
    s = (server or "").strip()
    if s in ("", "国服"):
        return "在设置里选择你所在的大区，这里会显示可以跨区加好友的区服"
    league = league_of(s)
    if not league:
        return f"{s} 为独立大区，不参与跨区匹配"
    members = LEAGUES[league]
    return f"{league}（{len(members)} 个区）：{'、'.join(members)}\n同联盟内可跨区加好友、组队玩所有模式"
