# HexVect v1.5.1

《英雄联盟》国服「海克斯大乱斗」桌面助手 · Windows 10/11 x64

> 非官方工具，与 Riot Games、腾讯游戏无任何关联。自动化可能违反游戏用户协议，请先阅读 [风险须知](https://github.com/Kakyoin15/HexVect/blob/main/docs/SAFETY.md)，建议先用小号测试。

## 下载

| 版本 | 适合 | 安装包 |
|---|---|---|
| **安装版（推荐）** | 普通玩家：双击安装，自动创建开始菜单/桌面快捷方式与卸载入口 | [HexVect_Setup_1.5.1.exe](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Setup_1.5.1.exe) |
| **免安装版（网吧/绿色版）** | 解压即用；网吧、多机、U 盘 | [HexVect_Windows_v1.5.1.zip](https://github.com/Kakyoin15/HexVect/releases/latest/download/HexVect_Windows_v1.5.1.zip) |

**安装说明**
- 安装版默认装到 `%LOCALAPPDATA%\Programs\HexVect`，**不需要管理员权限**；
- 卸载时保留 `%APPDATA%\HexVect` 中的设置、战绩与截图；
- 两个版本功能一致；网吧/无法安装的电脑请用免安装版；
- 未做代码签名，Windows SmartScreen 可能提示“Windows 已保护你的电脑”：点“更多信息 → 仍要运行”。

**校验值（SHA-256）**
- `HexVect_Setup_1.5.1.exe`：`89E55552AAF844B4EB5AC29B44ED577BBEBE51F2FC3894E635A7FF36460FE463`
- `HexVect_Windows_v1.5.1.zip`：`64AE23147D56C53485EE868214D80E3FA7B9BA08676178B7D5542E571F7162A2`
- `HexVect.exe`：`3E5D9970A1DD037FE8A5FFDF9C6D0CB61A2D63FDBADAF91B347B3652305C2801`

## 本版更新

- 新增 Windows 安装版（Inno Setup，当前用户安装、无需管理员，带开始菜单/桌面快捷方式与卸载器）；
- 删除彩蛋视频：移除随包 `easter.mp4` 和连点 Logo 播放视频的逻辑，不再打包 QtMultimedia/视频解码组件；
- 保留搜索框文字彩蛋（输入「提莫」）。

## 1.5.0 主要更新

- 启动方式：纯客户端/自动默认纯净版；WeGame 版在 WeGame 未运行时先启动 WeGame，再通过 WeGameLauncher 让 WeGame 拉起游戏，不回退纯净版；
- 结算“点赞队友”：后台线程执行、取消自动返回房间，结果提示不被刷新覆盖；
- 游戏内海克斯浮层恢复在三张卡下方并加大美化；选人阶段合并面板仍在外侧左侧显示；
- 1.4.x / 1.3.x / 1.2.x 的合并选人面板、外侧停靠、全屏边缘折叠、推荐首选修复、配色优化全部保留。

## 仓库

- 源码与反馈：[Kakyoin15/HexVect](https://github.com/Kakyoin15/HexVect)
- 构建：`python build/build_exe.py`（目录版）→ `python build/build_installer.py`（安装版）
