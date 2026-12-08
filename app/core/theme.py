"""主题系统：深/浅/跟随系统 + 多套预设色板 + 强调色，统一生成 QSS 与绘图用色值。"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field, asdict
from typing import Dict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication


# ---------------------------------------------------------------- 色板定义
@dataclass
class Palette:
    id: str
    label: str
    mode: str  # dark | light
    bg0: str
    bg1: str
    bg2: str
    bg3: str
    line: str
    line2: str
    text: str
    text2: str
    text3: str
    shadow: str = "#000000"


PALETTES: Dict[str, Palette] = {
    # 深色：金色——暖黑 + 鎏金，默认外观
    "gold": Palette(
        "gold", "金色", "dark",
        bg0="#0F0D09", bg1="#15120D", bg2="#1C1810", bg3="#282216",
        line="#3A3022", line2="#5A4A33",
        text="#F4E8CE", text2="#CBB994", text3="#8F7D5F",
    ),
    # 浅色：白色
    "white": Palette(
        "white", "白色", "light",
        bg0="#F2F3F5", bg1="#FAFBFC", bg2="#FFFFFF", bg3="#ECEFF3",
        line="#E0E4E9", line2="#C7CED6",
        text="#14181D", text2="#4C545E", text3="#8A939E",
        shadow="#AEB6BF",
    ),
    # 深色：蓝色
    "blue": Palette(
        "blue", "蓝色", "dark",
        bg0="#0A1220", bg1="#0E1828", bg2="#12202F", bg3="#182A3C",
        line="#1E3247", line2="#2B4761",
        text="#E6EFFA", text2="#9DB3CC", text3="#69829C",
    ),
    # 浅色：银白——冷中性灰白，极简，不要暖黄
    "silver": Palette(
        "silver", "银白", "light",
        bg0="#F2F3F5", bg1="#FAFBFC", bg2="#FFFFFF", bg3="#ECEFF3",
        line="#E0E4E9", line2="#C7CED6",
        text="#14181D", text2="#4C545E", text3="#8A939E",
        shadow="#AEB6BF",
    ),
    # 兼容旧配置名，指向银白
    "paper": Palette(
        "paper", "银白", "light",
        bg0="#F2F3F5", bg1="#FAFBFC", bg2="#FFFFFF", bg3="#ECEFF3",
        line="#E0E4E9", line2="#C7CED6",
        text="#14181D", text2="#4C545E", text3="#8A939E",
        shadow="#AEB6BF",
    ),
    # 深色：曜黑——近黑中性，低饱和，极简
    "ink": Palette(
        "ink", "曜黑", "dark",
        bg0="#0E0F10", bg1="#141517", bg2="#191B1D", bg3="#222528",
        line="#2A2D31", line2="#3A3E44",
        text="#ECEDEF", text2="#A6ABB2", text3="#737982",
    ),
    # 深色：深海
    "abyss": Palette(
        "abyss", "深海", "dark",
        bg0="#0A1220", bg1="#0E1828", bg2="#12202F", bg3="#182A3C",
        line="#1E3247", line2="#2B4761",
        text="#E6EFFA", text2="#9DB3CC", text3="#69829C",
    ),
}

ACCENTS = {
    "jade": ("墨绿", "#1B7F6F", "#0E5E51"),
    "amber": ("琥珀", "#C08A2E", "#8F6418"),
    "clay": ("绛红", "#BE5545", "#8F3A2E"),
    "indigo": ("靛青", "#456E9C", "#2C4E73"),
    "graphite": ("石墨", "#6E7378", "#4B5055"),
}

# 旧配置迁移：老 key 映射到新 key，避免升级后设置失效
LEGACY_ACCENTS = {"hextech": "jade", "prismatic": "amber", "gold": "amber", "crimson": "clay", "azure": "indigo"}
LEGACY_PALETTES = {"mica": "silver", "obsidian": "ink", "sand": "silver"}

TIER_COLORS = {
    "S": "#E7B04A",
    "A": "#A78BFA",
    "B": "#4C9EEB",
    "C": "#71809A",
    "D": "#5A6676",
}
RARITY_COLORS = {
    "prismatic": "#C084FC",
    "gold": "#E5B053",
    "silver": "#A9B6C8",
}
RARITY_CN = {"prismatic": "棱彩", "gold": "黄金", "silver": "白银"}


def wr_color(rate: float | None) -> str:
    """胜率着色：国服习惯「暖色=更强」，低胜率用青灰，避免一屏红绿刺眼。"""
    if rate is None:
        return "#7C8A9C"
    if rate >= 0.560:
        return "#E4572E"
    if rate >= 0.525:
        return "#E0913C"
    if rate >= 0.492:
        return "#95A3B6"
    if rate >= 0.470:
        return "#4FA3B8"
    return "#3E9C8F"


def _rgba(color: str, alpha: float) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{max(0.0, min(1.0, alpha)):.2f})"


def _mix(a: str, b: str, t: float) -> str:
    ca, cb = QColor(a), QColor(b)
    r = round(ca.red() + (cb.red() - ca.red()) * t)
    g = round(ca.green() + (cb.green() - ca.green()) * t)
    bl = round(ca.blue() + (cb.blue() - ca.blue()) * t)
    return QColor(r, g, bl).name()


@dataclass
class Theme:
    palette: Palette
    accent: str
    accent2: str
    fonts: Dict[str, str] = field(default_factory=dict)

    # ---- 派生色
    @property
    def bg0(self) -> str: return self.palette.bg0
    @property
    def bg1(self) -> str: return self.palette.bg1
    @property
    def bg2(self) -> str: return self.palette.bg2
    @property
    def bg3(self) -> str: return self.palette.bg3
    @property
    def line(self) -> str: return self.palette.line
    @property
    def line2(self) -> str: return self.palette.line2
    @property
    def text(self) -> str: return self.palette.text
    @property
    def text2(self) -> str: return self.palette.text2
    @property
    def text3(self) -> str: return self.palette.text3
    @property
    def is_dark(self) -> bool: return self.palette.mode == "dark"
    @property
    def accent_soft(self) -> str:
        return _mix(self.bg2, self.accent, 0.16 if self.is_dark else 0.12)
    @property
    def accent_line(self) -> str:
        return _mix(self.bg2, self.accent, 0.45 if self.is_dark else 0.35)
    @property
    def hover(self) -> str:
        return _mix(self.bg2, self.text, 0.05 if self.is_dark else 0.04)
    @property
    def overlay_bg(self) -> str:
        return "rgba(13,16,21,0.86)" if self.is_dark else "rgba(252,253,255,0.90)"
    @property
    def overlay_line(self) -> str:
        return "rgba(255,255,255,0.10)" if self.is_dark else "rgba(16,24,40,0.10)"

    def font(self, size: int = 10, weight: int = 400, numeric: bool = False,
             serif: bool = False) -> QFont:
        if serif:
            family = self.fonts.get("serif") or self.fonts["nump"]
        else:
            family = self.fonts["nump"] if numeric else self.fonts["ui"]
        f = QFont(family, size)
        f.setWeight(QFont.Weight(weight))
        if numeric:
            f.setStyleHint(QFont.StyleHint.SansSerif)
        return f

    def qss(self) -> str:
        p, a = self.palette, self.accent
        return f"""
* {{ outline: none; }}
QWidget {{
    color: {p.text};
    font-family: "{self.fonts['ui']}";
    font-size: 13px;
}}
QMainWindow, QDialog, #Root {{ background: {p.bg0}; }}
#Sidebar {{ background: {_rgba(p.bg1, 0.80)}; border-right: 1px solid {_rgba(p.line, 0.72)}; }}
#ContentArea {{ background: {_rgba(p.bg0, 0.36)}; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p.line2}; border-radius: 4px; min-height: 32px; }}
QScrollBar::handle:vertical:hover {{ background: {_mix(p.line2, p.text, .18)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p.line2}; border-radius: 4px; min-width: 32px; }}

QLineEdit {{
    background: {p.bg3};
    border: 1px solid {p.line};
    border-radius: 9px;
    padding: 7px 11px;
    selection-background-color: {_mix(a, p.bg3, .45)};
    color: {p.text};
}}
QLineEdit:focus {{ border: 1px solid {self.accent_line}; background: {_mix(p.bg3, p.bg0, .35)}; }}
QLineEdit::placeholder {{ color: {p.text3}; }}

QPushButton {{
    background: {p.bg3};
    border: 1px solid {p.line};
    border-radius: 9px;
    padding: 7px 14px;
    color: {p.text};
}}
QPushButton:hover {{ background: {self.hover}; border-color: {p.line2}; }}
QPushButton:pressed {{ background: {_mix(p.bg3, p.bg0, .25)}; }}
QPushButton:disabled {{ color: {p.text3}; background: {p.bg2}; border-color: {p.line}; }}
QPushButton#Primary {{
    background: {a}; border: 1px solid {a}; color: {('#0B1015' if self.is_dark else '#FFFFFF')};
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {_mix(a, '#FFFFFF', .12)}; }}
QPushButton#Ghost {{ background: transparent; border: 1px solid transparent; color: {p.text2}; }}
QPushButton#Ghost:hover {{ background: {self.hover}; color: {p.text}; }}
QPushButton#Seg {{
    background: transparent; border: none; border-radius: 7px; color: {p.text2};
    padding: 6px 12px;
}}
QPushButton#Seg:hover {{ background: {self.hover}; color: {p.text}; }}
QPushButton#Seg:checked {{ background: {self.accent_soft}; color: {a if self.is_dark else _mix(a, '#000000', .25)}; font-weight: 600; }}

QSpinBox, QDoubleSpinBox {{
    background: {p.bg3}; border: 1px solid {p.line}; border-radius: 7px;
    padding: 3px 6px; color: {p.text}; min-height: 20px;
}}
QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {p.line2}; }}
QSpinBox::up-button, QSpinBox::down-button,
QSpinBox::up-arrow, QSpinBox::down-arrow {{ width: 0; height: 0; border: none; image: none; }}

QPlainTextEdit, QTextEdit {{
    background: {p.bg1}; border: 1px solid {p.line}; border-radius: 9px;
    color: {p.text2}; padding: 6px; selection-background-color: {self.accent_soft};
}}

QComboBox {{
    background: {p.bg3}; border: 1px solid {p.line}; border-radius: 9px;
    padding: 6px 10px; min-height: 20px; color: {p.text};
}}
QComboBox:hover {{ border-color: {p.line2}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: none; border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid {p.text2}; margin-right: 8px; }}
QComboBox QAbstractItemView {{
    background: {p.bg1}; border: 1px solid {p.line2}; border-radius: 8px;
    selection-background-color: {self.accent_soft}; selection-color: {p.text}; padding: 4px;
    outline: none;
}}

QCheckBox {{ spacing: 8px; color: {p.text2}; }}
QCheckBox::indicator {{
    width: 17px; height: 17px; border-radius: 5px;
    border: 1px solid {p.line2}; background: {p.bg3};
}}
QCheckBox::indicator:hover {{ border-color: {a}; }}
QCheckBox::indicator:checked {{ background: {a}; border-color: {a}; image: none; }}

QToolTip {{
    background: {p.bg1}; color: {p.text}; border: 1px solid {p.line2};
    border-radius: 8px; padding: 6px 9px;
}}
QMenu {{ background: {p.bg1}; border: 1px solid {p.line2}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 6px 18px; border-radius: 6px; color: {p.text2}; }}
QMenu::item:selected {{ background: {self.accent_soft}; color: {p.text}; }}

QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {p.line2}; }}
QSlider::handle:horizontal {{
    background: {a}; width: 14px; height: 14px; margin: -6px 0; border-radius: 7px;
}}
QSlider::sub-page:horizontal {{ background: {a}; border-radius: 2px; }}

#Card {{ background: {p.bg2}; border: 1px solid {p.line}; border-radius: 14px; }}
#Hairline {{ background: {p.line}; max-height: 1px; min-height: 1px; border: none; }}
#PageTitle {{ font-size: 22px; font-weight: 700; color: {p.text}; }}
#PageSub {{ color: {p.text3}; font-size: 12px; }}
#SectionTitle {{ font-size: 14px; font-weight: 600; color: {p.text}; }}
#Caption {{ color: {p.text3}; font-size: 11px; }}
#Muted {{ color: {p.text2}; }}
#Chip {{
    background: {p.bg3}; border: 1px solid {p.line}; border-radius: 8px;
    padding: 2px 8px; color: {p.text2}; font-size: 11px;
}}
QProgressBar {{
    background: {p.bg3}; border: none; border-radius: 3px; height: 6px; text-align: center;
}}
QProgressBar::chunk {{ background: {a}; border-radius: 3px; }}

QSplitter::handle {{ background: transparent; }}
"""


# ---------------------------------------------------------------- 系统主题探测
def system_is_dark() -> bool:
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as k:
                v, _ = winreg.QueryValueEx(k, "AppsUseLightTheme")
                return int(v) == 0
        except Exception:  # noqa: BLE001
            return True
    return True


def resolve_fonts() -> Dict[str, str]:
    fams = set(QFontDatabase.families())
    def pick(*names: str, default: str) -> str:
        for n in names:
            if n in fams:
                return n
        return default

    ui = pick("Microsoft YaHei UI", "微软雅黑", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", default="Microsoft YaHei UI")
    num = pick("Bahnschrift", "Segoe UI Variable Display", "DIN Alternate", "Segoe UI", default=ui)
    serif = pick("Cambria", "Constantia", "Georgia", "Times New Roman", default=num)
    mono = pick("Cascadia Mono", "Consolas", "JetBrains Mono", default="Consolas")
    return {"ui": ui, "nump": num, "serif": serif, "mono": mono}


def build_theme(mode: str, palette_id: str, accent_key: str) -> Theme:
    palette_id = LEGACY_PALETTES.get(palette_id, palette_id)
    accent_key = LEGACY_ACCENTS.get(accent_key, accent_key)
    pal = PALETTES.get(palette_id) or PALETTES["paper"]
    # 「跟随系统」或显式模式与色板模式冲突时，切换到同模式的首选色板
    if mode in ("dark", "light") and pal.mode != mode:
        fallback = [p for p in PALETTES.values() if p.mode == mode]
        pal = fallback[0] if fallback else pal
    _, a1, a2 = ACCENTS.get(accent_key, ACCENTS["jade"])
    return Theme(palette=pal, accent=a1, accent2=a2, fonts=resolve_fonts())


def apply_theme(app: QApplication, theme: Theme) -> None:
    app.setStyleSheet(theme.qss())
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.bg0))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.text))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme.bg1))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme.text))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme.bg3))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme.text))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme.accent))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor(theme.bg0))
    app.setPalette(pal)
    app.setFont(theme.font(10))
