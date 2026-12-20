"""Win32 窗口工具：定位游戏/客户端窗口、判断独占全屏、设置浮层点击穿透。

只做「读窗口矩形 + 改自己窗口的扩展样式」，不触碰游戏进程。
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time
from dataclasses import dataclass
from typing import Optional, Tuple

user32 = ctypes.WinDLL("user32", use_last_error=True)

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


@dataclass
class WinRect:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)

    def as_tuple(self) -> Tuple[int, int, int, int]:
        return self.left, self.top, self.width, self.height

    def contains_point(self, x: int, y: int) -> bool:
        return self.left <= x < self.right and self.top <= y < self.bottom


def set_dpi_aware() -> None:
    try:
        # -4 = PER_MONITOR_AWARE_V2
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:  # noqa: BLE001
            pass


def get_rect(hwnd: int) -> Optional[WinRect]:
    r = wt.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(r)):
        return WinRect(r.left, r.top, r.right, r.bottom)
    return None


def class_name(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def pid_of(hwnd: int) -> int:
    pid = wt.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def _enum_windows():
    out = []

    @ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, lparam):  # noqa: ANN001
        out.append(int(hwnd))
        return True

    user32.EnumWindows(cb, 0)
    return out


_game_cache: Tuple[float, Optional[Tuple[int, WinRect]]] = (0.0, None)
_client_cache: Tuple[float, Optional[Tuple[int, WinRect]]] = (0.0, None)
_champ_cache: Tuple[float, Optional[Tuple[int, WinRect]]] = (0.0, None)


def _is_iconic(hwnd: int) -> bool:
    try:
        return bool(user32.IsIconic(hwnd))
    except Exception:  # noqa: BLE001
        return False


def find_game_window(max_age: float = 0.40) -> Optional[Tuple[int, WinRect]]:
    """英雄联盟对局窗口：类名 RiotWindowClass，标题含 League of Legends / 英雄联盟。

    EnumWindows + 逐窗口取类名/标题/矩形 在浮层每次重定位时都会调用，
    原来一秒钟能枚举十几遍。这里缓存 0.4 秒，窗口位置变化仍能及时跟上。
    """
    global _game_cache
    now = time.monotonic()
    if now - _game_cache[0] < max_age:
        return _game_cache[1]
    best = None
    for hwnd in _enum_windows():
        if not user32.IsWindowVisible(hwnd):
            continue
        cn = class_name(hwnd)
        rect = get_rect(hwnd)
        if not rect or rect.width < 640 or rect.height < 480:
            continue
        tt = title(hwnd)
        # 回退 1.1.3 的“只认 RiotWindowClass”：部分客户端/窗口模式下类名不同，
        # 会导致完全找不到游戏窗口、所有浮层都不显示。恢复按类名/标题发现。
        if cn == "RiotWindowClass" or ("League of Legends" in tt and cn != "RiotClientMain") or "英雄联盟" in tt:
            if best is None or rect.width * rect.height > best[1].width * best[1].height:
                best = (hwnd, rect)
    _game_cache = (now, best)
    return best


def find_champ_select_window(max_age: float = 0.40) -> Optional[Tuple[int, WinRect]]:
    """选人界面只认 League 客户端渲染窗。

    不能回退到 Riot Client 启动器（RCLIENT）：启动器里有新闻/轮换/商城，
    可能正好包含“李青”等英雄名；切屏后 OCR 读到启动器就会乱推荐。
    """
    global _champ_cache
    now = time.monotonic()
    if now - _champ_cache[0] < max_age:
        return _champ_cache[1]
    best = None
    for hwnd in _enum_windows():
        if not user32.IsWindowVisible(hwnd) or _is_iconic(hwnd):
            continue
        cn = class_name(hwnd)
        if cn not in ("LeagueClientUxRender", "RiotClientMain"):
            continue
        rect = get_rect(hwnd)
        if not rect or rect.width <= 400:
            continue
        score = (3 if cn == "LeagueClientUxRender" else 2) * 1e9 + rect.width * rect.height
        if best is None or score > best[0]:
            best = (score, (hwnd, rect))
    _champ_cache = (now, best[1] if best else None)
    return _champ_cache[1]


def find_client_window(max_age: float = 0.40) -> Optional[Tuple[int, WinRect]]:
    """英雄联盟客户端窗口；OCR 每 100ms 调一次，必须和游戏窗口一样缓存。"""
    global _client_cache
    now = time.monotonic()
    if now - _client_cache[0] < max_age:
        return _client_cache[1]
    best = None
    best_score = -1.0
    for hwnd in _enum_windows():
        if not user32.IsWindowVisible(hwnd):
            continue
        cn = class_name(hwnd)
        if cn not in ("RiotClientMain", "LeagueClientUxRender", "RCLIENT"):
            continue
        rect = get_rect(hwnd)
        if not rect or rect.width <= 400:
            continue
        # League 客户端渲染窗优先，Riot Client 启动器排最后；同等身份取面积大的。
        rank = 3 if cn == "LeagueClientUxRender" else (2 if cn == "RCLIENT" else 1)
        score = rank * 1e9 + rect.width * rect.height
        if score > best_score:
            best_score = score
            best = (hwnd, rect)
    _client_cache = (now, best)
    return best


def monitor_rect_for(hwnd: int) -> Optional[WinRect]:
    """游戏窗口所在显示器的完整矩形（不是工作区，任务栏也算可用外侧留白）。"""
    try:
        user32.MonitorFromWindow.restype = wt.HANDLE
        m = user32.MonitorFromWindow(wt.HWND(int(hwnd)), 2)  # MONITOR_DEFAULTTONEAREST
        if not m:
            return None

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(m, ctypes.byref(mi)):
            return None
        r = mi.rcMonitor
        return WinRect(r.left, r.top, r.right, r.bottom)
    except Exception:  # noqa: BLE001
        return None


def _metrics_for(hit: Optional[Tuple[int, "WinRect"]]) -> Optional[dict]:
    if not hit:
        return None
    hwnd, rect = hit
    mon = monitor_rect_for(hwnd)
    if mon is None:
        return None
    return {
        "hwnd": hwnd,
        "game": {"left": rect.left, "top": rect.top, "width": rect.width, "height": rect.height},
        "monitor": (mon.left, mon.top, mon.width, mon.height),
    }


def game_window_metrics() -> Optional[dict]:
    """对局游戏窗口 {hwnd, game:{left,top,width,height}, monitor:(left,top,w,h)}；无游戏窗返回 None。"""
    return _metrics_for(find_game_window())


def client_window_metrics() -> Optional[dict]:
    """选人/客户端窗口（LeagueClientUxRender）；选人阶段游戏窗还不存在，必须用它算外侧留白。"""
    return _metrics_for(find_client_window() or find_champ_select_window())


def is_exclusive_fullscreen(rect: WinRect) -> bool:
    """窗口矩形与所在显示器完全重合且无边框 → 判定为独占全屏/全屏。"""
    try:
        m = user32.MonitorFromWindow(user32.GetForegroundWindow(), 2)
        if not m:
            return False

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(m, ctypes.byref(mi)):
            return False
        mr = mi.rcMonitor
        return (
            abs(rect.left - mr.left) <= 1
            and abs(rect.top - mr.top) <= 1
            and abs(rect.width - (mr.right - mr.left)) <= 1
            and abs(rect.height - (mr.bottom - mr.top)) <= 1
        )
    except Exception:  # noqa: BLE001
        return False


def set_click_through(hwnd: int, enabled: bool) -> None:
    try:
        cur = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        flags = WS_EX_LAYERED | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        new = cur | flags | (WS_EX_TRANSPARENT if enabled else 0)
        if not enabled:
            new &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, new)
    except Exception:  # noqa: BLE001
        pass


def foreground_is(hwnd: int) -> bool:
    return int(user32.GetForegroundWindow()) == int(hwnd)


def point_belongs_to_window(hwnd: int, x: int, y: int) -> bool:
    """目标点最上层的窗口是否属于指定游戏/客户端窗口。

    切屏后游戏窗口坐标处可能已经是浏览器/聊天窗口；只靠窗口存在性会截到
    别的程序文字（例如“李青”）。这里用 WindowFromPoint + 根窗口/进程号双重校验。
    """
    try:
        pt = wt.POINT(int(x), int(y))
        hit = int(user32.WindowFromPoint(pt))
        if not hit:
            return False
        root = int(user32.GetAncestor(hit, 2)) or hit  # GA_ROOT
        target = int(hwnd)
        return root == target or pid_of(root) == pid_of(target)
    except Exception:  # noqa: BLE001
        return False


def keep_topmost(hwnd: int) -> None:
    try:
        user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:  # noqa: BLE001
        pass
