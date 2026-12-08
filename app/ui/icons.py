"""图标加载：官方 Data Dragon CDN + 本地磁盘缓存 + 内存缓存，全部异步，绝不阻塞界面。"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from PySide6.QtCore import QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPixmap

from ..core import paths
from ..core.theme import TIER_COLORS
from ..services.dataset import get_dataset

DD_BASE = "https://ddragon.leagueoflegends.com/cdn"
_PROXIES = None


def configure_proxy(mode: str, url: str = "") -> None:
    """仅影响 Data Dragon 下载；本地 LCU 永远直连。"""
    global _PROXIES
    if mode == "manual" and url:
        _PROXIES = {"http": url, "https": url}
    elif mode == "off":
        _PROXIES = None
    else:
        _PROXIES = None


class _Downloader(QRunnable):
    def __init__(self, url: str, dest, owner: "IconStore", kind: str, key) -> None:
        super().__init__()
        self.url, self.dest, self.owner, self.kind, self.key = url, dest, owner, kind, key

    def run(self) -> None:
        try:
            import requests

            r = requests.get(self.url, timeout=12, proxies=_PROXIES)
            if r.status_code == 200 and r.content:
                self.dest.write_bytes(r.content)
                self.owner._loaded.emit(self.kind, self.key, str(self.dest))
        except Exception:  # noqa: BLE001
            pass


class IconStore(QObject):
    _loaded = Signal(str, object, str)

    def __init__(self, enabled: bool = True, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.ds = get_dataset()
        self._icon_dir = paths.icon_cache_dir()
        self.enabled = enabled
        self.cache: Dict[Tuple[str, object], QPixmap] = {}
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(min(4, self.pool.maxThreadCount()))
        self._pending: set = set()
        self.ver = str(self.ds.meta.get("ddragon") or "16.23.1")
        self._loaded.connect(self._on_loaded)

    # ---------------- URL
    SPELL_FILES = {
        1: "SummonerBoost", 3: "SummonerExhaust", 4: "SummonerFlash", 6: "SummonerHaste",
        7: "SummonerHeal", 11: "SummonerSmite", 12: "SummonerTeleport", 13: "SummonerMana",
        14: "SummonerDot", 21: "SummonerBarrier", 32: "SummonerSnowball", 39: "SummonerSnowURFSnowball_Mark",
    }

    def _url(self, kind: str, key) -> Optional[str]:
        if kind == "champ":
            c = self.ds.champ(key)
            alias = (c or {}).get("alias")
            if not alias:
                return None
            return f"{DD_BASE}/{self.ver}/img/champion/{alias}.png"
        if kind == "spell":
            name = self.SPELL_FILES.get(int(key or 0))
            return f"{DD_BASE}/{self.ver}/img/spell/{name}.png" if name else None
        if kind == "item":
            return f"{DD_BASE}/{self.ver}/img/item/{key}.png"
        if kind == "profile":
            return f"{DD_BASE}/{self.ver}/img/profileicon/{int(key)}.png"
        if kind == "aug":
            return None
        return None

    def _path(self, kind: str, key):
        if kind == "aug":
            return paths.data_dir() / "aug_icons" / f"{int(key)}.png"
        return paths.icon_cache_dir() / f"{kind}_{key}_{self.ver}.png"

    # ---------------- 对外
    def splash(self, cid: int) -> Optional[QPixmap]:
        """英雄原画（Data Dragon splash），用于背景。"""
        c = self.ds.champ(cid) or {}
        alias = c.get("alias")
        if not alias:
            return None
        key = f"splash_{alias}_{self.ver}"
        dest = paths.icon_cache_dir() / f"{key}.jpg"
        if dest.exists():
            pm = QPixmap(str(dest))
            if not pm.isNull():
                return pm
        url = f"{DD_BASE}/{self.ver}/img/champion/splash/{alias}_0.jpg"
        if self.enabled and key not in self._pending:
            self._pending.add(key)
            self.pool.start(_Downloader(url, dest, self, "splash", cid))
        return None

    def spell(self, sid: int, size: int = 48) -> Optional[QPixmap]:
        return self._get("spell", int(sid or 0), size)

    def champion(self, cid: int, size: int = 96) -> Optional[QPixmap]:
        return self._get("champ", int(cid), size)

    def item(self, iid: int, size: int = 48) -> Optional[QPixmap]:
        pm = self._get("item", int(iid), size)
        if pm is None and int(iid) >= 10000:
            # 海克斯大乱斗的 22xxxx 装备图标通常与基础装备共用
            pm = self._get("item", int(iid) % 10000, size)
        return pm

    def profile(self, icon_id: int, size: int = 64) -> Optional[QPixmap]:
        """玩家头像（profile icon），与好友头像同一套 CDN 资源。"""
        if not icon_id:
            return None
        return self._get("profile", int(icon_id), size)

    def augment(self, aid: int, size: int = 64) -> Optional[QPixmap]:
        """海克斯图标随离线数据包分发，只读本地文件。"""
        return self._get("aug", int(aid), size)

    def _get(self, kind: str, key, size: int) -> Optional[QPixmap]:
        ck = (kind, key)
        pm = self.cache.get(ck)
        if pm is not None:
            return pm
        if kind in ("champ", "item"):
            local = paths.data_dir() / ("champ_icons" if kind == "champ" else "item_icons") / f"{int(key)}.png"
            if local.exists():
                pm = QPixmap(str(local))
                if not pm.isNull():
                    self.cache[ck] = pm
                    return pm
        p = self._path(kind, key)
        p_alt = None
        if kind == "profile":
            p_alt = paths.icon_cache_dir() / f"profile_{int(key)}_{self.ver}.jpg"
        if p.exists() or (p_alt is not None and p_alt.exists()):
            pm = QPixmap(str(p if p.exists() else p_alt))
            if not pm.isNull():
                self.cache[ck] = pm
                return pm
        if not self.enabled or ck in self._pending:
            return None
        url = self._url(kind, key)
        if not url:
            return None
        self._pending.add(ck)
        self.pool.start(_Downloader(url, p, self, kind, key))
        return None

    def _on_loaded(self, kind: str, key, path: str) -> None:
        self._pending.discard((kind, key))
        pm = QPixmap(path)
        if not pm.isNull():
            self.cache[(kind, key)] = pm

    # ---------------- 占位图
    @staticmethod
    def placeholder(size: int, text: str, tier: str = "", dark: bool = True) -> QPixmap:
        dpr = 1.0
        pm = QPixmap(int(size * dpr), int(size * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base = QColor("#1B2230") if dark else QColor("#E8EDF4")
        p.setBrush(base)
        p.setPen(Qt.PenStyle.NoPen)
        r = size * 0.28
        p.drawRoundedRect(0, 0, size, size, r, r)
        col = QColor(TIER_COLORS.get(tier, "#5D6B7E"))
        p.setBrush(QColor(col.red(), col.green(), col.blue(), 70))
        p.drawRoundedRect(0, 0, size, size, r, r)
        f = QFont("Microsoft YaHei UI", int(max(8, size * 0.34)))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor("#DCE5F0") if dark else QColor("#2A3546"))
        p.drawText(pm.rect(), Qt.AlignmentFlag.AlignCenter, (text or "?")[:1])
        p.end()
        return pm


_store: Optional[IconStore] = None


def get_icons(enabled: bool = True) -> IconStore:
    global _store
    if _store is None:
        _store = IconStore(enabled)
    else:
        _store.enabled = enabled
    return _store
