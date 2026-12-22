param([string]$Action = "")

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not $root) { $root = Split-Path -Parent $MyInvocation.MyCommand.Path }
$script = Join-Path $root 'main.pyw'

if (-not (Test-Path $script)) {
    Write-Host "找不到 main.pyw：$script" -ForegroundColor Red
    Read-Host '按回车退出'
    exit 1
}

$pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pyw) {
    $py = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if ($py) { $pyw = Join-Path (Split-Path $py) 'pythonw.exe' }
}
if (-not $pyw -or -not (Test-Path $pyw)) {
    Write-Host '未找到 pythonw.exe，请先安装 Python 3.9+ 并加入 PATH。' -ForegroundColor Red
    Read-Host '按回车退出'
    exit 1
}

$argList = "`"$script`""
if ($Action) { $argList = $argList + " --$Action" }

Start-Process -FilePath $pyw -ArgumentList $argList -WorkingDirectory $root -Verb RunAs
