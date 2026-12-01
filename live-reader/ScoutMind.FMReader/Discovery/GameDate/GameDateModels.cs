using System.Globalization;

namespace ScoutMind.FMReader.Discovery.GameDate;

/// <summary>
/// 游戏日期的来源。来源只描述“这条日期从哪来”，不表达可信度；可信度由
/// <see cref="GameDateVerificationStatus"/> 单独表达。
/// </summary>
public enum GameDateSourceKind
{
    /// <summary>没有日期。</summary>
    None,

    /// <summary>FM27 进程内存结构。</summary>
    Memory,

    /// <summary>FM27 游戏界面 OCR。</summary>
    ScreenOcr,

    /// <summary>FM27 存档文件。</summary>
    SaveFile,

    /// <summary>人工确认的游戏界面日期。</summary>
    Operator,

    /// <summary>多个来源交叉核对。</summary>
    CrossChecked,
}

/// <summary>日期条目的验证状态。只有 <see cref="Verified"/> 才允许写入正式的游戏日期字段。</summary>
public enum GameDateVerificationStatus
{
    /// <summary>没有可用的日期。</summary>
    Unavailable,

    /// <summary>只是候选，不能作为游戏日期。</summary>
    Candidate,

    /// <summary>已由独立来源交叉核对通过。</summary>
    Verified,

    /// <summary>多个来源给出互相冲突的日期，必须停下等待重新验证。</summary>
    Conflict,
}

/// <summary>
/// 单条日期证据。日期使用纯 <see cref="DateOnly"/>：不含时间、不做时区换算。
/// <see cref="ObservedAt"/> 是现实世界的观测时间（UTC），与游戏日期严格分离。
/// </summary>
/// <param name="Date">游戏日期（纯日期）。</param>
/// <param name="Source">来源标记，例如 <c>memory_world_date</c> / <c>screen_ocr</c>。</param>
/// <param name="Confidence">可信度标记，例如 <c>heuristic</c> / <c>screen_ocr_consistent</c>。</param>
/// <param name="Status">验证状态。</param>
/// <param name="ObservedAt">观测时间（UTC）。</param>
/// <param name="GameVersion">游戏构建号。</param>
/// <param name="Detail">证据说明；不得包含猜测。</param>
public sealed record GameDateEvidence(
    DateOnly Date,
    string Source,
    string Confidence,
    GameDateVerificationStatus Status,
    DateTimeOffset ObservedAt,
    string? GameVersion,
    string? Detail)
{
    /// <summary>ISO <c>YYYY-MM-DD</c> 文本；序列化与协议边界统一使用它。</summary>
    public string IsoDate => Date.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
}

/// <summary>单个 Provider 的读取结果。</summary>
/// <param name="Name">Provider 名称。</param>
/// <param name="Verified">该 Provider 自己能够确认的日期；不能确认时为 <c>null</c>。</param>
/// <param name="Candidates">该 Provider 观察到的候选（无论是否可信）。</param>
/// <param name="Diagnostics">诊断。</param>
public sealed record GameDateProbeOutcome(
    string Name,
    GameDateEvidence? Verified,
    IReadOnlyList<GameDateEvidence> Candidates,
    IReadOnlyList<string> Diagnostics)
{
    /// <summary>空结果。</summary>
    /// <param name="name">Provider 名称。</param>
    /// <param name="diagnostic">诊断。</param>
    /// <returns>空结果。</returns>
    public static GameDateProbeOutcome Empty(string name, string diagnostic) =>
        new(name, null, Array.Empty<GameDateEvidence>(), new[] { diagnostic });
}

/// <summary>
/// 多来源融合后的游戏日期结论。
/// </summary>
/// <param name="GameDate">唯一可写入正式字段的游戏日期；未验证或冲突时为 <c>null</c>。</param>
/// <param name="Source">最终来源标记。</param>
/// <param name="Confidence">最终可信度标记。</param>
/// <param name="Status">验证状态。</param>
/// <param name="ObservedAt">观测时间（UTC）。</param>
/// <param name="GameVersion">游戏构建号。</param>
/// <param name="Candidates">全部候选日期（含未验证来源）。</param>
/// <param name="ConflictDates">冲突时的日期集合。</param>
/// <param name="StatusText">协议状态文本：<c>verified</c> / <c>date_source_conflict</c> / <c>unavailable</c>。</param>
/// <param name="Diagnostics">诊断。</param>
public sealed record GameDateResolution(
    DateOnly? GameDate,
    string Source,
    string Confidence,
    GameDateVerificationStatus Status,
    DateTimeOffset ObservedAt,
    string? GameVersion,
    IReadOnlyList<GameDateEvidence> Candidates,
    IReadOnlyList<string> ConflictDates,
    string StatusText,
    IReadOnlyList<string> Diagnostics)
{
    /// <summary>协议状态：已验证。</summary>
    public const string StatusVerified = "verified";

    /// <summary>协议状态：多来源冲突。</summary>
    public const string StatusConflict = "date_source_conflict";

    /// <summary>协议状态：没有可信日期。</summary>
    public const string StatusUnavailable = "unavailable";

    /// <summary>最终日期 ISO 文本；未验证时为 <c>null</c>。</summary>
    public string? IsoDate => GameDate?.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);

    /// <summary>是否达到“可信”等级。</summary>
    public bool IsVerified => Status == GameDateVerificationStatus.Verified && GameDate is not null;

    /// <summary>不可用结果。</summary>
    /// <param name="observedAt">观测时间。</param>
    /// <param name="gameVersion">构建号。</param>
    /// <param name="candidates">候选。</param>
    /// <param name="statusText">协议状态文本。</param>
    /// <param name="diagnostics">诊断。</param>
    /// <returns>结果。</returns>
    public static GameDateResolution Unavailable(
        DateTimeOffset observedAt,
        string? gameVersion,
        IReadOnlyList<GameDateEvidence> candidates,
        string statusText,
        IReadOnlyList<string> diagnostics) =>
        new(null, "none", "none", GameDateVerificationStatus.Unavailable, observedAt, gameVersion,
            candidates, Array.Empty<string>(), statusText, diagnostics);
}

/// <summary>一次游戏日期解析的上下文（只读事实，不包含任何猜测）。</summary>
/// <param name="ProcessId">fm.exe 进程号；未运行时为 <c>null</c>。</param>
/// <param name="GameVersion">构建号。</param>
/// <param name="PluginVersion">插件版本。</param>
/// <param name="MaxScanBytes">内存扫描预算。</param>
/// <param name="EnableScreenOcr">是否允许读取游戏界面 OCR。</param>
/// <param name="OperatorVisibleDate">人工确认的界面日期。</param>
/// <param name="StatePath">日期验证状态文件路径。</param>
/// <param name="EnableMemoryScan">是否执行内存日期候选扫描（耗时较长，按需开启）。</param>
public sealed record GameDateContext(
    int? ProcessId,
    string? GameVersion,
    string? PluginVersion,
    long MaxScanBytes,
    bool EnableScreenOcr,
    DateOnly? OperatorVisibleDate,
    string? StatePath,
    bool EnableMemoryScan = true);
