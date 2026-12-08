"""小彩蛋：不打扰，只在特定动作后出现一行字。"""
from __future__ import annotations

import random

LINES = [
    "提莫队长正在待命。",
    "海克斯科技从不讲道理，只讲概率。",
    "这一轮别选「回归基本功」，真的。",
    "雪球不是用来补刀的。",
    "潘多拉的盒子打开了，就别后悔。",
    "你的闪现比你的走位更可靠。",
]

_seen = 0


def logo_clicked() -> str | None:
    """连点 Logo 5 次触发。"""
    global _seen
    _seen += 1
    if _seen % 5 == 0:
        return random.choice(LINES)
    return None


def search_text(text: str) -> str | None:
    if text.strip() in ("提莫", "Teemo", "teemo"):
        return "「体型小，脾气大。」—— 提莫"
    if text.strip() in ("海克斯", "hextech", "Hextech"):
        return "海克斯强化：本工具的推荐也会看走眼，最终还得看你的手。"
    return None
