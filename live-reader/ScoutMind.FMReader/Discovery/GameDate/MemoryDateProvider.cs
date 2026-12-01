using System.Globalization;
using ScoutMind.FMReader.Engine;
using ScoutMind.FMReader.Probes;

namespace ScoutMind.FMReader.Discovery.GameDate;

/// <summary>
/// 路线 A：FM27 进程内存。
///
/// 该 Provider 只产出“候选”：<see cref="WorldDateResolver"/> 的“签名 + 最新日期 + 稳定复读”
/// 只能把误识别压到可接受范围，不能证明这就是世界时钟。候选必须在同一游戏会话内被
/// 独立来源（界面 OCR 或人工确认）核对后，才由 <see cref="GameDateProvider"/> 升级为 Verified。
/// </summary>
public sealed class MemoryDateProvider
{
    /// <summary>Provider 名称。</summary>
    public const string ProviderName = "memory";

    private readonly Func<WinMemorySource> _openMemory;
    private readonly TimeSpan _timeout;

    /// <summary>创建 Provider。</summary>
    /// <param name="openMemory">只读内存源工厂（测试可替换）。</param>
    /// <param name="timeout">扫描时间上限。</param>
    public MemoryDateProvider(Func<WinMemorySource>? openMemory = null, TimeSpan? timeout = null)
    {
        _openMemory = openMemory ?? WinMemorySource.Open;
        _timeout = timeout is { TotalSeconds: > 0 } ? timeout.Value : TimeSpan.FromSeconds(60);
    }

    /// <summary>读取内存候选。</summary>
    /// <param name="context">上下文。</param>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>候选与诊断。</returns>
    public Task<GameDateProbeOutcome> ReadAsync(GameDateContext context, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(context);
        if (context.ProcessId is null)
        {
            return Task.FromResult(GameDateProbeOutcome.Empty(ProviderName, "FM27 进程未运行：不读取内存日期。"));
        }

        return Task.Run(() => Read(context, cancellationToken), cancellationToken);
    }

    private GameDateProbeOutcome Read(GameDateContext context, CancellationToken cancellationToken)
    {
        var diagnostics = new List<string>();
        var observedAt = DateTimeOffset.UtcNow;
        WinMemorySource? memory = null;
        try
        {
            memory = _openMemory();
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
            timeout.CancelAfter(_timeout);
            var resolution = WorldDateResolver.Resolve(
                memory,
                context.MaxScanBytes <= 0 ? WorldDateLocator.DefaultMaxBytes : context.MaxScanBytes,
                timeout.Token);
            diagnostics.AddRange(resolution.Diagnostics);

            var candidates = new List<GameDateEvidence>();
            foreach (var candidate in resolution.Candidates)
            {
                if (!DateOnly.TryParseExact(candidate.Date, "yyyy-MM-dd", CultureInfo.InvariantCulture,
                        DateTimeStyles.None, out var date))
                {
                    continue;
                }

                candidates.Add(new GameDateEvidence(
                    date,
                    "memory_world_date",
                    "heuristic",
                    GameDateVerificationStatus.Candidate,
                    observedAt,
                    context.GameVersion,
                    $"结构签名命中；参考日期 {candidate.Reference}（间隔 {candidate.ReferenceGapDays} 天），" +
                    $"地址 0x{candidate.DateAddress:X}。候选未经界面核对。"));
            }

            if (resolution.Status == "ok" && candidates.Count > 0)
            {
                diagnostics.Add(
                    $"内存候选 {resolution.Date}（heuristic）：需要界面 OCR 或人工确认才能升级为 Verified。");
                return new GameDateProbeOutcome(ProviderName, null, candidates, diagnostics);
            }

            diagnostics.Add(resolution.Reason ?? $"内存日期状态：{resolution.Status}。");
            return new GameDateProbeOutcome(ProviderName, null, candidates, diagnostics);
        }
        catch (MemoryUnreadableException)
        {
            return GameDateProbeOutcome.Empty(ProviderName, "内存不可读（进程可能已退出）：不猜测日期。");
        }
        catch (OperationCanceledException) when (!cancellationToken.IsCancellationRequested)
        {
            return GameDateProbeOutcome.Empty(ProviderName,
                $"内存日期扫描超过 {_timeout.TotalSeconds:0} 秒，已停止；不猜测日期。");
        }
        finally
        {
            memory?.Dispose();
        }
    }
}
