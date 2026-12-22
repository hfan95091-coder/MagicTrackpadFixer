# ============================================================
#  Magic Trackpad 连接助手 - 单用户安装脚本
#  不需要管理员权限；程序自身在启动时请求提权
#  用法: powershell -ExecutionPolicy Bypass -File install.ps1
# ============================================================
param(
    [string]$ExePath = ""
)

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$proj = Split-Path -Parent $here

if (-not $ExePath) {
    foreach ($cand in @(
        (Join-Path $proj "dist\MagicTrackpadFixer.exe"),
        (Join-Path $here "MagicTrackpadFixer.exe")
    )) {
        if (Test-Path $cand) { $ExePath = $cand; break }
    }
}

if (-not $ExePath -or -not (Test-Path $ExePath)) {
    Write-Host "找不到 MagicTrackpadFixer.exe，请先运行 build.py 打包。" -ForegroundColor Red
    exit 1
}

$exeSize = [math]::Round((Get-Item $ExePath).Length / 1MB, 1)
Write-Host "源文件: $ExePath ($exeSize MB)" -ForegroundColor Gray

$dst      = Join-Path $env:LOCALAPPDATA "Programs\MagicTrackpadFixer"
$exeDst   = Join-Path $dst "MagicTrackpadFixer.exe"
$uninst   = Join-Path $dst "卸载.bat"
$programs = [Environment]::GetFolderPath("Programs")
if (-not $programs) { $programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs" }
$desktop  = [Environment]::GetFolderPath("Desktop")
if (-not $desktop) { $desktop = Join-Path $env:USERPROFILE "Desktop" }
$startLnk = Join-Path $programs "Magic Trackpad Fixer.exe"
$deskLnk  = Join-Path $desktop "Magic Trackpad 连接助手.exe"
$regKey   = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\MagicTrackpadFixer"

# ---- 1. 复制程序本体 ----
New-Item -ItemType Directory -Force -Path $dst | Out-Null

# 旧版本若在运行会锁住 exe。它通常是以管理员身份启动的，
# 非提权的本脚本停不掉它，所以改用「改名让位」：Windows 允许重命名正在运行的文件。
try {
    Copy-Item -Path $ExePath -Destination $exeDst -Force -ErrorAction Stop
    Write-Host "[1/5] 程序已复制到 $dst"
} catch {
    $bak = "$exeDst.old"
    if (Test-Path $bak) { Remove-Item $bak -Force -ErrorAction SilentlyContinue }
    try {
        Rename-Item -Path $exeDst -NewName (Split-Path $bak -Leaf) -Force -ErrorAction Stop
        Copy-Item -Path $ExePath -Destination $exeDst -Force
        Write-Host "[1/5] 旧版本正在运行，已让位并写入新版本" -ForegroundColor Yellow
        Write-Host "      关闭正在运行的那个窗口后，旧文件会被自动清理。" -ForegroundColor DarkGray
    } catch {
        Write-Host "[1/5] 无法替换程序文件：$($_.Exception.Message)" -ForegroundColor Red
        Write-Host "      请先退出正在运行的 Magic Trackpad 连接助手再重试。" -ForegroundColor Yellow
        exit 1
    }
}

# ---- 2. 卸载脚本 ----
Copy-Item -Path (Join-Path $here "卸载.bat") -Destination $uninst -Force
Write-Host "[2/5] 卸载脚本已就位"

# ---- 3/4. 快捷入口 ----
# 用硬链接而不是副本，不额外占 20 MB。
# 覆盖安装时程序文件是原地改写、inode 不变，旧硬链接依然有效，
# 所以先比对大小：一致就直接跳过，不做多余的删除动作。
function New-Entry([string]$Path, [string]$Target) {
    $dir = Split-Path -Parent $Path
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    if (Test-Path $Path) {
        if ((Get-Item $Path).Length -eq (Get-Item $Target).Length) {
            return "已是最新"
        }
        try {
            Remove-Item $Path -Force -ErrorAction Stop
        } catch {
            return "仍指向旧版本，重装可修复"
        }
    }
    try {
        New-Item -ItemType HardLink -Path $Path -Target $Target -ErrorAction Stop | Out-Null
        return "硬链接"
    } catch {
        try {
            Copy-Item -Path $Target -Destination $Path -Force -ErrorAction Stop
            return "副本"
        } catch {
            return "创建失败"
        }
    }
}

$kind1 = New-Entry $startLnk $exeDst
Write-Host "[3/5] 开始菜单项已创建（$kind1）"
$kind2 = New-Entry $deskLnk $exeDst
Write-Host "[4/5] 桌面入口已创建（$kind2）"

# ---- 5. 添加到「设置 - 应用」----
if (-not (Test-Path $regKey)) { New-Item -Path $regKey -Force | Out-Null }
$props = @{
    DisplayName     = "Magic Trackpad 连接助手"
    DisplayVersion  = "1.1.0"
    Publisher       = "本地构建"
    DisplayIcon     = $exeDst
    InstallLocation = $dst
    UninstallString = "`"$uninst`""
    NoModify        = 1
    NoRepair        = 1
}
foreach ($k in $props.Keys) {
    $type = if ($props[$k] -is [int]) { "DWord" } else { "String" }
    New-ItemProperty -Path $regKey -Name $k -Value $props[$k] -PropertyType $type -Force | Out-Null
}
Write-Host "[5/5] 已注册到「设置 - 应用」"

# ---- 自检 ----
Write-Host ""
Write-Host "安装完成，自检结果:" -ForegroundColor Green
$checks = @(
    @{ Name = "程序文件"; Path = $exeDst },
    @{ Name = "卸载脚本"; Path = $uninst },
    @{ Name = "开始菜单"; Path = $startLnk },
    @{ Name = "桌面入口"; Path = $deskLnk }
)
$ok = $true
foreach ($c in $checks) {
    if (Test-Path $c.Path) {
        Write-Host ("  OK   " + $c.Name) -ForegroundColor Green
    } else {
        Write-Host ("  缺失 " + $c.Name) -ForegroundColor Red
        $ok = $false
    }
}
if (Test-Path $regKey) {
    $name = (Get-ItemProperty -Path $regKey).DisplayName
    Write-Host ("  OK   应用列表: " + $name) -ForegroundColor Green
} else {
    Write-Host "  缺失 应用列表注册" -ForegroundColor Red
    $ok = $false
}

# 旧文件如果已经不被占用，顺手删掉
$oldFile = "$exeDst.old"
if (Test-Path $oldFile) {
    try {
        Remove-Item $oldFile -Force -ErrorAction Stop
        Write-Host "  OK   旧版本文件已清理" -ForegroundColor Green
    } catch {
        Write-Host "  提示 旧版本文件仍被占用，退出程序后会自动消失" -ForegroundColor Yellow
    }
}

Write-Host ""
if ($ok) {
    Write-Host "可以从开始菜单或桌面搜索「Magic Trackpad」启动。" -ForegroundColor Cyan
} else {
    Write-Host "部分步骤失败，请检查上面的输出。" -ForegroundColor Yellow
}
