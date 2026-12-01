using System.Globalization;

namespace ScoutMind.FMReader.Discovery.GameDate;

/// <summary>
/// 多来源游戏日期融合（任务书 5.4）。
///
/// 来源与优先级：
/// 1. 内存候选只有在同一会话内被独立来源（界面 OCR 或人工确认）核对通过后才算 Verified；
/// 2. 连续三次一致的游戏界面 OCR；
/// 3. 人工确认的界面日期；
/// 4. 存档日期：当前未验证，只报告不可用。
///
/// 任何两个“已验证”来源给出不同日期时，不自动选择，返回
/// <see cref="GameDateResolution.StatusConflict"/>（<c>DATE_SOURCE_CONFLICT</c>）。
/// 未验证候选（例如内存启发式命中）永远不参与冲突判定，也不会被写进正式字段。
/// </summary>
public sealed class GameDateProvider
{
    private readonly MemoryDateProvider _memory;
    private readonly ScreenDateProvider _screen;
    private readonly SaveFileDateProvider _saveFile;

    /// <summary>创建融合器。</summary>
    /// <param name="memory">内存 Provider。</param>
    /// <param name="screen">界面 OCR Provider。</param>
    /// <param name="saveFile">存档 Provider。</param>
    public GameDateProvider(
        MemoryDateProvider? memory = null,
        ScreenDateProvider? screen = null,
        SaveFileDateProvider? saveFile = null)
    {
        _memory = memory ?? new MemoryDateProvider();
        _screen = screen ?? new ScreenDateProvider(null, "界面 OCR 未初始化。");
        _saveFile = saveFile ?? new SaveFileDateProvider();
    }

    /// <summary>为真实进程创建融合器。</summary>
    /// <param name="context">上下文。</param>
    /// <returns>融合器。</returns>
    public static GameDateProvider ForProcess(GameDateContext context) =>
        new(new MemoryDateProvider(), ScreenDateProvider.ForProcess(context.ProcessId), new SaveFileDateProvider());

    /// <summary>解析游戏日期。</summary>
    /// <param name="context">上下文。</param>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>融合结果。</returns>
    public async Task<GameDateResolution> ResolveAsync(GameDateContext context, CancellationToken cancellationToken)
    {
        ArgumentNullException.ThrowIfNull(context);
        var observedAt = DateTimeOffset.UtcNow;
        var diagnostics = new List<string>();
        var candidates = new List<GameDateEvidence>();
        var verified = new List<GameDateEvidence>();

        if (context.ProcessId is null)
        {
            diagnostics.Add("FM27 进程未运行：不解析游戏日期。");
            return GameDateResolution.Unavailable(
                observedAt, context.GameVersion, candidates, GameDateResolution.StatusUnavailable, diagnostics);
        }

        // 界面 OCR 先读，保持对当前可见界面的最短延迟；它只读像素，不修改游戏。
        var screen = await _screen.ReadAsync(context, cancellationToken).ConfigureAwait(false);
        diagnostics.AddRange(screen.Diagnostics);
        candidates.AddRange(screen.Candidates);
        if (screen.Verified is not null)
        {
            verified.Add(screen.Verified);
        }

        var saveFile = await _saveFile.ReadAsync(context, cancellationToken).ConfigureAwait(false);
        diagnostics.AddRange(saveFile.Diagnostics);
        candidates.AddRange(saveFile.Candidates);

        if (context.OperatorVisibleDate is { } operatorDate)
        {
            var evidence = new GameDateEvidence(
                operatorDate,
                "operator_visible_date",
                "operator_confirmed",
                GameDateVerificationStatus.Verified,
                observedAt,
                context.GameVersion,
                "操作者确认的游戏界面日期。");
            verified.Add(evidence);
            candidates.Add(evidence);
        }

        var memory = context.EnableMemoryScan
            ? await _memory.ReadAsync(context, cancellationToken).ConfigureAwait(false)
            : GameDateProbeOutcome.Empty(MemoryDateProvider.ProviderName, "本次未启用内存日期扫描。");
        diagnostics.AddRange(memory.Diagnostics);
        candidates.AddRange(memory.Candidates);

        // 内存候选只有与已验证来源同一天时，才升级为“本会话交叉核对通过”。
        if (verified.Count > 0)
        {
            var verifiedDates = verified.Select(item => item.Date).Distinct().ToList();
            if (verifiedDates.Count == 1)
            {
                var confirmed = verifiedDates[0];
                foreach (var candidate in memory.Candidates.Where(item => item.Date == confirmed))
                {
                    var crossChecked = new GameDateEvidence(
                        candidate.Date,
                        "memory_world_date_cross_checked",
                        "session_cross_checked",
                        GameDateVerificationStatus.Verified,
                        observedAt,
                        context.GameVersion,
                        "内存候选与独立来源在同一游戏会话内给出同一天：" + candidate.Detail);
                    verified.Add(crossChecked);
                    candidates.Add(crossChecked);
                    diagnostics.Add($"内存候选 {crossChecked.IsoDate} 已通过本会话独立来源交叉核对。");
                }

                foreach (var candidate in memory.Candidates.Where(item => item.Date != confirmed))
                {
                    diagnostics.Add(
                        $"内存候选 {candidate.IsoDate} 与已验证日期 {confirmed.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)} 不一致：" +
                        "该候选不是世界时钟，已排除。");
                }
            }
        }

        if (verified.Count == 0)
        {
            diagnostics.Add("没有任何来源完成验证：游戏日期保持未验证（不得用赛程日期或系统时间代替）。");
            return GameDateResolution.Unavailable(
                observedAt, context.GameVersion, candidates, GameDateResolution.StatusUnavailable, diagnostics);
        }

        var distinctVerified = verified.Select(item => item.Date).Distinct().OrderBy(item => item).ToList();
        if (distinctVerified.Count > 1)
        {
            var texts = distinctVerified
                .Select(item => item.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture))
                .ToList();
            diagnostics.Add("来源冲突（DATE_SOURCE_CONFLICT）：" + string.Join(" / ", texts) + "；不自动选择。");
            return new GameDateResolution(
                null,
                "conflict",
                "conflict",
                GameDateVerificationStatus.Conflict,
                observedAt,
                context.GameVersion,
                candidates,
                texts,
                GameDateResolution.StatusConflict,
                diagnostics);
        }

        var selected = SelectPreferred(verified);
        diagnostics.Add($"游戏日期采用 {selected.IsoDate}（来源 {selected.Source}，{selected.Confidence}）。");
        return new GameDateResolution(
            selected.Date,
            selected.Source,
            selected.Confidence,
            GameDateVerificationStatus.Verified,
            observedAt,
            context.GameVersion,
            candidates,
            Array.Empty<string>(),
            GameDateResolution.StatusVerified,
            diagnostics);
    }

    private static GameDateEvidence SelectPreferred(IReadOnlyList<GameDateEvidence> verified)
    {
        // 优先级：内存交叉核对 > 界面 OCR > 人工确认。
        var order = new[]
        {
            "memory_world_date_cross_checked",
            "screen_ocr",
            "operator_visible_date",
        };
        foreach (var source in order)
        {
            var match = verified.FirstOrDefault(item => item.Source == source);
            if (match is not null)
            {
                return match;
            }
        }

        return verified[0];
    }
}
