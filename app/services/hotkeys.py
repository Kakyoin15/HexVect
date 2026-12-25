"""全局快捷键：Windows GetAsyncKeyState 轮询，不注册热键也不抢焦点。"""
from __future__ import annotations

from typing import Dict, Set

from PySide6.QtCore import QObject, QTimer, Signal

KEY_VK: Dict[str, int] = {
    **{str(i): 0x30 + i for i in range(10)},
    **{chr(c): ord(chr(c).upper()) for c in range(ord("A"), ord("Z") + 1)},
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
}

OVERLAY_HOTKEYS = ("aug", "shop", "damage")


def _parse(combo: str):
    parts = (combo or "").upper().replace(" ", "").split("+")
    mods, vk = set(), 0
    for p in parts:
        if p in ("ALT", "CTRL", "CONTROL", "SHIFT"):
            mods.add("ALT" if p == "ALT" else ("CTRL" if p in ("CTRL", "CONTROL") else "SHIFT"))
        elif p in KEY_VK:
            vk = KEY_VK[p]
    return mods, vk


def claimed_alt_digits(overlay) -> Set[int]:
    """被悬浮窗热键占用的 Alt+数字 虚拟键码。

    旧版 Alt+1/2/3 既触发「开关海克斯/装备/赛后浮层」，又会触发备战席换人
    （HotkeyManager 里硬编码的 Alt+1..5），结果关浮层时还叠加换人请求/提示，
    看起来像快捷键失效。悬浮窗热键优先，备战席不能再响应被占用的 Alt+数字。
    """
    out: Set[int] = set()
    for name in OVERLAY_HOTKEYS:
        mods, vk = _parse(getattr(overlay, f"hotkey_{name}", "") or "")
        if vk and mods == {"ALT"} and 0x30 <= vk <= 0x39:
            out.add(vk)
    return out


class HotkeyManager(QObject):
    triggered = Signal(str)

    def __init__(self, settings, parent=None) -> None:
        super().__init__(parent)
        self.s = settings
        self._last: Dict[str, bool] = {}
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self._poll)
        self.timer.start()

    def _poll(self) -> None:
        try:
            import ctypes

            user = ctypes.windll.user32
            alt = bool(user.GetAsyncKeyState(0x12) & 0x8000)
            ctrl = bool(user.GetAsyncKeyState(0x11) & 0x8000)
            shift = bool(user.GetAsyncKeyState(0x10) & 0x8000)
            claimed = claimed_alt_digits(self.s.overlay)
            for name in OVERLAY_HOTKEYS:
                combo = getattr(self.s.overlay, f"hotkey_{name}", "") or ""
                mods, vk = _parse(combo)
                if not vk:
                    self._last[name] = False
                    continue
                down = bool(user.GetAsyncKeyState(vk) & 0x8000)
                ok = down and ("ALT" not in mods or alt) and ("CTRL" not in mods or ctrl) and ("SHIFT" not in mods or shift)
                if ok and not mods:
                    ok = not (alt or ctrl or shift)
                prev = self._last.get(name, False)
                self._last[name] = ok
                if ok and not prev:
                    self.triggered.emit(name)
            # 快速换英雄：Alt+1..5 对应备战席第 1..5 个；被悬浮窗热键占用的数字跳过
            for i in range(5):
                key_name = f"bench{i}"
                vk = 0x31 + i
                if vk in claimed:
                    self._last[key_name] = False
                    continue
                down = bool(user.GetAsyncKeyState(vk) & 0x8000)
                ok = down and alt and not ctrl and not shift
                prev = self._last.get(key_name, False)
                self._last[key_name] = ok
                if ok and not prev:
                    self.triggered.emit(key_name)
        except Exception:
            return
