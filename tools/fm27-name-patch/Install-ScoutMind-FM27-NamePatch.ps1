[CmdletBinding(SupportsShouldProcess = $true)]
param([string]$GamePath, [Parameter(Mandatory = $true)][string]$PatchRoot, [string]$DatabaseVersion = "2700")
$ErrorActionPreference = "Stop"
$ProductRoot = Join-Path $env:LOCALAPPDATA "ScoutMind\FM27NamePatch"
$BackupRoot = Join-Path $ProductRoot "backups"
$ManifestPath = Join-Path $ProductRoot "install-manifest.json"
function Resolve-GamePath {
    param([string]$RequestedPath)
    if ($RequestedPath) { return (Resolve-Path -LiteralPath $RequestedPath).Path }
    $pf86 = [Environment]::GetFolderPath("ProgramFilesX86"); $pf = [Environment]::GetFolderPath("ProgramFiles")
    $candidates = @((Join-Path $pf86 "Steam\steamapps\common\Football Manager 27"),(Join-Path $pf "Steam\steamapps\common\Football Manager 27"),(Join-Path $pf86 "Epic Games\FootballManager27"),(Join-Path $pf "Epic Games\FootballManager27")) | Where-Object { Test-Path -LiteralPath (Join-Path $_ "shared\data\database\db") }
    $steamKey = "HKLM:\SOFTWARE\WOW6432Node\Valve\Steam"
    if (Test-Path $steamKey) { $steamRoot = (Get-ItemProperty -Path $steamKey -Name InstallPath -ErrorAction SilentlyContinue).InstallPath; if ($steamRoot) { $candidate = Join-Path $steamRoot "steamapps\common\Football Manager 27"; if (Test-Path -LiteralPath (Join-Path $candidate "shared\data\database\db")) { $candidates += $candidate } } }
    $unique = @($candidates | Select-Object -Unique)
    if ($unique.Count -eq 1) { return $unique[0] }; if ($unique.Count -gt 1) { throw "检测到多个 FM27 安装目录，请使用 -GamePath 明确指定。" }; throw "未能自动定位 FM27，请使用 -GamePath 指向游戏根目录。"
}
if (Get-Process -Name "fm" -ErrorAction SilentlyContinue) { throw "FM27 仍在运行，请完全退出游戏后安装。" }
$resolvedGame = Resolve-GamePath -RequestedPath $GamePath; $resolvedPatch = (Resolve-Path -LiteralPath $PatchRoot).Path
$sourceDb = Join-Path $resolvedPatch $DatabaseVersion
foreach ($folder in @("lnc", "dbc", "edt")) { if (-not (Test-Path -LiteralPath (Join-Path $sourceDb $folder))) { throw "补丁目录缺少 $DatabaseVersion\$folder。请核对补丁包结构。" } }
$sourceFiles = @(Get-ChildItem -LiteralPath $sourceDb -Recurse -File); if ($sourceFiles.Count -lt 1) { throw "补丁目录没有文件，拒绝安装。" }
$dbRoot = Join-Path $resolvedGame "shared\data\database\db"; $targetDb = Join-Path $dbRoot $DatabaseVersion
if (-not (Test-Path -LiteralPath $targetDb)) { throw "目标数据库目录不存在：$targetDb" }; if (Test-Path -LiteralPath $ManifestPath) { throw "已有安装记录，请先运行卸载脚本恢复原版。" }
$timestamp = Get-Date -Format "yyyyMMdd-HHmmss"; New-Item -ItemType Directory -Force -Path $BackupRoot | Out-Null
$backupDb = Join-Path $BackupRoot "$DatabaseVersion-$timestamp"; $stageDb = Join-Path $dbRoot "$DatabaseVersion.scoutmind-staging-$timestamp"; $rollbackDb = Join-Path $dbRoot "$DatabaseVersion.scoutmind-rollback-$timestamp"
if (-not $PSCmdlet.ShouldProcess($targetDb, "备份原数据库并合并名称补丁文件")) { return }
try {
    Copy-Item -LiteralPath $targetDb -Destination $backupDb -Recurse
    Copy-Item -LiteralPath $targetDb -Destination $stageDb -Recurse
    foreach ($file in $sourceFiles) { $relative = $file.FullName.Substring($sourceDb.TrimEnd([IO.Path]::DirectorySeparatorChar).Length).TrimStart([IO.Path]::DirectorySeparatorChar); $dest = Join-Path $stageDb $relative; $destDir = Split-Path -Parent $dest; New-Item -ItemType Directory -Force -Path $destDir | Out-Null; Copy-Item -LiteralPath $file.FullName -Destination $dest -Force }
    Move-Item -LiteralPath $targetDb -Destination $rollbackDb
    try { Move-Item -LiteralPath $stageDb -Destination $targetDb } catch { if (Test-Path -LiteralPath $targetDb) { Remove-Item -LiteralPath $targetDb -Recurse -Force }; Move-Item -LiteralPath $rollbackDb -Destination $targetDb; throw }
    Remove-Item -LiteralPath $rollbackDb -Recurse -Force
    $manifest = [ordered]@{ installed_at=(Get-Date).ToString("o"); game_path=$resolvedGame; database_version=$DatabaseVersion; target_database=$targetDb; backup_database=$backupDb; patch_source=$resolvedPatch; patch_file_count=$sourceFiles.Count; save_compatibility="NEW_SAVE_RECOMMENDED" }
    New-Item -ItemType Directory -Force -Path $ProductRoot | Out-Null; $manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $ManifestPath -Encoding UTF8
    Write-Host "名称补丁安装完成。原始数据库备份：$backupDb" -ForegroundColor Green; Write-Host "请创建新存档验证。现有存档文件未被修改。"
} catch { if (Test-Path -LiteralPath $stageDb) { Remove-Item -LiteralPath $stageDb -Recurse -Force }; throw }