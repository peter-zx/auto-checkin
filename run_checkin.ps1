<#
.SYNOPSIS
  计划任务包装：运行 checkin.py 并把输出追加写日志（不改核心逻辑）。

.DESCRIPTION
  三个计划任务（09:00 早 / 23:00 晚 / 23:40 复检）都改走本脚本，
  每次运行把 stdout/stderr 追加到 .runtime\logs\checkin-YYYY-MM-DD.log，
  并以 checkin.py 的退出码退出，便于任务结果(LastTaskResult)与日志对应。
  依赖：项目 .venv。用法：run_checkin.ps1 [checkin.py 的任意参数]

.EXAMPLE
  .\run_checkin.ps1                 # 全部站点
  .\run_checkin.ps1 --recheck       # 复检补漏
  .\run_checkin.ps1 --site workbuddy,doubao
#>
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$ScriptArgs)

$ErrorActionPreference = "Continue"
$env:PYTHONIOENCODING = "utf-8"

$proj  = $PSScriptRoot
$py    = Join-Path $proj ".venv\Scripts\python.exe"
$core  = Join-Path $proj "src\checkin.py"
$logDir = Join-Path $proj ".runtime\logs"
$log   = Join-Path $logDir ("checkin-" + (Get-Date -Format "yyyy-MM-dd") + ".log")

if (-not (Test-Path $py))  { Write-Error "找不到 $py，先跑 setup.ps1 建 venv"; exit 97 }
if (-not (Test-Path $core)){ Write-Error "找不到 $core"; exit 97 }
if (-not (Test-Path $logDir)){ New-Item -ItemType Directory -Path $logDir -Force | Out-Null }

$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
$line  = "[$stamp] run: checkin.py $($ScriptArgs -join ' ')"
Write-Host $line
Add-Content -Path $log -Value $line -Encoding UTF8

# 运行并双写（控制台 + 日志），保留退出码
& $py $core @ScriptArgs 2>&1 | ForEach-Object {
  Write-Host $_
  Add-Content -Path $log -Value $_ -Encoding UTF8
}
$code = $LASTEXITCODE

$end = "[$stamp] exit=$code"
Write-Host $end
Add-Content -Path $log -Value $end -Encoding UTF8
exit $code
