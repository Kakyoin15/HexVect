"""浮层停靠布局（纯几何，无 Qt 依赖，方便回归测试）。

窗口化游戏：
- 优先停靠在游戏窗口外侧的左/右留白里，紧贴游戏边缘（左留白放信息面板，右留白放商店/海克斯）；
- 停靠窗高度与游戏窗口一致；同一侧有多个面板时按权重上下分；
- 左右留白都不足 min_w 时，不覆盖游戏，改用全屏模式（边缘折叠条）。
全屏/无边框：
- 不在游戏中央显示常驻面板，只给 HudManager 提供“贴左边缘”的临时面板矩形，
  由鼠标移到屏幕左边缘/边缘标签时展开，移开自动收起。
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Tuple

Rect = Tuple[int, int, int, int]  # x, y, w, h

MIN_DOCK_W = 160
MAX_DOCK_W = 430
EDGE_TAB_W = 30
EDGE_TAB_H = 110

# 同侧排序：局内/选人信息优先，其次海克斯/商店，赛后最后
_ORDER = {"game": 0, "champ": 1, "aug": 2, "shop": 3, "post": 4}
_WEIGHT = {"game": 3.0, "champ": 2.2, "aug": 2.0, "shop": 3.0, "post": 1.0}
_RIGHT_PREF = {"shop", "aug"}


def _monitor_rect(r) -> Tuple[int, int, int, int]:
    if isinstance(r, dict):
        return int(r["left"]), int(r["top"]), int(r["width"]), int(r["height"])
    left, top, width, height = r
    return int(left), int(top), int(width), int(height)


def is_fullscreen(game: Mapping[str, int], monitor: Tuple[int, int, int, int]) -> bool:
    ml, mt, mw, mh = monitor
    gl, gt, gw, gh = int(game["left"]), int(game["top"]), int(game["width"]), int(game["height"])
    return (
        gl <= ml + 2 and gt <= mt + 2
        and gl + gw >= ml + mw - 2 and gt + gh >= mt + mh - 2
    )


def _stack(names: List[str], x: int, y: int, w: int, h: int) -> Dict[str, Rect]:
    names = sorted(names, key=lambda n: (_ORDER.get(n, 9), n))
    out: Dict[str, Rect] = {}
    if not names:
        return out
    if len(names) == 1:
        return {names[0]: (int(x), int(y), int(w), int(h))}
    gap = 4
    avail = max(40, int(h) - gap * (len(names) - 1))
    total_w = sum(_WEIGHT.get(n, 1.0) for n in names) or 1.0
    cur_y = int(y)
    for i, n in enumerate(names):
        if i == len(names) - 1:
            rh = int(y) + int(h) - cur_y
        else:
            rh = max(90, int(avail * _WEIGHT.get(n, 1.0) / total_w))
        out[n] = (int(x), int(cur_y), int(w), int(max(1, rh)))
        cur_y += rh + gap
    return out


def window_dock(
    active: Iterable[str],
    game: Mapping[str, int],
    monitor: Tuple[int, int, int, int],
    *,
    min_w: int = MIN_DOCK_W,
    max_w: int = MAX_DOCK_W,
) -> Dict[str, object]:
    """返回 {"mode": "dock"|"edge", "rects": {name: (x,y,w,h)}, "sides": {...}}。"""
    names = list(dict.fromkeys(active))
    gl, gt, gw, gh = int(game["left"]), int(game["top"]), int(game["width"]), int(game["height"])
    ml, mt, mw, mh = monitor
    if not names or is_fullscreen(game, monitor):
        return {"mode": "edge", "rects": {}, "sides": {}}
    left_w = gl - ml
    right_w = (ml + mw) - (gl + gw)
    if left_w < min_w and right_w < min_w:
        return {"mode": "edge", "rects": {}, "sides": {}}

    both = left_w >= min_w and right_w >= min_w
    only_left = left_w >= min_w and right_w < min_w
    only_right = right_w >= min_w and left_w < min_w

    sides: Dict[str, List[str]] = {"left": [], "right": []}
    for n in names:
        if only_left:
            side = "left"
        elif only_right:
            side = "right"
        elif both:
            if n in _RIGHT_PREF:
                side = "right"
            elif n == "game" and "champ" in names:
                side = "right"
            else:
                side = "left"
        else:
            side = "left"
        sides[side].append(n)

    rects: Dict[str, Rect] = {}
    for side in ("left", "right"):
        items = sides[side]
        if not items:
            continue
        strip_w = left_w if side == "left" else right_w
        w = min(max_w, max(min_w, strip_w - 4))
        if side == "left":
            x = gl - w - 4
            x = max(ml + 2, x)
        else:
            x = gl + gw + 4
            x = min(ml + mw - w - 2, x)
        rects.update(_stack(items, x, gt, w, gh))
    return {"mode": "dock", "rects": rects, "sides": sides}


def edge_tab_rect(monitor: Tuple[int, int, int, int]) -> Rect:
    ml, mt, mw, mh = monitor
    return (int(ml), int(mt + (mh - EDGE_TAB_H) // 2), EDGE_TAB_W, EDGE_TAB_H)


def edge_dock(
    active: Iterable[str],
    monitor: Tuple[int, int, int, int],
) -> Dict[str, Rect]:
    """全屏/无留白：面板放在屏幕左边缘，等待鼠标移到边缘时临时展开。"""
    names = list(dict.fromkeys(active))
    if not names:
        return {}
    ml, mt, mw, mh = monitor
    w = min(380, max(260, int(mw * 0.24)))
    h = int(mh * 0.80)
    y = mt + int(mh * 0.10)
    x = ml + 4
    return _stack(names, x, y, w, h)
