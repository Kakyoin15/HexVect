"""启动英雄联盟客户端：只做路径探测与进程启动，不注入、不修改游戏。"""
from __future__ import annotations

import os
import string
import subprocess
from pathlib import Path
from typing import List, Optional, Tuple

NAMES = ("LeagueClient.exe", "Client.exe", "launcher.exe", "WeGameLauncher.exe")


def _exists(path: str) -> bool:
    try:
        return bool(path) and Path(path).is_file()
    except OSError:
        return False


def _from_process() -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    try:
        import psutil

        for p in psutil.process_iter(["name", "exe"]):
            name = (p.info.get("name") or "").lower()
            exe = p.info.get("exe") or ""
            if not exe:
                continue
            if name == "leagueclientux.exe":
                cand = str(Path(exe).with_name("LeagueClient.exe"))
                if _exists(cand):
                    out.append(("正在运行的客户端", cand))
            elif name in ("leagueclient.exe", "client.exe") and "league" in exe.lower():
                out.append(("正在运行的客户端", exe))
    except Exception:  # noqa: BLE001
        pass
    return out


def _from_registry() -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    try:
        import winreg

        keys = [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        ]
        for hive, sub in keys:
            try:
                root = winreg.OpenKey(hive, sub)
            except OSError:
                continue
            for i in range(512):
                try:
                    name = winreg.EnumKey(root, i)
                except OSError:
                    break
                try:
                    k = winreg.OpenKey(root, name)
                    label = str(winreg.QueryValueEx(k, "DisplayName")[0])
                    loc = str(winreg.QueryValueEx(k, "InstallLocation")[0] or "")
                except OSError:
                    continue
                low = label.lower()
                if "league of legends" not in low and "英雄联盟" not in label and "wegame" not in low:
                    continue
                if not loc:
                    continue
                for rel in (
                    "LeagueClient.exe", r"LeagueClient\LeagueClient.exe",
                    r"Launcher\Client.exe", r"英雄联盟\Launcher\Client.exe",
                ):
                    p = os.path.join(loc, rel)
                    if _exists(p):
                        out.append((label or "英雄联盟", p))
    except Exception:  # noqa: BLE001
        pass
    return out


def _from_common() -> List[Tuple[str, str]]:
    out: List[Tuple[str, str]] = []
    roots: List[str] = []
    for letter in string.ascii_uppercase:
        drive = f"{letter}:\\"
        if not os.path.isdir(drive):
            continue
        roots += [
            os.path.join(drive, "WeGameApps", "英雄联盟", "Launcher", "Client.exe"),
            os.path.join(drive, "WeGameApps", "英雄联盟", "LeagueClient", "LeagueClient.exe"),
            os.path.join(drive, "Riot Games", "League of Legends", "LeagueClient.exe"),
            os.path.join(drive, "Program Files", "Tencent", "WeGame", "WeGameLauncher", "launcher.exe"),
            os.path.join(drive, "Program Files (x86)", "Tencent", "WeGame", "WeGameLauncher", "launcher.exe"),
        ]
    for p in roots:
        if _exists(p):
            out.append(("本地客户端", p))
    return out


def detect() -> List[Tuple[str, str]]:
    seen = set()
    result: List[Tuple[str, str]] = []
    for label, path in _from_process() + _from_registry() + _from_common():
        key = os.path.normcase(os.path.abspath(path))
        if key in seen or not _exists(path):
            continue
        seen.add(key)
        result.append((label, path))
    return result


def lol_root_for(path: str) -> str:
    """从某个 LOL/WeGame 启动器 exe 反推英雄联盟安装根目录（含 LeagueClient/Launcher/TCLS 的那层）。"""
    try:
        p = Path(path).resolve()
    except OSError:
        p = Path(path)
    for cand in (p.parent, p.parent.parent, p.parent.parent.parent):
        try:
            if any((cand / name).is_dir() for name in ("LeagueClient", "TCLS", "Launcher", "WeGameLauncher")):
                return str(cand)
        except OSError:
            continue
    return str(p.parent)


def _process_running(names) -> bool:
    try:
        import psutil

        wanted = {n.lower() for n in names}
        for p in psutil.process_iter(["name"]):
            if (p.info.get("name") or "").lower() in wanted:
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def _wait_process(names, timeout: float = 8.0) -> bool:
    """等 WeGame 主进程真正起来再让它拉起游戏，最多等 timeout 秒。"""
    deadline = time.monotonic() + max(0.2, float(timeout))
    while time.monotonic() < deadline:
        if _process_running(names):
            return True
        time.sleep(0.25)
    return _process_running(names)


def find_wegame_launcher() -> str:
    """英雄联盟 WeGame 版启动器：<LOL目录>\\WeGameLauncher\\launcher.exe。

    这个 launcher 在 WeGame 已运行时会把启动命令发给 WeGame（由 WeGame 拉起游戏），
    不会绕过 WeGame 去直接启动纯净客户端。开始菜单的“英雄联盟WeGame版”快捷方式指向它。
    """
    try:
        import psutil

        for proc in psutil.process_iter(["name", "exe"]):
            name = (proc.info.get("name") or "").lower()
            exe = proc.info.get("exe") or ""
            if name == "launcher.exe" and "wegamelauncher" in exe.lower() and _exists(exe):
                return exe
    except Exception:  # noqa: BLE001
        pass
    roots: List[str] = []
    lol = find_lol_client()
    if lol:
        roots.append(lol_root_for(lol))
    for label, path in _from_registry():
        low = (label + path).lower()
        if "wegame" in low or "英雄联盟" in label or "league of legends" in low:
            roots.append(lol_root_for(path))
    for letter in string.ascii_uppercase:
        drive = letter + ":\\"
        if not os.path.isdir(drive):
            continue
        roots += [
            os.path.join(drive, "WeGameApps", "英雄联盟"),
            os.path.join(drive, "WeGameApps", "League of Legends"),
            os.path.join(drive, "英雄联盟"),
            os.path.join(drive, "腾讯游戏", "英雄联盟"),
            os.path.join(drive, "Program Files", "腾讯游戏", "英雄联盟"),
        ]
    seen = set()
    for root in roots:
        try:
            key = os.path.normcase(os.path.abspath(root))
        except OSError:
            continue
        if not key or key in seen:
            continue
        seen.add(key)
        p = os.path.join(root, "WeGameLauncher", "launcher.exe")
        if _exists(p):
            return p
    return ""


def find_wegame() -> str:
    # 先看正在运行的 WeGame，直接拿到它真实的 exe 路径（兼容 D://WEGAME、绿色版）
    try:
        import psutil

        for proc in psutil.process_iter(["name", "exe"]):
            name = (proc.info.get("name") or "").lower()
            exe = proc.info.get("exe") or ""
            if name in ("wegame.exe", "wegameclient.exe") and _exists(exe):
                return exe
    except Exception:  # noqa: BLE001
        pass
    cands = []
    for letter in string.ascii_uppercase:
        drive = letter + ":\\"
        if os.path.isdir(drive):
            cands += [
                os.path.join(drive, r"WEGAME\wegame.exe"),
                os.path.join(drive, r"WeGame\wegame.exe"),
                os.path.join(drive, r"Program Files\Tencent\WeGame\wegame.exe"),
                os.path.join(drive, r"Program Files (x86)\Tencent\WeGame\wegame.exe"),
                os.path.join(drive, r"Program Files\Tencent\WeGame\WeGameLauncher\launcher.exe"),
                os.path.join(drive, r"Program Files (x86)\Tencent\WeGame\WeGameLauncher\launcher.exe"),
                os.path.join(drive, r"WeGameApps\WeGame\WeGameLauncher\launcher.exe"),
            ]
    for p in cands:
        if _exists(p):
            return p
    for label, path in _from_registry():
        if "wegame" in (label + path).lower() and _exists(path):
            return path
    return ""


def find_lol_client() -> str:
    r"""优先用户实测可用的 WeGameApps\英雄联盟\Launcher\Client.exe。"""
    for letter in string.ascii_uppercase:
        drive = letter + ":\\"
        if not os.path.isdir(drive):
            continue
        for rel in (
            r"WeGameApps\英雄联盟\Launcher\Client.exe",
            r"WeGameApps\英雄联盟\LeagueClient\LeagueClient.exe",
            r"Riot Games\League of Legends\LeagueClient.exe",
            r"腾讯游戏\英雄联盟\Launcher\Client.exe",
            r"Program Files\腾讯游戏\英雄联盟\Launcher\Client.exe",
        ):
            p = os.path.join(drive, rel)
            if _exists(p):
                return p
    return ""


def launch(path: str, args: Optional[List[str]] = None) -> Tuple[bool, str]:
    if not _exists(path):
        return False, "路径不存在"
    argv = [path] + list(args or [])
    try:
        subprocess.Popen(argv, cwd=str(Path(path).parent), close_fds=True)
        return True, "已启动"
    except PermissionError:
        # 某些 WeGame/客户端启动器要求由 Shell 拉起，直接 Popen 会报“没有权限”
        try:
            os.startfile(path, arguments=" ".join(args or []))  # type: ignore[attr-defined]
            return True, "已通过系统启动"
        except Exception as exc:  # noqa: BLE001
            return False, str(exc)
    except Exception as exc:  # noqa: BLE001
        try:
            os.startfile(path, arguments=" ".join(args or []))  # type: ignore[attr-defined]
            return True, "已通过系统启动"
        except Exception:
            return False, str(exc)


def _saved_is_wegame(path: str) -> bool:
    """只把 WeGame 平台本体/WeGameLauncher 识别为 WeGame 路径。

    注意不能简单判断 'wegame' in path：纯净客户端装在
    D:\\WeGameApps\\英雄联盟\\Launcher\\Client.exe 时路径里也带 WeGameApps，
    误判会导致“自动/纯客户端”忽略已保存的纯净路径。
    """
    low = (path or "").replace("/", "\\").lower()
    name = os.path.basename(low)
    if name in ("wegame.exe", "wegameclient.exe", "webox.exe"):
        return True
    if "\\wegamelauncher\\" in low:
        return True
    if name == "launcher.exe" and "\\wegame\\" in low:
        return True
    return False


def launch_smart(mode: str = "auto", saved: str = "") -> Tuple[bool, str, str]:
    r"""按用户选择启动。

    mode=auto/client：默认纯净客户端（Launcher\Client.exe）；auto 不再沿用上次保存的
        WeGame 路径，保证“自动”就是纯净版。
    mode=wegame：
        1) WeGame 已运行 → 调用 <LOL目录>\WeGameLauncher\launcher.exe，让 WeGame 自己拉起游戏；
        2) WeGame 未运行 → 先启动 WeGame（/StartFor=26），等主进程起来后再调 WeGameLauncher；
        3) 找不到 WeGameLauncher 时才退回打开 WeGame 的 LOL 页；
        4) WeGame 模式绝不回退到纯净客户端，避免“勾了 WeGame 却绕过 WeGame”。
    """
    mode = (mode or "auto").lower()
    saved_ok = bool(saved and _exists(saved))
    saved_is_wg = _saved_is_wegame(saved) if saved_ok else False
    lol = find_lol_client()

    if mode != "wegame":
        # 纯客户端 / 自动：优先沿用用户保存的纯净路径，其次找 Launcher\Client.exe
        if saved_ok and not saved_is_wg:
            return (*launch(saved), saved)
        if lol:
            return (*launch(lol), lol)
        if mode == "client":
            return False, r"未找到 Launcher\Client.exe", ""
        # auto 连纯净客户端都没有时才退回 WeGame，避免完全启动不了
        mode = "wegame"

    wg = find_wegame()
    wgl = find_wegame_launcher()
    running = _process_running(("wegame.exe", "wegameclient.exe"))

    if running:
        # WeGame 已启动：用 WeGameLauncher 把启动命令发给 WeGame，由 WeGame 拉起游戏
        if wgl:
            ok, msg = launch(wgl)
            return ok, ("已通过 WeGame 启动游戏" if ok else f"WeGame 启动器调用失败：{msg}"), wgl
        if wg:
            ok, msg = launch(wg, ["/StartFor=26"])
            return ok, ("已请求 WeGame 打开英雄联盟页面，请在 WeGame 内点启动" if ok else msg), wg
        return False, "WeGame 正在运行，但未找到英雄联盟 WeGame 启动器", ""

    # WeGame 未启动：先启动 WeGame
    if wg:
        ok, msg = launch(wg, ["/StartFor=26"])
        if not ok:
            return False, f"启动 WeGame 失败：{msg}", ""
        _wait_process(("wegame.exe", "wegameclient.exe"), 8.0)
        if wgl:
            ok2, msg2 = launch(wgl)
            if ok2:
                return True, "WeGame 未运行，已先启动 WeGame 并通过 WeGame 启动游戏", wgl
            return True, f"WeGame 已启动，但自动拉起游戏失败：{msg2}", wg
        return True, "WeGame 未运行，已打开 WeGame 的 LOL 页；请点击 WeGame 里的启动按钮", wg
    if wgl:
        ok, msg = launch(wgl)
        return ok, ("已通过 WeGame 启动器启动" if ok else msg), wgl
    return False, "未找到 WeGame 或英雄联盟 WeGame 启动器（不会回退到纯净客户端）", ""
