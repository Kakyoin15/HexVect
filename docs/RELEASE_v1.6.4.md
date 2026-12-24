# HexVect v1.6.4

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化功能首次启动**默认全部关闭**，可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.6.4.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.6.4.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.6.4.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.6.4.zip) |

**校验值（SHA-256）**
- `HexVect_Setup_1.6.4.exe`：`864FE696CCA072430D43B5F70B3D81A0663765560F2980D744D68EB35E852E29`
- `HexVect_Windows_v1.6.4.zip`：`3D891DA131762494C8BAA5465AC0C518E2F35A9D7690B673F92FC49E8CD4E954`
- `HexVect.exe`：`2DBFDFEC6D0DCA737445AB0044A3F39B7B9756CA78447F17441EA1C2B7A75BFF`

## 本版修复：识别不到客户端 / 重启也连不上

- **旧连接卡死自动恢复**：旧版一旦持有失效的 `LcuClient`（客户端重启、换端口、加载中请求超时），`phase()` 一直为空也不会丢弃旧连接、不再重新发现，软件永久停在“未连接”。现在连续 3 次空响应（约 1.5 秒）自动丢弃旧 client 并立即重新检测。
- **残留 lockfile 不再挡住发现**：旧版找到第一个 lockfile 就直接返回；若旧安装目录残留了失效 lockfile，新客户端在别的目录也连不上。现在所有候选（指定目录、常见目录、进程目录/进程参数、各盘符安装目录）都先 `alive()` 验证，失效的自动跳过继续找。
- **扫描全部盘符与更多路径**：不再写死 C~F 盘，自动扫描本机所有盘符的 `Riot Games`、`WeGameApps`、`WeGame`、`腾讯游戏`、`Program Files`、`Games` 等常见目录（有界深度，不拖慢低配机），并补充更多 WeGame 默认路径。
- **去掉 20 秒负缓存**：没找到客户端后不再 20 秒内跳过扫描，客户端启动后最多约 5 秒自动连上。
- **权限提示**：若客户端以管理员身份运行导致进程参数读取被拒绝，失败提示会明确提示“请右键 HexVect → 以管理员身份运行”。
- **首页新增「重新检测客户端」按钮**：点击立即清空旧连接与发现缓存，在后台线程重新扫描本机程序并验证客户端在线状态；按钮显示“检测中…”，成功或失败都有 toast 与运行日志，不卡界面。

## 保留

- 1.6.3 的低配卡顿修复（LCU 轮询与屏幕捕获全部后台线程、低配自动降载）；
- 1.6.2 / 1.6.1 / 1.6.0 的全部功能与修复。
