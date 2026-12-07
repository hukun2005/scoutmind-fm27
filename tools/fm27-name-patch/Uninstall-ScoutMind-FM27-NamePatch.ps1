[CmdletBinding(SupportsShouldProcess = $true)]
param()
$ErrorActionPreference = "Stop"
$ProductRoot = Join-Path $env:LOCALAPPDATA "ScoutMind\FM27NamePatch"; $ManifestPath = Join-Path $ProductRoot "install-manifest.json"
if (-not (Test-Path -LiteralPath $ManifestPath)) { throw "没有找到 ScoutMind 名称补丁安装记录。" }
$manifest = Get-Content -LiteralPath $ManifestPath -Raw | ConvertFrom-Json; $target = [string]$manifest.target_database; $backup = [string]$manifest.backup_database
if (-not (Test-Path -LiteralPath $backup)) { throw "原始数据库备份不存在，拒绝卸载：$backup" }
if (Get-Process -Name "fm" -ErrorAction SilentlyContinue) { throw "FM27 仍在运行，请退出游戏后卸载。" }
if (-not $PSCmdlet.ShouldProcess($target, "恢复安装补丁前的原始数据库")) { return }
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"; $patchedCopy = "$target.scoutmind-removed-$stamp"
if (Test-Path -LiteralPath $target) { Move-Item -LiteralPath $target -Destination $patchedCopy }
try { Copy-Item -LiteralPath $backup -Destination $target -Recurse; Remove-Item -LiteralPath $patchedCopy -Recurse -Force -ErrorAction SilentlyContinue; Remove-Item -LiteralPath $ManifestPath -Force; Write-Host "已恢复原始 FM27 数据库。备份保留在：$backup" -ForegroundColor Green }
catch { if (Test-Path -LiteralPath $target) { Remove-Item -LiteralPath $target -Recurse -Force }; if (Test-Path -LiteralPath $patchedCopy) { Move-Item -LiteralPath $patchedCopy -Destination $target }; throw }