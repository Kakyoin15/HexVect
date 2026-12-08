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


def launch_smart(mode: str = "auto", saved: str = "") -> Tuple[bool, str, str]:
    r"""不弹检测框、不扫整盘注册表：按用户选择快速启动。

    mode=wegame: WeGame 没运行先拉 WeGame；已在运行则直接拉 LOL 客户端。
    mode=client: 跳过 WeGame，直接拉 Launcher\Client.exe。
    """
    mode = (mode or "auto").lower()
    if saved and _exists(saved):
        low = saved.lower()
        saved_is_wegame = ("wegame" in low) or low.endswith("webox.exe")
        # WeGame 模式下不能直接复用“上次的纯净客户端路径”，否则会绕过 WeGame
        use_saved = mode == "auto" or (mode == "client" and not saved_is_wegame) or (
            mode == "wegame" and saved_is_wegame
        )
        if use_saved and mode != "wegame":
            return (*launch(saved), saved)
    lol = find_lol_client()
    if mode == "client":
        if not lol:
            return False, r"未找到 Launcher\Client.exe", ""
        return (*launch(lol), lol)
    if mode == "wegame":
        wg = find_wegame()
        if wg:
            # 让 WeGame 自己打开 LOL 页；由 WeGame 的启动按钮拉起游戏，避免走纯净客户端。
            return (*launch(wg, ["/StartFor=26"]), wg)
        if lol:
            return (*launch(lol), lol)
        return False, "未找到 WeGame 或英雄联盟客户端", ""
    # auto：直接拉 LOL 客户端，避免每次启动都枚举进程导致卡顿
    if lol:
        return (*launch(lol), lol)
    wg = find_wegame()
    if wg:
        return (*launch(wg), wg)
    return False, "未找到客户端", ""
