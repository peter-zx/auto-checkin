# 通用签到工具

Windows 本地运行，`sites.json` 配置目标。当前预置天翼智汇（`teleai`）、WorkBuddy 加油站（`workbuddy`）、豆包工作（`doubao`）。

## 📤 分享给他人（软硬件 + 提示词）

- **代码仓库**：`https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git`
  （**公开模板**：仓库内**不含任何令牌/账号/密码/登录态**，匿名克隆即可；每个人的
  应用路径、登录态、每日状态都在**自己机器上**生成，不进仓库）
- **标准触发提示词**：见 [`PROMPT.md`](PROMPT.md)。把里面的【提示词】整段发给对方，
  对方粘贴到自己的 WorkBuddy 对话，WorkBuddy 会按步骤帮他把工具装好、注册计划任务。
- **关键限制（务必知悉）**：WorkBuddy 的 AI **无法替用户点"立即领取"按钮**（无权限），
  所以领积分/打卡由**本地脚本 + 计划任务**完成，WorkBuddy 只是**配置向导**。
- **换电脑复刻**：照 [`REPLICATE.md`](REPLICATE.md)，跑 `setup.ps1` 即可。
- **新设备复刻 / 环境变量清单 / 配置清单 / 平台适配**：看 [`USAGE.md`](USAGE.md)
  （环境变量清单、`sites.json` 全字段、端口与自启动清单、计划任务清单、复刻验证清单、故障排查表）。

**各平台的按钮点击线路、DOM 坐标、判定文案、已知陷阱全部记录在 [`PLATFORMS.md`](PLATFORMS.md)。**
新增平台照那份手册做实测即可，**不需要改动 `checkin.py`**。

**💻 要在另一台电脑复刻整套工具？照 [`REPLICATE.md`](REPLICATE.md) 做** —— 含目录路径、
环境搭建、端口/自启动/计划任务配置、**全部卡点与核心解法**，照做即可。
环境变量与配置清单的速查见 [`USAGE.md`](USAGE.md)。

## 安装

**一键复刻（推荐）**：在另一台电脑上拷贝项目后运行

```powershell
powershell -ExecutionPolicy Bypass -File setup.ps1
```

脚本会自动：建 venv、装依赖、**探测应用路径 + 分配空闲端口**（`--setup --auto`）、
配 WorkBuddy/豆包启动端口（自启动 + 快捷方式）、注册两个计划任务
（23:00 领取 + 23:40 复检）、跑 pytest 验证。**全程不硬编码路径/端口**。
幂等可重跑。应用不在默认位置时用 `-WorkBuddyExe/-DoubaoExe` 指定。

手动等价：

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements.txt
```

需要本机 Google Chrome。依赖仅安装于项目环境。详见 [`REPLICATE.md`](REPLICATE.md)。

## 通用化：自动探测 + 人机协作

工具是**配置驱动**的（核心 `checkin.py` 不用改），自动适配每台电脑：

```powershell
.venv\Scripts\python.exe src\checkin.py --list          # 列出站点：应用/端口/今日状态
.venv\Scripts\python.exe src\checkin.py --setup         # 向导：探测路径，缺失则问你安装目录
.venv\Scripts\python.exe src\checkin.py --setup --auto  # 无人值守：只自动探测，不提问
```

- **自动探测应用路径**：按 `sites.json` 的 `detect` 候选列表探测（支持环境变量、`*` 版本目录通配）
- **自动匹配端口**：配置的 `port` 被无关进程占用时自动顺延找空闲端口
- **人机协作**：`--setup` 探测不到就问你要安装目录（`--auto` 跳过，供计划任务/脚本用）
- **平台选择**：`--site workbuddy,doubao`（逗号分隔多个）

## 运行

```powershell
.venv\Scripts\python.exe src\checkin.py              # 全部站点
.venv\Scripts\python.exe src\checkin.py --site teleai
.venv\Scripts\python.exe src\checkin.py --site workbuddy,doubao   # 多选
.venv\Scripts\python.exe src\checkin.py --force      # 忽略当日已点击记录
.venv\Scripts\python.exe src\checkin.py --recheck    # 复检：确保今日所有站点已领+已发消息，未满足则补跑
```

程序运行完即退出，无后台服务。

## 架构：CDP 接管（当前主方案）

不再依赖 pywinauto/UIA 枚举桌面控件（UIA 全桌面枚举会挂起，`click_input()` 在非交互会话下会报 *no active desktop*）。现在统一走 **Chrome DevTools Protocol**：

- 网页站点：复用 `.runtime/browser` 持久化登录配置，端口 `9222`
- 桌面 Electron 应用：让其带 `--remote-debugging-port` 启动，`workbuddy` 用 `9223`、`doubao` 用 `9224`
- 程序自动检测端口；未就绪时自动拉起对应程序并轮询等待

| 站点 | 端口 | 领取按钮 | 判定 |
|---|---|---|---|
| teleai | 9222 | 立即领取 | `done: 今日已领` |
| workbuddy | 9223 | 立即领取 | `absent: 侧栏卡0圆点消失`（Shadow DOM 轮播卡0被移除即已领） |
| doubao | 9224 | 立即签到 | `absent: 立即签到`（按钮消失即已领） |

> 详细线路见 [`PLATFORMS.md`](PLATFORMS.md)。

### 桌面应用启动端口（已配置，无需手动操作）

- `HKCU:\...\CurrentVersion\Run` 自启动项已加 `--remote-debugging-port=9223`（WorkBuddy）
  与 `9224`（豆包工作，并保留 `--launch_from=auto_run`）
- 开始菜单与桌面的 `WorkBuddy.lnk` 已加同参数

WorkBuddy 是单实例应用：**必须以带端口的方式启动**，运行中无法补加端口。
若端口未就绪，报"请重启后重试"。

## 配置（sites.json）

### 网页 CDP

```json
{"id":"teleai","name":"...","type":"cdp","port":9222,"browser":true,
 "url":"https://...","steps":["立即领取"],"done":["今日已领"]}
```

- `browser: true`：网页站点，用本机 Chrome + `.runtime/browser` 持久化登录配置
- `port`：首选 CDP 端口；被占用时自动顺延找空闲端口
- `steps`：依次点击的文字，末尾为领取按钮；若按钮已可见则跳过前面的菜单点击（菜单步可跳过，但领取按钮始终会点击）
- `done`：出现任一文字即视为已领取，跳过且不重复点击。配置后点击**必须**在 10 秒内检测到该文案，否则报错并**不写入成功状态**（避免"点了但没生效"被记为成功）

### 桌面应用 CDP（Electron）

```json
{"id":"workbuddy","name":"WorkBuddy 加油站","type":"cdp",
 "port":9223,
 "detect":["%LOCALAPPDATA%\\Programs\\WorkBuddy\\WorkBuddy.exe","C:\\Program Files\\WorkBuddy\\WorkBuddy.exe"],
 "app":"C:\\...\\WorkBuddy.exe",
 "dismiss":["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"],
 "steps":["立即领取"],
 "absent":["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"],
 "chat":{"input":["[contenteditable=\"true\"]","textarea"],"text":"每日签到打卡","submit":"Enter"}}
```

- `detect`：**自动探测候选路径列表**（支持环境变量如 `%LOCALAPPDATA%`、`*` 版本目录通配）。
  运行时若 `app` 未配置/不存在，就按此列表探测第一个存在的
- `app`：**本机已解析的可执行文件路径**，由 `--setup` 自动写入（探测到）或手动填写；为空时用 `detect` 探测
- `url`：页面定位用**子串**匹配（多 page 的 Electron 应用靠它选中真正的主界面），命中即复用该页、不会 `goto` 刷新
- `chat`：领取后在输入框发消息（**可选**）。workbuddy/doubao 配了，发「每天打卡」**激活有效对话**
  （与领积分无关；WorkBuddy 自己承认 AI 端无权限点领取）。`input` 按顺序尝试选择器；`submit` 为 `"Enter"` 或选择器。
  `new_conversation`（**可选**，如 `"新建任务"`）：发送前先点它**开一个全新对话**，
  让打卡消息隔离、**不干扰其他项目**（workbuddy 已配）
- 未配置的站点若 `window_title`/`button` 齐全，仍走 `windows` 类型（win32 找窗口 + UIA 点按钮）

### 定位写法

`steps`/`done`/`absent`/`dismiss` 的每一项都支持：

- `"文字"` —— 按可见文字精确匹配
- `"~CSS 选择器"` —— 按选择器匹配
- `"文字|last"` / `"文字|N"` —— 同名元素多处出现时取末位或第 N 位

### 其他字段

| 字段 | 含义 |
|---|---|
| `port` | 首选 CDP 端口；被占用时自动顺延找空闲端口 |
| `detect` | 自动探测候选路径列表（支持环境变量、`*` 版本目录通配） |
| `browser` | `true` 表示网页站点，用本机 Chrome + 持久化登录配置 |
| `ready` | **可选**，页面"加载完成"信号列表（任一出现即就绪）；配了则先等它再判已领，防冷启动/更新后晚渲染误判 |
| `absent` | 反向判定：这些文字**全部消失**即视为已领（领取按钮本身消失） |
| `dismiss` | 点击前先尽力关闭的遮挡弹窗（文字或 `~CSS 选择器`，失败忽略） |
| `launch_args` | 附加启动参数（如豆包需要 `--launch_from=auto_run` 保留登录态） |
| `click_method` | 点击方式：`"click"`（默认）或 `"dispatch"`（带动画页面用，如豆包） |

`done` 与 `absent` 都可用于前置跳过判定和点击后验证；配置了就必须通过，
否则报错且**不写入成功状态**。

## 每日自动运行

已注册 3 个 Windows 计划任务（都走 `run_checkin.ps1` 日志包装，输出写 `.runtime\logs\`）：

| 任务 | 触发 | 做什么 |
|---|---|---|
| `UniversalCheckin` | 每天 09:00 | 早晨领取 |
| `universal-checkin` | 每天 23:00 | 晚间领取（开始即执行错过的运行，电池电源也运行，限时 30 分钟） |
| `universal-checkin-recheck` | 每天 23:40 **+ 每次登录** | 复检补漏 + **开机登录即补**（幂等，登录后自动补当天没领的） |

需在用户已登录状态下运行（`Interactive`）。**`recheck` 带登录触发器**：开机登录后约 1 分钟
自动 `--recheck`，不需要等 23:00，也**不依赖 opencode**。

**复检逻辑**：确保今日**所有站点已领取、配了 chat 的已发消息**（完整签到=领取+发消息，30 天连签需要）。
未满足的站点自动补跑。主任务偶发失败时，复检会兜底补上。

**日志**：每次运行追加到 `.runtime\logs\checkin-YYYY-MM-DD.log`，含每平台结果与退出码。

手动测试：

```powershell
Start-ScheduledTask -TaskName "universal-checkin"   # 主任务
Start-ScheduledTask -TaskName "universal-checkin-recheck"  # 复检
Get-ScheduledTaskInfo -TaskName "universal-checkin"   # 看 LastTaskResult，0 为成功
Get-Content .runtime\logs\checkin-$(Get-Date -Format yyyy-MM-dd).log -Encoding UTF8  # 看运行日志
```

## 测试

```powershell
.venv\Scripts\python.exe -m pytest
```

47 个测试覆盖状态读取（含 BOM）、CDP 就绪与失败路径、网页/桌面两种接管分支、当日去重、
`--force`、`absent` 反向验证、定位后缀解析、`click_method` 分发点击、**复检模式**、
**已领仍发消息**、**自动探测路径/端口匹配/多站点选择/--list/--setup 向导**、
**升级丢端口自动重启**、**`ready` 防冷启动误判**，以及回归测试
（最终按钮已可见仍须点击、点击后判定未通过必须报错、absent 前置判定等待时长）。

## 注意

- 状态保存在 `.runtime/state.json`，与 `.runtime/` 一同被 `.gitignore` 排除
- 当天重复运行会被当日记录拦住；`--force` 可绕过
- **点击不等于积分到账**，请在平台核对
- 首次使用需手动登录一次，登录态保存在 `.runtime/browser`
- 按钮/文案变化时修改 `sites.json`
- **应用升级后自动兜底**：WorkBuddy 自动升级会**自重启丢调试端口**，`_ensure_cdp`
  检测到"在跑但未带端口"会**自动带端口重启**；`ready` 防冷启动晚渲染误判。升级后
  建议 `checkin.py --recheck` 确认三平台都过（详见 `PLATFORMS.md` 稳定检查清单）。
