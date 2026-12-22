# HexVect v1.6.0

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化功能首次启动**默认全部关闭**，可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.6.0.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.6.0.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.6.0.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.6.0.zip) |

**安装说明**
- 安装版默认装到 `%LOCALAPPDATA%\Programs\HexVect`，**不需要管理员权限**；
- 卸载时保留 `%APPDATA%\HexVect` 中的设置、战绩与截图；
- 两个版本功能一致；网吧/无法安装的电脑请用免安装版；
- 未做代码签名，Windows SmartScreen 可能提示“Windows 已保护你的电脑”：点“更多信息 → 仍要运行”。

**校验值（SHA-256）**
- `HexVect_Setup_1.6.0.exe`：`30A2B343748A9E7A5DB9B4E2324ADDE0A920A7B349FA8AF121B274952B9585BC`
- `HexVect_Windows_v1.6.0.zip`：`6237B86A9CC39E419EB7A2D2D3B79C6B5C1FB21EC6CF78878929F7020AA63D98`
- `HexVect.exe`：`3FDD2DF1859BFF6354F2663C65C1F27732D34035B96070221099BDC650712021`

## 本版更新

- **自动化默认关闭修复**：首次启动总开关/自动接受/自动点赞/自动返回房间全部关闭，与 README 风险须知和 SAFETY 文档一致；移除了“全关配置被旧迁移强制开启”的逻辑，已有用户配置保持原样。
- **隐藏开发者模式**：设置 → 关于页不再显示“点击 5 次开启开发者模式”的隐藏开关（旧开关本来也没有实际功能）。
- **启动强提醒无边框模式**：每次启动弹出醒目提醒，要求游戏「窗口模式」选「无边框」；带「不再重复提醒」按钮（设置 → 浮层 → 启动提醒无边框模式 可重新开启）。
- **奖励与任务**：
  - 任务显示全部子目标进度与奖励，区分进行中 / 可领取 / 已完成；
  - 「一键领取」处理可领任务（`SELECT_REWARDS`）、待选奖励（`lol-rewards`）、事件/通行证、可兑换战利品；
  - 可领任务旁有单独「领取」按钮；读取与领取均在后台线程，不卡界面；只调用官方本地 LCU 接口，失败如实提示。
- **首页最近战绩**：删除无标签的伤害数字；本人为胜方综合评分最高者时显示金色 `MVP`。
- **战绩详情**：修复表头「伤害/承伤/经济/装备」与下方数据列错位，数值与表头统一右对齐，装备表头与图标对齐。
- **海克斯技能栏**：窄栏不再缩写成“胜/选/益”，补全百分号并改为两行“胜率 xx.x% · 选取 xx.x% / 收益率 +x.x%”。
- **数据更新**：Data Dragon 仍为最新 16.24.1（国服 26.24，无新补丁）；统计快照从 2026-12-11 更新到 **2026-12-20**（veyra-assist 公开目录，与 aramkit 公开评级页一致；未调用其 robots 禁止的 `/api/`）。
- **低配运行**：保持 25ms 轻量节拍、OCR 节流/差分门控、页面懒加载、奖励读取/领取后台线程；低配电脑建议在 设置 → 性能 选「低配优先」。
- 1.5.x 的品牌块调整、去视频彩蛋、WeGame 启动/结算点赞/海克斯浮层修复全部保留。

## 仓库

- 源码与反馈：[Kakyoin15/HexVect](https://github.com/Kakyoin15/HexVect)
- 构建：`python build/build_exe.py`（目录版）→ `python build/build_installer.py`（安装版）
