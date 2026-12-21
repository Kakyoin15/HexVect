# HexVect v1.5.2

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.5.2.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.5.2.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.5.2.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.5.2.zip) |

**安装说明**
- 安装版默认装到 `%LOCALAPPDATA%\Programs\HexVect`，**不需要管理员权限**；
- 卸载时保留 `%APPDATA%\HexVect` 中的设置、战绩与截图；
- 两个版本功能一致；网吧/无法安装的电脑请用免安装版；
- 未做代码签名，Windows SmartScreen 可能提示“Windows 已保护你的电脑”：点“更多信息 → 仍要运行”。

**校验值（SHA-256）**
- `HexVect_Setup_1.5.2.exe`：`802AC06B74A503383DDD2D6C962B27BC988187A033CF6D2A8545B962630A5594`
- `HexVect_Windows_v1.5.2.zip`：`22948FAF90A095FEDA9204AB7D730BD6C1761B8B3E8AF49471ECEC5689B89EC1`
- `HexVect.exe`：`6122B22D0A77EF0BA648E6E25DD2A188CD9FB49ECAF73B1202BD7A4BFE821A86`

## 本版更新

- 删除左上角品牌块的旧副标题「最終的な兵器AL 测试版」；
- 品牌块按两行文字重新排版：Logo 32px、`HexVect` 17px 粗体、`ASSIST · v1.5.2` 9px，垂直居中；
- 其余界面与功能不变；
- 提供安装版与免安装版。

## 1.5.1 主要更新

- 删除彩蛋视频（`easter.mp4` 与连点 Logo 播放逻辑），不再打包 QtMultimedia/视频解码组件；
- 保留搜索框文字彩蛋（输入「提莫」）。

## 1.5.0 主要更新

- 启动方式：纯客户端/自动默认纯净版；WeGame 版先确保 WeGame 启动，再通过 WeGameLauncher 让 WeGame 拉起游戏，不回退纯净版；
- 结算“点赞队友”：后台线程执行、取消自动返回房间，结果提示不被刷新覆盖；
- 游戏内海克斯浮层恢复在三张卡下方并加大美化；选人阶段合并面板仍在外侧左侧显示。

## 仓库

- 源码与反馈：[Kakyoin15/HexVect](https://github.com/Kakyoin15/HexVect)
- 构建：`python build/build_exe.py`（目录版）→ `python build/build_installer.py`（安装版）
