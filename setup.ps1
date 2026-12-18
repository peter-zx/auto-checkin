<#
.SYNOPSIS
  universal-checkin 一键复刻脚本（通用版）。

.DESCRIPTION
  在任意 Windows 电脑上复刻"每天自动领积分 + 发消息"工具：
    1. 检测 Python / Chrome / 目标应用（交给 checkin.py 自动探测）
    2. 创建 venv 并安装依赖
    3. 运行 checkin.py --setup --auto：探测应用路径、分配空闲端口、写回 sites.json
    4. 按 sites.json 实际路径/端口配置 WorkBuddy/豆包开机自启动带调试端口（HKCU Run + .lnk）
    5. 注册两个计划任务（23:00 领取、23:40 复检）
    6. 跑 pytest 验证
  全程幂等：可重复运行。

.PARAMETER ProjectRoot
  项目根目录，默认本脚本所在目录。

.PARAMETER WorkBuddyExe
  WorkBuddy.exe 完整路径（可选）。提供则直接写入 sites.json，跳过自动探测。

.PARAMETER DoubaoExe
  DoubaoWork.exe 完整路径（可选）。提供则直接写入 sites.json，跳过自动探测。

.PARAMETER PythonCmd
  Python 启动命令，默认 "py"。

.PARAMETER SkipPorts
  跳过配置端口（自启动 + .lnk）。

.PARAMETER SkipTasks
  跳过注册计划任务。

.EXAMPLE
  .\setup.ps1                                    # 自动探测路径与端口
  .\setup.ps1 -WorkBuddyExe "D:\apps\WorkBuddy.exe" -DoubaoExe "E:\db\DoubaoWork.exe"
.EXAMPLE
  .\setup.ps1 -SkipTasks                         # 只建环境+端口，不注册任务
#>
param(
    [string]$ProjectRoot = (Split-Path -Parent $MyInvocation.MyCommand.Path),
    [string]$WorkBuddyExe,
    [string]$DoubaoExe,
    [string]$PythonCmd = "py",
    [switch]$SkipPorts,
    [switch]$SkipTasks
)

$ErrorActionPreference = "Stop"
function Info($m) { Write-Host "[INFO] $m" -ForegroundColor Cyan }
function Ok($m)   { Write-Host "[OK]   $m" -ForegroundColor Green }
function Warn($m) { Write-Host "[WARN] $m" -ForegroundColor Yellow }
function Err($m)  { Write-Host "[FAIL] $m" -ForegroundColor Red }

$sites = Join-Path $ProjectRoot "sites.json"
$pyExe = Join-Path $ProjectRoot ".venv\Scripts\python.exe"

Info "=== 项目根：$ProjectRoot ==="

# ---------- 1. 依赖检查 ----------
Info "检查 Python ..."
try { & $PythonCmd --version | Out-Null; Ok "Python 启动器可用：$PythonCmd" }
catch { Err "未找到 Python（$PythonCmd）。请安装 Python 3.13 后重试。"; throw }

# ---------- 2. venv + 依赖 ----------
if (-not (Test-Path $pyExe)) {
    Info "创建虚拟环境 .venv ..."
    & $PythonCmd -3.13 -m venv (Join-Path $ProjectRoot ".venv")
    if (-not (Test-Path $pyExe)) { & $PythonCmd -3 -m venv (Join-Path $ProjectRoot ".venv") }
    if (-not (Test-Path $pyExe)) { Err "venv 创建失败"; throw }
}
Ok "虚拟环境：$pyExe"

Info "安装依赖（官方源）..."
& $pyExe -m pip install --quiet --index-url https://pypi.org/simple -r (Join-Path $ProjectRoot "requirements.txt")
& $pyExe -m pip install --quiet --index-url https://pypi.org/simple -r (Join-Path $ProjectRoot "requirements-dev.txt")
Ok "依赖安装完成"

# ---------- 3. 探测路径/分配端口（委托 checkin.py，不硬编码）----------
if ($WorkBuddyExe -or $DoubaoExe) {
    Info "写入指定应用路径到 sites.json ..."
    $setSnip = Join-Path $env:TEMP "set_app_paths.py"
    @'
import json, sys
p, wb, db = sys.argv[1], sys.argv[2], sys.argv[3]
d = json.load(open(p, encoding="utf-8-sig"))
for s in d:
    if s.get("id") == "workbuddy" and wb:
        s["app"] = wb
    elif s.get("id") == "doubao" and db:
        s["app"] = db
json.dump(d, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
'@ | Out-File -FilePath $setSnip -Encoding utf8
    & $pyExe $setSnip $sites $WorkBuddyExe $DoubaoExe
    Remove-Item $setSnip -ErrorAction SilentlyContinue
    Ok "已写入指定路径"
}

Info "运行 checkin.py --setup --auto（探测应用路径 + 分配端口）..."
& $pyExe (Join-Path $ProjectRoot "src\checkin.py") --setup --auto
if ($LASTEXITCODE -ne 0) { Warn "--setup --auto 未完全通过；缺失的应用请运行 --setup 交互式补齐" }

# 从 sites.json 读回各站点实际 app + port（用于自启动配置）
Info "读取 sites.json 的实际应用路径与端口 ..."
$readSnip = Join-Path $env:TEMP "read_app_ports.py"
@'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8-sig"))
out = {}
for s in d:
    out[s.get("id")] = {"app": s.get("app", ""), "port": s.get("port"),
                        "launch_args": s.get("launch_args", [])}
print(json.dumps(out, ensure_ascii=False))
'@ | Out-File -FilePath $readSnip -Encoding utf8
$cfgJson = & $pyExe $readSnip $sites
Remove-Item $readSnip -ErrorAction SilentlyContinue
$cfg = $cfgJson | ConvertFrom-Json
$wbApp = $cfg.workbuddy.app; $wbPort = $cfg.workbuddy.port
$dbApp = $cfg.doubao.app;   $dbPort = $cfg.doubao.port
if (-not $wbApp) { Warn "workbuddy 未配置应用路径，跳过自启动（请运行 checkin.py --setup 补齐）" }
if (-not $dbApp) { Warn "doubao 未配置应用路径，跳过自启动（请运行 checkin.py --setup 补齐）" }

# ---------- 4. 配置端口（自启动 + 快捷方式）----------
if (-not $SkipPorts) {
    Info "配置 WorkBuddy/豆包启动带调试端口 ..."
    if ($wbApp) {
        Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "WorkBuddy" `
            -Value ('"' + $wbApp + '" --remote-debugging-port=' + $wbPort)
        Ok "HKCU Run：WorkBuddy 端口 $wbPort"
    }
    if ($dbApp) {
        $dbArgs = "--launch_from=auto_run --remote-debugging-port=$dbPort"
        Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "DoubaoWork" `
            -Value ('"' + $dbApp + '" ' + $dbArgs)
        Ok "HKCU Run：豆包 端口 $dbPort"
    }

    # 更新 .lnk 快捷方式（尽力而为）
    try {
        $ws = New-Object -ComObject WScript.Shell
        $lnks = @(
            "$env:USERPROFILE\Desktop\WorkBuddy.lnk",
            "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\WorkBuddy.lnk",
            "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\WorkBuddy.lnk",
            "$env:USERPROFILE\Desktop\DoubaoWork.lnk",
            "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\DoubaoWork.lnk"
        ) | Where-Object { Test-Path $_ }
        foreach ($lnk in $lnks) {
            $s = $ws.CreateShortcut($lnk)
            if ($lnk -match "WorkBuddy" -and $wbApp) { $s.Arguments = "--remote-debugging-port=$wbPort" }
            elseif ($lnk -match "Doubao" -and $dbApp) { $s.Arguments = "--launch_from=auto_run --remote-debugging-port=$dbPort" }
            $s.Save()
        }
        if ($lnks) { Ok "已更新 $($lnks.Count) 个 .lnk 快捷方式" } else { Warn "未找到 .lnk 快捷方式（可手动在目标后加参数）" }
    } catch { Warn "更新 .lnk 失败：$($_.Exception.Message)" }
}

# ---------- 5. 注册计划任务 ----------
if (-not $SkipTasks) {
    Info "注册计划任务 ..."
    $action  = New-ScheduledTaskAction -Execute $pyExe -Argument "src\checkin.py" -WorkingDirectory $ProjectRoot
    $trigger = New-ScheduledTaskTrigger -Daily -At 23:00
    $principal = New-ScheduledTaskPrincipal -UserId "$env:USERNAME" -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName "universal-checkin" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
    Ok "任务 universal-checkin（每天 23:00）"

    $action2  = New-ScheduledTaskAction -Execute $pyExe -Argument "src\checkin.py --recheck" -WorkingDirectory $ProjectRoot
    $trigger2 = New-ScheduledTaskTrigger -Daily -At 23:40
    Register-ScheduledTask -TaskName "universal-checkin-recheck" -Action $action2 -Trigger $trigger2 -Principal $principal -Settings $settings -Force | Out-Null
    Ok "任务 universal-checkin-recheck（每天 23:40 复检）"
}

# ---------- 6. 验证 ----------
Info "跑 pytest 验证 ..."
& $pyExe -m pytest (Join-Path $ProjectRoot "tests") -q
if ($LASTEXITCODE -ne 0) { Err "pytest 未全绿，请检查"; throw "pytest 失败" }
Ok "pytest 全绿"

# ---------- 摘要 ----------
Write-Host ""
Info "=== 复刻完成 ==="
Write-Host "  项目根     : $ProjectRoot"
Write-Host "  虚拟环境   : $pyExe"
Write-Host "  WorkBuddy  : $wbApp  (端口 $wbPort)"
Write-Host "  豆包       : $dbApp  (端口 $dbPort)"
Write-Host "  计划任务   : universal-checkin(23:00) + universal-checkin-recheck(23:40)"
if (-not $SkipPorts) { Write-Host "  自启动端口 : WorkBuddy=$wbPort 豆包=$dbPort" }
Write-Host ""
Write-Host "  用法："
Write-Host "    查看      : $pyExe src\checkin.py --list"
Write-Host "    配置向导  : $pyExe src\checkin.py --setup"
Write-Host "    手动全量  : $pyExe src\checkin.py"
Write-Host "    复检      : $pyExe src\checkin.py --recheck"
Write-Host "    单站      : $pyExe src\checkin.py --site workbuddy --force"
Write-Host "  首次使用前请手动登录一次各平台。详细见 PLATFORMS.md / REPLICATE.md"
