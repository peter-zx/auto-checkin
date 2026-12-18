# 标准触发提示词（粘贴到 WorkBuddy）

> **给分享者**：把下面【提示词】整段发给你想让别人粘贴到 WorkBuddy 的内容。
> 对方把【提示词】粘贴进 WorkBuddy 对话后，WorkBuddy 的 AI 会按步骤帮他配置
> "每天自动领积分 + 发消息"的本地工具。配置完成后，**每天 23:00 自动领取**，
> **23:40 自动复检兜底**（没领到/没发消息就补跑）。

---

## 【提示词】（从下一行开始，整段复制）

请帮我配置一个"每天自动领积分 + 发消息"的本地工具，按以下步骤进行：

**1. 拉取代码**
把仓库克隆到本地（例如 `D:\checkin`）。仓库是**公开模板**，**无需令牌/登录**，直接克隆：
```
git clone -b stable-v2026-12-16 https://codeup.aliyun.com/65395bc29fb5e4b27ec5da1d/dakaLtoken.git D:\checkin
```

**2. 检查环境**
确认已安装 **Python 3.13** 和 **Google Chrome**。如果没有装，
告诉我怎么装，不要擅自安装系统级软件。

**3. 一键配置**
在项目目录 `D:\checkin` 运行：
```
powershell -ExecutionPolicy Bypass -File setup.ps1
```
它会自动完成：建虚拟环境、装依赖、**探测三个应用路径**、**分配端口**、
配置自启动（带调试端口）、注册两个计划任务（23:00 领取 + 23:40 复检）、跑测试。
> 如果你能直接执行 shell 命令，请执行并把输出贴给我核对；
> 如果不能，请把上面这条命令原样告诉用户，让用户在 PowerShell 里运行，再把输出贴给我。

**4. 验证配置**
运行：
```
D:\checkin\.venv\Scripts\python.exe D:\checkin\src\checkin.py --list
```
确认三个平台（天翼智汇 / WorkBuddy / 豆包）的**应用路径已探测到**、**端口已就绪**。
如果某个平台显示"未探测到"，运行 `--setup` 并让用户输入该应用的安装路径。

**5. 首次登录（只做一次）**
提醒用户**手动登录一次**三个平台：天翼智汇网页、WorkBuddy、豆包工作。
登录态会自动保存，之后不用再登。

**6. 验证是否可领取**
运行：
```
D:\checkin\.venv\Scripts\python.exe D:\checkin\src\checkin.py --site workbuddy --force
```
确认输出含"已点击并验证"或"今日已领"。

**7. 说明关键限制**
- WorkBuddy 的 AI **无法替用户点"立即领取"按钮**（AI 端没有权限），
  所以领积分由**本地脚本 + 计划任务**完成，不是 WorkBuddy 自己领。
- 之后每天 23:00 本地任务自动领取 + 发送"每天打卡"；23:40 复检补漏。
- 用户只需**首次手动登录一次**，之后不用管。

配置完成后，请汇总告诉我：
1. 三个平台的应用路径和端口（来自 `--list`）
2. 两个计划任务 `universal-checkin` / `universal-checkin-recheck` 的状态
3. 如何查看今天是否已领（运行 `D:\checkin\.venv\Scripts\python.exe D:\checkin\src\checkin.py --recheck`，
   三个平台都显示"复检通过"即达标）

---

## 说明（给分享者，不是给用户）

- **为什么让 WorkBuddy 配置，但领取靠本地脚本**：WorkBuddy 的 AI 承认没有权限点
  "立即领取"，所以真正的领取/打卡由本地 `checkin.py` + Windows 计划任务完成。
  WorkBuddy 在此只是**配置向导**（帮用户把工具装好、注册任务）。
- **每天执行**：本地两个计划任务（23:00 领取 + 23:40 复检），不依赖 WorkBuddy 开着。
- **换电脑**：把项目拷过去跑 `setup.ps1` 即可，详见 `REPLICATE.md`。
- **新增平台**：照 `PLATFORMS.md` 的"新增平台标准流程"，只改 `sites.json`，不改核心代码。
