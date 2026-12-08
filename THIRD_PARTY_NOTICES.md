# 第三方声明

## 数据

1. **Riot Data Dragon**（https://ddragon.leagueoflegends.com/）
   用于英雄中文名、称号、定位、攻击距离，装备名称、价格与分类。
   版权归 Riot Games 所有，依 Riot 的开发者政策用于非商业展示。

2. **veyra-assist 公开统计目录**（https://veyra-assist.com/）
   本项目在构建数据包时读取其公开的版本化 JSON（`/data/current.json` 指向的
   `heroes/index.json`、`augments/index.json`、`heroes/<id>.json` 与 `icons/*.webp`），
   用于生成离线统计快照（胜率、选取率、分轮、组合、海克斯×装备）。
   该数据为第三方聚合统计，著作权归其作者；本项目仅作个人学习与非商业参考，
   并在界面上明确标注来源与快照日期。若作者不希望被引用，删除 `app/data/` 中相应
   数据并自行替换即可（见 `docs/data-source.md`）。

3. **aramkit.cn**（https://aramkit.cn/zh-CN/rating）
   仅作为「隐藏分」产品的参考，未抓取其 `/api/`（其 robots.txt 明确 Disallow）。
   如需接入请使用其授权方式。

## 软件

- PySide6 / Qt 6 —— LGPLv3
- Pillow —— HPND
- NumPy —— BSD-3-Clause
- mss —— MIT
- requests —— Apache-2.0
- psutil —— BSD-3-Clause
- winrt-runtime（PyWinRT）—— MIT
- （可选）RapidOCR / onnxruntime —— Apache-2.0 / MIT

## 商标

《英雄联盟》《League of Legends》及所有相关素材、名称、图标版权归 Riot Games 所有。
本项目为非官方工具，与 Riot Games、腾讯游戏无任何关联，不提供任何形式的担保。
