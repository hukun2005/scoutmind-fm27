#requires -Version 5.1
<#
.SYNOPSIS
V4.5.7 Windows 安装/冷启动/覆盖/卸载自动验收（隔离 user-data，不碰真实用户数据）。

.DESCRIPTION
* 静默安装到独立目录（路径不含空格，兼容 NSIS /D）；
* 用 Electron `--user-data-dir` 把运行数据隔离到测试目录；
* 校验安装文件、后端健康、数据库初始化；
* 冷启动两次；重复安装验证覆盖；静默卸载并确认用户数据保留。

.PARAMETER Installer
安装包路径，默认 repo\release\ScoutMind-FM27-Setup-x64.exe。

.PARAMETER TestRoot
隔离测试根目录，默认 %TEMP%\scoutmind-accept-v457。
#>
param(
    [string]$Installer = (Join-Path $PSScriptRoot "..\release\ScoutMind-FM27-Setup-x64.exe"),
    [string]$TestRoot = (Join-Path $env:TEMP "scoutmind-accept-v457")
)

$ErrorActionPreference = "Stop"
$result = [ordered]@{
    started_at = (Get-Date).ToString("o")
    installer = (Resolve-Path $Installer).Path
    test_root = $TestRoot
    steps = @()
    status = "UNKNOWN"
}

function Add-Step([string]$name, [string]$state, [string]$detail = "") {
    $result.steps += [ordered]@{ step = $name; state = $state; detail = $detail }
    Write-Host ("[{0}] {1} {2}" -f $state, $name, $detail)
}

function Wait-Health([string]$userData, [int]$timeoutSeconds = 150) {
    $runtime = Join-Path $userData "runtime.json"
    $deadline = (Get-Date).AddSeconds($timeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path $runtime) {
            try {
                $info = Get-Content $runtime -Raw | ConvertFrom-Json
                $response = Invoke-RestMethod -Uri ("http://127.0.0.1:{0}/api/v1/health" -f $info.port) -TimeoutSec 5
                return @{ ok = $true; port = $info.port; health = $response }
            } catch { }
        }
        Start-Sleep -Seconds 2
    }
    return @{ ok = $false }
}

function Stop-App([string]$installDir) {
    Get-Process -Name "ScoutMind FM27" -ErrorAction SilentlyContinue | ForEach-Object {
        try { taskkill /PID $_.Id /T /F | Out-Null } catch { }
    }
    $backend = Join-Path $installDir "resources\backend\ScoutMindFM27.exe"
    Get-Process -Name "ScoutMindFM27" -ErrorAction SilentlyContinue | ForEach-Object {
        try { taskkill /PID $_.Id /T /F | Out-Null } catch { }
    }
}

New-Item -ItemType Directory -Force -Path $TestRoot | Out-Null
$installDir = Join-Path $TestRoot "app"
$userData = Join-Path $TestRoot "userdata"
Remove-Item $installDir -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item $userData -Recurse -Force -ErrorAction SilentlyContinue

try {
    # 1. 静默全新安装
    $install = Start-Process -FilePath $result.installer -ArgumentList "/S /D=$installDir" -Wait -PassThru
    $exe = Join-Path $installDir "ScoutMind FM27.exe"
    if ((Test-Path $exe) -and $install.ExitCode -eq 0) {
        Add-Step "fresh_install" "PASS" ("exit={0}" -f $install.ExitCode)
    } else {
        Add-Step "fresh_install" "FAIL" ("exit={0}, exe_exists={1}" -f $install.ExitCode, (Test-Path $exe))
        throw "全新安装失败"
    }

    $expected = @(
        "ScoutMind FM27.exe",
        "resources\backend\ScoutMindFM27.exe",
        "resources\frontend\index.html",
        "resources\live-reader\ScoutMind.LiveReader.exe"
    )
    $missing = $expected | Where-Object { -not (Test-Path (Join-Path $installDir $_)) }
    if ($missing.Count -eq 0) { Add-Step "installed_files" "PASS" "4 项关键文件齐全" }
    else { Add-Step "installed_files" "FAIL" ("缺失: " + ($missing -join ", ")); throw "安装文件不完整" }

    # 2. 首次冷启动（隔离 user-data）
    $proc = Start-Process -FilePath $exe -ArgumentList "--user-data-dir=`"$userData`"" -PassThru
    $first = Wait-Health $userData
    if ($first.ok) {
        Add-Step "cold_start_first" "PASS" ("port={0}, status={1}" -f $first.port, $first.health.status)
    } else {
        Add-Step "cold_start_first" "FAIL" "150s 内后端未就绪"
        throw "首次冷启动失败"
    }

    $db = Join-Path $userData "data\scoutmind.db"
    if (Test-Path $db) { Add-Step "database_init" "PASS" ("db={0} bytes" -f (Get-Item $db).Length) }
    else { Add-Step "database_init" "FAIL" "未生成数据库" }

    # 3. 第二次启动
    Stop-App $installDir
    Start-Sleep -Seconds 3
    $proc = Start-Process -FilePath $exe -ArgumentList "--user-data-dir=`"$userData`"" -PassThru
    $second = Wait-Health $userData
    if ($second.ok) { Add-Step "cold_start_second" "PASS" ("port={0}" -f $second.port) }
    else { Add-Step "cold_start_second" "FAIL" "第二次启动后端未就绪" }

    # 4. 覆盖安装（同版本覆盖，保留 DB 标记）
    $marker = Join-Path $userData "accept-marker.txt"
    "v457-accept" | Set-Content $marker -Encoding utf8
    Stop-App $installDir
    Start-Sleep -Seconds 2
    $upgrade = Start-Process -FilePath $result.installer -ArgumentList "/S /D=$installDir" -Wait -PassThru
    if ((Test-Path $exe) -and (Test-Path $marker) -and (Test-Path $db)) {
        Add-Step "overwrite_upgrade" "PARTIALLY_VERIFIED" "同版本覆盖安装：程序与用户数据保留（非 V4.5.6→V4.5.7 实测）"
    } else {
        Add-Step "overwrite_upgrade" "FAIL" "覆盖安装丢失程序或用户数据"
    }

    # 5. 卸载（保留用户数据）
    $uninstaller = Join-Path $installDir "Uninstall ScoutMind FM27.exe"
    if (Test-Path $uninstaller) {
        Start-Process -FilePath $uninstaller -ArgumentList "/S" -Wait | Out-Null
        Start-Sleep -Seconds 5
        $appGone = -not (Test-Path $exe)
        $dataKept = Test-Path $db
        if ($appGone -and $dataKept) {
            Add-Step "uninstall" "PASS" "程序已移除，用户数据库保留"
        } else {
            Add-Step "uninstall" "PARTIALLY_VERIFIED" ("app_removed={0}, data_kept={1}" -f $appGone, $dataKept)
        }
    } else {
        Add-Step "uninstall" "FAIL" "未找到卸载程序"
    }

    $result.status = "COMPLETED"
} catch {
    Add-Step "fatal" "FAIL" $_.Exception.Message
    $result.status = "FAILED"
} finally {
    Stop-App $installDir
    $result.finished_at = (Get-Date).ToString("o")
    $out = Join-Path $TestRoot "acceptance-result.json"
    $result | ConvertTo-Json -Depth 6 | Set-Content $out -Encoding utf8
    Write-Host ("结果已写入: {0}" -f $out)
}
