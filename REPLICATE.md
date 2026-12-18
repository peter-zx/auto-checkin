# 跨机器复刻手册（universal-checkin）

> **写给认知有限/新手**：本文不假设你懂任何术语，每个词都用大白话解释，每步都说明
> "为什么"。**照做即可在另一台电脑上复刻**这套"每天自动领积分 + 打卡"工具。
> 换机器时，只需把 `<PROJECT>` 换成你的项目根目录。

---

## 0. 先搞懂：这套工具在做什么（大白话）

**三个应用，每天自动帮你点一下"领取"按钮拿积分，再发条"每天打卡"消息。**

| 平台 | 干什么 | 每天给什么 |
|---|---|---|
| 天翼智汇（teleai） | 点「积分福利社」→「立即领取」 | 积分 |
| WorkBuddy（workbuddy） | 点侧栏「立即领取」 | 100 积分 |
| 豆包工作（doubao） | 点「立即签到」 | 200 额度 |

- 全部**自动**：每天 **23:00** Windows 计划任务跑一次，跑完自动退出，无后台服务。
- 你**只需要**：① 装好三个应用 ② 照本文配置一遍 ③ 首次手动登录一次。
- 之后每天自动，**不用管**。

---

## 0.5 术语速查（新手必读，先看这个）

| 术语 | 大白话解释 |
|---|---|
| **CDP** | Chrome DevTools Protocol，让工具"开着门进去操作"程序的技术。给程序加 `--remote-debugging-port=9223` 就开了这扇门，工具从 `http://127.0.0.1:9223` 进去点按钮 |
| **Playwright** | 一个能自动操作浏览器的工具库。我们用它的"CDP 接管"方式：不模拟真实鼠标键盘，直接向程序发指令，所以**不需要窗口在前台**、可后台跑 |
| **venv** | Python 虚拟环境。本项目依赖只装进 `.venv`，不污染系统 Python |
| **Shadow DOM** | 网页里一种"隐藏的盒子"，里面的按钮**普通方法找不到**，要用特殊 CSS 选择器才能摸到。WorkBuddy 侧栏卡片就在里面 |
| **Electron** | 用网页技术做的桌面程序。WorkBuddy、豆包工作都是 Electron，所以能用 CDP 接管 |
| **轮播卡片** | 侧栏里会**自动切换**的多张卡片。WorkBuddy 侧栏就是 2 张卡来回切 |
| **计划任务** | Windows 自带"到点自动运行程序"的功能。我们注册了 `universal-checkin` 每天 23:00 跑 |
| **端口** | 数字编号的"门"。程序靠它通信；`9222/9223/9224` 是给三个应用开的门 |
| **state.json** | 记录"今天哪个平台已经领过"的小文件，避免重复领；失败**不会**写进去，第二天会重试 |
| **Interactive** | 计划任务的一种运行方式：**必须已登录桌面**才跑（不是开机就后台跑） |

---

# 第一块：清晰路径

## 0.7 第一步：拿到代码（从仓库克隆）

**仓库地址**：`https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git`。

**本仓库是公开模板**：里面**没有**任何令牌/账号/密码/登录态，克隆即得"空模板"。
公开状态下**匿名克隆，无需凭据**（和 GitHub 开源项目一样）。令牌只在仓库保持
**私有/组织可见**时才需要，用于 clone 的密码位；**永远不要**把令牌提交进仓库。

```powershell
# 0.7.1 先清死代理（否则 clone 连 127.0.0.1:7890 超时）
git config --global --unset http.proxy
git config --global --unset https.proxy

# 0.7.2 克隆稳定版本分支（公开模板匿名即可；若仓库私有则在密码处粘 pt- 令牌）
git clone -b stable-v2026-12-16 https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git D:\checkin
cd D:\checkin
```

> `stable-v2026-12-16` 是**已实测三平台领取+打卡通过的稳定版本**。克隆后直接跑
> `setup.ps1`（见第 3 节）即可，无需再改代码。
>
> **模板不含你的东西**：应用路径由 `setup.ps1` 在本机自动探测（`sites.json` 的 `app`
> 模板里为空）；登录态/每日状态在 `.runtime/`（gitignore，不进仓库）；你需要做的是
> **装好并登录 WorkBuddy/豆包** → 克隆 → 跑 `setup.ps1` → 每天自动打卡。

---

## 1.1 项目在哪、有哪些文件

**项目根目录**：`<PROJECT>`（当前机器是 `D:\aitoolwork\demo\projects\universal-checkin`，换机器改成你的）。

```
<PROJECT>\
├─ src\checkin.py          ← 核心逻辑（唯一代码，不要改）
├─ sites.json              ← 三平台配置（路径/端口自动探测，见第 1.2 节）
├─ setup.ps1               ← ⭐ 一键复刻脚本（见下）
├─ PLATFORMS.md            ← 各平台按钮线路手册（事实来源）
├─ README.md               ← 使用/架构说明
├─ USAGE.md                ← 使用说明：环境变量清单 + 配置清单 + 平台适配 + 复刻验证
├─ REPLICATE.md            ← 本文（复刻依据）
├─ requirements.txt        ← 运行依赖：playwright==1.56.0、pywinauto==0.6.9
├─ requirements-dev.txt    ← 测试依赖：pytest==8.3.5
├─ pytest.ini              ← 测试配置
├─ tests\test_checkin.py   ← 47 个回归测试
├─ .runtime\               ← 运行态（不要提交/不用备份）
│  ├─ state.json           ← 每日状态（成功才写）
│  └─ browser\             ← 天翼智汇 Chrome 登录态（首次手动登录生成）
└─ .venv\                  ← 虚拟环境（不要提交）
```

## 1.2 三个应用装在哪、用什么端口

| 平台 | 应用 | 默认候选安装位置（`sites.json` 的 `detect`，自动探测） | CDP 端口 |
|---|---|---|---|
| teleai | 网页（Chrome 访问） | 无，用系统 Chrome（`browser: true`） | `9222` |
| workbuddy | WorkBuddy.exe（Electron） | `%LOCALAPPDATA%\Programs\WorkBuddy\WorkBuddy.exe`、`C:\Program Files\WorkBuddy\WorkBuddy.exe` | `9223` |
| doubao | DoubaoWork.exe（Electron 启动器） | `D:\aitoolwork\DoubaoWork\DoubaoWork.exe`、`%LOCALAPPDATA%\Programs\DoubaoWork\DoubaoWork.exe` | `9224` |

> **不用改路径**：`checkin.py` 启动时会按 `detect` 候选列表**自动探测**（支持环境变量、
> `*` 版本目录通配），找到就用；找不到再运行 `--setup` 手动给一次即可。
> **端口自动匹配**：配置端口被无关进程占用时，自动顺延找空闲端口。
> 端口就是"门牌号"：`checkin.py` 从 9223 门进去操作 WorkBuddy，从 9224 门进豆包，从 9222 门进天翼智汇。

---

# 第二块：使用的工具

| 工具 | 干什么 | 为什么用它（核心） |
|---|---|---|
| **Playwright**（`chromium.connect_over_cdp`） | 连上已打开的应用，按配置点按钮、发消息 | **不模拟键鼠、不依赖桌面焦点**，所以计划任务能后台跑；也不用眼睛盯着窗口 |
| **CDP 端口** | 给每个应用开一扇"操作门" | 有了门，工具才能进去点；没开门的程序连不上 |
| **pywinauto**（win32 后端） | 按窗口标题找窗口 | 仅作 `type="windows"` 兜底；**不用 UIA**（UIA 全桌面枚举会卡死） |
| **pytest** | 42 个回归测试 | 改配置后跑一遍，确保没改坏；防止"点了却假成功"复发 |

**为什么不用"模拟真实鼠标点击"（pywinauto/UIA）？**
试过，UIA 全桌面枚举会**挂起**，`click_input()` 在非交互会话报 *no active desktop*。
所以**统一改用 CDP 接管**——直接向程序内部发指令，稳、快、可后台。

---

# 第三块：项目环境配置

## 3.1 装 Python 环境 + 项目依赖

**⭐ 最快：一键复刻脚本 `setup.ps1`**（自动建 venv、装依赖、改 sites.json 路径、
配端口、注册两个计划任务、跑 pytest 验证）：

```powershell
cd <PROJECT>
powershell -ExecutionPolicy Bypass -File setup.ps1
# 应用不在默认位置时指定（否则自动探测）：
powershell -ExecutionPolicy Bypass -File setup.ps1 -WorkBuddyExe "D:\apps\WorkBuddy.exe" -DoubaoExe "E:\db\DoubaoWork.exe"
# 只建环境不改系统（跳过端口/任务）：
powershell -ExecutionPolicy Bypass -File setup.ps1 -SkipPorts -SkipTasks
```

> setup.ps1 **幂等**：可重复运行，会跳过已完成的步骤。它是复刻的**推荐入口**。
> 内部会跑 `checkin.py --setup --auto` **自动探测应用路径 + 分配空闲端口**，全程不硬编码。

### 通用化命令（自动探测 / 人机协作 / 平台选择）

```powershell
.venv\Scripts\python.exe src\checkin.py --list          # 列出：应用/端口/今日状态
.venv\Scripts\python.exe src\checkin.py --setup         # 向导：探测路径，缺失则问你安装目录
.venv\Scripts\python.exe src\checkin.py --setup --auto  # 无人值守：只自动探测不提问
.venv\Scripts\python.exe src\checkin.py --site workbuddy,doubao  # 多选平台
```

### 手动步骤（setup.ps1 等价，供排查用）

```powershell
cd <PROJECT>
# 1) 建虚拟环境（用 Python 3.13）
py -3.13 -m venv .venv

# 2) 装运行依赖（--index-url 用官方源，内网源不通时加这个）
.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements.txt

# 3) 装测试依赖
.venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements-dev.txt

# 4) 若 Playwright 报浏览器缺失（一般 CDP 接管用不到，天翼智汇独立 Chrome 才需要）
.venv\Scripts\python.exe -m playwright install chromium
```

> **为什么用 venv？** 依赖只装进项目自己的 `.venv`，不碰系统的 Python，避免互相干扰。

> **控制台 GBK 坑**：Windows 默认 GBK 编码，Python 打印中文会报 `UnicodeEncodeError`。
> **所有运行命令统一先加**：
> ```powershell
> $env:PYTHONIOENCODING="utf-8"
> ```

## 3.2 配置文件 sites.json（自动探测，无需手改）

**换机器不用改路径**：`app` 为空时按 `detect` 候选列表自动探测，或用 `--setup` 一次搞定。
当前完整配置：

```json
[
  {
    "id": "teleai", "name": "天翼智汇每日积分", "type": "cdp",
    "url": "https://agent.teleai.com.cn/teleagent",
    "steps": ["积分福利社", "立即领取"], "done": ["今日已领"],
    "port": 9222, "browser": true, "app": ""
  },
  {
    "id": "workbuddy", "name": "WorkBuddy 加油站", "type": "cdp",
    "port": 9223,
    "detect": ["%LOCALAPPDATA%\\Programs\\WorkBuddy\\WorkBuddy.exe", "C:\\Program Files\\WorkBuddy\\WorkBuddy.exe"],
    "app": "C:\\Users\\Administrator\\AppData\\Local\\Programs\\WorkBuddy\\WorkBuddy.exe",
    "dismiss": ["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"],
    "steps": ["立即领取"],
    "absent": ["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"],
    "chat": { "input": ["[contenteditable=\"true\"]", "textarea"], "text": "每天打卡", "submit": "Enter" }
  },
  {
    "id": "doubao", "name": "豆包工作每日签到", "type": "cdp",
    "url": "chrome://doubaowork-chat/chat",
    "port": 9224,
    "detect": ["D:\\aitoolwork\\DoubaoWork\\DoubaoWork.exe", "%LOCALAPPDATA%\\Programs\\DoubaoWork\\DoubaoWork.exe"],
    "app": "D:\\aitoolwork\\DoubaoWork\\DoubaoWork.exe",
    "launch_args": ["--launch_from=auto_run"],
    "steps": ["立即签到"], "absent": ["立即签到"], "click_method": "dispatch",
    "chat": { "input": ["[contenteditable=\"true\"]", "textarea"], "text": "每天打卡", "submit": "Enter" }
  }
]
```

**字段白话解释**：

| 字段 | 意思 |
|---|---|
| `port` | 首选 CDP 端口；被无关进程占用时**自动顺延**找空闲端口 |
| `detect` | 自动探测候选路径列表（支持 `%ENV%` 环境变量、`*` 版本目录通配） |
| `browser` | `true` = 网页站点，用本机 Chrome + 持久化登录配置（天翼智汇） |
| `app` | 本机已解析的可执行路径；`--setup` 自动写入，为空时用 `detect` 探测 |
| `steps` | 依次点这些文字；**最后一个是领取按钮**（前面菜单可跳过，领取必点） |
| `done` | 出现这些文字之一 = 已领；点击后**必须** 10 秒内看到，否则报错且**不记成功** |
| `absent` | 反向：这些文字**全消失** = 已领（比如领取按钮消失了） |
| `dismiss` | 点按钮前先尽力点掉遮挡物（弹窗/引导，或用来**强制切轮播卡**），失败忽略 |
| `launch_args` | 启动程序时额外带的参数（豆包必须留 `--launch_from=auto_run`） |
| `click_method` | 点法：`"click"`（普通）或 `"dispatch"`（带动画的页面用，如豆包） |
| `ready` | **可选**，页面"加载完成"信号列表（任一出现即就绪）。配了则先等它再判已领，防冷启动/更新后晚渲染误判（WorkBuddy 配了侧栏圆点，豆包配了聊天输入框） |
| `chat` | 领取后发条消息（`input`=输入框选择器，`text`=内容，`submit`=怎么发送） |

**定位写法**（`steps/done/absent/dismiss` 通用）：
- `"文字"` —— 精确按文字找
- `"~CSS 选择器"` —— 按 CSS 找；**能穿透 Shadow DOM**（WorkBuddy 侧栏靠这个）
- `"文字|last"` / `"文字|N"` —— 同名元素取末位/第 N 位

## 3.3 给应用开"操作门"（关键，最易漏）

应用**必须以带 `--remote-debugging-port` 的方式启动**，否则 CDP 连不上。**两处都要配**：

**① 开机自启动项（HKCU Run）** —— 登录后自动带端口启动：

```powershell
# WorkBuddy（端口 9223）
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "WorkBuddy" `
  -Value '"C:\Users\<用户名>\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe" --remote-debugging-port=9223'

# 豆包（端口 9224，必须保留 --launch_from=auto_run）
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "DoubaoWork" `
  -Value '"D:\aitoolwork\DoubaoWork\DoubaoWork.exe" --launch_from=auto_run --remote-debugging-port=9224'
```

**② 快捷方式（.lnk）** —— 桌面/开始菜单的快捷方式**目标**后也要加同样参数：

```powershell
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$env:USERPROFILE\Desktop\WorkBuddy.lnk")
$lnk.TargetPath = "C:\Users\<用户名>\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe"
$lnk.Arguments = "--remote-debugging-port=9223"
$lnk.Save()
```

**③ 验证门开了**：

```powershell
Invoke-WebRequest "http://127.0.0.1:9223/json/version" -UseBasicParsing   # 返回 JSON 即 OK
```

> **单实例陷阱**：WorkBuddy 是单实例程序，**运行中补不了端口**，只能退出重开。
> 漏配表现为连不上 / 报"请重启后重试"。

## 3.4 注册计划任务（每天 23:00 + 复检 23:40）

```powershell
$proj = "<PROJECT>"
$py   = "$proj\.venv\Scripts\python.exe"
$action   = New-ScheduledTaskAction -Execute $py -Argument "src\checkin.py" -WorkingDirectory $proj
$trigger  = New-ScheduledTaskTrigger -Daily -At 23:00
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERNAME" -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "universal-checkin" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force

# 复检任务：主任务后 40 分钟跑，确保所有站点已领+已发消息，未满足则补跑
$action2  = New-ScheduledTaskAction -Execute $py -Argument "src\checkin.py --recheck" -WorkingDirectory $proj
$trigger2 = New-ScheduledTaskTrigger -Daily -At 23:40
Register-ScheduledTask -TaskName "universal-checkin-recheck" -Action $action2 -Trigger $trigger2 -Principal $principal -Settings $settings -Force
```

| 项 | 值 | 为什么 |
|---|---|---|
| 触发器 | 每天 23:00（主）/ 23:40（复检） | 晚上领；复检兜底主任务偶发失败 |
| LogonType | **Interactive** | **必须已登录桌面**才跑；没登录会跳过 |
| StartWhenAvailable | True | 错过时间（如当时没登录）就尽快补跑 |
| ExecutionTimeLimit | 30 分钟 | 防卡死；超时强制结束 |

**复检机制（`--recheck`）**：完整签到 = 领取 + 发消息（30 天连签需每天发）。
`state.json` 只在「领取 + 发消息都成功」时才写，所以 `date==今天` 即代表两者都完成；
未满足的站点自动**补跑**（`run_cdp` 已领时也**照常发消息**，不会漏）。

---

# 第四块：遇到的卡点（16 个）

| # | 卡点 | 症状 |
|---|---|---|
| 1 | **UIA 全桌面枚举挂起** | 用 pywinauto/UIA 找控件，程序卡死不返回；非交互会话报 `no active desktop` |
| 2 | **WorkBuddy 侧栏在 Shadow DOM** | 用 `get_by_text`/普通选择器**找不到**侧栏的「立即领取」 |
| 3 | **WorkBuddy 侧栏是轮播卡**（v5.11.3 有 2 卡，**v5.12.2 起 3 卡**） | 有时看到「立即前往」「去邀约」（其他卡），「立即领取」**消失**了；等半天不切回来 |
| 4 | **WorkBuddy 误判"已领"** | 明明没领，却报"今日已领"——用 `done:["立即前往"]` 判定的锅 |
| 5 | **豆包持续动画** | 普通/force `click` 要么**超时**、要么**点到错位置**，签到不触发 |
| 6 | **死代理环境变量** | 领取报 `connect ECONNREFUSED 127.0.0.1:7890`，卡片不消失、领取失败 |
| 7 | **菜单步跳过了最后一步** | 返回"已点击"但**实际一次都没点**（静默假成功） |
| 8 | **豆包多页面选错页** | 接管到启动器页/后台页，签到按钮不在那 |
| 9 | **点击后不验证就记成功** | 点了但没生效，却被记为成功 |
| 10 | **控制台 GBK** | Python 打印中文报 `UnicodeEncodeError` |
| 11 | **动画页点击"假成功但错位"** | 聊天输入框点击后光标不在框里，消息发不出去 |
| 12 | **当天重复运行/失败重试** | 一天跑多次重复领；或失败后第二天不重试 |
| 13 | **应用更新期误判已领** | 应用升级/冷启动时侧栏晚渲染，`absent` 前置判定 1.5 秒没看到按钮就误判"已领"（实际没领） |
| 14 | **升级自重启丢端口**（12-04，5.12.2→5.12.3） | WorkBuddy 自动升级后**自己重启但不带调试端口**（`--wb-from-upgrade`），9223 没开、当天没领 |
| 15 | **冷启动侧栏晚渲染再误判**（12-04 实测） | 带端口重启后 8 秒内**侧栏圆点还没渲染出来**，`absent` 前置判定仍误判"已领" |
| 16 | **升级到 5.13.0 仍误判**（12-11 实测） | WorkBuddy 又升到 5.13.0，`ready` 等 25 秒超时后 **`absent` 照样误判"已领"**，实际没领（轮播停在「成长计划/立即前往」卡，圆点 `Buddy加油站` 其实还在） |

---

# 第五块：解决卡点的核心方法方式（对应上表）

| # | 核心解法 | 为什么/怎么做 |
|---|---|---|
| 1 | **改用 Playwright CDP 接管** | 不模拟键鼠、不依赖桌面焦点，直接向程序内部发指令；`playwright.chromium.connect_over_cdp("http://127.0.0.1:9223")` |
| 2 | **CSS 选择器穿透 Shadow DOM** | `page.locator` 自动穿透 open shadowRoot。用宿主 `div.wb-slot--avatar-top-combo` 定位：`"~.wb-slot--avatar-top-combo .dot[...]"` |
| 3 | **`dismiss` 点圆点强制切卡0** | 侧栏是 2 卡轮播、周期>150s，**不能等**。`dismiss` 先点 `dot[aria-label="Buddy加油站"]` 强制切到可领卡 |
| 4 | **改 `absent` 判卡0圆点消失** | 「立即前往」是**卡1促销态**，不是已领。领取后卡0**整个被移除**，用卡0圆点消失判已领最可靠；**禁用文字全局匹配**（主区对话残留「立即领取」文本） |
| 5 | **`click_method: "dispatch"`** | 豆包带持续动画，普通 click 永不"稳定"而超时/错位，**只有 `dispatch_event("click")` 能触发签到**（实测） |
| 6 | **清过期代理变量 + 重启应用** | `HTTP_PROXY`/`HTTPS_PROXY` 指向没在跑的代理（Clash 停了但变量残留）→ ECONNREFUSED。清掉 User 级 + 当前会话变量，重启应用再领 |
| 7 | **菜单步 `continue`、领取步必点** | 修复：菜单可跳过但**最后一步必须点击**；回归测试 `test_open_and_click_still_clicks_final_button` 兜底 |
| 8 | **`url` 写主界面并子串匹配** | 豆包 3 个 page，`url: "chrome://doubaowork-chat/chat"`，`run_cdp` 按子串挑出主界面**复用**、不 `goto` 刷新 |
| 9 | **`done`/`absent` 必须 10 秒内通过** | 配置了判定就必须通过，否则 `RuntimeError` 且**不写 state.json**（防假成功） |
| 10 | **`$env:PYTHONIOENCODING="utf-8"`** | 每条运行命令前先设 UTF-8，避免 GBK 报错 |
| 11 | **`_chat` 点击后总是 `focus()`** | 动画页 click 可能"成功但错位"，`focus()` 确保光标落输入框 |
| 12 | **`state.json` 去重 + 失败不写** | 当日已成功跳过（`--force` 绕过）；失败不写 state，第二天自动重试 |
| 13 | **absent 前置判定等待加长到 8 秒** | 应用更新/冷启动时侧栏晚渲染，1.5s 会误判"已领"；`_present(page, t, 8000)` 让页面有时间渲染（回归测试兜底） |
| 14 | **`_ensure_cdp` 自动带端口重启** | 应用已运行但未带端口（升级自重启）→ `_kill_app_processes` 结束进程、带端口重启。单实例无法补端口，只能重启；已自动兜底（回归测试 `test_ensure_cdp_restarts_when_running_without_port`） |
| 15 | **`ready` 等"加载完成"再判定** | 配 `ready`（任一元素出现=页面就绪），`run_cdp` 先等它再判已领，防冷启动晚渲染误判（回归测试 `test_ready_wait_prevents_false_claim_on_slow_render`） |
| 16 | **`ready` 等不到就"不信任 `absent`"** | `ready` 超时（45s）= 页面没加载完，此时**不能**认定"已领"，视为未领去点击；点不到才报错重试。绝不静默漏领（回归测试 `test_ready_timeout_does_not_false_claim`） |

**几个卡点展开细讲（新手最容易懵）：**

**卡点 6（死代理）** —— 这是 2026-12-01 实测踩到的：
- 症状：WorkBuddy 点「立即领取」后 toast 显示 `connect ECONNREFUSED 127.0.0.1:7890`，卡片不消失。
- 原因：环境变量 `HTTP_PROXY`/`HTTPS_PROXY` 指向 `127.0.0.1:7890`（以前用 Clash 代理设的），但代理**已停**，7890 端口没服务 → 领取请求连不上。
- 修复（**三选一，推荐①**）：
  ```powershell
  # ① 清掉过期变量（推荐；系统代理 ProxyEnable=0 时这些变量纯属残留）
  [Environment]::SetEnvironmentVariable('HTTP_PROXY',$null,'User')
  [Environment]::SetEnvironmentVariable('HTTPS_PROXY',$null,'User')
  $env:HTTP_PROXY=$null; $env:HTTPS_PROXY=$null
  # ② 然后重启 WorkBuddy（运行中的进程仍带着旧变量）
  Get-Process WorkBuddy | Stop-Process -Force
  Start-Sleep 4
  Start-Process "C:\Users\<用户名>\AppData\Local\Programs\WorkBuddy\WorkBuddy.exe" --remote-debugging-port=9223
  ```

**卡点 4（WorkBuddy 误判已领）** —— 这是最坑的：
- 侧栏卡片**会轮播**：卡0=`Buddy加油站/立即领取`（可领），卡1=`做任务赢积分好礼/立即前往`（**促销，不是已领**）。
- 之前用 `done:["立即前往"]` 判已领，轮播切到卡1就被误判成"已领"，实际一分没领。
- 正确：领取后卡0**整个被移除**，所以用 `absent: ["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"]`（卡0圆点消失 = 已领）。

**卡点 3+（应用更新期误判已领，2026-12-02 踩到，5.11.3→5.12.2）**：
- 症状：`state.json` 记了"已领"，但侧栏卡**明明还在**（可领），实际没领。
- 原因：应用**升级/冷启动时侧栏晚渲染**，`absent` 前置判定只等 **1.5 秒**没看到领取按钮
  就误判"已领"（`_present` 超时太短）。
- 修复：`checkin.py` 把 absent 前置判定等待**加长到 8 秒**（`_present(page, t, 8000)`），
  让页面有时间渲染；回归测试 `test_absent_precheck_waits_long_for_slow_render` 兜底。
- 另外：**应用更新后版本/卡数可能变**（5.12.2 起侧栏变 3 卡：多了「活动通知」），
  `Buddy加油站` 卡的定位不变，配置无需改；但更新后建议手动跑一次 `--force` 确认线路仍可用。

---

# 验证清单（复刻完成后照做）

```powershell
cd <PROJECT>
$env:PYTHONIOENCODING="utf-8"

# 1) 测试全绿
.venv\Scripts\python.exe -m pytest

# 2) 列出站点（应用探测/端口就绪/今日状态）
.venv\Scripts\python.exe src\checkin.py --list

# 3) 三个门都开
Invoke-WebRequest "http://127.0.0.1:9222/json/version" -UseBasicParsing | Out-Null; "9222 OK"
Invoke-WebRequest "http://127.0.0.1:9223/json/version" -UseBasicParsing | Out-Null; "9223 OK"
Invoke-WebRequest "http://127.0.0.1:9224/json/version" -UseBasicParsing | Out-Null; "9224 OK"

# 4) 每平台手动跑一次（首次需先手动登录一次）
.venv\Scripts\python.exe src\checkin.py --site teleai --force
.venv\Scripts\python.exe src\checkin.py --site workbuddy --force
.venv\Scripts\python.exe src\checkin.py --site doubao --force

# 5) 复检：应全部"复检通过"（已领；配 chat 的还"已发消息"）
.venv\Scripts\python.exe src\checkin.py --recheck

# 6) 看状态：三个平台 date=今天；失败的不在这里
Get-Content .runtime\state.json -Encoding UTF8
```

---

# 日常维护

- **按钮/文案变了**：只改 `sites.json` + 在 `PLATFORMS.md` 更新实测线路，**不改代码**。
- **应用升级后（重要）**：WorkBuddy 会自动升级并**自重启丢调试端口**（12-04 实测 5.12.2→5.12.3）。
  `_ensure_cdp` 已**自动带端口重启**兜底；若升级后卡数/文案/结构变了，跑
  `checkin.py --site workbuddy --force` 确认，必要时按 `PLATFORMS.md` 更新 `sites.json`。
  **升级后建议当天手动 `--recheck` 一次确认三平台都过。**
- **每天确认**：`checkin.py --list`（看端口就绪/今日状态）+ `--recheck`（三平台"复检通过"即达标）。
- **新增平台**：照 `PLATFORMS.md` 的"新增平台标准流程"8 步（申请端口→写自启动→实测线路→写配置→pytest+实跑）。
- **点击 ≠ 积分到账**：判定只是 UI 元素变化，请在平台确认积分真的到账。
- **风控**：WorkBuddy 提示过频繁自动领取有风控，每天一次即可。
- **登录态**：天翼智汇首次手动登录（存 `.runtime/browser`）；WorkBuddy/豆包走各自应用登录态。
- **备份**：`sites.json`、`src/checkin.py`、`tests/`、`PLATFORMS.md` 是核心；`.runtime/` 是运行态不用备份。
