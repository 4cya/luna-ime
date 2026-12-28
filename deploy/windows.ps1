<#
.SYNOPSIS
  把 shared/ 与 windows/ 部署到本机 Rime 用户目录（默认 %APPDATA%\Rime）。
  覆盖前把被覆盖的文件备份到 <目标>\luna-backup-<时间戳>。
.PARAMETER TargetRoot
  目标目录，默认 $env:APPDATA\Rime。
.PARAMETER WhatIf:$true
  演练模式，仅打印将复制的文件，不写入。
#>
[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$TargetRoot = (Join-Path $env:APPDATA "Rime")
)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format "yyyyMMddHHmmss"
$backup = Join-Path $TargetRoot "luna-backup-$stamp"
$planned = @()

function Add-Plan([string]$src, [string]$dst) {
    $script:planned += [pscustomobject]@{ Source = $src; Destination = $dst }
}

Get-ChildItem -Recurse -File (Join-Path $root "shared") | ForEach-Object {
    $rel = $_.FullName.Substring((Join-Path $root "shared").Length + 1)
    if ($rel -like "*.example") { $rel = $rel -replace "\.example$", "" }
    Add-Plan $_.FullName (Join-Path $TargetRoot $rel)
}
Get-ChildItem -Recurse -File (Join-Path $root "windows") | ForEach-Object {
    $rel = $_.FullName.Substring((Join-Path $root "windows").Length + 1)
    if ($rel -like "*.example") { $rel = $rel -replace "\.example$", "" }
    Add-Plan $_.FullName (Join-Path $TargetRoot $rel)
}

Write-Host "目标目录：$TargetRoot"
Write-Host "计划复制 $($planned.Count) 个文件："
$planned | Format-Table -AutoSize | Out-String | Write-Host

if ($WhatIfPreference) {
    Write-Host "演练模式：未写入任何文件。"
    return
}

foreach ($item in $planned) {
    $dir = Split-Path -Parent $item.Destination
    if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force $dir | Out-Null }
    if (Test-Path $item.Destination) {
        if (-not (Test-Path $backup)) { New-Item -ItemType Directory -Force $backup | Out-Null }
        Copy-Item $item.Destination (Join-Path $backup ([IO.Path]::GetFileName($item.Destination))) -Force
    }
    Copy-Item $item.Source $item.Destination -Force
}
Write-Host "部署完成。备份目录：$backup"
Write-Host "请在小狼毫菜单中重新部署后生效。"
