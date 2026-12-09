"""队友开黑识别：只根据近期共同对局做保守推断。

LCU 不会暴露其他玩家的组队关系；这里用「两名队友最近 10 局里至少 2 局
在同一个 gameId」作为信号，把 >=2 人的连通团标成开黑。只读本地客户端
战绩接口，不接第三方、不上传数据。
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Set


def infer_premade_groups(
    histories: Dict[int, Set[str]],
    exclude: Iterable[int] = (),
) -> List[List[int]]:
    """histories: summonerId -> 最近对局 gameId 集合。返回 >=2 人的分组。"""
    ids = sorted(int(k) for k in histories.keys())
    if len(ids) < 2:
        return []
    parent = {i: i for i in ids}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, a in enumerate(ids):
        games_a = histories.get(a) or set()
        if len(games_a) < 2:
            continue
        for b in ids[i + 1:]:
            games_b = histories.get(b) or set()
            if len(games_a & games_b) >= 2:
                union(a, b)

    groups: Dict[int, List[int]] = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)
    excluded = {int(x) for x in exclude}
    out: List[List[int]] = []
    for members in groups.values():
        members = sorted(m for m in members if m not in excluded)
        if len(members) >= 2:
            out.append(members)
    out.sort(key=lambda g: (-len(g), g))
    return out
