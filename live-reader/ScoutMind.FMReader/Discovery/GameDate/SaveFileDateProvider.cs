namespace ScoutMind.FMReader.Discovery.GameDate;

/// <summary>
/// 路线 C：存档文件中的游戏日期。
///
/// 研究结论（见 <c>docs/audit/V4.3.6_SAVE_DATE_RESEARCH.md</c>）：FM27 生涯存档是自定义
/// 压缩容器，当前没有经过交叉验证的“游戏世界日期”字段。按照任务书要求，未验证字段
/// 不得作为正式数据来源，因此该 Provider 永远只报告 <see cref="GameDateVerificationStatus.Unavailable"/>，
/// 并明确写出原因，绝不猜测某个二进制字段是日期。
/// </summary>
public sealed class SaveFileDateProvider
{
    /// <summary>Provider 名称。</summary>
    public const string ProviderName = "save_file";

    /// <summary>研究状态。</summary>
    public const string ResearchStatus = "save_date_field_not_verified";

    /// <summary>读取存档日期（当前恒为不可用，保留接口以便研究完成后接入）。</summary>
    /// <param name="context">上下文。</param>
    /// <param name="cancellationToken">取消令牌。</param>
    /// <returns>不可用结果。</returns>
    public Task<GameDateProbeOutcome> ReadAsync(GameDateContext context, CancellationToken cancellationToken)
    {
        cancellationToken.ThrowIfCancellationRequested();
        var outcome = new GameDateProbeOutcome(
            ProviderName,
            null,
            Array.Empty<GameDateEvidence>(),
            new[]
            {
                "存档内游戏日期字段尚未经过交叉验证（" + ResearchStatus + "）：不作为日期来源。",
                "已确认存档是自定义压缩容器，不能按“某个 u32 像日期”就当成游戏日期。",
            });
        return Task.FromResult(outcome);
    }
}
