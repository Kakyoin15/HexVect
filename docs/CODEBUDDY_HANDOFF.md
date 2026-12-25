# Codebuddy 接手说明

最后更新：2026-12-25 · 当前版本：**1.6.6**

## 0. 最重要的事

- **项目根目录是 `E:\HaiDouAssistant`**，不是 WorkBuddy 的 space 目录
  （`C:\Users\<用户名>\WorkBuddy\spaces\2026_12_01_14-29-25` 只是会话工作区，不是源码）。
- 版本号在 `app/core/paths.py` 的 `VERSION`，当前为 `1.6.6`。
- 项目已建立 git：基线提交 `6bf8e02`，回退标签 `v1.0.105`、`v1.1.0` … `v1.6.1`。改代码前先确认 `git status` 干净；出问题用 `git diff` / `git checkout v1.0.105` 回退。
- **不要删除**：
  - `%APPDATA%\HexVect\`：用户设置、战绩、日志、截图。
  - `release/`、`dist/`：给用户的分发包。
  - `_stale_builds/`：历史构建，仅供排查，不参与运行。
- 用户不玩游戏时也能启动程序；客户端未连接时显示“未连接”是正常的。

## 1. 产品是什么

HexVect 是《英雄联盟》国服「海克斯大乱斗」的 Windows 桌面助手：

- 选人阶段：英雄强度、候选/备战席、队友开黑标记、点击锁定。
- 海克斯三选一：OCR 识别三张卡，在卡下方显示推荐、胜率、选取率、轮次、组合。
- 商店：按已选海克斯给出装推荐，可拖动。
- 战绩/对局/英雄数据/社交/工具箱。
- 自动化：自动接受、赛后自动点赞、自动返回房间、自动切召唤师技能（默认开启，但属于中高风险功能）。

**硬约束（不要破坏）：**

- 只调用官方客户端本地 LCU REST 接口（读取本机 lockfile 的端口/口令）。
- 只截本地屏幕做 OCR；不注入、不读游戏内存、不解析封包、不改游戏/客户端文件、不做反作弊对抗。
- 识别不到就显示未识别，不能猜；自动化要有开关和风险提示。
- 详见 `docs/SAFETY.md`、`docs/data-source.md`、`README.md`。

## 2. 技术栈

- Python 3.13、PySide6（Qt Widgets）、numpy、mss、requests、psutil。
- OCR：Windows 自带 WinRT 中文 OCR（首选），RapidOCR 可选但未随包分发。
- 打包：PyInstaller；当前**目录版**可用，onefile 在 Qt6Core 解压阶段不稳定，不要作为主分发包。
- 数据：`app/data/*.json` + `aug_icons/`，构建脚本 `app/tools/build_dataset.py`。
- 入口：`run.py` → `app/main.py`。

## 3. 常用命令

在 `E:\HaiDouAssistant` 下执行：

```powershell
# 打包前回归（必须通过，否则不要出包）
python build/check_regressions.py

# 开发态启动
python run.py

# 目录版打包（推荐）
python build/build_exe.py

# 生成离线数据（会访问数据源，谨慎）
python app/tools/build_dataset.py
```

- 产物：`E:\HaiDouAssistant\dist\HexVect\HexVect.exe`。
- 打包前确保没有 `HexVect.exe` 正在运行；旧 `dist\HexVect` 要先移走/改名，否则 PyInstaller 删除目录可能失败。
- `build/build_portable.py` 是单文件版，当前在解压 `PySide6\Qt6Core.dll` 时会失败，**不要用它替代目录版**。
- 便携版是在目录版基础上额外复制 VC 运行库并加启动脚本，参考 `release/HexVect_Windows_1105/`。

## 4. 当前代码状态

### 1.0.104（已完成）

- 结算自动点赞：
  - ballot 缺 `votePool` 时按至少 1 票处理；
  - 兼容 `eligibleAllies/eligiblePlayers` 和嵌套 `summonerId`；
  - `gameId=0` 时省略该字段；
  - 结算数据空时退避重试约 22 次；
  - 新结算重置上一局 `_honored`；
  - 点赞后再读 ballot 确认，返回房间延迟 650ms。
- 已在 `build/check_regressions.py` 加“无 votePool 也能点赞”的回归。

### 1.0.105（已完成）

- 海克斯 OCR：
  - `screen.py` 的 `augments` 区域改成卡名带：
    `Region(0.19, 0.34, 0.62, 0.13)`；
  - OCR 前用 `prepare_augment_frame()` 做亮度拉伸/反色/2 倍放大；
  - `_on_ocr` 只在标题行取名字，3 张以上高置信度单帧直接采用，否则两帧防抖；
  - 重识别 0.4s，balanced/quality 下 InGame 轮询约 100ms。
- 用一张 2560×1440 的真实三选一截图测试，3 张名字全部识别正确。
- 回归新增“描述行不能生成候选”断言。

### 1.6.6（已完成，合并发布 1.6.5 + 1.6.6）

- **游戏库 26.24 复核/更新**：
  - 数据日期仍为 2026-12-20 快照（veyra-assist 统计源已 410），`meta.json` 增加 `aramkit.verifiedAt=2026-12-25` 复核记录；
  - 本地 235 条海克斯已包含 26.24 新银海克斯「闪光弹」(1187，desc/图标/分轮胜率/104 英雄适配完整) 与「闪闪现现」(1348)，与 aramkit.cn 2026-12-25 公开榜单（16.24，235 条）一致；`docs/data-source.md` 计数 234→235；
  - 回归 `check_dataset_snapshot_current` 断言闪光弹/闪闪现现字段、图标与英雄适配存在；`check_four_augments_hotkeys` 增加 OCR 命中这两个名字及「白银」后缀的测试。
- **局内侧栏消除底部大片空白**：
  - 根因：停靠/边缘模式下 `dock.py` 给侧栏分配整列游戏高度，`GameSideOverlay` 沿用基类 `_apply_dock_geometry` 把窗口撑满槽位高度（实测 920px），而布局内容仅 383~403px；
  - `gamepanel.py` 新增 `_fit_dock_height(hint, max_h)` 与 `_apply_dock_geometry` 覆写：停靠时解除固定尺寸、按布局 `sizeHint` 收紧高度（夹在 180px 与槽高之间）、顶部贴齐停靠槽；`_apply_width` 停靠时不再反复锁宽；
  - 验证：停靠 920px 槽位时窗口变为 383px（套路）/403px（海克斯），内容超过槽位时才封顶；`check_dock_layout` 新增高度计算断言。
- **1.6.5 更新合并**：`docs/RELEASE_v1.6.6.md` 为合并发布说明（包含 4 海克斯 OCR、移除游戏内召唤师技能推荐框、Alt+1/2/3 关闭浮层修复全部内容）；README 下载链接与版本号统一到 1.6.6。
- 回归通过；版本 1.6.6。
- 交付：`release/HexVect_Windows_1.6.6/HexVect/`、`release/HexVect_Windows_v1.6.6.zip`（74.2MB，SHA256 `0E803CE71759AB76BE6000616BB36249BBF8031A6EFA22D219DC94396E149D72`）、`release/HexVect_Setup_1.6.6.exe`（55.7MB，SHA256 `033F881C337DC663784B575121AB9395D696A16CE3001E81155CFBA91B6FC70B`）；`HexVect.exe` SHA256 `202AAEB9FCC2D0547E5139143FD6637B7AFB3E9E80073F77D5E92995675E2F40`。
- 说明：`docs/RELEASE_v1.6.6.md` 为 1.6.5 + 1.6.6 合并发布说明；GitHub 新建 Release v1.6.6 并上传 Setup 与 zip（v1.6.5 未单独发 Release）。

### 1.6.5（已完成）

- **4 海克斯首次只识别 3 个**：
  - 根因：`DEFAULT_REGIONS["augments"]` 旧值 `Region(0.19,0.34,0.62,0.13)` 只覆盖 3 张卡，4 卡时最右长标题被截断（实拍图旧区域 OCR 为 `升级 . 贪欲九`，新区域为完整 `升级 : 贪欲九头蛇`）。
  - `screen.py` 默认区域改为 `Region(0.12,0.34,0.76,0.13)`；`session.py` 增加 `regions_schema=3` 迁移：仅当 settings 中 augments 仍是旧默认 `(0.19,0.34,0.62,0.13)` 时移除覆盖、恢复新默认，手动校准不动。
  - `_augment_slots_ok` 支持 3/4 卡列位（4 卡期望 0.21/0.40/0.60/0.79，容差 .075）；新增 `_augment_partial_four(pos)`：4 卡布局只读到 3 张（列位匹配置信）时仍触发 `prepare_augment_frame` 增强重试。
  - 实拍截图验证（1920×1080）：新区域 4/4 ids 全中、confident True；回归新增 4 卡 OCR 构造测试（1459×140 区域坐标）与 partial_four 测试。
- **游戏内移除召唤师技能推荐框**：
  - `gamepanel.py` 删除 `recommend_spells` import、`_spell_info`、顶部“键位与召唤师技能”header/scope_chip/key_lbl/spell_box、`_render_spells`/`_spell_row`、set_state 调用与 anchor_panel 的 spell_box 循环；保留 team_row/select_box/champ_head/套路/海克斯。
  - 截图验证 `build/_test_gamepanel_no_spells.png`：面板只剩亚索头 + 套路/海克斯页签 + 套路行；`has spell_box=False`。
  - 回归断言 gamepanel 无 recommend_spells/spell_box/_render_spells/scope_chip/key_lbl；`builds.recommend_spells` 与设置页预览仍保留。
- **Alt+1/2/3 关闭浮层**：
  - 根因1：HotkeyManager 同时监听“悬浮窗热键 aug/shop/damage”和硬编码“备战席 Alt+1..5”，Alt+1/2/3 关浮层同时触发换人/“备战席没有这个位置”；新增 `claimed_alt_digits(overlay)` 返回被 Alt+数字悬浮窗热键占用的 vk，备战席循环跳过；`MainWindow._on_hotkey` 与 `GameSession.swap_bench` 仅在 `ChampSelect` 处理备战席换人，其他阶段静默返回。
  - 根因2：手动关闭后 `hud.on_state`/`_dock_tick` 下一拍又会按 plan 显示；HudManager 新增 `_hidden_aug_sig`（按候选 tuple 抑制，候选变化/离开对局解除）、`_hidden_shop`（商店关闭/离开对局解除）、`_hidden_post`（离开结算阶段解除）；`on_state` 用 `dataclasses.replace(plan,...)` 过滤；`toggle_key` 可见时隐藏并记录抑制 + `_drop_from_active_dock(ov)` 从 `_active_dock` 移除并同步 `_fs_sync`；隐藏时解除抑制再显示；增加“已关闭/已打开 XX 浮层” toast。
  - 验证脚本模拟 `toggle_key("aug")`：关闭后 vis=False、`_hidden_aug_sig=(1,2,3)`、`_active_dock=[]`；再按同键 vis=True、hidden_sig=None。
- 回归 49 项通过；版本 1.6.5。
- 交付：`release/HexVect_Windows_1.6.5/HexVect/`、`release/HexVect_Windows_v1.6.5.zip`（74.2MB，SHA256 `DED20440679E784345DE4129202EAB4E59A09D3BA9FF7BA80C3D3AC287A28C50`）、`release/HexVect_Setup_1.6.5.exe`（55.7MB，SHA256 `D13F315985A7911D9C1C5C1A9F6AC4EB2E5CA2E1B32BFA7DEE9541AF8172214B`）；`HexVect.exe` SHA256 `5F43CDE06ECCD0D3A8BCEF7437427DA161B69A859DF302CADA2661EB28E91EF7`。
- 说明：`docs/RELEASE_v1.6.5.md`；GitHub 需新建 Release v1.6.5 并上传 Setup 与 zip。

### 1.6.4（已完成）

- 客户端识别失败修复（用户反馈 1650S 机器重启游戏/助手都识别不到）：
  - `lcu.py` 发现逻辑重写：
    - `COMMON_DIRS` 扩充；新增 `DRIVE_ROOT_NAMES`、`_available_drives()`（psutil 分区，回退 A-Z 存在盘符）、`_lock_in_dir()`、`_find_lockfiles_fast()`、`_scan_lockfiles_under(roots, depth=2, max_entries=80)`（跳过 Logs/Cache/GPUCache 等目录）、`_find_lockfiles_on_drives()`；
    - `find_lockfile` 不再使用 20 秒负缓存，每次重新扫描；新增 `invalidate_discovery_cache()`；
    - `_process_candidates()` 检查 LeagueClientUx 进程周围 5 个 lockfile 位置 + 命令行参数；记录 `_PROC_ACCESS_DENIED`（管理员权限不匹配）；`find_from_process()` 保留兼容；
    - `discover()` 收集所有候选（指定/常见目录、进程、全盘符扫描）并逐个 `LcuClient.alive()` 验证，跳过失效/残留 lockfile；失败写 `LAST_DISCOVER_NOTE`（含盘符、解析失败/未响应、权限提示）。
  - `session.py`：
    - `__init__` 加 `_client_fail_count=0`、`_manual_redetect=False`；
    - `_poll_lcu`：无 client 时若 manual 立即 discover 否则每 5 秒；`phase()` 连续 3 次为空 → 丢弃旧 client、connected=False、`_last_discover=0`、`_last_lcu=0`、日志告警、`_emit()`（修复旧 client 永不重连）；phase 成功重置失败计数并置 connected=True；
    - `redetect_client()`：UI 调用，设 manual、清缓存、client=None、connected=False、`_last_discover/_last_lcu=0`、`_emit()`；由于 `_LcuPoller` 0.02s 循环会立刻发现并 discover，不在 UI 线程做扫描；
    - `_discover()`：手动模式下成功 toast “已重新连接客户端（来源）”、失败 toast “未检测到客户端：LAST_DISCOVER_NOTE”，并写日志、清 manual 标记；成功后才 `_import_history()`。
  - `home.py`：命令栏新增 `self.redetect_btn = QPushButton("重新检测客户端")`（默认按钮样式，高 34、最小宽 118），点击 `_redetect_client()` 调 `session.redetect_client()`、标题临时“正在重新检测客户端… / 检测中…”、toast；`on_state` 恢复按钮文字并在未连接副标题提示“点重新检测；管理员权限一致”。注意 HomePage 有两个 on_state 定义（后者覆盖前者），两处都更新了。
- 回归新增 `check_client_redetect_and_discovery`（临时目录扫描/解析、失联 3 次自动重连、手动 redetect 立即 discover、源码检查），共 48 项通过；`.tmp/test_redetect_ui.py` 验证首页按钮 1600/1040 布局与真实 discover 耗时（约 1.1s，后台线程执行）。
- 交付：`release/HexVect_Windows_1.6.4/HexVect/`、`release/HexVect_Windows_v1.6.4.zip`（74.2MB，SHA256 `3D891DA131762494C8BAA5465AC0C518E2F35A9D7690B673F92FC49E8CD4E954`）、`release/HexVect_Setup_1.6.4.exe`（55.7MB，SHA256 `864FE696CCA072430D43B5F70B3D81A0663765560F2980D744D68EB35E852E29`）；`HexVect.exe` SHA256 `2DBFDFEC6D0DCA737445AB0044A3F39B7B9756CA78447F17441EA1C2B7A75BFF`。
- 说明：`docs/RELEASE_v1.6.4.md`；GitHub 需新建 Release v1.6.4 并上传两个文件。

### 1.6.3（已完成）

- 背景：用户反馈 1650S 低配主机对局时“卡到点不动软件”，3060/4060 正常；根因是 UI 主线程同步执行了 LCU 请求、抓屏/numpy 预处理与自动接受 sleep。
- `session.py`：
  - 新增 `_LcuPoller(threading.Thread)`（0.5s 轮询 `_poll_lcu`）与 `_ScreenPoller(threading.Thread)`（独立 `ScreenCapture`，按 `_screen_interval` 调 `_poll_screen(cap)`）；`start()` 启动两者（不再同步 `_discover()`）；`stop()` 停两者；
  - `_tick` 删除 LCU/screen 同步块，仅保留 pending_pick / 候选 1.5s 过期 / 海克斯门控重置；`_poll_screen(cap=None)` 使用后台线程自带的 cap；
  - `_maybe_honor` 中 `QTimer.singleShot(1500, self._play_again)` → `threading.Timer(1.5, ...)`（worker 线程无 Qt 定时器）；
  - 新增 `_very_lite = tier=="low" or cpu_threads<=8`；`_screen_interval()` 统一计算：very_lite 对局 0.17/0.20s、选人 0.16s（high 0.12）；lite 保持 0.10/0.14s、选人 0.10s；非 lite 0.07/0.12s、选人 0.07s；low 档 0.28s、选人 0.15s；`refresh_perf()` 重新计算 `_lite/_very_lite`；
  - 验证脚本 `.tmp/test_worker_ui.py`：LCU 阻塞 0.8s 时 UI 20ms 定时器 1s 内 49 次、最大间隔 21.2ms，回调线程非主线程。
- 回归新增 `check_session_background_workers`（源检查 + 间隔表 + `_LcuPoller` 线程冒烟），共 47 项通过。
- 版本 `1.6.3`；交付：`release/HexVect_Windows_1.6.3/HexVect/`、`release/HexVect_Windows_v1.6.3.zip`（74.2MB，SHA256 `134926A13101FB7835562F0D6B2556AFB0129D7F0C374640D76FDA7B1590CAA8`）、`release/HexVect_Setup_1.6.3.exe`（55.7MB，SHA256 `62DE49E45BB3CFC2A27466DFA5A8441B336DE7F6A2174F093C2D5BF393D83DCD`）；`HexVect.exe` SHA256 `4873D59D70AC0B1E237D39517157B17DAC930758CB059959B953EB3198605C7B`。
- 更新说明：`docs/RELEASE_v1.6.3.md`；GitHub 需新建 Release v1.6.3（或更新 latest）。
- 后续若仍卡：优先看 `%APPDATA%\HexVect\perf.log` 的 stall 栈（>0.8s 记录）；次要嫌疑：HUD 主线程渲染（gamepanel/shop/overlay）或显卡驱动/DWM 合成，可再针对性下放/节流。

### 1.6.2（已完成）

- 拖边框卡顿：
  - `MainWindow` 新增 `_rz_pending` + `_rz_apply_timer`(singleShot 12ms) + `_apply_rz_pending`：MouseMove 只记录目标矩形，12ms 合并一次 `setGeometry`，MouseRelease 立即应用最终矩形；
  - `eventFilter` 先判断事件类型，非 Press/Move/Release 直接 return False，不再所有事件都进 Python/`super()`；
  - `Sidebar.resizeEvent` 直接调用 `_place_indicator`（不再每次 resize 新建 singleShot）；`sync_hotkey_card` 仅在可见性变化时 `setVisible`；
  - `_Backdrop` 壁纸缩放加 120ms 防抖（`_pending_pm` + `_scale_timer`），拖拽期间先拉伸旧缓存，停下后 `_do_scale` 平滑重采样并 update。
- 全屏侧栏空白（根因：1.6.1 阈值 960 在 1080p@125% 最大化后逻辑高度 864/912 时不显示；且侧栏之前用 addStretch 留空）：
  - Sidebar 布局改为 `patch_card → hotkey_card(stretch=1) → side_spacer(Expanding) → 底部卡片`；hotkey 卡 `setSizePolicy(Expanding)` + 卡片内部 `addStretch(1)` 把提示压底；
  - `sync_hotkey_card` 阈值 `h >= 850`；≥850 时 hotkey 吸收全部剩余高度（实测 1600×1080: y479 h334，auto 817；912: h166，auto 649；864: h129，auto 612），<850 隐藏且 spacer 顶住底栏（720 footer 708）；截图 `build/sidebar_1080.png`。
  - 注意：`settings.window_geometry` 存了最大化状态时 `win.show()` 后直接 `resize()` 会被忽略，测试要先 `showNormal()` 或清空 `window_geometry`。
- 海克斯稀有度条件概率：
  - toolbox 新增 `AUG_BASE=(11.5,60.7,27.8)`、`AUG_TRANS`（ARAMKit 公开概率页 16.24/2026-12-20 的 1→2、2→3、3→4 三张条件转移矩阵，行=当前、列=下一，顺序白银/黄金/棱彩）与 `conditional_odds(choices)`：枚举 3^4 序列按链式概率加权、按已知阶段过滤后归一化；返回 4×3 百分比，概率为 0 返回 None。
  - UI：4 个 `Segmented(["未选","白银","黄金","棱彩"])` + 清空条件按钮；`_render_odds` 动态显示已选条件、每阶段三色条与三档数值（已选阶段标“已知”并固定 100%），条件无解时提示。回归校核：第1白银→第2选 2.70/57.08/40.22；第1白银+第2黄金→第3 28.37/43.66/27.97、第4 30.34/45.10/24.56；每行和为 100。
  - 截图 `build/odds_cond_s1_silver.png`、`build/odds_cond_s1silver_s2gold.png`。
- 大区互通：
  - `regions.py` 新增 `SERVER_PALETTE`（16 色）+ `server_color()/color_of()/colored_summary_html()`（同联盟内索引连续，颜色互不相同）；
  - `region.py` 重写：删除底部 `Chip`/`foot`（不再出现“联盟四区”胶囊）；`result/detail` 改 RichText，每个区服名用各自颜色加粗；下拉列表服务器项 `setForeground(QBrush(color))`；独立大区也着色。截图 `build/region_color.png`。
- 战绩详情间距：
  - `_fill_teams` block spacing 4→2；`_team_summary` margins `(7,0,7,0)`、标题 10px、统计 8px，无底部 padding；
  - `_header_row` 改 `Panel(padding=0)` + `h.setContentsMargins(7,0,7,0)`、高 20px（修掉 1.6.1 中 Panel padding=6+18px 高导致列标题被裁半截的问题）；列宽与行仍一致，截图 `build/history_team_crop.png`。
- 回归 46 项通过（在既有检查里新增条件概率数学校验、节流/壁纸防抖/大区颜色/间距断言）；冒烟 v1.6.2。
- 交付：`release/HexVect_Windows_1.6.2/HexVect/`、`release/HexVect_Windows_v1.6.2.zip`（74.2MB，SHA256 `AC596B5B1E473F50611549A1BFDFD7CADAF3D6894ACE6819E9C5F482E0938387`）、`release/HexVect_Setup_1.6.2.exe`（55.7MB，SHA256 `C94C36BCABE32D8C436DCE2BF46FB59479B8F7AE28ADCEDE51A0CC40368CCF05`）；`HexVect.exe` SHA256 `C997A6304F3657778BB77399FE8BEF076B7240F542072F69D775912826DAB7F8`。
- GitHub 更新说明：`docs/RELEASE_v1.6.1.md`、`docs/RELEASE_v1.6.2.md`。
- 回退点：git 标签 `v1.6.1`、`v1.6.0`、`v1.5.2` … `v1.0.105`。

### 1.6.1（已完成）

- 战绩页：
  - 队伍汇总从表头首列拆成 `_team_summary()` 整行（标题 + 完整 `击杀/经济/推塔/视野`，wordWrap 不再 ElideLabel 打印省略号），列标题 `_header_row(ws)` 仍与数据行严格同宽右对齐；实测 `build/history_aligned.png`。
  - 海克斯图标：`history.py` 的 `HistoryStore.load / record_from_eog / record_from_match_history` 全部过滤 `playerAugment1..6` 的 0 占位；`history.py::_fill_detail` 过滤有效 ID（优先 rec.augments，回退 my_row.augments），生成真实 `AugIcon` + `setToolTip("海克斯：名称\n说明")`；无记录显示“暂无记录”。
- 工具箱：删除 `开启宝箱` 按钮、`_open_chests` 与 `rewards.open_chests`；`_augment_odds_card` 重做为可查询（`Segmented` 阶段 1-4 + 稀有度全部/白银/黄金/棱彩，`_render_odds` 动态重绘）；数据用 ARAMKit 公开概率页 16.24/2026-12-20：阶段分布 `(11.5,60.7,27.8),(29.7,44.6,25.7),(29.8,44.4,25.8),(30.2,45.0,24.7)`，并修正“第 1 选白银偏多”的错误文案（实际黄金 60.7% 最多）；截图 `build/odds_all_stage1.png` / `odds_stage2_gold.png`。
- 英雄数据：`ChampionDelegate._paint_content` 头像 44px 上移，胜率/选取率从 `bottom-30/-16` 改为 `bottom-38/-22`，与头像间距从 ~14px 收到 ~6px；截图 `build/champions_160_fixed.png`。
- 最小窗口自适应：
  - 新增 `home.AutoGrid`（4 列 ↔ 2×2，breakpoint 980）替换首页 4 个指标卡单行 grid；
  - `_command_bar` 拆两行（标题+模式+启动按钮 / 工具按钮右对齐），`cmd_sub` 可换行；
  - 首页英雄/海克斯 `ResponsiveRow` breakpoint 700→900，自动化/合规边界 900→1200 且 ratio (1,1)；`RuleBlock` 描述 Expanding+minWidth0；
  - `ScrollPage` 与设置页 `right_scroll` 横向滚动改 `ScrollBarAsNeeded` 兜底；实测 1040×720 首页无裁切/无横向滚动条（`build/home_1040.png`），1600×1000 正常（`build/home_1600.png`）。
- 首页：
  - `_automation_strip` 胶囊 `size=10`、高 28，标题 12；`_compliance_panel` 的“不注入 · 不读内存”胶囊 `size=11`、高 30。
  - `_automation_panel` 改 2×2 网格：总开关在 `(0,0)` 第一格，auto_accept `(0,1)`，auto_honor `(1,0)`，auto_play_again `(1,1)`；`self.master` 逻辑不变。
- 侧栏：`Sidebar` 新增 `_hotkey_card()`（读取 `overlay.hotkey_aug/shop/damage`，Alt+1/2/3 + 边缘提示），放在 patch_card 与 stretch 之间；`sync_hotkey_card()` 以**顶层窗口高度** ≥960 才显示（侧栏自身 height 会被卡片最小高度撑大，导致 720 高时仍可见并挤压底部卡片——已修复）；MainWindow.resizeEvent/showEvent/Sidebar.resizeEvent 都调用同步。
- 自动接受对局重复提示：`GameSession.__init__` 加 `_ready_accepted=False`；`_poll_lcu` 阶段变化时清零；`_automate` 同一 ReadyCheck 内若已接受直接 return，成功才 `toast.emit("已自动接受对局")` 一次；回归 `check_auto_accept_toast_once`。
- 回归 46 项通过；打包冒烟 v1.6.1；源码提交并推送（见 git log）。
- 交付：`release/HexVect_Windows_1.6.1/HexVect/`、`release/HexVect_Windows_v1.6.1.zip`（74.2MB，SHA256 `2ED550D9E60ECB17DAFBE5E0F27A05811816D0DE08D606A582D2C8F34469F81B`）、`release/HexVect_Setup_1.6.1.exe`（55.7MB，SHA256 `392188B5C2B2C9F115DAA82A02C56875D6B7C56F40C31CDA9AA10E53C1A18576`）；`HexVect.exe` SHA256 `45DC0F7CDA061806A40386E9A66CCBA9F623A2C8966539956C89EEE37EB033B6`。
- 回退点：git 标签 `v1.6.0`、`v1.5.2` … `v1.0.105`；对应目录版和 zip 保留。

### 1.6.0（已完成）

- 开发者模式隐藏：`settings.py` 关于页删除“点击 5 次开启开发者模式”标签与点击切换逻辑（`config.dev_mode` 仅保留兼容字段，无 UI/功能）；公开版不再暴露隐藏入口。
- 自动化默认修复：`AutomationSettings` 四项默认全部 `False`；删除 `from_dict/get` 里“全关→强制全开”与“enabled 开启但子项全关→强制全开”旧迁移；新装首次启动全关，已有用户配置原样保留；回归 `check_automation_defaults_off`。
- 奖励与任务旧版只展示首个目标且 `claim_all` 不处理任务；现在：
  - `rewards.missions` 读取全部子目标进度、title/desc、claimable(`SELECT_REWARDS`)/done/claimed；可领取排最前；多目标 `progress` 拼接；
  - 新增 `reward_grants()` / `_claim_reward_grants()`（GET `/lol-rewards/v1/grants?status=PENDING_SELECTION`；POST `/lol-rewards/v1/grants/{id}/select` body `{grantId,rewardGroupId,selections}`）；
  - 新增 `_claim_missions()/claim_mission_rewards()`（`SELECT_REWARDS` → PUT `/lol-missions/v1/player/{id}` `{"rewardGroups":[...]}`，兼容 objectives.rewardGroups）；
  - `claim_all` 汇总：任务 + lol-rewards + event-hub claim-all + loot redeemables，返回分类明细；
  - `toolbox.py`：`_RewardJob` 返回 4 项（多 grants）；任务卡片显示全部子目标进度条、可领任务单独“领取”按钮；一键领取/单领改为 `_ClaimJob` 后台线程；回归 `check_rewards_missions_and_claims`；UI 实测截图 `build/rewards_ui_152.png` 与异步领取请求断言。
  - 注意：Riot 官方机制任务奖励多数自动发放，只有 `SELECT_REWARDS` 需要选择；无法凭空“领取”未完成/无奖励组任务，失败如实提示。
- 数据更新：Data Dragon 最新仍 16.24.1（国服 26.24）；veyra-assist public current.json dataDate 2026-12-20 / patch 16.24；aramkit 公开页 v16.24、更新 2026-12-20；未调用 `/api/`。
  - `build_dataset.py` 保留旧 meta 的 sources/aramkit/disclaimer，新增 `statPatch`、CN patch 16.x→26.x 映射；备份旧数据 `_stale_builds/app_data_2026-12-11`；重建后 173 英雄 / 235 海克斯 / 173 详情 / 863 装备；
  - 新快照下 `check_shop_groups_and_synergy` 原固定取首个 itemLink 可能被过滤为空，改为遍历有效 itemLink 找联动；新增 `check_dataset_snapshot_current`。
- 首页最近战绩：`home._recent_panel` 删除无标签的 `rec.damage` 列；`history.is_mvp_record(rec, my_puuid)` 判断本人是否胜方 `player_score` 最高，是则显示金色 `MVP` 胶囊；回归 `check_home_recent_and_alignment_ui_source`。
- 战绩详情对齐：`_fill_teams` 的 `block.addWidget(header, AlignLeft)` 导致表头 Panel 按 sizeHint 收缩；改为不传对齐铺满整行；`_val` 由 AlignCenter 改 AlignRight 与表头一致；表头“装备”改 Expanding 右对齐与图标对齐；合成十人表实测表头与数据右边界一致（截图 `build/history_aligned.png`）。
- 启动无边框强提醒：新增 `app/ui/dialogs/borderless.py`（醒目弹窗 + “我知道了”/“不再重复提醒”）；`OverlaySettings.borderless_reminder=True`；`main.py` 在免责声明后、`HDA_SCREENSHOT` 冒烟时跳过弹窗；点“不再重复提醒”置 False 并保存；设置 → 浮层新增“启动提醒无边框模式”开关；弹窗截图 `build/borderless_reminder.png`。
- 海克斯技能栏文案：`gamepanel._spell_row` 紧凑模式由“胜/选/益”改为两行 `胜率 xx.x% · 选取 xx.x%` + `收益率 +x.x%`；普通模式也改“收益率”；实测窄栏截图 `build/compact_spells_fixed.png`。
- 低配性能审查：既有 25ms 轻节拍、`_lite`（≤12 线程/低配档）OCR 节流、FrameGate 差分门控、页面懒加载、数据单例缓存、QtMultimedia 已排除；本次把奖励领取也放后台线程；建议今晚低配测试前在 设置→性能 选“低配优先”。
- 回归 45 项通过；打包冒烟 v1.6.0。
- 交付：`release/HexVect_Windows_v1.6.0/HexVect/`、`release/HexVect_Windows_v1.6.0.zip`（74.2MB，SHA256 `6237B86A9CC39E419EB7A2D2D3B79C6B5C1FB21EC6CF78878929F7020AA63D98`）、`release/HexVect_Setup_1.6.0.exe`（55.7MB，SHA256 `30A2B343748A9E7A5DB9B4E2324ADDE0A920A7B349FA8AF121B274952B9585BC`）；`HexVect.exe` SHA256 `3FDD2DF1859BFF6354F2663C65C1F27732D34035B96070221099BDC650712021`。
- 回退点：git 标签 `v1.5.2`、`v1.5.1`、`v1.5.0` … `v1.0.105`；对应目录版和 zip 都保留。

### 1.5.2（已完成）

- 左上角品牌块：`main_window.py` 删除 `n2 = Label("最終的な兵器AL 测试版", ...)` 与对应 tooltip，只保留两行：
  - Logo 30→32px，`HexVect` 15→17px 粗体，`ASSIST · v{paths.VERSION}` 7→9px；`names.setSpacing(1)` 垂直居中；
  - 其余侧栏导航/标题栏文字不动；开发态截图 `build/brand_152_crop.png` 验证无裁切、对齐正常。
- 版本 1.5.1→1.5.2（`paths.py`、`installer.iss` 默认值、README 下载表、`docs/RELEASE_v1.5.2.md`）。
- 回归新增 `check_brand_no_old_subtitle`（旧副标题必须不存在，HexVect 17 / ASSIST 9 必须存在），共 40 项。
- 交付：
  - `release/HexVect_Windows_1.5.2/HexVect/`（便携目录），`release/HexVect_Windows_v1.5.2.zip`（77.7MB，SHA256 `22948FAF90A095FEDA9204AB7D730BD6C1761B8B3E8AF49471ECEC5689B89EC1`）；
  - `release/HexVect_Setup_1.5.2.exe`（55.6MB，SHA256 `802AC06B74A503383DDD2D6C962B27BC988187A033CF6D2A8545B962630A5594`）；
  - `HexVect.exe` SHA256 `6122B22D0A77EF0BA648E6E25DD2A188CD9FB49ECAF73B1202BD7A4BFE821A86`。
- 沙箱内未执行真实安装向导（1.5.1 时静默安装被安全策略拦截）；ISCC 编译通过，安装逻辑未变。
- 回退点：git 标签 `v1.5.1`、`v1.5.0`、`v1.4.0` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.5.1（已完成）

- 删除彩蛋视频：
  - 删除 `app/ui/easter_video.py`（QMediaPlayer/QVideoSink 置顶播放窗）与 `app/assets/easter.mp4`；
  - 删除 `main_window.py::_LogoMark.mouseReleaseEvent`（连点 Logo 5 次弹“别点我了！”并武装视频的整段逻辑），Logo 点击不再有任何隐藏反应；
  - `easter.py` 移除 `LINES/logo_clicked`，仅保留搜索框文字彩蛋 `search_text`（提莫/海克斯）；
  - `build_exe.py` 增加排除 `PySide6.QtMultimedia`、`PySide6.QtMultimediaWidgets`，不再打包视频/音频解码组件；
  - README 彩蛋章节删除“连续点击左侧 Logo 5 次”。
- 回归新增 `check_no_video_easter_egg`（文件/引用/QtMultimedia/logo_clicked 均不存在），共 39 项。
- 交付：`release/HexVect_Windows_v1.5.1.zip`（SHA256 `64AE23147D56C53485EE868214D80E3FA7B9BA08676178B7D5542E571F7162A2`）；目录版 `release/HexVect_Windows_1.5.1/HexVect/`，开发态 `dist/HexVect/`。
- 产物校验：dist 中 `*easter*` 0 个、`*Multimedia*` 0 个；zip 77.7MB（1.5.0 为 88.0MB，去掉视频/多媒体组件后缩小约 10MB）。
- 新增 Windows 安装版（1.5.1）：
  - 新增 `build/installer.iss`（Inno Setup 7）+ `build/build_installer.py`；
  - 默认装到 `{localappdata}\Programs\HexVect`、`PrivilegesRequired=lowest`（无需管理员）；创建开始菜单/桌面快捷方式与卸载器；`LicenseFile=..\LICENSE`；附带 `使用说明.txt`；不删除 `%APPDATA%\HexVect`（保留设置/战绩/截图）；
  - 在 `build/tools/InnoSetup7/` 本地安装 Inno Setup 7.1.1（已在 `.gitignore` 忽略）；构建命令 `python build/build_installer.py`（自动先跑回归）；
  - 产物 `release/HexVect_Setup_1.5.1.exe`，55.6MB，SHA256 `89E55552AAF844B4EB5AC29B44ED577BBEBE51F2FC3894E635A7FF36460FE463`；
  - 工具沙箱阻止了静默安装/卸载执行（Start-Process 需安全确认，exit=5），**未在沙箱内完成真实安装向导测试**；ISCC 编译成功，需用户本机双击安装/卸载验证一次。
- GitHub 标注：
  - README 顶部新增“下载 / Download”徽章与安装版/免安装版对比表（指向 `Kakyoin15/HexVect/releases/latest/download/...`），打包章节补充 `python build/build_installer.py`；
  - 新增 `docs/RELEASE_v1.5.1.md`（GitHub Release 正文模板，含双版本下载、哈希、更新内容、风险提示）；
  - 仓库远端已配置 `origin=https://github.com/Kakyoin15/HexVect.git`、分支 `main`；本会话无 git 可执行文件/无 GitHub 凭据，改动只能提交到本地，需用户 push 并用两个附件创建/更新 Release。
- 回退点：git 标签 `v1.5.0`、`v1.4.0`、`v1.3.1` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.5.0（已完成）

- WeGame 启动修复（`launcher.py` / `home.py` / `settings.py`）：
  - 本机实测结构：`D:\WeGameApps\英雄联盟\Launcher\Client.exe`=LOL 登录程序（当前“纯净版”入口）；`D:\WeGameApps\英雄联盟\WeGameLauncher\launcher.exe`=“英雄联盟WeGame版”快捷方式目标，日志确认 WeGame 已运行时会把 launch cmd 发给 WeGame、WeGame 未运行时会处理 WeGame/TCLS。
  - 新增 `find_wegame_launcher()`、`lol_root_for()`、`_wait_process()`；`_saved_is_wegame()` 只认 WeGame 平台/WeGameLauncher，不再把 `D:\WeGameApps\...\Launcher\Client.exe` 误判为 WeGame（原实现 `'wegame' in path` 会误判）。
  - `launch_smart`：auto/client 默认纯净；auto 忽略保存的 WeGame 路径；wegame 已运行→只调 `WeGameLauncher\launcher.exe`；未运行→先 `wegame.exe /StartFor=26`（WinError 740 时走 `os.startfile` UAC）→ `_wait_process` → 再调 `WeGameLauncher`；WeGameLauncher 缺失时打开 WeGame LOL 页；两者都没有则失败，不回退纯净版。
  - `home._launch_client`：WeGame 激活不再覆盖 `client_path`；`lcu.install_dir` 仅当 LOL 根目录含 LeagueClient/Launcher/TCLS/WeGameLauncher 时才写入；提示文案改为实际启动方式。
  - 本机探测：`find_lol_client()=D:\WeGameApps\英雄联盟\Launcher\Client.exe`，`find_wegame_launcher()=D:\WeGameApps\英雄联盟\WeGameLauncher\launcher.exe`，`find_wegame()=D:\WEGAME\wegame.exe`。
  - 工具会话在沙箱内无 UAC，无法真实点击 UAC 启动 WeGame 实测整条链路；靠 WeGameLauncher 字符串/日志与本机路径探测验证。
- 结算点赞修复（`session.py` / `hud.py`）：
  - 根因：手动 `_honor` 在 UI 线程同步 `honor_teammates(wait=2.5)` 卡死界面；默认 automation 自动点赞成功后 650ms 自动 `_play_again`；且 HUD 每次状态刷新都会把 post.info/按钮文字重置。
  - `GameSession` 新增 `_honor_lock`、`_manual_honor`、`_auto_play_again_cancelled`；`honor_teammates` 改为带锁包装（兼容 SimpleNamespace 回归对象）；新增 `begin_manual_honor/cancel_auto_play_again`；`_maybe_honor` 手动后退出；自动返回延迟 650→1500ms；`_play_again` 检查取消标记；`honor_teammates` 未点过时立即返回“本局已经点过赞了”。
  - `PostGameOverlay`：`_honor` 用后台线程执行，`_poll_honor`（80ms）回主线程更新 UI；`_honor_ok/_info_owned` 防止刷新覆盖；`refresh_honor_state` 在“点赞中/已点赞”期间不改按钮；`reset_message` 隐藏时重置；`_again` 取消自动返回。
  - 实测：点击 0.006s 返回、按钮“点赞中…”禁用→完成后“已点赞”且 info 为“已点赞 1 位队友”；点击或刷新不触发 `play_again`；回归 `check_manual_honor_and_auto_return`。
- 海克斯浮层恢复游戏内定位 + 美化（`hud.py` / `augments.py`）：
  - `HudManager.on_state` 的 active docking 去掉 `aug`；`_show` 在 edge 模式放行 `self._aug`；aug 分支先 `clear_dock()` 再 `anchor_to_region()`，恢复贴在游戏内三张卡下方；选人合并面板仍在外侧左侧。
  - `AugmentCard`：最小高 122→136、内边距 14/11、图标 30→34、名称 17→18、tier/rarity/rank 字号加大、边框 alpha/圆角/主推荐描边加强；`AugmentOverlay` margin/间距/标题加大，`fit_content(0.42,min_h=150)`，`anchor_to_region` 改为 `reg.x+0.01 / w=reg.w-0.02` 贴齐三卡区域。
  - 实测 1024×192 浮层：三卡横向、主推荐金框、文字不裁切，截图 `build/aug_normal_new.png`、`build/aug_normal_ingame.png`。
- 回归 38 项通过（新增 `check_wegame_launch_flow`、`check_manual_honor_and_auto_return`）。
- 交付：`release/HexVect_Windows_v1.5.0.zip`（SHA256 `B9FCF493FA8ED32DBF9D35FCC7834FA354368650A82E6FC9A0EBCEF63F87E978`）；目录版 `release/HexVect_Windows_1.5.0/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.4.0`、`v1.3.1`、`v1.3.0` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.4.0（已完成）

- 选人合并面板：
  - `champselect.prepare_champ_select(ds, st, last_bench, last_bench_ts)` 抽出候选/备战席/推荐规则；`ChampSelectOverlay.set_state` 改为调用它（独立浮层仍保留作兜底/预览）。
  - `GameSideOverlay` 新增 `select_box`（“英雄选择”标题 + 当前英雄行/档位徽章 + 候选卡）与 `champ_head`（局内简洁英雄头）；`set_state(..., in_champ=)` 切换显示；`_render_select` 用 `CandidateCard` 渲染候选，点击回调 `_choose_champ` 调 `pick_champion/bench_swap`。
  - `HudManager.on_state`：`combined = plan.champ and plan.game and overlay.game_panel`；合并时 active 只加 `("game", self.game)`，隐藏/不再显示 `ChampSelectOverlay`；`game.set_state(..., in_champ=bool(plan.champ))`；离开选人（InProgress）后 select_box 隐藏、champ_head 显示；phase 偶发空包但 bench/offer 还在时保持 in_champ。
  - 合并后只有一块面板占满外侧槽；实测 296×800：键位/技能、开黑、英雄选择、套路 4 条全部在同一面板，无裁切/无重复当前英雄；切英雄后同步更新。
  - 窄栏 184×900 自动紧凑：技能 2 条、候选隐藏选取列、套路 3 条竖排标签，可读无截断。
- 套路去掉装备行：`gamepanel._playstyle_row` 删除“X 件装备：…”标签（多套核心装几乎一样，重复占位）；`playstyles` 数据仍保留 itemLinks 供后续。
- 回归 36 项通过（新增 `check_prepare_champ_select`：当前英雄不重复、S 档推荐、锁定前后 bench/pick 判定、未选英雄 2~3/5 候选、offer_ids 优先）；打包冒烟 v1.4.0。
- 全屏边缘悬停补测（1.4.0 后补）：模拟全屏 1920×1080 → 初始 edge/hidden+tab；光标到左边缘 `(0,540)` → peek=True，面板显示 `(4,108,380,864)`，tab 隐藏；光标移到游戏内 `(900,540)` 超 1.1s → 收起，game 隐藏，tab 恢复。
- 交付包校验：`HexVect_Windows_v1.4.0.zip` SHA256 `A9DEB0F1AAAE929FD3DF7479C2F10F6A999159FBEA8FBFCF8F071DCE98FAE003`，与下面交付记录一致（本轮仅补测试/文档，未改产品代码，无需重新打包）。
- 交付：`release/HexVect_Windows_v1.4.0.zip`（SHA256 `A9DEB0F1AAAE929FD3DF7479C2F10F6A999159FBEA8FBFCF8F071DCE98FAE003`）；目录版 `release/HexVect_Windows_1.4.0/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.3.1`、`v1.3.0`、`v1.2.1` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.3.1（已完成）

- 外侧停靠目标修正（根因：选人阶段 `game_window_metrics()` 只找对局窗，客户端阶段返回 None → 回退游戏内定位）：
  - `gamewin` 拆出 `_metrics_for/game_window_metrics/client_window_metrics`；
  - `HudManager._apply_docking`：active 含 `champ` 或 phase=ChampSelect 时用 `client_window_metrics()`（LeagueClientUxRender，失败再退回游戏窗）；其余优先游戏窗、失败退回客户端；
  - 客户端窗口化且有 ≥160px 外侧留白 → 候选/侧栏停桌面外侧；客户端最大化/全屏/留白不足 → edge 折叠，不再画进客户端画面。
- 英雄选择第一行档位：
  - 当前英雄名称行内加 `TierBadge`（color=_bench_tier_color，S 黄/A 金/B-C-D 灰）+ “首选”胶囊；
  - 移除最右侧原 TierBadge，避免窄面板被裁切。
- 切换英雄重叠/残影/不展开：
  - `ChampSelectOverlay` 新增 `_measure_boxes()`，`_refit()` 与 60ms `_settle_refit()` 都重新测量 my_box/list_box 并 adjust/fit；
  - `_settle_refit` 末尾整窗 `repaint()` 清除半透明窗口旧像素；
  - `_compact()` 同时判断停靠高度（champ <410、game <620），同侧上下分时自动紧凑，5 候选/多套路不再压住。
- 套路标签大空格：
  - `gamepanel._tag` 原 QLabel+stylesheet 的 sizeHint 未含 padding，布局按旧宽度摆位；改按 `QFontMetrics(8px)` 计算固定宽高（+18px，22px高），并在 stylesheet 显式 `font-size: 8px`；
  - 实测标签 x=7/85、73/…、7/118 紧邻不重叠，无大空格，文字不截断。
- 回归 35 项通过；模拟 HUD 选人（client 300,100,1300,800）实测 champ (2,100,296,800) + game (1602,100,316,800)，切英雄后无残影/重叠。
- 交付：`release/HexVect_Windows_v1.3.1.zip`（SHA256 `EF7C4728FEFE9C9DCD51DAFAF827AEFA74BE7DD50BD5CEACC267295AC03B2D12`）；目录版 `release/HexVect_Windows_1.3.1/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.3.0`、`v1.2.1`、`v1.2.0` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.3.0（已完成）

- 新增 `app/services/dock.py`（纯几何）：
  - `window_dock(active, game, monitor)`：窗口化时选左/右外侧留白停靠，紧贴游戏；高度=游戏高度；宽度=min(430, 留白-4)，不足 160 或全屏返回 `mode=edge`；
  - 两侧都有留白：champ/post 左、shop/aug 右、game 在选人时放右（避免与 champ 同侧）；只有一侧：同侧按权重上下分；
  - `edge_dock/edge_tab_rect`：全屏时左边缘 30×110 标签 + 80% 屏高临时面板。
- `gamewin.py` 增加 `monitor_rect_for()` / `game_window_metrics()`（按游戏窗口所在显示器算留白）。
- `OverlayWindow` 增加 `set_dock/clear_dock/on_dock_changed`；停靠时 `anchor/fit_content/reposition/content_height/show_overlay` 全部服从停靠槽（并在 show 后拉回几何，避免 Qt 按 sizeHint 改尺寸）。
- `HudManager`：
  - `_apply_docking` 每帧状态/650ms 定时器重新计算停靠；
  - 全屏/无留白进入 edge：常驻面板默认隐藏，只显示左边缘 `EdgeTab`；鼠标到左边缘/标签或进入展开面板才显示，离开 1.1s 收起；
  - `_fs_force_names={"augments","post"}`：海克斯选择与赛后浮层自动展开；`_fs_open_manual` 供 Alt+1/2/3 临时展开；
  - `OverlaySettings.dock_outside=True`，设置→浮层新增“悬浮窗外侧贴边”开关；全屏 toast 提示改为边缘折叠说明。
- 窄栏紧凑：`GameSideOverlay`（<270：2 条技能推荐短格式、套路 3 条、关键海克斯竖排、开黑 10px 去行尾胶囊、海克斯 4 条）；`ChampSelectOverlay`/`CandidateCard`（<270：隐藏“选取”列、头像/字号收小）；`AugmentOverlay`（停靠宽<640：三张卡竖排、卡片贴顶）。
- 回归新增 `check_dock_layout`（左右外侧、单侧上下分、全屏/无留白 edge、不覆盖游戏）；共 35 项。
- 实测：窗口化 1920 屏、游戏 (400,100,1200,800) → 局内 game 侧栏 (2,100,396,800)；选人 champ (2,100,396,800)+game (1602,100,316,800)；左留白 188 时 game (2,60,184,516)+champ (2,580,184,380)；改窗口尺寸后 650ms 内跟随；全屏时 hidden+tab、peek 后 (4,108,380,864) 显示。
- 交付：`release/HexVect_Windows_v1.3.0.zip`（SHA256 `C6C693EDC02211E93461E3845EB88CCDC3099790E65B92F8503F11ED53C182CF`）；
  目录版 `release/HexVect_Windows_1.3.0/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.2.1`、`v1.2.0` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.2.1（已完成）

- 推荐首选修复（`recommender.py`）：
  - 新增 `choose_first()`：排序后跳过本局已选、`pick_rate < 0.1%` 或缺失的候选；
  - 全部候选都有选取率数据但都 <0.1% 时返回 None（不标首选）；只有全部候选都缺选取率时才按胜率兜底；
  - `evaluate` 分轮行缺 pr 时回退该海克斯全池 pr；`AugmentCard` 缺选取率显示“选取 —”；
  - HUD 的两处 rank 映射改为“首选 ①，其余按评分”。
  - 回归 `check_first_recommend_pick_rate`：假数据 + 173 英雄×截图三张海克斯全量检查。
- 选人浮层：
  - 删除“选人中”胶囊与整个“队友”板块（含原开黑分组框）；保留当前英雄、候选/备战席；
  - 首选/推荐边框、首选胶囊、当前英雄名字改青色 `#3FC6C0`；胜率用 `wr_color`；金色仅用于 S/A 档、开黑、已选/关键；
  - 开黑名单保留在局内综合侧栏，改成 11px 每行一人 + 金点 + “开黑”标签。
- 局内综合侧栏配色：
  - 键位行、首选技能行、推荐胶囊、页签、局内推荐徽章改青色；非首选技能行用灰字；金色只留关键海克斯、已选、开黑、S/A。
  - 选人阶段侧栏 x 按 `0.008 + 0.205*scale + 14/sw` 计算，避免高缩放与选人浮层重叠。
- 回归 34 项通过；视觉截图验证通过。
- 交付：`release/HexVect_Windows_v1.2.1.zip`（SHA256 `574E004807976ECA8C028BFE854839C772AD6B2F8EA5C86C2CE84F0D15F47728`）；
  目录版 `release/HexVect_Windows_1.2.1/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.2.0`、`v1.1.9` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.2.0（已完成）

- 新增 `app/ui/overlay/gamepanel.py`：局内左侧综合侧栏（对局内贴左；选人阶段放到 ChampSelectOverlay 右侧 x=0.225，避免重叠）。
  - 顶部「键位与召唤师技能」：键位偏好、胜率/选取率/收益率三条推荐；开黑队友金色名字标签；
  - 下方「套路与数据」：流派、配套海克斯、核心/联动装备件数与名字；关键海克斯金框金字 ★ 高亮；「套路/海克斯」页签可点。
  - `HudManager` 新增 `game` 属性/预览/关闭/透明度；`overlay_policy.OverlayPlan.game`；`OverlaySettings.game_panel` 默认开。
  - `OverlayPlan.game` 在 InProgress/Reconnect 和 ChampSelect 都为真；选人浮层负责队友/备战席，侧栏放右侧。
  - `GameSideOverlay.anchor_panel(in_champ)`：选人 x=0.225，对局 x=0.008。
- 新增 `app/services/playstyles.py`：
  - 用 `hero_details.pairs` 生成流派；核心海克斯按英雄专属 rank/胜率选；
  - 装备 = `core_builds` + `hero_builds.core` + 该组合的 `itemLinks` 去重；
  - 已选海克斯只高亮第一条命中的套路；组合不足时用单海克斯补。
- `app/services/builds.py` 新增 `spell_stats/recommend_spells/spell_name`：
  - 本地 `history` 的 spell1/spell2 聚合；收益率 = 组合胜率 - 同样本总体胜率；
  - 本英雄 ≥12 局且组合 ≥3 局用本英雄；否则全对局（≥3% 且 ≥20 人次）；无样本按近战/远程/辅助给默认组合。
- 设置页「键位」改为「键位与召唤师技能」，键位偏好下方展示全局技能推荐（同板块）。
- 备战席：`TierBadge` 支持颜色覆盖；`champselect._bench_tier_color` S=#FFD54A 黄、A=#E7B04A 金、B/C/D=#8A93A3 灰；无卡面 OCR 时备战席取 5 个。
- `session` 在 InProgress 保留 `premade_groups`，供局内侧栏继续标开黑；End/新选人清空。
- 回归新增：局内侧栏显示策略/套路关键海克斯/召唤师技能字段、备战席颜色；共 33 项。
- 视觉验证：局内侧栏套路页/海克斯页、开黑标签、设置-键位与召唤师技能、备战席 5 档颜色截图均正常。
- 交付：`release/HexVect_Windows_v1.2.0.zip`（SHA256 `42694D1A9786EA27A6B5BDC888F0D913A570CABB226B289119E3ED8ADACB98FB`）；
  目录版 `release/HexVect_Windows_1.2.0/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.9`、`v1.1.8` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.1.9（已完成）

- 数据更新到 26.24：
  - `build_dataset.py` 重跑：DDragon 16.24.1，veyra 统计 2026-12-11，英雄 173、海克斯 235；
  - 新增 `电涌力场`（id 2134，棱彩；官方描述/图标已下载）；`豪猪` 数据保留（id 2139）；
  - `meta.json` patch 改为 26.24，来源增加官方 26.24 公告与 aramkit 公开页交叉核对；
  - `patch_notes.json` 改为 26.24，列英雄增强/削弱、海斗符文、经典模式、赛季末安排；
  - `balance_changes.json` 版本 26.24，写入 9 条海斗符文增强/削弱/重做；26.23 的 10 条海斗英雄承伤/伤害调整继续沿用。
- `豪猪` OCR 修复（`_augment_read`）：
  - 标题宽度下限 1.2% → 0.5%，4K 下两字名不再被滤掉；
  - 精确短名质量门槛 0.50 → 0.30；
  - 单张精确短名允许返回候选；`_on_ocr` 允许单张候选显示；
  - 别名 `豪诸→豪猪`、`电力涌场/电涌立场→电涌力场`；
  - 回归新增：4K 单张 `豪猪`、三张同排 `豪猪`、`电力涌场`/`豪诸` 别名。
- 海克斯榜行增加增强/削弱/重做标记（▲/▼/◆），数据来自 `balance_changes.augments`。
- 回归 31 项通过；数据文件已由构建脚本重写。
- 交付：`release/HexVect_Windows_v1.1.9.zip`（SHA256 `6BC33C2C11C36AEF5BC86FCFAB7BCCBBFF7E0109383D376BBF0B2380C9838078`）；
  目录版 `release/HexVect_Windows_1.1.9/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.8`、`v1.1.7` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.1.8（已完成）

- 英雄数据页 173 卡：
  - 由 173 个 `ChampionCard` QWidget 改为 `QListView + ChampionDelegate`；只画可见项；
  - 卡片静态内容（头像/名字/档位/胜率）渲染到 QPixmap（含 DPR）并缓存，滚动只 blit；
  - 中文+数字统一用 UI 字体，避免 Bahnschrift 无中文时 fallback；
  - 实测低配档：构建 32ms、筛选重建 141ms、选中 4ms；二次滚动 20 次约 149ms。
- 海克斯榜 234 行改为 `QListView + AugmentDelegate`；切换页签约 238ms（旧约 987ms）。
- 角色聊天/主页/选人浮层中含中文的 numeric Label 改为 UI 字体。
- 低配档空闲预热顺序改为 settings → champions → history → toolbox → match → social，间隔 420ms。
- 保留 1.1.7 全部功能；回归 30 项通过。
- 交付：`release/HexVect_Windows_v1.1.8.zip`（SHA256 `3C5CAF133E998157FB469739101E71BF47A04FD430BD4E804DF7EABA59423833`）；
  目录版 `release/HexVect_Windows_1.1.8/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.7`、`v1.1.6` … `v1.0.105`；对应目录版和 zip 均保留。

### 1.1.7（已完成）

- 商店「针对出装」：
  - `app/services/counter_items.py`：敌方回复 ≥2 / 护盾 ≥2 / AD ≥4 / AP ≥4 时按定位推荐装备；
  - ADC 凡性的提醒、AP 莫雷洛秘典、战士刺客炼金朋克链锯剑、坦克荆棘之甲；
  - 纯 AD 补兰顿/冰霜/死亡之舞/守护天使/中娅；纯 AP 补振奋/自然之力/玛莫/女妖；
  - 护盾：AD 巨蛇之牙、AP 影焰；AP 只有「魔法转物理」才出巨蛇之牙，坦克不出巨蛇之牙；
  - 商店新增第三个页签「针对出装」，显示敌方阵容摘要和每件装备的理由。
- 海克斯联动：
  - `Recommender.item_builds` 不再在没选海克斯时用全英雄 itemLinks 硬凑；
  - 有已选海克斯时只补与该海克斯直接关联的 itemLinks；
  - 删除核心页底部「按流派分组；条件样本胜率…」说明。
- 队友开黑：
  - `app/services/premade.py`：最近 10 局共同 gameId ≥2 判为同组；
  - `GameSession._maybe_start_premade` 在选人阶段用后台线程取每名队友最近战绩，缓存 10 分钟；
  - 选人浮层把同组队友用金框圈起并标注「开黑 · N 人」。
- 稳定性：`_tick` 在 InProgress 且无候选时每 3 秒重置 augments 的门控/节流，强制重识别，避免“推荐再也不出现”。
- 回归新增：针对出装（重伤/护甲/破盾/坦克不出巨蛇）、开黑分组。
- 用艾希 × 回复/护盾阵容、三人开黑状态分别渲染验证。
- 交付：`release/HexVect_Windows_v1.1.7.zip`（SHA256 `B5921340C00DD7E13546D14AF77E0CC279FCDEC410CB9FD4F49D6EFC1022AB4A`）；
  目录版 `release/HexVect_Windows_1.1.7/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.6`、`v1.1.5`、`v1.1.4`、`v1.1.3`、`v1.1.2`、`v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.6（已完成）

- 选人卡数 2/3 闪烁：
  - 槽位级滞回：空读保留最后一张 1.5 秒；新卡名连续两帧一致才替换；同一张卡持续出现时刷新时间；
  - `_publish_offer_slots` 首次非空立即发布，后续变化仍两帧防抖；
  - `ChampSelectOverlay` 用客户端候选补齐到 2~3 张（客户端候选仅 2~3 个时）。
- 选人识别提速：
  - ChampSelect 轮询 70ms（均衡/高配）、100ms（低配模式）、150ms（低配档）；
  - 阈值重试链 170/180/190/200/140，命中后按槽位缓存。
- 连续重开卡死：
  - `main.py` 增加 `QLocalServer` 单实例锁；第二次启动只发 `show` 并退出；
  - 已有实例收到连接后 `showNormal/show/raise_/activateWindow`；
  - `aboutToQuit` 停止 session、关闭浮层、删除单实例管道。
- 注意：旧版本没有单实例锁；测试 1.1.6 前要先从托盘/任务管理器彻底退出旧版，否则可能两份同时运行。
- 回归新增：槽位空读保持、换卡两帧、首次立即发布。
- 交付：`release/HexVect_Windows_v1.1.6.zip`（SHA256 `3ED17C2734C86E7BB833FC6A1EEAF3CDAAC5BE9FD169BC475E36DDB9C00175B0`）；
  目录版 `release/HexVect_Windows_1.1.6/HexVect/`，开发态 `dist/HexVect/`。
- 单实例实测：连续启动两次，进程数保持 1；第二份退出，第一份正常退出。
- 回退点：git 标签 `v1.1.5`、`v1.1.4`、`v1.1.3`、`v1.1.2`、`v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.5（已完成）

- 选人未选英雄“偶尔只推荐一个”：
  - 用户新截图左卡铁铠冥魂、右卡永恒梦魇，原阈值 160/180 都漏读左卡，只剩客户端候选的魔腾；
  - 逐阈值实测：铁铠冥魂 170/190/200 可读，永恒梦魇 140~200 多数可读，无畏战车 180；
  - `_poll_screen` 按槽位记住上次成功的二值化阈值；`_on_ocr` 漏读时依次尝试 180/170/190/200/140；
  - `ChampSelectOverlay` 未选英雄且 OCR 只有 1 张时，用客户端候选（仅 2~3 个）补齐到 2~3 张；超过 3 个不补。
- 1.1.4 的窗口/焦点回退保留。
- 回归仍为 27 项；真实截图验证左右卡均能读出。
- 交付：`release/HexVect_Windows_v1.1.5.zip`（SHA256 `E4456537D2F6753296BB7E5875BF4DF6513F8F91CAE780BFD84DDB4444C28A87`）；
  目录版 `release/HexVect_Windows_1.1.5/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.4`、`v1.1.3`、`v1.1.2`、`v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.4（已完成）

- 回退 1.1.3 的严格窗口/焦点校验：
  - `find_game_window` 恢复按 `RiotWindowClass` / 标题发现，不再只认单一类名；
  - 选人恢复 `find_client_window() or find_game_window()`，不再只认 `LeagueClientUxRender`；
  - 删除 `_valid_ocr_target` 的前台 + `WindowFromPoint` 硬校验；
  - `plan_overlays` 不再用 `window_focused` 阻断，失焦不隐藏浮层。
- 原因：部分客户端窗口类名/焦点判断与预期不同，严格校验导致完全找不到目标，所有浮层不显示。
- 保留 1.1.3：三槽位卡名 OCR、二值化 160 + 180 重试、称号长度比匹配、`pick_locked`、OCR 优先/客户端兜底。
- 代价：Alt-Tab 后可能重新出现“读到其他窗口”的误识别；后续若要加回保护，必须用不阻断正常浮层的轻量方式（如只校验目标窗口进程名/可见性，不做前台硬阻断）。
- 交付：`release/HexVect_Windows_v1.1.4.zip`（SHA256 `103CDCE2F51E72A2E1A6C42D736B18759A7B7A0F53109692CE05B514C730EFAC`）；
  目录版 `release/HexVect_Windows_1.1.4/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.3`、`v1.1.2`、`v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.3（已完成）

- 「切屏就出现李青」：
  - `find_game_window` 只认 `RiotWindowClass`，不再接受标题含“英雄联盟”的浏览器/任意窗口；
  - 选人只认 `LeagueClientUxRender` / `RiotClientMain`，不再回退 Riot Client 启动器（RCLIENT）；
  - `_valid_ocr_target` 要求目标窗口是前台窗口，且目标点最上层窗口根/进程属于该窗口；
  - 失焦时停止 OCR 并设置 `window_focused=False`，`plan_overlays` 直接隐藏所有游戏浮层；日志会写“失焦，暂停 OCR”。
- 选人三张大卡：
  - `champ_offer_0/1/2` 改为左/中/右槽位，y=0.50~0.77，排除下方备战席小卡行；
  - 卡名先二值化（阈值 160）+ 2x，漏读时用 180 再试一次；
  - 卡名匹配只用英雄称号 + 长度比，修复“灰烬驱魔人”被单字名“烬”抢先匹配；
  - 未选英雄时 OCR 优先，客户端 bench/pickable 只在 OCR 全空时兜底。
- 用用户提供的 4 张真实选人截图验证：2 卡（辛吉德/洛）、3 卡（厄加特/库奇/洛克）、2 卡（嘉文四世/莫德凯撒）均能读全，不再出现李青。
- 回归新增：`window_focused` 失焦隐藏、称号长度比（灰烬驱魔人 ≠ 烬）。
- 交付：`release/HexVect_Windows_v1.1.3.zip`（SHA256 `04C0D26B18591E397C67325D89502482442483F4AC711D64DA4D8420D0BD22EA`）；
  目录版 `release/HexVect_Windows_1.1.3/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.2`、`v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.2（已完成）

- 海克斯「还有 1 张未识别」：
  - 本地 `augments.json`（233 条）确认 `死之舞`、`濒死悟道`、`全能龙魂` 均存在，属于 OCR 漏读，不是数据缺条；
  - WinRT 偶尔把卡名和下方稀有度标签并成一行（如「死之舞黄金」），长度比 3/5 低于 0.72 被过滤；
  - `_augment_read` 现在对「棱彩/黄金/白银」前缀、后缀各生成一个候选形式，只有能匹配真实海克斯名才采纳。
- 选人阶段未选英雄无推荐：
  - 新增 `LcuClient.pickable_champion_ids()`，调用 `/lol-champ-select/v1/pickable-champion-ids`；
  - ARAM 未选英雄时若返回 ≤6 个英雄，直接写入 `st.bench`，不再依赖 `benchChampions` 或卡面 OCR；
  - `ChampSelectOverlay` 未选英雄时优先用客户端候选，OCR 只兜底；点击候选卡走 `pick`，不再误走 `bench_swap`；
  - 思路参考 Aevrilen/veyra-assist 公开早期源码的 `pickableChampionIdArray` 用法，未复制代码。
- 英雄数据详情跳动：
  - 平衡卡固定 108、核心出装固定 280、高胜率组合固定 300；
  - 海克斯列表从每 12 行分帧加载改为一次建完（最多 80 行）；
  - 三个英雄 × 两个阶段实测面板高度完全一致。
- 回归新增：卡名+稀有度后缀、`benchChampions` 整数数组、锁定状态。
- 交付：`release/HexVect_Windows_v1.1.2.zip`（SHA256 `E15E1A82C3979E1C09DCFCC2CD0F748C918092A6B8908DAFB9EBE5267BAA08EE`）；
  目录版 `release/HexVect_Windows_1.1.2/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.1`、`v1.1.0`、`v1.0.105`；对应目录版和 zip 均保留。

### 1.1.1（已完成）

- 修复「打开商店后装备推荐浮层不弹」：
  - `overlay_policy.py` 不再用 `augment_visible` 单独阻断商店（候选本身已由 `candidates` 阻断）；1.1.0 开始真实置位后，一个滞留的 True 会把商店永久压住；
  - 商店 OCR 改为先认「所有物品/全部物品/配装方案/可合成」等页签，再判断「海克斯/强化」；部分客户端商店自带“海克斯”页签，旧顺序会立刻把商店判成关闭；
  - 商店开着时海克斯识别必须连续两帧一致，只有三张卡落在标准列位（0.29/0.50/0.71）才允许单帧发布，避免商店格子误认顶掉商店浮层。
- 低配机优化：
  - `≤12` 逻辑线程或用户选「低配优先」时进入低配识别模式：海克斯 100ms、商店 0.7s 轮询；
  - 低配下海克斯截图 0.9（实测 1440p 仍 3/3，OCR 约 25ms→12ms），商店截图最低 0.8；
  - 修正 `capture_scale` 在无 cv2/打包态下对 0.7、0.9 实际不生效的问题；选人阶段保持原分辨率；
  - WinRT OCR 复用线程内 asyncio loop，减少每帧 new/close 开销。
- 回归新增：商店页签优先于“海克斯”、`augment_visible` 不阻断商店、标准列位判断、无 cv2 降采样、低配阈值。
- 交付：`release/HexVect_Windows_v1.1.1.zip`（SHA256 `6640A60E7A1331F52630B8FA028155DAC471A6E37BCEE086AEAD63495AFF7F45`）；
  目录版 `release/HexVect_Windows_1.1.1/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.1.0`、`v1.0.105`；1.1.0/1.0.105 的目录版和 zip 均保留。

### 1.1.0（已完成）

- 海克斯识别速度/准确率：
  - `OcrWorker` 改为按区域优先级取帧：`augments` > 选人 > `shop`，并丢弃排队超过 0.6s 的过期帧；
  - 原图优先识别（1440p 真实截图 19–24ms），不足 3 张时才用 `prepare_augment_frame` 增强图重试；
  - `WinRtBackend` 改用整行 word 包围盒并集，宽度过滤才真正生效；
  - 候选行增加整行宽度（2%~20% 区域宽）与列距（0.095~0.32）校验，描述行更难混入；
  - 少于 3 张时仍显示已识别卡，并在浮层副标题提示「还有 N 张未识别」；
  - 商店打开时改为低频（0.55s）探测卡名带，只接受三张卡名逐字命中的强结果，解决整轮漏卡；
  - 对局中无候选 70ms、有候选 120ms 轮询；0.9s 无回包改 1.5s，避免把暂时漏读误判成本轮结束；
  - `augment_visible` 现在是真实状态（候选出现置 True，点卡/结束置 False）。
- 版本号 `app/core/paths.py` 升至 1.1.0；README / 交接文档同步。
- 交付：`release/HexVect_Windows_v1.1.0.zip`（SHA256 `2BF99843CCA65BB3DEA0BBEB6E04B2B003D3127C1E37F109FD76629F586B5E28`）；
  目录版 `release/HexVect_Windows_1100/HexVect/`，开发态 `dist/HexVect/`。
- 回退点：git 标签 `v1.0.105`；旧构建在 `release/HexVect_Windows_1105/`、`release/HexVect_Windows_v1.0.105.zip` 与 `_stale_builds/`。

### 还没做/需要真机验证

1. 自动点赞的最终效果要在真实结算界面验证；接口返回成功不等于客户端一定落盘，代码会提示“客户端确认有延迟”。
2. 海克斯名字带是按国服 16:9、标准 UI 缩放实测的。用户如果改 UI 缩放/窗口模式/分辨率，区域可能偏；工具箱 → 区域校准可调 `海克斯三选一`。
3. 商店打开时当前会跳过海克斯 OCR（避免装备名误判）。如果以后要支持“商店开着也能识别卡”，需要先做卡框/金边检测，不能直接放开区域。
4. `README.md` 的细节可能落后于代码（版本标题已更新），以 `paths.py` 和 `docs/HANDOFF.md` 的历史记录为准。
5. 旧构建在 `_stale_builds/`，排查旧版本可以看，但**不要把它当成当前源码**。

## 5. 给 Codebuddy 的最小上下文

打开 `E:\HaiDouAssistant` 后，让它先读：

- `docs/CODEBUDDY_HANDOFF.md`（本文）
- `docs/SAFETY.md`
- `docs/data-source.md`
- `README.md`
- `app/core/config.py`
- `app/core/paths.py`
- `app/services/session.py`
- `app/services/ocr.py`
- `app/services/screen.py`
- `app/services/lcu.py`
- `app/services/recommender.py`
- `app/ui/overlay/hud.py`
- `app/ui/overlay/augments.py`
- `build/check_regressions.py`
- `build/build_exe.py`

不需要读：
- `_stale_builds/`
- `dist/`、`release/` 里的二进制
- `build/*.png` 的调试截图
- `%APPDATA%\HexVect`（用户隐私数据）

## 6. 用户需要给 Codebuddy 的信息

1. **项目路径**：`E:\HaiDouAssistant`。
2. **当前目标**：例如“把海克斯识别做得更稳/更快”“修某个页面布局”等。
3. **复现信息**：
   - 游戏分辨率、显示模式（无边框/窗口/全屏）、UI 缩放；
   - 问题截图/录屏（尤其三选一界面、结算界面）；
   - `%APPDATA%\HexVect\app.log`（发生问题后复制一份，注意里面可能有玩家名）；
   - 期望行为 vs 实际行为。
4. **环境信息**：Windows 版本、Python 版本、是否安装中文 OCR 语言包。
5. **不要提供**：QQ/微信账号密码、Riot 账号密码、lockfile 中的 token/端口、支付信息。LCU 的本地 token 程序会自己读，不需要给。
6. **数据/合规要求**：不要上传玩家战绩；不要接未授权数据源；改动自动化功能前先确认风险。

## 7. 可以直接发给 Codebuddy 的开场提示

```text
你接手一个已有的 Windows 桌面项目 HexVect，项目根目录：
E:\HaiDouAssistant

不要打开 C:\Users\<用户名>\WorkBuddy\spaces\...，那只是会话工作区，不是源码。

先按顺序阅读：
1. docs/CODEBUDDY_HANDOFF.md
2. docs/SAFETY.md
3. docs/data-source.md
4. app/services/session.py、ocr.py、screen.py、lcu.py
5. build/check_regressions.py、build/build_exe.py

项目是《英雄联盟》国服海克斯大乱斗助手，Python 3.13 + PySide6。
硬约束：只调用官方客户端本地 LCU 接口 + 本地屏幕 OCR；不注入、不读游戏内存、
不解析封包、不改客户端文件、不做反作弊对抗。不要删除用户数据目录
%APPDATA%\HexVect，也不要直接删除 dist/release/_stale_builds。

当前版本 1.6.5，当前任务是：
【在这里写你要它做的事】

工作流程：
- 先运行 python build/check_regressions.py，确认基线通过；
- 改动后先跑回归，再运行 python run.py 做冒烟；
- 打包用 python build/build_exe.py（目录版）；不要用 onefile 版作为主分发包；
- 如果涉及 OCR/浮层，先看用户提供的截图和 app.log，再改；
- 不确定的游戏内行为先问我，不要猜接口字段。

先告诉我你读完后对项目结构、当前状态和风险的理解，再开始改代码。
```

## 8. 交接检查清单

- [ ] Codebuddy 打开的是 `E:\HaiDouAssistant`。
- [ ] 已确认 `python build/check_regressions.py` 通过。
- [ ] 已确认当前版本号 `1.1.2`。
- [ ] 已说明哪些目录不能删。
- [ ] 已提供最近一次问题截图/日志。
- [ ] 已说明当前任务和验收标准。
- [ ] 已确认不提供账号密码、token、玩家隐私数据。
- [ ] 如要长期维护，已 `git init` 并做首次提交（建议把 `dist/`、`release/`、`_stale_builds/`、`build/pyi/` 加入 `.gitignore`）。

## 9. 验收标准（通用）

- `python build/check_regressions.py` 输出 `regressions OK`。
- `python run.py` 能正常打开主界面，不出现未处理异常。
- `python build/build_exe.py` 能生成 `dist/HexVect/HexVect.exe`。
- 改动涉及 OCR 时，必须用至少一张真实三选一截图验证三张卡名/顺序。
- 改动涉及点赞时，必须说明是否在真实结算界面验证过；没有验证要明确写“未真机验证”。
