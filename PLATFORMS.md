# 各平台签到线路（点击路径手册）

> 本文件是**唯一事实来源**。新增或修改平台时：先按下表实测按钮线路 → 改 `sites.json` →
> 跑 `pytest` → 跑一次 `checkin.py --force` 验证。**不要重写 `checkin.py` 的逻辑。**

通用前提：全部平台走 CDP 接管（`playwright.chromium.connect_over_cdp`），不模拟键鼠、
不依赖桌面焦点，因此可以无窗口后台运行。

---

## 1. 天翼智汇每日积分（teleai）

| 项 | 值 |
|---|---|
| CDP | `http://127.0.0.1:9222` |
| 应用 | 独立 Chrome（`--user-data-dir=.runtime/browser`，登录态持久化） |
| 页面 | `https://agent.teleai.com.cn/teleagent` |

**页面结构**：主区顶部有「积分福利社」入口（SPAN @52,527），点击后弹出浮窗。

**点击线路**：`积分福利社` → `立即领取`

**判定**：`done: ["今日已领"]` —— 浮窗标题变为「积分福利社 今日已领」即成功。
领前显示「可领 X 积分」，领后按钮消失、标题加「今日已领」。

**冷启动信号**：`ready: ["积分福利社"]` —— 页面加载完成标志。曾在今早 09:00 计划任务
**冷启动**时失败（ExitCode=1，teleai 漏领），原因是没配 `ready`，页面没渲染完就判失败。
补上后与 workbuddy/doubao 一致：**`ready` 等不到就不信 `absent`，也不会误判"已领"**。

**接口**：无独立签到接口，领取结果直接体现在浮窗文案。

**已知陷阱**：
- 浮窗**关闭状态会残留**在 profile 里。若按钮在点击前已可见，旧实现曾用 `break`
  跳出整个循环 → 一次都没点却返回"已点击"。已修复：菜单步可跳过，
  **最后一步必须点击**（回归测试 `test_open_and_click_still_clicks_final_button`）。
- 配置了 `done` 后，点击必须在 10 秒内看到「今日已领」，否则报错且**不写成功状态**。

---

## 2. WorkBuddy 加油站（workbuddy）

| 项 | 值 |
|---|---|
| CDP | `http://127.0.0.1:9223` |
| 应用 | `%LOCALAPPDATA%\Programs\WorkBuddy\WorkBuddy.exe` |
| 启动参数 | `--remote-debugging-port=9223` |
| 页面 | 桌面应用唯一页（`file:///.../app.asar/renderer/...`），无 url 时接管 `pages[0]` |

**页面结构**：左侧边栏的卡片在 **Shadow DOM** 里（light DOM 宿主
`div.wb-slot--avatar-top-combo`）。它是**多卡轮播**，内容**动态切换**（不是多卡并存），
圆点 `.dot` 指示当前卡。卡数随版本变化：

| 卡 | 文案 | 按钮 | 圆点 aria-label |
|---|---|---|---|
| 0 | `Buddy加油站 / 每日可领 100 积分` | `立即领取`（`#go`，type=checkin） | `Buddy加油站` |
| 1 | `做任务赢积分好礼 / 连签抽取 Buddy 周边` | `立即前往` | `成长计划` |
| 2（5.12.2 起） | `邀好友赚积分，最高得3万！` | `去邀约` | `活动通知` |

> ⚠️ **版本更新会变卡数**：v5.11.3 是 2 卡，**v5.12.2 起变 3 卡**（多了「活动通知」）。
> **v5.12.3（12-04 实测）圆点容器有 4 个圆点**：`['Buddy加油站','活动通知','活动通知','成长计划']`
> （`活动通知` 出现两次，说明可能有第 4 卡或重复卡）。但「Buddy加油站」卡的文案、按钮、
> `dot[aria-label="Buddy加油站"]` 定位**不变**，配置无需改；`ready` 用**任一 `.dot`** 作加载
> 完成信号，对卡数变化天然鲁棒。

> ⚠️ **历史误判根因**：之前用 `done:["立即前往"]` 判"已领"是**错的**——「立即前往」是
> **卡1促销态**，不是已领态。轮播切到卡1就被误判成已领，实际一分没领。
> 卡0「Buddy加油站/立即领取」才是真正的领取入口。

**点击线路**：
1. `dismiss`: `~.wb-slot--avatar-top-combo .dot[aria-label="Buddy加油站"]` —— 点圆点
   强制切到**卡0**（解决轮播停在卡1促销态时「立即领取」不可见的问题）。
2. `steps`: `["立即领取"]` —— 点「立即领取」领取积分。

**判定**：`absent: ["~.wb-slot--avatar-top-combo .dot[aria-label=\"Buddy加油站\"]"]` ——
领取成功后**卡0整个被移除**（只剩「成长计划」卡、圆点容器 `#ds` 变 `display:none`），
所以用卡0的圆点消失做反向判定最可靠。
**不要**用文字全局匹配（如 `absent:["立即领取"]`）：主区历史对话正文里残留多处
「立即领取」文本（STRONG/LI）会误判；也不要再用 `done:["立即前往"]`（促销态误判）。
CSS 选择器 `~...` 能**穿透 open Shadow DOM**（`page.locator` 会自动穿透 shadowRoot）。

**积分领取真相**：积分只来自**点侧栏卡0「立即领取」按钮**（会向服务端发积分请求，
实测 toast 提示「领取成功」，随后卡0消失）。发消息给 AI 对话**不会领积分**。
因此 `chat` 里的「每天打卡」仅用于**激活有效对话**（保持对话活跃），与领积分无关。

**打卡隔离（2026-12-14）**：`chat.new_conversation: "新建任务"` —— 发「每天打卡」前
**先点侧栏「新建任务」开一个全新对话**，让打卡消息落在**独立对话**里，**不干扰其他项目**
（发票识别、Clash订阅等对话不会被混入）。实测：点「新建任务」→ 输入框出现
「今天帮你做些什么？」→ 发「每天打卡」→ AI 在新对话里收到并回应。

**风控提示**：WorkBuddy 对话里提示过"频繁自动领取可能违反客户端使用规则，有风控"。
每天点一次即可，不要重复/高频触发。

**已知陷阱**：
- 自启动项（HKCU Run）与两个 `WorkBuddy.lnk` 快捷方式**必须**带 `--remote-debugging-port=9223`。
  WorkBuddy 是单实例程序：已运行实例无法补加端口，只能重启。漏配时表现为
  「请重启后重试」。
- 轮播**自动切换**且周期较长（实测 150 秒以上都不一定切回卡0），所以**必须**用
  `dismiss` 点圆点强制切卡，不能靠等待轮播自动转回卡0。
- **代理环境变量陷阱（2026-12-01 实测）**：若 `HTTP_PROXY`/`HTTPS_PROXY` 指向一个
  **没在跑的代理**（如 `127.0.0.1:7890`，Clash 已停但变量残留），WorkBuddy 领取请求会
  报 `connect ECONNREFUSED 127.0.0.1:7890`，卡片不消失、领取失败。
  修复：清掉过期的 `HTTP_PROXY`/`HTTPS_PROXY`（`[Environment]::SetEnvironmentVariable(
  'HTTP_PROXY',$null,'User')`，并同步清当前会话 `$env:HTTP_PROXY=$null`），
  **重启 WorkBuddy** 后再领。系统代理 `ProxyEnable=0` 时这些变量就是纯副作用。
- **应用更新期误判"已领"（2026-12-02 实测，5.11.3→5.12.2）**：应用升级/冷启动时
  侧栏可能**晚渲染**，`absent` 前置判定只等 1.5 秒没看到领取按钮就误判"已领"，
  实际一分没领。修复：`checkin.py` 的 absent **前置判定等待加长到 8 秒**
  （`_present(page, t, 8000)`），让页面有时间渲染。应用更新后建议**先手动跑一次**
  `checkin.py --site workbuddy --force` 确认新版本下线路仍可用。
- **升级自重启丢端口（2026-12-04 实测，5.12.2→5.12.3）**：WorkBuddy 自动升级后
  会**自己重启但不带 `--remote-debugging-port`**（命令行是 `--wb-from-upgrade`），
  于是 9223 没开、签到连不上、当天没领。修复：`_ensure_cdp` 检测到"应用在跑但
  CDP 未就绪"时，**自动结束进程并带端口重启**（`_kill_app_processes` + 重启）。
  这是单实例无法补端口 + 升级自重启两个问题叠加，现在已自动兜底。
- **冷启动侧栏晚渲染再误判（2026-12-04 实测）**：即使带端口重启，**8 秒内侧栏
  圆点可能还没渲染出来**，`absent` 前置判定仍会误判"已领"（`goText=去试试`，
  圆点后来才出现）。修复：`sites.json` 的 workbuddy 配了 **`ready`**（任一圆点
  出现即加载完成），`run_cdp` 先等 `ready` 再判定。**`ready` 是"加载完成信号"，
  用于防冷启动误判，配了才生效。**
- **升级到 5.13.0 再次误判（2026-12-11 实测，5.12.3→5.13.0）**：WorkBuddy 又自动
  升级到 **5.13.0**（侧栏轮播停在「成长计划/立即前往」卡，圆点 `Buddy加油站` 仍在
  count=1），`ready` 等待 **25 秒超时后 absent 仍误判"已领"**，实际没领。修复两处：
  ① `ready` 等待 **25s→45s**（覆盖更慢的升级冷启动）；② **`ready` 没等到就
  `不信任 absent 判定`**——页面没加载完不能认定"已领"，视为未领去点击
  （点不到才报错重试，绝不静默漏领）。回归测试
  `test_ready_timeout_does_not_false_claim` 兜底。
  > 注：5.13.0 卡结构没变（圆点标签、`Buddy加油站` 定位、`#go` 按钮一致），
  > `sites.json` 无需改；只有 `ready` 超时和 absent 信任逻辑在 `checkin.py` 里加固了。

### 稳定运行检查清单（确保每天都能领到）

每天 23:00 / 23:40 自动任务要稳定跑通，靠下面几条兜底（都已在代码/配置里）：

| # | 保障 | 在哪 | 作用 |
|---|---|---|---|
| 1 | 自启动带端口 | HKCU Run + `.lnk`（`--remote-debugging-port=9223`） | 开机就用带端口的方式拉起 |
| 2 | 自动探测路径 | `sites.json` 的 `detect` | 换机器/版本目录变化不用手改路径 |
| 3 | **自动带端口重启** | `_ensure_cdp`（`_kill_app_processes`） | 升级自重启丢端口时自动兜底 |
| 4 | **`ready` 等加载完成 + 等不到就不信 `absent`** | `sites.json` 的 `ready` + `run_cdp` | 冷启动/升级后侧栏晚渲染不误判"已领"（ready 超时则视为未领去点击） |
| 5 | 复检任务兜底 | `universal-checkin-recheck`（23:40） | 主任务偶发失败自动补跑 |
| 6 | 死代理变量已清 | 环境变量 `HTTP_PROXY`/`HTTPS_PROXY` 为空 | 避免 `ECONNREFUSED 127.0.0.1:7890` |
| 7 | 更新后手动验证 | `checkin.py --site workbuddy --force` | 应用升级后跑一次确认线路仍可用 |

**每天怎么确认**（可手动随时查）：

```powershell
cd <PROJECT>
$env:PYTHONIOENCODING="utf-8"
.venv\Scripts\python.exe src\checkin.py --list        # 看 workbuddy 应用/端口/今日状态
.venv\Scripts\python.exe src\checkin.py --recheck     # 三平台都"复检通过"即全达标
```

> **升级后**：WorkBuddy 自动升级（5.12.2→5.12.3 等）会自重启丢端口，第 3 条会自动兜底；
> 但**新版本若改了按钮/圆点文案或结构**，第 7 条手动跑一次会发现，需要更新 `sites.json`
> + 本页线路（`PLATFORMS.md` 是事实来源）。**不要改 `checkin.py` 核心逻辑**。

---

## 3. 豆包工作每日签到（doubao）

| 项 | 值 |
|---|---|
| CDP | `http://127.0.0.1:9224` |
| 应用 | `D:\aitoolwork\DoubaoWork\DoubaoWork.exe`（外层启动器，主程序在 `app\DoubaoWork.exe`） |
| 启动参数 | `--launch_from=auto_run --remote-debugging-port=9224` |
| 页面 | **必须** `chrome://doubaowork-chat/chat` |

**页面结构**：共有 3 个 page，只有一个是主界面：

| page | url | 尺寸 | 说明 |
|---|---|---|---|
| 0 | `chrome://doubaowork-launcher/chat?viewId=101` | 400×600 | 启动器容器，元素在视口外 |
| 1 | `chrome://doubaowork-background/` | 0×0 | 后台，无内容 |
| 2 | `chrome://doubaowork-chat/chat` | 1184×755 | **主界面，签到入口在此** |

`sites.json` 的 `url` 写 `chrome://doubaowork-chat/chat`，`run_cdp` 按**子串匹配**
挑出 page 2 并直接复用（不会 `goto` 刷新），这是关键。

**点击线路**：`立即签到`（BUTTON @19,624 184×36，位于左侧面板最下方签到卡片）

**卡片文案**（领前）：`额度：每日签到领 200 额度，仅限每日使用，不可累加` + `立即签到`

**判定**：`absent: ["立即签到"]` —— 反向验证，按钮**消失**即视为已领。
领后卡片轮播切到「晒豆包工作成果，赢好礼 / 投稿领额度，赢 iPhone Duo / 立即投稿」。

**接口**：`200 https://www.doubao.com/alice/ug/campaign/landing/checkin?version_code=...`

**已知陷阱**：
- **必须 `click_method: "dispatch"`**：豆包页面带持续动画，普通/force `click` 会因元素
  永不"稳定"而超时、或点到错位，**只有 `dispatch_event` 能触发签到**（实测验证）。
- **`chat` 发「每天打卡」**：输入框 `[contenteditable="true"]`（ProseMirror），Enter 发送；
  实测发送后 URL 变为 `chat/<id>`（创建新会话），即"激活有效对话"。
- 首次启动会弹「随时用手机，继续电脑上的任务」引导弹窗（右上角有 `×`）。
  签到按钮在弹窗**左下方**（x=19 < 弹窗左边界 115），不被遮挡，可直接点击。
  若后续版本弹窗位置变化，用 `dismiss` 字段配置要预先关闭的文字或 `~CSS 选择器`。
- `--launch_from=auto_run` 必须保留，否则可能失去登录态/自动登录行为。
  通过 `launch_args` 传给 `_ensure_cdp`。

---

## 新增平台的标准流程

1. **确认是 Chromium/Electron**：看进程命令行是否含 `--type=renderer`。
2. **申请端口**：9222 起顺次分配，`Test-NetConnection -Port <N>` 确认空闲。
3. **写自启动**：改 HKCU Run（保留原有参数，追加 `--remote-debugging-port=<N>`），
   并同步改桌面/开始菜单的 `.lnk` 快捷方式。
4. **重启应用**后验证 `http://127.0.0.1:<N>/json/version` 可达。
5. **实测按钮线路**：用 Playwright 连 CDP，按文字 `get_by_text` 找按钮，
   记录 tag / 坐标 / 文案；确认它属于**哪个 page**（多 page 应用尤其注意）。
6. **点一次**，记录：点击前后文案变化、网络里出现的签到接口、
   领完后哪个文案出现或消失 → 决定用 `done` 还是 `absent`。
7. **写进 `sites.json`**，在本文件加一节。
8. `pytest` 全绿 + `checkin.py --force` 验证。

## 配置字段速查

| 字段 | 含义 |
|---|---|
| `steps` | 依次点击的文字列表，末尾为领取按钮 |
| `done` | 出现任一文字即视为已领；点击后**必须**在 10 秒内出现，否则报错不写状态 |
| `absent` | 反向判定：这些文字全部消失即视为已领（领取按钮本身消失） |
| `dismiss` | 点击前先尽力关闭的遮挡弹窗（文字或 `~CSS 选择器`） |
| `launch_args` | 附加启动参数 |
| `click_method` | 点击方式：`"click"`（默认）或 `"dispatch"`（带动画页面用，如豆包） |
| `chat` | 领取后在输入框发消息并发送（`input`/`text`/`submit`） |

定位写法统一支持：`"文字"`、`"~CSS 选择器"`、`"文字|last"`、`"文字|N"`
（后两者用于同名元素多处出现时精确定位）。

## 每日执行

计划任务 `universal-checkin`，每天 **23:00**，Interactive，必须已登录桌面。
每站执行顺序：领积分（点按钮）→ 若有 `chat` 则发「每天打卡」激活有效对话
（workbuddy、doubao 配了；teleai 是网页积分，无对话）。

```powershell
# 手动全量执行
.venv\Scripts\python.exe -u src\checkin.py
# 单个站点 / 忽略当日已点状态重跑
.venv\Scripts\python.exe -u src\checkin.py --site doubao --force
```

失败只打印到 stderr，**不会**写入 `.runtime/state.json`，第二天会重试。