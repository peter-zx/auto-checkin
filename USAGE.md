# 使用说明（universal-checkin）

> **一套脚本，三平台每日自动领积分 + 打卡发消息。** 本文是**操作手册**：
> 环境变量清单、配置清单、平台适配、新设备复刻、故障排查。
> 架构原理见 [`README.md`](README.md)，跨机器复刻细节见 [`REPLICATE.md`](REPLICATE.md)，
> 各平台按钮线路见 [`PLATFORMS.md`](PLATFORMS.md)。

---

## 0. 30 秒快速上手（已复刻过的设备）

```powershell
cd <PROJECT>
$env:PYTHONIOENCODING="utf-8"        # 必须，见第 3 节
.venv\Scripts\python.exe src\checkin.py --list      # 看应用/端口/今日状态
.venv\Scripts\python.exe src\checkin.py --recheck    # 三平台"复检通过"即达标
```

---

## 1. 平台适配

| 平台 | 是否支持 | 说明 |
|---|---|---|
| **Windows 10/11** | ✅ 完整支持 | 计划任务 + 自启动 + `.lnk` 均为 Windows 机制，工具按 Windows 设计 |
| **macOS / Linux** | ⚠️ 部分 | 无 WorkBuddy / 豆包桌面版（仅 Windows 提供），这两平台**不适用**；teleai 网页部分理论可用，但计划任务（`launchd`/`cron`）需自行改写，**未验证** |

> **结论**：新设备请用 **Windows** 复刻。脚本、配置、文档均已按 Windows 验证（Python 3.13 + Playwright + Google Chrome）。

---

## 2. 前置条件

| 项 | 要求 |
|---|---|
| 系统 | Windows 10/11，已登录桌面（计划任务是 Interactive 登录） |
| Python | **3.13**（`py -3.13` 可用） |
| 浏览器 | **Google Chrome**（teleai 网页站点用；`--user-data-dir` 存登录态） |
| 应用 | WorkBuddy、DoubaoWork 桌面版（Electron） |
| 网络 | 能访问 `pypi.org`（装依赖）、三个目标站点 |

---

## 3. 环境变量清单 ⚠️（最容易踩的坑）

| 变量 | 期望值 | 为什么 |
|---|---|---|
| **`PYTHONIOENCODING`** | `utf-8` | Windows 控制台默认 GBK，打印中文报 `UnicodeEncodeError`。**每条运行命令前先设** |
| **`HTTP_PROXY`** / **`HTTPS_PROXY`** | **必须为空** | 指向**没在跑的代理**（如 `http://127.0.0.1:7890`）会让 WorkBuddy 领取报 `connect ECONNREFUSED 127.0.0.1:7890` |
| **git `http.proxy` / `https.proxy`** | **必须为空** | 写死了死代理会导致 `git clone` / `git push` 连不上（连 `127.0.0.1:7890` 超时） |
| 系统代理 `ProxyEnable` | `0` 或指向可用代理 | 为 `1` 且代理没跑，同样导致 ECONNREFUSED |

**排查与修复命令：**

```powershell
# 1) 运行前设 UTF-8（每条命令前）
$env:PYTHONIOENCODING="utf-8"

# 2) 清掉死代理环境变量（User 级 + 当前会话）
[Environment]::SetEnvironmentVariable('HTTP_PROXY',$null,'User')
[Environment]::SetEnvironmentVariable('HTTPS_PROXY',$null,'User')
$env:HTTP_PROXY=$null; $env:HTTPS_PROXY=$null

# 3) 清掉 git 写死的代理（这个最隐蔽，变量为空也照样连不上）
git config --global --unset http.proxy
git config --global --unset https.proxy

# 4) 修完后重启目标应用再领
```

> **注意**：死代理会导致**领取失败**（WorkBuddy 不消失）和 **git 推送失败**两种现象，
> 但 `state.json` 都不会记成功，次日自动重试。清代理后**应用要重启**才生效。

---

## 4. 配置清单（`sites.json`）

每个站点一个对象，字段如下：

| 字段 | 必需 | 含义 |
|---|---|---|
| `id` | ✅ | 唯一标识（`teleai`/`workbuddy`/`doubao`） |
| `name` | ✅ | 显示名 |
| `type` | ✅ | `cdp` / `web` / `windows` |
| `port` | ✅(cdp) | 首选 CDP 端口；被占用时自动顺延找空闲 |
| `detect` | 建议 | 自动探测候选路径列表（支持 `%ENV%`、`*` 版本目录通配） |
| `app` | 可选 | 本机已解析的可执行路径；为空时按 `detect` 探测 |
| `browser` | 可选 | `true` = 网页站点，用本机 Chrome + `.runtime/browser` 登录配置 |
| `url` | 可选 | 页面定位（子串匹配，多页 Electron 应用靠它选主界面） |
| `ready` | 建议 | **加载完成信号**（任一元素出现）。配了才等它再判已领，防冷启动误判 |
| `steps` | 领取必需 | 依次点击的文字，末尾是领取按钮 |
| `done` | 可选 | 正向判定：出现任一文字 = 已领 |
| `absent` | 可选 | 反向判定：这些元素全消失 = 已领（领取按钮消失） |
| `dismiss` | 可选 | 点按钮前先尽力关闭的遮挡物（或强制切轮播卡） |
| `click_method` | 可选 | `"click"`（默认）或 `"dispatch"`（带动画页面，如豆包） |
| `launch_args` | 可选 | 附加启动参数（豆包需 `--launch_from=auto_run`） |
| `chat` | 可选 | `{input, text, submit, new_conversation}` 领取后发消息 |

**聊天子字段（`chat`）：**

| 字段 | 含义 |
|---|---|
| `input` | 输入框选择器列表，按顺序尝试 |
| `text` | 发送的消息（如 `每天打卡`） |
| `submit` | `"Enter"` 或发送按钮选择器 |
| `new_conversation` | **可选**，发送前点它开新对话（如 `"新建任务"`），打卡不干扰其他项目 |

**定位写法**（`steps`/`done`/`absent`/`dismiss`/`ready`/`new_conversation` 通用）：

- `"文字"` —— 按可见文字精确匹配
- `"~CSS 选择器"` —— 按选择器匹配（`~` 前缀），可穿透 open Shadow DOM
- `"文字|last"` / `"文字|N"` —— 同名元素取末位或第 N 位

---

## 5. 端口与自启动清单

| 平台 | 端口 | 应用 | 启动参数 |
|---|---|---|---|
| teleai | `9222` | 本机 Chrome（`browser: true`） | `--user-data-dir=.runtime/browser` |
| workbuddy | `9223` | WorkBuddy.exe | `--remote-debugging-port=9223` |
| doubao | `9224` | DoubaoWork.exe | `--launch_from=auto_run --remote-debugging-port=9224` |

**端口要写到自启动**（HKCU Run + `.lnk` 快捷方式），`setup.ps1` 会自动写。
单实例应用（WorkBuddy）**必须带端口启动**，运行中无法补加，只能重启。

---

## 6. 计划任务清单

| 任务名 | 触发 | 动作（走 `run_checkin.ps1` 日志包装） |
|---|---|---|
| `UniversalCheckin` | 每天 **09:00** | `run_checkin.ps1`（早晨领取） |
| `universal-checkin` | 每天 **23:00** | `run_checkin.ps1`（晚间领取） |
| `universal-checkin-recheck` | 每天 **23:40** + **每次登录** | `run_checkin.ps1 --recheck`（复检补漏 + 开机登录即补） |

设置：`LogonType=Interactive`（**必须已登录桌面**）、`StartWhenAvailable=True`（错过补跑）、
`ExecutionTimeLimit=30 分钟`、`MultipleInstances=IgnoreNew`。

**为什么 3 个任务**：`--recheck` 是幂等的（`state.json` 记了当日就跳过，失败不记、次日重试），
所以**登录即补跑**能覆盖"开机后没打卡"的情况——你开机登录后，复检任务自动补当天没领的，
**不需要等 23:00，也不需要打开 opencode**。

**每次运行都写日志**：`.runtime\logs\checkin-YYYY-MM-DD.log`（含运行命令、每平台结果、退出码）。
排查故障先看这个日志。

> **注意**：`recheck` 任务带**登录触发器**，登录后约 1 分钟自动跑一次 `--recheck`；
> 此时三应用可能还在冷启动，工具内置 `ready` 等待（45s）+ `absent` 前置判定兜底，
> 不会静默漏领。若日志显示某平台失败，次日/下次触发会自动重试。

---

## 7. 新设备复刻（一键）

### 7.1 克隆

### 7.1 克隆

**本仓库作为公开模板发布**：仓库内**不含任何令牌/账号/密码**，克隆即得"空模板"，
每个人的登录态、应用路径、每日状态都在**自己机器上**生成，不进仓库。

| 仓库可见性 | 克隆是否需要凭据 | 说明 |
|---|---|---|
| **公开**（模板的目标状态） | ❌ 不需要 | 任何人匿名 `git clone` 即可，和 GitHub 开源项目一样 |
| 组织可见 / 私有 | ✅ 需要 | 组织成员/本人用**访问令牌**认证（见下） |

> **访问令牌**（形如 `pt-LF2W..._...`）是仓库管理页给的**认证凭证**，用在 clone 的
> **密码位**，**不是分支名**，也**不要拼进 URL 路径**。它只在你把仓库设为私有/组织可见时
> 才需要；公开状态下克隆免凭证。令牌请**永远不要提交进仓库**。

```powershell
# 公开模板：匿名克隆（首选，无需任何令牌）
git clone -b stable-v2026-12-16 https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git D:\checkin

# 若仓库为私有/组织可见：首次提示输入密码处粘 pt- 令牌
git clone -b stable-v2026-12-16 https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git D:\checkin
```

**指定分支**：`stable-v2026-12-16` 是已实测三平台领取+打卡通过的稳定版本。

```powershell
git clone -b stable-v2026-12-16 https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git D:\checkin
# 已克隆后切换：
git fetch origin && git checkout stable-v2026-12-16
```

> **克隆前先清死代理**（见第 3 节）：`git config --global --unset http.proxy` /
> `https.proxy`，否则 clone 会连 `127.0.0.1:7890` 超时。

### 7.1.1 模板里"用户自己配置什么"（重要）

仓库是**空模板**：不含令牌、不含你的账号、不含登录态。每个人只需在自己机器上：

| 项 | 是否进仓库 | 由谁产生 |
|---|---|---|
| 应用安装路径（`sites.json` 的 `app`） | 模板里为 `""`，**不提交**你的路径 | `setup.ps1` 自动探测本机路径后填入 |
| 登录态（WorkBuddy/豆包/teleai） | ❌ 不进仓库（`.runtime/` 已 gitignore） | 你在自己机器上手动登录一次 |
| 每日状态 `state.json` | ❌ 不进仓库（`.runtime/` 已 gitignore） | 每天打卡后自动生成 |
| 三平台 CDP 端口 / 领取线路 | ✅ 模板内置（通用配置） | 无需你改 |

所以**用户端流程**：装好并登录 WorkBuddy/豆包 → 克隆本模板 → 跑 `setup.ps1`
（自动探测本机路径 + 分配端口 + 注册计划任务）→ 每天自动打卡。**无需任何令牌**。

### 7.2 一键安装

```powershell
cd D:\checkin
powershell -ExecutionPolicy Bypass -File setup.ps1
```

`setup.ps1` 自动做 6 件事：建 venv → 装依赖 → `--setup --auto`（探测路径/分配端口）→
配自启动（带端口）→ 注册两个计划任务 → 跑 pytest 验证。**幂等可重跑。**

应用不在默认位置时：

```powershell
.\setup.ps1 -WorkBuddyExe "D:\apps\WorkBuddy.exe" -DoubaoExe "E:\db\DoubaoWork.exe"
.\setup.ps1 -SkipPorts -SkipTasks        # 只建环境，不动系统
```

**交互式补路径**（探测不到时问你要安装目录）：

```powershell
$env:PYTHONIOENCODING="utf-8"
.venv\Scripts\python.exe src\checkin.py --setup      # 向导
.venv\Scripts\python.exe src\checkin.py --setup --auto  # 无人值守
```

---

## 8. 新设备复刻验证清单

```powershell
cd D:\checkin
$env:PYTHONIOENCODING="utf-8"

# 1) 测试全绿
.venv\Scripts\python.exe -m pytest

# 2) 列出站点（应用探测/端口就绪/今日状态）
.venv\Scripts\python.exe src\checkin.py --list

# 3) 三端口都开
Invoke-WebRequest "http://127.0.0.1:9222/json/version" -UseBasicParsing | Out-Null
Invoke-WebRequest "http://127.0.0.1:9223/json/version" -UseBasicParsing | Out-Null
Invoke-WebRequest "http://127.0.0.1:9224/json/version" -UseBasicParsing | Out-Null

# 4) 每平台手动跑一次（首次需手动登录一次）
.venv\Scripts\python.exe src\checkin.py --site teleai --force
.venv\Scripts\python.exe src\checkin.py --site workbuddy --force
.venv\Scripts\python.exe src\checkin.py --site doubao --force

# 5) 复检：三平台"复检通过"即达标
.venv\Scripts\python.exe src\checkin.py --recheck

# 6) 看状态：三个平台 date=今天
Get-Content .runtime\state.json -Encoding UTF8
```

---

## 9. 故障排查表

| 症状 | 原因 | 解法 |
|---|---|---|
| `UnicodeEncodeError` | 控制台 GBK | 运行前 `$env:PYTHONIOENCODING="utf-8"` |
| `ECONNREFUSED 127.0.0.1:7890` | 死代理环境变量 | 清 `HTTP_PROXY`/`HTTPS_PROXY` + 重启应用 |
| `git` 连 `127.0.0.1:7890` 超时 | git 写死代理 | `git config --global --unset http.proxy`（含 https.proxy） |
| 报「已领」但没领 | 冷启动侧栏晚渲染误判 | 已修：`ready` 等不到就不信 `absent`；仍复发先 `--site workbuddy --force` |
| 端口未就绪 | 应用在跑但没带端口 | `_ensure_cdp` 会自动带端口重启；手动则重启应用 |
| 找不到应用 | 路径探测失败 | `--setup` 交互式输入安装路径 |
| 领取失败但 state 没更新 | 失败不写 state（设计如此） | 次日自动重试，或 `--recheck` 立即补 |
| 端口被占用 | 无关进程占了首选端口 | 自动顺延找空闲端口 |

---

## 10. 文档索引

| 文件 | 用途 |
|---|---|
| `README.md` | 使用/架构/字段速查 |
| **`USAGE.md`** | **本文：环境变量 + 配置清单 + 平台适配 + 复刻验证** |
| `REPLICATE.md` | 跨机器复刻手册（五大块 + 卡点与解法） |
| `PLATFORMS.md` | 各平台按钮线路（事实来源，新增平台先改这里） |
| `PROMPT.md` | 标准触发提示词（分享给他人用） |
| `setup.ps1` | 一键复刻脚本 |
