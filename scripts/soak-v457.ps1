#requires -Version 5.1
<#
.SYNOPSIS
V4.5.7 后台稳定性测试（默认 60 分钟），记录 CPU/内存/线程/错误/恢复。

.DESCRIPTION
* 启动本地后端（可指定已迁移数据库副本与活动存档）；
* 每分钟调用后台同步 tick、状态、货币偏好、数据审计；
* 每 5 分钟记录一次进程 CPU/内存/线程；
* 结束时输出 JSON 汇总，明确 NOT_RUN 的小时档由调用方标注。

.PARAMETER Minutes
测试时长（分钟），默认 60。
#>
param(
    [int]$Minutes = 60,
    [int]$Port = 8011,
    [string]$DatabasePath = "",
    [string]$ActiveSave = "",
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$backend = Join-Path $repo "backend"
$python = "C:\Users\hukun\AppData\Local\Programs\Python\Python313\python.exe"
if (-not (Test-Path $python)) { $python = "python" }
if (-not $OutputPath) {
    $OutputPath = Join-Path $repo ("soak-v457-{0}.json" -f (Get-Date -Format "yyyyMMdd-HHmmss"))
}

if ($DatabasePath) {
    $env:SCOUTMIND_DATABASE_URL = "sqlite:///" + ($DatabasePath -replace "\\", "/")
}
if ($ActiveSave) { $env:SCOUTMIND_ACTIVE_SAVE = $ActiveSave }

$samples = New-Object System.Collections.ArrayList
$errors = New-Object System.Collections.ArrayList
$startedAt = Get-Date
$base = "http://127.0.0.1:$Port"

# 端口必须空闲，避免误测到其他项目已经在跑的服务。
if (Get-NetTCPConnection -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "端口 $Port 已被占用，拒绝启动稳定性测试"
}

$proc = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port" `
    -WorkingDirectory $backend -PassThru -WindowStyle Hidden

try {
    $healthy = $false
    for ($i = 0; $i -lt 90; $i++) {
        try {
            Invoke-RestMethod "$base/api/v1/health" -TimeoutSec 3 | Out-Null
            $healthy = $true
            break
        } catch { Start-Sleep -Seconds 2 }
    }
    if (-not $healthy) { throw "后端在 180 秒内未就绪" }
    $owner = (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1).OwningProcess
    if ($owner -and $owner -ne $proc.Id) {
        throw "端口 $Port 的监听进程($owner)不是本次启动的进程($($proc.Id))"
    }

    $logical = [Environment]::ProcessorCount
    $lastCpu = (Get-Process -Id $proc.Id).TotalProcessorTime.TotalSeconds
    $lastAt = Get-Date
    $endAt = $startedAt.AddMinutes($Minutes)
    $consecutiveErrors = 0
    $recoveries = 0
    $iteration = 0

    while ((Get-Date) -lt $endAt) {
        $iteration++
        $tickAt = Get-Date
        $element = [ordered]@{
            at = $tickAt.ToString("o")
            iteration = $iteration
            tick_ok = $false
            status_ok = $false
            currency_ok = $false
            audit_ok = $false
            tick_ms = $null
            status_ms = $null
            currency_ms = $null
            audit_ms = $null
            thread_count = $null
            working_set_mb = $null
            cpu_percent = $null
            error = $null
        }
        try {
            $sw = [Diagnostics.Stopwatch]::StartNew()
            Invoke-RestMethod "$base/api/v1/background-sync/tick" -Method Post -TimeoutSec 120 | Out-Null
            $sw.Stop(); $element.tick_ms = [math]::Round($sw.Elapsed.TotalMilliseconds, 1); $element.tick_ok = $true

            $sw = [Diagnostics.Stopwatch]::StartNew()
            Invoke-RestMethod "$base/api/v1/background-sync/status" -TimeoutSec 30 | Out-Null
            $sw.Stop(); $element.status_ms = [math]::Round($sw.Elapsed.TotalMilliseconds, 1); $element.status_ok = $true

            $sw = [Diagnostics.Stopwatch]::StartNew()
            Invoke-RestMethod "$base/api/v1/currency/fm27-preferences" -TimeoutSec 30 | Out-Null
            $sw.Stop(); $element.currency_ms = [math]::Round($sw.Elapsed.TotalMilliseconds, 1); $element.currency_ok = $true

            $sw = [Diagnostics.Stopwatch]::StartNew()
            Invoke-RestMethod "$base/api/v1/intelligence/audit" -TimeoutSec 60 | Out-Null
            $sw.Stop(); $element.audit_ms = [math]::Round($sw.Elapsed.TotalMilliseconds, 1); $element.audit_ok = $true
            $consecutiveErrors = 0
        } catch {
            $consecutiveErrors++
            $element.error = $_.Exception.Message
            if ($consecutiveErrors -eq 1) { $recoveries++ }
            [void]$errors.Add([ordered]@{ at = $tickAt.ToString("o"); message = $_.Exception.Message })
        }

        $now = Get-Date
        try {
            $p = Get-Process -Id $proc.Id
            $cpuNow = $p.TotalProcessorTime.TotalSeconds
            $elapsed = [math]::Max(0.001, ($now - $lastAt).TotalSeconds)
            $element.cpu_percent = [math]::Round((($cpuNow - $lastCpu) / $elapsed / $logical) * 100, 2)
            $lastCpu = $cpuNow; $lastAt = $now
            $element.thread_count = $p.Threads.Count
            $element.working_set_mb = [math]::Round($p.WorkingSet64 / 1MB, 1)
        } catch { }

        [void]$samples.Add($element)
        Start-Sleep -Seconds 60
    }

    $last = $samples[-1]
    $summary = [ordered]@{
        status = "PASS"
        started_at = $startedAt.ToString("o")
        finished_at = (Get-Date).ToString("o")
        duration_minutes = [math]::Round(((Get-Date) - $startedAt).TotalMinutes, 2)
        iterations = $samples.Count
        peak_cpu_percent = ($samples | Measure-Object cpu_percent -Maximum).Maximum
        peak_working_set_mb = ($samples | Measure-Object working_set_mb -Maximum).Maximum
        max_thread_count = ($samples | Measure-Object thread_count -Maximum).Maximum
        error_count = $errors.Count
        recovery_count = [math]::Max(0, $recoveries - 1)
        final_tick_ok = $last.tick_ok
        final_status_ok = $last.status_ok
        final_currency_ok = $last.currency_ok
        final_audit_ok = $last.audit_ok
        errors = $errors
        samples = $samples
    }
} catch {
    $summary = [ordered]@{
        status = "FAILED"
        started_at = $startedAt.ToString("o")
        finished_at = (Get-Date).ToString("o")
        duration_minutes = [math]::Round(((Get-Date) - $startedAt).TotalMinutes, 2)
        error = $_.Exception.Message
        errors = $errors
        samples = $samples
    }
} finally {
    try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch { }
    Get-Process -Name ScoutMindFM27 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $summary | ConvertTo-Json -Depth 6 | Set-Content $OutputPath -Encoding utf8
    Write-Host ("稳定性测试结束：{0}" -f $OutputPath)
    Write-Host ("state={0} iterations={1} errors={2} peak_cpu={3}% peak_mem={4}MB max_threads={5}" -f `
        $summary.status, $summary.iterations, $summary.error_count, $summary.peak_cpu_percent, $summary.peak_working_set_mb, $summary.max_thread_count)
}
