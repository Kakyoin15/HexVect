"""全局快捷键：Windows GetAsyncKeyState 轮询，不注册热键也不抢焦点。"""
from __future__ import annotations

from typing import Dict

from PySide6.QtCore import QObject, QTimer, Signal

KEY_VK: Dict[str, int] = {
    **{str(i): 0x30 + i for i in range(10)},
    **{chr(c): ord(chr(c).upper()) for c in range(ord("A"), ord("Z") + 1)},
    "F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74, "F6": 0x75,
    "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B,
}


def _parse(combo: str):
    parts = (combo or "").upper().replace(" ", "").split("+")
    mods, vk = set(), 0
    for p in parts:
        if p in ("ALT", "CTRL", "CONTROL", "SHIFT"):
            mods.add("ALT" if p == "ALT" else ("CTRL" if p in ("CTRL", "CONTROL") else "SHIFT"))
        elif p in KEY_VK:
            vk = KEY_VK[p]
    return mods, vk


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
            for name in ("aug", "shop", "damage"):
                combo = getattr(self.s.overlay, f"hotkey_{name}", "") or ""
                mods, vk = _parse(combo)
                if not vk:
                    continue
                alt = bool(user.GetAsyncKeyState(0x12) & 0x8000)
                ctrl = bool(user.GetAsyncKeyState(0x11) & 0x8000)
                shift = bool(user.GetAsyncKeyState(0x10) & 0x8000)
                down = bool(user.GetAsyncKeyState(vk) & 0x8000)
                ok = down and ("ALT" not in mods or alt) and ("CTRL" not in mods or ctrl) and ("SHIFT" not in mods or shift)
                if ok and not mods:
                    ok = not (alt or ctrl or shift)
                prev = self._last.get(name, False)
                self._last[name] = ok
                if ok and not prev:
                    self.triggered.emit(name)
            # 快速换英雄：Alt+1..5 对应备战席第 1..5 个
            for i in range(5):
                key_name = f"bench{i}"
                down = bool(user.GetAsyncKeyState(0x31 + i) & 0x8000)
                ok = down and alt and not ctrl and not shift
                prev = self._last.get(key_name, False)
                self._last[key_name] = ok
                if ok and not prev:
                    self.triggered.emit(key_name)
        except Exception:
            return
