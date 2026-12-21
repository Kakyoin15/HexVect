"""小彩蛋：不打扰，只在搜索框输入特定词后出现一行字。"""
from __future__ import annotations


def search_text(text: str) -> str | None:
    if text.strip() in ("提莫", "Teemo", "teemo"):
        return "「体型小，脾气大。」—— 提莫"
    if text.strip() in ("海克斯", "hextech", "Hextech"):
        return "海克斯强化：本工具的推荐也会看走眼，最终还得看你的手。"
    return None
