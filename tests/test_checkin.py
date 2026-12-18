"""单元测试 for src/checkin.py

覆盖不依赖真实浏览器/桌面窗口的逻辑：
- 配置（sites.json）解析与字段校验
- 站点选择与未知站点报错
- 当日已点击去重与 --force 覆盖
- web / windows 两种运行分支的点击逻辑（通过 mock 验证）
- 成功/失败时 state.json 的写入行为
- state.json 带 BOM 时的容错（utf-8-sig）
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

import checkin

TODAY = datetime.now().astimezone().date().isoformat()
WEB_ITEM = {"id": "web1", "name": "Web", "type": "web",
            "url": "https://example.com", "open": ["积分福利社"], "button": "立即领取"}
WIN_ITEM = {"id": "win1", "name": "Win", "type": "windows",
            "window_title": ".*WorkBuddy.*", "button": "立即领取"}


# --------------------------------------------------------------------------- #
# 共享夹具：临时项目目录 + 注入 ROOT/STATE
# --------------------------------------------------------------------------- #
@pytest.fixture
def project(tmp_path, monkeypatch):
    sites = [WEB_ITEM, WIN_ITEM]
    (tmp_path / "sites.json").write_text(json.dumps(sites), encoding="utf-8")
    state = tmp_path / ".runtime" / "state.json"
    state.parent.mkdir(exist_ok=True)
    monkeypatch.setattr(checkin, "ROOT", tmp_path)
    monkeypatch.setattr(checkin, "STATE", state)
    monkeypatch.setattr(checkin, "SITES", tmp_path / "sites.json")
    return tmp_path, state


def set_argv(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["checkin.py", *args])


# --------------------------------------------------------------------------- #
# 配置解析
# --------------------------------------------------------------------------- #
def test_sites_config_valid():
    """真实 sites.json 每个站点具备必需字段。"""
    sites = json.loads((checkin.ROOT / "sites.json").read_text(encoding="utf-8-sig"))
    assert sites, "sites.json 不能为空"
    for s in sites:
        assert s.get("id") and s.get("name") and s.get("type")
        assert s["type"] in {"web", "windows", "cdp"}, f"未知类型: {s['type']}"
        if s["type"] == "cdp":
            # CDP 接管：至少要有点什么可点或可判定
            assert s.get("steps") or s.get("done") or s.get("chat"), \
                f"{s['id']} 缺少 steps/done/chat"
        elif s["type"] == "web":
            assert s.get("button") and s.get("url"), f"{s['id']} 缺少 button/url"
        else:
            assert s.get("button") and s.get("window_title"), f"{s['id']} 缺少 button/window_title"


def test_workbuddy_uses_absent_not_promo_done():
    """回归：WorkBuddy 不能用 done:['立即前往'] 判已领（那是促销态，会误判）。

    2026-11-28 事故：侧栏轮播切到卡1促销态「立即前往」时被误判成"已领"，
    实际一分没领。正确做法是用 Shadow DOM 卡0圆点消失做 absent 判定。
    """
    sites = json.loads((checkin.ROOT / "sites.json").read_text(encoding="utf-8-sig"))
    wb = next((s for s in sites if s.get("id") == "workbuddy"), None)
    assert wb, "sites.json 缺少 workbuddy 站点"
    # 不得再用「立即前往」判已领
    assert "立即前往" not in wb.get("done", []), \
        "「立即前往」是轮播促销态，不是已领态，禁止用作 done 判定"
    # 必须用 Shadow DOM 卡0圆点消失做 absent 判定
    absent = wb.get("absent", [])
    assert any(".dot[aria-label=\"Buddy加油站\"]" in a for a in absent), \
        "workbuddy 必须用卡0圆点消失做 absent 判定"
    # 领取按钮仍是「立即领取」
    assert wb.get("steps") and wb["steps"][-1] == "立即领取"


# --------------------------------------------------------------------------- #
# 站点选择
# --------------------------------------------------------------------------- #
def test_unknown_site_errors(project, monkeypatch):
    _, _ = project
    set_argv(monkeypatch, "--site", "nope")
    with pytest.raises(SystemExit) as exc:
        checkin.main()
    assert exc.value.code == 2


# --------------------------------------------------------------------------- #
# 去重与 --force
# --------------------------------------------------------------------------- #
def test_skips_when_already_checked_today(project, monkeypatch):
    tmp, state = project
    state.write_text(json.dumps({"web1": {"date": TODAY, "result": "x"}}), encoding="utf-8")
    called = []
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: called.append(1) or "unexpected")
    set_argv(monkeypatch, "--site", "web1")
    assert checkin.main() == 0
    assert called == [], "今日已点击不应再次调用 run_web"


def test_force_overrides_skip(project, monkeypatch):
    tmp, state = project
    state.write_text(json.dumps({"web1": {"date": TODAY, "result": "x"}}), encoding="utf-8")
    called = []
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: called.append(1) or "ok")
    set_argv(monkeypatch, "--site", "web1", "--force")
    assert checkin.main() == 0
    assert called == [1], "--force 应强制执行"


# --------------------------------------------------------------------------- #
# 复检模式：确保今日所有站点已领取并已发消息
# --------------------------------------------------------------------------- #
def test_recheck_passes_when_all_claimed(project, monkeypatch):
    """复检：所有站点今日已领 → 全部通过，不补跑。"""
    tmp, state = project
    state.write_text(json.dumps({
        "web1": {"date": TODAY, "result": "已点击，请核对积分到账"},
        "win1": {"date": TODAY, "result": "已点击，请核对积分到账"},
    }), encoding="utf-8")
    called = []
    monkeypatch.setattr(checkin, "_run_site",
                        lambda *a, **k: called.append(1) or "x")
    set_argv(monkeypatch, "--recheck")
    assert checkin.main() == 0
    assert called == [], "已领的站点不应补跑"


def test_recheck_reruns_unclaimed_site(project, monkeypatch):
    """复检：有站点今日未领 → 补跑并写入 state。"""
    tmp, state = project
    state.write_text(json.dumps({
        "web1": {"date": TODAY, "result": "已点击，请核对积分到账"},
        # win1 今日未领（缺失）
    }), encoding="utf-8")
    monkeypatch.setattr(checkin, "_run_site", lambda *a, **k: "补跑成功")
    set_argv(monkeypatch, "--recheck")
    assert checkin.main() == 0
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["win1"]["date"] == TODAY
    assert data["win1"]["result"] == "补跑成功"


def test_recheck_reports_failure(project, monkeypatch):
    """复检：补跑失败 → 返回 1，不写 state。"""
    tmp, state = project
    state.write_text(json.dumps({}), encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(checkin, "_run_site", boom)
    set_argv(monkeypatch, "--recheck")
    assert checkin.main() == 1
    data = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    assert "web1" not in data and "win1" not in data


# --------------------------------------------------------------------------- #
# 成功 / 失败写入 state
# --------------------------------------------------------------------------- #
def test_web_success_writes_state(project, monkeypatch):
    tmp, state = project
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: "已点击，请核对积分到账")
    set_argv(monkeypatch, "--site", "web1")
    assert checkin.main() == 0
    data = json.loads(state.read_text(encoding="utf-8"))
    assert data["web1"]["date"] == TODAY
    assert data["web1"]["result"] == "已点击，请核对积分到账"


def test_web_failure_does_not_write_state(project, monkeypatch):
    tmp, state = project
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    set_argv(monkeypatch, "--site", "web1")
    assert checkin.main() == 1
    data = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    assert "web1" not in data


def test_continues_after_one_failure(project, monkeypatch):
    tmp, state = project
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("web boom")))
    monkeypatch.setattr(checkin, "run_windows", lambda *a, **k: "已点击，请核对积分到账")
    set_argv(monkeypatch)
    assert checkin.main() == 1
    data = json.loads(state.read_text(encoding="utf-8"))
    assert "web1" not in data
    assert data["win1"]["date"] == TODAY


# --------------------------------------------------------------------------- #
# state.json BOM 容错
# --------------------------------------------------------------------------- #
def test_state_with_bom_is_readable(project, monkeypatch):
    tmp, state = project
    state.parent.mkdir(exist_ok=True)
    payload = json.dumps({"web1": {"date": TODAY, "result": "x"}})
    state.write_bytes(b"\xef\xbb\xbf" + payload.encode("utf-8"))
    called = []
    monkeypatch.setattr(checkin, "run_web", lambda *a, **k: called.append(1) or "ok")
    set_argv(monkeypatch, "--site", "web1")
    assert checkin.main() == 0
    assert called == [], "带 BOM 的 state 也应识别为已点击"


# --------------------------------------------------------------------------- #
# run_web：验证点击顺序与浏览器生命周期（mock Playwright）
# --------------------------------------------------------------------------- #
class FakeLocator:
    def __init__(self, page, text):
        self._page, self._text = page, text

    @property
    def first(self):
        return self

    def click(self, **kw):
        self._page.calls.append(("click", self._text))


class FakePage:
    def __init__(self):
        self.calls = []

    def goto(self, url, **kw):
        self.calls.append(("goto", url))

    def get_by_text(self, text, **kw):
        return FakeLocator(self, text)

    def wait_for_timeout(self, ms):
        self.calls.append(("wait", ms))


class FakeContext:
    def __init__(self):
        self.pages = []
        self.closed = False

    def new_page(self):
        p = FakePage()
        self.pages.append(p)
        return p

    def close(self):
        self.closed = True


class FakeChromium:
    def __init__(self, ctx):
        self.ctx = ctx

    def launch_persistent_context(self, *a, **k):
        return self.ctx


class FakePlaywright:
    def __init__(self):
        self.ctx = FakeContext()
        self.chromium = FakeChromium(self.ctx)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_run_web_clicks_open_then_button(monkeypatch):
    fake = FakePlaywright()
    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: fake)
    result = checkin.run_web(WEB_ITEM, False)
    assert result == "已点击，请核对积分到账"
    page = fake.ctx.pages[0]
    assert ("goto", WEB_ITEM["url"]) in page.calls
    assert ("click", "积分福利社") in page.calls
    assert ("click", "立即领取") in page.calls
    assert fake.ctx.closed, "浏览器上下文应被关闭"


def test_run_web_interactive_skips_open_but_clicks_button(monkeypatch):
    fake = FakePlaywright()
    monkeypatch.setattr("playwright.sync_api.sync_playwright", lambda: fake)
    monkeypatch.setattr("builtins.input", lambda *a, **k: "")
    result = checkin.run_web(WEB_ITEM, True)
    assert result == "已点击，请核对积分到账"
    page = fake.ctx.pages[0]
    assert ("click", "积分福利社") not in page.calls
    assert ("click", "立即领取") in page.calls


# --------------------------------------------------------------------------- #
# run_windows：mock pywinauto
# --------------------------------------------------------------------------- #
class FakeControl:
    def __init__(self, text):
        self._text, self.clicked = text, 0
        self.element_info = SimpleNamespace(name=text)

    def click_input(self):
        self.clicked += 1


class FakeWindow:
    def __init__(self, controls):
        self._controls = controls
        self.handle = 1

    def window_text(self):
        return "WorkBuddy"

    def descendants(self):
        return self._controls


class FakeDesktop:
    def __init__(self, windows):
        self._windows = windows

    def windows(self, **kw):
        return self._windows

    def window(self, **kw):
        return self._windows[0] if self._windows else None


def test_run_windows_clicks_button(monkeypatch):
    ctrl = FakeControl("立即领取")
    monkeypatch.setattr("pywinauto.Desktop", lambda **kw: FakeDesktop([FakeWindow([ctrl])]))
    result = checkin.run_windows(WIN_ITEM, False)
    assert result == "已点击，请核对积分到账"
    assert ctrl.clicked == 1


def test_run_windows_multiple_matches_raises(monkeypatch):
    monkeypatch.setattr("pywinauto.Desktop",
                        lambda **kw: FakeDesktop([FakeWindow([FakeControl("立即领取"), FakeControl("立即领取")])]))
    with pytest.raises(RuntimeError):
        checkin.run_windows(WIN_ITEM, False)


def test_run_windows_no_window_raises(monkeypatch):
    monkeypatch.setattr("pywinauto.Desktop", lambda **kw: FakeDesktop([]))
    with pytest.raises(RuntimeError):
        checkin.run_windows(WIN_ITEM, False)


# --------------------------------------------------------------------------- #
# run_cdp：桌面应用（无 url）分支 —— 领取 + 聊天互动
# --------------------------------------------------------------------------- #
CDP_ITEM = {"id": "wb1", "name": "WB", "type": "cdp",
            "cdp": "http://127.0.0.1:9223",
            "steps": ["立即领取"], "done": [],
            "chat": {"input": ["[contenteditable=\"true\"]"],
                     "text": "每日签到打卡", "submit": "Enter"}}


class FakeLocator:
    """Playwright locator 替身：命中选择器即可见。"""

    def __init__(self, page, sel):
        self._page, self._sel = page, sel

    @property
    def first(self):
        return self

    @property
    def last(self):
        return self

    def nth(self, i):
        return self

    def wait_for(self, state=None, timeout=0):
        self._page.calls.append(("wait_for", self._sel, state))

    def is_visible(self, **kw):
        return True

    def focus(self, timeout=None):
        self._page.calls.append(("focus", self._sel))

    def click(self, **kw):
        self._page.calls.append(("click", self._sel))

    def dispatch_event(self, event_type, **kw):
        self._page.calls.append(("dispatch", self._sel, event_type))

    def press_sequentially(self, text, **kw):
        self._page.calls.append(("type", self._sel, text))

    def press(self, key, **kw):
        self._page.calls.append(("press", key))


class FakeCdpPage:
    def __init__(self):
        self.url = "file:///app/index.html"
        self.calls = []

    def bring_to_front(self):
        pass

    def wait_for_timeout(self, ms):
        self.calls.append(("wait", ms))

    def get_by_text(self, text, **kw):
        return FakeLocator(self, text)

    def locator(self, sel):
        return FakeLocator(self, sel)


class FakeChromiumCdp:
    def __init__(self, browser):
        self._browser = browser

    def connect_over_cdp(self, cdp):
        return self._browser


class FakeCdpBrowser:
    def __init__(self, ctx):
        self.contexts = [ctx]


class FakePlaywrightCdp:
    def __init__(self, browser):
        self.chromium = FakeChromiumCdp(browser)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_run_cdp_desktop_app_clicks_and_chats(monkeypatch):
    page = FakeCdpPage()
    ctx = FakeContext()
    ctx.pages = [page]
    monkeypatch.setattr("playwright.sync_api.sync_playwright",
                        lambda: FakePlaywrightCdp(FakeCdpBrowser(ctx)))
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: True)
    result = checkin.run_cdp(CDP_ITEM, False)
    assert result == "已点击，请核对积分到账；已发送互动消息「每日签到打卡」"
    assert ("click", "立即领取") in page.calls
    assert ("click", "[contenteditable=\"true\"]") in page.calls
    assert ("type", "[contenteditable=\"true\"]", "每日签到打卡") in page.calls
    assert ("press", "Enter") in page.calls


def test_chat_opens_new_conversation_before_send():
    """chat.new_conversation：发送前先点「新建任务」开新对话，不干扰其他项目。

    2026-12-14：用户反馈「每天打卡」发到了当前打开的其它项目对话里。
    修复：发送前先点新建对话按钮，把打卡消息隔离到独立对话。
    """
    page = FakeCdpPage()
    chat = {"input": ["[contenteditable=\"true\"]"], "text": "每天打卡",
            "submit": "Enter", "new_conversation": "新建任务"}
    checkin._chat(page, chat)
    # 顺序：先点「新建任务」，再输入消息
    assert ("click", "新建任务") in page.calls, "应先点新建对话按钮"
    assert ("type", "[contenteditable=\"true\"]", "每天打卡") in page.calls
    assert ("press", "Enter") in page.calls
    idx_new = page.calls.index(("click", "新建任务"))
    idx_type = page.calls.index(("type", "[contenteditable=\"true\"]", "每天打卡"))
    assert idx_new < idx_type, "新建对话应发生在发送消息之前"


def test_run_cdp_skips_when_done_text_present(monkeypatch):
    """页面已出现 done 文案时应跳过，不重复点击。"""
    class Page(FakeCdpPage):
        def get_by_text(self, text, **kw):
            loc = FakeLocator(self, text)

            def wait_for(state=None, timeout=0):
                if text != "今日已领":
                    raise Exception("not present")

            loc.wait_for = wait_for
            return loc

    page = Page()
    ctx = FakeContext()
    ctx.pages = [page]
    monkeypatch.setattr("playwright.sync_api.sync_playwright",
                        lambda: FakePlaywrightCdp(FakeCdpBrowser(ctx)))
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: True)
    item = dict(CDP_ITEM, done=["今日已领"])
    result = checkin.run_cdp(item, False)
    assert result.startswith("今日已领，无需重复点击"), result
    assert "已发送互动消息" in result, "已领时仍应发消息（完整签到）"
    assert not any(c[:2] == ("click", "立即领取") for c in page.calls)


# --------------------------------------------------------------------------- #
# 回归测试：最终按钮已可见时仍必须点击（2026-11-27 静默失败事故）
# --------------------------------------------------------------------------- #
class FakeTwoStepPage:
    """模拟两级菜单：点菜单后最终按钮才出现；点菜单本身总是可点。"""

    def __init__(self, final_visible):
        self.final_visible = bool(final_visible)
        self.calls = []

    def wait_for_timeout(self, ms):
        pass

    def get_by_text(self, text, **kw):
        owner = self
        final = text == "立即领取"

        class Loc:
            @property
            def first(self):
                return self

            def wait_for(self, state=None, timeout=0):
                if final and not owner.final_visible:
                    raise Exception("not present")

            def click(self, **kw):
                owner.calls.append(text)
                # 点开菜单后，最终按钮才出现在页面上
                if not final:
                    owner.final_visible = True

        return Loc()


def test_open_and_click_still_clicks_final_button():
    """最终按钮已可见时：跳过菜单点击，但仍必须点击最终按钮。"""
    page = FakeTwoStepPage(True)
    checkin._open_and_click(page, ["积分福利社", "立即领取"])
    assert page.calls == ["立即领取"], "最终按钮被漏点，会导致静默失败"


def test_open_and_click_opens_menu_when_final_hidden():
    """最终按钮不可见时：正常点开菜单再点按钮。"""
    page = FakeTwoStepPage(False)
    checkin._open_and_click(page, ["积分福利社", "立即领取"])
    assert page.calls == ["积分福利社", "立即领取"]


def test_open_and_click_dispatch_method():
    """click_method=dispatch 时用 dispatch_event（豆包带动画页面的兜底）。"""

    class Page:
        def __init__(self):
            self.calls = []

        def wait_for_timeout(self, ms):
            pass

        def get_by_text(self, text, **kw):
            owner = self

            class Loc:
                @property
                def first(self):
                    return self

                def wait_for(self, state=None, timeout=0):
                    pass

                def dispatch_event(self, event_type, **kw):
                    owner.calls.append(("dispatch", text, event_type))

            return Loc()

    page = Page()
    checkin._open_and_click(page, ["立即签到"], click_method="dispatch")
    assert page.calls == [("dispatch", "立即签到", "click")]


# --------------------------------------------------------------------------- #
# absent 反向验证：领取按钮消失即视为已领取（豆包工作、WorkBuddy 轮播态）
# --------------------------------------------------------------------------- #
class _AbsLoc:
    def __init__(self, page, spec):
        self._page, self._spec = page, spec

    @property
    def first(self):
        return self

    def nth(self, i):
        return self

    def wait_for(self, state=None, timeout=0):
        if self._spec not in self._page.visible:
            raise Exception("not present")

    def is_visible(self, timeout=None):
        return self._spec in self._page.visible

    def click(self, timeout=None):
        self._page.visible.discard(self._spec)
        self._page.calls.append(("click", self._spec))


class FakeAbsentPage:
    def __init__(self, visible):
        self.visible = set(visible)
        self.calls = []

    def wait_for_timeout(self, ms):
        pass

    def get_by_text(self, text, **kw):
        return _AbsLoc(self, text)

    def locator(self, sel):
        return _AbsLoc(self, sel)

    def bring_to_front(self):
        pass


def _patch_cdp(monkeypatch, page):
    ctx = FakeContext()
    ctx.pages = [page]
    monkeypatch.setattr("playwright.sync_api.sync_playwright",
                        lambda: FakePlaywrightCdp(FakeCdpBrowser(ctx)))
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: True)


def test_absent_already_gone_skips_click(monkeypatch):
    """领取按钮已消失 = 今日已领，不再点击。"""
    page = FakeAbsentPage(set())
    _patch_cdp(monkeypatch, page)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"], chat=None)
    result = checkin.run_cdp(item, False)
    assert result == "今日已领（领取按钮已消失），无需重复点击"
    assert not any(c[:2] == ("click", "立即签到") for c in page.calls)


def test_absent_click_then_gone_verifies(monkeypatch):
    """点击后领取按钮消失 = 验证通过。"""
    page = FakeAbsentPage({"立即签到"})
    _patch_cdp(monkeypatch, page)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"], chat=None)
    result = checkin.run_cdp(item, False)
    assert result == "已点击并验证"
    assert ("click", "立即签到") in page.calls


def test_absent_still_present_after_click_raises(monkeypatch):
    """点击后领取按钮仍在 = 视为失败（防止静默假成功）。"""
    class _StayLoc(_AbsLoc):
        def click(self, timeout=None):
            self._page.calls.append(("click", self._spec))

    page = FakeAbsentPage({"立即签到"})
    page.get_by_text = lambda text, **kw: _StayLoc(page, text)
    _patch_cdp(monkeypatch, page)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"], chat=None)
    with pytest.raises(RuntimeError, match="仍然存在"):
        checkin.run_cdp(item, False)


def test_absent_precheck_waits_long_for_slow_render(monkeypatch):
    """回归：absent 前置判定必须等足够久（≥5s），避免页面晚渲染时误判已领。

    2026-12-02：WorkBuddy 更新 5.12.2 后侧栏晚渲染，1.5s 内没看到领取按钮
    就误判"已领"，实际一分没领。修复为等 8 秒（_present timeout 加长）。
    """
    page = FakeAbsentPage({"立即签到"})
    _patch_cdp(monkeypatch, page)
    recorded = {}

    def fake_present(pg, spec, timeout):
        recorded["timeout"] = timeout
        return True  # 元素在 → 不应判已领，继续点击

    monkeypatch.setattr(checkin, "_present", fake_present)
    monkeypatch.setattr(checkin, "_wait_absent", lambda *a, **k: True)
    monkeypatch.setattr(checkin, "_open_and_click", lambda *a, **k: None)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"], chat=None)
    result = checkin.run_cdp(item, False)
    assert result == "已点击并验证"
    assert recorded.get("timeout", 0) >= 5000, \
        f"absent 前置判定等待 {recorded.get('timeout')}ms，应 ≥5000ms 防误判"


def test_ready_wait_prevents_false_claim_on_slow_render(monkeypatch):
    """回归：界面晚渲染时，ready 等待先等"加载完成"再判定，避免 absent 误判已领。

    2026-12-04：WorkBuddy 升级 5.12.3 自重启后侧栏 8 秒内没渲染出圆点，
    absent 前置判定误判"已领"，实际没领。修复：配 ready（任一圆点）出现再判定。
    """
    page = FakeAbsentPage(set())  # 初始无任何元素（侧栏未渲染）
    _patch_cdp(monkeypatch, page)
    ready_seen = []
    calls = {"n": 0}
    clicked = []

    def fake_present(pg, spec, timeout):
        calls["n"] += 1
        if spec == "~.sidebar .dot":
            ready_seen.append(spec)
        return calls["n"] > 3  # 前几次未渲染；之后 ready/absent 元素都出现（未领）

    monkeypatch.setattr(checkin, "_present", fake_present)
    monkeypatch.setattr(checkin, "_wait_absent", lambda *a, **k: True)
    monkeypatch.setattr(checkin, "_open_and_click",
                        lambda *a, **k: clicked.append(1))
    monkeypatch.setattr(checkin.time, "sleep", lambda s: None)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"],
                ready=["~.sidebar .dot"], chat=None)
    result = checkin.run_cdp(item, False)
    assert ready_seen, "应先等待 ready 元素（侧栏加载完成信号）"
    assert clicked, "应点击领取，而不是误判已领"
    assert result == "已点击并验证"


def test_ready_timeout_does_not_false_claim(monkeypatch):
    """回归：ready 等不到（页面确实未加载）时，不把 absent 误判成"已领"。

    2026-12-11：WorkBuddy 升级 5.13.0 后冷启动侧栏超 25s 没渲染出圆点，
    absent 判定误判"已领"，实际没领（截图侧栏仍显示"立即领取"）。
    修复：ready 未满足则不信任 absent 判定，视为未领去点击。
    """
    page = FakeAbsentPage(set())  # 无任何元素 → 页面从未加载
    _patch_cdp(monkeypatch, page)
    clicked = []
    monkeypatch.setattr(checkin, "_present", lambda *a, **k: False)  # 永远未就绪
    monkeypatch.setattr(checkin, "_wait_absent", lambda *a, **k: True)
    monkeypatch.setattr(checkin, "_open_and_click",
                        lambda *a, **k: clicked.append(1))
    monkeypatch.setattr(checkin.time, "sleep", lambda s: None)
    item = dict(CDP_ITEM, steps=["立即领取"], done=[], absent=["立即领取"],
                ready=["~.sidebar .dot"], chat=None)
    result = checkin.run_cdp(item, False)
    assert clicked, "页面未加载完不应误判已领，应去点击"
    assert result != "今日已领（领取按钮已消失），无需重复点击", "不得误判已领"


def test_run_cdp_sends_chat_even_when_already_claimed(monkeypatch):
    """已领（absent 判定）时仍要发消息：完整签到=领取+发消息，30 天连签需每天发。"""
    class Page(FakeAbsentPage):
        def __init__(self):
            super().__init__(set())  # absent 元素消失 → 已领
            self.chat_calls = []

        def locator(self, sel):
            owner = self

            class Loc(_AbsLoc):
                def is_visible(self, timeout=None):
                    return True

                def click(self, timeout=None):
                    owner.chat_calls.append(("click", sel))

                def focus(self, timeout=None):
                    owner.chat_calls.append(("focus", sel))

                def press_sequentially(self, text, **kw):
                    owner.chat_calls.append(("type", sel, text))

                def press(self, key, **kw):
                    owner.chat_calls.append(("press", key))

            return Loc(self, sel)

    page = Page()
    _patch_cdp(monkeypatch, page)
    item = dict(CDP_ITEM, steps=["立即签到"], done=[], absent=["立即签到"],
                chat={"input": ["[contenteditable=\"true\"]"], "text": "每天打卡",
                      "submit": "Enter"})
    result = checkin.run_cdp(item, False)
    assert "已发送互动消息「每天打卡」" in result, "已领时仍应发消息"
    assert any(c[0] == "type" for c in page.chat_calls), "应实际输入消息"


# --------------------------------------------------------------------------- #
# _locator：CSS 选择器与 |last / |N 定位后缀
# --------------------------------------------------------------------------- #
class _IdxPage:
    def __init__(self):
        self.calls = []

    def get_by_text(self, text, **kw):
        owner = self

        class Loc:
            def nth(self, i):
                owner.calls.append(("nth", text, i))
                return self

            @property
            def last(self):
                owner.calls.append(("last", text))
                return self

        return Loc()

    def locator(self, sel):
        self.calls.append(("css", sel))

        class CssLoc:
            @property
            def first(self):
                return self

        return CssLoc()


def test_locator_parses_css_and_index_suffix():
    """~ 前缀走 CSS；|last 取末位；|2 取第 2 位。"""
    page = _IdxPage()
    checkin._locator(page, "~button.close")
    checkin._locator(page, "立即领取|last")
    checkin._locator(page, "立即领取|2")
    assert ("css", "button.close") in page.calls
    assert ("last", "立即领取") in page.calls
    assert ("nth", "立即领取", 1) in page.calls


def test_dismiss_clicks_overlay_and_ignores_missing():
    """dismiss 逐项尽力点击，找不到也不影响主流程。"""
    page = FakeAbsentPage({"马上体验"})
    checkin._dismiss(page, ["马上体验", "~.not-exist", "不存在的文案"])
    assert ("click", "马上体验") in page.calls


# --------------------------------------------------------------------------- #
# 通用化：自动探测路径、端口匹配、多站点选择、--list / --setup 向导
# --------------------------------------------------------------------------- #
def test_cdp_url_from_port_and_cdp_field():
    """CDP 地址：优先 port 数字，其次 cdp 完整 URL，最后默认。"""
    assert checkin._cdp_url({"port": 9223}) == "http://127.0.0.1:9223"
    assert checkin._cdp_url({"cdp": "http://127.0.0.1:9999"}) == "http://127.0.0.1:9999"
    assert checkin._cdp_url({}) == checkin.DEFAULT_CDP


def test_detect_app_finds_existing_file(tmp_path):
    """detect 按顺序探测，命中存在的文件即返回。"""
    app = tmp_path / "WorkBuddy.exe"
    app.write_bytes(b"MZ")
    item = {"detect": [str(tmp_path / "no.exe"), str(tmp_path / "WorkBuddy.exe")]}
    assert checkin._detect_app(item) == str(app)


def test_detect_app_glob_version_dir(tmp_path):
    """detect 支持 glob（版本目录通配）。"""
    vdir = tmp_path / "versions" / "5.12.2"
    vdir.mkdir(parents=True)
    app = vdir / "WorkBuddy-app.exe"
    app.write_bytes(b"MZ")
    item = {"detect": [str(tmp_path / "versions" / "*" / "WorkBuddy-app.exe")]}
    assert checkin._detect_app(item) == str(app)


def test_resolve_app_prefers_configured_app(tmp_path):
    """app 已配置且存在时优先，不再探测。"""
    real = tmp_path / "real.exe"
    real.write_bytes(b"MZ")
    item = {"app": str(real), "detect": [str(tmp_path / "no.exe")]}
    assert checkin._resolve_app(item) == str(real)


def test_resolve_app_detects_when_no_app(tmp_path):
    """app 为空时按 detect 探测。"""
    app = tmp_path / "app.exe"
    app.write_bytes(b"MZ")
    item = {"detect": [str(app)]}
    assert checkin._resolve_app(item) == str(app)


def test_site_multi_select(project, monkeypatch):
    """--site a,b 只跑选中的多个站点。"""
    tmp, state = project
    ran = []
    monkeypatch.setattr(checkin, "_run_site",
                        lambda item, interactive: ran.append(item["id"]) or "ok")
    set_argv(monkeypatch, "--site", "web1,win1")
    assert checkin.main() == 0
    assert ran == ["web1", "win1"]


def test_list_prints_sites(project, monkeypatch, capsys):
    """--list 列出所有站点，不执行领取。"""
    tmp, state = project
    set_argv(monkeypatch, "--list")
    assert checkin.main() == 0
    out = capsys.readouterr().out
    assert "web1" in out and "win1" in out


def test_setup_auto_detects_and_writes(tmp_path, monkeypatch):
    """--setup --auto：探测应用路径并写回 sites.json。"""
    app = tmp_path / "app.exe"
    app.write_bytes(b"MZ")
    sites = [{"id": "d", "name": "D", "type": "cdp", "port": 9223,
              "app": "", "detect": [str(app)]}]
    (tmp_path / "sites.json").write_text(json.dumps(sites), encoding="utf-8")
    state = tmp_path / ".runtime" / "state.json"
    monkeypatch.setattr(checkin, "ROOT", tmp_path)
    monkeypatch.setattr(checkin, "STATE", state)
    monkeypatch.setattr(checkin, "SITES", tmp_path / "sites.json")
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: True)
    monkeypatch.setattr(checkin, "_port_busy", lambda p: False)
    set_argv(monkeypatch, "--setup", "--auto")
    assert checkin.main() == 0
    data = json.loads((tmp_path / "sites.json").read_text(encoding="utf-8"))
    assert data[0]["app"] == str(app), "自动探测结果应写回 app"


def test_setup_prompts_for_missing_app(tmp_path, monkeypatch):
    """--setup：未探测到时提问，输入路径并写回。"""
    sites = [{"id": "d", "name": "D", "type": "cdp", "port": 9223,
              "app": "", "detect": [str(tmp_path / "no.exe")]}]
    (tmp_path / "sites.json").write_text(json.dumps(sites), encoding="utf-8")
    state = tmp_path / ".runtime" / "state.json"
    monkeypatch.setattr(checkin, "ROOT", tmp_path)
    monkeypatch.setattr(checkin, "STATE", state)
    monkeypatch.setattr(checkin, "SITES", tmp_path / "sites.json")
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: True)
    monkeypatch.setattr(checkin, "_port_busy", lambda p: False)
    monkeypatch.setattr("builtins.input",
                        lambda *a: str(tmp_path / "manual.exe"))
    set_argv(monkeypatch, "--setup")
    assert checkin.main() == 0
    data = json.loads((tmp_path / "sites.json").read_text(encoding="utf-8"))
    assert data[0]["app"] == str(tmp_path / "manual.exe"), "应写入手动输入的路径"


def test_ensure_cdp_reuses_live_cdp(monkeypatch):
    """CDP 已就绪直接复用，不启动、不改端口。"""
    monkeypatch.setattr(checkin, "_cdp_up",
                        lambda c: c == "http://127.0.0.1:9223")
    assert checkin._ensure_cdp({"port": 9223}) == "http://127.0.0.1:9223"


def test_ensure_cdp_uses_free_port_when_busy(monkeypatch):
    """端口被无关进程占用时自动顺延到空闲端口启动。"""
    launched = []
    monkeypatch.setattr(checkin, "_cdp_up",
                        lambda c: c == "http://127.0.0.1:9230")  # 仅新端口就绪
    monkeypatch.setattr(checkin, "_port_busy", lambda p: p == 9223)
    monkeypatch.setattr(checkin, "_free_port_from", lambda s: 9230)
    monkeypatch.setattr(checkin, "_resolve_app", lambda item: "D:\\app.exe")
    monkeypatch.setattr(checkin.subprocess, "Popen",
                        lambda args, **kw: launched.append(args))
    got = checkin._ensure_cdp({"port": 9223})
    assert got == "http://127.0.0.1:9230"
    assert launched[0][0] == "D:\\app.exe"
    assert "--remote-debugging-port=9230" in launched[0]


def test_ensure_cdp_errors_when_app_missing(monkeypatch):
    """桌面应用未配置且未探测到 → 报可操作错误。"""
    monkeypatch.setattr(checkin, "_cdp_up", lambda c: False)
    monkeypatch.setattr(checkin, "_port_busy", lambda p: False)
    monkeypatch.setattr(checkin, "_resolve_app", lambda item: None)
    with pytest.raises(RuntimeError, match="未找到应用"):
        checkin._ensure_cdp({"name": "X", "port": 9223})


def test_ensure_cdp_web_uses_chrome_persistent(monkeypatch):
    """网页站点（browser）用 Chrome 并带持久化登录配置。"""
    launched = []
    state = {"n": 0}

    def fake_up(c):
        state["n"] += 1
        return state["n"] > 1  # 首次检查未就绪，启动后循环里就绪

    monkeypatch.setattr(checkin, "_cdp_up", fake_up)
    monkeypatch.setattr(checkin, "_port_busy", lambda p: False)
    monkeypatch.setattr(checkin, "_detect_chrome", lambda: "C:\\chrome.exe")
    monkeypatch.setattr(checkin.subprocess, "Popen",
                        lambda args, **kw: launched.append(args))
    got = checkin._ensure_cdp({"port": 9222, "browser": True,
                               "url": "https://example.com"})
    assert got == "http://127.0.0.1:9222"
    assert launched[0][0] == "C:\\chrome.exe"
    assert any("--user-data-dir=" in a for a in launched[0]), "应带持久化 profile"


def test_ensure_cdp_restarts_when_running_without_port(monkeypatch):
    """应用已在运行但未带端口（如升级后自重启）→ 自动带端口重启。

    2026-12-04：WorkBuddy 升级 5.12.3 后自重启不带调试端口，签到连不上。
    修复：启动一次不生效且应用进程在跑时，强制结束并带端口重启。
    """
    launched = []
    calls = {"n": 0}

    def fake_up(c):
        calls["n"] += 1
        return calls["n"] > 35  # 首次启动等待始终未就绪；重启后就绪

    monkeypatch.setattr(checkin, "_cdp_up", fake_up)
    monkeypatch.setattr(checkin, "_port_busy", lambda p: False)
    monkeypatch.setattr(checkin, "_resolve_app", lambda item: "D:\\WorkBuddy.exe")
    monkeypatch.setattr(checkin, "_kill_app_processes", lambda app: True)
    monkeypatch.setattr(checkin.subprocess, "Popen",
                        lambda args, **kw: launched.append(args))
    monkeypatch.setattr(checkin.time, "sleep", lambda s: None)
    got = checkin._ensure_cdp({"name": "WB", "port": 9223})
    assert got == "http://127.0.0.1:9223"
    assert len(launched) == 2, "应启动两次：首次 + 带端口重启"
    assert "--remote-debugging-port=9223" in launched[1]


def test_kill_app_processes_uses_stem_and_app_variant(monkeypatch):
    """结束进程用应用名 + -app 变体（launcher 与真正 app 两种镜像）。"""
    ran = []
    monkeypatch.setattr(checkin.subprocess, "run",
                        lambda cmd, **kw: ran.append(cmd) or SimpleNamespace(returncode=0))
    assert checkin._kill_app_processes("D:\\WorkBuddy.exe") is True
    names = [c[2] for c in ran]
    assert "WorkBuddy.exe" in names and "WorkBuddy-app.exe" in names
