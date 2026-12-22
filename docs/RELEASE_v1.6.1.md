# HexVect v1.6.1

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化功能首次启动**默认全部关闭**，可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.6.1.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.6.1.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.6.1.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.6.1.zip) |

**安装说明**
- 安装版默认装到 `%LOCALAPPDATA%\Programs\HexVect`，**不需要管理员权限**；
- 卸载时保留 `%APPDATA%\HexVect` 中的设置、战绩与截图；
- 两个版本功能一致；网吧/无法安装的电脑请用免安装版；
- 未做代码签名，Windows SmartScreen 可能提示“Windows 已保护你的电脑”：点“更多信息 → 仍要运行”。

**校验值（SHA-256）**
- `HexVect_Setup_1.6.1.exe`：`392188B5C2B2C9F115DAA82A02C56875D6B7C56F40C31CDA9AA10E53C1A18576`
- `HexVect_Windows_v1.6.1.zip`：`2ED550D9E60ECB17DAFBE5E0F27A05811816D0DE08D606A582D2C8F34469F81B`
- `HexVect.exe`：`45DC0F7CDA061806A40386E9A66CCBA9F623A2C8966539956C89EEE37EB033B6`

## 本版更新

- **战绩页**：队伍汇总「击杀 / 经济 / 推塔 / 视野」整行完整显示，不再出现“推塔 0 · ...”省略号；修复对局详情海克斯图标为空六边形（过滤旧记录里的 0 占位，显示真实图标，鼠标悬停显示海克斯名称与说明）。
- **工具箱**：删除「开启宝箱」按钮及对应后端；「海克斯稀有度概率」改为可按阶段 + 稀有度查询（数据 ARAMKit 16.24 / 2026-12-20：第 1 选黄金 60.7%、棱彩 27.8%、白银 11.5%，黄金最多）。
- **英雄数据**：收紧英雄头像与下方胜率/选取率的间距。
- **窗口自适应**：首页命令栏两行布局、指标卡窄屏 2×2、双栏按断点堆叠、滚动页横向滚动兜底；实测 1040×720 无内容被裁切。
- **首页与侧栏**：自动化胶囊与「不注入 · 不读内存」胶囊加大；客户端自动化改 2×2 网格且总开关排第一格；全屏/大窗口侧栏新增「悬浮窗快捷键」卡（矮窗口自动隐藏）。
- **自动接受对局**：同一次 ReadyCheck 只自动接受并提示一次「已自动接受对局」，不再连弹。
- 1.6.0 的奖励任务领取、自动化默认关闭、启动无边框强提醒、数据 2026-12-20 等全部保留。

## 仓库

- 源码与反馈：[Kakyoin15/HexVect](https://github.com/Kakyoin15/HexVect)
- 构建：`python build/build_exe.py`（目录版）→ `python build/build_installer.py`（安装版）
