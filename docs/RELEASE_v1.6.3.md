# HexVect v1.6.3

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化功能首次启动**默认全部关闭**，可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.6.3.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.6.3.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.6.3.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.6.3.zip) |

**校验值（SHA-256）**
- `HexVect_Setup_1.6.3.exe`：`62DE49E45BB3CFC2A27466DFA5A8441B336DE7F6A2174F093C2D5BF393D83DCD`
- `HexVect_Windows_v1.6.3.zip`：`134926A13101FB7835562F0D6B2556AFB0129D7F0C374640D76FDA7B1590CAA8`
- `HexVect.exe`：`4873D59D70AC0B1E237D39517157B17DAC930758CB059959B953EB3198605C7B`

## 本版修复：低配电脑（如 1650S 主机）对局时卡到点不动软件

**根因**：不是显卡性能不够，而是旧版把耗时操作放在 UI 主线程同步执行：
- 每 0.5 秒同步请求 LCU（客户端忙/加载时单次可卡数百毫秒到数秒），首次客户端发现与首次历史导入也在 UI 线程；
- 每约 0.1 秒同步抓屏（mss 一次抓 3~5 个区域）+ numpy 缩放/差分/选人卡二值化预处理；
- 自动接受对局后的 `sleep(300ms)` 延时就发生在主线程。
低配 CPU 会被占满，表现为“软件点不动、游戏里功能不响应”；3060/4060 主机 CPU 更强，所以没暴露。

**修复**：
- 新增 `_LcuPoller` 后台线程：LCU 状态轮询、客户端发现、历史导入全部移出 UI 线程；
- 新增 `_ScreenPoller` 后台线程（自带 `ScreenCapture`）：抓屏、缩放、差分门控、选人图预处理全部在后台，UI 仅消费 OCR/LCU 结果；
- 主线程 `_tick` 只保留轻量过期状态检查；自动接受延时不再阻塞 UI；自动点赞后的延迟返回房间改用 `threading.Timer`；
- 低配自动降载：≤8 线程或选择「低配优先」进入 `_very_lite`，对局海克斯轮询 0.12~0.20s、选人 0.12~0.16s；切档位立即生效。
- 验证：后台模拟 LCU 阻塞 0.8 秒时，UI 定时器仍稳定 20ms 节拍（1 秒 49 次，最大间隔 21.2ms）；回归 47 项通过。

**低配电脑建议**：设置 → 性能 → 低配优先；游戏使用无边框模式；关闭不用的浮层；背景用默认纯色；若仍卡顿，把 `%APPDATA%\HexVect\perf.log` 发给开发者（>0.8 秒卡顿会自动记录各线程栈）。

## 保留

1.6.2 的拖边框优化、全屏侧栏填充、条件概率查询、大区颜色、战绩间距，以及 1.6.1 / 1.6.0 的全部功能与修复均保留。
