import argparse
import glob
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".runtime" / "state.json"
SITES = ROOT / "sites.json"
# 网页站点的默认浏览器（仅当未配置 app 且未探测到 Chrome 时的兜底，走 PATH）
CHROME = "chrome"
DEFAULT_CDP = "http://127.0.0.1:9222"

# Chrome 常见安装位置（探测用，不是唯一路径）
_CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe",
]


def _expand(p):
    """展开 $ENV / %ENV% / ~ 到绝对路径。"""
    return os.path.expanduser(os.path.expandvars(str(p)))


def _detect_chrome():
    """探测本机 Chrome 路径，找不到返回 None（此时 fallback 到 PATH 的 chrome）。"""
    for cand in _CHROME_CANDIDATES:
        p = Path(_expand(cand))
        if p.exists():
            return str(p)
    return None


def _detect_app(item):
    """按 sites.json 的 detect 列表探测应用路径（支持环境变量、glob 版本目录）。"""
    for cand in item.get("detect", []):
        pat = _expand(cand)
        for m in glob.glob(pat):
            if Path(m).is_file():
                return m
    return None


def _resolve_app(item):
    """取站点应启动的应用路径：优先 app（本机已配置），否则按 detect 探测。

    返回 None 表示都找不到（网页站点会用 Chrome，桌面应用会报错）。
    """
    app = (item.get("app") or "").strip().strip('"')
    if app and Path(_expand(app)).exists():
        return _expand(app)
    return _detect_app(item)


def _cdp_url(item):
    """从配置取 CDP 地址：优先 port 数字，其次 cdp 完整 URL，最后默认。"""
    port = item.get("port")
    if port:
        return f"http://127.0.0.1:{int(port)}"
    return item.get("cdp", DEFAULT_CDP)


def _port_busy(port):
    """端口是否被占用。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", int(port))) == 0


def _free_port_from(start):
    """从 start 起找第一个空闲端口。"""
    for port in range(int(start), int(start) + 100):
        if not _port_busy(port):
            return port
    raise RuntimeError(f"从 {start} 起 100 个端口内没有空闲端口")


def _write_sites(sites):
    """写回 sites.json（UTF-8 无 BOM）。"""
    SITES.write_text(json.dumps(sites, ensure_ascii=False, indent=2), encoding="utf-8")


def run_web(item, interactive):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch_persistent_context(
            str(ROOT / ".runtime" / "browser"), headless=False, channel="chrome")
        try:
            page = browser.pages[0] if browser.pages else browser.new_page()
            page.goto(item["url"], wait_until="domcontentloaded", timeout=30000)
            if interactive:
                input(f'{item["name"]}: 请登录并打开积分菜单，然后按回车...')
            for label in ([] if interactive else item.get("open", [])):
                page.get_by_text(label, exact=True).first.click(timeout=10000)
            page.get_by_text(item["button"], exact=True).first.click(timeout=10000)
            page.wait_for_timeout(1000)
            return "已点击，请核对积分到账"
        finally:
            browser.close()


def _windows_find(item):
    """用 win32 后端按标题找窗口（UIA 全桌面枚举会挂起，故用 win32）。"""
    import re
    from pywinauto import Desktop
    win32 = Desktop(backend="win32")
    windows = []
    for w in win32.windows():
        try:
            if re.search(item["window_title"], w.window_text()):
                windows.append(w)
        except Exception:
            continue
    return windows


def run_windows(item, interactive):
    """按标题找窗口（win32），用 UIA 定位并点击指定文字按钮。

    配置项（type="windows"）：window_title 正则、button 按钮文字。
    """
    from pywinauto import Desktop
    if interactive:
        input(f'{item["name"]}: 请打开目标窗口，然后按回车...')
    windows = _windows_find(item)
    if not windows:
        raise RuntimeError("找不到目标窗口")
    uia = Desktop(backend="uia").window(handle=windows[0].handle)
    matches = []
    for c in uia.descendants():
        try:
            if c.element_info.name.strip() == item["button"]:
                matches.append(c)
        except Exception:
            continue
    if len(matches) != 1:
        raise RuntimeError(f"找到 {len(matches)} 个同名控件，未点击")
    matches[0].click_input()
    return "已点击，请核对积分到账"


def _cdp_up(cdp):
    try:
        urlopen(cdp + "/json/version", timeout=2).read()
        return True
    except Exception:
        return False


def _wait_cdp(cdp, seconds=30):
    """轮询等待 CDP 就绪，返回是否就绪。"""
    for _ in range(seconds):
        if _cdp_up(cdp):
            return True
        time.sleep(1)
    return False


def _kill_app_processes(app):
    """结束应用进程（含 launcher 与 -app 变体）。

    用于"应用已运行但未带调试端口"（如升级后自重启）时强制带端口重启。
    返回是否杀掉了进程。
    """
    stem = Path(app).stem
    killed = False
    for name in {f"{stem}.exe", f"{stem}-app.exe"}:
        r = subprocess.run(["taskkill", "/IM", name, "/F"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            killed = True
    return killed


def _ensure_cdp(item):
    """确保目标程序以带调试端口的方式运行，返回实际 CDP 地址。

    browser=True 的站点用 Chrome（带 .runtime/browser 持久化登录配置）；
    否则为桌面应用，用 app/detect 探测到的程序启动。

    端口自动匹配：优先用配置 port；若被无关进程占用则顺延找空闲端口。

    升级/自启动陷阱：桌面应用若已运行但**未带调试端口**（如 WorkBuddy 升级后
    自己重启），启动一次不生效（单实例）。此时自动结束进程、带端口重启一次。
    """
    cdp = _cdp_url(item)
    if _cdp_up(cdp):
        return cdp
    port = urlparse(cdp).port or 9222
    if _port_busy(port):
        newport = _free_port_from(port + 1)
        print(f"  端口 {port} 被占用，自动改用空闲端口 {newport}")
        port = newport
        cdp = f"http://127.0.0.1:{port}"

    if item.get("browser"):
        # 网页站点：Chrome + 持久化登录配置
        app = _detect_chrome() or CHROME
        args = [app, f"--remote-debugging-port={port}"]
        args += [f"--user-data-dir={ROOT / '.runtime' / 'browser'}",
                 "--no-first-run", "--no-default-browser-check"]
        if item.get("url"):
            args += ["--new-window", item["url"]]
    else:
        # 桌面应用
        app = _resolve_app(item)
        if not app:
            raise RuntimeError(
                f"{item['name']}: 未找到应用，请先运行 --setup 探测，"
                f"或在 sites.json 配 app/detect 路径")
        args = [app, f"--remote-debugging-port={port}"]
        args += item.get("launch_args", [])

    try:
        subprocess.Popen(args)
    except Exception as exc:
        raise RuntimeError(f"启动 {app} 失败：{exc}") from exc
    if _wait_cdp(cdp, 30):
        return cdp

    # 桌面应用已运行但未带端口（升级/自启动陷阱）→ 强制带端口重启
    if not item.get("browser") and _kill_app_processes(app):
        print(f"  {app} 已在运行但未带调试端口，自动带端口重启")
        time.sleep(2)
        try:
            subprocess.Popen(args)
        except Exception as exc:
            raise RuntimeError(f"重启 {app} 失败：{exc}") from exc
        if _wait_cdp(cdp, 30):
            return cdp

    raise RuntimeError(
        f"无法连接 {cdp}：程序可能已在运行但未带 --remote-debugging-port，请重启后重试")


def _wait_absent(page, texts, timeout=10000):
    """等待 texts 全部从页面消失；返回是否确实全部消失。

    用于"领取按钮消失即视为已领取"的平台（如豆包工作）。
    """
    deadline = time.monotonic() + timeout / 1000
    while True:
        if all(not _locator(page, t).is_visible() for t in texts):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _dismiss(page, dismiss):
    """尽力关闭引导弹窗等遮挡层：逐项尝试点击，失败忽略（不影响主流程）。

    每项写法同 _present 的 spec（文字或 "~CSS 选择器"）。
    """
    for item in dismiss:
        try:
            loc = _locator(page, item)
            if loc.is_visible(timeout=1200):
                loc.click(timeout=3000)
                page.wait_for_timeout(400)
        except Exception:
            continue


def _locator(page, spec):
    """把配置里的定位写法解析成 Playwright locator。

    spec 支持三种写法：
      "文字"            —— 按可见文字精确匹配
      "~CSS 选择器"     —— 按选择器匹配
      "文字|last"        —— 只匹配第 N 个（last=最后一个，1/2/=序号）
    """
    spec = spec.strip()
    if spec.startswith("~"):
        return page.locator(spec[1:]).first
    idx = None
    if "|" in spec:
        spec, _, tail = spec.partition("|")
        tail = tail.strip()
        if tail == "last":
            idx = -1
        elif tail.isdigit():
            idx = int(tail) - 1
    loc = page.get_by_text(spec, exact=True)
    return loc.last if idx == -1 else (loc.nth(idx) if idx is not None else loc.first)


def _present(page, spec, timeout=3000):
    """spec 描述的元素是否出现（等待至 timeout 毫秒）。"""
    try:
        _locator(page, spec).wait_for(state="visible", timeout=timeout)
        return True
    except Exception:
        return False


def _open_and_click(page, steps, click_method="click"):
    """依次点击菜单/按钮文字；最终按钮已可见则跳过前面的菜单点击。

    注意：菜单步可用 continue 跳过，但最后一步（领取按钮）必须点击，
    否则会静默无操作 —— 之前的 bug 正是用 break 跳出了整个循环。

    click_method="dispatch" 用于带持续动画的页面（如豆包）：普通/force click
    会因元素永不"稳定"而超时或点到错位，dispatch 直接派发 DOM click 不依赖坐标。
    """
    for i, text in enumerate(steps):
        is_last = i == len(steps) - 1
        if not is_last and _present(page, steps[-1], 500):
            continue
        loc = _locator(page, text)
        loc.wait_for(state="visible", timeout=10000)
        if click_method == "dispatch":
            loc.dispatch_event("click")
        else:
            try:
                loc.click(timeout=10000)
            except Exception:
                loc.click(timeout=5000, force=True)
        page.wait_for_timeout(300)


def _chat(page, chat):
    """在聊天输入框输入消息并发送，返回实际使用的选择器。

    可选配置：
      new_conversation  发送前先点它开一个**全新对话**（如 WorkBuddy 侧栏「新建任务」），
                        让打卡消息落在独立对话里，**不干扰其他项目**（2026-12-14 需求）。
    """
    # 先开新对话（可选）：避免把「每天打卡」发到当前打开的其它项目对话里
    new_conv = chat.get("new_conversation")
    if new_conv:
        try:
            loc = _locator(page, new_conv)
            if loc.is_visible(timeout=3000):
                loc.click(timeout=8000)
                page.wait_for_timeout(2500)  # 等新对话输入框就绪
        except Exception:
            # 找不到新对话按钮也继续（尽力而为，不影响主流程）
            pass

    loc = None
    for sel in chat.get("input", []):
        try:
            if page.locator(sel).first.is_visible(timeout=1500):
                loc = page.locator(sel).first
                break
        except Exception:
            continue
    if loc is None:
        raise RuntimeError(f"找不到聊天输入框：{chat.get('input')}")
    try:
        loc.click(timeout=10000)
    except Exception:
        # ProseMirror 等编辑器可能因动画不稳定而 click 超时，改用 force
        loc.click(timeout=5000, force=True)
    # 动画页面（豆包）click 可能"成功但错位"，focus 确保光标落在输入框
    loc.focus(timeout=5000)
    loc.press_sequentially(chat["text"], delay=10)
    if chat.get("submit", "Enter") == "Enter":
        loc.press("Enter")
    else:
        page.locator(chat["submit"]).first.click(timeout=10000)
    return chat["text"]


def run_cdp(item, interactive):
    """CDP 接管已打开（或自动启动）的浏览器/桌面应用，按配置完成领取与互动。

    配置项（sites.json，type="cdp"）：
      url       目标网址（可选）。缺省时接管当前活动页面（如 Electron 桌面应用）
      cdp       CDP 地址，可选，默认 http://127.0.0.1:9222
      app       桌面应用可执行文件（可选）。缺省时自动启动 Chrome
      steps     依次点击的文字列表（如 ["立即领取"]）
      done      判定"今日已领"的文字列表，命中任一即视为已领取
      absent    反向判定：这些文字全部消失即视为已领取（如领取按钮本身）
      dismiss   点击前先尽力关闭的遮挡弹窗文字列表
      launch_args  附加启动参数（如 Electron 应用需要的登录态参数）
      click_method  点击方式，"click"（默认）或 "dispatch"（带动画页面用）
      chat      可选，{input: [选择器], text: 消息, submit: "Enter"或选择器}
    """
    from playwright.sync_api import sync_playwright

    cdp = _ensure_cdp(item)
    url = item.get("url")
    steps = item.get("steps", [])
    done = item.get("done", [])
    absent = item.get("absent", [])
    chat = item.get("chat")

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(cdp)
        ctx = browser.contexts[0]
        page = None
        if url:
            page = next((pg for pg in ctx.pages if url in pg.url), None)
            if page is None:
                page = ctx.new_page()
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
        else:
            page = ctx.pages[0]
        page.bring_to_front()
        page.wait_for_timeout(1000)

        # 等待页面"加载完成"信号（可选 ready 元素出现任一即算就绪）：
        # 应用升级/冷启动后界面晚渲染，若不等就判定，会把"还没渲染"误判成"已领"
        # （2026-12-04：WorkBuddy 升级 5.12.3 自重启后侧栏 8 秒内没渲染出圆点被误判）。
        # 2026-12-11：升级到 5.13.0 又误判，超时 25s→45s 覆盖更慢的冷启动。
        ready = item.get("ready", [])
        ready_ok = True
        if ready:
            ready_ok = False
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if any(_present(page, r, 250) for r in ready):
                    ready_ok = True
                    break
                time.sleep(0.5)

        # 已领取判定：正向 done 文案出现，或反向 absent 元素消失
        claimed_by_done = bool(done) and any(_present(page, t, 2000) for t in done)
        # absent 判定只在"页面已确认加载完成"时才可信。若 ready 等不到（页面确实还没
        # 渲染），不能认定"已领"——那会把"还没加载"误判成"已领"，静默漏领（2026-12-11
        # WorkBuddy 升级 5.13.0 踩到）。此时视为未领、去点击，点不到才报错重试。
        # （2026-12-02 更新 5.12.2 时踩到同样的假阳性：_present 等待 8 秒后仍没渲染出来）
        claimed_by_absent = (bool(absent) and ready_ok
                             and not any(_present(page, t, 8000) for t in absent))
        already = claimed_by_done or claimed_by_absent

        # 未领才点击领取；已领则跳过（但仍要发消息，见下）
        if not already:
            _dismiss(page, item.get("dismiss", []))
            if steps:
                _open_and_click(page, steps, item.get("click_method", "click"))

        # 聊天互动：无论是否已领，都要发消息（完整签到=领取+发消息，30 天连签需每天发）
        msg = None
        if chat:
            msg = _chat(page, chat)
            page.wait_for_timeout(1000)

        # 已领：返回（消息已发）
        if already:
            base = ("今日已领，无需重复点击" if claimed_by_done
                    else "今日已领（领取按钮已消失），无需重复点击")
            return base + (f"；已发送互动消息「{msg}」" if msg else "")

        # 自动验证：任一配置了就必须通过，否则报错且不写入成功状态
        if done and not any(_present(page, t, 10000) for t in done):
            raise RuntimeError(
                f"点击后未检测到判定文字 {done}，领取可能未生效；"
                f"请人工核对，或调整 sites.json 的 steps/done")
        if absent and not _wait_absent(page, absent, 10000):
            raise RuntimeError(
                f"点击后领取按钮 {absent} 仍然存在，领取可能未生效；"
                f"请人工核对，或调整 sites.json 的 steps/absent")
        if done or absent:
            result = "已点击并验证"
        else:
            result = "已点击，请核对积分到账"
        if msg:
            result += f"；已发送互动消息「{msg}」"
        return result


def _run_site(item, interactive):
    """按 type 分发到对应执行函数，返回结果字符串。"""
    if item["type"] == "web":
        return run_web(item, interactive)
    if item["type"] == "cdp":
        return run_cdp(item, interactive)
    return run_windows(item, interactive)


def _save_state(state):
    """把 state 写入 .runtime/state.json（UTF-8 无 BOM）。"""
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _recheck(sites, state, today, interactive):
    """复检：确保今日每个站点「已领取」，配了 chat 的还「已发消息」。

    完整签到 = 领取 + 发消息（30 天连签奖励需要每天发）。state 只在
    领取+发消息都成功时才写，所以 date==today 即代表两者都完成；
    否则补跑该站点（run_cdp 已领时也会照常发消息）。
    返回 0 全部通过；1 有站点补跑失败。
    """
    failed = False
    for item in sites:
        rec = state.get(item["id"], {})
        if rec.get("date") == today:
            chat_note = "、已发消息" if item.get("chat") else ""
            print(f'{item["name"]}: 复检通过（已领{chat_note}）')
            continue
        print(f'{item["name"]}: 复检未通过（今日未完成），补跑...')
        try:
            result = _run_site(item, interactive)
            state[item["id"]] = {"date": today, "result": result}
            _save_state(state)
            print(f'{item["name"]}: 补跑成功 - {result}')
        except Exception as exc:
            failed = True
            print(f'{item["name"]}: 补跑失败：{exc}', file=sys.stderr)
    return int(failed)


def _list_sites(sites, state, today):
    """--list：显示各平台的应用/端口/今日状态，供人机协作时查看。"""
    for item in sites:
        app = _resolve_app(item)
        if item.get("browser"):
            app = _detect_chrome() or CHROME + "（网页站点用 Chrome）"
        cdp = _cdp_url(item)
        up = _cdp_up(cdp)
        claimed = state.get(item["id"], {}).get("date") == today
        chat_note = "、已发消息" if item.get("chat") else ""
        print(f"{item['name']}  [{item['id']}]  type={item['type']}")
        print(f"   应用: {app or '(未探测到，运行 --setup 配置)'}")
        print(f"   端口: {cdp}  {'就绪' if up else '未就绪'}")
        print(f"   今日: {'已领' + chat_note if claimed else '未领'}")


def _setup_wizard(sites, auto=False):
    """人机协作向导：探测应用路径、分配空闲端口，写回 sites.json。

    auto=True 时只自动探测、不提问（供 setup.ps1 / 无人值守用）。
    返回修改后的 sites 列表。
    """
    changed = False
    for item in sites:
        if item.get("type") != "cdp":
            continue
        if item.get("browser"):
            # 网页站点用 Chrome：不配置 app，只核对端口
            print(f"[OK] {item['name']}: 网页站点，用本机 Chrome")
            app = None
        else:
            app = _resolve_app(item)
            if app:
                if (item.get("app") or "").strip('"') != app:
                    item["app"] = app
                    changed = True
                print(f"[OK] {item['name']}: 自动探测到 {app}")
            else:
                print(f"[?] {item['name']}: 未自动探测到应用")
                if auto:
                    print(f"    (--auto 跳过，可稍后手动配 sites.json 的 app 或 --setup)")
                    continue
                try:
                    inp = input("    请输入应用安装路径（含 .exe，回车跳过）: ").strip().strip('"')
                except EOFError:
                    inp = ""
                if inp:
                    item["app"] = inp
                    changed = True
                    print(f"[OK] {item['name']}: {inp}")
                else:
                    print(f"    (跳过，未配置)")

        # 端口：优先配置 port；被占用则顺延找空闲并写回
        port = int(item.get("port") or (urlparse(_cdp_url(item)).port or 9222))
        cdp = f"http://127.0.0.1:{port}"
        if not _cdp_up(cdp) and _port_busy(port):
            newport = _free_port_from(port + 1)
            print(f"[WARN] {item['name']}: 端口 {port} 被占用，改用空闲端口 {newport}")
            item["port"] = newport
            changed = True
        else:
            item["port"] = port
    if changed:
        _write_sites(sites)
    return sites


def main():
    parser = argparse.ArgumentParser(description="本地签到领取工具（通用版，自动探测环境）")
    parser.add_argument("--site", help="站点 id，可逗号分隔多个（如 --site workbuddy,doubao）")
    parser.add_argument("--interactive", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--recheck", action="store_true",
                        help="复检：确保今日所有站点已领取并已发消息，未满足则补跑")
    parser.add_argument("--list", action="store_true",
                        help="列出所有站点：应用探测/端口就绪/今日状态")
    parser.add_argument("--setup", action="store_true",
                        help="人机协作向导：探测应用路径、分配端口，写回 sites.json")
    parser.add_argument("--auto", action="store_true",
                        help="配合 --setup：只自动探测，不提问（无人值守）")
    args = parser.parse_args()
    sites = json.loads(SITES.read_text(encoding="utf-8-sig"))
    STATE.parent.mkdir(exist_ok=True)
    state = json.loads(STATE.read_text(encoding="utf-8-sig")) if STATE.exists() else {}
    today = datetime.now().astimezone().date().isoformat()

    # 列表 / 向导：不执行领取
    if args.list:
        _list_sites(sites, state, today)
        return 0
    if args.setup:
        _setup_wizard(sites, auto=args.auto)
        print("完成。可运行 --list 查看，或直接领取。")
        return 0

    # 站点选择：--site 支持逗号分隔多个
    ids = {s["id"] for s in sites}
    if args.site:
        wanted = [x.strip() for x in args.site.split(",") if x.strip()]
        unknown = [w for w in wanted if w not in ids]
        if unknown:
            parser.error(f"未知站点: {', '.join(unknown)}（可用的: {', '.join(sorted(ids))}）")
        selected = [s for s in sites if s["id"] in wanted]
    else:
        selected = sites
    if not selected:
        parser.error("未找到指定站点")

    # 复检模式：确保领取+发消息，未完成补跑
    if args.recheck:
        return _recheck(selected, state, today, args.interactive)

    failed = False
    for item in selected:
        if not args.force and state.get(item["id"], {}).get("date") == today:
            print(f'{item["name"]}: 今日已点击，跳过')
            continue
        try:
            result = _run_site(item, args.interactive)
            state[item["id"]] = {"date": today, "result": result}
            _save_state(state)
            print(f'{item["name"]}: {result}')
        except Exception as exc:
            failed = True
            print(f'{item["name"]}: 失败：{exc}', file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
