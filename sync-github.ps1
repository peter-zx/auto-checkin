<#
.SYNOPSIS
  把 universal-checkin 当前模板同步到 GitHub 公开仓库（"批量同步"入口）。

.DESCRIPTION
  Codeup 的"公开"只有 组织/个人 两种，做不了全网匿名克隆；
  所以模板同步到 GitHub 公开仓库，用户免登录 clone。
  GitHub 上只放"单次干净快照"（1 个提交，无任何历史个人信息），
  每次有更新跑本脚本重新生成快照并强推，保证 GitHub 历史永远干净。

  依赖：git（Windows 10+ 自带）。需要 github 远程或 -RepoUrl。

.PARAMETER RepoUrl
  GitHub 仓库 URL，如 https://github.com/<you>/universal-checkin.git。
  缺省时用 git 的 github 远程（git remote -v 里带 origin 的除外）。

.PARAMETER Branch
  GitHub 推送的分支名，默认 main。

.PARAMETER ProjectDir
  项目根目录，默认脚本所在目录。

.EXAMPLE
  # 已配好 github 远程后，直接同步
  .\sync-github.ps1

.EXAMPLE
  # 指定仓库地址同步
  .\sync-github.ps1 -RepoUrl "https://github.com/<you>/universal-checkin.git"
#>
param(
  [string]$RepoUrl = "",
  [string]$Branch = "main",
  [string]$ProjectDir = $PSScriptRoot
)

$ErrorActionPreference = "Stop"
$env:PYTHONIOENCODING = "utf-8"

if (-not (Test-Path (Join-Path $ProjectDir ".git"))) {
  Write-Error "不是 git 仓库：$ProjectDir"
}

# 1) 解析 GitHub 仓库地址
if (-not $RepoUrl) {
  $gh = (git -C $ProjectDir remote get-url github 2>$null)
  if (-not $gh) { Write-Error "未指定 -RepoUrl，也没有 github 远程。先：git remote add github <你的GitHub仓库URL>" }
  $RepoUrl = $gh
}
Write-Host "GitHub 仓库: $RepoUrl" -ForegroundColor Cyan

# 2) 导出当前跟踪文件（无历史、不含 .runtime/.venv 等 gitignore 项）
#    用 checkout-index 直接导出 index 中的文件，避免 PowerShell 管道损坏二进制 tar
$tmp = Join-Path ([System.IO.Path]::GetTempPath()) "gh-snapshot-$(Get-Date -Format yyyyMMddHHmmss)"
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  Push-Location $ProjectDir
  git checkout-index -a -f --prefix="$tmp/"
  if ($LASTEXITCODE -ne 0) { throw "checkout-index 失败" }
  Pop-Location
} finally {
  Pop-Location -ErrorAction SilentlyContinue
}

# 2.5) 清洗模板里的"作者本机路径"（如 D:\aitoolwork\...），使公开模板通用
#     本地开发仍用完整 sites.json（含本机路径，探测更直接）；推 GitHub 时剔除。
$py = Join-Path $ProjectDir ".venv\Scripts\python.exe"
$sj = Join-Path $tmp "sites.json"
if ((Test-Path $py) -and (Test-Path $sj)) {
  & $py (Join-Path $ProjectDir "tools\sanitize_sites.py") $sj
  Write-Host "已清洗模板中的作者本机路径（detect 中的 D:\aitoolwork 等）" -ForegroundColor DarkCyan
}

# 3) 在新目录初始化为"单次提交"仓库并推送
try {
  Push-Location $tmp
  git init -b $Branch | Out-Null
  git add -A
  git -c user.name="universal-checkin" -c user.email="checkin@local" `
      commit -m "universal-checkin 公开模板快照 $(Get-Date -Format yyyy-MM-dd)（单次提交，无历史个人信息）" | Out-Null
  git remote add origin $RepoUrl
  Write-Host "推送 $Branch 到 GitHub（--force，覆盖远端）..." -ForegroundColor Yellow
  git push -f origin $Branch
  $pushCode = $LASTEXITCODE
  if ($pushCode -eq 0) {
    Write-Host "[OK] 同步完成：$RepoUrl ($Branch)" -ForegroundColor Green
  } else {
    Write-Host "[FAIL] 推送失败（exit=$pushCode）" -ForegroundColor Red
  }
  Pop-Location
} finally {
  Pop-Location -ErrorAction SilentlyContinue
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
exit $pushCode
